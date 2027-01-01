# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Road traffic deaths in Strasbourg, from the French BAAC accident files (ONISR).

The BAAC (Bases de données annuelles des accidents corporels, data.gouv.fr,
Licence Ouverte) records every injury accident reported by the police: the
caractéristiques file places each accident in a commune, the usagers file
grades every person involved (grav 2 = killed, within 30 days). Strasbourg's
figure is the count of killed usagers in accidents located in the commune of
Strasbourg (INSEE 67482).

Strasbourg only, and the rows say so: the Observatory city is Strasbourg-Kehl,
but Kehl's deaths are not published at city level — Destatis and the German
Unfallatlas publish fatal accidents, not deaths, and for the Ortenaukreis, not
the town — so no Kehl figure is added rather than a wrong one. City level only,
as in Amsterdam: no district values are written.

Output: city_workspaces/strasbourg-kehl/city_values.csv   period × city-wide variable
        (build_app_catalog.py merges these into the city's seed values)

Usage:  python3 tools/fetch_strasbourg_traffic_deaths.py   (then tools/build_app_catalog.py)
"""

import csv
import io
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "city_workspaces" / "strasbourg-kehl" / "city_values.csv"
CACHE = ROOT / ".cache" / "baac"
DATASET_API = ("https://www.data.gouv.fr/api/1/datasets/"
               "bases-de-donnees-annuelles-des-accidents-corporels-de-la-circulation-routiere-annees-de-2005-a-2024/")
COMMUNE = "67482"   # Strasbourg, INSEE commune code
YEARS = ("2021", "2022")
SOURCE = ("ONISR BAAC {year} — people killed in road accidents in the commune of Strasbourg; "
          "Kehl is not published at city level and is not included")


def resource_url(name):
    req = urllib.request.Request(DATASET_API, headers={"User-Agent": "urban-observatory-demo/1.0"})
    with urllib.request.urlopen(req, timeout=120) as res:
        dataset = json.load(res)
    for r in dataset["resources"]:
        if (r.get("url") or "").rstrip("/").split("/")[-1] == name:
            return r["url"]
    raise SystemExit(f"BAAC resource {name} not found on data.gouv.fr")


def fetch(name):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / name
    if not f.exists():
        req = urllib.request.Request(resource_url(name), headers={"User-Agent": "urban-observatory-demo/1.0"})
        with urllib.request.urlopen(req, timeout=600) as res:
            f.write_bytes(res.read())
    return f


def read_csv(path):
    text = path.read_text(encoding="utf-8-sig")
    delim = ";" if text.splitlines()[0].count(";") > text.splitlines()[0].count(",") else ","
    return list(csv.DictReader(io.StringIO(text), delimiter=delim))


def main():
    deaths = {}
    for year in YEARS:
        # the 2022 file renames the accident key Num_Acc -> Accident_Id
        accidents = {(r.get("Num_Acc") or r.get("Accident_Id")) for r in read_csv(fetch(f"carcteristiques-{year}.csv"))
                     if r.get("com") == COMMUNE}
        killed = sum(1 for r in read_csv(fetch(f"usagers-{year}.csv"))
                     if r["Num_Acc"] in accidents and r.get("grav") == "2")
        deaths[year] = killed
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "variable_id", "value", "quality_status", "source"])
        w.writeheader()
        for y in YEARS:
            w.writerow({"period": y, "variable_id": "VAR_TRAFFIC_FATALITIES", "value": deaths[y],
                        "quality_status": "validated", "source": SOURCE.format(year=y)})
    print("Strasbourg traffic deaths:", deaths, "->", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
