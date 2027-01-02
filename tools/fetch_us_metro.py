# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Fetch district boundaries and values for a US metro observatory city.

One generic builder for the US cities in this fork (Austin metro,
Houston-Galveston, Dallas-Fort Worth, Gainesville FL). The districts are
the metro's incorporated places of meaningful size plus one remainder
district per county (unincorporated land and the places below the size
threshold), inside the council-of-governments county frame the owner
chose for each metro.

Values are the US Census Bureau's own published ACS 5-year figures, read
from the Bureau's key-free table-based summary files (the Census API now
refuses data queries without an API key, and none is held):

  district (place)  = sum of the place's published place-within-county
                      figures (ACS summary level 155) over the metro
                      counties, tables B01003 (population) and B25003
                      (occupied housing units, the household count)
  county remainder  = the published county total (level 050) minus the
                      parts of the places shown as districts
  urban area        = geodesic area of the district boundary

Periods are the ACS 2021 and ACS 2023 five-year vintages. Boundaries are
the TIGER/Line 2024 place and county polygons; a place polygon is clipped
to the metro counties, and a remainder is its county minus the district
places inside it. Nothing is estimated by tract allocation: the earlier
centroid and area-weighted tract experiments missed the Bureau's own
published place totals by a median of 45 and 32 percent on fast-growing
edge cities, so the build uses the published figures themselves and says
so in each city's sources registry.

Writes, per metro:
  city_workspaces/<city>/spatial/boundaries/districts.geojson
  city_workspaces/<city>/spatial/district_values.csv

Downloads are cached under .cache/us-geo/ (shared by all US metros).
Run with a Python that has pyshp, shapely 2 or newer and pyproj.

  python3 tools/fetch_us_metro.py austin
