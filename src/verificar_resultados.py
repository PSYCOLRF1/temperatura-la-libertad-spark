"""Recalcula predicciones y métricas publicadas con la biblioteca estándar."""

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean


ROOT = Path(__file__).resolve().parents[1]
MODELS = ("persistencia", "lineal", "arbol")
WEATHER = ("tmax", "tmin", "precip", "humidity", "wind")


def close(actual, expected, label):
    if not math.isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-8):
        raise ValueError(f"{label}: {actual} != {expected}")


def eval_tree(node, values):
    while "value" not in node:
        node = node["left"] if values[node["feature"]] <= node["threshold"] else node["right"]
    return node["value"]


def spark_window_mean(chronological_values):
    # Spark SQL AVG suma doubles en orden cronológico. Una suma compensada
    # puede cambiar la rama de CART cuando el valor coincide con el umbral.
    total = 0.0
    for value in chronological_values:
        total += value
    return total / len(chronological_values)


def expected_frame(path):
    by_key = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for r in csv.DictReader(stream):
            key = (r["site_id"], date.fromisoformat(r["date"]))
            if key in by_key:
                raise ValueError(f"Clave duplicada: {key}")
            by_key[key] = {k: float(r[k]) if r[k] else None for k in (*WEATHER, "latitude", "longitude")}
    rows = {}
    for (site, origin), record in by_key.items():
        target = origin + timedelta(days=1)
        lookback = [by_key.get((site, origin - timedelta(days=i)), {}).get("tmax") for i in range(7)]
        actual = by_key.get((site, target), {}).get("tmax")
        if actual is None or None in lookback or None in record.values():
            continue
        angle = (target.timetuple().tm_yday - 1) * 2 * math.pi / 365.2425
        features = {**record, "tmax_lag1": lookback[1], "tmax_mean7": spark_window_mean(lookback[::-1]),
                    "sin_year": math.sin(angle), "cos_year": math.cos(angle)}
        split = "train" if target.year < 2022 else "validation" if target.year == 2022 else "test"
        rows[site, target] = (origin, split, actual, features)
    return rows


def independent_metrics(rows, model):
    obs = [float(r["label"]) for r in rows]
    errors = [float(r[model]) - truth for r, truth in zip(rows, obs)]
    mse = fmean(e**2 for e in errors)
    avg = fmean(obs)
    variance = fmean((x - avg)**2 for x in obs)
    return {"n": len(errors), "mae": fmean(abs(e) for e in errors),
            "rmse": math.sqrt(mse), "bias": fmean(errors),
            "r2": 1 - mse / variance if variance else None}


def verify(input_path, output):
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    model = json.loads((output / "models.json").read_text(encoding="utf-8"))
    if hashlib.sha256(input_path.read_bytes()).hexdigest() != summary["source_sha256"]:
        raise ValueError("La huella del CSV difiere de la registrada durante el ajuste.")
    full = expected_frame(input_path)
    splits = {s: sum(v[1] == s for v in full.values()) for s in ("train", "validation", "test")}
    if splits != {r["split"]: r["n"] for r in summary["splits"]}:
        raise ValueError(f"Conteos temporales independientes: {splits}")
    by_group = defaultdict(list)
    seen = set()
    with (output / "predictions.csv").open(encoding="utf-8", newline="") as stream:
        for r in csv.DictReader(stream):
            key = (r["site_id"], date.fromisoformat(r["target_date"]))
            origin, split, label, design = full[key]
            if key in seen or r["date"] != origin.isoformat() or r["split"] != split or split == "train":
                raise ValueError(f"Clave de evaluación incorrecta: {key}")
            seen.add(key)
            close(float(r["label"]), label, "etiqueta")
            close(float(r["persistencia"]), design["tmax"], "persistencia")
            projected = model["linear_intercept"] + sum(v * design[k] for k, v in model["linear_coefficients"].items())
            close(float(r["lineal"]), projected, "regresión")
            close(float(r["arbol"]), eval_tree(model["tree"], design), "árbol")
            by_group[split, key[0]].append(r)
            by_group[split, ""].append(r)
    if len(seen) != splits["validation"] + splits["test"]:
        raise ValueError("Quedaron fechas de validación o prueba sin evaluar.")
    with (output / "metrics_by_site.csv").open(encoding="utf-8", newline="") as stream:
        reported = summary["metrics"] + list(csv.DictReader(stream))
    expected_groups = {(split, site, name) for split, site in by_group for name in MODELS}
    received_groups = [(r["split"], r.get("site_id", ""), r["model"]) for r in reported]
    if set(received_groups) != expected_groups or len(received_groups) != len(expected_groups):
        raise ValueError("Las métricas informadas omiten o duplican grupos.")
    for r in reported:
        group = (r["split"], r.get("site_id", ""))
        own = independent_metrics(by_group[group], r["model"])
        for name, value in own.items():
            if value is None:
                if r[name] not in (None, ""):
                    raise ValueError(f"R² debe ser indefinido en {group}")
            else:
                close(float(r[name]), value, f"{group}/{r['model']}/{name}")
    winner = min(MODELS, key=lambda m: (independent_metrics(by_group["validation", ""], m)["rmse"],
                                       independent_metrics(by_group["validation", ""], m)["mae"], m))
    if summary["winner"] != winner:
        raise ValueError("El modelo publicado difiere de la selección con validación.")
    return {"forecast_rows_verified": len(seen), "metric_rows_verified": len(reported),
            "splits_verified": splits, "winner": winner, "tolerance": 1e-8}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/weather_daily.csv")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.input, args.output), ensure_ascii=False))
