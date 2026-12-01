"""Entrena en 2015–2021 y evalúa un hindcast diario por punto de NASA POWER."""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as arrow_csv
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import DecisionTreeRegressor, LinearRegression
from pyspark.sql import SparkSession, Window, functions as F


ROOT = Path(__file__).resolve().parents[1]
SEED = 642
WEATHER = ["tmax", "tmin", "precip", "humidity", "wind"]
INPUT = ["site_id", "date", "latitude", "longitude", *WEATHER]
FEATURES = [*WEATHER, "tmax_lag1", "tmax_mean7", "latitude", "longitude", "sin_year", "cos_year"]
MODELS = ["persistencia", "lineal", "arbol"]
LINEAR_SETTINGS = {"regParam": 0.01, "elasticNetParam": 0.0, "solver": "normal", "standardization": True}
TREE_SETTINGS = {"maxDepth": 6, "minInstancesPerNode": 20, "maxBins": 32, "seed": SEED}


def spark_session(master, scratch, event_log=None):
    scratch = Path(scratch).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("SPARK_LOCAL_IP", "127.0.0.1")
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("SPARK_LOCAL_DIRS", str(scratch))
    # Py4J creates and immediately removes a rendezvous directory in the system
    # temporary folder. Keep it separate from the project cache on OneDrive.
    driver_address = os.environ.get("SPARK_PROJECT_DRIVER_HOST", os.environ["SPARK_LOCAL_IP"])
    builder = (
        SparkSession.builder.master(master).appName("Tmax-La-Libertad")
        .config("spark.driver.host", driver_address)
        .config("spark.driver.bindAddress", os.environ.get("SPARK_PROJECT_DRIVER_BIND", driver_address))
        .config("spark.driver.memory", "1g")
        .config("spark.executor.memory", "640m")
        .config("spark.executor.cores", "1")
        .config("spark.cores.max", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.io.compression.codec", "lzf")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.adaptive.enabled", "false")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.warehouse.dir", (scratch / "warehouse").as_uri())
    )
    if event_log:
        if "://" in event_log or event_log.startswith("file:"):
            location = event_log
        else:
            path = Path(event_log).resolve()
            path.mkdir(parents=True, exist_ok=True)
            location = path.as_uri()
        builder = (builder.config("spark.eventLog.enabled", "true")
                   .config("spark.eventLog.dir", location)
                   .config("spark.eventLog.compress", "false")
                   .config("spark.eventLog.rolling.enabled", "false"))
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def read_input(spark, path):
    # El CSV cabe en el controlador. Las tareas reciben registros tipados de Arrow
    # por Spark; los workers de otro equipo no necesitan la ruta del controlador.
    types = {k: pa.float64() for k in ["latitude", "longitude", *WEATHER]}
    types.update(site_id=pa.string(), date=pa.date32())
    table = arrow_csv.read_csv(path, convert_options=arrow_csv.ConvertOptions(column_types=types))
    if table.column_names != INPUT:
        raise ValueError(f"Se esperaba la cabecera {INPUT}.")
    return spark.createDataFrame(table).repartition(4, "site_id", "date")


def target_split(target):
    return (F.when(target < F.lit("2022-01-01").cast("date"), "train")
             .when(target < F.lit("2023-01-01").cast("date"), "validation")
             .otherwise("test"))


def features(raw):
    # Un ancla por fecha y celda. El conteo y las diferencias temporales
    # impiden que lag/lead atraviesen un día ausente o mezclen puntos distintos.
    ordered = Window.partitionBy("site_id").orderBy("date")
    week = ordered.rowsBetween(-6, 0)
    frame = (raw.withColumn("label", F.lead("tmax").over(ordered))
             .withColumn("target_date", F.lead("date").over(ordered))
             .withColumn("prev_date", F.lag("date").over(ordered))
             .withColumn("tmax_lag1", F.lag("tmax").over(ordered))
             .withColumn("week_start", F.min("date").over(week))
             .withColumn("week_n", F.count("tmax").over(week))
             .withColumn("tmax_mean7", F.avg("tmax").over(week)))
    angle = (F.dayofyear("target_date") - 1) * (2 * math.pi / 365.2425)
    return (frame.where((F.datediff("target_date", "date") == 1)
                        & (F.datediff("date", "prev_date") == 1)
                        & (F.datediff("date", "week_start") == 6)
                        & (F.col("week_n") == 7))
            .withColumn("sin_year", F.sin(angle)).withColumn("cos_year", F.cos(angle))
            .withColumn("split", target_split(F.col("target_date")))
            .dropna(subset=["label", *FEATURES])
            .select("site_id", "date", "target_date", "split", "label", *FEATURES))


