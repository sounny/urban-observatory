#!/usr/bin/env python3
"""Fetch and build the Marrakech urban area workspace data.

Districts: the five arrondissements of the commune of Marrakech
(Annakhil, Gueliz, Marrakech-Medina, Menara, Sidi Youssef Ben Ali), the
enclaved municipality of Mechouar-Kasba, and the four adjoining
peri-urban communes of the prefecture (Harbil, Ouahat Sidi Brahim,
Saada, Tassoultante). Ten districts.

Values are the Haut-Commissariat au Plan's published census counts,
not estimates and not grid allocations: population and households from
the legal-population tables of the RGPH 2024 (Excel file published on
hcp.ma, the table fixed by decree 2.24.1009) and the RGPH 2014 (PDF
published on hcp.ma). Every figure is checked inside the script:
Moroccans plus foreigners must equal the population on each row used,
and the five arrondissements must sum to the printed Commune de
Marrakech row of the 2024 file.

Boundaries are OpenStreetMap administrative relations, read from the
Overpass API; Morocco publishes no open official boundary file for
these units that this project could obtain. District areas are the
geodesic areas of those polygons and are labelled estimated for that
reason.

Run with a Python that has shapely, pyproj and openpyxl, and with the
pdftotext utility available (the RGPH 2014 table is a PDF):

    python3 tools/fetch_marrakech.py

Downloads are cached in .cache/marrakech/ (gitignored).
"""

import csv
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "marrakech"
OUT = ROOT / "city_workspaces" / "marrakech" / "spatial"

XLSX_2024_URL = "https://www.hcp.ma/file/242341/"
PDF_2014_URL = "https://www.hcp.ma/file/230037/"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
UA = {"User-Agent": "UrbanObservatory/1.0 (open data research)"}

# id, OSM relation, English name, Arabic name, borough (en, ar),
# RGPH 2024 geographic code, RGPH 2014 geographic code
DISTRICTS = [
    ("MK0103", 2799527, "Annakhil", "النخيل", "Marrakech", "مراكش",
     73510103, "07.351.01.03."),
    ("MK0105", 2799533, "Gueliz", "جليز", "Marrakech", "مراكش",
     73510105, "07.351.01.05."),
    ("MK0107", 2799534, "Marrakech-Medina", "مراكش المدينة", "Marrakech", "مراكش",
     73510107, "07.351.01.07."),
    ("MK0109", 2799537, "Menara", "المنارة", "Marrakech", "مراكش",
     73510109, "07.351.01.09."),
    ("MK0111", 2799529, "Sidi Youssef Ben Ali", "سيدي يوسف بن علي",
     "Marrakech", "مراكش", 73510111, "07.351.01.11."),
    ("MK0101", 2799528, "Mechouar-Kasba", "المشور القصبة",
     "Marrakech Prefecture", "عمالة مراكش", 73510101, "07.351.01.01."),
    ("MK0303", 2824264, "Harbil", "حربيل",
     "Marrakech Prefecture", "عمالة مراكش", 73510303, "07.351.03.03."),
    ("MK0207", 2824271, "Ouahat Sidi Brahim", "واحة سيدي ابراهيم",
     "Marrakech Prefecture", "عمالة مراكش", 73510207, "07.351.02.07."),
    ("MK0707", 2824277, "Saada", "سعادة",
     "Marrakech Prefecture", "عمالة مراكش", 73510707, "07.351.07.07."),
    ("MK0113", 2824278, "Tassoultante", "تسلطانت",
     "Marrakech Prefecture", "عمالة مراكش", 73510113, "07.351.07.13."),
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
        if code == 7351010:
            commune_row = row
        by_code[code] = row
    out = {}
    for d in DISTRICTS:
        row = by_code[d[6]]
        marocains, etrangers, pop, menages = row[1], row[2], row[3], row[4]
        assert marocains + etrangers == pop, f"2024 row check failed: {d[2]}"
        out[d[0]] = (pop, menages)
    arr = [d for d in DISTRICTS if d[4] == "Marrakech"]
    assert sum(out[d[0]][0] for d in arr) == commune_row[3], \
        "2024 arrondissements do not sum to the Commune de Marrakech row"
    assert sum(out[d[0]][1] for d in arr) == commune_row[4], \
        "2024 arrondissement households do not sum to the commune row"
    return out


def read_2014():
    path = download(PDF_2014_URL, "rgph2014-population-legale.pdf")
    txt_path = CACHE / "rgph2014.txt"
    subprocess.run(["pdftotext", "-layout", str(path), str(txt_path)],
                   check=True)
    lines = txt_path.read_text(encoding="utf-8").splitlines()
    out = {}
    for d in DISTRICTS:
        code = d[7]
        line = next((ln for ln in lines
                     if re.match(re.escape(code) + r"\s", ln)), None)
        assert line is not None, f"2014 row not found: {d[2]} ({code})"
        nums = re.findall(r"\d{1,3}(?: \d{3})+|\d+", line[len(code):])
        vals = [int(n.replace(" ", "")) for n in nums]
        menages, pop, etrangers, marocains = vals[0], vals[1], vals[2], vals[3]
        assert etrangers + marocains == pop, f"2014 row check failed: {d[2]}"
        out[d[0]] = (pop, menages)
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
                         "administrative boundaries downloaded 2026-12-30)"])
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
    print(f"marrakech: {len(features)} districts, {len(rows)} value rows")
    print(f"frame population 2014 {total14}, 2024 {total24}")


def _geom(geom):
    from shapely.geometry import shape
    return shape(geom)


if __name__ == "__main__":
    sys.exit(main())
