/* SPDX-FileCopyrightText: 2026 Mohamed Abdelrahman Ebrahim
   SPDX-License-Identifier: MIT */

// The workspace and the origin of its figures: an edit, a quality mark, an export brought back, and
// a workspace saved by an earlier release.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const file = (f) => fs.readFileSync(new URL(`../../ui/observatory/${f}`, import.meta.url), "utf8");
const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k) };
globalThis.window ??= { dispatchEvent() {} };
globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse(file(String(url))) });

const { loadWorkspace, resetWorkspace, city, setValue, importCity } = await import("../../ui/observatory/js/core/store.js");
const { setSources, sourcesFor, variableOrigin } = await import("../../ui/observatory/js/core/sources.js");
setSources(JSON.parse(file("data/sources.json")));

const at = (c, vid, area = "GA01") => c.values["2025"][area][vid];
const kind = (c, vid, area = "GA01") => variableOrigin(c, vid, area, { rec: at(c, vid, area), period: "2025" })?.kind;
const exported = () => JSON.parse(JSON.stringify({ ...city("amsterdam"), sources: sourcesFor("amsterdam") }));

beforeEach(async () => { await resetWorkspace(); });

test("store: a new number is the reader's own and drops the provider's label", () => {
  setValue("amsterdam", "VAR_POP_TOTAL", { value: 5, quality: "pending" }, { period: "2025", area: "GA01" });
  const c = city("amsterdam");
  assert.equal(kind(c, "VAR_POP_TOTAL"), "edited");
  assert.equal(at(c, "VAR_POP_TOTAL").source, "");
});

test("store: a quality mark on the same number leaves it the provider's", () => {
  const before = { ...at(city("amsterdam"), "VAR_POP_TOTAL") };
  setValue("amsterdam", "VAR_POP_TOTAL", { value: before.value, quality: "estimated" }, { period: "2025", area: "GA01" });
  const rec = at(city("amsterdam"), "VAR_POP_TOTAL");
  assert.equal(kind(city("amsterdam"), "VAR_POP_TOTAL"), "published");
  assert.deepEqual([rec.quality, rec.updated, rec.source], ["estimated", before.updated, before.source]);
  assert.ok(rec.quality_updated);
});

test("store: an exported Amsterdam brought back in keeps its sources", () => {
  const copy = importCity(exported());
  assert.notEqual(copy.id, "amsterdam");
  assert.equal(copy.sources, undefined);
  assert.equal(kind(copy, "VAR_POP_TOTAL"), "published");
  // and a copy of the copy
  const again = importCity(JSON.parse(JSON.stringify({ ...copy, sources: sourcesFor(copy) })));
  assert.equal(kind(again, "VAR_POP_TOTAL"), "published");
});

test("store: a number changed inside the file is not credited to the provider", () => {
  const data = exported();
  data.values["2025"].GA01.VAR_POP_TOTAL.value += 1;
  const copy = importCity(data);
  assert.equal(kind(copy, "VAR_POP_TOTAL"), "edited");
  assert.equal(kind(copy, "VAR_POP_TOTAL", "GA02"), "published");
});

test("store: a file that names no known city claims no source", () => {
  const data = exported();
  delete data.sources;
  data.source_city = "somewhere";
  const copy = importCity(data);
  assert.equal(copy.source_city, undefined);
  assert.equal(sourcesFor(copy), null);
});

test("store: a workspace edited under an earlier release gets the current source wording, its own edits get none", async () => {
  const old = JSON.parse(file("data/seed_workspace.json"));
  old.seedRevision = "earlier";
  const c = old.cities.find((x) => x.id === "amsterdam");
  c.edited = true; c.seeded = true;
  const vals = c.values["2025"].GA01;
  const wording = vals.VAR_POP_PT_ACCESS.source;
  vals.VAR_POP_PT_ACCESS.source = "Sum of 25 districts — Gemeente Amsterdam OIS BBGA";
  Object.assign(vals.VAR_POP_TOTAL, { value: 7, updated: "2026-12-01" });            // typed, but still labelled
  Object.assign(vals.VAR_URBAN_AREA_SQKM, { quality: "estimated", updated: "2026-12-01" });   // only its quality mark
  localStorage.setItem("uo_workspace", JSON.stringify(old));
  const fresh = await import("../../ui/observatory/js/core/store.js?earlier");
  await fresh.loadWorkspace();
  const now = fresh.city("amsterdam");
  assert.equal(at(now, "VAR_POP_PT_ACCESS").source, wording);
  assert.deepEqual([at(now, "VAR_POP_TOTAL").value, at(now, "VAR_POP_TOTAL").source, kind(now, "VAR_POP_TOTAL")], [7, "", "edited"]);
  assert.deepEqual([at(now, "VAR_URBAN_AREA_SQKM").quality, kind(now, "VAR_URBAN_AREA_SQKM")], ["estimated", "published"]);
});

test("store: a seeded city the seed no longer ships leaves on refresh, unless this browser edited it", async () => {
  const old = JSON.parse(file("data/seed_workspace.json"));
  old.seedRevision = "earlier";
  const ghost = JSON.parse(JSON.stringify(old.cities[0]));
  ghost.id = "demo_city"; ghost.seeded = true; ghost.edited = false;
  const kept = JSON.parse(JSON.stringify(old.cities[0]));
  kept.id = "demo_city_edited"; kept.seeded = true; kept.edited = true;
  old.cities.push(ghost, kept);
  localStorage.setItem("uo_workspace", JSON.stringify(old));
  const fresh = await import("../../ui/observatory/js/core/store.js?dropdemo");
  await fresh.loadWorkspace();
  assert.equal(fresh.city("demo_city"), undefined);
  assert.ok(fresh.city("demo_city_edited"), "an edited seeded city is the user's own work and stays");
  assert.ok(fresh.city("amsterdam"), "shipped cities stay");
});