def metrics(predictions, group):
    """Cálculos sobre las mismas filas para las tres alternativas."""
    exprs = [F.count("*").alias("n"), F.var_pop("label").alias("var_obs")]
    for model in MODELS:
        error = F.col(model) - F.col("label")
        exprs.extend([F.avg(F.abs(error)).alias(f"{model}_mae"),
                      F.avg(error * error).alias(f"{model}_mse"),
                      F.avg(error).alias(f"{model}_bias")])
    rows = []
    for item in predictions.groupBy(*group).agg(*exprs).orderBy(*group).collect():
        for model in MODELS:
            mse = item[f"{model}_mse"]
            rows.append({**{k: item[k] for k in group}, "model": model, "n": item["n"],
                         "mae": item[f"{model}_mae"], "rmse": math.sqrt(mse),
                         "r2": 1 - mse / item["var_obs"] if item["var_obs"] > 0 else None,
                         "bias": item[f"{model}_bias"]})
    return rows


def select_model(validation_metrics):
    if {r["split"] for r in validation_metrics} != {"validation"}:
        raise ValueError("La selección requiere exclusivamente métricas de validación.")
    return min(validation_metrics, key=lambda row: (row["rmse"], row["mae"], row["model"]))["model"]


def portable_tree(node):
    if node.numDescendants() == 0:
        return {"value": node.prediction()}
    split = node.split()
    return {"feature": FEATURES[split.featureIndex()], "threshold": split.threshold(),
            "left": portable_tree(node.leftChild()), "right": portable_tree(node.rightChild())}


def as_records(rows):
    return [r.asDict() for r in rows]


def write_csv(path, records):
    if not records:
        raise ValueError(f"No hay filas para {path}")
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False, default=str) + "\n",
                    encoding="utf-8")


