# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Road traffic deaths in Paris, from the French BAAC accident files (ONISR).

Same dataset and method as tools/fetch_strasbourg_traffic_deaths.py: the
BAAC caractéristiques file places each accident in a commune, the usagers
file grades every person involved (grav 2 = killed, within 30 days). One
Paris difference: the BAAC files do not use the commune code 75056; each
accident is recorded under its arrondissement code, 75101 to 75120, so
the Paris figure is the count of killed usagers across all twenty codes
(reading 75056 alone would return zero, which is wrong). City level
only, as in Amsterdam: no district values are written. Paris runs the
single period 2021, so only the 2021 files are read.

Output: city_workspaces/paris/city_values.csv   period x city-wide variable
        (build_app_catalog.py merges these into the city's seed values)

Usage:  python3 tools/fetch_paris_traffic_deaths.py   (then tools/build_app_catalog.py)
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_strasbourg_traffic_deaths as baac

ROOT = baac.ROOT
OUT = ROOT / "city_workspaces" / "paris" / "city_values.csv"
COMMUNES = {f"751{i:02d}" for i in range(1, 21)}   # the 20 arrondissement codes
YEARS = ("2021",)
SOURCE = "ONISR BAAC {year} — people killed in road accidents in the commune of Paris"


def main():
    deaths = {}
    for year in YEARS:
        accidents = {(r.get("Num_Acc") or r.get("Accident_Id"))
                     for r in baac.read_csv(baac.fetch(f"carcteristiques-{year}.csv"))
                     if r.get("com") in COMMUNES}
        assert accidents, f"no Paris accidents found in BAAC {year}"
        deaths[year] = sum(1 for r in baac.read_csv(baac.fetch(f"usagers-{year}.csv"))
                           if r["Num_Acc"] in accidents and r.get("grav") == "2")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "variable_id", "value",
                                           "quality_status", "source"])
        w.writeheader()
        for y in YEARS:
            w.writerow({"period": y, "variable_id": "VAR_TRAFFIC_FATALITIES",
                        "value": deaths[y], "quality_status": "validated",
                        "source": SOURCE.format(year=y)})
    print("Paris traffic deaths:", deaths, "->", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
