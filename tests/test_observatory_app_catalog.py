# SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
# SPDX-License-Identifier: MIT

"""Integrity tests for the Observatory app catalog (ui/observatory/data/).

Run tools/build_app_catalog.py first; these tests validate its output so the
SPA can trust the data contract.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "ui" / "observatory"
DATA = APP_DIR / "data"

ALLOWED_OPS = {"value", "add", "subtract", "multiply", "divide", "round", "completeness_pct"}
ALLOWED_STATUS = {"operational", "ready", "indexed"}
REQUEST_STATUSES = {"not_started", "requested", "received", "validated", "approved"}
QUALITIES = {"validated", "estimated", "pending", "missing"}


def load(name):
    with open(DATA / name, encoding="utf-8") as fh:
        return json.load(fh)


def walk_expr(node, refs):
    if isinstance(node, str):
        refs.add(node)
    elif isinstance(node, (int, float)):
        return
    elif isinstance(node, dict):
        assert node.get("op") in ALLOWED_OPS, f"illegal op {node.get('op')}"
        for a in node.get("args", []):
            walk_expr(a, refs)
    else:
        raise AssertionError(f"bad expression node {node!r}")


class TestCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load("catalog.json")
        cls.seed = load("seed_workspace.json")
        assert cls.seed["version"] == 2, "seed must use workspace v2 (period/area keyed)"
        cls.var_ids = {v["id"] for v in cls.catalog["variables"]}
        cls.owner_ids = {o["id"] for o in cls.catalog["owners"]}
        cls.domain_ids = {d["id"] for d in cls.catalog["domains"]}
        cls.fw_ids = {f["id"] for f in cls.catalog["frameworks"]}
        cls.ind_by_id = {i["id"]: i for i in cls.catalog["indicators"]}

    def test_stats_match_contents(self):
        stats = self.catalog["stats"]
        inds = self.catalog["indicators"]
        self.assertEqual(stats["total"], len(inds))
        for status in ALLOWED_STATUS:
            self.assertEqual(
                stats.get(status if status != "operational" else "operational"),
                sum(1 for i in inds if i["status"] == status),
            )
        self.assertEqual(stats["variables"], len(self.catalog["variables"]))

    def test_indicators_are_bilingual_and_classified(self):
        for ind in self.catalog["indicators"]:
            self.assertTrue(ind["name_ar"], ind["id"])
            self.assertTrue(ind["name_en"], ind["id"])
            self.assertIn(ind["status"], ALLOWED_STATUS, ind["id"])
            self.assertIn(ind["domain"], self.domain_ids, ind["id"])
            self.assertIn(ind["framework"], self.fw_ids, ind["id"])
            self.assertIn(ind["owner_id"], self.owner_ids, ind["id"])

    def test_variables_are_bilingual_with_unit_labels(self):
        units = self.catalog["units"]
        for v in self.catalog["variables"]:
            self.assertTrue(v["name_ar"], v["id"])
            self.assertTrue(v["name_en"], v["id"])
            self.assertIn(v["unit"], units, f"{v['id']}: unit {v['unit']} has no bilingual label")
            self.assertIn(v["owner_id"], self.owner_ids, v["id"])

    def test_computable_indicators_have_valid_formulas(self):
        for ind in self.catalog["indicators"]:
            if ind["status"] in ("operational", "ready"):
                self.assertIsNotNone(ind["formula"], ind["id"])
                refs = set()
                walk_expr(ind["formula"]["expression"], refs)
                for ref in refs:
                    self.assertIn(ref, self.var_ids, f"{ind['id']}: unknown variable {ref}")
                    self.assertIn(ref, set(ind["variables"]), f"{ind['id']}: {ref} not listed in required variables")
            for ref in ind["variables"]:
                self.assertIn(ref, self.var_ids, f"{ind['id']}: unknown required variable {ref}")

    def test_the_observatorys_own_formulas_never_pass_as_official(self):
        own = [i for i in self.catalog["indicators"] if i["framework"] == "LOCAL"]
        self.assertEqual(len(own), 10)
        for ind in self.catalog["indicators"]:
            self.assertEqual(ind["evidence"] == "observatory", ind["framework"] == "LOCAL", ind["id"])
        self.assertEqual({i["code"] for i in own if "near_un" in i},
                         {"OBS-POP-002", "OBS-TRN-001", "OBS-GRN-001", "OBS-WST-001", "OBS-WAT-001", "OBS-MOB-001", "OBS-AIR-001"})
        for ind in own:
            self.assertTrue(ind["code"].startswith("OBS-"), ind["id"])   # the license names them by this prefix
            u = ind.get("near_un")
            if u:
                if "indicator" in u:
                    self.assertEqual("SDG " + self.ind_by_id[u["indicator"]]["code"], u["name"], ind["id"])
                self.assertRegex(u["document"], r"^https://(unstats\.un\.org|unhabitat\.org|www\.itu\.int)/", ind["id"])
                self.assertTrue(u["differs_en"] and u["differs_ar"], ind["id"])

    def test_a_proxy_or_a_model_never_passes_as_the_official_method(self):
        proxies = {i["code"] for i in self.catalog["indicators"] if i["evidence"] == "proxy"}
        self.assertEqual(proxies, {"UMF-WATER-QUALITY-LOCAL", "UMF-RENEWABLE-ENERGY-LOCAL",
                                   "1.5.2", "1.5.3", "3.2.1", "3.3.4", "3.4.2", "3.9.1", "3.9.3", "3.a.1", "11.5.2", "11.b.2"})
        for ind in self.catalog["indicators"]:
            notes = ind.get("completion_notes", "")
            if ind["classification"] == "proxy" or "operational proxy" in notes or "official series is age-standardized" in notes.lower():
                self.assertNotEqual(ind["evidence"], "official_metadata", ind["id"])   # 2.1.1 stays "derived, pending review"
        sources = {rec["source"] for c in self.seed["cities"] if c["id"] == "amsterdam"
                   for areas in c["values"].values() for vals in areas.values()
                   for vid, rec in vals.items() if vid == "VAR_POP_PT_ACCESS" and "building volume" in rec["source"]}
        self.assertTrue(sources)
        for s in sources:
            self.assertTrue(s.startswith("Modelled by the Urban Observatory; close to SDG 11.2.1, not the official method:"), s)

    def test_no_duplicate_indicator_ids(self):
        ids = [i["id"] for i in self.catalog["indicators"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_seed_cities_reference_catalog(self):
        for c in self.seed["cities"]:
            agency_ids = {a["id"] for a in c["agencies"]}
            for pid in c["program"]:
                self.assertIn(pid, self.ind_by_id, f"{c['id']}: unknown program indicator {pid}")
            self.assertEqual(sorted(c["values"]), c["periods"], f"{c['id']}: values not keyed by its periods")
            self.assertEqual(sorted(c["assignments"]), c["periods"])
            area_ids = {"city"} | {a["id"] for a in c["areas"]}
            for period in c["periods"]:
                for vid, asg in c["assignments"][period].items():
                    self.assertIn(vid, self.var_ids, f"{c['id']}: assignment for unknown variable {vid}")
                    self.assertIn(asg["status"], REQUEST_STATUSES)
                    if asg["agency_id"]:
                        self.assertIn(asg["agency_id"], agency_ids)
                for area, area_values in c["values"][period].items():
                    self.assertIn(area, area_ids, f"{c['id']}: values for unknown area {area}")
                    for vid, rec in area_values.items():
                        self.assertIn(vid, self.var_ids, f"{c['id']}: value for unknown variable {vid}")
                        self.assertIn(rec["quality"], QUALITIES)
                        if rec["quality"] == "missing":
                            self.assertIsNone(rec["value"], f"{c['id']}/{vid}: missing quality must have null value")

    def test_seed_district_boundaries_match_areas(self):
        """Cities with a 3D map ship a boundaries file whose feature ids are exactly the areas."""
        for c in self.seed["cities"]:
            geo = c.get("geo")
            if not geo:
                continue
            path = APP_DIR / geo["areas_url"]
            self.assertTrue(path.is_file(), f"{c['id']}: missing {geo['areas_url']}")
            fc = json.loads(path.read_text(encoding="utf-8"))
            ids = {f["properties"]["id"] for f in fc["features"]}
            self.assertEqual(ids, {a["id"] for a in c["areas"]}, f"{c['id']}: boundary ids differ from areas")

    def test_seed_has_no_demo_city(self):
        """The fictional Demo (sandbox) city was dropped 1 Jan 2027: real cities only."""
        ids = [c["id"] for c in self.seed["cities"]]
        self.assertNotIn("demo_city", ids)
        self.assertEqual(len(ids), 11, f"expected the 11 real cities, got {ids}")

    def test_seed_city_computes(self):
        """Re-implement the engine's core rule: a real city's density must compute."""
        ams = next(c for c in self.seed["cities"] if c["id"] == "amsterdam")
        latest = ams["values"][ams["periods"][-1]]["city"]
        pop = latest["VAR_POP_TOTAL"]["value"]
        area = latest["VAR_URBAN_AREA_SQKM"]["value"]
        self.assertIsNotNone(pop)
        self.assertIsNotNone(area)
        self.assertGreater(pop / area, 0)

    def test_workspace_layers_ship_with_the_seed(self):
        """A city whose workspace holds detail layers ships them in the seed:
        geo.layers names files that exist next to the seed, and the buildings
        template resolves for at least one district."""
        import csv as _csv
        for c in self.seed["cities"]:
            ws_layers = ROOT / "city_workspaces" / c["id"] / "spatial" / "layers"
            if not ws_layers.exists():
                continue
            layers = c["geo"].get("layers")
            self.assertIsNotNone(layers, f"{c['id']}: workspace has layers but the seed ships none")
            for key, url in layers.items():
                if key == "buildings":
                    ids = [a["id"] for a in c["areas"]]
                    hits = [i for i in ids if (APP_DIR / url.replace("{id}", i)).is_file()]
                    self.assertTrue(hits, f"{c['id']}: buildings template resolves for no district")
                else:
                    self.assertTrue((APP_DIR / url).is_file(), f"{c['id']}: {key} -> {url} missing")

    def test_seed_area_geometries_are_polygonal(self):
        # the engines draw polygons only: a GeometryCollection left over from a
        # boundary difference (polygons plus zero-area slivers) breaks the twin
        for city in self.seed["cities"]:
            with self.subTest(city=city["id"]):
                fc = json.loads((APP_DIR / city["geo"]["areas_url"]).read_text(encoding="utf-8"))
                for feature in fc["features"]:
                    self.assertIn(feature["geometry"]["type"], ("Polygon", "MultiPolygon"))

    def test_city_only_values_match_their_workspace_file(self):
        """Figures that exist for a city only (city_values.csv, e.g. road
        traffic deaths) reach the seed's city values unchanged."""
        import csv as _csv
        for c in self.seed["cities"]:
            path = ROOT / "city_workspaces" / c["id"] / "city_values.csv"
            if not path.is_file() or c["id"] == "amsterdam":
                continue  # Amsterdam keeps its city-only figures out of the seed on purpose
            with open(path, encoding="utf-8") as fh:
                for r in _csv.DictReader(fh):
                    if r["period"] not in c["values"]:
                        continue
                    rec = c["values"][r["period"]]["city"].get(r["variable_id"])
                    self.assertIsNotNone(rec, f"{c['id']}: {r['variable_id']} {r['period']} not in the seed")
                    self.assertEqual(rec["value"], float(r["value"]),
                                     f"{c['id']}: {r['variable_id']} {r['period']} differs from city_values.csv")


if __name__ == "__main__":
    unittest.main()
