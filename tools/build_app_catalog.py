# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Build the unified catalog + seed workspace for the Observatory app (ui/observatory).

Merges:
  - indicator_knowledge_base/official_indicators.json   (253 official indicators, official Arabic names)
  - indicator_knowledge_base/official_indicator_variables.json (34 KB variables)
  - indicator_knowledge_base/expected_data_owners.json
  - indicator_knowledge_base/frameworks.json
  - data/indicators.json + data/variables.json + formulas/formula_registry.json (10 operational starters)
  - data/values.csv, data/targets.csv, city workspace Amsterdam submissions (seed data)

Outputs:
  ui/observatory/data/catalog.json         immutable bilingual indicator catalog (source/tests only)
  ui/observatory/data/catalog.bin          gzip of catalog.json — the file the SPA loads (ship this, not the .json)
  ui/observatory/data/seed_workspace.json  default demo workspace (3 cities, programs, agencies, values)
  ui/observatory/data/sources.json         where every Amsterdam value comes from, for the app's Sources page
  ui/observatory/data/sources_strasbourg-kehl.json
                                           the same for Strasbourg-Kehl (one registry per city)
  ui/observatory/data/SOURCES.txt          both registries, as readable text that travels with the data files
                                           (from city_workspaces/<city>/sources.json)

File-first rule: pure stdlib, no network, no database.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import shutil
import io
import json
import textwrap
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "ui" / "observatory" / "data"

# ---------------------------------------------------------------- bilingual maps

DOMAIN_LABELS = {
    "society": ("المجتمع والسكان", "Society & Population"),
    "environment": ("البيئة", "Environment"),
    "governance": ("الحوكمة", "Governance"),
    "housing": ("الإسكان", "Housing"),
    "mobility": ("التنقل والنقل", "Mobility & Transport"),
    "utilities": ("المرافق", "Utilities"),
    "poverty": ("الفقر", "Poverty"),
    "basic_services": ("الخدمات الأساسية", "Basic Services"),
    "food_security": ("الأمن الغذائي", "Food Security"),
    "health": ("الصحة", "Health"),
    "education": ("التعليم", "Education"),
    "gender": ("المساواة بين الجنسين", "Gender Equality"),
    "water": ("المياه والصرف", "Water & Sanitation"),
    "energy": ("الطاقة", "Energy"),
    "economy": ("الاقتصاد والعمل", "Economy & Work"),
    "infrastructure": ("البنية التحتية", "Infrastructure"),
    "inequality": ("الحد من اللامساواة", "Reduced Inequality"),
    "land_use": ("استخدامات الأراضي", "Land Use"),
    "culture": ("الثقافة والتراث", "Culture & Heritage"),
    "public_space": ("الفضاء العام", "Public Space"),
    "resilience": ("المرونة الحضرية", "Urban Resilience"),
    "safety": ("السلامة العامة", "Public Safety"),
    "waste": ("إدارة النفايات", "Waste Management"),
    "urban": ("التنمية الحضرية", "Urban Development"),
    "climate": ("المناخ", "Climate"),
    "biodiversity": ("التنوع الحيوي", "Biodiversity"),
    "partnerships": ("الشراكات", "Partnerships"),
    "consumption": ("الاستهلاك والإنتاج", "Consumption & Production"),
    "consumption_production": ("الاستهلاك والإنتاج", "Consumption & Production"),
    "technology": ("التقنية والابتكار", "Technology & Innovation"),
    "ecosystems": ("النظم البيئية", "Ecosystems"),
    "marine": ("البيئة البحرية", "Marine Environment"),
}

UNIT_LABELS = {
    "people": ("نسمة", "people"),
    "percent": ("٪", "%"),
    "sqkm": ("كم²", "km²"),
    "sqm": ("م²", "m²"),
    "sqm_per_person": ("م² لكل فرد", "m² per person"),
    "people_per_sqkm": ("نسمة/كم²", "people per km²"),
    "households": ("أسرة معيشية", "households"),
    "ug_per_m3": ("ميكروغرام/م³", "µg/m³"),
    "ug/m3": ("ميكروغرام/م³", "µg/m³"),
    "deaths_per_100k_population": ("وفاة لكل 100 ألف نسمة", "deaths per 100k"),
    "per_100000_population": ("لكل 100 ألف نسمة", "per 100,000 people"),
    "index": ("مؤشر مركب", "index"),
    "ratio": ("نسبة", "ratio"),
    "score": ("درجة", "score"),
    "number": ("عدد", "count"),
    "count": ("عدد", "count"),
    "see_metadata": ("حسب المنهجية الرسمية", "per official metadata"),
    "tonnes": ("طن", "tonnes"),
    "kwh": ("كيلوواط ساعة", "kWh"),
    "usd": ("دولار أمريكي", "USD"),
    "years": ("سنة", "years"),
    "hours": ("ساعة", "hours"),
    "km": ("كم", "km"),
    "per_1000_population": ("لكل 1000 نسمة", "per 1,000 people"),
    "per_1000_live_births": ("لكل 1000 مولود حي", "per 1,000 live births"),
    "kg_per_capita": ("كجم لكل فرد", "kg per capita"),
    "kwh_per_capita": ("كيلوواط ساعة لكل فرد", "kWh per capita"),
    "usd_per_capita": ("دولار لكل فرد", "USD per capita"),
    "litres_per_capita_per_day": ("لتر للفرد يوميًا", "litres per capita per day"),
    "mortality_rate": ("معدل وفيات", "mortality rate"),
    "tonnes_per_capita": ("طن لكل فرد", "tonnes per capita"),
    "co2_tonnes_per_capita": ("طن CO₂ لكل فرد", "tonnes CO₂ per capita"),
    "mbps": ("ميجابت/ثانية", "Mbps"),
    "hectares": ("هكتار", "hectares"),
    "local_currency": ("بالعملة المحلية", "local currency"),
    "boolean_or_score": ("درجة تقييم", "assessment score"),
    "scale_0_1": ("مقياس 0–1", "scale 0–1"),
    "boolean": ("نعم/لا", "yes/no"),
    "cities": ("مدينة", "cities"),
    "currency_per_capita": ("عملة لكل فرد", "currency per capita"),
    "disruptions": ("انقطاع", "disruptions"),
    "incidents": ("واقعة", "incidents"),
    "per_100k_people": ("لكل 100 ألف نسمة", "per 100,000 people"),
    "rate": ("معدل", "rate"),
    "samples": ("عينة", "samples"),
    "ug_m3": ("ميكروغرام/م³", "µg/m³"),
}

# starter owner_hint / values.csv owner strings -> canonical owner ids
OWNER_STRING_MAP = {
    "statistics authority": "OWNER_NATIONAL_STATISTICS",
    "national/statistical office": "OWNER_NATIONAL_STATISTICS",
    "planning authority": "OWNER_MUNICIPAL_PLANNING",
    "municipality/planning authority": "OWNER_MUNICIPAL_PLANNING",
    "transport authority": "OWNER_TRANSPORT_AUTHORITY",
    "transport/planning authority": "OWNER_TRANSPORT_AUTHORITY",
    "traffic authority": "OWNER_TRANSPORT_AUTHORITY",
    "environment authority": "OWNER_ENVIRONMENT_AUTHORITY",
    "water authority": "OWNER_WATER_UTILITY",
    "waste/municipality authority": "OWNER_WASTE_AUTHORITY",
    "waste authority": "OWNER_WASTE_AUTHORITY",
    "utilities/municipality": "OWNER_SERVICE_DELIVERY_UNIT",
    "utilities authority": "OWNER_SERVICE_DELIVERY_UNIT",
    "municipality": "OWNER_MUNICIPAL_PLANNING",
}

STATUS_FROM_QUALITY = {
    "validated": "validated",
    "estimated": "received",
    "pending": "received",
    "missing": "requested",
}


def load_json(rel: str):
    with open(ROOT / rel, encoding="utf-8") as fh:
        return json.load(fh)


