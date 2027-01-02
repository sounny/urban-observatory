# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Fetch and build the Paris urban area workspace data.

Districts: the 20 arrondissements of the Ville de Paris, boundaries from
Paris Open Data (dataset "arrondissements", Licence Ouverte 2.0), district
ids PAR01 to PAR20 keyed on the INSEE codes 75101 to 75120.

Values are INSEE Recensement de la population 2021 counts aggregated from
the published IRIS-level bases: population from the base infracommunale
"Evolution et structure de la population" (P21_POP) and households from
the base infracommunale "Couples - Familles - Menages" (C21_MEN). Paris
has 992 IRIS, each nesting in exactly one arrondissement via its COM
code. The script asserts the aggregated population equals the published
RP2021 municipal population of Paris, 2,133,111. Household figures are
weighted census estimates at IRIS level (as the Strasbourg socle figures
are), so they keep one decimal. District areas are the geodesic areas of
the boundary polygons.

Writes:
  city_workspaces/paris/spatial/boundaries/districts.geojson
  city_workspaces/paris/spatial/district_values.csv

Downloads are cached under .cache/paris/. Run with a Python that has
shapely and pyproj:

    python3 tools/fetch_paris.py
"""

import csv
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "paris"
OUT = ROOT / "city_workspaces" / "paris" / "spatial"

BOUNDARIES_URL = ("https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/"
                  "arrondissements/exports/geojson?lang=fr&timezone=Europe%2FBerlin")
POP_URL = ("https://www.insee.fr/fr/statistiques/fichier/8268806/"
           "base-ic-evol-struct-pop-2021_csv.zip")
MEN_URL = ("https://www.insee.fr/fr/statistiques/fichier/8268828/"
           "base-ic-couples-familles-menages-2021_csv.zip")
UA = {"User-Agent": "UrbanObservatory/1.0 (open data research)"}
PUBLISHED_POP_2021 = 2133111  # INSEE RP2021 municipal population of Paris

# INSEE code -> Arabic name (the English name is the official l_aroff
# from the Paris Open Data file, as Strasbourg uses the official names).
PARIS_AR = {
    "75101": "اللوفر",
    "75102": "البورصة",
    "75103": "التامبل",
    "75104": "أوتيل دي فيل",
    "75105": "البانتيون",
    "75106": "لوكسمبورغ",
    "75107": "قصر بوربون",
    "75108": "الإليزيه",
    "75109": "الأوبرا",
    "75110": "الأنتروبو",
    "75111": "بوبانكور",
    "75112": "رويي",
    "75113": "الغوبلان",
    "75114": "المرصد",
    "75115": "فوجيرار",
    "75116": "باسي",
    "75117": "باتينيول مونسو",
    "75118": "بوت مونمارتر",
    "75119": "بوت شومون",
    "75120": "مينيلمونتان",
}


def download(url, name):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        tmp = CACHE / (name + ".part")
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = resp.read()
            expected = resp.headers.get("Content-Length")
            if expected and len(data) != int(expected):
                raise IOError(f"short download of {url}: "
                              f"{len(data)} of {expected} bytes")
            tmp.write_bytes(data)
        tmp.rename(path)
    return path


def iris_totals(zip_name, url, column):
    """{COM code: summed column} over the Paris IRIS rows of one INSEE base."""
    path = download(url, zip_name)
    totals = {}
    rows = 0
    with zipfile.ZipFile(path) as zf:
        name = next(n for n in zf.namelist()
                    if n.lower().endswith(".csv") and "meta" not in n.lower())
        with zf.open(name) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig")
            for row in csv.DictReader(text, delimiter=";"):
                com = row["COM"]
                if com.startswith("751"):
                    totals[com] = totals.get(com, 0.0) + float(row[column])
                    rows += 1
    assert rows == 992, f"{zip_name}: expected 992 Paris IRIS rows, got {rows}"
    assert len(totals) == 20, f"{zip_name}: expected 20 COM codes, got {len(totals)}"
    return totals


def main():
    from pyproj import Geod
    from shapely.geometry import shape

    geod = Geod(ellps="WGS84")

    geo_path = download(BOUNDARIES_URL, "arrondissements.geojson")
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    assert len(geo["features"]) == 20, "expected the 20 arrondissements"

    pop = iris_totals("base-ic-evol-struct-pop-2021.zip", POP_URL, "P21_POP")
    total_pop = round(sum(pop.values()))
    assert total_pop == PUBLISHED_POP_2021, \
        f"aggregated population {total_pop} != published {PUBLISHED_POP_2021}"
    men = iris_totals("base-ic-couples-familles-menages-2021.zip", MEN_URL, "C21_MEN")

    features, rows = [], []
    for f in sorted(geo["features"], key=lambda x: x["properties"]["c_arinsee"]):
        code = str(f["properties"]["c_arinsee"])
        did = "PAR" + code[-2:]
        name_en = f["properties"]["l_aroff"]
        geom = shape(f["geometry"])
        area_m2 = abs(geod.geometry_area_perimeter(geom)[0])
        features.append({
            "type": "Feature",
            "properties": {"id": did, "name_en": name_en,
                           "name_ar": PARIS_AR[code],
                           "borough_en": "Paris", "borough_ar": "باريس",
                           "area_m2": round(area_m2)},
            "geometry": f["geometry"],
        })
        src_pop = ("INSEE, Recensement de la population 2021, base "
                   "infracommunale (IRIS) Evolution et structure de la "
                   f"population, P21_POP summed over the IRIS of {name_en}")
        src_men = ("INSEE, Recensement de la population 2021, base "
                   "infracommunale (IRIS) Couples - Familles - Menages, "
                   f"C21_MEN summed over the IRIS of {name_en}")
        rows.append(["2021", did, "VAR_POP_TOTAL", round(pop[code]),
                     "validated", src_pop])
        rows.append(["2021", did, "VAR_HOUSEHOLDS_TOTAL", round(men[code], 1),
                     "validated", src_men])
        rows.append(["2021", did, "VAR_URBAN_AREA_SQKM",
                     round(area_m2 / 1e6, 4), "estimated",
                     "Urban Observatory, geodesic area of the district "
                     "perimeter (Ville de Paris, arrondissements, "
                     "Paris Open Data)"])
    rows.sort(key=lambda r: (r[0], r[1], r[2]))

    (OUT / "boundaries").mkdir(parents=True, exist_ok=True)
    (OUT / "boundaries" / "districts.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": features},
        ensure_ascii=False), encoding="utf-8")
    with open(OUT / "district_values.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["period", "area_id", "variable_id", "value",
                    "quality_status", "source"])
        w.writerows(rows)
    print(f"paris: {len(features)} districts, {len(rows)} value rows")
    print(f"population 2021 {total_pop} (published {PUBLISHED_POP_2021}), "
          f"households 2021 {round(sum(men.values()), 1)}")


if __name__ == "__main__":
    sys.exit(main())
