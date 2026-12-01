"""Adquiere y valida el reanálisis diario NASA POWER para seis puntos de La Libertad."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
START = date(2015, 1, 1)
END = date(2024, 12, 31)
ENDPOINT = "https://power.larc.nasa.gov/api/temporal/daily/point"

# Coordenadas del cuadro 1.4 de INEI, Compendio Estadístico La Libertad 2025.
SITES = (
    ("cascas", "Cascas", "interior", -(7 + 28 / 60 + 46 / 3600), -(78 + 49 / 60 + 11 / 3600)),
    ("chepen", "Chepén", "costa", -(7 + 13 / 60 + 39 / 3600), -(79 + 25 / 60 + 46 / 3600)),
    ("huamachuco", "Huamachuco", "interior", -(7 + 48 / 60 + 40 / 3600), -(78 + 2 / 60 + 48 / 3600)),
    ("otuzco", "Otuzco", "interior", -(7 + 54 / 60 + 8 / 3600), -(78 + 33 / 60 + 56 / 3600)),
    ("tayabamba", "Tayabamba", "interior", -(8 + 16 / 60 + 30 / 3600), -(77 + 17 / 60 + 46 / 3600)),
    ("trujillo", "Trujillo", "costa", -(8 + 6 / 60), -(79 + 1 / 60 + 50 / 3600)),
)
PARAMETERS = {
    "tmax": ("T2M_MAX", "C", -90.0, 60.0),
    "tmin": ("T2M_MIN", "C", -90.0, 60.0),
    "precip": ("PRECTOTCORR", "mm/day", 0.0, math.inf),
    "humidity": ("RH2M", "%", 0.0, 100.0),
    "wind": ("WS2M", "m/s", 0.0, math.inf),
}
FIELDS = ("site_id", "date", "latitude", "longitude", *PARAMETERS)
# Preferencia de nombres para las dos consultas que devolvieron las mismas series.
EXCLUDED_DUPLICATES = {"otuzco": "trujillo"}


def request_url(latitude, longitude):
    query = {
        "parameters": ",".join(spec[0] for spec in PARAMETERS.values()),
        "community": "AG",
        "longitude": f"{longitude:.6f}",
        "latitude": f"{latitude:.6f}",
        "start": START.strftime("%Y%m%d"),
        "end": END.strftime("%Y%m%d"),
        "format": "JSON",
        "time-standard": "UTC",
    }
    return f"{ENDPOINT}?{urlencode(query)}"


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Clave JSON repetida: {key}")
        result[key] = value
    return result


def calendar():
    return tuple(START + timedelta(days=offset) for offset in range((END - START).days + 1))


def validate_response(body, latitude, longitude, days):
    doc = json.loads(body, object_pairs_hook=unique_object)
    header = doc["header"]
    if header["time_standard"] != "UTC" or "MERRA2" not in header["sources"]:
        raise ValueError("Origen o convención temporal inesperada")
    expected_dates = {day.strftime("%Y%m%d") for day in days}
    if [header["start"], header["end"]] != [days[0].strftime("%Y%m%d"), days[-1].strftime("%Y%m%d")]:
        raise ValueError("Intervalo de la respuesta distinto del solicitado")
    coordinates = doc["geometry"]["coordinates"]
    if (
        doc["geometry"]["type"] != "Point"
        or len(coordinates) < 2
        or not math.isclose(coordinates[0], longitude, rel_tol=0, abs_tol=0.001)
        or not math.isclose(coordinates[1], latitude, rel_tol=0, abs_tol=0.001)
    ):
        raise ValueError(f"Coordenadas {coordinates} no corresponden a la solicitud {(longitude, latitude)}")
    series = doc["properties"]["parameter"]
    for parameter, unit, _, _ in PARAMETERS.values():
        if doc["parameters"][parameter]["units"] != unit:
            raise ValueError(f"Unidad inesperada para {parameter}")
        if series[parameter].keys() != expected_dates:
            raise ValueError(f"Cobertura temporal incompleta o inesperada para {parameter}")
    return doc


def clean_value(value, fill, lower, upper):
    if value is None or value == fill:
        return None, "fill"
    if type(value) not in (int, float) or not math.isfinite(value) or not lower <= value <= upper:
        return None, "invalid"
    return value, None


def normalize(site, doc, days):
    site_id, _, _, latitude, longitude = site
    series = doc["properties"]["parameter"]
    fill = doc["header"]["fill_value"]
    rows = []
    counts = {column: Counter({"fill": 0, "invalid": 0, "inconsistent": 0}) for column in PARAMETERS}
    for day in days:
        values = {}
        source_date = day.strftime("%Y%m%d")
        for column, (parameter, _, lower, upper) in PARAMETERS.items():
            values[column], reason = clean_value(series[parameter][source_date], fill, lower, upper)
            if reason:
                counts[column][reason] += 1
        if values["tmin"] is not None and values["tmax"] is not None and values["tmin"] > values["tmax"]:
            for column in ("tmin", "tmax"):
                values[column] = None
                counts[column]["inconsistent"] += 1
        rows.append((site_id, day.isoformat(), f"{latitude:.6f}", f"{longitude:.6f}", *values.values()))
    return rows, counts


def digest(body):
    return hashlib.sha256(body).hexdigest()


def atomic_write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(body)
        temporary = Path(stream.name)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def build(download=False, check=False):
    days = calendar()
    all_rows = []
    sources = []
    tmax_fingerprints = set()
    raw_series_digests = {}
    for site in SITES:
        site_id, name, zone, latitude, longitude = site
        url = request_url(latitude, longitude)
        path = RAW / f"{site_id}.json"
        if path.exists():
            body = path.read_bytes()
        elif download:
            request = Request(url, headers={"User-Agent": "Proyecto-UPAO-datos/1.0"})
            with urlopen(request, timeout=90) as response:
                body = response.read()
            validate_response(body, latitude, longitude, days)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(body)
        else:
            raise FileNotFoundError(f"Falta {path.relative_to(ROOT)}. Ejecuta con --download.")
        doc = validate_response(body, latitude, longitude, days)
        rows, counts = normalize(site, doc, days)
        tmax_index = FIELDS.index("tmax")
        fingerprint = digest(json.dumps([row[tmax_index] for row in rows]).encode())
        raw_series = doc["properties"]["parameter"]
        raw_series_digests[site_id] = digest(json.dumps(raw_series, sort_keys=True).encode())
        if site_id not in EXCLUDED_DUPLICATES:
            if fingerprint in tmax_fingerprints:
                raise ValueError(f"Serie diaria de Tmax repetida para {site_id}")
            tmax_fingerprints.add(fingerprint)
            all_rows.extend(rows)
        sources.append(
            {
                "site_id": site_id,
                "name": name,
                "geographic_group": zone,
                "request_latitude": round(latitude, 6),
                "request_longitude": round(longitude, 6),
                "response_coordinates": doc["geometry"]["coordinates"],
                "reference_native_grid_center_approx": [
                    round(latitude / 0.5) * 0.5,
                    round(longitude / 0.625) * 0.625,
                ],
                "url": url,
                "raw_path": path.relative_to(ROOT).as_posix(),
                "raw_sha256": digest(body),
                "raw_values_sha256": raw_series_digests[site_id],
                "tmax_series_sha256": fingerprint,
                "included": site_id not in EXCLUDED_DUPLICATES,
                "excluded_duplicate_of": EXCLUDED_DUPLICATES.get(site_id),
                "source_header": doc["header"],
                "source_parameters": doc["parameters"],
                "source_messages": doc["messages"],
                "rows": len(rows),
                "quality_flags": counts,
            }
        )
        print(f"{site_id}: {len(rows)} fechas; SHA-256 {sources[-1]['raw_sha256']}", flush=True)

    for duplicate, retained in EXCLUDED_DUPLICATES.items():
        if raw_series_digests[duplicate] != raw_series_digests[retained]:
            raise ValueError(f"Reevaluar exclusión: {duplicate} y {retained} ya no coinciden")

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(all_rows)
    csv_body = output.getvalue().encode("utf-8")
    manifest = {
        "dataset": "NASA POWER Daily Point",
        "time_standard": "UTC",
        "raw_sites": len(sources),
        "normalized_sites": len(tmax_fingerprints),
        "data_period": [START.isoformat(), END.isoformat()],
        "normalization": "No se imputan faltantes. Se conservan todas las fechas y se dejan vacías las celdas inválidas.",
        "normalized_path": (PROCESSED / "weather_daily.csv").relative_to(ROOT).as_posix(),
        "normalized_rows": len(all_rows),
        "normalized_sha256": digest(csv_body),
        "quality_totals": {
            column: {
                reason: sum(site["quality_flags"][column][reason] for site in sources if site["included"])
                for reason in ("fill", "invalid", "inconsistent")
            }
            for column in PARAMETERS
        },
        "sites": sources,
    }
    manifest_body = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    outputs = ((PROCESSED / "weather_daily.csv", csv_body), (ROOT / "data" / "manifest.json", manifest_body))
    for path, body in outputs:
        if check:
            if not path.exists() or path.read_bytes() != body:
                raise ValueError(f"Verificación de bytes fallida: {path.relative_to(ROOT)}")
        else:
            atomic_write(path, body)
    print(f"OK: {len(all_rows)} filas y {len(tmax_fingerprints)} series distintas. CSV SHA-256 {digest(csv_body)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download", action="store_true", help="Descarga solo las respuestas originales que falten.")
    mode.add_argument("--check", action="store_true", help="Compara los archivos existentes con una reconstrucción en memoria.")
    args = parser.parse_args()
    build(download=args.download, check=args.check)