def load_csv(rel: str):
    with open(ROOT / rel, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def map_owner(owner_string: str, fallback: str = "OWNER_MUNICIPAL_PLANNING") -> str:
    return OWNER_STRING_MAP.get((owner_string or "").strip().lower(), fallback)


def norm_unit(unit: str) -> str:
    return (unit or "").strip() or "see_metadata"


# ---------------------------------------------------------------- catalog build


def build_owners():
    kb = load_json("indicator_knowledge_base/expected_data_owners.json")["owners"]
    owners = {
        o["owner_id"]: {
            "id": o["owner_id"],
            "name_ar": o["name_ar"],
            "name_en": o["name_en"],
            "type": o.get("owner_type", "sector_authority"),
        }
        for o in kb
    }
    owners.setdefault(
        "OWNER_SERVICE_DELIVERY_UNIT",
        {
            "id": "OWNER_SERVICE_DELIVERY_UNIT",
            "name_ar": "وحدة تقديم الخدمات",
            "name_en": "Service delivery unit",
            "type": "municipal_department",
        },
    )
    return owners


def build_frameworks():
    kb = load_json("indicator_knowledge_base/frameworks.json")["frameworks"]
    frameworks = {
        f["framework_id"]: {
            "id": f["framework_id"],
            "name_ar": f["name_ar"],
            "name_en": f["name_en"],
            "type": f.get("framework_type", ""),
            "url": f.get("primary_url", ""),
        }
        for f in kb
    }
    frameworks["LOCAL"] = {
        "id": "LOCAL",
        "name_ar": "مؤشرات المرصد المحلية",
        "name_en": "Local Observatory Indicators",
        "type": "local",
        "url": "",
    }
    return frameworks


def load_extensions():
    """Load optional formulas and variable definitions for indexed indicators."""
    path = ROOT / "indicator_knowledge_base" / "completed_formula_extensions.json"
    if not path.exists():
        return {}, []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return {r["indicator_id"]: r for r in data.get("indicators", [])}, data.get("variables", [])


def load_translations():
    """Arabic translations of definitions/formula descriptions (optional overlay)."""
    path = ROOT / "indicator_knowledge_base" / "catalog_arabic_translations.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return {r["indicator_id"]: r for r in data.get("translations", [])}


def apply_translations(indicators, translations):
    for ind in indicators:
        tr = translations.get(ind["id"])
        if not tr:
            continue
        if tr.get("definition_ar") and ind.get("definition_en"):
            ind["definition_ar"] = tr["definition_ar"]
        if ind.get("formula"):
            if tr.get("formula_description_ar"):
                ind["formula"]["description_ar"] = tr["formula_description_ar"]
            if tr.get("assumptions_ar") and len(tr["assumptions_ar"]) == len(ind["formula"].get("assumptions", [])):
                ind["formula"]["assumptions_ar"] = tr["assumptions_ar"]
        disagg = ind.get("disaggregation") or []
        if tr.get("disaggregation_ar") and len(tr["disaggregation_ar"]) == len(disagg) and disagg:
            ind["disaggregation_ar"] = tr["disaggregation_ar"]


def build_variables(owners, ext_variables=()):
    variables = {}
    for v in ext_variables:
        variables[v["id"]] = {
            "id": v["id"],
            "name_ar": v["name_ar"],
            "name_en": v["name_en"],
            "unit": norm_unit(v.get("unit")),
            "data_type": v.get("data_type", "number"),
            "var_type": v.get("var_type", "measure"),
            "owner_id": v.get("owner_id") or "OWNER_NATIONAL_STATISTICS",
        }
    for v in load_json("indicator_knowledge_base/official_indicator_variables.json")["variables"]:
        variables[v["variable_id"]] = {
            "id": v["variable_id"],
            "name_ar": v["name_ar"],
            "name_en": v["name_en"],
            "unit": norm_unit(v.get("unit")),
            "data_type": v.get("data_type", "number"),
            "var_type": v.get("variable_type", "measure"),
            "owner_id": v.get("expected_owner_id") or "OWNER_NATIONAL_STATISTICS",
        }
    for v in load_json("data/variables.json")["variables"]:
        variables[v["variable_id"]] = {
            "id": v["variable_id"],
            "name_ar": v["name_ar"],
            "name_en": v["name_en"],
            "unit": norm_unit(v.get("unit")),
            "data_type": v.get("data_type", "number"),
            "var_type": "measure",
            "owner_id": map_owner(v.get("owner", "")),
            "description_en": v.get("description", ""),
        }
    missing_owner = [v["id"] for v in variables.values() if v["owner_id"] not in owners]
    if missing_owner:
        raise SystemExit(f"variables with unknown owner ids: {missing_owner}")
    return variables


def build_indicators(owners, variables, extensions=None):
    extensions = extensions or {}
    indicators = []

    formula_registry = {
        f["formula_id"]: f for f in load_json("formulas/formula_registry.json")["formulas"]
    }
    targets = {
        (t["indicator_id"], t["city_id"]): t for t in load_csv("data/targets.csv")
    }

    for ind in load_json("data/indicators.json")["indicators"]:
        formula = formula_registry.get(ind["formula_id"])
        indicators.append(
            {
                "id": ind["indicator_id"],
                "code": ind["code"],
                "name_ar": ind["name_ar"],
                "name_en": ind["name_en"],
                "definition_en": ind.get("definition", ""),
                "framework": "LOCAL",
                "framework_hint": ind.get("framework_hint", ""),
                "domain": ind["domain"],
                "theme": ind.get("theme", ""),
                "unit": norm_unit(ind.get("unit")),
                "status": "operational",
                "classification": "local",
                "difficulty": "low",
                "availability": "high",
                "goal": "",
                "sdg_target": "",
                "variables": ind.get("required_variables", []),
                "owner_id": map_owner(ind.get("owner_hint", "")),
                "direction": ind.get("target_direction", "higher_is_better"),
                "methodology_url": "",
                "evidence": "observatory",   # the Observatory's own formula, never an official method
                # the UN indicator it follows closely, and how the two differ
                **({"near_un": ind["un_counterpart"]} if ind.get("un_counterpart") else {}),
                "confidence": "high",
                "formula": {
                    "expression": formula["expression"],
                    "description_en": formula.get("description", ""),
                    "output_unit": norm_unit(formula.get("output_unit")),
                    "assumptions": formula.get("assumptions", []),
                }
                if formula
                else None,
            }
        )

    for ind in load_json("indicator_knowledge_base/official_indicators.json")["indicators"]:
        ready = ind.get("implementation_status") == "implementation_ready"
        formula_expr = ind.get("formula_expression")
        definition = ind.get("definition") or ""
        if definition.strip() == (ind.get("name_en") or "").strip():
            definition = ""
        disagg = [
            d for d in ind.get("disaggregation_needs", []) if d != "see official metadata"
        ]
        ext = extensions.get(ind["indicator_id"])
        record = {
            "id": ind["indicator_id"],
            "code": ind.get("official_code", ""),
            "name_ar": ind["name_ar"],
            "name_en": ind["name_en"],
            "definition_en": definition,
            "framework": ind.get("framework_id", "UN_SDG_GLOBAL"),
            "framework_hint": "",
            "domain": ind.get("domain", "governance"),
            "theme": ind.get("theme", ""),
            "unit": norm_unit(ind.get("unit")),
            "status": "ready" if ready else "indexed",
            "classification": ind.get("classification", "official"),
            "difficulty": ind.get("implementation_difficulty", ""),
            "availability": ind.get("data_availability_expectation", ""),
            "goal": ind.get("goal", ""),
            "sdg_target": ind.get("target", ""),
            "variables": ind.get("required_variables", []),
            "owner_id": ind.get("expected_source_owner_id") or "OWNER_NATIONAL_STATISTICS",
            "direction": "",
            "methodology_url": ind.get("methodology_source_url", ""),
            "disaggregation": disagg,
            # a proxy is never the official method, whatever its formula was read from
            "evidence": ("proxy" if "proxy" in (ind.get("classification"), ind.get("evidence")) else "official_metadata") if ready else "",
            "confidence": "high" if ready else "",
            "formula": {
                "expression": formula_expr,
                "description_en": ind.get("formula_description", ""),
                "output_unit": norm_unit(ind.get("unit")),
                "assumptions": [],
            }
            if ready and formula_expr
            else None,
        }
        if ext and not ready:
            record.update(
                {
                    "unit": norm_unit(ext.get("unit")),
                    "status": "ready",
                    "difficulty": ext.get("difficulty", record["difficulty"]),
                    "availability": ext.get("availability", record["availability"]),
                    "variables": ext.get("required_variable_ids") or [v["id"] for v in ext.get("required_variables", [])],
                    "evidence": ext.get("evidence", "title_derived"),
                    "confidence": ext.get("confidence", "medium"),
                    "formula": {
                        "expression": ext["formula_expression"],
                        "description_en": ext.get("formula_description", ""),
                        "output_unit": norm_unit(ext.get("unit")),
                        "assumptions": [],
                    },
                }
            )
            if ext.get("notes"):
                record["completion_notes"] = ext["notes"]
        indicators.append(record)

    # integrity checks
    seen = set()
    un_names = {i["id"]: f"SDG {i['code']}" for i in indicators if i["framework"] == "UN_SDG_GLOBAL"}
    for ind in indicators:
        near = ind.get("near_un", {})
        if near and not all(near.get(k) for k in ("name", "document", "differs_en", "differs_ar")):
            raise SystemExit(f"{ind['id']}: un_counterpart needs its name, document and the differences in both languages")
        for note in near.get("cities", {}).values():
            if not (note.get("note_en") and note.get("note_ar")):
                raise SystemExit(f"{ind['id']}: a city's note needs both languages")
        if near.get("indicator") and un_names.get(near["indicator"]) != near["name"]:
            raise SystemExit(f"{ind['id']}: {near['indicator']} is not {near['name']} in the catalog")
        if (ind["framework"] == "LOCAL") != (ind["evidence"] == "observatory"):
            raise SystemExit(f"{ind['id']}: only the Observatory's own indicators carry its own method")
        if ind["classification"] == "proxy" and ind["evidence"] != "proxy":
            raise SystemExit(f"{ind['id']}: a proxy cannot carry the official method")
        if ind["id"] in seen:
            raise SystemExit(f"duplicate indicator id {ind['id']}")
        seen.add(ind["id"])
        if ind["owner_id"] not in owners:
            raise SystemExit(f"{ind['id']}: unknown owner {ind['owner_id']}")
        for var in ind["variables"]:
            if var not in variables:
                raise SystemExit(f"{ind['id']}: unknown variable {var}")
        if ind["status"] in ("operational", "ready") and not ind["formula"]:
            raise SystemExit(f"{ind['id']}: computable status but no formula")
        if ind["domain"] not in DOMAIN_LABELS:
            raise SystemExit(f"{ind['id']}: domain {ind['domain']} missing bilingual label")

    return indicators, targets


# ---------------------------------------------------------------- seed workspace


def seed_agencies_from_owners(owner_ids, owners):
    agencies = []
    for oid in owner_ids:
        o = owners[oid]
        agencies.append(
            {
                "id": "agency_" + oid.lower().removeprefix("owner_"),
                "owner_id": oid,
                "name_ar": o["name_ar"],
                "name_en": o["name_en"],
                "type": o["type"],
                "contact_name": "",
                "contact_email": "",
            }
        )
    return agencies


def is_meta(ind):
    """a meta indicator measures the data process (input completeness), not the city"""
    return "completeness_pct" in json.dumps(ind.get("formula", {}).get("expression", ""))


def program_variables(program_ids, indicators_by_id):
    """the variables a program asks for: the inputs of its indicators, a meta indicator's
    only when the program has nothing else (same rule as programVariables in js/core/store.js)"""
    inds = [indicators_by_id[pid] for pid in program_ids]
    real = [i for i in inds if not is_meta(i)] or inds
    return sorted({v for i in real for v in i["variables"]})


def seed_city_from_values(profile, program_ids, value_rows, indicators_by_id, variables, owners,
                          agencies=None, agency_by_owner=None):
    var_ids = program_variables(program_ids, indicators_by_id)
    owner_ids = sorted({variables[v]["owner_id"] for v in var_ids})
    if agencies is None:
        agencies = seed_agencies_from_owners(owner_ids, owners)
        agency_by_owner = {a["owner_id"]: a["id"] for a in agencies}

    values = {}
    assignments = {}
    for row in value_rows:
        vid = row["variable_id"]
        if vid not in variables:
            continue
        quality = (row.get("quality_status") or "pending").strip()
        raw = (row.get("value") or "").strip()
        values[vid] = {
            "value": float(raw) if raw else None,
            "quality": quality,
            "source": row.get("source", ""),
            "updated": row.get("last_updated", ""),
        }
        owner_id = variables[vid]["owner_id"]
        assignments[vid] = {
            "agency_id": agency_by_owner.get(owner_id, agencies[0]["id"]),
            "status": STATUS_FROM_QUALITY.get(quality, "requested"),
            "due": "",
            "note": "",
        }
    for vid in var_ids:
        if vid not in assignments:
            owner_id = variables[vid]["owner_id"]
            assignments[vid] = {
                "agency_id": agency_by_owner.get(owner_id, agencies[0]["id"]),
                "status": "not_started",
                "due": "",
                "note": "",
            }
            values.setdefault(vid, {"value": None, "quality": "missing", "source": "", "updated": ""})

    profile["program"] = program_ids
    profile["agencies"] = agencies
    profile["assignments"] = assignments
    profile["values"] = values
    return profile


def to_workspace_v2(profile, extra_periods=None):
    """Reshape a single-period city into the app's workspace v2 layout:
    values/assignments keyed by period, values further keyed by area
    ("city" = city-wide; district ids are added once spatial areas exist).
    extra_periods: {period: (values, assignments)} for additional cycles."""
    period = profile.pop("period")
    values = profile.pop("values")
    assignments = profile.pop("assignments")
    by_period = {period: (values, assignments), **(extra_periods or {})}
    periods = sorted(by_period)
    profile["periods"] = periods
    profile["areas"] = []
    profile["assignments"] = {p: by_period[p][1] for p in periods}
    profile["values"] = {p: {"city": by_period[p][0]} for p in periods}
    return profile


def period_slice(profile_args, period, rows, *args, **kwargs):
    """Values + assignments for one extra period, using the same rules as the main cycle."""
    tmp = seed_city_from_values({**profile_args, "period": period}, *args[:1], rows, *args[1:], **kwargs)
    return tmp["values"], tmp["assignments"]


def load_amsterdam_districts():
    """Districts (areas) + per-district values written by tools/fetch_amsterdam_districts.py.
    Also copies the boundaries next to the seed so the app can load them on demand."""
    geo_path = ROOT / "city_workspaces" / "amsterdam" / "spatial" / "boundaries" / "gebieden.geojson"
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    areas = [
        {
            "id": f["properties"]["id"],
            "level": "district",
            "parent": "city",
            "name_ar": f["properties"]["name_ar"],
            "name_en": f["properties"]["name_en"],
            "borough_ar": f["properties"]["borough_ar"],
            "borough_en": f["properties"]["borough_en"],
        }
        for f in geo["features"]
    ]
    out = OUT_DIR / "cities" / "amsterdam"
    out.mkdir(parents=True, exist_ok=True)
    (out / "areas.geojson").write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    land_path = geo_path.with_name("gebieden_land.geojson")
    if land_path.exists():  # districts minus water: the blocks of the 3D city model
        (out / "land.geojson").write_text(land_path.read_text(encoding="utf-8"), encoding="utf-8")
    # real-city detail for the model's lenses (tools/fetch_amsterdam_layers.py)
    layers = geo_path.parent.parent / "layers"
    if layers.exists():
        dest = out / "layers"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(layers, dest)
    rows = load_csv("city_workspaces/amsterdam/spatial/district_values.csv")
    return areas, rows


def load_strasbourg_kehl_districts():
    """Districts (areas) + per-district values written by tools/fetch_strasbourg_kehl.py:
    the 20 Strasbourg quartiers elus of the Eurometropole socle and the 11 Kehl districts
    (Kernstadt + 10 Ortsteile) aggregated from the Destatis Zensus 2022 grids.
    Also copies the boundaries next to the seed so the app can load them on demand."""
    geo_path = ROOT / "city_workspaces" / "strasbourg-kehl" / "spatial" / "boundaries" / "quartiers.geojson"
    if not geo_path.exists():
        raise SystemExit("Strasbourg-Kehl boundaries are missing. Run tools/fetch_strasbourg_kehl.py first.")
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    areas = [
        {
            "id": f["properties"]["id"],
            "level": "district",
            "parent": "city",
            "name_ar": f["properties"]["name_ar"],
            "name_en": f["properties"]["name_en"],
            "borough_ar": f["properties"]["borough_ar"],
            "borough_en": f["properties"]["borough_en"],
        }
        for f in geo["features"]
    ]
    out = OUT_DIR / "cities" / "strasbourg-kehl"
    out.mkdir(parents=True, exist_ok=True)
    (out / "areas.geojson").write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    copy_layers("strasbourg-kehl")
    rows = load_csv("city_workspaces/strasbourg-kehl/spatial/district_values.csv")
    return areas, rows


def polygonal_geometry(geom):
    """The polygonal parts of a geometry, as a Polygon or MultiPolygon. The US
    metro builder's remainder subtraction can leave a GeometryCollection of
    polygons plus zero-area boundary slivers (LineStrings); the app's engines
    draw polygons only, so the slivers are dropped here (they carry no area,
    so district areas and values are unaffected)."""
    if not geom or geom.get("type") in ("Polygon", "MultiPolygon"):
        return geom
    if geom.get("type") == "GeometryCollection":
        polys = []
        for part in geom.get("geometries", []):
            if part.get("type") == "Polygon":
                polys.append(part["coordinates"])
            elif part.get("type") == "MultiPolygon":
                polys.extend(part["coordinates"])
        if len(polys) == 1:
            return {"type": "Polygon", "coordinates": polys[0]}
        if polys:
            return {"type": "MultiPolygon", "coordinates": polys}
    return geom


def load_districts(city_id, filename="districts.geojson"):
    """Districts (areas) + per-district values for a city whose fetch script writes
    city_workspaces/<id>/spatial/boundaries/<filename> and district_values.csv in the
    Strasbourg-Kehl shapes (tools/fetch_us_metro.py, tools/fetch_marrakech.py).
    Also copies the boundaries next to the seed so the app can load them on demand."""
    geo_path = ROOT / "city_workspaces" / city_id / "spatial" / "boundaries" / filename
    if not geo_path.exists():
        raise SystemExit(f"{city_id} boundaries are missing. Run its fetch script first.")
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    for f in geo["features"]:
        f["geometry"] = polygonal_geometry(f.get("geometry"))
    areas = [
        {
            "id": f["properties"]["id"],
            "level": "district",
            "parent": "city",
            "name_ar": f["properties"]["name_ar"],
            "name_en": f["properties"]["name_en"],
            "borough_ar": f["properties"]["borough_ar"],
            "borough_en": f["properties"]["borough_en"],
        }
        for f in geo["features"]
    ]
    out = OUT_DIR / "cities" / city_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "areas.geojson").write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    copy_layers(city_id)
    rows = load_csv(f"city_workspaces/{city_id}/spatial/district_values.csv")
    return areas, rows


