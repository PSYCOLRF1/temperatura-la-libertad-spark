"""Pruebas focalizadas del contrato meteorológico y su procedencia."""

import csv
import hashlib
import json
import unittest
from collections import Counter
from datetime import date

from scripts import obtener_datos as weather


class DatasetTests(unittest.TestCase):
    def test_published_snapshot(self):
        manifest = json.loads((weather.ROOT / "data/manifest.json").read_bytes())
        for source in manifest["sites"]:
            body = (weather.ROOT / source["raw_path"]).read_bytes()
            self.assertEqual(source["raw_sha256"], hashlib.sha256(body).hexdigest())
        paths = {source["site_id"]: source for source in manifest["sites"]}
        self.assertFalse(paths["otuzco"]["included"])
        self.assertEqual(paths["otuzco"]["excluded_duplicate_of"], "trujillo")
        self.assertEqual(paths["otuzco"]["raw_values_sha256"], paths["trujillo"]["raw_values_sha256"])

        normalized = weather.ROOT / manifest["normalized_path"]
        self.assertEqual(manifest["normalized_sha256"], hashlib.sha256(normalized.read_bytes()).hexdigest())
        with normalized.open(encoding="utf-8", newline="") as handle:
            table = csv.DictReader(handle)
            self.assertEqual(table.fieldnames, list(weather.FIELDS))
            rows = list(table)
        keys = {(row["site_id"], row["date"]) for row in rows}
        self.assertEqual(len(rows), len(keys))
        self.assertEqual(len(rows), 18_265)
        expected_sites = {s["site_id"] for s in manifest["sites"] if s["included"]}
        self.assertEqual(Counter(site for site, _ in keys), {site: 3_653 for site in expected_sites})
        self.assertEqual(keys, {(site, day.isoformat()) for site in expected_sites for day in weather.calendar()})
        self.assertTrue(all(all(row[column] for column in weather.PARAMETERS) for row in rows))

    def test_out_of_range_and_fill_values_remain_empty(self):
        site = weather.SITES[0]
        series = {spec[0]: {"20150101": value} for spec, value in zip(
            weather.PARAMETERS.values(), (4.0, 5.0, -999.0, 101.0, 3.1)
        )}
        fixture = {"properties": {"parameter": series}, "header": {"fill_value": -999.0}}
        rows, counts = weather.normalize(site, fixture, (date(2015, 1, 1),))
        self.assertEqual(rows[0][4:], (None, None, None, None, 3.1))
        self.assertEqual(counts["tmax"]["inconsistent"], 1)
        self.assertEqual(counts["tmin"]["inconsistent"], 1)
        self.assertEqual(counts["precip"]["fill"], 1)
        self.assertEqual(counts["humidity"]["invalid"], 1)

    def test_api_coordinate_rounding_and_bad_coordinate(self):
        site_id, _, _, lat, lon = weather.SITES[0]
        original = (weather.RAW / f"{site_id}.json").read_bytes()
        doc = weather.validate_response(original, lat, lon, weather.calendar())
        self.assertEqual(len(doc["geometry"]["coordinates"]), 3)
        with self.assertRaisesRegex(ValueError, "Coordenadas"):
            weather.validate_response(original, lat + 0.01, lon, weather.calendar())

    def test_duplicate_json_key_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Clave JSON repetida"):
            weather.unique_object([("20150101", 1.0), ("20150101", 2.0)])


if __name__ == "__main__":
    unittest.main()
