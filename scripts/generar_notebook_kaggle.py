"""Empaqueta el código y el CSV auditados para Kaggle y Google Colab."""

import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import textwrap
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "data/processed/weather_daily.csv", "data/manifest.json",
    "dashboard/plantilla.html.in", "dashboard/exportar_excel.js",
    "src/__init__.py", "src/pronostico.py", "src/verificar_resultados.py", "src/errores.py",
    "scripts/generar_dashboard.py", "scripts/medir_spark.py", "scripts/trazas_spark.py",
    "artifacts/kaggle/recursos.json", "artifacts/kaggle/rendimiento_kaggle.json",
)
BENCHMARK_FILES = (
    "artifacts/rendimiento/local1/summary.json", "artifacts/rendimiento/local2/summary.json",
    "artifacts/rendimiento/standalone/resultados/summary.json",
)


def embedded_project():
    blob = BytesIO()
    with ZipFile(blob, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name in FILES:
            archive.write(ROOT / name, name)
        for name in BENCHMARK_FILES:
            result = json.loads((ROOT / name).read_bytes())
            archive.writestr(name, json.dumps({"workloads": result["workloads"]}))
        fault_path = "artifacts/rendimiento/fallo/resultados/summary.json"
        fault = json.loads((ROOT / fault_path).read_bytes())
        archive.writestr(fault_path, json.dumps({"fault_probe": fault["fault_probe"]}))
        model_path = "artifacts/modelo_cluster/resultados/summary.json"
        model = json.loads((ROOT / model_path).read_bytes())
        archive.writestr(model_path, json.dumps({"spark_version": model["spark_version"]}))
        trace = "artifacts/modelo_cluster/events.jsonl"
        evidence = [json.loads(row) for row in (ROOT / trace).read_bytes().splitlines()]
        projection = [
            {k: e[k] for k in ("kind", "executor", "status")} if e["kind"] == "task_end" else {"kind": e["kind"]}
            for e in evidence if e["kind"] in ("task_end", "stage_submitted")
        ]
        archive.writestr(trace, "\n".join(json.dumps(row) for row in projection) + "\n")
    return "\n".join("    " + repr(line) for line in textwrap.wrap(base64.b64encode(blob.getvalue()).decode(), 120))


def cell(kind, ident, source):
    result = {"cell_type": kind, "id": ident, "metadata": {}, "source": source.strip().splitlines(keepends=True)}
    if kind == "code":
        result.update(execution_count=None, outputs=[])
    return result


def notebook():
    bundle = embedded_project()
    cells = [
        cell("markdown", "inicio", """
# Temperatura máxima en La Libertad

Predicción retrospectiva de la máxima del día siguiente. Entrenamiento hasta 2021, validación en 2022 y prueba reservada de 2023–2024. El cuaderno incluye el CSV auditado de 18.265 filas (NASA POWER, 2015–2024) y el código de reproducción.

Ejecutar con **CPU** en Kaggle o Google Colab. La sesión registra los CPU lógicos detectados y usa hasta 4 hilos de tareas en Spark local. El dashboard identifica por separado el experimento Standalone de referencia.

La última celda genera el dashboard y empaqueta los resultados. En Kaggle, usa **Output**. En Colab, usa el enlace de archivos de la última celda. El HTML descargado funciona sin conexión. Activa `REPETIR_BENCHMARK` para medir la agregación en la sesión actual.

[Fuente NASA POWER](https://power.larc.nasa.gov/docs/services/api/temporal/daily/) · [Spark en modo local y Standalone](https://spark.apache.org/docs/4.0.0/submitting-applications.html#master-urls)
"""),
        cell("code", "entorno", r"""
import base64
import hashlib
from importlib import metadata
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

kaggle = Path("/kaggle/working").is_dir()
colab = bool(os.environ.get("COLAB_RELEASE_TAG")) or Path("/content").is_dir()
local_temp = Path.cwd() / ".cache"
if not kaggle:
    local_temp.mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(prefix="tmax-", dir=None if kaggle else local_temp))
output = Path("/kaggle/working") if kaggle else Path("/content/temperatura_salidas") if colab else work / "salidas"
output.mkdir(exist_ok=True)
def run(*args, display_output=True):
    result = subprocess.run([sys.executable, *map(str, args)], cwd=work, text=True,
                            encoding="utf-8", errors="replace", capture_output=True)
    if result.stdout and (display_output or result.returncode):
        print(result.stdout)
    if result.returncode:
        print(result.stderr)
    result.check_returncode()

java_info = subprocess.run(["java", "-version"], capture_output=True, text=True, check=True)
major = re.search(r'version "(\d+)', java_info.stderr + java_info.stdout)
if not major or int(major.group(1)) < 17:
    raise RuntimeError("Configura Java 17 o superior para ejecutar Spark 4.0 en esta sesión.")
print(java_info.stderr.splitlines()[0])
def version(package):
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return ""
dependencies = []
if not version("pyspark").startswith("4.0."):
    dependencies.append("pyspark==4.0.0")
if not version("pyarrow") or int(version("pyarrow").split(".")[0]) < 11:
    dependencies.append("pyarrow>=11")
if not version("pandas") or int(version("pandas").split(".")[0]) < 2:
    dependencies.append("pandas>=2")
if dependencies:
    run("-m", "pip", "install", "-q", *dependencies)

logical = os.cpu_count() or 1
affinity = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else logical
caps = [logical, affinity]
cpu_quota = Path("/sys/fs/cgroup/cpu.max")
if cpu_quota.is_file():
    quota, period = cpu_quota.read_text().split()
    if quota != "max":
        caps.append(max(1, int(quota) // int(period)))
available = min(caps)
threads = min(4, available)
runtime = {
    "entorno": "Kaggle" if kaggle else "Google Colab" if colab else "Prueba local", "cpu_os": logical,
    "cpu_afinidad": affinity, "cpu_disponibles": available, "hilos_spark": threads,
    "python": platform.python_version(), "pyspark": version("pyspark"),
}
(output / "recursos.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
print(json.dumps(runtime, ensure_ascii=False, indent=2))
"""),
        cell("code", "insumos", f"""
archive = (
{bundle}
)
with ZipFile(BytesIO(base64.b64decode(archive))) as bundle:
    for item in bundle.namelist():
        if not (work / item).resolve().is_relative_to(work.resolve()):
            raise ValueError("Ruta no permitida en el archivo de trabajo")
    bundle.extractall(work)
input_csv = work / "data/processed/weather_daily.csv"
digest = hashlib.sha256(input_csv.read_bytes()).hexdigest()
assert digest == "3e1bdfc3950101b52bc219fc5a44be7648e4d1c9f78ccaee96c5242248017ced", digest
print("CSV auditado · SHA-256", digest)
"""),
        cell("code", "modelo", r"""
result = work / "resultados_modelo"
run("-m", "src.pronostico", "--master", f"local[{threads}]", "--output", result)
run("-m", "src.verificar_resultados", "--output", result)
run("-m", "src.errores", "--output", result, display_output=False)
summary = json.loads((result / "summary.json").read_text(encoding="utf-8"))
(output / "metricas_modelo.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
"""),
        cell("code", "rendimiento", r"""
from statistics import median

REPETIR_BENCHMARK = False
bench = work / "mediciones"
bench.mkdir(exist_ok=True)
reference = work / "artifacts/kaggle"
if REPETIR_BENCHMARK:
    measured_resources = runtime
    outcome = {}
    for n in (1, 2, 4):
        if n > threads:
            continue
        mode = f"local[{n}]"
        target = bench / mode
        run("scripts/medir_spark.py", "--master", mode, "--output", target, display_output=False)
        outcome[mode] = json.loads((target / "summary.json").read_text(encoding="utf-8"))["workloads"]
else:
    measured_resources = json.loads((reference / "recursos.json").read_text(encoding="utf-8"))
    outcome = json.loads((reference / "rendimiento_kaggle.json").read_text(encoding="utf-8"))
    print("Se muestran los tiempos medidos en la ejecución de referencia de Kaggle.")
signatures = [[(item["rows"], item["checksum"]) for item in rows] for rows in outcome.values()]
assert all(sig == signatures[0] for sig in signatures)
for mode, measured in outcome.items():
    print(mode, "· medianas (s):", [round(median(row["seconds"]), 3) for row in measured])
(bench / "recursos.json").write_text(json.dumps(measured_resources), encoding="utf-8")
(bench / "rendimiento_kaggle.json").write_text(json.dumps(outcome), encoding="utf-8")
(output / "rendimiento_agregacion.json").write_text(json.dumps(outcome, indent=2), encoding="utf-8")
"""),
        cell("code", "dashboard", r"""
from html import escape
from zipfile import ZIP_DEFLATED

dashboard = output / "Dashboard_Temperatura.html"
run("scripts/generar_dashboard.py", "--model", result, "--kaggle", bench, "--output", dashboard)
delivery = output / "Resultados_Temperatura.zip"
with ZipFile(delivery, "w", ZIP_DEFLATED) as archive:
    for path in sorted(result.iterdir()):
        if path.is_file():
            archive.write(path, "resultados/" + path.name)
    for name in (dashboard.name, "recursos.json", "rendimiento_agregacion.json", "metricas_modelo.json"):
        archive.write(output / name, name)
print("Dashboard y resultados generados en:", output)
try:
    from IPython.display import FileLink, HTML, display
except ImportError:
    pass
else:
    if colab:
        from google.colab import files
        files.download(str(delivery))
    elif not kaggle:
        display(FileLink(str(delivery)))
    document = escape(dashboard.read_text(encoding="utf-8"), quote=True)
    display(HTML(f'<iframe title="Dashboard de temperatura" sandbox="allow-scripts allow-downloads" '
                 f'width="100%" height="970" srcdoc="{document}"></iframe>'))
"""),
    ]
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                        "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "notebooks/Temperatura_La_Libertad_Kaggle.ipynb")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(notebook(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
