# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Fetch Strasbourg-Kehl boundaries and district values.

One cross-border city in two countries. Strasbourg contributes the 20
quartiers elus of the Eurometropole's socle d'indicateurs
socio-demographiques (workbooks for 2021 and 2022, one sheet per district,
values from the INSEE census as the Eurometropole publishes them). Kehl
contributes the Kernstadt and its 10 Ortsteile: boundaries from
OpenStreetMap (municipality relation 452979 and its 10 subarea relations;
the Kernstadt is the municipality minus the Ortsteile, and includes
Sundheim, which has no relation of its own), values from the Destatis
Zensus 2022 100 m grids aggregated by cell centroid (census of
15 May 2022, so Kehl has 2022 values only).

Writes:
  city_workspaces/strasbourg-kehl/spatial/boundaries/quartiers.geojson
  city_workspaces/strasbourg-kehl/spatial/district_values.csv

Downloads are cached under .cache/strasbourg-kehl/. Run with a Python
that has openpyxl, shapely 2 or newer and pyproj (the spatial steps in
docs/technical.md need the same). Values are never invented: Strasbourg
figures are the workbook totals as published (rounded to one decimal),
Kehl figures are sums of published grid cells, areas are geodesic areas
of the boundary geometry.

  python3 tools/fetch_strasbourg_kehl.py
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "strasbourg-kehl"
WORKSPACE = ROOT / "city_workspaces" / "strasbourg-kehl" / "spatial"
UA = {"User-Agent": "urban-observatory-fetch/1.0 (Strasbourg-Kehl city build)"}

QUARTIERS_URL = (
    "https://data.strasbourg.eu/api/explore/v2.1/catalog/datasets/"
    "quartiers_elus_2020/exports/geojson"
)
SOCLE_URLS = {
    "2021": "https://sig.strasbourg.eu/datastrasbourg/socle_indicateurs_quartiers_elus_2021/socle_indicateurs_QuartiersElus_2021_OD.xlsx",
    "2022": "https://sig.strasbourg.eu/datastrasbourg/socle_indicateurs_quartiers_elus_2022/socle_indicateurs_socio_demo_QuartiersElus_2022_OD.xlsx",
}
KEHL_LOOKUP_URL = (
    "https://nominatim.openstreetmap.org/lookup?osm_ids="
    "R452979,R10180634,R10180635,R6008190,R17747858,R8812718,R10180638,"
    "R10180633,R8812709,R10180636,R10180637&polygon_geojson=1&format=jsonv2"
)
ZENSUS_POP_URL = "https://www.destatis.de/static/DE/zensus/gitterdaten/Zensus2022_Bevoelkerungszahl.zip"
ZENSUS_HH_URL = "https://www.destatis.de/static/DE/zensus/gitterdaten/Zensus2022_Groesse_des_privaten_Haushalts_in_Gitterzellen.zip"

# Strasbourg district (ODS districtcode) -> Arabic name. The English name is the
# official French name, as Amsterdam uses the Dutch names.
STRASBOURG_AR = {
    "SQ_101": "بورس كروتناو",
    "SQ_102": "كروننبورغ الشمالي",
    "SQ_103": "كروننبورغ الجنوبي",
    "SQ_104": "إلساو",
    "SQ_105": "إسبلاناد",
    "SQ_106": "المحطة",
    "SQ_107": "غراند إيل",
    "SQ_108": "أوتبيير",
    "SQ_109": "كونيغشوفن",
    "SQ_110": "مينو",
    "SQ_111": "مونتاني فيرت",
    "SQ_112": "نودورف موساو",
    "SQ_113": "نويهوف الشمالي",
    "SQ_114": "نويهوف الجنوبي",
    "SQ_115": "أورانجري مجلس الخمسة عشر",
    "SQ_116": "ميناء الراين",
    "SQ_117": "بوتري هوهبرغ",
    "SQ_118": "روبرتسو سيتي دوليل",
    "SQ_119": "روبرتسو فاكن",
    "SQ_120": "تريبونال كونتاد",
}

