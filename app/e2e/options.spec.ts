// The I2.1b gate (claude/hub_maps/i21b_plan.md, 4.3): Line 6 in main and three scenarios side by side, every figure
// equal to what the line sheet shows for that scenario, nothing worked out again that has not changed.
//
// A moves a bend point, B takes a station away, C changes nothing. The first test compares every cell with the
// sheet's own text, in metres and in feet, and counts the hub's jobs; the second edits; the third is the draft, the
// keyboard, the export and an idle table; the last is two lines whose sheet lays a design in first. Each makes its own
// scenarios.

import { readFileSync } from "node:fs";
import type { APIRequestContext, Page, Request } from "@playwright/test";
import { API, expect, line6Section, openApp, profileOf, scenario, test } from "./helpers.ts";

interface Job {
  id: string;
  type: string;
  scope: string;
  view: string;
  state: string;
  started: string | null;
  reason: string;
}
type ProfileData = { pvi: [number, number][]; del?: string[] } & Record<string, unknown>;

const jobsOf = async (request: APIRequestContext): Promise<Job[]> =>
  ((await (await request.get(`${API}/jobs?limit=500`)).json()) as { items: Job[] }).items;
const layerOf = (j: Job) => j.view.split("|")[0];
/** A rail that the live hub keeps ready by itself for another line (region/live, watch_rails: Lines 2b, 10, 11 and
 * 13). On a new hub it is made once, at any moment of the first minutes, whatever is open. A pane's own work on the
 * same kind of job has the reason "ask" or "upstream" and is counted. */
const hubsOwn = (j: Job, sid: string) => j.type === "profiles.neighbour" && j.reason === "goal" && j.scope !== sid;
/** The jobs made since a list, by id, without the hub's own (those are printed). */
const newJobs = async (request: APIRequestContext, before: readonly Job[], sid: string) => {
  const had = new Set(before.map((j) => j.id));
  const made = (await jobsOf(request)).filter((j) => !had.has(j.id));
  for (const j of made) if (hubsOwn(j, sid)) console.log(`not counted, the hub's own: ${j.type} of ${j.scope}`);
  return made.filter((j) => !hubsOwn(j, sid));
};

/** Change a layer's Line 6 profile as a save does: one JSON patch on the record the view shows. */
async function edit(request: APIRequestContext, sid: string, layer: string, change: (d: ProfileData) => unknown[]) {
  const rec = (await profileOf(request, sid, layer)) as {
    id: string;
    layer: string;
    version: number;
    data: ProfileData;
  };
  const r = await request.patch(`${API}/k/profile/${rec.id}?layer=${encodeURIComponent(layer)}`, {
    data: JSON.stringify(change(rec.data)),
    headers: {
      "X-CR-Client": "e2e",
      "If-Match": `"${rec.layer}:${rec.version}"`,
      "Content-Type": "application/json-patch+json",
    },
  });
  expect(r.ok(), `edit ${layer}: ${r.status()} ${await r.text()}`).toBeTruthy();
}
/** The bend point nearest a chainage goes up by dz metres. */
const bend = (c: number, dz: number) => (d: ProfileData) => {
  const i = d.pvi.reduce((a, p, k) => (Math.abs(p[0] - c) < Math.abs((d.pvi[a]?.[0] ?? 0) - c) ? k : a), 0);
  return [{ op: "replace", path: `/data/pvi/${i}/1`, value: (d.pvi[i]?.[1] ?? 0) + dz }];
};

async function threeScenarios(request: APIRequestContext) {
  const sid = await line6Section(request);
  const a = await scenario(request, "opt-a");
  const b = await scenario(request, "opt-b");
  const c = await scenario(request, "opt-c");
  // a few cm of this run's own, so that a hub used before has not worked the same design out already
  const own = (Date.now() % 900) / 1000;
  await edit(request, sid, a, bend(5800, 3 + own));
  const platforms = (await (await request.get(`${API}/k/platform?parent=${sid}&limit=500`)).json()) as {
    items: { id: string; data: { name: string } }[];
  };
  const forest = platforms.items.find((p) => p.data.name === "Forest")?.id as string;
  expect(forest, "Line 6 has a station named Forest").toBeTruthy();
  await edit(request, sid, b, (d) => [
    { op: d.del ? "replace" : "add", path: "/data/del", value: [...(d.del ?? []), forest] },
    ...bend(13_170, own)(d),
  ]);
  return { sid, a, b, c, forest };
}