def copy_layers(city_id):
    """Copy a city's real-city detail layers (tools/fetch_city_layers.py,
    tools/fetch_city_twin.py) next to the seed, as load_amsterdam_districts
    does for Amsterdam. No layers in the workspace, no copy."""
    layers = ROOT / "city_workspaces" / city_id / "spatial" / "layers"
    if layers.exists():
        dest = OUT_DIR / "cities" / city_id / "layers"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(layers, dest)


def city_layers_geo(city_id):
    """The geo.layers block for a city, built from the layer files its
    workspace actually holds (the engines treat every entry as optional).
    None when the city has no layers yet."""
    layers = ROOT / "city_workspaces" / city_id / "spatial" / "layers"
    if not layers.exists():
        return None
    base = f"data/cities/{city_id}/layers"
    out = {}
    for key, rel in (("parks", "parks.geojson"), ("transit", "transit.geojson"),
                     ("stations", "stations.geojson"), ("stops", "stops.json"),
                     ("roads", "twin/roads.json"), ("water", "twin/water.json"),
                     ("green", "twin/green.json"), ("basemap", "twin/basemap.json")):
        if (layers / rel).exists():
            out[key] = f"{base}/{rel}"
    if (layers / "buildings").is_dir() and any((layers / "buildings").glob("*.json")):
        out["buildings"] = f"{base}/buildings/{{id}}.json"
    return out or None


