"""Ejecuta una comparación reproducible de Spark y extrae evidencia de las tareas."""

import argparse
import json
import os
from pathlib import Path
from statistics import median
import sys
import time

from pyspark.sql import SparkSession, functions as F
from trazas_spark import event_summary


def initialize(master):
    host = os.environ.get("SPARK_LOCAL_IP", "127.0.0.1")
    os.environ.setdefault("SPARK_LOCAL_IP", host)
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    spark = (
        SparkSession.builder.master(master).appName("LaLibertad-medicion")
        .config("spark.driver.host", host)
        .config("spark.driver.bindAddress", host)
        .config("spark.driver.memory", "1g")
        .config("spark.executor.memory", "640m")
        .config("spark.executor.cores", "1")
        .config("spark.cores.max", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.adaptive.enabled", "false")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.io.compression.codec", "lzf")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    return spark


def run_aggregation(spark, size):
    value = F.pmod(F.xxhash64("id", F.lit(42)), F.lit(1_000_003))
    data = spark.range(size, numPartitions=8).select((F.col("id") % 64).alias("group"), value.alias("v"))
    result = data.groupBy("group").agg(F.count("*").alias("n"), F.sum("v").alias("total")).collect()
    return {"rows": sum(row.n for row in result), "groups": len(result), "checksum": sum(row.total for row in result)}


def run_fault_probe(spark, ready):
    from pyspark import TaskContext

    def slow_add(values):
        attempt = TaskContext.get().attemptNumber()
        if attempt == 0:
            Path(ready).touch()
            time.sleep(12)
        yield sum(values)

    size = 100_000
    total = spark.sparkContext.parallelize(range(size), 4).mapPartitions(slow_add).sum()
    expected = size * (size - 1) // 2
    if total != expected:
        raise AssertionError(f"Fallo de integridad tras reintento: {total} != {expected}")
    return {"rows": size, "checksum": total, "expected": expected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", default=os.environ.get("SPARK_PROJECT_MASTER", "local[2]"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sizes", type=int, nargs="+", default=[100_000, 2_000_000, 12_000_000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--fault-probe", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1 or min(args.sizes) < 64:
        parser.error("se requiere al menos una repetición y 64 filas por volumen")
    ready = os.environ.get("SPARK_FAULT_READY")
    if args.fault_probe and not ready:
        parser.error("la prueba de fallo requiere ejecutar_cluster.py --inject-failure")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    summary_path = output / "summary.json"
    if summary_path.exists():
        parser.error("usa una carpeta de resultados nueva")
    spark = initialize(args.master)
    trace = spark.sparkContext.getConf().get("spark.project.tracePath")
    record = {"master": args.master, "spark": spark.version}
    try:
        if args.fault_probe:
            record["fault_probe"] = run_fault_probe(spark, ready)
        else:
            run_aggregation(spark, 25_000)
            record["workloads"] = []
            for size in args.sizes:
                elapsed = []
                for _ in range(args.repeats):
                    start = time.perf_counter()
                    result = run_aggregation(spark, size)
                    elapsed.append(time.perf_counter() - start)
                    assert result["rows"] == size and result["groups"] == 64
                record["workloads"].append({
                    **result, "seconds": elapsed, "median_seconds": median(elapsed),
                })
    finally:
        spark.stop()
    if trace:
        record["events"] = event_summary(Path(trace))
    summary_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record))


if __name__ == "__main__":
    main()