const table = (page: Page) => page.getByTestId("options-table");
const row = (page: Page, layer: string) => table(page).locator(`tr[data-row="${layer}"]`);
/** Every cell has its value and nothing is on its way. */
async function full(page: Page, timeout = 150_000): Promise<void> {
  await expect(table(page).locator("td").first()).toBeVisible({ timeout });
  await expect(table(page).locator("td.waiting, td.old, td.failed")).toHaveCount(0, { timeout });
}
/** The values of a row by column id, without the differences. */
const valuesOf = (page: Page, layer: string): Promise<Record<string, string>> =>
  row(page, layer).evaluate((tr) =>
    Object.fromEntries(
      [...tr.querySelectorAll<HTMLElement>("td[data-col]")].map((td) => [
        td.dataset.col as string,
        td.querySelector(".opt-v")?.textContent ?? "",
      ]),
    ),
  );
/** Every text of the table, to compare it with itself. */
const allOf = (page: Page) =>
  table(page).evaluate((t) =>
    Object.fromEntries(
      [...t.querySelectorAll<HTMLElement>("tr[data-row]")].map((tr) => [
        tr.dataset.row as string,
        [...tr.querySelectorAll("td")].map((td) => td.textContent).join(" | "),
      ]),
    ),
  );

/** The same figures as the line sheet writes them, read from its own panels. */
const sheetFigures = (page: Page): Promise<Record<string, string>> =>
  page.locator('[data-pane="line-sheet"]').evaluate((root) => {
    const out: Record<string, string> = {};
    const at = (id: string) => root.querySelector(`[data-testid="${id}"]`);
    const names: Record<string, string> = {
      Stations: "stations",
      "Steepest grade": "grade",
      "Tightest curve": "curve",
      "Deepest station": "deepest_station",
      "Mean station depth": "mean_depth",
      "Deepest rail": "deepest_rail",
    };
    for (const dt of at("line-summary")?.querySelectorAll("dt") ?? []) {
      const id = names[dt.firstChild?.textContent ?? ""];
      if (id) out[id] = dt.nextElementSibling?.textContent ?? "";
    }
    for (const t of ["elevated", "atgrade", "trough", "cutcover", "shield", "deep", "sunk"]) {
      const s = at("type-table")?.querySelector(`[data-type="${t}"]`);
      out[`len_${t}`] = s?.nextElementSibling?.textContent ?? "0.00 km";
    }
    for (const [dir, k] of [
      ["1", "fwd"],
      ["-1", "back"],
    ] as const) {
      const li = [...root.querySelectorAll(`.rt-dir[data-dir="${dir}"] [data-testid="run-totals"] li`)];
      const of = (word: string) =>
        li.find((x) => x.textContent?.startsWith(`${word} `))?.textContent?.slice(word.length + 1);
      out[`trip_${k}`] = of("Trip") ?? "";
      out[`running_${k}`] = of("Running") ?? "";
      out[`speed_${k}`] = of("Average") ?? "";
    }
    const n = /(\d+) errors · (\d+) warnings · (\d+) notes(?: · (\d+) crossings)?/.exec(
      at("issue-counts")?.textContent ?? "",
    );
    for (const [i, k] of ["errors", "warnings", "notes", "pending"].entries()) out[k] = n ? (n[i + 1] ?? "0") : "";
    return out;
  });
/** The depth of each station from the sheet's Stations table, by platform id, with the unit its heading leaves out
 * ("+2.1" there is above the ground). */
const sheetDepths = (page: Page, unit: string): Promise<Record<string, string>> =>
  page.getByTestId("station-table").evaluate(
    (t, u) =>
      Object.fromEntries(
        [...t.querySelectorAll<HTMLElement>("tr[data-platform]")].map((tr) => {
          const d = tr.querySelectorAll("td")[3]?.textContent ?? "";
          return [tr.dataset.platform as string, d.startsWith("+") ? `${d.slice(1)} ${u} above` : `${d} ${u}`];
        }),
      ),
    unit,
  );