def overlay_city_values(city_id, city_rows):
    """Merge a city's city_values.csv (figures that exist for the city only,
    e.g. road traffic deaths) into its city rows, for the periods the city
    already runs — the merge Amsterdam's branch does by hand behind its
    SEED_CITY_ONLY_VALUES flag, on by default for the later cities."""
    path = ROOT / "city_workspaces" / city_id / "city_values.csv"
    if not path.exists():
        return
    for r in load_csv(path.relative_to(ROOT).as_posix()):
        if r["period"] in city_rows:
            city_rows[r["period"]] = [x for x in city_rows[r["period"]] if x["variable_id"] != r["variable_id"]]
            city_rows[r["period"]].append({**r, "last_updated": f"{r['period']}-12-31"})


def aggregate_district_rows(district_rows):
    """City-wide value rows (submission-CSV shape) from district rows, for the cities
    built by build_extra_city: sums per variable, quality the worst of the inputs,
    as in Amsterdam. PM2.5 is the exception, as in aggregate_city_rows: the
    population-weighted mean of the districts (the SDG 11.6.2 convention)."""
    rank = {"validated": 0, "estimated": 1, "pending": 2}
    by_var = {}
    for r in district_rows:
        by_var.setdefault(r["variable_id"], []).append(r)
    pop = {r["area_id"]: float(r["value"]) for r in by_var.get("VAR_POP_TOTAL", [])}
    rows = []
    for vid, rs in by_var.items():
        if vid == "VAR_PM25_ANNUAL":
            weights = [pop.get(r["area_id"], 0.0) for r in rs]
            vals = [float(r["value"]) for r in rs]
            value = sum(v * w for v, w in zip(vals, weights)) / sum(weights) if sum(weights) else sum(vals) / len(vals)
            source = f"Population-weighted mean of {len(rs)} districts — ACAG SatPM2.5 V6.GL.03"
        else:
            value = sum(float(r["value"]) for r in rs)
            source = f"Sum of {len(rs)} districts (Urban Observatory)"
        quality = max((r["quality_status"] for r in rs), key=lambda q: rank.get(q, 3))
        rows.append({
            "variable_id": vid,
            "value": str(round(value, 4)),
            "quality_status": quality,
            "source": source,
            "last_updated": f"{rs[0]['period']}-12-31",
        })
    return rows


def aggregate_strasbourg_kehl_rows(district_rows):
    """City-wide value rows (submission-CSV shape) from the Strasbourg-Kehl district rows:
    sums per variable, with a source string that says which banks the period covers
    (Kehl enters in 2022, so the 2021 totals are Strasbourg only). Quality is the worst
    of the inputs, as in Amsterdam."""
    rank = {"validated": 0, "estimated": 1, "pending": 2}
    by_var = {}
    for r in district_rows:
        by_var.setdefault(r["variable_id"], []).append(r)
    pop = {r["area_id"]: float(r["value"]) for r in by_var.get("VAR_POP_TOTAL", [])}
    rows = []
    for vid, rs in by_var.items():
        banks = {"Kehl" if r["area_id"].startswith("KH") else "Strasbourg" for r in rs}
        if vid == "VAR_PM25_ANNUAL":
            # the SDG 11.6.2 convention, as in Amsterdam: the air people breathe
            weights = [pop.get(r["area_id"], 0.0) for r in rs]
            vals = [float(r["value"]) for r in rs]
            value = sum(v * w for v, w in zip(vals, weights)) / sum(weights) if sum(weights) else sum(vals) / len(vals)
            quality = max((r["quality_status"] for r in rs), key=lambda q: rank.get(q, 3))
            rows.append({
                "variable_id": vid,
                "value": str(round(value, 4)),
                "quality_status": quality,
                "source": f"Population-weighted mean of {len(rs)} districts — ACAG SatPM2.5 V6.GL.03",
                "last_updated": f"{rs[0]['period']}-12-31",
            })
            continue
        value = sum(float(r["value"]) for r in rs)
        quality = max((r["quality_status"] for r in rs), key=lambda q: rank.get(q, 3))
        if banks == {"Strasbourg", "Kehl"}:
            source = f"Sum of {len(rs)} districts on both banks of the Rhine (Urban Observatory)"
        elif banks == {"Kehl"}:
            source = f"Sum of {len(rs)} Kehl districts (Urban Observatory)"
        else:
            source = f"Sum of {len(rs)} Strasbourg districts; Kehl enters in 2022 (Urban Observatory)"
        rows.append({
            "variable_id": vid,
            "value": str(round(value, 4)),
            "quality_status": quality,
            "source": source,
            "last_updated": f"{rs[0]['period']}-12-31",
        })
    return rows


def aggregate_city_rows(district_rows):
    """City-wide value rows (submission-CSV shape) from district rows: additive
    variables are summed; PM2.5 is the population-weighted mean of the districts (the
    SDG 11.6.2 convention: the air people breathe); quality is the worst of the inputs."""
    rank = {"validated": 0, "estimated": 1, "pending": 2}
    by_var = {}
    for r in district_rows:
        by_var.setdefault(r["variable_id"], []).append(r)
    pop = {r["area_id"]: float(r["value"]) for r in by_var.get("VAR_POP_TOTAL", [])}
    rows = []
    for vid, rs in by_var.items():
        vals = [float(r["value"]) for r in rs]
        if vid == "VAR_PM25_ANNUAL":
            weights = [pop.get(r["area_id"], 0.0) for r in rs]
            value = sum(v * w for v, w in zip(vals, weights)) / sum(weights) if sum(weights) else sum(vals) / len(vals)
        else:
            value = sum(vals)
        quality = max((r["quality_status"] for r in rs), key=lambda q: rank.get(q, 3))
        rows.append({
            "variable_id": vid,
            "value": str(round(value, 4)),
            "quality_status": quality,
            "source": {
                "VAR_PM25_ANNUAL": f"Population-weighted mean of {len(rs)} districts — RIVM GCN",
                "VAR_POP_PT_ACCESS": f"Sum of {len(rs)} district estimates — OpenStreetMap stops and buildings × Gemeente Amsterdam OIS BBGA BEVTOTAAL",
            }.get(vid, f"Sum of {len(rs)} districts — Gemeente Amsterdam OIS BBGA"),
            "last_updated": f"{rs[0]['period']}-12-31",
        })
    return rows


