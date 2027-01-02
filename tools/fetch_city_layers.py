# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Real-city detail layers for the 3D model's "lenses" — every city but Amsterdam.

The city-parameterized twin of tools/fetch_amsterdam_layers.py (which stays as
Amsterdam's own build): same source (OpenFreeMap vector tiles, OpenMapTiles
schema, © OpenStreetMap contributors, zoom 14, no API key), same thresholds,
same output formats, decoded once at build time.

Scope: a city's detail layers cover the districts the Observatory can honestly
detail. For the single-municipality cities (Strasbourg-Kehl, Marrakech) that is
every district. For the US metros the districts are incorporated places plus
one "Rest of <County>" remainder per county; the remainders are whole rural
county tracts, so the layers cover the place districts only and the remainder
districts carry values without building/twin detail. The scope is recorded in
each city's sources registry.

Writes city_workspaces/<city>/spatial/layers/:
  parks.geojson       public green (park / recreation ground / wood / large lawns), merged
  transit.geojson     metro (subway), tram and rail lines, merged per type (+ tunnel flag)
  stations.geojson    rail & metro stations (points, names)
  buildings/<DISTRICT>.json   building footprints with heights, per district, compact:
                      {"o":[lon0,lat0], "b":[[height_m, [x,y,x,y,…], [hole…]…], …]}
                      x/y = integer offsets from o in 1e-5 degrees (≈1 m)

