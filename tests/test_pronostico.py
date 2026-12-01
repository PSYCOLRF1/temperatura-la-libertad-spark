"""Pruebas focalizadas del contrato temporal, las métricas y la selección."""

import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import pyarrow as pa
from pyspark.sql import functions as F
from src.pronostico import ROOT, features, metrics, select_model, spark_session, target_split


class TemporalContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = ROOT / ".cache" / "test-ml"
        scratch.mkdir(parents=True, exist_ok=True)
        cls.spark = spark_session("local[2]", Path(tempfile.mkdtemp(dir=scratch)))

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_strict_windows_sites_target_and_future_perturbation(self):
        records = []
        for site, offset in (("A", 0), ("B", 100)):
            for day in range(1, 20):
                if site == "A" and day == 9:
                    continue
                records.append({"site_id": site, "date": date(2022, 1, day),
                                "latitude": -8., "longitude": -78., "tmax": float(day + offset),
                                "tmin": 2., "humidity": 70., "precip": 0., "wind": 1.})
        raw = self.spark.createDataFrame(pa.Table.from_pylist(records))
        clear = {(r.site_id, r.date.day): r for r in features(raw).collect()}
        self.assertEqual({d for s, d in clear if s == "A"}, {7, 16, 17, 18})
        self.assertEqual({d for s, d in clear if s == "B"}, set(range(7, 19)))
        self.assertEqual(clear["B", 8].tmax_lag1, 107)
        self.assertEqual(clear["B", 8].tmax_mean7, 105)
        for r in clear.values():
            self.assertEqual(r.target_date, r.date + timedelta(days=1))
        tomorrow = F.col("date") == F.lit(date(2022, 1, 9))
        perturbed = raw.withColumn("tmax", F.when(tomorrow, F.lit(999.)).otherwise(F.col("tmax")))
        changed = features(perturbed).where("site_id = 'B' AND date = '2022-01-08'").first()
        self.assertEqual(changed.label, 999)
        self.assertEqual({k: v for k, v in changed.asDict().items() if k != "label"},
                         {k: v for k, v in clear["B", 8].asDict().items() if k != "label"})

    def test_cutoffs_by_target_date(self):
        dates = [date(2021, 12, 31), date(2022, 1, 1), date(2022, 12, 31), date(2023, 1, 1)]
        data = self.spark.createDataFrame(pa.table({"target_date": dates}))
        rows = data.select("target_date", target_split(F.col("target_date")).alias("split"))
        self.assertEqual([r.split for r in rows.orderBy("target_date").collect()],
                         ["train", "validation", "validation", "test"])

    def test_metrics_from_known_errors(self):
        values = {"split": ["validation"] * 2, "label": [0., 2.], "persistencia": [1., 2.],
                  "lineal": [0., 2.], "arbol": [-2., 4.]}
        scores = metrics(self.spark.createDataFrame(pa.table(values)), ["split"])
        baseline = next(r for r in scores if r["model"] == "persistencia")
        self.assertEqual(baseline["n"], 2)
        self.assertAlmostEqual(baseline["mae"], .5)
        self.assertAlmostEqual(baseline["rmse"], math.sqrt(.5))
        self.assertAlmostEqual(baseline["r2"], .5)
        self.assertAlmostEqual(baseline["bias"], .5)
        self.assertEqual(select_model(scores), "lineal")
        with self.assertRaisesRegex(ValueError, "validación"):
            select_model([{**r, "split": "test"} for r in scores])


if __name__ == "__main__":
    unittest.main()