# Cities added after Strasbourg-Kehl, in the owner's queue order. Each entry is
# built by build_extra_city from its workspace (boundaries + district_values.csv
# written by its fetch script, an agency registry and a sources registry in the
# Strasbourg-Kehl shapes). Amsterdam and Strasbourg-Kehl keep their own branches
# above and below; nothing here changes their output.
EXTRA_CITY_CONFIGS = [
    {
        "id": "austin",
        "name_ar": "منطقة أوستن الحضرية",
        "name_en": "Austin Metro",
        "country_ar": "الولايات المتحدة",
        "country_en": "United States",
        "period": "2023",
        "center": [-97.743, 30.267], "zoom": 9.2,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "us_census_bureau",
            "OWNER_MUNICIPAL_PLANNING": "campo",
            "OWNER_TRANSPORT_AUTHORITY": "capmetro",
            "OWNER_ENVIRONMENT_AUTHORITY": "tceq",
            "OWNER_WATER_UTILITY": "austin_water",
            "OWNER_WASTE_AUTHORITY": "city_of_austin",
            "OWNER_SERVICE_DELIVERY_UNIT": "city_of_austin",
        },
        "sources_heading": "Sources of the Austin Metro data",
    },
    {
        "id": "houston",
        "name_ar": "هيوستن-غالفستون",
        "name_en": "Houston-Galveston",
        "country_ar": "الولايات المتحدة",
        "country_en": "United States",
        "period": "2023",
        "center": [-95.35, 29.8], "zoom": 8.2,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "us_census_bureau",
            "OWNER_MUNICIPAL_PLANNING": "hgac",
            "OWNER_TRANSPORT_AUTHORITY": "metro_houston",
            "OWNER_ENVIRONMENT_AUTHORITY": "tceq",
            "OWNER_WATER_UTILITY": "houston_public_works",
            "OWNER_WASTE_AUTHORITY": "city_of_houston",
            "OWNER_SERVICE_DELIVERY_UNIT": "city_of_houston",
        },
        "sources_heading": "Sources of the Houston-Galveston data",
    },
    {
        "id": "dfw",
        "name_ar": "دالاس-فورت وورث",
        "name_en": "Dallas-Fort Worth",
        "country_ar": "الولايات المتحدة",
        "country_en": "United States",
        "period": "2023",
        "center": [-97.1, 32.9], "zoom": 8.4,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "us_census_bureau",
            "OWNER_MUNICIPAL_PLANNING": "nctcog",
            "OWNER_TRANSPORT_AUTHORITY": "dart",
            "OWNER_ENVIRONMENT_AUTHORITY": "tceq",
            "OWNER_WATER_UTILITY": "dallas_water",
            "OWNER_WASTE_AUTHORITY": "city_of_dallas",
            "OWNER_SERVICE_DELIVERY_UNIT": "city_of_dallas",
        },
        "sources_heading": "Sources of the Dallas-Fort Worth data",
    },
    {
        "id": "marrakech",
        "name_ar": "مراكش",
        "name_en": "Marrakech",
        "country_ar": "المغرب",
        "country_en": "Morocco",
        "period": "2024",
        "center": [-7.99, 31.63], "zoom": 11,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "hcp",
            "OWNER_MUNICIPAL_PLANNING": "agence_urbaine_marrakech",
            "OWNER_TRANSPORT_AUTHORITY": "alsa_marrakech",
            "OWNER_ENVIRONMENT_AUTHORITY": "ored_marrakech_safi",
            "OWNER_WATER_UTILITY": "radeema",
            "OWNER_WASTE_AUTHORITY": "commune_marrakech",
            "OWNER_SERVICE_DELIVERY_UNIT": "commune_marrakech",
        },
        "sources_heading": "Sources of the Marrakech data",
        "sources_tail": "osm",
        "sources_tail_note": "The district boundaries are the administrative limits of the arrondissements and communes of the Marrakech urban area as mapped in OpenStreetMap; Morocco publishes no open official boundary file for these units that this project could obtain.",
    },
    {
        "id": "gainesville",
        "name_ar": "غينزفيل",
        "name_en": "Gainesville",
        "country_ar": "الولايات المتحدة",
        "country_en": "United States",
        "period": "2023",
        "center": [-82.45, 29.6], "zoom": 9.8,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "us_census_bureau",
            "OWNER_MUNICIPAL_PLANNING": "gainesville_mtpo",
            "OWNER_TRANSPORT_AUTHORITY": "gainesville_rts",
            "OWNER_ENVIRONMENT_AUTHORITY": "florida_dep",
            "OWNER_WATER_UTILITY": "gru",
            "OWNER_WASTE_AUTHORITY": "city_of_gainesville",
            "OWNER_SERVICE_DELIVERY_UNIT": "city_of_gainesville",
        },
        "sources_heading": "Sources of the Gainesville data",
    },
    {
        "id": "paris",
        "name_ar": "باريس",
        "name_en": "Paris",
        "country_ar": "فرنسا",
        "country_en": "France",
        "period": "2021",
        "center": [2.352, 48.857], "zoom": 11,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "insee",
            "OWNER_MUNICIPAL_PLANNING": "apur",
            "OWNER_TRANSPORT_AUTHORITY": "ile_de_france_mobilites",
            "OWNER_ENVIRONMENT_AUTHORITY": "airparif",
            "OWNER_WATER_UTILITY": "eau_de_paris",
            "OWNER_WASTE_AUTHORITY": "ville_de_paris",
            "OWNER_SERVICE_DELIVERY_UNIT": "ville_de_paris",
        },
        "sources_heading": "Sources of the Paris data",
        "sources_tail": "licence-ouverte",
        "sources_tail_note": "The district boundaries are the arrondissements of the Ville de Paris, published on Paris Open Data under the Licence Ouverte 2.0: https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf",
    },
    {
        "id": "casablanca",
        "name_ar": "الدار البيضاء",
        "name_en": "Casablanca",
        "country_ar": "المغرب",
        "country_en": "Morocco",
        "period": "2024",
        "center": [-7.59, 33.59], "zoom": 11,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "hcp",
            "OWNER_MUNICIPAL_PLANNING": "agence_urbaine_casablanca",
            "OWNER_TRANSPORT_AUTHORITY": "casa_transport",
            "OWNER_ENVIRONMENT_AUTHORITY": "ored_casablanca_settat",
            "OWNER_WATER_UTILITY": "srm_casablanca_settat",
            "OWNER_WASTE_AUTHORITY": "commune_casablanca",
            "OWNER_SERVICE_DELIVERY_UNIT": "commune_casablanca",
        },
        "sources_heading": "Sources of the Casablanca data",
        "sources_tail": "osm",
        "sources_tail_note": "The district boundaries are the administrative limits of the 16 arrondissements of the commune of Casablanca as mapped in OpenStreetMap; Morocco publishes no open official boundary file for these units that this project could obtain.",
    },
    {
        "id": "orlando",
        "name_ar": "منطقة أورلاندو الحضرية",
        "name_en": "Orlando Metro",
        "country_ar": "الولايات المتحدة",
        "country_en": "United States",
        "period": "2023",
        "center": [-81.35, 28.65], "zoom": 8.6,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "us_census_bureau",
            "OWNER_MUNICIPAL_PLANNING": "metroplan_orlando",
            "OWNER_TRANSPORT_AUTHORITY": "lynx_orlando",
            "OWNER_ENVIRONMENT_AUTHORITY": "florida_dep",
            "OWNER_WATER_UTILITY": "ouc",
            "OWNER_WASTE_AUTHORITY": "city_of_orlando",
            "OWNER_SERVICE_DELIVERY_UNIT": "city_of_orlando",
        },
        "sources_heading": "Sources of the Orlando Metro data",
    },
    {
        "id": "rabat",
        "name_ar": "الرباط",
        "name_en": "Rabat",
        "country_ar": "المغرب",
        "country_en": "Morocco",
        "period": "2024",
        "center": [-6.85, 34.01], "zoom": 11,
        "boundaries": "districts.geojson",
        "owner_map": {
            "OWNER_NATIONAL_STATISTICS": "hcp",
            "OWNER_MUNICIPAL_PLANNING": "agence_urbaine_rabat_sale",
            "OWNER_TRANSPORT_AUTHORITY": "str_rabat_sale",
            "OWNER_ENVIRONMENT_AUTHORITY": "ored_rabat_sale_kenitra",
            "OWNER_WATER_UTILITY": "redal",
            "OWNER_WASTE_AUTHORITY": "commune_rabat",
            "OWNER_SERVICE_DELIVERY_UNIT": "commune_rabat",
        },
        "sources_heading": "Sources of the Rabat data",
        "sources_tail": "osm",
        "sources_tail_note": "The district boundaries are the administrative limits of the 5 arrondissements of the commune of Rabat as mapped in OpenStreetMap; Morocco publishes no open official boundary file for these units that this project could obtain.",
    },
]


def build_extra_city(cfg, starter_ids, indicators_by_id, variables, owners):
    """One config-driven city: agencies from its workspace registry, owner map
    with a first-agency fallback, city rows as district sums, the base period
    plus one period_slice per extra period, districts attached with values."""
    registry = load_json(f"city_workspaces/{cfg['id']}/organizations/agency_registry.json")["agencies"]
    agencies = [
        {
            "id": a["agency_id"],
            "owner_id": "",
            "name_ar": a["name_ar"],
            "name_en": a["name_en"],
            "type": a.get("agency_type", "municipality"),
            "contact_name": "",
            "contact_email": "",
        }
        for a in registry
    ]
    known_ids = {a["id"] for a in agencies}
    fallback = agencies[0]["id"]
    owner_map = {k: (v if v in known_ids else fallback) for k, v in cfg["owner_map"].items()}

    profile = {
        "id": cfg["id"],
        "name_ar": cfg["name_ar"],
        "name_en": cfg["name_en"],
        "country_ar": cfg["country_ar"],
        "country_en": cfg["country_en"],
        "period": cfg["period"],
        "population": None,  # set below from the latest district totals
        "targets": {},
        "seeded": True,
        "geo": {
            "areas_url": f"data/cities/{cfg['id']}/areas.geojson",
            "center": cfg["center"], "zoom": cfg["zoom"],
        },
    }
    areas, district_rows = load_districts(cfg["id"], cfg.get("boundaries", "districts.geojson"))
    layers_geo = city_layers_geo(cfg["id"])
    if layers_geo:
        profile["geo"]["layers"] = layers_geo
    city_rows = {
        period: aggregate_district_rows([r for r in district_rows if r["period"] == period])
        for period in sorted({r["period"] for r in district_rows})
    }
    overlay_city_values(cfg["id"], city_rows)
    latest = max(city_rows)
    profile["population"] = next(
        (round(float(r["value"])) for r in city_rows[latest] if r["variable_id"] == "VAR_POP_TOTAL"), None)
    args = (starter_ids,)
    kwargs = dict(agencies=agencies, agency_by_owner=owner_map)
    extra = {
        period: period_slice(profile, period, rows, *args, indicators_by_id, variables, owners, **kwargs)
        for period, rows in city_rows.items() if period != profile["period"]
    }
    city = to_workspace_v2(seed_city_from_values(
        dict(profile),
        starter_ids,
        city_rows[profile["period"]],
        indicators_by_id,
        variables,
        owners,
        **kwargs,
    ), extra_periods=extra)
    city["areas"] = areas
    for r in district_rows:
        slot = city["values"].setdefault(r["period"], {}).setdefault(r["area_id"], {})
        slot[r["variable_id"]] = {
            "value": float(r["value"]),
            "quality": r["quality_status"],
            "source": r["source"],
            "updated": f"{r['period']}-12-31",
        }
    return city


