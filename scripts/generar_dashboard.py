"""Genera un dashboard autónomo desde las predicciones y trazas del proyecto."""

import argparse
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WINDOWS_BENCH = {
    "local[1]": "local1/summary.json",
    "local[2]": "local2/summary.json",
    "Standalone": "standalone/resultados/summary.json",
}
MODELS = ("persistencia", "lineal", "arbol")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def benchmark_rows(workloads):
    table = {}
    for label, runs in workloads.items():
        table[label] = [
            {field: row[field] for field in ("rows", "checksum", "median_seconds", "seconds")}
            for row in runs
        ]
    signatures = [[(row["rows"], row["checksum"]) for row in runs] for runs in table.values()]
    if signatures and any(sig != signatures[0] for sig in signatures[1:]):
        raise ValueError("Los modos del benchmark no produjeron los mismos resultados.")
    return table


def benchmarks(files):
    return benchmark_rows({label: read_json(path)["workloads"] for label, path in files.items()})


def dashboard_data(model, kaggle=None):
    results = read_json(model / "summary.json")
    regimes = read_json(model / "errors_by_regime.json")
    points = {}
    with (model / "predictions.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["split"] == "test":
                values = [float(row[key]) for key in ("label", *MODELS)]
                points.setdefault(row["site_id"], []).append([row["target_date"], *values])
    for site in points:
        points[site].sort(key=lambda row: row[0])
    metrics = [row for row in results["metrics"] if row["split"] == "test"]
    if sum(len(rows) for rows in points.values()) != metrics[0]["n"]:
        raise ValueError("Las predicciones y el resumen de prueba no coinciden.")
    locations = {}
    with (ROOT / "data/processed/weather_daily.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            site = row["site_id"]
            if site in points and site not in locations:
                locations[site] = [float(row["latitude"]), float(row["longitude"])]
            if locations.keys() == points.keys():
                break
    if locations.keys() != points.keys():
        raise ValueError("Faltan coordenadas de las celdas evaluadas.")
    fault = read_json(ROOT / "artifacts/rendimiento/fallo/resultados/summary.json")
    trace = ROOT / "artifacts/modelo_cluster/events.jsonl"
    reference_model = read_json(ROOT / "artifacts/modelo_cluster/resultados/summary.json")
    executor_tasks = {}
    stages = 0
    for line in trace.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event["kind"] == "task_end" and event["status"] == "Success":
            executor = event["executor"]
            executor_tasks[executor] = executor_tasks.get(executor, 0) + 1
        if event["kind"] == "stage_submitted":
            stages += 1
    reference = ROOT / "artifacts/rendimiento"
    runtime = read_json(kaggle / "recursos.json") if kaggle else None
    cloud = {}
    if kaggle:
        archive = kaggle / "rendimiento_kaggle.json"
        cloud = (benchmark_rows(read_json(archive)) if archive.is_file()
                 else benchmarks({p.parent.name: p for p in sorted(kaggle.glob("local*/summary.json"))}))
    return {
        "points": points, "locations": locations, "metrics": metrics, "regimes": regimes["test_metrics"],
        "thresholds": regimes["training_site_q90"], "winner": results["winner"],
        "rows": results["raw"]["n"], "windows": benchmarks({k: reference / v for k, v in WINDOWS_BENCH.items()}),
        "cloud": cloud, "runtime": runtime, "tasks": executor_tasks, "stages": stages,
        "fault": fault["fault_probe"], "version": reference_model["spark_version"],
        "prediction_run": {k: results[k] for k in ("utc_run", "master", "spark_version", "source_sha256")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT / "artifacts/modelo_cluster/resultados")
    parser.add_argument("--kaggle", type=Path, help="Carpeta de recursos y mediciones del notebook.")
    parser.add_argument("--output", type=Path, default=ROOT / "entrega/Dashboard_Temperatura.html")
    args = parser.parse_args()
    data = json.dumps(dashboard_data(args.model, args.kaggle), ensure_ascii=False, separators=(",", ":"))
    template = (ROOT / "dashboard/plantilla.html.in").read_text(encoding="utf-8")
    excel = (ROOT / "dashboard/exportar_excel.js").read_text(encoding="utf-8")
    marker = "<!-- DATOS_DE_EJECUCION -->"
    export = "/* EXPORTADOR_DE_EXCEL */"
    if template.count(marker) != 1 or template.count(export) != 1:
        raise ValueError("La plantilla debe tener marcadores únicos de datos y exportación.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    html = template.replace(marker, data.replace("<", r"\u003c")).replace(export, excel)
    args.output.write_text(html, encoding="utf-8")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