/** Tick every column, so that each one is compared. */
async function allColumns(page: Page): Promise<void> {
  await page.getByTestId("options-columns").click();
  const list = page.getByTestId("options-columns-list");
  for (const box of await list.locator('input[type="checkbox"]').all()) await box.check();
  await page.keyboard.press("Escape");
  await expect(list).toBeHidden();
}

test("Line 6: three scenarios side by side, every figure the sheet's own, nothing worked out twice", async ({
  page,
  request,
  watch,
}) => {
  test.setTimeout(480_000);
  const { sid, a, b, c } = await threeScenarios(request);
  const before = await jobsOf(request);
  const line = (await (await request.get(`${API}/k/section/${sid}`)).json()).data as { route: string };
  await openApp(page, `layer=main&sel=section:${sid}`);
  const t0 = Date.now();
  await page.getByTestId("sheet-options").click();
  // every open scenario is there; the test wants its own three
  await expect(row(page, c)).toBeVisible();
  for (const other of await table(page)
    .locator("tbody tr[data-row]")
    .evaluateAll((x) => x.map((t) => (t as HTMLElement).dataset.row as string)))
    if (![a, b, c].includes(other)) await row(page, other).locator(".opt-remove").click();
  await full(page);
  console.log(`the table opened on a new hub to every value: ${Date.now() - t0} ms`);
  await expect(row(page, "main")).toContainText("base");
  await expect(row(page, b)).toContainText("1 fewer station than main");
  await expect(row(page, c)).toContainText("no difference from main on this line");
  await allColumns(page);

  // each row on the sheet, in metres and then in feet
  const layers = ["main", a, b, c];
  for (const unit of ["m", "ft"]) {
    if (unit === "ft") {
      // the scenario on the sheet stays: the switch alone turns every figure of it over
      await page.getByTestId("units").click();
      const mine = await valuesOf(page, c);
      expect(mine.trip_fwd && mine.speed_fwd).toMatch(/ mph$/);
      await expect
        .poll(async () => {
          const s = await sheetFigures(page);
          return Object.fromEntries(Object.keys(mine).map((k) => [k, s[k] ?? "(not on the sheet)"]));
        })
        .toEqual(mine);
    }
    for (const layer of layers) {
      await row(page, layer).locator('td[data-col="stations"]').click();
      await expect(row(page, layer)).toHaveAttribute("aria-current", "true");
      expect(new URL(page.url()).searchParams.get("layer") ?? "main").toBe(layer);
      const mine = await valuesOf(page, layer);
      expect(Object.keys(mine).length, "the columns compared").toBeGreaterThan(15);
      await expect
        .poll(
          async () => {
            const s = await sheetFigures(page);
            return Object.fromEntries(Object.keys(mine).map((k) => [k, s[k] ?? "(not on the sheet)"]));
          },
          { timeout: 90_000, message: `${layer} in ${unit}` },
        )
        .toEqual(mine);
      expect(await valuesOf(page, layer)).toEqual(mine);
      // and the depth of every station, by station
      await page.getByTestId("options-by-station").click();
      const depths = await table(page).evaluate(
        (t, l) =>
          Object.fromEntries(
            [...t.querySelectorAll<HTMLElement>("tbody tr[data-row]")]
              .map((tr) => [tr.dataset.row, tr.querySelector(`td[data-col="${l}"] .opt-v`)?.textContent ?? ""])
              .filter(([, v]) => v !== "removed"),
          ),
        layer,
      );
      expect(Object.keys(depths).length).toBeGreaterThan(25);
      await expect.poll(() => sheetDepths(page, unit), { timeout: 30_000 }).toEqual(depths);
      await page.getByTestId("options-by-scenario").click();
      await expect(row(page, "main")).toBeVisible();
    }
  }
  await page.getByTestId("units").click();

  // C is main on this line, so its run is main's: three runs for four rows (two where the hub had main's before)
  const made = await newJobs(request, before, sid);
  // counted: runs that started. C's may be queued while main's is still at work and then closed on main's result,
  // never started; those are printed.
  const asked = made.filter((j) => j.type === "railsim.run");
  const runs = (l: string) => asked.filter((j) => j.started && layerOf(j) === l).length;
  console.log(
    `runs queued and closed without starting: ${
      asked
        .filter((j) => !j.started)
        .map(layerOf)
        .join(", ") || "none"
    }`,
  );
  const hadMain = before.some((j) => j.type === "railsim.run" && layerOf(j) === "main" && j.scope === line.route);
  console.log(`runs: main ${runs("main")}, A ${runs(a)}, B ${runs(b)}, C ${runs(c)}; main's was there: ${hadMain}`);
  expect([runs(a), runs(b), runs("main") + runs(c)]).toEqual([1, 1, hadMain ? 0 : 1]);

  // closed and opened again: the answers are there, and no job runs. After other specs the hub has more open
  // scenarios, which the table offers again and which may never have been worked out: that is new work, once. So the
  // first time these four start nothing, and the second time nothing starts for any scenario.
  const idle = () =>
    expect
      .poll(async () => (await jobsOf(request)).filter((j) => !/done|failed|cancelled/.test(j.state)).length, {
        timeout: 120_000,
      })
      .toBe(0);
  const reopen = async () => {
    await page.locator(".dv-tab", { hasText: "Options" }).locator(".dv-default-tab-action").click();
    await expect(table(page)).toHaveCount(0);
    await idle();
    const still = await jobsOf(request);
    const t1 = Date.now();
    await page.getByTestId("sheet-options").click();
    await full(page);
    console.log(`opened again: ${Date.now() - t1} ms`);
    await page.waitForTimeout(2000);
    return newJobs(request, still, sid);
  };
  const first = await reopen();
  expect(first.filter((j) => layers.includes(layerOf(j) as string)).map((j) => `${j.type} ${j.view}`)).toEqual([]);
  expect((await reopen()).map((j) => `${j.type} ${j.view}`)).toEqual([]);
  expect(watch.consoleErrors).toEqual([]);
});