def build_seed(indicators, targets, variables, owners):
    indicators_by_id = {i["id"]: i for i in indicators}
    starter_ids = [i["id"] for i in indicators if i["status"] == "operational"]

    # The fictional Demo (sandbox) city was dropped from the seed on 1 Jan 2027
    # (Anwar's call): the Cities list ships real cities only. The starter data
    # files (data/values.csv, data/targets.csv, data/values_multi_period.csv)
    # stay in the repo as the no-database starter example they document.

    ams_registry = load_json("city_workspaces/amsterdam/organizations/agency_registry.json")["agencies"]
    ams_agencies = [
        {
            "id": a["agency_id"],
            "owner_id": "",
            "name_ar": a["name_ar"],
            "name_en": a["name_en"],
            "type": a.get("agency_type", "municipality"),
            "contact_name": "",
            "contact_email": "",
        }
        for a in ams_registry
    ]
    # owner -> closest Amsterdam agency
    ams_owner_map = {
        "OWNER_NATIONAL_STATISTICS": "gemeente_amsterdam_os",
        "OWNER_MUNICIPAL_PLANNING": "gemeente_amsterdam_spatial_planning",
        "OWNER_TRANSPORT_AUTHORITY": "vervoerregio_amsterdam",
        "OWNER_ENVIRONMENT_AUTHORITY": "gemeente_amsterdam_public_space",
        "OWNER_WATER_UTILITY": "gemeente_amsterdam_services",
        "OWNER_WASTE_AUTHORITY": "gemeente_amsterdam_services",
        "OWNER_SERVICE_DELIVERY_UNIT": "gemeente_amsterdam_services",
    }
    known_ids = {a["id"] for a in ams_agencies}
    if "vervoerregio_amsterdam" not in known_ids:
        ams_agencies.append(
            {
                "id": "vervoerregio_amsterdam",
                "owner_id": "OWNER_TRANSPORT_AUTHORITY",
                "name_ar": "هيئة النقل لإقليم أمستردام",
                "name_en": "Vervoerregio Amsterdam (Transport Authority)",
                "type": "sector_authority",
                "contact_name": "",
                "contact_email": "",
            }
        )
    fallback = ams_agencies[0]["id"]
    ams_owner_map = {k: (v if v in {a["id"] for a in ams_agencies} else fallback) for k, v in ams_owner_map.items()}

    ams_profile = {
            "id": "amsterdam",
            "name_ar": "أمستردام",
            "name_en": "Amsterdam",
            "country_ar": "هولندا",
            "country_en": "Netherlands",
            "period": "2023",
            "population": None,  # set below from the latest district totals
            "targets": {},
            "seeded": True,
            # map setup for the spatial views (areas file is copied next to the seed)
            "geo": {
                "areas_url": "data/cities/amsterdam/areas.geojson",
                "land_url": "data/cities/amsterdam/land.geojson",
                "layers": {
                    "parks": "data/cities/amsterdam/layers/parks.geojson",
                    "transit": "data/cities/amsterdam/layers/transit.geojson",
                    "stations": "data/cities/amsterdam/layers/stations.geojson",
                    # every bus/tram/metro/rail/ferry stop + its SDG 11.2.1 catchment radius (tools/compute_transit_access.py)
                    "stops": "data/cities/amsterdam/layers/stops.json",
                    "buildings": "data/cities/amsterdam/layers/buildings/{id}.json",
                    # the "simulation" view's ground (tools/fetch_amsterdam_twin.py)
                    "roads": "data/cities/amsterdam/layers/twin/roads.json",
                    "water": "data/cities/amsterdam/layers/twin/water.json",
                    "green": "data/cities/amsterdam/layers/twin/green.json",
                    # the land round the city, baked once (tools/bake_twin_basemap.mjs); optional
                    "basemap": "data/cities/amsterdam/layers/twin/basemap.json",
                },
                "center": [4.895, 52.355], "zoom": 10.4,
                "focus": [4.892, 52.371],   # the simulation view opens over the historic core
            },
            # boundary changes that explain breaks in the series (drawn on trend charts)
            "events": [{
                "period": "2023",      # the first period whose district figures include it
                "year": "2022",        # when it happened (March 2022)
                # a boundary change: the districts it moves are left out of like-for-like growth
                "kind": "boundary",
                "areas": ["GS25"],
                "label_ar": "ضمّ فيسب",
                "label_en": "Weesp joins",
                "note_ar": "انضمت بلدية فيسب إلى أمستردام في مارس 2022؛ أرقام الأحياء تشملها كاملة بدءًا من 2023.",
                "note_en": "Weesp merged into Amsterdam in March 2022; district figures include all of it from 2023.",
            }],
    }
    # the full starter program: basic housing services, waste collection and safe water have
    # no published source (universal by Dutch law, no agency reports a share), so they stay
    # missing — the gaps the dashboard and the data cycle show being closed
    ams_ids = starter_ids
    ams_args = (ams_ids,)
    ams_kwargs = dict(agencies=ams_agencies, agency_by_owner=ams_owner_map)
    areas, district_rows = load_amsterdam_districts()

    # City-wide values for every cycle come from the official district figures (totals, and
    # a population-weighted mean for PM2.5), so the city and its districts always agree and
    # trends have no definitional jumps. (The 2023 submission file used citywide STAD figures
    # with other definitions — land area 183 vs 164 km², public green 82 vs 49 km² — and a
    # BBGA PM2.5 of another basis; every year now reads RIVM's map, tools/compute_air_quality.py.)
    city_rows = {
        period: aggregate_city_rows([r for r in district_rows if r["period"] == period])
        for period in sorted({r["period"] for r in district_rows})
    }
    # figures that exist for the city only (tools/fetch_amsterdam_traffic_deaths.py). Off in the
    # demo seed: the indicators complete everywhere are the five with district values (they
    # also run the map, the story and the comparisons); road deaths stay a gap the presenter
    # can close live from the CBS figures in city_values.csv. True = load them into the seed.
    SEED_CITY_ONLY_VALUES = False
    city_only = ROOT / "city_workspaces" / "amsterdam" / "city_values.csv"
    if SEED_CITY_ONLY_VALUES and city_only.exists():
        for r in load_csv(city_only.relative_to(ROOT).as_posix()):
            if r["period"] in city_rows:
                city_rows[r["period"]].append({**r, "last_updated": f"{r['period']}-12-31"})
    latest = max(city_rows)
    ams_profile["population"] = next(
        (round(float(r["value"])) for r in city_rows[latest] if r["variable_id"] == "VAR_POP_TOTAL"), None)

    extra = {
        period: period_slice(ams_profile, period, rows, *ams_args, indicators_by_id, variables, owners, **ams_kwargs)
        for period, rows in city_rows.items() if period != ams_profile["period"]
    }
    amsterdam = to_workspace_v2(seed_city_from_values(
        dict(ams_profile),
        ams_ids,
        city_rows[ams_profile["period"]],
        indicators_by_id,
        variables,
        owners,
        **ams_kwargs,
    ), extra_periods=extra)

    # districts: values per period × area (same record shape as city-wide values)
    amsterdam["areas"] = areas
    for r in district_rows:
        slot = amsterdam["values"].setdefault(r["period"], {}).setdefault(r["area_id"], {})
        slot[r["variable_id"]] = {
            "value": float(r["value"]),
            "quality": r["quality_status"],
            "source": r["source"],
            "updated": f"{r['period']}-12-31",
        }

    # --- Strasbourg-Kehl: one cross-border city, districts on both banks of the Rhine.
    # Strasbourg values are the Eurometropole's published socle totals per quartier elu;
    # Kehl values are the Observatory's sums of the Destatis Zensus 2022 grids, so Kehl
    # carries 2022 only and the 2021 cycle covers the Strasbourg bank alone.
    sk_registry = load_json("city_workspaces/strasbourg-kehl/organizations/agency_registry.json")["agencies"]
    sk_agencies = [
        {
            "id": a["agency_id"],
            "owner_id": "",
            "name_ar": a["name_ar"],
            "name_en": a["name_en"],
            "type": a.get("agency_type", "municipality"),
            "contact_name": "",
            "contact_email": "",
        }
        for a in sk_registry
    ]
    # owner -> closest Strasbourg-Kehl agency (population and households name INSEE as
    # the lead statistics authority; Destatis, the Kehl provider, is in the registry and
    # in the sources page)
    sk_owner_map = {
        "OWNER_NATIONAL_STATISTICS": "insee",
        "OWNER_MUNICIPAL_PLANNING": "eurometropole_strasbourg_geomatique",
        "OWNER_TRANSPORT_AUTHORITY": "cts_strasbourg",
        "OWNER_ENVIRONMENT_AUTHORITY": "atmo_grand_est",
        "OWNER_WATER_UTILITY": "eurometropole_strasbourg_geomatique",
        "OWNER_WASTE_AUTHORITY": "eurometropole_strasbourg_geomatique",
        "OWNER_SERVICE_DELIVERY_UNIT": "eurometropole_strasbourg_geomatique",
    }
    sk_known_ids = {a["id"] for a in sk_agencies}
    sk_fallback = sk_agencies[0]["id"]
    sk_owner_map = {k: (v if v in sk_known_ids else sk_fallback) for k, v in sk_owner_map.items()}

    sk_profile = {
            "id": "strasbourg-kehl",
            "name_ar": "ستراسبورغ-كيل",
            "name_en": "Strasbourg-Kehl",
            "country_ar": "فرنسا وألمانيا",
            "country_en": "France and Germany",
            "period": "2022",
            "population": None,  # set below from the latest district totals
            "targets": {},
            "seeded": True,
            "geo": {
                "areas_url": "data/cities/strasbourg-kehl/areas.geojson",
                "center": [7.81, 48.565], "zoom": 11,
            },
    }
    sk_layers_geo = city_layers_geo("strasbourg-kehl")
    if sk_layers_geo:
        sk_profile["geo"]["layers"] = sk_layers_geo
    sk_areas, sk_district_rows = load_strasbourg_kehl_districts()
    sk_city_rows = {
        period: aggregate_strasbourg_kehl_rows([r for r in sk_district_rows if r["period"] == period])
        for period in sorted({r["period"] for r in sk_district_rows})
    }
    overlay_city_values("strasbourg-kehl", sk_city_rows)
    sk_latest = max(sk_city_rows)
    sk_profile["population"] = next(
        (round(float(r["value"])) for r in sk_city_rows[sk_latest] if r["variable_id"] == "VAR_POP_TOTAL"), None)
    sk_args = (starter_ids,)
    sk_kwargs = dict(agencies=sk_agencies, agency_by_owner=sk_owner_map)
    sk_extra = {
        period: period_slice(sk_profile, period, rows, *sk_args, indicators_by_id, variables, owners, **sk_kwargs)
        for period, rows in sk_city_rows.items() if period != sk_profile["period"]
    }
    strasbourg_kehl = to_workspace_v2(seed_city_from_values(
        dict(sk_profile),
        starter_ids,
        sk_city_rows[sk_profile["period"]],
        indicators_by_id,
        variables,
        owners,
        **sk_kwargs,
    ), extra_periods=sk_extra)
    strasbourg_kehl["areas"] = sk_areas
    for r in sk_district_rows:
        slot = strasbourg_kehl["values"].setdefault(r["period"], {}).setdefault(r["area_id"], {})
        slot[r["variable_id"]] = {
            "value": float(r["value"]),
            "quality": r["quality_status"],
            "source": r["source"],
            "updated": f"{r['period']}-12-31",
        }

    extra_cities = [
        build_extra_city(cfg, starter_ids, indicators_by_id, variables, owners)
        for cfg in EXTRA_CITY_CONFIGS
    ]
    return {"version": 2, "cities": [amsterdam, strasbourg_kehl, *extra_cities]}


