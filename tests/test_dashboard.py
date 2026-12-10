import hashlib
import io
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from scripts.generar_dashboard import benchmarks, dashboard_data


ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
SPREADSHEET = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class DashboardTest(unittest.TestCase):
    @unittest.skipUnless(NODE, "Node.js permite ejecutar el exportador del dashboard")
    def test_excel_explains_the_selected_data(self):
        rows = dashboard_data(ROOT / "artifacts/modelo_cluster/resultados")["points"]["chepen"][-30:]
        exporter = r"""
const fs = require("node:fs"), vm = require("node:vm");
const createWorkbook = vm.runInNewContext(fs.readFileSync("dashboard/exportar_excel.js", "utf8") +
  "\npredictionWorkbook", {Blob, TextEncoder});
const rows = JSON.parse(fs.readFileSync(0, "utf8"));
createWorkbook(rows, "Chepén", "Árbol CART", "Últimos 30 días", 4).arrayBuffer()
  .then(bytes => process.stdout.write(Buffer.from(bytes)));
"""
        downloaded = subprocess.run([NODE, "-e", exporter], cwd=ROOT, input=json.dumps(rows).encode(),
                                    capture_output=True, check=True).stdout
        with ZipFile(io.BytesIO(downloaded)) as workbook:
            self.assertIsNone(workbook.testzip())
            manifest = ElementTree.fromstring(workbook.read("xl/workbook.xml"))
            self.assertEqual([sheet.attrib["name"] for sheet in manifest.findall(".//s:sheet", SPREADSHEET)],
                             ["Resumen", "Datos diarios"])
            summary = ElementTree.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
            data = ElementTree.fromstring(workbook.read("xl/worksheets/sheet2.xml"))

        def cell(sheet, reference, kind="is/s:t"):
            return sheet.find(f".//s:c[@r='{reference}']/s:{kind}", SPREADSHEET).text

        self.assertEqual(cell(summary, "B4"), "Chepén")
        self.assertEqual(cell(summary, "B5"), "Últimos 30 días")
        self.assertEqual(cell(summary, "B6"), "02/12/2024 al 31/12/2024")
        self.assertEqual(cell(summary, "B7", "v"), "30")
        self.assertEqual(cell(summary, "B8"), "Árbol CART")
        self.assertIn("26 °C", cell(summary, "B14"))
        self.assertEqual(cell(data, "D1"), "Temperatura pronosticada (°C)")
        self.assertEqual(data.find("s:autoFilter", SPREADSHEET).attrib["ref"], "A1:E31")
        errors = [abs(row[1] - row[4]) for row in rows]
        self.assertAlmostEqual(float(cell(summary, "B9", "v")), sum(errors) / len(rows))
        self.assertAlmostEqual(float(cell(data, "D2", "v")), rows[0][4])
        self.assertAlmostEqual(float(cell(data, "E31", "v")), errors[-1])

    def test_audited_snapshot(self):
        data = dashboard_data(ROOT / "artifacts/modelo_cluster/resultados")
        self.assertEqual(data["rows"], 18265)
        self.assertEqual(len(data["points"]), 5)
        self.assertTrue(all(len(rows) == 731 for rows in data["points"].values()))
        self.assertEqual(sum(data["tasks"].values()), 201)
        self.assertEqual(data["stages"], 51)
        self.assertEqual(data["fault"]["checksum"], 4999950000)
        lineal = next(row for row in data["metrics"] if row["model"] == "lineal")
        self.assertEqual(lineal["n"], 3655)
        self.assertAlmostEqual(lineal["rmse"], 1.49535, places=5)
        warm = next(row for row in data["regimes"] if row["model"] == "lineal" and
                    row["group"] == "at_or_above_site_p90")
        self.assertEqual(warm["n"], 808)

    def test_map_uses_only_audited_cells(self):
        data = dashboard_data(ROOT / "artifacts/modelo_cluster/resultados")
        manifest = json.loads((ROOT / "data/manifest.json").read_bytes())
        expected = {
            site["site_id"]: [site["request_latitude"], site["request_longitude"]]
            for site in manifest["sites"] if site["included"]
        }
        self.assertEqual(data["locations"], expected)
        self.assertEqual(data["locations"].keys(), data["points"].keys())

    def test_cloud_cannot_mix_different_checksums(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for index in (1, 2):
                record = {"workloads": [{"rows": 100, "checksum": index, "median_seconds": 1, "seconds": [1]}]}
                (root / str(index)).write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "mismos resultados"):
                benchmarks({"local[1]": root / "1", "local[2]": root / "2"})

    def test_snapshot_hash(self):
        path = ROOT / "data/processed/weather_daily.csv"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "3e1bdfc3950101b52bc219fc5a44be7648e4d1c9f78ccaee96c5242248017ced")

    def test_kaggle_uses_the_audited_protocol(self):
        cloud = ROOT / "artifacts/kaggle"
        reference = json.loads((ROOT / "artifacts/modelo_cluster/resultados/summary.json").read_bytes())
        model = json.loads((cloud / "metricas_kaggle.json").read_bytes())
        resources = json.loads((cloud / "recursos.json").read_bytes())
        self.assertEqual(resources["cpu_disponibles"], 4)
        self.assertEqual(model["master"], "local[4]")
        for field in ("source_sha256", "splits", "winner"):
            self.assertEqual(model[field], reference[field])
        self.assertEqual(len(model["metrics"]), len(reference["metrics"]))
        for a, b in zip(model["metrics"], reference["metrics"]):
            self.assertEqual((a["model"], a["split"], a["n"]), (b["model"], b["split"], b["n"]))
            for measure in ("mae", "rmse", "r2", "bias"):
                self.assertAlmostEqual(a[measure], b[measure], places=8)


if __name__ == "__main__":
    unittest.main()