test("Line 6: an edit works out its own scenario alone, and every difference follows an edit of the base", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const { sid, a, b, c } = await threeScenarios(request);
  await openApp(page, `layer=main&sel=section:${sid}&opt=${sid},main,${a},${b},${c}`);
  await full(page);
  await page.waitForTimeout(1000);
  const loads: string[] = [];
  const seen: string[] = [];
  const onReq = (r: Request) => {
    if (r.isNavigationRequest()) loads.push(r.url());
    if (/\/results\/[0-9a-f]+$/.test(r.url()) || r.url().includes("/x/options/")) seen.push(`${r.method()} ${r.url()}`);
  };
  page.on("request", onReq);

  // cut and cover for shield there: the lengths move
  const cut = row(page, a).locator('td[data-col="len_cutcover"] .opt-v');
  const cutWas = await cut.textContent();
  let was = await allOf(page);
  let jobs = await jobsOf(request);
  const t0 = Date.now();
  await edit(request, sid, a, bend(5800, -6));
  await expect(cut).not.toHaveText(cutWas ?? "", { timeout: 60_000 });
  await full(page);
  console.log(`a saved edit to its row, both halves: ${Date.now() - t0} ms`);
  await page.waitForTimeout(1500);
  let now = await allOf(page);
  for (const l of ["main", b, c]) expect(now[l], l).toBe(was[l]);
  expect((await newJobs(request, jobs, sid)).filter((j) => layerOf(j) !== a).map((j) => `${j.type} ${j.view}`)).toEqual(
    [],
  );
  // the design and the run: one read each, and the table never asked again
  expect(seen.filter((x) => x.includes("/x/options/"))).toEqual([]);
  expect(seen).toHaveLength(2);
  expect(loads).toEqual([]);

  // A the base: no request at all; then edited, each difference follows and only A's work runs
  seen.length = 0;
  await page.getByTestId("options-base").selectOption(a);
  await expect(table(page).locator("thead tr[data-row]")).toHaveAttribute("data-row", a);
  await expect(row(page, "main")).toBeVisible();
  await page.waitForTimeout(500);
  expect(seen).toEqual([]);
  was = await allOf(page);
  jobs = await jobsOf(request);
  await edit(request, sid, a, bend(5800, 7));
  await expect(page.getByTestId("options-note")).toContainText(`${a} changed at`, { timeout: 60_000 });
  await full(page);
  await page.waitForTimeout(1500);
  now = await allOf(page);
  for (const l of ["main", b, c]) expect(now[l], `${l} against the base`).not.toBe(was[l]);
  expect((await newJobs(request, jobs, sid)).filter((j) => layerOf(j) !== a).map((j) => `${j.type} ${j.view}`)).toEqual(
    [],
  );
  page.off("request", onReq);
});