Needs: mapbox-vector-tile, shapely   (pip install mapbox-vector-tile shapely)
Usage:  python3 tools/fetch_city_layers.py <city_id>
"""

import gzip
import json
import math
import sys
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mapbox_vector_tile as mvt
from shapely.geometry import shape, mapping, box, Polygon, MultiPolygon
from shapely.ops import unary_union, linemerge, transform
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "tiles_z14"   # throwaway tile cache (git-ignored), shared with Amsterdam's tools
Z = 14
TILEJSON = "https://tiles.openfreemap.org/planet"
UA = {"User-Agent": "urban-observatory-demo/1.0 (build-time layer extraction)"}

PARK_SUBCLASSES = {"park", "recreation_ground", "village_green", "dog_park"}
MIN_LAWN_M2 = 2500        # generic grass counts as public green only when large
MIN_PARK_M2 = 1200
MIN_BUILDING_M2 = 30

# boundaries: the workspace file holding the districts; scope: "all" districts,
# or "places" (every district except the US metros' "Rest of <County>" remainders)
CITIES = {
    "strasbourg-kehl": {"boundaries": "quartiers.geojson", "scope": "all"},
    "austin": {"boundaries": "districts.geojson", "scope": "places"},
    "houston": {"boundaries": "districts.geojson", "scope": "places"},
    "dfw": {"boundaries": "districts.geojson", "scope": "places"},
    "marrakech": {"boundaries": "districts.geojson", "scope": "all"},
    "gainesville": {"boundaries": "districts.geojson", "scope": "places"},
    "paris": {"boundaries": "districts.geojson", "scope": "all"},
    "casablanca": {"boundaries": "districts.geojson", "scope": "all"},
    "orlando": {"boundaries": "districts.geojson", "scope": "places"},
    "rabat": {"boundaries": "districts.geojson", "scope": "all"},
}


def get(url, tries=4):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read()
        except (TimeoutError, OSError):
            if attempt == tries - 1:
                raise


def tile_xy(lon, lat):
    n = 2 ** Z
    return (int((lon + 180) / 360 * n),
            int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n))


def tile_to_lonlat(x, y, tx, ty, extent):
    n = 2 ** Z
    lon = (tx + x / extent) / n * 360 - 180
    ty_frac = (ty + 1 - y / extent) / n   # decode() returns y pointing up within the tile
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ty_frac))))
    return lon, lat


def tile_bounds(tx, ty):
    n = 2 ** Z
    lon0, lon1 = tx / n * 360 - 180, (tx + 1) / n * 360 - 180
    lat1 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ty / n))))
    lat0 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + 1) / n))))
    return box(lon0, lat0, lon1, lat1)


def load_tile(template, tx, ty):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{Z}_{tx}_{ty}.pbf"
    if not f.exists():
        f.write_bytes(get(template.format(z=Z, x=tx, y=ty)))
    raw = f.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return mvt.decode(raw)


def m2(geom_ll, lat0):
    kx = math.cos(math.radians(lat0)) * 111320
    return transform(lambda x, y, z=None: (x * kx, y * 110574), geom_ll).area


def city_districts(city_id):
    """(all districts, in-scope districts, in-scope union) for a city."""
    cfg = CITIES[city_id]
    spatial = ROOT / "city_workspaces" / city_id / "spatial"
    geo = json.loads((spatial / "boundaries" / cfg["boundaries"]).read_text(encoding="utf-8"))
    districts = [(f["properties"]["id"], f["properties"].get("name_en", ""), shape(f["geometry"]))
                 for f in geo["features"]]
    if cfg["scope"] == "places":
        scoped = [d for d in districts if not d[1].startswith("Rest of ")]
    else:
        scoped = districts
    return spatial, districts, scoped, unary_union([g for _, _, g in scoped])


def city_tiles(union):
    """The z14 tiles touching the (slightly buffered) in-scope union."""
    u = union.buffer(0.01)
    x0, y0, x1, y1 = u.bounds
    ax, ay = tile_xy(x0, y1)
    bx, by = tile_xy(x1, y0)
    tree = STRtree([u])
    tiles = []
    for tx in range(ax, bx + 1):
        for ty in range(ay, by + 1):
            if tree.query(tile_bounds(tx, ty), predicate="intersects").size:
                tiles.append((tx, ty))
    return tiles


def main():
    city_id = sys.argv[1]
    spatial, districts, scoped, city = city_districts(city_id)
    out = spatial / "layers"
    x0, y0, x1, y1 = city.bounds
    lat0 = (y0 + y1) / 2
    scoped_ids = [(did, g) for did, _, g in scoped]
    tree = STRtree([g for _, g in scoped_ids])

    template = json.loads(get(TILEJSON))["tiles"][0]
    tiles = city_tiles(city)
    print(f"{city_id}: {len(scoped)} of {len(districts)} districts in scope, {len(tiles)} tiles at z{Z}")

    def decoded_tiles():
        # Stream tiles in bounded chunks: decoding a whole metro's tiles at
        # once (DFW is thousands of tiles) exhausts memory, while the per-tile
        # extraction below only ever needs one tile's decoded data at a time.
        with ThreadPoolExecutor(8) as pool:
            for i in range(0, len(tiles), 32):
                chunk = tiles[i:i + 32]
                yield from pool.map(lambda t: (t, load_tile(template, *t)), chunk)

    parks, lines, stations = [], defaultdict(list), {}
    buildings = defaultdict(list)

    for (tx, ty), d in decoded_tiles():
        def ll(geom, layer):
            ext = d[layer].get("extent", 4096)
            return transform(lambda x, y, z=None: tile_to_lonlat(x, y, tx, ty, ext), shape(geom))

        for f in d.get("landcover", {}).get("features", []):
            p = f["properties"]
            if p.get("class") == "wood" or p.get("subclass") in PARK_SUBCLASSES or (p.get("class") == "grass" and p.get("subclass") == "grass"):
                g = ll(f["geometry"], "landcover")
                if p.get("subclass") == "grass" and m2(g, lat0) < MIN_LAWN_M2:
                    continue
                parks.append(g)
        for f in d.get("transportation", {}).get("features", []):
            p = f["properties"]
            kind = p.get("subclass") if p.get("class") == "transit" else ("rail" if p.get("class") == "rail" and p.get("subclass") == "rail" else None)
            if kind in ("subway", "tram", "light_rail", "rail"):
                kind = "subway" if kind == "light_rail" else kind
                lines[(kind, p.get("brunnel") == "tunnel")].append(ll(f["geometry"], "transportation"))
        for f in d.get("poi", {}).get("features", []):
            p = f["properties"]
            if p.get("class") == "railway" and p.get("subclass") in ("station", "subway", "halt"):
                g = ll(f["geometry"], "poi")
                key = (p.get("name") or "", p.get("subclass"))
                stations.setdefault(key, (g, p))
        for f in d.get("building", {}).get("features", []):
            p = f["properties"]
            if p.get("hide_3d"):
                continue
            h = float(p.get("render_height") or 6)
            g = ll(f["geometry"], "building")
            for poly in (g.geoms if isinstance(g, MultiPolygon) else [g]):
                if not poly.is_valid or m2(poly, lat0) < MIN_BUILDING_M2:
                    continue
                c = poly.representative_point()
                for i in tree.query(c):
                    if scoped_ids[i][1].contains(c):
                        buildings[scoped_ids[i][0]].append((h, poly.simplify(0.000008)))
                        break

    out.mkdir(parents=True, exist_ok=True)
    rnd = lambda g: json.loads(json.dumps(mapping(g)), parse_float=lambda s: round(float(s), 5))

    # parks: merge tile pieces, keep inside the in-scope districts, drop crumbs
    merged = unary_union(parks).intersection(city).simplify(0.00002)
    parts = [g for g in (merged.geoms if hasattr(merged, "geoms") else [merged]) if isinstance(g, Polygon) and m2(g, lat0) >= MIN_PARK_M2]
    (out / "parks.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": rnd(g)} for g in parts]}, separators=(",", ":")), encoding="utf-8")

    feats = []
    for (kind, tunnel), segs in sorted(lines.items()):
        unioned = unary_union(segs)
        # shapely's linemerge rejects a lone LineString (a class with one segment)
        ml = (unioned if unioned.geom_type == "LineString" else linemerge(unioned)).simplify(0.00003)
        ml = ml.intersection(city.buffer(0.01))
        if ml.is_empty:
            continue
        feats.append({"type": "Feature", "properties": {"kind": kind, "tunnel": tunnel}, "geometry": rnd(ml)})
    (out / "transit.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")), encoding="utf-8")

    st = [{"type": "Feature", "properties": {"name": k[0], "kind": k[1]}, "geometry": rnd(g)}
          for k, (g, p) in stations.items() if city.buffer(0.003).contains(g)]
    (out / "stations.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": st}, separators=(",", ":")), encoding="utf-8")

    bdir = out / "buildings"
    bdir.mkdir(exist_ok=True)
    total = 0
    for gid, items in buildings.items():
        lon0, lat0d = items[0][1].bounds[0], items[0][1].bounds[1]
        q = lambda ring: [v for x, y in ring.coords[:-1] for v in (round((x - lon0) * 1e5), round((y - lat0d) * 1e5))]
        rows = [[round(h, 1), q(poly.exterior), *[q(r) for r in poly.interiors]] for h, poly in items if len(poly.exterior.coords) >= 4]
        (bdir / f"{gid}.json").write_text(json.dumps({"o": [round(lon0, 6), round(lat0d, 6)], "b": rows}, separators=(",", ":")), encoding="utf-8")
        total += len(rows)

    print(f"parks {len(parts)}, transit lines {len(feats)}, stations {len(st)}, buildings {total} in {len(buildings)} districts -> {out}")


if __name__ == "__main__":
    main()