# Kehl districts: OSM relation id -> (district id, name, Arabic name).
# KH01, the Kernstadt, is relation 452979 minus the ten subareas.
KEHL_SUBAREAS = {
    10180634: ("KH02", "Auenheim", "أوينهايم"),
    10180635: ("KH03", "Bodersweier", "بودرسفاير"),
    6008190: ("KH04", "Goldscheuer", "غولدشوير"),
    17747858: ("KH05", "Hohnhurst", "هوهنهورست"),
    8812718: ("KH06", "Kork", "كورك"),
    10180638: ("KH07", "Leutesheim", "لويتشهايم"),
    10180633: ("KH08", "Neumühl", "نويمول"),
    8812709: ("KH09", "Odelshofen", "أودلشوفن"),
    10180636: ("KH10", "Querbach", "كويرباخ"),
    10180637: ("KH11", "Zierolshofen", "تسيرولشوفن"),
}
KEHL_MUNICIPALITY = 452979
KERNSTADT = ("KH01", "Kernstadt", "كيرنشتات")


def download(url: str, name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req) as res, open(path, "wb") as fh:
            fh.write(res.read())
    return path


def norm(text: str) -> str:
    """Loose key for matching a district name to a workbook sheet name."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def socle_values(path: Path) -> dict[str, dict[str, float]]:
    """{sheet name: {Population, Menages}} from one socle workbook.

    Each sheet repeats a header row (column C is "IRIS") naming the IRIS
    columns, then a "TOTAL <district>" column, then the Strasbourg column.
    The label rows sit in column C; the district figure is the TOTAL cell.
    """
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out = {}
    for sheet in wb.sheetnames:
        if not sheet.startswith("Q "):
            continue
        grid = {}
        for i, row in enumerate(
            wb[sheet].iter_rows(min_row=1, max_row=340, max_col=30), 1
        ):
            grid[i] = [c.value for c in row]
        header_row = next(i for i, r in grid.items() if r[2] == "IRIS")
        header = grid[header_row]
        total_col = next(
            j
            for j, v in enumerate(header)
            if isinstance(v, str) and v.strip().upper().startswith("TOTAL")
        )
        assert isinstance(header[total_col + 1], str) and (
            header[total_col + 1].strip() == "Strasbourg"
        ), f"{sheet}: no Strasbourg column after the TOTAL column"
        vals = {}
        for r in grid.values():
            if r[2] in ("Population", "Ménages"):
                vals[r[2]] = float(r[total_col])
        assert set(vals) == {"Population", "Ménages"}, f"{sheet}: labels missing"
        out[sheet] = vals
    return out


def zensus_cells(zip_path: Path, member: str, value_col: str, bbox3035):
    """Yield (x, y, value) for the 100 m cells inside an EPSG:3035 bbox.

    Streams the nationwide CSV inside the zip; nothing else is extracted.
    Non-numeric values (suppressed cells) are skipped and counted.
    """
    xmin, ymin, xmax, ymax = bbox3035
    skipped = 0
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig")
            for row in csv.DictReader(text, delimiter=";"):
                x, y = float(row["x_mp_100m"]), float(row["y_mp_100m"])
                if not (xmin - 150 <= x <= xmax + 150 and ymin - 150 <= y <= ymax + 150):
                    continue
                try:
                    value = int(row[value_col])
                except (TypeError, ValueError):
                    skipped += 1
                    continue
                yield x, y, value
    if skipped:
        print(f"  note: {skipped} cells in the window had no numeric {value_col}")


def main():
    from pyproj import Geod, Transformer
    from shapely.geometry import Point, shape
    from shapely.ops import unary_union
    from shapely.prepared import prep

    geod = Geod(ellps="WGS84")

    def area_m2(geom) -> float:
        area, _ = geod.geometry_area_perimeter(geom)
        return abs(area)

    features = []  # (district id, name_en, name_ar, borough_en, borough_ar, geometry)
    rows = []  # district_values.csv rows

    # ---------------------------------------------------------- Strasbourg
    geo_path = download(QUARTIERS_URL, "quartiers_elus.geojson")
    quartiers = json.loads(geo_path.read_text(encoding="utf-8"))
    assert len(quartiers["features"]) == 20, "expected the 20 quartiers elus"

    socle = {
        period: socle_values(download(url, f"socle_quartiers_{period}.xlsx"))
        for period, url in SOCLE_URLS.items()
    }
    sheet_by_norm = {}
    for period, sheets in socle.items():
        for sheet in sheets:
            sheet_by_norm.setdefault(norm(sheet[2:]), sheet)

    strasbourg_ids = []
    for f in quartiers["features"]:
        props = f["properties"]
        did, name = props["districtcode"], props["nom_du_quartier"]
        geom = shape(f["geometry"])
        strasbourg_ids.append(did)
        features.append(
            (did, name, STRASBOURG_AR[did], "Strasbourg", "ستراسبورغ", geom)
        )
        sheet = sheet_by_norm[norm(name)]
        rows.append(
            {
                "period": "",
                "area_id": did,
                "variable_id": "VAR_URBAN_AREA_SQKM",
                "value": round(area_m2(geom) / 1e6, 4),
                "quality_status": "validated",
                "source": "Urban Observatory, geodesic area of the district perimeter "
                "(Eurometropole de Strasbourg, perimetres des quartiers elus 2020-2026)",
            }
        )
        for period, sheets in socle.items():
            vals = sheets[sheet]
            for var, label in (
                ("VAR_POP_TOTAL", "Population"),
                ("VAR_HOUSEHOLDS_TOTAL", "Ménages"),
            ):
                rows.append(
                    {
                        "period": period,
                        "area_id": did,
                        "variable_id": var,
                        "value": round(vals[label], 1),
                        "quality_status": "validated",
                        "source": f"Eurometropole de Strasbourg, Socle des indicateurs "
                        f"socio-demographiques {period} des quartiers elus "
                        f"(INSEE, recensement de la population {period})",
                    }
                )

    # ---------------------------------------------------------- Kehl
    lookup_path = download(KEHL_LOOKUP_URL, "kehl_relations.json")
    relations = {
        r["osm_id"]: shape(r["geojson"])
        for r in json.loads(lookup_path.read_text(encoding="utf-8"))
    }
    kehl = relations[KEHL_MUNICIPALITY]
    sub_union = unary_union([relations[r] for r in KEHL_SUBAREAS])
    kernstadt = kehl.difference(sub_union)
    assert kernstadt.is_valid and not kernstadt.is_empty, "Kernstadt difference failed"
    kehl_geoms = {KERNSTADT[0]: kernstadt}
    kehl_meta = {KERNSTADT[0]: KERNSTADT}
    for rel, (did, name, name_ar) in KEHL_SUBAREAS.items():
        kehl_geoms[did] = relations[rel]
        kehl_meta[did] = (did, name, name_ar)
    for did, geom in kehl_geoms.items():
        _, name, name_ar = kehl_meta[did]
        features.append((did, name, name_ar, "Kehl", "كيل", geom))
        rows.append(
            {
                "period": "2022",
                "area_id": did,
                "variable_id": "VAR_URBAN_AREA_SQKM",
                "value": round(area_m2(geom) / 1e6, 4),
                "quality_status": "estimated",
                "source": "Urban Observatory, geodesic area of the OpenStreetMap "
                "administrative boundary (relation 452979 and its subareas)",
            }
        )

    # Zensus 2022 grids, aggregated by cell centroid in the district polygon.
    # The grid window is filtered in EPSG:3035 (the grid's own CRS); the
    # containment test itself runs on the lon/lat polygons, which is exact
    # enough at 100 m cell size.
    to3035 = Transformer.from_crs(4326, 3035, always_xy=True)
    from3035 = Transformer.from_crs(3035, 4326, always_xy=True)
    prepared = {did: prep(g) for did, g in kehl_geoms.items()}
    bounds = kehl.bounds
    corners = [
        to3035.transform(x, y)
        for x in (bounds[0], bounds[2])
        for y in (bounds[1], bounds[3])
    ]
    bbox3035 = (
        min(c[0] for c in corners),
        min(c[1] for c in corners),
        max(c[0] for c in corners),
        max(c[1] for c in corners),
    )

    def aggregate(zip_path: Path, member: str, value_col: str):
        totals = {did: 0 for did in kehl_geoms}
        cells = 0
        for x, y, value in zensus_cells(zip_path, member, value_col, bbox3035):
            pt = Point(*from3035.transform(x, y))
            for did, prep_g in prepared.items():
                if prep_g.contains(pt):
                    totals[did] += value
                    cells += 1
                    break
        return totals, cells

    pop_zip = download(ZENSUS_POP_URL, "zensus2022_bevoelkerungszahl.zip")
    pop_totals, pop_cells = aggregate(
        pop_zip, "Zensus2022_Bevoelkerungszahl_100m-Gitter.csv", "Einwohner"
    )
    hh_zip = download(ZENSUS_HH_URL, "zensus2022_haushaltsgroesse.zip")
    hh_totals, hh_cells = aggregate(
        hh_zip,
        "Zensus2022_Groesse_des_privaten_Haushalts_100m-Gitter.csv",
        "Insgesamt_Haushalte",
    )
    for did in kehl_geoms:
        rows.append(
            {
                "period": "2022",
                "area_id": did,
                "variable_id": "VAR_POP_TOTAL",
                "value": float(pop_totals[did]),
                "quality_status": "estimated",
                "source": "Urban Observatory, sum of Destatis Zensus 2022 100 m grid "
                "cells with centroid in the district (Zensus2022_Bevoelkerungszahl, "
                "census of 15 May 2022)",
            }
        )
        rows.append(
            {
                "period": "2022",
                "area_id": did,
                "variable_id": "VAR_HOUSEHOLDS_TOTAL",
                "value": float(hh_totals[did]),
                "quality_status": "estimated",
                "source": "Urban Observatory, sum of Destatis Zensus 2022 100 m grid "
                "cells with centroid in the district "
                "(Zensus2022_Groesse_des_privaten_Haushalts, census of 15 May 2022)",
            }
        )
    print(f"Kehl grid cells assigned: population {pop_cells}, households {hh_cells}")
    print(f"Kehl Zensus 2022 total over the 11 districts: {sum(pop_totals.values())}")
    print("(published Zensus 2022 population of the municipality: 38,556)")

    # ---------------------------------------------------------- outputs
    # Strasbourg areas are a 2022-shaped input too, but the perimeter is one
    # file for both periods: give the area rows the 2022 period like Kehl's,
    # then duplicate them for 2021 so density computes in both periods.
    out_rows = []
    for r in rows:
        if r["variable_id"] == "VAR_URBAN_AREA_SQKM" and not r["period"]:
            for period in ("2021", "2022"):
                out_rows.append({**r, "period": period})
        else:
            out_rows.append(r)
    out_rows.sort(key=lambda r: (r["period"], r["area_id"], r["variable_id"]))

    WORKSPACE.mkdir(parents=True, exist_ok=True)
    (WORKSPACE / "boundaries").mkdir(parents=True, exist_ok=True)
    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "id": did,
                    "name_en": name_en,
                    "name_ar": name_ar,
                    "borough_en": borough_en,
                    "borough_ar": borough_ar,
                    "area_m2": int(round(area_m2(geom))),
                },
                "geometry": json.loads(json.dumps(geom.__geo_interface__)),
            }
            for did, name_en, name_ar, borough_en, borough_ar, geom in features
        ],
    }
    (WORKSPACE / "boundaries" / "quartiers.geojson").write_text(
        json.dumps(fc, ensure_ascii=False), encoding="utf-8"
    )
    with open(WORKSPACE / "district_values.csv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "period",
                "area_id",
                "variable_id",
                "value",
                "quality_status",
                "source",
            ],
        )
        writer.writeheader()
        for r in out_rows:
            writer.writerow({**r, "value": str(float(r["value"]))})
    print(f"districts: {len(features)} (Strasbourg {len(strasbourg_ids)}, Kehl {len(kehl_geoms)})")
    print(f"district value rows: {len(out_rows)}")


if __name__ == "__main__":
    main()
