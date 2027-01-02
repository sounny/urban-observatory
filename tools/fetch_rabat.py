#!/usr/bin/env python3
"""Fetch and build the Rabat urban area workspace data.

Districts: the five arrondissements of the commune of Rabat (Agdal
Riyad, El Youssoufia, Hassan, Souissi, Yacoub El Mansour). The frame
is the commune only: the enclaved commune of Touarga, a separate
commune in the prefecture, is not a district here.

Values are the Haut-Commissariat au Plan's published census counts,
not estimates and not grid allocations: population and households from
the legal-population tables of the RGPH 2024 (Excel file published on
hcp.ma, the table fixed by decree 2.24.1009) and the RGPH 2014 (PDF
published on hcp.ma). Every figure is checked inside the script:
Moroccans plus foreigners must equal the population on each row used,
and the five arrondissements must sum to the printed Commune de
Rabat row of the 2024 file (509,916 people, 156,398 households). In
the 2014 table the five arrondissements plus Touarga must sum to the
printed Prefecture de Rabat row (577,827 people).

Boundaries are OpenStreetMap administrative relations, read from the
Overpass API; Morocco publishes no open official boundary file for
these units that this project could obtain. District areas are the
geodesic areas of those polygons and are labelled estimated for that
reason.

Run with a Python that has shapely, pyproj and openpyxl, and with the
pdftotext utility available (the RGPH 2014 table is a PDF):

    python3 tools/fetch_rabat.py

Downloads are cached in .cache/rabat/ (gitignored).
"""

import csv
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "rabat"
OUT = ROOT / "city_workspaces" / "rabat" / "spatial"

XLSX_2024_URL = "https://www.hcp.ma/file/242341/"
PDF_2014_URL = "https://www.hcp.ma/file/230037/"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
UA = {"User-Agent": "UrbanObservatory/1.0 (open data research)"}
COMMUNE_CODE_2024 = 4421010
TOUARGA_CODE_2014 = "04.421.01.07."

# id, OSM relation, English name, Arabic name, borough (en, ar),
# RGPH 2024 geographic code, RGPH 2014 geographic code
DISTRICTS = [
    ("RAB01", 2799211, "Agdal Riyad", "أكدال الرياض",
     "Commune de Rabat", "جماعة الرباط",
     44210101, "04.421.01.01."),
    ("RAB02", 2799204, "El Youssoufia", "اليوسفية",
     "Commune de Rabat", "جماعة الرباط",
     44210103, "04.421.01.03."),
    ("RAB03", 4743369, "Hassan", "حسان",
     "Commune de Rabat", "جماعة الرباط",
     44210105, "04.421.01.05."),
    ("RAB04", 2799203, "Souissi", "السويسي",
     "Commune de Rabat", "جماعة الرباط",
     44210106, "04.421.01.06."),
    ("RAB05", 2799212, "Yacoub El Mansour", "يعقوب المنصور",
     "Commune de Rabat", "جماعة الرباط",
     44210109, "04.421.01.09."),
]


def download(url, name):
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = CACHE / (name + ".part")
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = resp.read()
            expected = resp.headers.get("Content-Length")
            if expected and len(data) != int(expected):
                raise IOError(f"short download of {url}: "
                              f"{len(data)} of {expected} bytes")
            tmp.write_bytes(data)
        tmp.rename(path)
    return path


def read_2024():
    import openpyxl
    path = download(XLSX_2024_URL, "rgph2024-population-legale.xlsx")
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb[wb.sheetnames[0]]
    by_code = {}
    commune_row = None
    for row in ws.iter_rows(min_row=7, values_only=True):
        code = row[6]
        if not isinstance(code, int):
            continue
        if code == COMMUNE_CODE_2024:
            commune_row = row
        by_code[code] = row
    assert commune_row is not None, "2024 Commune de Rabat row not found"
    out = {}
    for d in DISTRICTS:
        row = by_code[d[6]]
        marocains, etrangers, pop, menages = row[1], row[2], row[3], row[4]
        assert marocains + etrangers == pop, f"2024 row check failed: {d[2]}"
        out[d[0]] = (pop, menages)
    assert sum(out[d[0]][0] for d in DISTRICTS) == commune_row[3], \
        "2024 arrondissements do not sum to the Commune de Rabat row"
    assert sum(out[d[0]][1] for d in DISTRICTS) == commune_row[4], \
        "2024 arrondissement households do not sum to the commune row"
    return out


def _row_2014(lines, code):
    line = next((ln for ln in lines
                 if re.match(re.escape(code) + r"\s", ln)), None)
    assert line is not None, f"2014 row not found: {code}"
    nums = re.findall(r"\d{1,3}(?: \d{3})+|\d+", line[len(code):])
    vals = [int(n.replace(" ", "")) for n in nums]
    menages, pop, etrangers, marocains = vals[0], vals[1], vals[2], vals[3]
    assert etrangers + marocains == pop, f"2014 row check failed: {code}"
    return pop, menages


