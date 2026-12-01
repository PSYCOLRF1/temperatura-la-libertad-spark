"""Recoge eventos del scheduler de Spark en JSON Lines con un listener JVM."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pyspark


ROOT = Path(__file__).resolve().parents[1]


def spark_home():
    return Path(pyspark.__file__).resolve().parent


def instrumented_environment(trace, env):
    source = Path(__file__).with_name("ProjectSparkListener.java")
    stamp = sha256(source.read_bytes()).hexdigest()[:16]
    classes = ROOT / ".cache" / "listener" / f"{pyspark.__version__}-{stamp}"
    classes.mkdir(parents=True, exist_ok=True)
    if not (classes / "ProjectSparkListener.class").exists():
        java_home = env.get("JAVA_HOME")
        compiler = str(Path(java_home) / "bin" / "javac") if java_home else shutil.which("javac")
        if not compiler:
            raise RuntimeError("Se requiere javac en un JDK 17 para compilar la traza de Spark.")
        subprocess.run([
            compiler, "-classpath", str(spark_home() / "jars" / "*"),
            "-d", str(classes), str(source),
        ], check=True)
    trace = trace.resolve()
    trace.parent.mkdir(parents=True, exist_ok=True)
    if trace.exists():
        raise FileExistsError(trace)
    submit_args = env.get("PYSPARK_SUBMIT_ARGS", "pyspark-shell")
    instrumentation = [
        "--driver-class-path", classes.as_posix(),
        "--conf", "spark.extraListeners=ProjectSparkListener",
        "--conf", f"spark.project.tracePath={trace.as_posix()}",
    ]
    return {**env, "SPARK_HOME": str(spark_home()),
            "PYSPARK_SUBMIT_ARGS": f"{shlex.join(instrumentation)} {submit_args}"}


def event_summary(trace):
    executors = {}
    successful = {}
    stages = {}
    removed = []
    failed = []
    application_ended = False
    with trace.open(encoding="utf-8") as stream:
        for line in stream:
            e = json.loads(line)
            kind = e["kind"]
            if kind == "executor_added":
                executors[e["id"]] = e
            elif kind == "stage_submitted":
                stages.setdefault(str(e["stage"]), {"name": e["name"], "successful": {}})
            elif kind == "task_end":
                executor = e["executor"]
                if e["status"] == "Success":
                    successful[executor] = successful.get(executor, 0) + 1
                    counts = stages[str(e["stage"])]["successful"]
                    counts[executor] = counts.get(executor, 0) + 1
                else:
                    failed.append(e)
            elif kind == "executor_removed":
                removed.append(e)
            elif kind == "application_end":
                application_ended = True
    return {
        "executors_added": executors, "successful_tasks": successful, "stages": stages,
        "executors_removed": removed, "failed_tasks": failed, "application_ended": application_ended,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("program", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    program = args.program[1:] if args.program[:1] == ["--"] else args.program
    if not program:
        parser.error("especifica el script Python y sus argumentos después de --")
    env = instrumented_environment(args.trace, os.environ)
    return subprocess.call([sys.executable, *program], cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())
