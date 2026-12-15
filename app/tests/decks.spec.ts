// The screens before a duel, in Chromium through the bridge: the collection's counts against card_list, a
// legal deck built by clicks, saved, kept over a reload and played to the end against ST-02, an illegal deck
// that the engine's problems keep from starting, delete with its question, and a scroll of the whole
// collection (frame intervals, DOM size, and no table frames while it is up). Fails on any console error.
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { engineAsk, hookEval, mulberry32, tapEngine, type Listed, type Offer } from "./harness.ts";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
interface DHook { state: string; screen: string; tableRenders: number; watchdog: boolean; warmed: boolean; offers(): Offer[] }
const h = <T>(page: Page, f: (x: DHook) => T): Promise<T> => hookEval<DHook, T>(page, f);
const base = (): string => String(test.info().project.use.baseURL ?? "http://127.0.0.1:1431");

function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  return errors;
}

async function boot(page: Page): Promise<void> {
  await page.goto("/?speed=0.08&level=fast");
  await page.waitForFunction("globalThis.grandline?.catalogReady === true", null, { timeout: 90_000 });
}

async function shown(page: Page, id: string): Promise<number> {
  const t = (await page.textContent(`#${id}-count`)) ?? "";
  return Number(/Cards\s+([\d,]+)/.exec(t)?.[1]?.replace(/,/g, "") ?? NaN);
}

// The builder: a new deck, its Leader chosen from the grid (the Set filter narrows the grid to ST-01).
async function newDeckWithLeader(page: Page, leader: string): Promise<void> {
  if (!(await page.isVisible("#decks"))) await page.click("#go-decks");
  await page.click("#deck-new");
  await page.selectOption("#builder-set", leader.slice(0, 2) + "-" + leader.slice(2, 4));
  await page.click(`#builder-grid .cell[data-number="${leader}"] [data-act="leader"]`);
  await expect(page.locator("#builder .leader-block .name")).not.toHaveText("No Leader yet");
}

test("the collection draws named stand-ins when no scans are installed", async ({ page }) => {
  const errors = watch(page);
  await page.route("**/cards/", (route) => route.fulfill({ json: [] }));
  await page.addInitScript(`
    const original = OffscreenCanvasRenderingContext2D.prototype.fillText;
    OffscreenCanvasRenderingContext2D.prototype.fillText = function (text, x, y, ...rest) {
      if (text === "Unknown card") throw new Error("missing catalog name");
      return original.call(this, text, x, y, ...rest);
    };
  `);
  await boot(page);
  await page.click("#go-collection");
  const first = page.locator("#collection-grid .cell img").first();
  await expect(first).toHaveAttribute("src", /^blob:/);
  await expect(first).toHaveAttribute("alt", /.+/);
  expect(errors).toEqual([]);
});

test("the collection shows every card, and filters and a search show the counts card_list gives", async ({ page }) => {
  const errors = watch(page);
  const [list] = (await engineAsk(base(), [{ op: "card_list" }])) as [{ cards: Listed[] }];
  const cards = list.cards;
  await boot(page);
  await page.click("#go-collection");
  await expect.poll(() => shown(page, "collection")).toBe(cards.length);
  expect(cards.length).toBeGreaterThanOrEqual(3004);
  const checks: { filter: string; expected: number; shown: number }[] = [];
  const expectShown = async (filter: string, expected: number) => {
    await expect.poll(() => shown(page, "collection"), { message: filter }).toBe(expected);
    checks.push({ filter, expected, shown: await shown(page, "collection") });
  };
  await page.click('#collection-head .seal[data-color="Red"]');
  await expectShown("colour Red", cards.filter((c) => c.colors.includes("Red")).length);
  await page.click('#collection-head .seal[data-color="Red"]');
  await page.selectOption("#collection-category", "event");
  await expectShown("category Event", cards.filter((c) => c.category === "event").length);
  await page.selectOption("#collection-category", "");
  await page.selectOption("#collection-cost", "5");
  await expectShown("cost 5", cards.filter((c) => c.cost === 5).length);
  await page.selectOption("#collection-cost", "");
  await page.selectOption("#collection-set", "OP-01");
  await expectShown("set OP-01", cards.filter((c) => c.set === "OP-01").length);
  await page.selectOption("#collection-set", "");
  const words = ["straw", "hat", "crew"];
  const hits = cards.filter((c) => {
    const hay = [c.name, c.number, c.types.join(" "), c.effect ?? ""].join("\n").toLowerCase();
    return words.every((w) => hay.includes(w));
  }).sort((a, b) => a.number.localeCompare(b.number));
  await page.fill("#collection-words", "Straw Hat Crew");
  await expectShown('words "Straw Hat Crew"', hits.length);
  // The card view reads the card clicked.
  await page.click(`#collection-grid .cell[data-number="${hits[1].number}"] .face`);
  await expect(page.locator("#collection-view .name")).toHaveText(hits[1].name);
  console.log("collection counts: " + JSON.stringify(checks));
  expect(errors, "console errors").toEqual([]);
});

