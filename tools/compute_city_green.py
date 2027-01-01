# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Public green space per district (VAR_GREEN_SPACE_SQM), from OpenStreetMap — every city but Amsterdam.

Amsterdam's figure is published (Gemeente Amsterdam OIS BBGA, hectares converted
to m²). The other cities publish no equivalent per-district green total, so the
Observatory measures its own from the same extract it draws the map from: the
public-green polygons of tools/fetch_city_layers.py (parks, recreation grounds,
village greens, woods and large lawns, OpenStreetMap via OpenFreeMap), summed
per district in a local metric plane.

The green network is today's (OpenStreetMap), so — exactly like the transit
access model — the snapshot is applied to every year and the rows are flagged
"estimated". Districts outside the layers' scope (the US metros' county
remainders) get no value.

Inputs:
  city_workspaces/<city>/spatial/layers/parks.geojson
  city_workspaces/<city>/spatial/boundaries/<file>
  city_workspaces/<city>/spatial/district_values.csv   (for the periods to write)
Outputs:
  city_workspaces/<city>/spatial/district_values.csv   VAR_GREEN_SPACE_SQM rows rewritten

Needs: shapely, numpy   (pip install shapely numpy)
Usage: python3 tools/compute_city_green.py <city_id>      (then tools/build_app_catalog.py)
"""

import csv
import json
import math
import sys

import numpy as np
import shapely
from shapely.geometry import shape
from shapely.strtree import STRtree

from fetch_city_layers import city_districts

SOURCE = ("OpenStreetMap public green (parks, recreation grounds, woods, large lawns) via OpenFreeMap, "
          "summed per district by the Urban Observatory; today's network applied to {year}")


def main():
    city_id = sys.argv[1]
    spatial, districts, scoped, union = city_districts(city_id)
    parks = json.loads((spatial / "layers" / "parks.geojson").read_text(encoding="utf-8"))
    greens = [shape(f["geometry"]) for f in parks["features"]]
    tree = STRtree(greens)

    csv_path = spatial / "district_values.csv"
    all_rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    years = sorted({r["period"] for r in all_rows})

    values = {}
    for did, _, g in scoped:
        lat0 = g.bounds[1] / 2 + g.bounds[3] / 2
        kx = math.cos(math.radians(lat0)) * 111320
        ky = 110574
        gm = shapely.make_valid(shapely.transform(g, lambda pts: np.column_stack([pts[:, 0] * kx, pts[:, 1] * ky])))
        total = 0.0
        for i in tree.query(g, predicate="intersects"):
            pm = shapely.make_valid(shapely.transform(greens[i], lambda pts: np.column_stack([pts[:, 0] * kx, pts[:, 1] * ky])))
            total += gm.intersection(pm).area
        values[did] = round(total, 1)
    print(f"{city_id}: green m² for {len(values)} districts, city total {sum(values.values()):,.0f} m²")

    rows = [r for r in all_rows if r["variable_id"] != "VAR_GREEN_SPACE_SQM"]
    added = 0
    for did, v in values.items():
        for year in years:
            rows.append({"period": year, "area_id": did, "variable_id": "VAR_GREEN_SPACE_SQM",
                         "value": v, "quality_status": "estimated", "source": SOURCE.format(year=year)})
            added += 1
    rows.sort(key=lambda r: (r["period"], r["area_id"], r["variable_id"]))
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "area_id", "variable_id", "value", "quality_status", "source"])
        w.writeheader()
        w.writerows(rows)
    print(f"{added} VAR_GREEN_SPACE_SQM rows written to {csv_path.name}")


if __name__ == "__main__":
    main()