test("Line 6: a draft is said and not counted; the keyboard, the export, and an idle table that asks nothing", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const { sid, a, b } = await threeScenarios(request);
  await openApp(page, `layer=${b}&sel=section:${sid}&opt=${sid},main,${a},${b}`);
  await full(page);
  await expect(row(page, b)).toContainText("on the sheet");

  // a level typed on the sheet, not saved
  const was = await valuesOf(page, b);
  // the table under it leaves the sheet little height, so its own tables are folded away until they are asked for
  await expect(page.getByTestId("sheet-tables")).toHaveAttribute("aria-pressed", "false");
  await page.getByTestId("sheet-tables").click();
  const level = page.getByLabel("PVI 1 level");
  await level.fill(String(Number(await level.inputValue()) + 1));
  await level.press("Tab");
  await expect(row(page, b)).toContainText("unsaved edits, not counted here");
  expect(await valuesOf(page, b)).toEqual(was);
  await page.getByTestId("sheet-discard").click();
  await expect(row(page, b)).not.toContainText("unsaved edits");

  // the keyboard: down to A, Enter opens it on the sheet and the focus stays; Back returns
  await row(page, "main").locator(".opt-open").focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(row(page, a)).toHaveAttribute("aria-current", "true");
  await expect(row(page, a).locator(".opt-open")).toBeFocused();
  await page.goBack();
  await expect(row(page, b)).toHaveAttribute("aria-current", "true");
  // no row moved under the pointer: "on the sheet" has its room already
  const tops = () =>
    table(page)
      .locator("tr[data-row]")
      .evaluateAll((x) => x.map((t) => t.getBoundingClientRect().top));
  const at = await tops();
  await row(page, a).locator('td[data-col="stations"]').click();
  await expect(row(page, a)).toHaveAttribute("aria-current", "true");
  expect(await tops()).toEqual(at);
  // Back is a step on the sheet; what the table shows is not undone by it
  await row(page, b).locator(".opt-remove").click();
  await expect(row(page, b)).toHaveCount(0);
  await page.goBack();
  await expect(page.getByTestId("options-hint")).toHaveText("");
  await expect.poll(() => new URL(page.url()).searchParams.get("layer")).toBe(b);
  await expect(row(page, b)).toHaveCount(0);
  expect(new URL(page.url()).searchParams.get("opt")).toBe(`${sid},main,${a}`);
  await page.getByTestId("options-add").selectOption(b);
  await full(page);

  // a place in the table is where the sheet's cursor goes
  await row(page, a).locator('td[data-col="grade"] .opt-place').click();
  const place = /(\d+)\+(\d+)/.exec((await valuesOf(page, a)).grade ?? "");
  const c = Number(new URL(page.url()).searchParams.get("c"));
  expect(Math.round(c)).toBe(Number(place?.[1]) * 1000 + Number(place?.[2]));

  // the file has the numbers shown
  const wait = page.waitForEvent("download");
  await page.getByTestId("options-csv").click();
  const file = await wait;
  expect(file.suggestedFilename()).toMatch(/^Line_6_options_vs_main_\d{4}-\d\d-\d\d\.csv$/);
  const lines = readFileSync(await file.path(), "utf-8")
    .replace("\ufeff", "")
    .trim()
    .split("\r\n");
  expect(lines).toHaveLength(4);
  const cells = (l: string) =>
    [...l.matchAll(/("(?:[^"]|"")*"|[^,]*)(?:,|$)/g)].map((x) => (x[1] ?? "").replace(/^"|"$/g, ""));
  const col = cells(lines[0] as string).indexOf("Trip, forward (s)");
  expect(col).toBeGreaterThan(0);
  for (const l of lines.slice(1)) {
    const x = cells(l);
    const s = Number(x[col]);
    const text = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    expect((await valuesOf(page, x[1] as string)).trip_fwd).toBe(text);
  }

  // idle: nothing is asked
  await page.waitForTimeout(5000);
  const quiet: string[] = [];
  page.on("request", (r) => quiet.push(r.url()));
  await page.waitForTimeout(3000);
  expect(quiet).toEqual([]);
});