# ---------------------------------------------------------------- sources


def validate_sources(src, seed):
    """One city's source registry, checked against the seed. Stops the build when a value in
    the seed has no source entry, or an entry is missing a part a reader needs."""
    src["inputs"] = [i for i in src["inputs"] if i.get("on_site", True)]   # what the site does not show stays in the workspace file
    ids = {i["id"] for i in src["inputs"]}
    problems = []
    for i in src["inputs"]:
        for key in ("provider_ar", "provider_en", "dataset", "code", "name_ar", "name_en", "address", "page", "license_page"):
            if not i.get(key):
                problems.append(f"{i['id']}: no {key}")
        if "retrieved" not in i:
            problems.append(f"{i['id']}: say when it was retrieved, or null for 'not recorded'")
        if i.get("license") not in src["licenses"]:
            problems.append(f"{i['id']}: unknown license {i.get('license')}")
    for vid, v in src["values"].items():
        for level in ("area", "city"):
            o = v[level]
            if o["origin"] not in ("published", "computed"):
                problems.append(f"{vid}/{level}: origin {o['origin']}")
            if o["origin"] == "computed" and not (o.get("how_ar") and o.get("how_en")):
                problems.append(f"{vid}/{level}: computed, but not from what and how")
            problems += [f"{vid}: unknown input {i}" for i in o.get("inputs", v["inputs"]) if i not in ids]
    for n in src["comparisons"]:
        named = [*(n["values"] if n["values"] != "*" else []), *(v for vs in n.get("except", {}).values() for v in vs)]
        problems += [f"{n['id']}: unknown variable {v}" for v in named if v not in src["values"]]
    city = next(c for c in seed["cities"] if c["id"] == src["city"])
    shown = {vid for areas in city["values"].values() for recs in areas.values() for vid, r in recs.items() if r["value"] is not None}
    problems += [f"{vid}: in the seed without a source" for vid in sorted(shown - set(src["values"]))]
    if problems:
        raise SystemExit(f"sources registry for {src['city']}: " + "; ".join(problems))
    return src


def build_sources(seed):
    """The source registries as the site ships them, one per real city, in seed
    order: Amsterdam in data/sources.json, every later city in
    data/sources_<city>.json. Returns (city_id, registry) pairs."""
    out = [("amsterdam", validate_sources(load_json("city_workspaces/amsterdam/sources.json"), seed))]
    out.append(("strasbourg-kehl", validate_sources(
        load_json("city_workspaces/strasbourg-kehl/sources.json"), seed)))
    for cfg in EXTRA_CITY_CONFIGS:
        out.append((cfg["id"], validate_sources(
            load_json(f"city_workspaces/{cfg['id']}/sources.json"), seed)))
    return out


def sources_text(src, variables, heading="Sources of the Amsterdam data", tail=None):
    """SOURCES.txt: the registry in plain text, next to the data files it describes"""
    bar = "-" * 78
    wrap = lambda label, text: textwrap.fill(text, 78, initial_indent=f"  {label:<14}", subsequent_indent=" " * 16,
                                             break_long_words=False, break_on_hyphens=False)
    lic_name = lambda k: src["licenses"][k].get("name") or src["licenses"][k]["name_en"]
    names = {i["id"]: i for i in src["inputs"]}
    out = [
        heading,
        "Urban Observatory, https://obs.autos",
        "",
        textwrap.fill("Where the numbers and map layers in this folder come from, under which license, and which "
                      f"values the Urban Observatory computed. Licenses checked on the providers' pages on {src['checked']}. "
                      "The site's MIT license does not cover this data. The same list, in Arabic and English: "
                      "https://obs.autos/?lang=en#/sources", 78, break_long_words=False, break_on_hyphens=False),
        "", bar, "Inputs", bar,
    ]
    for i in src["inputs"]:
        lic = f"{lic_name(i['license'])}, {src['licenses'][i['license']]['url']}"
        if i.get("license_scope_en"):
            lic += f" ({i['license_scope_en'].rstrip('.')})"
        out += ["", i["name_en"] + (f", {i['years']}" if i["years"] else ""),
                wrap("Provider", i["provider_en"]), wrap("Dataset", i["dataset"]), wrap("Code", i["code"]),
                wrap("Address", i["address"])]
        if i.get("files"):
            out.append(wrap("Files", ", ".join(i["files"])))
        out += [wrap("Page", i["page"]), wrap("Retrieved", i["retrieved"] or "not recorded")]
        if i.get("compared_en"):
            out.append(wrap("Compared", f"with the provider on {src['checked']}: {i['compared_en']}"))
        out += [wrap("License", lic), wrap("Confirmed at", i["license_page"])]
        if i.get("note_en"):
            out.append(wrap("Note", i["note_en"]))
    out += ["", bar, "Published or computed", bar]
    for vid, v in src["values"].items():
        out += ["", f"{variables[vid]['name_en']} ({vid})"]
        for level, label in (("area", "Districts"), ("city", "Whole city")):
            o = v[level]
            if o["origin"] == "published":
                text = f"published by the provider. {o.get('how_en', '')}".strip()
            else:
                text = f"computed by the Urban Observatory. {o['how_en']}"
            out.append(wrap(label, text))
        out.append(wrap("From", "; ".join(names[i]["name_en"] for i in dict.fromkeys(v["inputs"] + v["city"].get("inputs", [])))))
    out += ["", bar, "Comparing years", bar]
    for n in src["comparisons"]:
        out += ["", textwrap.fill(n["note_en"], 78, break_long_words=False, break_on_hyphens=False)]
        if n.get("page"):
            out.append(f"  {n['page']}")
    out += amsterdam_sources_tail() if tail is None else tail
    return "\n".join(out)


def amsterdam_sources_tail():
    """The closing sections of the Amsterdam part of SOURCES.txt: the OpenStreetMap-derived
    layers and the city boundary terms."""
    bar = "-" * 78
    return ["", bar, "Files made from OpenStreetMap", bar, "",
            textwrap.fill("Contains information from OpenStreetMap, which is made available under the Open Database License "
                          "(ODbL) 1.0. (c) OpenStreetMap contributors, https://www.openstreetmap.org/copyright. "
                          "The data files below are extracts of that database and are available under the same license: "
                          "https://opendatacommons.org/licenses/odbl/1-0/", 78, break_long_words=False, break_on_hyphens=False),
            "",
            "  cities/amsterdam/layers/parks.geojson", "  cities/amsterdam/layers/transit.geojson",
            "  cities/amsterdam/layers/stations.geojson", "  cities/amsterdam/layers/stops.json",
            "  cities/amsterdam/layers/buildings/", "  cities/amsterdam/layers/twin/",
            "",
            "Map credit: OpenFreeMap (c) OpenMapTiles Data from OpenStreetMap",
            "  https://openfreemap.org  https://openmaptiles.org",
            "  https://www.openstreetmap.org/copyright",
            "", bar, "Files made from the city's boundaries", bar, "",
            textwrap.fill("The original dataset is freely available from Gemeente Amsterdam under its Maps Data terms, and the "
                          "same terms apply to these copies: https://maps.amsterdam.nl/open_geodata/terms.php", 78,
                          break_long_words=False, break_on_hyphens=False),
            "", "  cities/amsterdam/areas.geojson", "  cities/amsterdam/land.geojson", ""]