def read_2014():
    path = download(PDF_2014_URL, "rgph2014-population-legale.pdf")
    txt_path = CACHE / "rgph2014.txt"
    subprocess.run(["pdftotext", "-layout", str(path), str(txt_path)],
                   check=True)
    lines = txt_path.read_text(encoding="utf-8").splitlines()
    out = {}
    for d in DISTRICTS:
        out[d[0]] = _row_2014(lines, d[7])
    touarga = _row_2014(lines, TOUARGA_CODE_2014)
    pref_line = next((ln for ln in lines
                      if re.match(r"04\.421\.\s+Préfecture", ln)), None)
    assert pref_line is not None, "2014 Prefecture de Rabat row not found"
    nums = re.findall(r"\d{1,3}(?: \d{3})+|\d+", pref_line[len("04.421."):])
    pref_pop = int(nums[1].replace(" ", ""))
    assert sum(out[d[0]][0] for d in DISTRICTS) + touarga[0] == pref_pop, \
        "2014 arrondissements plus Touarga do not sum to the prefecture row"
    return out


def read_boundaries():
    path = CACHE / "overpass-boundaries.json"
    if not path.exists():
        ids = ",".join(str(d[1]) for d in DISTRICTS)
        query = f"[out:json][timeout:120];rel(id:{ids});out geom;"
        req = urllib.request.Request(
            OVERPASS_URL, data=("data=" + urllib.request.quote(query)).encode(),
            headers={**UA, "Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            path.write_bytes(resp.read())
    data = json.loads(path.read_text(encoding="utf-8"))
    return {e["id"]: e for e in data["elements"]}


def stitch(ways):
    """Join way coordinate lists into closed rings by shared endpoints."""
    segs = [list(w) for w in ways if len(w) > 1]
    rings = []
    while segs:
        ring = segs.pop()
        while ring[0] != ring[-1]:
            nxt = next((s for s in segs
                        if s[0] == ring[-1] or s[-1] == ring[-1]), None)
            if nxt is None:
                raise ValueError("boundary way chain does not close")
            segs.remove(nxt)
            ring += nxt[1:] if nxt[0] == ring[-1] else nxt[::-1][1:]
        rings.append(ring)
    return rings


def relation_polygon(rel):
    from shapely.geometry import Polygon, MultiPolygon, mapping
    from shapely.ops import unary_union
    outers, inners = [], []
    for m in rel.get("members", []):
        if m["type"] != "way" or "geometry" not in m:
            continue
        coords = [(p["lon"], p["lat"]) for p in m["geometry"]]
        (inners if m.get("role") == "inner" else outers).append(coords)
    polys = []
    for ring in stitch(outers):
        polys.append(Polygon(ring))
    for ring in stitch(inners):
        hole = Polygon(ring)
        for i, p in enumerate(polys):
            if p.contains(hole):
                polys[i] = Polygon(p.exterior.coords,
                                    [h.coords for h in p.interiors] +
                                    [hole.exterior.coords])
                break
        else:
            raise ValueError("inner ring outside every outer ring")
    geom = unary_union(polys)
    if geom.geom_type == "Polygon":
        geom = MultiPolygon([geom])
    return mapping(geom)


def main():
    from pyproj import Geod
    geod = Geod(ellps="WGS84")
    values_2024 = read_2024()
    values_2014 = read_2014()
    rels = read_boundaries()

    features, rows = [], []
    for d in DISTRICTS:
        did, rel_id, name_en, name_ar = d[0], d[1], d[2], d[3]
        geom = relation_polygon(rels[rel_id])
        area_m2 = abs(geod.geometry_area_perimeter(_geom(geom))[0])
        features.append({
            "type": "Feature",
            "properties": {"id": did, "name_en": name_en, "name_ar": name_ar,
                           "borough_en": d[4], "borough_ar": d[5],
                           "area_m2": round(area_m2)},
            "geometry": geom,
        })
        for period, vals, tag in (
                ("2014", values_2014, "RGPH 2014"),
                ("2024", values_2024, "RGPH 2024")):
            pop, menages = vals[did]
            src = ("Haut-Commissariat au Plan, Recensement General de la "
                   f"Population et de l'Habitat {period}, population legale, "
                   f"{name_en}")
            rows.append([period, did, "VAR_POP_TOTAL", pop, "validated", src])
            rows.append([period, did, "VAR_HOUSEHOLDS_TOTAL", menages,
                         "validated", src])
            rows.append([period, did, "VAR_URBAN_AREA_SQKM",
                         round(area_m2 / 1e6, 4), "estimated",
                         "Urban Observatory, geodesic area of the district "
                         "perimeter (OpenStreetMap contributors, "
                         "administrative boundaries downloaded 2027-01-02)"])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "boundaries" / "districts.geojson").parent.mkdir(
        parents=True, exist_ok=True)
    (OUT / "boundaries" / "districts.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": features},
        ensure_ascii=False), encoding="utf-8")
    with open(OUT / "district_values.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["period", "area_id", "variable_id", "value",
                    "quality_status", "source"])
        w.writerows(rows)
    total24 = sum(values_2024[d[0]][0] for d in DISTRICTS)
    total14 = sum(values_2014[d[0]][0] for d in DISTRICTS)
    print(f"rabat: {len(features)} districts, {len(rows)} value rows")
    print(f"frame population 2014 {total14}, 2024 {total24}")


def _geom(geom):
    from shapely.geometry import shape
    return shape(geom)


if __name__ == "__main__":
    sys.exit(main())
