"""Error en fechas cálidas de prueba usando umbrales aprendidos en entrenamiento."""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

if __package__:
    from .verificar_resultados import MODELS, ROOT, expected_frame, independent_metrics
else:
    from verificar_resultados import MODELS, ROOT, expected_frame, independent_metrics


def analyze(input_path, output):
    history = defaultdict(list)
    for (site, _target), (_origin, split, value, _features) in expected_frame(input_path).items():
        if split == "train":
            history[site].append(value)
    # Cuantil de rango más cercano. Cada celda tiene su propia climatología.
    cutoffs = {site: sorted(values)[math.ceil(.9 * len(values)) - 1] for site, values in history.items()}
    buckets = defaultdict(list)
    with (output / "predictions.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["split"] == "test":
                hot = float(row["label"]) >= cutoffs[row["site_id"]]
                buckets["at_or_above_site_p90" if hot else "below_site_p90"].append(row)
    result = {"training_site_q90": cutoffs,
              "definition": "Prueba 2023–2024. Tmax observada >= percentil 90 empírico de etiquetas de entrenamiento por sitio (rango más cercano).",
              "test_metrics": [{"group": group, "model": name, **independent_metrics(rows, name)}
                               for group, rows in sorted(buckets.items()) for name in MODELS]}
    (output / "errors_by_regime.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/weather_daily.csv")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(analyze(args.input, args.output), ensure_ascii=False))
