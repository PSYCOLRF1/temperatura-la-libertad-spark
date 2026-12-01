"""Construye gráficos estáticos a partir de las salidas verificables del caso."""

import argparse
import csv
from datetime import date
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


ROOT = Path(__file__).resolve().parents[1]
COLORS = ["#146b69", "#a54727", "#39588f", "#744681", "#487132"]
NAMES = {"persistencia": "Persistencia", "lineal": "Regresión lineal", "arbol": "Árbol CART"}
SITES = {"cascas": "Cascas", "chepen": "Chepén", "huamachuco": "Huamachuco",
         "tayabamba": "Tayabamba", "trujillo": "Trujillo"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.labelcolor": "#203449", "text.color": "#203449"})


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(fig, output, name):
    fig.savefig(output / f"{name}.png", dpi=205, bbox_inches="tight", facecolor="white", pad_inches=0.13)
    plt.close(fig)


def architecture(output):
    fig, ax = plt.subplots(figsize=(11, 4.1), layout="constrained")
    ax.set(xlim=(0, 11), ylim=(0, 5))
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((2.25, .43), 6.55, 4.35, boxstyle="round,pad=.10",
                                edgecolor="#b1bec8", facecolor="#f1f6f8", linewidth=1.1))
    ax.text(2.45, 4.45, "HOST WINDOWS   ·   SPARK STANDALONE", fontsize=11, weight="bold")

    def box(x, y, width, title, small, color):
        ax.add_patch(FancyBboxPatch((x, y), width, .99, boxstyle="round,pad=.06",
                                    edgecolor=color, facecolor="white", linewidth=1.4))
        ax.text(x + .14, y + .61, title, fontsize=10.5, weight="bold")
        ax.text(x + .14, y + .23, small, fontsize=8.5)

    def arrow(start, end, text=None, text_xy=None, style="-|>"):
        ax.add_patch(FancyArrowPatch(start, end, arrowstyle=style, mutation_scale=15,
                                     color="#4a677d", linewidth=1.35))
        if text:
            ax.text(*text_xy, text, fontsize=8, ha="center")

    box(.1, 3, 1.8, "NASA POWER", "6 respuestas JSON", COLORS[0])
    box(.1, 1.04, 1.8, "Ingesta Python", "CSV de 5 series", COLORS[0])
    box(2.62, 2.80, 2.27, "Driver PySpark", "particiones, SQL y MLlib", COLORS[2])
    box(5.85, 2.80, 2.55, "Master JVM", "asigna recursos a la app", COLORS[2])
    box(2.62, .81, 2.27, "Worker 1", "executor JVM · 1 núcleo", COLORS[1])
    box(5.85, .81, 2.55, "Worker 2", "executor JVM · 1 núcleo", COLORS[1])
    box(9.15, 2.80, 1.74, "Resultados", "métricas y trazas", COLORS[0])
    arrow((1, 2.93), (1, 2.13), "HTTPS", (1.32, 2.53))
    arrow((1.98, 1.80), (2.56, 3.03))
    arrow((4.96, 3.29), (5.77, 3.29), "RPC", (5.36, 3.51), "<|-|>")
    arrow((7.10, 2.73), (7.10, 1.89))
    arrow((6.29, 2.72), (4.92, 1.89))
    arrow((3.75, 2.74), (3.75, 1.89), "tareas", (3.38, 2.27), "<|-|>")
    arrow((4.30, 2.73), (5.81, 1.84), style="<|-|>")
    arrow((4.96, 3.86), (9.09, 3.86))
    ax.text(5.5, .03, "Un host físico · 1 master, 2 workers, 2 ejecutores y un driver PySpark",
            ha="center", fontsize=9)
    save(fig, output, "arquitectura")


