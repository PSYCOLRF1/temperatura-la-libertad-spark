"""Valida la referencia o ejecuta el pronóstico y genera su dashboard."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "artifacts/modelo_cluster/resultados"


def python(*arguments):
    subprocess.run([sys.executable, *map(str, arguments)], cwd=ROOT, check=True)


def check_environment():
    java = Path(os.environ["JAVA_HOME"]) / "bin" / "java" if os.environ.get("JAVA_HOME") else "java"
    try:
        version = subprocess.run([str(java), "-version"], text=True, capture_output=True, check=True)
        number = re.search(r'version "(\d+)', version.stderr + version.stdout)
        if not number or int(number.group(1)) < 17:
            raise ValueError("Se requiere Java 17 o posterior compatible con Spark 4.0.")
        import pyspark
        import pandas
        import pyarrow
    except (OSError, ImportError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Entorno de Spark incompleto. Revisa Java y requirements-demo.txt. Detalle: {error}") from error
    print(f"Python {sys.version.split()[0]} · Java {number.group(1)} · Spark {pyspark.__version__}"
          f" · pandas {pandas.__version__} · PyArrow {pyarrow.__version__}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verificar", action="store_true", help="Verifica las salidas incluidas, sin Java ni Spark.")
    mode.add_argument("--standalone", action="store_true", help="Ejecuta con un maestro y dos workers locales.")
    parser.add_argument("--salida", type=Path, help="Directorio nuevo para una ejecución.")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("se requiere Python 3.10 o posterior")
    start = perf_counter()
    if not args.verificar:
        check_environment()
    print("[1/4] Verificando procedencia, integridad y calidad del CSV…", flush=True)
    python("scripts/obtener_datos.py", "--check")
    if args.verificar:
        python("-m", "src.verificar_resultados", "--output", REFERENCE)
        print(f"Referencia verificada en {perf_counter() - start:.1f} s. Dashboard incluido en entrega.")
        return

    default = ROOT / "salidas" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = args.salida.resolve() if args.salida else default
    output.mkdir(parents=True, exist_ok=False)
    results = output / "resultados"
    command = ("-m", "src.pronostico", "--master", "local[2]", "--output", results)
    if args.standalone:
        command = ("scripts/ejecutar_cluster.py", "--evidence", output / "cluster", "--",
                   "src/pronostico.py", "--output", results)
    print(f"[2/4] Entrenando y evaluando en {'Standalone' if args.standalone else 'local[2]'}…", flush=True)
    python(*command)
    print("[3/4] Reconstruyendo predicciones y validando métricas…", flush=True)
    python("-m", "src.verificar_resultados", "--output", results)
    python("-m", "src.errores", "--output", results)
    print("[4/4] Generando el dashboard de esta ejecución…", flush=True)
    dashboard = output / "Dashboard_Temperatura.html"
    python("scripts/generar_dashboard.py", "--model", results, "--kaggle", ROOT / "artifacts/kaggle",
           "--output", dashboard)
    elapsed = perf_counter() - start
    summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
    metrics = next(r for r in summary["metrics"] if r["split"] == "test" and r["model"] == summary["winner"])
    receipt = {"elapsed_seconds": round(elapsed, 3), "master": summary["master"],
               "cpu_logicas_os": os.cpu_count(), "source_sha256": summary["source_sha256"],
               "winner": summary["winner"], "test": metrics}
    (output / "ejecucion.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"Ejecución completa en {elapsed:.1f} s · {summary['winner']} · RMSE {metrics['rmse']:.3f} °C")
    print(f"Abre el dashboard: {dashboard}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"La demostración no pudo completarse: {error}")