test("Line 6: a save to a scenario others stand on never leaves an old figure or difference passing for a current one", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const { sid, a, b } = await threeScenarios(request);
  // a copy of A with a change of its own: a save to A moves both
  const child = `${a}-child`;
  const r = await request.post(`${API}/layers`, {
    data: { slug: child, tier: "scenario", parent: a },
    headers: { "X-CR-Client": "e2e" },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
  await openApp(page, `layer=main&sel=section:${sid}&opt=${sid},${a},${b},${child}`);
  await full(page);
  await page.waitForTimeout(1000);
  // every state the table passes through, with what is marked in it
  await table(page).evaluate((t) => {
    const seen: { at: number; old: number; rows: string }[] = [];
    (window as unknown as { seen: typeof seen }).seen = seen;
    const look = () =>
      seen.push({
        at: Date.now(),
        old: t.querySelectorAll("td.old, td.old-base, td.waiting").length,
        rows: [...t.querySelectorAll("tr[data-row] td")].map((td) => td.textContent).join(" | "),
      });
    look();
    new MutationObserver(look).observe(t, { subtree: true, childList: true, characterData: true, attributes: true });
  });
  await edit(request, sid, a, bend(5800, -6));
  const saved = Date.now();
  await expect(table(page).locator("td.old").first()).toBeVisible({ timeout: 5_000 });
  await full(page);
  await page.waitForTimeout(2000);
  await full(page);
  const seen = await page.evaluate(
    () => (window as unknown as { seen: { at: number; old: number; rows: string }[] }).seen,
  );
  const first = seen.find((x) => x.old);
  console.log(`a save to its rows marked: ${(first?.at ?? 0) - saved} ms after the answer; ${seen.length} states`);
  expect((first?.at ?? Number.POSITIVE_INFINITY) - saved).toBeLessThan(300);
  // with nothing marked the table says what it said before the save, or what is true after it: nothing between
  const whole = new Set(seen.filter((x) => !x.old).map((x) => x.rows));
  expect(whole.size).toBe(2);
  expect([...whole]).toEqual([seen[0]?.rows, seen.at(-1)?.rows]);
});

test("Line 6: opened on the sheet and in the table at once, the crossings not set yet are the same in both", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const sid = await line6Section(request);
  const a = await scenario(request, "opt-x");
  await edit(request, sid, a, bend(5800, 2 + (Date.now() % 900) / 1000));
  await openApp(page, `layer=${a}&sel=section:${sid}&opt=${sid},main,${a}`);
  await full(page);
  await allColumns(page);
  const of = (x: Record<string, string>) => [x.errors, x.warnings, x.notes, x.pending];
  const same = async (what: string) => {
    const mine = await valuesOf(page, a);
    expect(Number.parseInt(mine.pending ?? "", 10), what).toBeGreaterThan(0);
    await expect.poll(async () => of(await sheetFigures(page)), { timeout: 8_000, message: what }).toEqual(of(mine));
  };
  await same("the present");
  // a year the hub has not worked in yet: the sheet reads its input while the crossing lines' rails still come in
  for (let year = 2001; year < 2009; year++) {
    await openApp(page, `layer=${a}&year=${year}&sel=section:${sid}&opt=${sid},main,${a}`);
    await full(page);
    await same(String(year));
  }
});

