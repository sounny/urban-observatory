# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Road traffic deaths per US metro, from NHTSA's Fatality Analysis Reporting System (FARS).

FARS is the federal census of fatal road crashes: every crash on a public road
in which someone died within 30 days. The annual national CSV file's accident
table carries STATE and COUNTY (FIPS) and FATALS per crash; a metro's figure is
the sum of FATALS over its counties — the same county frame the metro's
districts partition (tools/fetch_us_metro.py), so the city total and the
districts describe the same ground.

City level only, as in Amsterdam: deaths per district would rank small
districts on noise, so no district values are written. The national control
total is checked while the file is open (2023 final file: 41,025 deaths).

Output: city_workspaces/<city>/city_values.csv   period × city-wide variable
        (build_app_catalog.py merges these into the city's seed values)

Usage:  python3 tools/fetch_us_traffic_deaths.py <austin|houston|dfw|gainesville>
        (then tools/build_app_catalog.py)
"""

import csv
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

from fetch_us_metro import METROS, ROOT

URL = "https://static.nhtsa.gov/nhtsa/downloads/FARS/{year}/National/FARS{year}NationalCSV.zip"
CACHE = ROOT / ".cache" / "fars"
YEARS = ("2021", "2023")
SOURCE = "NHTSA FARS {year} — road traffic deaths in the metro's {n} counties (sum of FATALS, accident file)"
NATIONAL_2023 = 41025   # FARS 2023 final file: deaths in the 50 states + DC


def accident_rows(year):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"FARS{year}NationalCSV.zip"
    if not f.exists():
        req = urllib.request.Request(URL.format(year=year), headers={"User-Agent": "urban-observatory-demo/1.0"})
        with urllib.request.urlopen(req, timeout=600) as res:
            f.write_bytes(res.read())
    with zipfile.ZipFile(f) as z:
        name = next(n for n in z.namelist() if n.lower().endswith("accident.csv"))
        text = io.TextIOWrapper(z.open(name), encoding="utf-8-sig")
        yield from csv.DictReader(text)


def main():
    city_id = sys.argv[1]
    cfg = METROS[city_id]
    state = cfg["state"]
    counties = {int(g[-3:]) for g in cfg["counties"]}   # FARS COUNTY is the county code, unpadded ("1", not "001")
    out = ROOT / "city_workspaces" / city_id / "city_values.csv"
    deaths = {}
    for year in YEARS:
        total = national = 0
        for r in accident_rows(year):
            fatals = int(r["FATALS"])
            national += fatals
            if r["STATE"] == state and int(r["COUNTY"]) in counties:
                total += fatals
        if year == "2023":
            assert national == NATIONAL_2023, f"FARS 2023 national total {national} != {NATIONAL_2023}"
        deaths[year] = total
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "variable_id", "value", "quality_status", "source"])
        w.writeheader()
        for y in YEARS:
            w.writerow({"period": y, "variable_id": "VAR_TRAFFIC_FATALITIES", "value": deaths[y],
                        "quality_status": "validated",
                        "source": SOURCE.format(year=y, n=len(counties))})
    print(f"{city_id}: traffic deaths {deaths} -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