"""

from __future__ import annotations

import csv
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "us-geo"
UA = {"User-Agent": "urban-observatory-fetch/1.0 (US metro city build)"}
YEARS = ("2021", "2023")
POP_TABLE, HH_TABLE = "B01003", "B25003"
THRESHOLD = 2500  # metro-part population in ACS 2023 for a place to be a district

METROS = {
    "austin": {
        "state": "48",
        "counties": {  # geoid -> (name_en, name_ar)
            "48453": ("Travis County", "مقاطعة ترافيس"),
            "48491": ("Williamson County", "مقاطعة ويليامسون"),
            "48209": ("Hays County", "مقاطعة هايز"),
            "48021": ("Bastrop County", "مقاطعة باستروب"),
            "48055": ("Caldwell County", "مقاطعة كالدويل"),
        },
        # Arabic names keyed by the place name as TIGER prints it (place
        # FIPS codes are read from the data, never written from memory)
        "place_ar": {
            "Austin": "أوستن", "Round Rock": "راوند روك",
            "Georgetown": "جورجتاون", "Cedar Park": "سيدار بارك",
            "San Marcos": "سان ماركوس", "Leander": "ليندر",
            "Pflugerville": "فلوغرفيل", "Kyle": "كايل", "Hutto": "هاتو",
            "Lakeway": "ليكواي", "Manor": "مانور", "Taylor": "تايلور",
            "Buda": "بودا", "Lockhart": "لوكهارت", "Elgin": "إلجين",
            "Bastrop": "باستروب", "Lago Vista": "لاغو فيستا",
            "Bee Cave": "بي كيف", "Liberty Hill": "ليبرتي هيل",
            "Dripping Springs": "دريبينغ سبرينغز", "Luling": "لولينغ",
            "Smithville": "سميثفيل", "West Lake Hills": "ويست ليك هيلز",
            "Wimberley": "ويمبرلي", "Briarcliff": "برايركلف",
            "Jarrell": "جاريل", "The Hills": "ذا هيلز",
        },
    },
    "houston": {
        "state": "48",
        "counties": {  # the 13-county Houston-Galveston Area Council region
            "48201": ("Harris County", "مقاطعة هاريس"),
            "48157": ("Fort Bend County", "مقاطعة فورت بند"),
            "48339": ("Montgomery County", "مقاطعة مونتغومري"),
            "48039": ("Brazoria County", "مقاطعة برازوريا"),
            "48167": ("Galveston County", "مقاطعة غالفستون"),
            "48291": ("Liberty County", "مقاطعة ليبرتي"),
            "48071": ("Chambers County", "مقاطعة تشامبرز"),
            "48473": ("Waller County", "مقاطعة والر"),
            "48015": ("Austin County", "مقاطعة أوستن"),
            "48089": ("Colorado County", "مقاطعة كولورادو"),
            "48321": ("Matagorda County", "مقاطعة ماتاغوردا"),
            "48471": ("Walker County", "مقاطعة ووكر"),
            "48481": ("Wharton County", "مقاطعة وارتون"),
        },
        "place_ar": {
            "Houston": "هيوستن", "Pasadena": "باسادينا", "Pearland": "بيرلاند",
            "League City": "ليغ سيتي", "Sugar Land": "شوغر لاند",
            "Conroe": "كونرو", "Baytown": "بايتاون",
            "Missouri City": "ميزوري سيتي", "Texas City": "تكساس سيتي",
            "Galveston": "غالفستون", "Huntsville": "هانتسفيل",
            "Friendswood": "فريندزوود", "Rosenberg": "روزنبرغ",
            "La Porte": "لا بورت", "Deer Park": "دير بارك",
            "Lake Jackson": "ليك جاكسون", "Alvin": "ألفين",
            "Fulshear": "فولشير", "Katy": "كاتي", "Dickinson": "ديكنسون",
            "Angleton": "أنغليتون", "La Marque": "لا مارك",
            "Bay City": "باي سيتي", "Stafford": "ستافورد",
            "Bellaire": "بيلير", "Humble": "همبل",
            "South Houston": "ساوث هيوستن",
            "West University Place": "ويست يونيفيرسيتي بليس",
            "Seabrook": "سيبروك", "Tomball": "تومبول", "Manvel": "مانفيل",
            "Santa Fe": "سانتا في", "Webster": "ويبستر",
            "El Campo": "إل كامبو", "Richmond": "ريتشموند",
            "Iowa Colony": "أيوا كولوني", "Clute": "كلوت",
            "Freeport": "فريبورت", "Galena Park": "غالينا بارك",
            "Jacinto City": "جاسينتو سيتي", "Dayton": "دايتون",
            "Wharton": "وارتون", "Liberty": "ليبرتي",
            "Mont Belvieu": "مونت بيلفيو", "Prairie View": "برايري فيو",
            "Cleveland": "كليفلاند", "Jersey Village": "جيرسي فيليج",
            "Hitchcock": "هيتشكوك", "Sealy": "سيلي", "Willis": "ويليس",
            "Hempstead": "هيمبستيد", "Brookshire": "بروكشاير",
            "Nassau Bay": "ناساو باي", "Richwood": "ريتشوود",
            "Meadows Place": "ميدوز بليس", "Palacios": "بالاسيوس",
            "Hunters Creek Village": "هانترز كريك فيليج",
            "Spring Valley Village": "سبرينغ فالي فيليج",
            "Bellville": "بيلفيل", "Weston Lakes": "ويستون ليكس",
            "Bunker Hill Village": "بانكر هيل فيليج",
            "Columbus": "كولومبوس",
            "Taylor Lake Village": "تايلور ليك فيليج",
            "West Columbia": "ويست كولومبيا", "Shenandoah": "شيناندوا",
            "Sweeny": "سويني", "Eagle Lake": "إيغل ليك",
            "Weimar": "وايمار", "Magnolia": "ماغنوليا",
            "Beach City": "بيتش سيتي",
            "Piney Point Village": "بايني بوينت فيليج",
            "Needville": "نيدفيل", "Waller": "والر",
            "Oak Ridge North": "أوك ريدج نورث", "El Lago": "إل لاغو",
            "Brazoria": "برازوريا", "Roman Forest": "رومان فورست",
            "East Bernard": "إيست برنارد", "Anahuac": "أناهواك",
            "Panorama Village": "بانوراما فيليج",
        },
    },
    "dfw": {
        "state": "48",
        "counties": {  # the 16-county NCTCOG region (Texas Planning Region 4)
            "48113": ("Dallas County", "مقاطعة دالاس"),
            "48439": ("Tarrant County", "مقاطعة تارانت"),
            "48085": ("Collin County", "مقاطعة كولين"),
            "48121": ("Denton County", "مقاطعة دينتون"),
            "48139": ("Ellis County", "مقاطعة إليس"),
            "48251": ("Johnson County", "مقاطعة جونسون"),
            "48257": ("Kaufman County", "مقاطعة كوفمان"),
            "48367": ("Parker County", "مقاطعة باركر"),
            "48231": ("Hunt County", "مقاطعة هانت"),
            "48497": ("Wise County", "مقاطعة وايز"),
            "48221": ("Hood County", "مقاطعة هود"),
            "48397": ("Rockwall County", "مقاطعة روكوول"),
            "48349": ("Navarro County", "مقاطعة نافارو"),
            "48143": ("Erath County", "مقاطعة إيراث"),
            "48363": ("Palo Pinto County", "مقاطعة بالو بينتو"),
            "48425": ("Somervell County", "مقاطعة سومرفيل"),
        },
        "place_ar": {
            "Dallas": "دالاس", "Fort Worth": "فورت وورث",
            "Arlington": "أرلينغتون", "Plano": "بلانو", "Irving": "إيرفينغ",
            "Garland": "غارلاند", "Frisco": "فريسكو", "McKinney": "ماكيني",
            "Grand Prairie": "غراند برايري", "Mesquite": "مسكيت",
            "Denton": "دينتون", "Carrollton": "كارولتون",
            "Lewisville": "لويسفيل", "Richardson": "ريتشاردسون",
            "Allen": "ألين", "Flower Mound": "فلاور ماوند",
            "Mansfield": "مانسفيلد",
            "North Richland Hills": "نورث ريتشلاند هيلز",
            "Rowlett": "روليت", "Euless": "يوليس", "Wylie": "وايلي",
            "DeSoto": "ديسوتو", "Little Elm": "ليتل إلم",
            "Burleson": "بيرلسون", "Grapevine": "غرايبفاين",
            "Rockwall": "روكوول", "Bedford": "بيدفورد",
            "Cedar Hill": "سيدار هيل", "Haltom City": "هالتوم سيتي",
            "Keller": "كيلر", "The Colony": "ذا كولوني",
            "Waxahachie": "واكساهاتشي", "Coppell": "كوبيل",
            "Lancaster": "لانكستر", "Hurst": "هيرست",
            "Duncanville": "دانكانفيل", "Midlothian": "ميدلوثيان",
            "Farmers Branch": "فارمرز برانش", "Prosper": "بروسبر",
            "Weatherford": "ويذرفورد", "Cleburne": "كليبورن",
            "Southlake": "ساوثلايك", "Greenville": "غرينفيل",
            "Sachse": "ساكسي", "Forney": "فورني",
            "Balch Springs": "بالش سبرينغز", "Celina": "سيلينا",
            "Colleyville": "كوليفيل", "Corsicana": "كورسيكانا",
            "University Park": "يونيفيرسيتي بارك", "Saginaw": "ساغيناو",
            "Benbrook": "بينبروك", "Watauga": "واتاوغا",
            "Corinth": "كورينث", "Ennis": "إينيس",
            "Stephenville": "ستيفنفيل", "Murphy": "مورفي", "Anna": "آنا",
            "Princeton": "برينستون", "Fate": "فايت", "Terrell": "تيريل",
            "Crowley": "كراولي", "Seagoville": "سيغوفيل",
            "White Settlement": "وايت سيتلمنت", "Melissa": "ميليسا",
            "Royse City": "رويس سيتي", "Glenn Heights": "غلين هايتس",
            "Addison": "أديسون", "Highland Village": "هايلاند فيليج",
            "Red Oak": "ريد أوك", "Mineral Wells": "مينيرال ويلز",
            "Forest Hill": "فورست هيل", "Azle": "أزل",
            "Trophy Club": "تروفي كلوب", "Granbury": "غرانبري",
            "Fairview": "فيرفيو", "Heath": "هيث", "Roanoke": "روانوك",
            "Sanger": "سانغر", "Commerce": "كوميرس",
            "Kennedale": "كينيدال", "Highland Park": "هايلاند بارك",
            "Richland Hills": "ريتشلاند هيلز", "Joshua": "جوشوا",
            "Providence Village": "بروفيدنس فيليج",
            "Sunnyvale": "صنيفيل", "Lucas": "لوكاس", "Kaufman": "كوفمان",
            "Lake Dallas": "ليك دالاس", "River Oaks": "ريفر أوكس",
            "Northlake": "نورثلايك", "Decatur": "ديكاتور",
            "Aubrey": "أوبري", "Keene": "كين",
            "Bridgeport": "بريدجبورت", "Everman": "إيفرمان",
            "Krum": "كرام", "Wilmer": "ويلمر", "Venus": "فينوس",
            "Parker": "باركر", "Hutchins": "هاتشينز", "Lavon": "لافون",
            "Willow Park": "ويلو بارك", "Aledo": "أليدو",
            "Alvarado": "ألفارادو", "Oak Point": "أوك بوينت",
            "Sansom Park": "سانسوم بارك", "Hickory Creek": "هيكوري كريك",
            "Justin": "جاستن", "Argyle": "أرغايل",
            "Pilot Point": "بايلوت بوينت", "Lake Worth": "ليك وورث",
            "Josephine": "جوزفين", "Crandall": "كراندال",
            "Ovilla": "أوفيلا", "McLendon-Chisholm": "ماكليندون-تشيشولم",
            "Farmersville": "فارمرزفيل",
            "Edgecliff Village": "إيدجكليف فيليج",
            "Cockrell Hill": "كوكريل هيل", "Springtown": "سبرينغتاون",
            "Mabank": "مابانك", "Dublin": "دبلن", "Annetta": "أنيتا",
            "Reno": "رينو", "DeCordova": "ديكوردوفا",
            "Double Oak": "دبل أوك", "Ferris": "فيريس",
            "Hackberry": "هاكبيري", "Shady Shores": "شادي شورز",
            "Combine": "كومباين", "Glen Rose": "غلين روز",
            "Talty": "تالتي", "Haslet": "هاسلت",
            "Westworth Village": "ويستوورث فيليج",
            "Caddo Mills": "كادو ميلز", "Ponder": "بوندر",
        },
    },
    "gainesville": {
        "state": "12",
        "counties": {  # the Gainesville FL metropolitan statistical area
            "12001": ("Alachua County", "مقاطعة ألاتشوا"),
            "12075": ("Levy County", "مقاطعة ليفي"),
        },
        "place_ar": {
            "Gainesville": "غينزفيل", "Alachua": "ألاتشوا",
            "Newberry": "نيوبيري", "High Springs": "هاي سبرينغز",
            "Williston": "ويليستون",
        },
    },
    "orlando": {
        "state": "12",
        "counties": {  # the Orlando-Kissimmee-Sanford FL metropolitan statistical area (CBSA 36740)
            "12069": ("Lake County", "مقاطعة ليك"),
            "12095": ("Orange County", "مقاطعة أورانج"),
            "12097": ("Osceola County", "مقاطعة أوسيولا"),
            "12117": ("Seminole County", "مقاطعة سيمينول"),
        },
        "place_ar": {
            "Orlando": "أورلاندو", "Kissimmee": "كيسيمي",
            "Sanford": "سانفورد", "St. Cloud": "سانت كلاود",
            "Apopka": "أبوبكا", "Ocoee": "أوكوي",
            "Winter Garden": "وينتر غاردن", "Altamonte Springs": "ألتامونت سبرينغز",
            "Clermont": "كليرمونت", "Oviedo": "أوفييدو",
            "Winter Springs": "وينتر سبرينغز", "Winter Park": "وينتر بارك",
            "Casselberry": "كاسلبيري", "Leesburg": "ليزبرغ",
            "Eustis": "يوستيس", "Groveland": "غروفلاند",
            "Tavares": "تافاريس", "Maitland": "مايتلاند",
            "Mount Dora": "ماونت دورا", "Lake Mary": "ليك ماري",
            "Lady Lake": "ليدي ليك", "Longwood": "لونغوود",
            "Minneola": "مينيولا", "Fruitland Park": "فروتلاند بارك",
            "Mascotte": "ماسكوت", "Belle Isle": "بيل آيل",
            "Umatilla": "أوماتيلا", "Oakland": "أوكلاند",
            "Windermere": "ويندرمير", "Edgewood": "إيدجوود",
            "Eatonville": "إيتونفيل", "Astatula": "أستاتولا",
        },
    },
}


def download(url: str, name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req) as res, open(path, "wb") as fh:
            fh.write(res.read())
    return path


def tiger(state: str, layer: str) -> Path:
    name = f"tl_2024_{state}_{layer}.zip" if layer != "county" else "tl_2024_us_county.zip"
    url = f"https://www2.census.gov/geo/tiger/TIGER2024/{layer.upper()}/{name}"
    return download(url, name)


def read_tiger(path: Path):
    """[(record dict, shapely geometry)] from a TIGER shapefile zip."""
    import shapefile
    from shapely.geometry import shape

    base = path.stem
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        stem = next(n[:-4] for n in names if n.endswith(".shp"))
        reader = shapefile.Reader(
            shp=io.BytesIO(zf.read(stem + ".shp")),
            dbf=io.BytesIO(zf.read(stem + ".dbf")),
            shx=io.BytesIO(zf.read(stem + ".shx")),
        )
    fields = [f[0] for f in reader.fields[1:]]
    return [
        (dict(zip(fields, list(rec))), shape(shp.__geo_interface__))
        for rec, shp in zip(reader.records(), reader.shapes())
    ]


def acs_table(year: str, table: str) -> Path:
    name = f"acsdt5y{year}-{table.lower()}.dat"
    url = (
        "https://www2.census.gov/programs-surveys/acs/summary_file/"
        f"{year}/table-based-SF/data/5YRData/{name}"
    )
    return download(url, name)


def load_acs(year: str):
    """Published ACS figures for one vintage.

    Returns (parts, counties): parts maps (place_fips, county_geoid) to
    (population, households) from summary level 155, counties maps the
    county geoid to the same pair from level 050. Households are the
    occupied housing units of table B25003.
    """
    wanted = {}
    # Households are B25003 column E001: the table's universe is occupied
    # housing units, so its total is the occupied-unit count. E002 would
    # be owner-occupied units only (E002 + E003 = E001); an earlier
    # version of this script read E002 and understated households in all
    # four US cities, corrected 2026-12-30.
    for table, col in ((POP_TABLE, "E001"), (HH_TABLE, "E001")):
        path = acs_table(year, table)
        with open(path, encoding="utf-8-sig") as fh:
            reader = csv.reader(fh, delimiter="|")
            header = next(reader)
            gi = header.index("GEO_ID")
            ei = header.index(f"{table}_{col}")
            for row in reader:
                gid = row[gi]
                if gid.startswith(("1550000US", "0500000US")):
                    wanted.setdefault(gid, {})[table] = int(row[ei])
    parts, counties = {}, {}
    for gid, vals in wanted.items():
        if POP_TABLE not in vals or HH_TABLE not in vals:
            continue
        body = gid.split("US", 1)[1]
        pair = (vals[POP_TABLE], vals[HH_TABLE])
        if gid.startswith("155"):
            # state(2) + place(5) + county(3)
            parts[(body[2:7], body[0:2] + body[7:10])] = pair
        else:
            counties[body] = pair
    return parts, counties


def main():
    from pyproj import Geod
    from shapely.ops import unary_union

    geod = Geod(ellps="WGS84")

    def area_km2(geom) -> float:
        area, _ = geod.geometry_area_perimeter(geom)
        return abs(area) / 1e6

    key = sys.argv[1]
    cfg = METROS[key]
    state = cfg["state"]
    county_geoids = set(cfg["counties"])
    workspace = ROOT / "city_workspaces" / key / "spatial"

    county_geoms = {
        d["GEOID"]: g
        for d, g in read_tiger(tiger(state, "county"))
        if d["GEOID"] in county_geoids
    }
    assert set(county_geoms) == county_geoids, "a metro county is missing from TIGER"
    metro = unary_union(list(county_geoms.values()))

    places = {}
    for d, g in read_tiger(tiger(state, "place")):
        if d["STATEFP"] != state or not d["CLASSFP"].startswith("C"):
            continue  # incorporated places only; CDPs are not districts
        clipped = g.intersection(metro)
        if not clipped.is_empty:
            places[d["PLACEFP"]] = (d["NAME"], clipped)

    acs = {year: load_acs(year) for year in YEARS}
    parts23, _ = acs[YEARS[-1]]

    # district selection: metro-part population in the latest vintage
    metro_pop = {}
    for (placefp, county), (pop, _hh) in parts23.items():
        if county in county_geoids and placefp in places:
            metro_pop[placefp] = metro_pop.get(placefp, 0) + pop
    selected = sorted(
        (fp for fp, pop in metro_pop.items() if pop >= THRESHOLD),
        key=lambda fp: -metro_pop[fp],
    )
    missing_ar = [places[fp][0] for fp in selected if places[fp][0] not in cfg["place_ar"]]
    assert not missing_ar, f"no Arabic name configured for: {missing_ar}"

    features = []  # (id, name_en, name_ar, borough_en, borough_ar, geometry)
    rows = []

    def add_rows(area_id: str, values: dict, source_for):
        for period in YEARS:
            for var, pair_idx in (("VAR_POP_TOTAL", 0), ("VAR_HOUSEHOLDS_TOTAL", 1)):
                if period in values and values[period] is not None:
                    rows.append({
                        "period": period, "area_id": area_id, "variable_id": var,
                        "value": float(values[period][pair_idx]),
                        "quality_status": "estimated",
                        "source": source_for(period, var),
                    })

    place_geoms = {}
    for fp in selected:
        name, geom = places[fp]
        place_geoms[fp] = geom
        did = f"{key[:2].upper()}{fp}"
        # borough: the county holding the largest share of the place polygon
        home = max(county_geoms, key=lambda c: geom.intersection(county_geoms[c]).area)
        features.append((did, name, cfg["place_ar"][name],
                         cfg["counties"][home][0], cfg["counties"][home][1], geom))
        values = {}
        for period in YEARS:
            parts, _ = acs[period]
            vals = [parts[(fp, c)] for c in county_geoids if (fp, c) in parts]
            values[period] = (
                (sum(v[0] for v in vals), sum(v[1] for v in vals)) if vals else None
            )
        add_rows(did, values, lambda p, v, name=name: (
            f"US Census Bureau, American Community Survey {p} 5-year estimates, "
            f"table {'B01003' if v == 'VAR_POP_TOTAL' else 'B25003'}, "
            f"{name} (place within the metro counties)"))

    for county in sorted(county_geoids):
        cname, cname_ar = cfg["counties"][county]
        inside = unary_union(
            [g.intersection(county_geoms[county]) for g in place_geoms.values()]
        )
        rest = county_geoms[county].difference(inside)
        assert not rest.is_empty, f"{cname}: remainder geometry is empty"
        did = f"{key[:2].upper()}R{county[2:]}"
        features.append((did, f"Rest of {cname}", f"بقية {cname_ar}",
                         cname, cname_ar, rest))
        values = {}
        for period in YEARS:
            parts, counties = acs[period]
            total = counties.get(county)
            if total is None:
                values[period] = None
                continue
            sub = [parts[(fp, county)] for fp in selected if (fp, county) in parts]
            values[period] = (
                total[0] - sum(v[0] for v in sub),
                total[1] - sum(v[1] for v in sub),
            )
        add_rows(did, values, lambda p, v, cname=cname: (
            f"Urban Observatory, {cname} total minus the district places in it "
            f"(US Census Bureau, American Community Survey {p} 5-year estimates, "
            f"table {'B01003' if v == 'VAR_POP_TOTAL' else 'B25003'})"))

    for did, _en, _ar, _ben, _bar, geom in features:
        for period in YEARS:
            rows.append({
                "period": period, "area_id": did,
                "variable_id": "VAR_URBAN_AREA_SQKM",
                "value": round(area_km2(geom), 4),
                "quality_status": "validated",
                "source": "Urban Observatory, geodesic area of the district boundary "
                "(US Census Bureau, TIGER/Line 2024)",
            })
    rows.sort(key=lambda r: (r["period"], r["area_id"], r["variable_id"]))

    (workspace / "boundaries").mkdir(parents=True, exist_ok=True)
    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "id": did, "name_en": name_en, "name_ar": name_ar,
                    "borough_en": borough_en, "borough_ar": borough_ar,
                    "area_m2": int(round(area_km2(geom) * 1e6)),
                },
                "geometry": json.loads(json.dumps(geom.__geo_interface__)),
            }
            for did, name_en, name_ar, borough_en, borough_ar, geom in features
        ],
    }
    (workspace / "boundaries" / "districts.geojson").write_text(
        json.dumps(fc, ensure_ascii=False), encoding="utf-8")
    with open(workspace / "district_values.csv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["period", "area_id", "variable_id", "value",
                            "quality_status", "source"])
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "value": str(float(r["value"]))})

    total23 = sum(r["value"] for r in rows
                  if r["period"] == YEARS[-1] and r["variable_id"] == "VAR_POP_TOTAL")
    county23 = sum(acs[YEARS[-1]][1][c][0] for c in county_geoids)
    print(f"{key}: {len(features)} districts "
          f"({len(selected)} places, {len(county_geoids)} county remainders)")
    print(f"district value rows: {len(rows)}")
    print(f"ACS {YEARS[-1]} population, districts sum {total23:,.0f} "
          f"vs published county sum {county23:,} (must be equal)")


if __name__ == "__main__":
    main()