test("scrolling the whole collection holds the display rate with a small DOM, and the table draws nothing", async ({ page }) => {
  test.setTimeout(5 * 60_000);
  const errors = watch(page);
  await boot(page);
  await page.click("#go-collection");
  const [list] = (await engineAsk(base(), [{ op: "card_list" }])) as [{ cards: Listed[] }];
  await expect.poll(() => shown(page, "collection")).toBe(list.cards.length);
  await page.waitForFunction("globalThis.grandline?.warmed === true", null, { timeout: 60_000 });
  await page.waitForTimeout(500);
  expect(await h(page, (x) => x.watchdog), "the table's slow timer while the collection is up").toBe(false);
  // Top to bottom, 48 points a frame (about 2,900 a second at 60 Hz), every animation-frame interval kept.
  const r = (await page.evaluate(`(async () => {
    const sc = document.querySelector("#collection-grid .grid-scroller");
    const hook = globalThis.grandline;
    const frames0 = hook.tableRenders;
    const intervals = [];
    let last = 0, maxNodes = 0, maxRows = 0;
    const t0 = performance.now();
    await new Promise((resolve) => {
      const step = (now) => {
        if (last) intervals.push(now - last);
        last = now;
        maxNodes = Math.max(maxNodes, document.getElementsByTagName("*").length);
        maxRows = Math.max(maxRows, sc.querySelectorAll(".grid-row:not([hidden])").length);
        if (sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 1) { resolve(); return; }
        sc.scrollTop += 48;
        requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
    return { intervals, maxNodes, maxRows, seconds: (performance.now() - t0) / 1000, scrollHeight: sc.scrollHeight, tableRenders: hook.tableRenders - frames0 };
  })()`)) as { intervals: number[]; maxNodes: number; maxRows: number; seconds: number; scrollHeight: number; tableRenders: number };
  const sorted = [...r.intervals].sort((a, b) => a - b);
  const pct = (p: number) => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
  const report = {
    frames: r.intervals.length, seconds: Number(r.seconds.toFixed(1)), scrollHeight: r.scrollHeight, pixelsPerFrame: 48,
    p50: Number(pct(0.5).toFixed(2)), p95: Number(pct(0.95).toFixed(2)), p99: Number(pct(0.99).toFixed(2)), max: Number(sorted[sorted.length - 1].toFixed(2)),
    over20ms: r.intervals.filter((x) => x > 20).length, over34ms: r.intervals.filter((x) => x > 34).length,
    maxNodes: r.maxNodes, maxRowsInDom: r.maxRows, tableRenders: r.tableRenders,
  };
  mkdirSync(join(APP, "test-results"), { recursive: true });
  writeFileSync(join(APP, "test-results", "scroll-report.json"), JSON.stringify(report, null, 1));
  console.log("scroll: " + JSON.stringify(report));
  expect(report.frames).toBeGreaterThan(500);
  expect(report.maxNodes, "DOM nodes while scrolling").toBeLessThan(1500);
  expect(report.maxRowsInDom, "grid rows in the DOM").toBeLessThanOrEqual(12);
  expect(report.p95, "95th percentile frame interval (ms)").toBeLessThan(20);
  expect(report.tableRenders, "table renders while the collection is up").toBe(0);
  expect(errors, "console errors").toEqual([]);
});

