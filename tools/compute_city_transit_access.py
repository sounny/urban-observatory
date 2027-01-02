# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Public-transport access per district, modelled from real stop locations — every city but Amsterdam.

The city-parameterized twin of tools/compute_transit_access.py (which stays as
Amsterdam's own build): the same modelled figure, close to SDG 11.2.1 but not its method:

  share of population with convenient access = population living within
    500 m  of a low-capacity stop  (bus, tram)                    or
  1,000 m  of a high-capacity stop (metro, rail, ferry terminal)

Population is distributed over the district's buildings in proportion to their
volume (footprint × height, OpenStreetMap); the share of served volume is applied
to the district's official population of each year. Distances are straight-line
(the official method is walking-network distance) and the stop network is today's
(OpenStreetMap), so values stay flagged "estimated" and carry this note as their
source. Districts without a buildings layer (the US metros' county remainders)
get no value — the same rule Amsterdam applies to districts without buildings.

Inputs  (all local, produced by the other tools):
  .cache/tiles_z14/*.pbf                       OpenFreeMap tiles (fetch_city_layers.py)
  city_workspaces/<city>/spatial/boundaries/<file>
  city_workspaces/<city>/spatial/layers/buildings/<id>.json
  city_workspaces/<city>/spatial/district_values.csv   (VAR_POP_TOTAL per year)

Outputs:
  city_workspaces/<city>/spatial/layers/stops.json     compact stop points for the 3D lens
  city_workspaces/<city>/spatial/transit_access.json   per-district shares + method
  district_values.csv                                  VAR_POP_PT_ACCESS rows rewritten

Needs: mapbox-vector-tile, shapely ≥ 2, numpy   (pip install mapbox-vector-tile shapely numpy)
Usage: python3 tools/compute_city_transit_access.py <city_id>   (then tools/build_app_catalog.py)
"""

import csv
import gzip
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import mapbox_vector_tile as mvt
import numpy as np
import shapely
from shapely.geometry import shape, Point
from shapely.ops import unary_union

from fetch_city_layers import ROOT, CACHE, Z, city_districts, city_tiles

LOW_M = 500        # bus / tram
HIGH_M = 1000      # metro / rail / ferry
KINDS = {"bus": 0, "tram": 1, "metro": 2, "rail": 3, "ferry": 4}
RADIUS = {0: LOW_M, 1: LOW_M, 2: HIGH_M, 3: HIGH_M, 4: HIGH_M}

# each city's own population source, named in the rows' source note
POP_SOURCE = {
    "strasbourg-kehl": "Eurometropole de Strasbourg socle d'indicateurs / Destatis Zensus 2022",
    "austin": "US Census Bureau ACS 5-year population",
    "houston": "US Census Bureau ACS 5-year population",
    "dfw": "US Census Bureau ACS 5-year population",
    "marrakech": "HCP RGPH population",
    "gainesville": "US Census Bureau ACS 5-year population",
    "paris": "INSEE RP2021 population",
    "casablanca": "HCP RGPH population",
    "orlando": "US Census Bureau ACS 5-year population",
    "rabat": "HCP RGPH population",
}
METHOD_NOTE = ("Modelled by the Urban Observatory; close to SDG 11.2.1, not the official method: "
               "share of building volume within 500 m of a bus/tram stop or 1,000 m of a metro/rail/ferry "
               "stop (OpenStreetMap stops, straight-line distance) "
               "× {pop_source} {year}")


def tile_to_lonlat(x, y, tx, ty, extent):
    n = 2 ** Z
    lon = (tx + x / extent) / n * 360 - 180
    ty_frac = (ty + 1 - y / extent) / n
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ty_frac))))
    return lon, lat


def read_stops(tiles):
    """Stop points from the city's cached tiles, deduplicated across tile borders."""
    seen = set()
    stops = []
    for tx, ty in tiles:
        f = CACHE / f"{Z}_{tx}_{ty}.pbf"
        if not f.exists():
            continue
        raw = f.read_bytes()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        d = mvt.decode(raw)
        poi = d.get("poi")
        if not poi:
            continue
        ext = poi.get("extent", 4096)
        for feat in poi["features"]:
            p = feat["properties"]
            cls, sub = p.get("class"), p.get("subclass")
            if cls == "bus" and sub in ("bus_stop", "bus_station"):
                kind = "bus"
            elif cls == "railway" and sub == "tram_stop":
                kind = "tram"
            elif cls == "railway" and sub == "subway":
                kind = "metro"
            elif cls == "railway" and sub in ("station", "halt"):
                kind = "rail"
            elif cls == "ferry_terminal":
                kind = "ferry"
            else:
                continue
            g = feat["geometry"]
            coords = g["coordinates"] if g["type"] == "Point" else g["coordinates"][0]
            lon, lat = tile_to_lonlat(coords[0], coords[1], tx, ty, ext)
            key = (kind, round(lon, 5), round(lat, 5))
            if key in seen:
                continue
            seen.add(key)
            stops.append((kind, lon, lat, p.get("name") or ""))
    return stops


def main():
    city_id = sys.argv[1]
    spatial, districts, scoped, union = city_districts(city_id)
    layers = spatial / "layers"
    district_shapes = {did: g for did, _, g in districts}
    x0, y0, x1, y1 = union.bounds
    lat0 = (y0 + y1) / 2
    kx = math.cos(math.radians(lat0)) * 111320
    ky = 110574
    to_m = lambda lon, lat: ((lon - x0) * kx, (lat - y0) * ky)   # local metric plane

    stops = read_stops(city_tiles(union))
    # keep stops within 1.2 km of the in-scope districts: a stop just outside still serves the edge
    hull = union.buffer(1200 / ky)
    stops = [s for s in stops if hull.covers(Point(s[1], s[2]))]
    by_kind = defaultdict(int)
    for s in stops:
        by_kind[s[0]] += 1
    print(f"{city_id}: {len(stops)} stops:", dict(by_kind))

    # catchments: one union of discs per capacity class (metric plane)
    low = unary_union([Point(to_m(lon, lat)).buffer(LOW_M, 16) for k, lon, lat, _ in stops if KINDS[k] in (0, 1)])
    high = unary_union([Point(to_m(lon, lat)).buffer(HIGH_M, 16) for k, lon, lat, _ in stops if KINDS[k] in (2, 3, 4)])
    served_area = unary_union([low, high])

    # buildings: centroid + volume per district
    result = {}
    for did in district_shapes:
        f = layers / "buildings" / f"{did}.json"
        if not f.exists():
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        o = data["o"]
        xs, ys, vol = [], [], []
        for row in data["b"]:
            h = max(3.0, float(row[0]))
            ring = row[1]
            pts = [to_m(o[0] + ring[i] / 1e5, o[1] + ring[i + 1] / 1e5) for i in range(0, len(ring), 2)]
            if len(pts) < 3:
                continue
            a = 0.0
            cx = cy = 0.0
            for i in range(len(pts)):
                xa, ya = pts[i]
                xb, yb = pts[(i + 1) % len(pts)]
                cross = xa * yb - xb * ya
                a += cross
                cx += (xa + xb) * cross
                cy += (ya + yb) * cross
            if abs(a) < 1e-6:
                continue
            area = abs(a) / 2
            cx /= 3 * a
            cy /= 3 * a
            xs.append(cx)
            ys.append(cy)
            vol.append(area * h)
        xs, ys, vol = np.array(xs), np.array(ys), np.array(vol)
        inside = shapely.contains_xy(served_area, xs, ys)
        in_low = shapely.contains_xy(low, xs, ys)
        in_high = shapely.contains_xy(high, xs, ys)
        total = float(vol.sum())
        result[did] = {
            "share": round(float(vol[inside].sum() / total), 4) if total else None,
            "share_low_capacity": round(float(vol[in_low].sum() / total), 4) if total else None,
            "share_high_capacity": round(float(vol[in_high].sum() / total), 4) if total else None,
            "buildings": int(len(vol)),
            "volume_m3": round(total),
        }
    print("district shares:", {k: v["share"] for k, v in result.items()})

    # compact stops for the 3D lens: {"o":[lon0,lat0], "s":[[kind, dx, dy], …]} (1e-5°)
    lon0, lat0_ = round(x0, 5), round(y0, 5)
    compact = {
        "o": [lon0, lat0_],
        "kinds": {v: k for k, v in KINDS.items()},
        "radius_m": {str(k): r for k, r in RADIUS.items()},
        "s": [[KINDS[k], round((lon - lon0) * 1e5), round((lat - lat0_) * 1e5)] for k, lon, lat, _ in stops],
    }
    layers.mkdir(parents=True, exist_ok=True)
    (layers / "stops.json").write_text(json.dumps(compact, separators=(",", ":")), encoding="utf-8")

    # method + results, for the record
    (spatial / "transit_access.json").write_text(json.dumps({
        "indicator_variable": "VAR_POP_PT_ACCESS",
        "method": {
            "standard": "SDG 11.2.1 (UN-Habitat): population within 500 m of low-capacity (bus, tram) or 1,000 m of high-capacity (metro, rail, ferry) public transport",
            "distance": "straight-line (Euclidean) from building centroid to stop — the official method uses the walking network",
            "population_weighting": "district population distributed over its buildings by volume (footprint area × height, OpenStreetMap); residential use is not distinguished",
            "stops": "OpenStreetMap via OpenFreeMap vector tiles (z14), today's network applied to every year",
            "quality": "estimated",
        },
        "stops": dict(by_kind),
        "districts": result,
    }, indent=2), encoding="utf-8")

    # rewrite the VAR_POP_PT_ACCESS rows: pop × share per year
    csv_path = spatial / "district_values.csv"
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    pop = {(r["area_id"], r["period"]): float(r["value"]) for r in rows if r["variable_id"] == "VAR_POP_TOTAL"}
    kept = [r for r in rows if r["variable_id"] != "VAR_POP_PT_ACCESS"]
    added = 0
    for (did, year), p in sorted(pop.items()):
        share = result.get(did, {}).get("share")
        if share is None:
            continue
        kept.append({"period": year, "area_id": did, "variable_id": "VAR_POP_PT_ACCESS",
                     "value": round(p * share, 4), "quality_status": "estimated",
                     "source": METHOD_NOTE.format(pop_source=POP_SOURCE[city_id], year=year)})
        added += 1
    kept.sort(key=lambda r: (r["period"], r["area_id"], r["variable_id"]))
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "area_id", "variable_id", "value", "quality_status", "source"])
        w.writeheader()
        w.writerows(kept)
    print(f"{added} VAR_POP_PT_ACCESS rows rewritten in {csv_path.name}; stops.json + transit_access.json written")


if __name__ == "__main__":
    main()