def model_figures(model, output):
    data = read_csv(model / "eda_monthly.csv")
    fig, ax = plt.subplots(figsize=(9.6, 3.7), layout="constrained")
    for (site, label), color in zip(SITES.items(), COLORS):
        points = [r for r in data if r["site_id"] == site]
        ax.plot([date.fromisoformat(r["month"] + "-01") for r in points],
                [float(r["mean_tmax"]) for r in points], label=label, color=color, linewidth=1.25)
    ax.set(ylabel="Tmax media mensual (°C)", xlabel="Mes del reanálisis en UTC")
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.grid(axis="y", alpha=.22)
    ax.legend(ncol=5, loc="upper center", bbox_to_anchor=(.5, 1.15), frameon=False)
    save(fig, output, "tmax_mensual")

    entries = read_json(model / "summary.json")["metrics"]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.7), layout="constrained", sharey=True)
    for ax, split, label in zip(axes, ["validation", "test"], ["Validación 2022", "Prueba 2023–2024"]):
        matched = {r["model"]: r["rmse"] for r in entries if r["split"] == split}
        bars = ax.bar([NAMES[m] for m in NAMES], [matched[m] for m in NAMES], color=COLORS[:3], width=.64)
        ax.bar_label(bars, fmt="%.3f", padding=3, fontsize=9)
        ax.set(title=label, ylim=(0, max(matched.values()) * 1.19))
        ax.tick_params(axis="x", labelsize=9)
        ax.grid(axis="y", alpha=.2)
    axes[0].set_ylabel("RMSE (°C)")
    save(fig, output, "rmse_modelos")

    errors = read_csv(model / "metrics_by_site.csv")
    fig, ax = plt.subplots(figsize=(8.6, 3.5), layout="constrained")
    for idx, (key, label) in enumerate(NAMES.items()):
        lookup = {r["site_id"]: float(r["rmse"]) for r in errors if r["split"] == "test" and r["model"] == key}
        ax.bar([i + (idx - 1) * .25 for i in range(len(SITES))], [lookup[s] for s in SITES],
               label=label, width=.23, color=COLORS[idx])
    ax.set_xticks(range(len(SITES)), list(SITES.values()))
    ax.set_ylabel("RMSE en prueba (°C)")
    ax.grid(axis="y", alpha=.2)
    ax.legend(ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(.5, 1.15))
    save(fig, output, "rmse_por_punto")

    points = [r for r in read_csv(model / "predictions.csv")
              if r["site_id"] == "huamachuco" and r["target_date"].startswith("2024-02")]
    fig, ax = plt.subplots(figsize=(8.6, 3.45), layout="constrained")
    days = [date.fromisoformat(r["target_date"]) for r in points]
    for key, label, color in [("label", "NASA POWER", "#203449"),
                              ("lineal", "Regresión lineal", COLORS[1]),
                              ("persistencia", "Persistencia", COLORS[0])]:
        ax.plot(days, [float(r[key]) for r in points], label=label, color=color, linewidth=1.5)
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=5))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax.set(xlabel="Fecha objetivo en Huamachuco", ylabel="Tmax (°C)")
    ax.grid(axis="y", alpha=.2)
    ax.legend(ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(.5, 1.15))
    save(fig, output, "predicciones_huamachuco")


def benchmark_figures(benchmark, output):
    paths = {"local[1]": "local1/summary.json", "local[2]": "local2/summary.json",
             "Standalone 2 ejecutores": "standalone/resultados/summary.json"}
    fig, ax = plt.subplots(figsize=(9.5, 3.7), layout="constrained")
    for (label, relative), color in zip(paths.items(), COLORS):
        workloads = read_json(benchmark / relative)["workloads"]
        sizes = list(range(len(workloads)))
        medians = [r["median_seconds"] for r in workloads]
        spread = [[m - min(r["seconds"]) for m, r in zip(medians, workloads)],
                  [max(r["seconds"]) - m for m, r in zip(medians, workloads)]]
        ax.errorbar(sizes, medians, yerr=spread, capsize=3, marker="o", label=label, color=color)
    ax.set_xticks(sizes, [f'{r["rows"]:,}'.replace(",", " ") for r in workloads])
    ax.set(xlabel="Filas de entrada sintéticas", ylabel="Tiempo por acción (s)")
    ax.grid(axis="y", alpha=.2)
    ax.legend(ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(.5, 1.17))
    save(fig, output, "rendimiento")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT / "artifacts/modelo_local")
    parser.add_argument("--benchmark", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/figuras")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    architecture(args.output)
    model_figures(args.model, args.output)
    if args.benchmark:
        benchmark_figures(args.benchmark, args.output)


if __name__ == "__main__":
    main()