test("a legal deck built by clicks is saved, kept over a reload, picked on Play and played to the end against ST-02", async ({ page }) => {
  test.setTimeout(15 * 60_000);
  const errors = watch(page);
  await boot(page);
  await newDeckWithLeader(page, "ST01-001");
  const numbers = await page.locator("#builder-grid .grid-row:not([hidden]) .cell:not([hidden])").evaluateAll((els) => els.map((e) => e.getAttribute("data-number") ?? ""));
  let size = 0;
  for (const n of numbers) {
    for (let k = 0; k < 4 && size < 50; k++, size++) await page.click(`#builder-grid .cell[data-number="${n}"] [data-act="add"]`);
    if (size >= 50) break;
  }
  expect(size).toBe(50);
  await expect(page.locator("#builder-stamp")).toHaveClass(/legal/, { timeout: 20_000 });
  await expect(page.locator("#builder-size b")).toHaveText("50");
  await expect(page.locator("#builder-problems li")).toHaveCount(0);
  const name = `Legal by clicks ${Date.now() % 100000}`;
  await page.fill("#deck-name", name);
  await page.click("#deck-save");
  await expect(page.locator("#builder-note")).toHaveText("Saved");
  await boot(page);
  await page.click("#go-decks");
  const row = page.locator("#decks .deck-row", { hasText: name });
  await expect(row).toHaveCount(1);
  await expect(row.locator(".verdict-stamp")).toHaveClass(/legal/, { timeout: 20_000 });
  const key = (await row.getAttribute("data-deck")) ?? "";
  await page.keyboard.press("Escape");
  await page.click("#go-play");
  await page.click(`#pick-you .deck-row[data-deck="${key}"]`);
  await page.click('#pick-ai .deck-row[data-deck="preset:ST-02"]');
  await expect(page.locator("#start-game")).toBeEnabled({ timeout: 20_000 });
  await page.fill("#seed-input", "5");
  await page.selectOption("#first", "roll");
  await page.selectOption("#level", "fast");
  await page.click("#start-game");
  const rng = mulberry32(5 * 7919);
  let clicks = 0, idle = 0;
  for (;;) {
    if (errors.length > 0) throw new Error("console error: " + errors.join(" | ").slice(0, 2000));
    await page.waitForFunction("['deciding', 'over', 'closed', 'start'].includes(globalThis.grandline?.state ?? '')", null, { timeout: 60_000 });
    if ((await h(page, (x) => x.state)) !== "deciding") break;
    const offers = await h(page, (x) => x.offers());
    if (offers.length === 0) {
      if (++idle > 200) throw new Error("a decision with nothing offered on screen");
      await page.waitForTimeout(25);
      continue;
    }
    idle = 0;
    const o = offers[Math.floor(rng() * offers.length)];
    await page.mouse.click(o.x, o.y);
    if (++clicks > 6000) throw new Error("no end after 6000 clicks");
  }
  expect(await h(page, (x) => x.state), "the duel ended in game over").toBe("over");
  console.log(`duel with "${name}" against ST-02: game over after ${clicks} clicks`);
  // Back to Play, then the collection: the table draws nothing while another screen is up.
  await page.click("#back");
  await expect(page.locator("#start")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.click("#go-collection");
  expect(await h(page, (x) => x.watchdog), "the table's slow timer after leaving the duel").toBe(false);
  const f0 = await h(page, (x) => x.tableRenders);
  await page.locator("#collection-grid .grid-scroller").evaluate((e) => { e.scrollTop = 4000; });
  await page.waitForTimeout(1000);
  expect(await h(page, (x) => x.tableRenders) - f0, "table renders while the collection is up").toBe(0);
  expect(errors, "console errors").toEqual([]);
});

test("an illegal deck shows the engine's problems and cannot be started", async ({ page }) => {
  const errors = watch(page);
  const deck = { leader: "ST01-001", cards: [["ST01-002", 4]] };
  const [check] = (await engineAsk(base(), [{ op: "check_deck", deck }])) as [{ legal: boolean; problems: { message: string }[] }];
  expect(check.legal).toBe(false);
  await boot(page);
  await newDeckWithLeader(page, "ST01-001");
  for (let k = 0; k < 4; k++) await page.click('#builder-grid .cell[data-number="ST01-002"] [data-act="add"]');
  await expect(page.locator("#builder-stamp")).toHaveClass(/draft/, { timeout: 20_000 });
  await expect(page.locator("#builder-problems li")).toHaveText(check.problems.map((p) => p.message));
  const name = `Draft ${Date.now() % 100000}`;
  await page.fill("#deck-name", name);
  await page.click("#deck-save");
  await expect(page.locator("#builder-note")).toContainText("draft");
  await page.click("#builder .nameboard .back");
  const row = page.locator("#decks .deck-row", { hasText: name });
  await expect(row.locator(".verdict-stamp")).toHaveClass(/draft/, { timeout: 20_000 });
  const key = (await row.getAttribute("data-deck")) ?? "";
  await page.keyboard.press("Escape");
  await page.click("#go-play");
  await page.click(`#pick-you .deck-row[data-deck="${key}"]`);
  for (const p of check.problems) await expect(page.locator("#pick-problems")).toContainText(p.message);
  await expect(page.locator("#pick-problems")).toContainText("Your deck cannot be played.");
  await expect(page.locator("#start-game")).toBeDisabled();
  expect(errors, "console errors").toEqual([]);
});

test("delete asks first, then removes", async ({ page }) => {
  const errors = watch(page);
  await boot(page);
  await newDeckWithLeader(page, "ST02-001");
  const name = `Delete me ${Date.now() % 100000}`;
  await page.fill("#deck-name", name);
  await page.click("#deck-save");
  await expect(page.locator("#builder-note")).toContainText("Saved");
  await page.click("#builder .nameboard .back");
  const row = page.locator("#decks .deck-row", { hasText: name });
  await row.click();
  await page.click("#deck-delete");
  await expect(page.locator("#decks .nameboard .question")).toHaveText(`Delete "${name}"? This cannot be undone.`);
  await expect(row).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(page.locator("#decks .nameboard .question")).toHaveCount(0);
  await expect(page.locator("#decks")).toBeVisible();
  await page.click("#deck-delete");
  await page.click("#ask-no");
  await expect(row).toHaveCount(1);
  await page.click("#deck-delete");
  await page.click("#ask-yes");
  await expect(row).toHaveCount(0);
  await boot(page);
  await page.click("#go-decks");
  await expect(page.locator("#decks .deck-row", { hasText: name })).toHaveCount(0);
  expect(errors, "console errors").toEqual([]);
});

// ---- the review's ten (2026-11-26): each test fails on the code before its fix ---------------------------

const DECK_A = { id: "dA", name: "Alpha", leader: "ST01-001", cards: [["ST01-002", 4]], saved: "2026-11-01T00:00:00.000Z" };
const DECK_B = { id: "dB", name: "Bravo", leader: "ST02-001", cards: [["ST02-002", 4]], saved: "2026-11-02T00:00:00.000Z" };
const ST01_TEXT = ["1xST01-001", "4xST01-002", "4xST01-003", "4xST01-004", "4xST01-005", "4xST01-006", "4xST01-007", "4xST01-008", "4xST01-009",
  "4xST01-010", "2xST01-011", "2xST01-012", "2xST01-013", "2xST01-014", "2xST01-015", "2xST01-016", "2xST01-017"].join("\n");

// The saved decks as the page's transport sees them: GET answers what the test says, PUT is recorded.
async function fakeDecks(page: Page, get: { status: number; body: string }, put: (body: string, n: number) => Promise<number>): Promise<string[]> {
  const bodies: string[] = [];
  await page.route("**/decks", async (route) => {
    if (route.request().method() === "PUT") {
      const body = route.request().postData() ?? "";
      bodies.push(body);
      await route.fulfill({ status: await put(body, bodies.length) });
    } else await route.fulfill({ status: get.status, contentType: "application/json", body: get.body });
  });
  return bodies;
}

async function importDeck(page: Page, text: string): Promise<void> {
  await page.click("#deck-import");
  await page.fill("#deck-text", text);
  await page.click("#deck-import-use");
}

test("1. a saved decks file that cannot be read is never written over", async ({ page }) => {
  const errors = watch(page);
  const puts = await fakeDecks(page, { status: 200, body: "{not json" }, async () => 204);
  await boot(page);
  await page.click("#go-decks");
  await expect(page.locator("#decks .store-problem")).toContainText("Nothing is saved");
  await newDeckWithLeader(page, "ST01-001");
  await page.click('#builder-grid .cell[data-number="ST01-002"] [data-act="add"]');
  await page.click("#deck-save");
  await expect(page.locator("#builder-note")).toContainText("Not saved");
  expect(puts, "writes after a failed read").toEqual([]);
  expect(errors.filter((e) => !/Failed to load resource/.test(e))).toEqual([]);
});

test("1. entries the store cannot read stay in the file, in their places", async ({ page }) => {
  const errors = watch(page);
  const junk = { note: "not a deck", cards: 3 };
  const puts = await fakeDecks(page, { status: 200, body: JSON.stringify([DECK_A, junk, DECK_B]) }, async () => 204);
  await boot(page);
  await page.click("#go-decks");
  await expect(page.locator("#decks .store-kept")).toContainText("1 entry");
  await page.click('#decks .deck-row:has-text("Alpha")');
  await page.click("#deck-rename");
  await page.fill("#decks .nameboard .ask input", "Alpha two");
  await page.click("#ask-yes");
  await expect(page.locator('#decks .deck-row:has-text("Alpha two")')).toHaveCount(1);
  const written = JSON.parse(puts[puts.length - 1]) as { name?: string }[];
  expect(written.length).toBe(3);
  expect(written[0].name).toBe("Alpha two");
  expect(written[1]).toEqual(junk);
  expect(written[2]).toEqual(DECK_B);
  expect(errors).toEqual([]);
});

test("2. writes reach the transport one at a time and in order; a failed write changes nothing", async ({ page }) => {
  const errors = watch(page);
  let inFlight = 0, most = 0, fail = false;
  const puts = await fakeDecks(page, { status: 200, body: JSON.stringify([DECK_A]) }, async (_b, n) => {
    inFlight++;
    most = Math.max(most, inFlight);
    await new Promise((r) => setTimeout(r, n === 1 ? 800 : 50));
    inFlight--;
    return fail ? 500 : 204;
  });
  await boot(page);
  await page.click("#go-decks");
  await page.click('#decks .deck-row:has-text("Alpha")');
  await page.click("#deck-duplicate");
  await page.click("#deck-duplicate");
  await expect.poll(() => puts.length).toBe(2);
  await expect(page.locator("#decks .deck-row")).toHaveCount(3);
  expect(most, "writes in flight at once").toBe(1);
  expect((JSON.parse(puts[1]) as unknown[]).length, "the last write holds both copies").toBe(3);
  fail = true;
  await page.click('#decks .deck-row:has-text("Alpha") >> nth=0');
  await page.click("#deck-delete");
  await page.click("#ask-yes");
  await expect(page.locator("#decks-note")).toContainText("Not deleted");
  await expect(page.locator("#decks .deck-row")).toHaveCount(3);
  await page.click("#deck-rename");
  await page.fill("#decks .nameboard .ask input", "Renamed but failed");
  await page.click("#ask-yes");
  await expect(page.locator("#decks-note")).toContainText("Not renamed");
  await expect(page.locator('#decks .deck-row:has-text("Renamed but failed")')).toHaveCount(0);
  expect(errors.filter((e) => !/Failed to load resource|500/.test(e))).toEqual([]);
});

test("3. a save that ends after the deck changed leaves it marked not saved", async ({ page }) => {
  const errors = watch(page);
  const puts = await fakeDecks(page, { status: 200, body: "[]" }, async () => {
    await new Promise((r) => setTimeout(r, 1000));
    return 204;
  });
  await boot(page);
  await newDeckWithLeader(page, "ST01-001");
  await page.click('#builder-grid .cell[data-number="ST01-002"] [data-act="add"]');
  await page.click("#deck-save");
  await page.click('#builder-grid .cell[data-number="ST01-003"] [data-act="add"]');
  await expect.poll(() => puts.length).toBe(1);
  await expect(page.locator("#builder-note")).toContainText("changed since");
  await page.click("#builder .nameboard .back");
  await expect(page.locator("#builder .nameboard .question")).toHaveText("Leave without saving your changes?");
  expect(errors).toEqual([]);
});

test("4. Play shows no verdict on a deck's old contents and holds Start while the new ones are checked", async ({ page }) => {
  const errors = watch(page);
  const tap = await tapEngine(page);
  await boot(page);
  await newDeckWithLeader(page, "ST01-001");
  await importDeck(page, ST01_TEXT);
  await page.fill("#deck-name", "Checked twice");
  await expect(page.locator("#builder-stamp")).toHaveClass(/legal/);
  await page.click("#deck-save");
  await page.click("#builder .nameboard .back");
  const key = (await page.locator('#decks .deck-row:has-text("Checked twice")').getAttribute("data-deck")) ?? "";
  await page.keyboard.press("Escape");
  await page.click("#go-play");
  await page.click(`#pick-you .deck-row[data-deck="${key}"]`);
  await expect(page.locator("#start-game")).toBeEnabled();
  // One card out, with the engine slow to answer about the new contents.
  tap.hold("check", (op) => op === "check_deck");
  await page.keyboard.press("Escape");
  await page.click("#go-decks");
  await page.click(`#decks .deck-row[data-deck="${key}"]`);
  await page.click("#deck-open");
  await page.click('#builder .rows li.row[data-number="ST01-002"] [data-act="remove"]');
  await page.click("#deck-save");
  await page.click("#builder .nameboard .back");
  await page.keyboard.press("Escape");
  await page.click("#go-play");
  await expect(page.locator(`#pick-you .deck-row[data-deck="${key}"] .verdict-stamp`)).toHaveClass(/pending/);
  await expect(page.locator("#start-game")).toBeDisabled();
  tap.release("check");
  await expect(page.locator(`#pick-you .deck-row[data-deck="${key}"] .verdict-stamp`)).toHaveClass(/draft/);
  await expect(page.locator("#pick-problems")).toContainText("The deck has 49 cards.");
  await expect(page.locator("#start-game")).toBeDisabled();
  expect(errors).toEqual([]);
});

test("5 and 6. imported Leader lines reach the engine as written; minus works above the copy limit", async ({ page }) => {
  const errors = watch(page);
  await boot(page);
  await newDeckWithLeader(page, "ST01-001");
  await importDeck(page, "1xST01-001\n1xST02-001\n4xST01-002");
  await expect(page.locator("#builder .leader-block .name")).toHaveText("Monkey.D.Luffy");
  await expect(page.locator('#builder .rows li.row[data-number="ST02-001"]')).toHaveCount(1);
  await expect(page.locator('#builder-problems li[data-code="category"]')).toHaveCount(1);
  await page.click("#builder .pane .pane-head button");
  await importDeck(page, "2xST01-001\n4xST01-002");
  await expect(page.locator("#builder .leader-block .name")).toHaveText("No Leader yet");
  await expect(page.locator('#builder-problems li[data-code="leader"]')).toHaveCount(1);
  await expect(page.locator('#builder-problems li[data-code="category"]')).toHaveCount(1);
  await page.click("#builder .pane .pane-head button");
  await importDeck(page, "1xST01-001\n6xST01-002");
  await expect(page.locator('#builder-problems li[data-code="copies"]')).toHaveCount(1);
  await page.click('#builder .rows li.row[data-number="ST01-002"] [data-act="remove"]');
  await expect(page.locator('#builder .rows li.row[data-number="ST01-002"] .count')).toHaveText("\u00d75");
  await page.click('#builder .rows li.row[data-number="ST01-002"] [data-act="remove"]');
  await expect(page.locator('#builder .rows li.row[data-number="ST01-002"] .count')).toHaveText("\u00d74");
  await expect(page.locator('#builder-problems li[data-code="copies"]')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("7. a deck builder opened before the card list arrives fills when it comes", async ({ page }) => {
  const errors = watch(page);
  const tap = await tapEngine(page);
  tap.hold("list", (op) => op === "card_list");
  await page.goto("/?speed=0.08&level=fast");
  await expect.poll(() => tap.held("list"), { timeout: 90_000 }).toBe(1);
  await page.click("#go-decks");
  await page.click("#deck-new");
  await expect(page.locator("#builder")).toBeVisible();
  tap.release("list");
  const [list] = (await engineAsk(base(), [{ op: "card_list" }])) as [{ cards: Listed[] }];
  await expect.poll(() => shown(page, "builder"), { timeout: 30_000 }).toBe(list.cards.filter(c => c.category === "leader").length);
  await expect(page.locator('#builder-grid .grid-row:not([hidden]) .cell[data-number="EB01-001"]')).toHaveCount(1);
  expect(errors).toEqual([]);
});

test("8. a duel left while the engine is still answering touches nothing afterwards", async ({ page }) => {
  const errors = watch(page);
  const tap = await tapEngine(page);
  await boot(page);
  await page.click("#go-play");
  await expect(page.locator("#start-game")).toBeEnabled({ timeout: 20_000 });
  await page.fill("#seed-input", "3");
  await page.selectOption("#first", "me");
  // The view the duel asks for right after its first events is held; so is the end of the game.
  tap.hold("view", (op, prev) => op === "view" && prev === "events");
  tap.hold("end", (op) => op === "end");
  await page.click("#start-game");
  await expect.poll(() => tap.held("view"), { timeout: 30_000 }).toBe(1);
  await page.click("#leave");
  tap.release("view");
  await page.waitForTimeout(800);
  expect(await h(page, (x) => x.state), "state after leaving, the end still pending").not.toBe("animating");
  const states = await page.evaluate("globalThis.grandline.stateLog.filter((e) => e.t > globalThis.grandline.leftAt).map((e) => e.s)");
  expect(states, "states set by the duel after Leave game").toEqual([]);
  tap.release("end");
  await expect(page.locator("#start")).toBeVisible();
  expect(await h(page, (x) => x.state)).toBe("start");
  expect(errors).toEqual([]);
});