def run(spark, input_path, out, master):
    start = time.perf_counter()
    raw = read_input(spark, input_path).cache()
    quality = raw.agg(F.count("*").alias("n"),
                      F.countDistinct("site_id", "date").alias("keys"),
                      F.min("date").alias("first"), F.max("date").alias("last"),
                      *[F.count(F.when(F.col(c).isNull() | F.isnan(c), 1)).alias("missing_" + c)
                        for c in ["latitude", "longitude", *WEATHER]]).first().asDict()
    if quality["n"] != quality["keys"] or not quality["n"]:
        raise ValueError("Las claves (site_id,date) deben ser únicas, completas y no vacías.")
    if quality["first"] < date(2015, 1, 1) or quality["last"] > date(2024, 12, 31):
        raise ValueError("El conjunto está fuera del período declarado, 2015 a 2024.")
    named_stats = []
    for field in WEATHER:
        named_stats.extend([F.min(field).alias(f"{field}_min"), F.avg(field).alias(f"{field}_mean"),
                            F.max(field).alias(f"{field}_max")])
    eda_sites = as_records(raw.groupBy("site_id").agg(F.count("*").alias("n"),
                           F.min("date").alias("first"), F.max("date").alias("last"),
                           *named_stats).orderBy("site_id").collect())
    monthly = as_records(raw.withColumn("month", F.date_format("date", "yyyy-MM"))
                         .groupBy("site_id", "month").agg(F.avg("tmax").alias("mean_tmax"),
                         F.count("tmax").alias("observed_days")).orderBy("site_id", "month").collect())
    assembled = VectorAssembler(inputCols=FEATURES, outputCol="features").transform(features(raw))
    frame = assembled.repartition(4, "site_id", "date").sortWithinPartitions("site_id", "date").cache()
    splits = as_records(frame.groupBy("split").agg(F.count("*").alias("n"),
                        F.min("target_date").alias("first_target"), F.max("target_date").alias("last_target"),
                        F.countDistinct("site_id").alias("sites")).orderBy("first_target").collect())
    if [r["split"] for r in splits] != ["train", "validation", "test"]:
        raise ValueError(f"No se pueden verificar las tres particiones cronológicas. {splits}")
    train = frame.where("split = 'train'")
    fit_times = {}
    tick = time.perf_counter()
    linear = LinearRegression(featuresCol="features", labelCol="label",
                              predictionCol="lineal", **LINEAR_SETTINGS).fit(train)
    fit_times["lineal"] = time.perf_counter() - tick
    tick = time.perf_counter()
    tree = DecisionTreeRegressor(featuresCol="features", labelCol="label",
                                 predictionCol="arbol", **TREE_SETTINGS).fit(train)
    fit_times["arbol"] = time.perf_counter() - tick
    def predict(split):
        subset = frame.where(F.col("split") == split)
        return (tree.transform(linear.transform(subset)).withColumn("persistencia", F.col("tmax"))
                .select("site_id", "date", "target_date", "split", "label", *MODELS).cache())
    validation = predict("validation")
    validation_scores = metrics(validation, ["split"])
    winner = select_model(validation_scores)
    test = predict("test")
    test_scores = metrics(test, ["split"])
    all_predictions = validation.unionByName(test)
    by_site = metrics(all_predictions, ["split", "site_id"])
    predictions = as_records(all_predictions.orderBy("target_date", "site_id").collect())
    interpretation = {"features": FEATURES, "linear_settings": LINEAR_SETTINGS, "tree_settings": TREE_SETTINGS,
                      "linear_intercept": linear.intercept, "linear_coefficients": dict(zip(FEATURES, linear.coefficients.toArray().tolist())),
                      "tree_depth": tree.depth, "tree_nodes": tree.numNodes,
                      "tree_importance": dict(zip(FEATURES, tree.featureImportances.toArray().tolist())),
                      "tree": portable_tree(tree._java_obj.rootNode())}
    summary = {"source_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
               "utc_run": datetime.now(timezone.utc).isoformat(), "spark_version": spark.version,
               "python": platform.python_version(), "master": spark.sparkContext.master,
               "application_id": spark.sparkContext.applicationId, "shuffle_partitions": 4,
               "selection": "minimum validation RMSE, then MAE, then model name; fixed train fit",
               "winner": winner, "seed_tree": SEED, "raw": quality, "splits": splits,
               "n_excluded_from_supervision": quality["n"] - sum(r["n"] for r in splits),
               "metrics": validation_scores + test_scores, "fit_seconds": fit_times,
               "pipeline_seconds_excluding_session_and_export": time.perf_counter() - start}
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "predictions.csv", predictions)
    write_csv(out / "metrics_by_site.csv", by_site)
    write_csv(out / "eda_sites.csv", eda_sites)
    write_csv(out / "eda_monthly.csv", monthly)
    save_json(out / "models.json", interpretation)
    save_json(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/weather_daily.csv")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--master", default=os.getenv("SPARK_PROJECT_MASTER", "local[2]"))
    parser.add_argument("--event-log-dir", default=os.getenv("SPARK_PROJECT_EVENT_LOG"))
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(f"No se encontró el CSV: {args.input}")
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("usa un directorio de resultados vacío o nuevo para conservar las ejecuciones anteriores")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    cache = ROOT / ".cache" / "spark-ml"
    cache.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(dir=cache))
    spark = spark_session(args.master, scratch, args.event_log_dir)
    try:
        with tempfile.TemporaryDirectory(dir=args.output.parent, prefix=".ml-export-") as staging:
            result = Path(staging) / "completed"
            summary = run(spark, args.input, result, args.master)
            if args.output.exists():
                for saved in result.iterdir():
                    saved.replace(args.output / saved.name)
            else:
                result.rename(args.output)
        print(json.dumps({"winner": summary["winner"], "splits": summary["splits"], "metrics": summary["metrics"]},
                         ensure_ascii=False, default=str))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
