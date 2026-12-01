"""Inicia un clúster Spark Standalone de dos workers para ejecutar un programa.

El maestro, los workers y los ejecutores usan JVM separadas en el mismo host.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

import pyspark
from trazas_spark import instrumented_environment


ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = "127.0.0.1"


def available_port():
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        return listener.getsockname()[1]


def wait_for_workers(url, processes):
    local_http = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        for name, process in processes.items():
            if process.poll() is not None:
                raise RuntimeError(f"{name} terminó con código {process.returncode}")
        try:
            with local_http.open(url, timeout=2) as reply:
                status = json.load(reply)
            if sum(w["state"] == "ALIVE" for w in status["workers"]) == 2:
                return status
        except OSError:
            pass
        time.sleep(0.4)
    raise TimeoutError("No se registraron dos workers. Revisa los logs de los servicios.")


def executor_children(worker_pids):
    """Inspecciona únicamente hijos directos de los workers recién iniciados."""
    if sys.platform == "win32":
        powershell = shutil.which("powershell.exe") or shutil.which("pwsh")
        filter_expr = " OR ".join(f"ParentProcessId={pid}" for pid in worker_pids)
        command = (
            f"Get-CimInstance Win32_Process -Filter '{filter_expr}' | "
            "Where-Object {$_.CommandLine -match 'CoarseGrainedExecutorBackend'} | "
            "ForEach-Object {$_.ProcessId}"
        )
        output = subprocess.check_output([powershell, "-NoProfile", "-Command", command], text=True)
        return [int(pid) for pid in output.split()]
    output = subprocess.check_output(["ps", "-eo", "pid,ppid,args"], text=True)
    candidates = (fields for line in output.splitlines()[1:] if len(fields := line.split(maxsplit=2)) == 3)
    return [
        int(pid) for pid, parent, command in candidates
        if int(parent) in worker_pids and "CoarseGrainedExecutorBackend" in command
    ]


def run_application(command, env, evidence, worker_pids, inject_failure):
    if not inject_failure:
        return subprocess.call(command, cwd=ROOT, env=env), None
    ready = evidence / "fault-ready"
    env["SPARK_FAULT_READY"] = str(ready)
    with subprocess.Popen(command, cwd=ROOT, env=env) as driver:
        deadline = time.monotonic() + 120
        while not ready.exists() and driver.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        if not ready.exists() or driver.poll() is not None:
            driver.terminate()
            driver.wait(timeout=15)
            raise RuntimeError("La aplicación no inició la etapa instrumentada a tiempo.")
        victim_candidates = executor_children(worker_pids)
        if len(victim_candidates) != 2:
            driver.terminate()
            driver.wait(timeout=15)
            raise RuntimeError(f"Se esperaban dos JVM ejecutoras, se hallaron {victim_candidates}.")
        time.sleep(1)
        victim = victim_candidates[0]
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(victim), "/F"], check=True, capture_output=True)
        else:
            import signal
            os.kill(victim, signal.SIGKILL)
        result = {"executor_pids_before": victim_candidates, "killed_executor_pid": victim}
        (evidence / "fault.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return driver.wait(timeout=150), result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--inject-failure", action="store_true")
    parser.add_argument("program", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    program = args.program[1:] if args.program[:1] == ["--"] else args.program
    if not program:
        parser.error("especifica el script Python y sus argumentos después de --")
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    if any(evidence.iterdir()):
        parser.error("usa una carpeta de evidencia nueva para cada ejecución")
    cache = ROOT / ".cache" / "standalone" / evidence.name
    cache.mkdir(parents=True, exist_ok=True)
    master_port = available_port()
    web_ports = [available_port() for _ in range(3)]
    master_url = f"spark://{LOOPBACK}:{master_port}"
    java = Path(os.environ["JAVA_HOME"]) / "bin" / "java" if "JAVA_HOME" in os.environ else "java"
    jars = Path(pyspark.__file__).parent / "jars" / "*"
    env = os.environ.copy()
    env.update(
        SPARK_LOCAL_IP=LOOPBACK,
        SPARK_PROJECT_MASTER=master_url,
        PYSPARK_PYTHON=sys.executable,
        SPARK_LOCAL_DIRS=str(cache),
        SPARK_LOCAL_HOSTNAME=LOOPBACK,
        SPARK_HOME=str(jars.parent.parent),
        SPARK_SCALA_VERSION="2.13",
    )
    env = instrumented_environment(evidence / "events.jsonl", env)
    processes = {}
    logs = {}

    def start(name, spark_class, *options):
        log = (evidence / f"{name}.log").open("wb")
        logs[name] = log
        processes[name] = subprocess.Popen(
            [str(java), "-Xmx384m", "-cp", str(jars), spark_class, *options],
            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )

    try:
        start("master", "org.apache.spark.deploy.master.Master",
              "--host", LOOPBACK, "--port", str(master_port), "--webui-port", str(web_ports[0]))
        for index, web_port in enumerate(web_ports[1:], 1):
            start(f"worker-{index}", "org.apache.spark.deploy.worker.Worker",
                  "--host", LOOPBACK, "--webui-port", str(web_port),
                  "--cores", "1", "--memory", "768m",
                  "--work-dir", str(cache / f"worker-{index}"), master_url)
        url = f"http://{LOOPBACK}:{web_ports[0]}/json/"
        status = wait_for_workers(url, processes)
        worker_pids = [processes[f"worker-{i}"].pid for i in (1, 2)]
        snapshot = {
            "master_url": master_url,
            "service_pids": {name: process.pid for name, process in processes.items()},
            "workers": status["workers"],
        }
        (evidence / "cluster.json").write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        result, _ = run_application([sys.executable, *program], env, evidence, worker_pids, args.inject_failure)
        return result
    finally:
        for name, process in reversed(list(processes.items())):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            logs[name].close()


if __name__ == "__main__":
    sys.exit(main())
