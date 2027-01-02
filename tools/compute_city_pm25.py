# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Annual PM2.5 per district, from the ACAG SatPM2.5 V6.GL.03 grids — every city but Amsterdam.

Amsterdam reads RIVM's national map (tools/compute_air_quality.py); no other
Observatory city has an equivalent national grid, so the other cities read the
one peer-reviewed global product at the same ~1 km grain: the Atmospheric
Composition Analysis Group's SatPM2.5 V6.GL.03 (Washington University in
St. Louis; satellite AOD + chemical transport model + ground monitors,
CC BY 4.0), annual means on a 0.01° grid, one NetCDF per continent and year,
served from the Registry of Open Data on AWS (bucket "satpmdata").

  district value = area-weighted mean of the grid cells under the district,
                   computed in a local metric plane (the RIVM tool's method,
                   carried over to a lon/lat grid)

The city-wide figure is not made here: build_app_catalog.py weights the
district means by population (the SDG 11.6.2 convention), so the city and its
districts always agree. The product is a modelled estimate, so the rows are
flagged "estimated" (Amsterdam's RIVM rows, from the national monitoring
model, are "validated").

Inputs:
  https://satpmdata.s3.amazonaws.com/V6GL03/CNNPM25/Annual/<REGION>/V6GL03.CNNPM25.<REGION>.<year>01-<year>12.nc
      downloaded once into .cache/acag_v6gl03/
  city_workspaces/<city>/spatial/boundaries/<file>
Outputs:
  city_workspaces/<city>/spatial/air_quality.json       per-district means + method
  city_workspaces/<city>/spatial/district_values.csv    VAR_PM25_ANNUAL rows rewritten

Needs: netCDF4, numpy, shapely   (pip install netCDF4 numpy shapely)
Usage: python3 tools/compute_city_pm25.py <city_id>      (then tools/build_app_catalog.py)
"""

import csv
import json
import math
import sys
import urllib.request
from pathlib import Path

import netCDF4
import numpy as np
import shapely
from shapely.geometry import box

from fetch_city_layers import ROOT, city_districts

CACHE = ROOT / ".cache" / "acag_v6gl03"
URL = "https://satpmdata.s3.amazonaws.com/V6GL03/CNNPM25/Annual/{region}/V6GL03.CNNPM25.{region}.{year}01-{year}12.nc"
REGION = {
    "strasbourg-kehl": "EU",
    "austin": "NA", "houston": "NA", "dfw": "NA", "gainesville": "NA",
    "marrakech": "AF",
    "paris": "EU",
    "casablanca": "AF",
    "orlando": "NA",
    "rabat": "AF",
}
SOURCE = "ACAG SatPM2.5 V6.GL.03 {year} — annual mean PM2.5, 0.01° grid; area-weighted mean over the district"


def grid(region, year):
    """the year's regional PM2.5 grid as (values, lon centers, lat centers, step)"""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"V6GL03.CNNPM25.{region}.{year}01-{year}12.nc"
    if not f.exists():
        req = urllib.request.Request(URL.format(region=region, year=year),
                                     headers={"User-Agent": "urban-observatory-demo/1.0"})
        with urllib.request.urlopen(req, timeout=600) as res:
            f.write_bytes(res.read())
    ds = netCDF4.Dataset(f)
    vals = np.asarray(ds.variables["PM25"][:], dtype=float)
    vals[vals < 0] = np.nan
    lats = np.asarray(ds.variables["lat"][:], dtype=float)
    lons = np.asarray(ds.variables["lon"][:], dtype=float)
    ds.close()
    return vals, lons, lats


def district_mean(poly_m, vals, lons, lats, x0, y0, kx, ky):
    """area-weighted mean of the cells the polygon covers, in the local metric
    plane (cells without data are left out). poly_m is the district already
    transformed to metres; cell (r, c) covers lon/lat center ± half a step."""
    step_lon = float(lons[1] - lons[0])
    step_lat = float(lats[1] - lats[0])
    minx, miny, maxx, maxy = poly_m.bounds
    lon_lo, lon_hi = x0 + minx / kx, x0 + maxx / kx
    lat_lo, lat_hi = y0 + miny / ky, y0 + maxy / ky
    c0 = max(0, int(np.searchsorted(lons, lon_lo - step_lon / 2)))
    c1 = min(len(lons) - 1, int(np.searchsorted(lons, lon_hi + step_lon / 2)))
    r0 = max(0, int(np.searchsorted(lats, lat_lo - step_lat / 2)))
    r1 = min(len(lats) - 1, int(np.searchsorted(lats, lat_hi + step_lat / 2)))
    total = weight = 0.0
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            v = vals[r, c]
            if np.isnan(v):
                continue
            cell = box((lons[c] - step_lon / 2 - x0) * kx, (lats[r] - step_lat / 2 - y0) * ky,
                       (lons[c] + step_lon / 2 - x0) * kx, (lats[r] + step_lat / 2 - y0) * ky)
            a = poly_m.intersection(cell).area
            if a:
                total += v * a
                weight += a
    return total / weight if weight else None


def main():
    city_id = sys.argv[1]
    spatial, districts, scoped, union = city_districts(city_id)
    x0, y0, x1, y1 = union.bounds
    lat0 = (y0 + y1) / 2
    kx = math.cos(math.radians(lat0)) * 111320
    ky = 110574
    def to_plane(g):
        return shapely.transform(g, lambda pts: np.column_stack([(pts[:, 0] - x0) * kx, (pts[:, 1] - y0) * ky]))
    polys = {did: to_plane(g) for did, _, g in districts}

    csv_path = spatial / "district_values.csv"
    years = sorted({r["period"] for r in csv.DictReader(csv_path.open(encoding="utf-8"))})
    region = REGION[city_id]

    result = {}
    for year in years:
        vals, lons, lats = grid(region, year)
        for did, poly in polys.items():
            m = district_mean(poly, vals, lons, lats, x0, y0, kx, ky)
            if m is not None:
                result.setdefault(did, {})[year] = round(m, 2)
    (spatial / "air_quality.json").write_text(json.dumps({
        "method": "Area-weighted mean of ACAG SatPM2.5 V6.GL.03 annual PM2.5 (0.01° grid) over each district",
        "source": "https://www.satpm.org/v6-gl-03 (Registry of Open Data on AWS, bucket satpmdata)",
        "unit": "ug_m3",
        "districts": result,
    }, indent=2), encoding="utf-8")

    # rewrite the VAR_PM25_ANNUAL rows
    rows = [r for r in csv.DictReader(csv_path.open(encoding="utf-8")) if r["variable_id"] != "VAR_PM25_ANNUAL"]
    added = 0
    for did, by_year in result.items():
        for year, v in by_year.items():
            rows.append({"period": year, "area_id": did, "variable_id": "VAR_PM25_ANNUAL", "value": v,
                         "quality_status": "estimated", "source": SOURCE.format(year=year)})
            added += 1
    rows.sort(key=lambda r: (r["period"], r["area_id"], r["variable_id"]))
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "area_id", "variable_id", "value", "quality_status", "source"])
        w.writeheader()
        w.writerows(rows)
    print(f"{city_id}: {added} VAR_PM25_ANNUAL rows written to {csv_path.name}; air_quality.json written")


if __name__ == "__main__":
    main()
