# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Households connected to safe water service (VAR_WATER_CONNECTED_HH) for a US metro city.

The starter variable asks for households connected to the safe water service
network. No US source publishes utility connections by place, so this tool
uses the Census Bureau's own published proxy at exactly the geographies and
vintages the city's other ACS values use: table B25049 (Tenure by Plumbing
Facilities), columns E003 + E006 — owner-occupied and renter-occupied units
with complete plumbing facilities (hot and cold piped water, a flush toilet,
and a bathtub or shower). A unit with complete plumbing is piped-water
connected by definition; the rows are flagged "estimated" and the sources
registry states the measure plainly, the same honesty pattern as the
modelled transit access rows. (Table B25047, the plainer plumbing table,
cannot be used: its universe is all housing units including vacant ones —
121,832 units for Alachua County in 2021 against 105,003 occupied.)

Arithmetic mirrors tools/fetch_us_metro.py: a place district is the sum of
its published place-within-county figures (summary level 155) over the metro
counties, a county remainder is the published county total (level 050) minus
the district places in it, so the district sum must equal the published
county sum exactly — asserted here for every vintage, together with the
cross-table check that B25049's own total (E001) equals the B25003 occupied
unit count the city already ships, county by county.

Only VAR_WATER_CONNECTED_HH rows in the city's district_values.csv are
rewritten; every other row is preserved byte for byte in content.

Usage: python3 tools/fetch_us_water.py <city_id>   (then tools/build_app_catalog.py)
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_us_metro import METROS, YEARS, acs_table, load_acs  # noqa: E402

TABLE = "B25049"
VAR = "VAR_WATER_CONNECTED_HH"
ROOT = Path(__file__).resolve().parents[1]


def load_plumbing(year: str):
    """(parts, counties, totals): occupied units with complete plumbing.

    Complete plumbing is E003 (owner-occupied) + E006 (renter-occupied);
    totals are the table's own E001 at level 050, for the cross-table
    check against B25003.
    """
    path = acs_table(year, TABLE)
    parts, counties, totals = {}, {}, {}
    with open(path, encoding="utf-8-sig") as fh:
        reader = csv.reader(fh, delimiter="|")
        header = next(reader)
        gi = header.index("GEO_ID")
        e1 = header.index(f"{TABLE}_E001")
        e3 = header.index(f"{TABLE}_E003")
        e6 = header.index(f"{TABLE}_E006")
        for row in reader:
            gid = row[gi]
            if not gid.startswith(("1550000US", "0500000US")):
                continue
            body = gid.split("US", 1)[1]
            if gid.startswith("155"):
                parts[(body[2:7], body[0:2] + body[7:10])] = int(row[e3]) + int(row[e6])
            else:
                counties[body] = int(row[e3]) + int(row[e6])
                totals[body] = int(row[e1])
    return parts, counties, totals


def main():
    key = sys.argv[1]
    cfg = METROS[key]
    county_geoids = set(cfg["counties"])
    spatial = ROOT / "city_workspaces" / key / "spatial"
    csv_path = spatial / "district_values.csv"
    all_rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))

    prefix = key[:2].upper()
    districts = sorted({r["area_id"] for r in all_rows})
    places = [d[2:] for d in districts if not d.startswith(prefix + "R")]
    # remainder district id is <PREFIX>R<county suffix>; county geoid is state + suffix
    remainders = {d: cfg["state"] + d[len(prefix) + 1:] for d in districts
                  if d.startswith(prefix + "R")}
    assert set(remainders.values()) == county_geoids, "remainder districts do not match the metro counties"

    names = {}
    import json
    fc = json.loads((spatial / "boundaries" / "districts.geojson").read_text(encoding="utf-8"))
    for f in fc["features"]:
        names[f["properties"]["id"]] = f["properties"]["name_en"]

    hh = {(r["period"], r["area_id"]): float(r["value"]) for r in all_rows
          if r["variable_id"] == "VAR_HOUSEHOLDS_TOTAL"}

    new_rows = []
    for year in YEARS:
        parts, counties, totals = load_plumbing(year)
        _parts_b, counties_b = load_acs(year)
        for c in county_geoids:
            assert totals[c] == counties_b[c][1], (
                f"{year}: B25049 total for county {c} ({totals[c]:,}) != "
                f"B25003 occupied units ({counties_b[c][1]:,})")
        values = {}
        for fp in places:
            vals = [parts[(fp, c)] for c in county_geoids if (fp, c) in parts]
            assert vals, f"{year}: place {fp} has no B25047 place-within-county row"
            values[prefix + fp] = sum(vals)
        for did, county in remainders.items():
            sub = [parts[(fp, county)] for fp in places if (fp, county) in parts]
            values[did] = counties[county] - sum(sub)
        district_sum = sum(values.values())
        county_sum = sum(counties[c] for c in county_geoids)
        assert district_sum == county_sum, (
            f"{year}: district sum {district_sum:,} != published county sum {county_sum:,}")
        for did, v in values.items():
            assert 0 <= v <= hh[(year, did)], f"{year} {did}: water {v} outside household count {hh[(year, did)]}"
            if did[len(prefix):].startswith("R"):
                source = (f"Urban Observatory, {names[did].removeprefix('Rest of ')} total minus the district places in it "
                          f"(US Census Bureau, American Community Survey {year} 5-year estimates, "
                          f"table B25049, occupied units with complete plumbing facilities)")
            else:
                source = (f"US Census Bureau, American Community Survey {year} 5-year estimates, "
                          f"table B25049 (occupied housing units with complete plumbing facilities), "
                          f"{names[did]} (place within the metro counties)")
            new_rows.append({"period": year, "area_id": did, "variable_id": VAR,
                             "value": float(v), "quality_status": "estimated", "source": source})
        print(f"{key} {year}: district sum {district_sum:,} = published county sum {county_sum:,} "
              f"(B25049 totals match B25003 occupied units: {sum(totals[c] for c in county_geoids):,})")

    rows = [r for r in all_rows if r["variable_id"] != VAR] + new_rows
    rows.sort(key=lambda r: (r["period"], r["area_id"], r["variable_id"]))
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "area_id", "variable_id", "value", "quality_status", "source"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "value": str(float(r["value"]))})
    print(f"{key}: wrote {len(new_rows)} {VAR} rows for {len(districts)} districts x {len(YEARS)} periods")


if __name__ == "__main__":
    main()