test("on a small screen the sheet keeps its plot, and both Maximise buttons are in reach", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1280, height: 800 });
  const { sid, a, b, c } = await threeScenarios(request);
  await openApp(page, `layer=main&sel=section:${sid}&opt=${sid},main,${a},${b},${c}`);
  await full(page);
  const sheet = page.locator('[data-pane="line-sheet"]');
  const inside = async (id: string, pane: string) => {
    const at = await page.getByTestId(id).boundingBox();
    const box = await page.locator(`[data-pane="${pane}"]`).boundingBox();
    expect(at && box && at.x >= box.x && at.x + at.width <= box.x + box.width, id).toBe(true);
  };
  await inside("sheet-options", "line-sheet");
  await inside("sheet-maximise", "line-sheet");
  await inside("options-maximise", "options");
  expect((await sheet.getByTestId("sheet-canvas").boundingBox())?.height).toBeGreaterThan(240);
  // the bar is one line, and two scenarios are read whole under the base
  expect((await page.getByTestId("options-bar").boundingBox())?.height).toBeLessThan(36);
  const room = (await page.locator(".opt-scroll").boundingBox()) as { y: number; height: number };
  const second = (await row(page, b).boundingBox()) as { y: number; height: number };
  expect(second.y + second.height).toBeLessThanOrEqual(room.y + room.height);
  await page.getByTestId("options-by-station").click();
  await inside("options-maximise", "options");
  await page.getByTestId("options-by-scenario").click();
  await page.getByTestId("options-maximise").click();
  await expect(page.getByTestId("options-maximise")).toHaveText("Restore");
  await expect(row(page, c)).toBeVisible();
  await page.getByTestId("options-maximise").click();
  await expect(sheet).toBeVisible();
});

test("Lines 10 and 2b, drawn on a design that is not the saved one: each figure the sheet's own, or left out with the reason", async ({
  page,
  request,
  watch,
}) => {
  test.setTimeout(300_000);
  const sections = (await (await request.get(`${API}/k/section?limit=500`)).json()) as {
    items: { id: string; data: { name?: string } }[];
  };
  // what the station facts give: they are of the saved profile, which is not what these sheets draw
  const ofStations = ["deepest_station", "errors", "mean_depth", "notes", "stations", "warnings"];
  for (const [name, why] of [
    ["Line 10", "no saved station levels"],
    ["Line 2b", "saved against other stops"],
  ] as const) {
    const sid = sections.items.find((s) => s.data.name === name)?.id as string;
    expect(sid, name).toBeTruthy();
    const a = await scenario(request, `opt-${name.replace("Line ", "l")}`);
    if (name === "Line 2b") await edit(request, sid, a, bend(4000, 1 + (Date.now() % 900) / 1000));
    await openApp(page, `layer=main&sel=section:${sid}&opt=${sid},main,${a}`);
    await full(page);
    await allColumns(page);
    await expect(page.getByTestId("options-below")).toContainText(why);
    for (const layer of ["main", a]) {
      await row(page, layer).locator('td[data-col="trip_fwd"]').click();
      await expect(row(page, layer)).toHaveAttribute("aria-current", "true");
      const mine = await valuesOf(page, layer);
      const left = Object.keys(mine).filter((k) => mine[k] === "not known");
      expect(left.sort(), `${name}, ${layer}: left out`).toEqual(ofStations);
      const known = Object.keys(mine).filter((k) => !left.includes(k));
      expect(known.length).toBeGreaterThan(9);
      await expect
        .poll(
          async () => {
            const s = await sheetFigures(page);
            return Object.fromEntries(known.map((k) => [k, s[k] ?? "(not on the sheet)"]));
          },
          { timeout: 60_000, message: `${name}, ${layer}` },
        )
        .toEqual(Object.fromEntries(known.map((k) => [k, mine[k]])));
      console.log(`${name}, ${layer === a ? "scenario" : layer}: ${known.map((k) => `${k} ${mine[k]}`).join("; ")}`);
    }
  }
  expect(watch.consoleErrors).toEqual([]);
});

