# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Ground layers for the "simulation" view (the realistic city twin) — every city but Amsterdam.

The city-parameterized twin of tools/fetch_amsterdam_twin.py (which stays as
Amsterdam's own build): same source (OpenFreeMap z14 tiles, © OpenStreetMap
contributors, downloaded once into .cache/tiles_z14 by tools/fetch_city_layers.py
— run that first), same road classes, same minimum sizes, same compact format.
The twin covers the same districts as the city's detail layers (see
fetch_city_layers.py for the scope rule).

Writes city_workspaces/<city>/spatial/layers/twin/ (compact, integer 1e-5° offsets from "o"):
  roads.json   {"o":[lon0,lat0], "r":[[class, bridge, [x,y,x,y,…]], …]}
               class 0 motorway/trunk · 1 primary · 2 secondary · 3 tertiary · 4 minor
  water.json   {"o":…, "p":[[[x,y,…], [hole…]…], …]}   rivers, canals, lakes
  green.json   {"o":…, "p":[[kind, [x,y,…], [hole…]…], …]}   kind 0 lawn/park · 1 wood

Needs: mapbox-vector-tile, shapely   (pip install mapbox-vector-tile shapely)
Usage:  python3 tools/fetch_city_twin.py <city_id>
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from shapely import clip_by_rect
from shapely.geometry import shape, box, Polygon, LineString
from shapely.ops import unary_union, linemerge, transform

from fetch_city_layers import CITIES, ROOT, CACHE, Z, TILEJSON, get, load_tile, tile_to_lonlat, m2, city_districts, city_tiles

ROAD_CLASS = {"motorway": 0, "trunk": 0, "primary": 1, "secondary": 2, "tertiary": 3, "minor": 4}
MIN_WATER_M2 = 150
MIN_GREEN_M2 = 1500


def chunked_union(geoms, chunk=20000):
    """unary_union in batches, then union the partial results.

    Same final geometry as one big unary_union, but the single call is
    superlinear on a whole metro's worth of segments (DFW's minor-road
    network sat in one GEOS call for 15+ minutes without finishing);
    batched partial unions keep each overlay small.
    """
    geoms = list(geoms)
    if len(geoms) <= chunk:
        return unary_union(geoms)
    partials = [unary_union(geoms[i:i + chunk]) for i in range(0, len(geoms), chunk)]
    return unary_union(partials)


def simplify_merged(geom, tol):
    """geom.simplify(tol), switching to plain Douglas-Peucker for very large
    collections: GEOS's topology-preserving simplifier stalls for minutes on
    a metro-scale MultiLineString (DFW minor roads: 333k components, plain DP
    takes 0.4 s where TP did not finish in 120 s). At these ~1 m tolerances
    the two are indistinguishable in the rendered twin. Small geometries keep
    the original topology-preserving behaviour."""
    n = len(geom.geoms) if hasattr(geom, "geoms") else 1
    if n > 50000:
        return geom.simplify(tol, preserve_topology=False)
    return geom.simplify(tol)


def main():
    city_id = sys.argv[1]
    spatial, districts, scoped, union = city_districts(city_id)
    twin = spatial / "layers" / "twin"
    x0, y0, x1, y1 = union.bounds
    lat0 = (y0 + y1) / 2
    clip = box(x0 - 0.01, y0 - 0.006, x1 + 0.01, y1 + 0.006)

    template = json.loads(get(TILEJSON))["tiles"][0]
    tiles = city_tiles(union)
    missing = [t for t in tiles if not (CACHE / f"{Z}_{t[0]}_{t[1]}.pbf").exists()]
    if missing:
        print(f"{len(missing)} tiles not cached yet — fetching")
    roads = defaultdict(list)
    water, green = [], defaultdict(list)

    for n, (tx, ty) in enumerate(tiles):
        if n % 500 == 0:
            print(f"  tile {n}/{len(tiles)}", flush=True)
        d = load_tile(template, tx, ty)

        def ll(geom, layer):
            ext = d[layer].get("extent", 4096)
            return transform(lambda x, y, z=None: tile_to_lonlat(x, y, tx, ty, ext), shape(geom))

        for f in d.get("transportation", {}).get("features", []):
            p = f["properties"]
            cls = ROAD_CLASS.get(p.get("class"))
            if cls is None or p.get("brunnel") == "tunnel" or f["geometry"]["type"] not in ("LineString", "MultiLineString"):
                continue
            roads[(cls, p.get("brunnel") == "bridge")].append(ll(f["geometry"], "transportation"))
        for f in d.get("water", {}).get("features", []):
            if f["geometry"]["type"] in ("Polygon", "MultiPolygon"):
                water.append(ll(f["geometry"], "water"))
        for f in d.get("landcover", {}).get("features", []):
            p = f["properties"]
            if p.get("class") not in ("grass", "wood") or f["geometry"]["type"] not in ("Polygon", "MultiPolygon"):
                continue
            green[1 if p.get("class") == "wood" else 0].append(ll(f["geometry"], "landcover"))

    twin.mkdir(parents=True, exist_ok=True)
    lon0, lat0o = round(x0 - 0.01, 5), round(y0 - 0.006, 5)
    q = lambda coords: [v for x, y in coords for v in (round((x - lon0) * 1e5), round((y - lat0o) * 1e5))]

    # roads: merge tile pieces per class so lines run continuously
    rows = []
    for (cls, bridge), segs in sorted(roads.items()):
        print(f"  roads class {cls} bridge {bridge}: {len(segs)} segments", flush=True)
        unioned = chunked_union(segs)
        # shapely's linemerge rejects a lone LineString (a class with one segment)
        merged_line = unioned if unioned.geom_type == "LineString" else linemerge(unioned)
        # clip is an axis-aligned box; clip_by_rect gives the same clipped
        # geometry as intersection(clip) without the full GEOS overlay.
        merged = simplify_merged(clip_by_rect(merged_line, *clip.bounds), 0.00001)
        for ln in (merged.geoms if hasattr(merged, "geoms") else [merged]):
            if isinstance(ln, LineString) and len(ln.coords) >= 2:
                rows.append([cls, 1 if bridge else 0, q(ln.coords)])
    (twin / "roads.json").write_text(json.dumps({"o": [lon0, lat0o], "r": rows}, separators=(",", ":")), encoding="utf-8")

    def polys(geoms, min_m2, tol):
        merged = simplify_merged(clip_by_rect(chunked_union(geoms), *clip.bounds), tol)
        out = []
        for g in (merged.geoms if hasattr(merged, "geoms") else [merged]):
            if isinstance(g, Polygon) and not g.is_empty and m2(g, lat0) >= min_m2:
                out.append([q(g.exterior.coords[:-1]), *[q(r.coords[:-1]) for r in g.interiors]])
        return out

    wp = polys(water, MIN_WATER_M2, 0.000008)
    (twin / "water.json").write_text(json.dumps({"o": [lon0, lat0o], "p": wp}, separators=(",", ":")), encoding="utf-8")

    gp = []
    for kind, geoms in sorted(green.items()):
        gp += [[kind, *p] for p in polys(geoms, MIN_GREEN_M2, 0.00001)]
    (twin / "green.json").write_text(json.dumps({"o": [lon0, lat0o], "p": gp}, separators=(",", ":")), encoding="utf-8")

    sizes = {f.name: f"{f.stat().st_size / 1e6:.1f}MB" for f in twin.iterdir()}
    print(f"{city_id}: roads {len(rows)}, water {len(wp)}, green {len(gp)} -> {twin}  {sizes}")


if __name__ == "__main__":
    main()