def strasbourg_kehl_sources_tail():
    """The closing sections of the Strasbourg-Kehl part of SOURCES.txt: the Kehl boundaries
    are OpenStreetMap extracts, the Strasbourg boundaries are Licence Ouverte data."""
    bar = "-" * 78
    return ["", bar, "Files made from OpenStreetMap", bar, "",
            textwrap.fill("Contains information from OpenStreetMap, which is made available under the Open Database License "
                          "(ODbL) 1.0. (c) OpenStreetMap contributors, https://www.openstreetmap.org/copyright. "
                          "The Kehl district boundaries in the file below are extracts of that database and are available "
                          "under the same license: https://opendatacommons.org/licenses/odbl/1-0/", 78,
                          break_long_words=False, break_on_hyphens=False),
            "",
            "  cities/strasbourg-kehl/areas.geojson",
            "", bar, "Files made from the city's boundaries", bar, "",
            textwrap.fill("The Strasbourg district boundaries are published by the Ville et Eurometropole de Strasbourg on "
                          "data.strasbourg.eu under the Licence Ouverte 2.0, and the same terms apply to the Strasbourg part "
                          "of this copy: https://www.etalab.gouv.fr/licence-ouverte-open-licence", 78,
                          break_long_words=False, break_on_hyphens=False),
            "", "  cities/strasbourg-kehl/areas.geojson", *osm_layer_files("strasbourg-kehl"), ""]


def osm_layer_files(city_id):
    """The SOURCES.txt lines naming a city's OpenStreetMap-derived layer
    files, for the files the city actually ships."""
    layers = ROOT / "city_workspaces" / city_id / "spatial" / "layers"
    if not layers.exists():
        return []
    files = []
    for rel in ("parks.geojson", "transit.geojson", "stations.geojson", "stops.json"):
        if (layers / rel).exists():
            files.append(f"  cities/{city_id}/layers/{rel}")
    if (layers / "buildings").is_dir() and any((layers / "buildings").glob("*.json")):
        files.append(f"  cities/{city_id}/layers/buildings/")
    if (layers / "twin").is_dir() and any((layers / "twin").glob("*.json")):
        files.append(f"  cities/{city_id}/layers/twin/")
    return files


def osm_layers_block(city_id):
    """The OpenStreetMap credit block for a city's detail layers (the same
    block amsterdam_sources_tail writes by hand), listing the layer files the
    city actually ships. Empty when the city has no layers."""
    files = osm_layer_files(city_id)
    if not files:
        return []
    bar = "-" * 78
    return ["", bar, "Files made from OpenStreetMap", bar, "",
            textwrap.fill("Contains information from OpenStreetMap, which is made available under the Open Database License "
                          "(ODbL) 1.0. (c) OpenStreetMap contributors, https://www.openstreetmap.org/copyright. "
                          "The data files below are extracts of that database and are available under the same license: "
                          "https://opendatacommons.org/licenses/odbl/1-0/", 78, break_long_words=False, break_on_hyphens=False),
            "",
            *files,
            "",
            "Map credit: OpenFreeMap (c) OpenMapTiles Data from OpenStreetMap",
            "  https://openfreemap.org  https://openmaptiles.org",
            "  https://www.openstreetmap.org/copyright", ""]


def census_sources_tail(city_id):
    """The closing section of a US city's part of SOURCES.txt: its district
    boundaries are extracts of the Census Bureau's TIGER/Line files."""
    bar = "-" * 78
    return ["", bar, "Files made from the Census Bureau's boundaries", bar, "",
            textwrap.fill("The district boundaries in the file below come from the US Census Bureau's "
                          "TIGER/Line files. Census Bureau data is public domain; the Bureau asks that "
                          "it be cited as the source: https://www.census.gov/about/policies/open-data.html", 78,
                          break_long_words=False, break_on_hyphens=False),
            "", f"  cities/{city_id}/areas.geojson", *osm_layers_block(city_id), ""]


def osm_sources_tail(city_id, note):
    """The closing section for a city whose boundaries are OpenStreetMap extracts
    (Marrakech): the ODbL credit block, with a city-specific note before it."""
    bar = "-" * 78
    return ["", bar, "Files made from OpenStreetMap", bar, "",
            textwrap.fill(note, 78, break_long_words=False, break_on_hyphens=False),
            "",
            textwrap.fill("Contains information from OpenStreetMap, which is made available under the Open Database License "
                          "(ODbL) 1.0. (c) OpenStreetMap contributors, https://www.openstreetmap.org/copyright. "
                          "The data files below are extracts of that database and are available under the same license: "
                          "https://opendatacommons.org/licenses/odbl/1-0/", 78, break_long_words=False, break_on_hyphens=False),
            "", f"  cities/{city_id}/areas.geojson", *osm_layer_files(city_id), ""]


def licence_ouverte_sources_tail(city_id, note):
    """The closing sections for a city whose boundaries are Licence Ouverte
    data (Paris): the boundary terms block, then the OSM layers block."""
    bar = "-" * 78
    return ["", bar, "Files made from the city's boundaries", bar, "",
            textwrap.fill(note, 78, break_long_words=False, break_on_hyphens=False),
            "", f"  cities/{city_id}/areas.geojson", *osm_layers_block(city_id), ""]


def main():
    owners = build_owners()
    frameworks = build_frameworks()
    extensions, ext_variables = load_extensions()
    variables = build_variables(owners, ext_variables)
    indicators, targets = build_indicators(owners, variables, extensions)
    apply_translations(indicators, load_translations())

    used_units = {i["unit"] for i in indicators} | {v["unit"] for v in variables.values()}
    units = {}
    for u in sorted(used_units):
        ar, en = UNIT_LABELS.get(u, (u, u))
        units[u] = {"ar": ar, "en": en}

    domains_used = sorted({i["domain"] for i in indicators})
    catalog = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stats": {
            "total": len(indicators),
            "operational": sum(1 for i in indicators if i["status"] == "operational"),
            "ready": sum(1 for i in indicators if i["status"] == "ready"),
            "indexed": sum(1 for i in indicators if i["status"] == "indexed"),
            "variables": len(variables),
            "frameworks": len(frameworks),
            "domains": len(domains_used),
        },
        "frameworks": list(frameworks.values()),
        "owners": list(owners.values()),
        "domains": [
            {"id": d, "name_ar": DOMAIN_LABELS[d][0], "name_en": DOMAIN_LABELS[d][1]}
            for d in domains_used
        ],
        "units": units,
        "variables": list(variables.values()),
        "indicators": indicators,
    }

    seed = build_seed(indicators, targets, variables, owners)
    registries = build_sources(seed)
    sources = dict(registries)["amsterdam"]
    sk_sources = dict(registries)["strasbourg-kehl"]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "catalog.json", "w", encoding="utf-8") as fh:
        json.dump(catalog, fh, ensure_ascii=False, separators=(",", ":"))
    # Compressed runtime artifact the SPA actually loads (data/catalog.bin). The plain
    # catalog.json is kept for tests/inspection but is NOT shipped to the public site;
    # only the .bin is, so the raw knowledge base isn't a directly-readable URL.
    packed = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(packed)
    (OUT_DIR / "catalog.bin").write_bytes(buf.getvalue())
    # content hash: the app refreshes unedited demo cities when this changes
    seed["revision"] = hashlib.sha256(json.dumps(seed, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    with open(OUT_DIR / "seed_workspace.json", "w", encoding="utf-8") as fh:
        json.dump(seed, fh, ensure_ascii=False, separators=(",", ":"))

    with open(OUT_DIR / "sources.json", "w", encoding="utf-8") as fh:
        json.dump(sources, fh, ensure_ascii=False, separators=(",", ":"))
    with open(OUT_DIR / "sources_strasbourg-kehl.json", "w", encoding="utf-8") as fh:
        json.dump(sk_sources, fh, ensure_ascii=False, separators=(",", ":"))
    text_parts = [
        sources_text(sources, variables),
        sources_text(sk_sources, variables, heading="Sources of the Strasbourg-Kehl data",
                     tail=strasbourg_kehl_sources_tail()),
    ]
    cfg_by_id = {c["id"]: c for c in EXTRA_CITY_CONFIGS}
    for city_id, registry in registries:
        if city_id in ("amsterdam", "strasbourg-kehl"):
            continue
        cfg = cfg_by_id[city_id]
        with open(OUT_DIR / f"sources_{city_id}.json", "w", encoding="utf-8") as fh:
            json.dump(registry, fh, ensure_ascii=False, separators=(",", ":"))
        if cfg.get("sources_tail") == "osm":
            tail = osm_sources_tail(city_id, cfg["sources_tail_note"])
        elif cfg.get("sources_tail") == "licence-ouverte":
            tail = licence_ouverte_sources_tail(city_id, cfg["sources_tail_note"])
        else:
            tail = census_sources_tail(city_id)
        text_parts.append(sources_text(
            registry, variables, heading=cfg["sources_heading"], tail=tail))
    (OUT_DIR / "SOURCES.txt").write_text("\n".join(text_parts), encoding="utf-8")

    print("catalog:", catalog["stats"])
    print("seed cities:", [c["id"] for c in seed["cities"]])
    print("written to", OUT_DIR)


if __name__ == "__main__":
    main()