test("Line 6: on every common screen the errors, the run and the tables show whole or say why not", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const { sid, a } = await threeScenarios(request);
  await openApp(page, `layer=${a}&sel=section:${sid}`);
  await expect(page.getByTestId("station-summary")).toContainText("station error", { timeout: 90_000 });
  await expect(page.getByTestId("run-toggle")).toBeVisible({ timeout: 90_000 });

  /** Texts cut off or shown in part in the two bars, and controls past a bar's end. */
  const cut = () =>
    page.evaluate(() => {
      const bad: string[] = [];
      for (const bar of document.querySelectorAll(".sheet-bar, .opt-bar")) {
        const end = bar.getBoundingClientRect().right;
        for (const x of bar.children)
          if (x.getBoundingClientRect().right > end) bad.push(`past the end: ${x.textContent}`);
      }
      const flags = document.querySelector(".sheet-bar .flags") as HTMLElement;
      if (flags.scrollWidth > flags.clientWidth) bad.push(`cut: ${flags.textContent}`);
      for (const box of document.querySelectorAll(".sheet-bar .lead, .sheet-infos, .opt-bar > .muted")) {
        const b = box.getBoundingClientRect();
        const text = document.createRange();
        for (const n of box.childNodes) {
          text.selectNodeContents(n);
          // a long version or message ends in dots inside its own box
          const r = (n instanceof HTMLElement && n.matches(".sheet-infos > span") ? n : text).getBoundingClientRect();
          // on the line that shows, and yet not all of it inside
          if (r.width && r.top < b.bottom - 4 && (r.left < b.left - 1 || r.right > b.right + 1))
            bad.push(`in part: ${n.textContent}`);
        }
      }
      return bad;
    });
  const sizes = [
    [1280, 720],
    [1280, 800],
    [1366, 768],
    [1440, 900],
    [1536, 864],
    [1600, 1000],
    [1920, 1080],
  ] as const;
  const band = page.getByTestId("run-toggle");
  const note = page.getByTestId("run-note");
  for (const withTable of [false, true]) {
    if (withTable) {
      await page.getByTestId("sheet-options").click();
      await full(page);
      // opened by Ben, the table has the focus: the arrows work at once
      await expect(row(page, "main").locator(".opt-open")).toBeFocused();
    }
    for (const [width, height] of sizes) {
      const at = `${width} x ${height}${withTable ? " with the table" : ""}`;
      await page.setViewportSize({ width, height });
      await expect.poll(async () => (await band.isVisible()) !== (await note.isVisible()), { message: at }).toBe(true);
      await expect.poll(cut, { message: at }).toEqual([]);
      if (height >= 1000 || (!withTable && height >= 864)) await expect(band, at).toBeVisible();
      if (await note.isVisible()) await expect(note).toContainText("maximise the sheet");
      const tables = page.getByTestId("sheet-tables");
      const folded = (await tables.getAttribute("aria-pressed")) === "false";
      if (folded) await tables.click();
      const room = () =>
        page.locator('[data-pane="line-sheet"]').evaluate((root) => {
          const box = (root.querySelector(".sheet-table") as HTMLElement).getBoundingClientRect();
          const shown = [...root.querySelectorAll('[data-testid="station-table"] tr[data-platform]')].filter((tr) => {
            const r = tr.getBoundingClientRect();
            return r.top >= box.top && r.bottom <= box.bottom;
          });
          const plot = (root.querySelector(".sheet-canvas") as HTMLElement).clientHeight;
          return { rows: shown.length >= 3, plot: plot === 0 || plot >= 255 };
        });
      await expect.poll(room, { message: `the tables, ${at}` }).toEqual({ rows: true, plot: true });
      if (folded) await tables.click();
    }
  }

  // from the command list too
  await page.locator(".dv-tab", { hasText: "Options" }).locator(".dv-default-tab-action").click();
  await expect(table(page)).toHaveCount(0);
  await page.keyboard.press("Control+k");
  await page.locator(".palette input").fill("options");
  await page
    .locator(".palette li", { hasText: /options/i })
    .first()
    .click();
  await full(page);
  await expect(row(page, "main").locator(".opt-open")).toBeFocused();
});
