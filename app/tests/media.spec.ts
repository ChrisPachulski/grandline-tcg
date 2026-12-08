// README media (not part of the regular run): GL_MEDIA=1 npx playwright test media, after npm run build, with the
// card data fetched and the card pictures left out (GRANDLINE_CARDS naming an empty folder), so every face is the
// client's own stand-in and no official card art reaches a clip. Videos and stills go to ../docs/media/raw/ (not
// tracked); tools/make_media.sh turns them into the clips and stills the README shows. No card's printed text is
// on screen: no card is hovered, the collection reads a card with none, and the duels play DECKS (saved to the
// bridge's decks file first, then picked on Play), Characters with no printed text under the two Leaders whose only
// effect is a power bonus that never puts a line in the log (each duel's log is written beside its video to check).
import { expect, test, type Browser, type Page } from "@playwright/test";
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { openPlay } from "./harness.ts";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const RAW = join(APP, "..", "docs", "media", "raw");
const SIZE = { width: 1440, height: 900 };
const DECKS = [
  { leader: "OP01-001", cards: [["EB01-005", 4], ["EB05-003", 4], ["OP01-010", 4], ["OP01-012", 4], ["ST01-009", 4], ["ST21-005", 4],
    ["OP01-023", 4], ["OP03-007", 4], ["OP05-012", 4], ["OP01-018", 4], ["OP02-003", 4], ["EB02-001", 4], ["EB03-002", 2]] },
  { leader: "ST09-001", cards: [["OP03-101", 4], ["ST07-002", 4], ["OP03-103", 4], ["OP12-111", 4], ["ST07-006", 4], ["ST09-006", 4],
    ["OP03-111", 4], ["OP05-110", 4], ["OP06-105", 4], ["EB05-058", 4], ["OP03-106", 4], ["OP04-114", 4], ["OP05-108", 2]] },
];
const SAVED = DECKS.map((d, i) => ({ id: ["red", "yellow"][i], name: ["Red Characters", "Yellow Characters"][i], ...d,
  saved: "2026-12-07T00:00:00.000Z" }));
interface Offer { label: string; x: number; y: number; where: "table" | "panel" }
type HookLike = { state: string; engineUp: boolean; offers(): Offer[] };
const hook = <T>(page: Page, f: (h: HookLike) => T): Promise<T> =>
  page.evaluate(`(${f.toString()})(globalThis.grandline)`) as Promise<T>;
const settle = (page: Page) => page.waitForFunction(() => {
  const h = (globalThis as { grandline?: HookLike }).grandline;
  return ["deciding", "over", "closed", "start"].includes(h?.state ?? "");
}, null, { timeout: 60_000 });
const still = (page: Page, name: string) => page.screenshot({ path: join(RAW, `${name}.png`) });
const turnOf = async (page: Page) => Number((await page.textContent("#turn"))?.replace(/\D/g, "") || 0);

test.skip(!process.env.GL_MEDIA, "README media only on demand");
test.beforeAll(() => mkdirSync(RAW, { recursive: true }));

// A page whose video is kept as <name>.webm in RAW once the page closes; <name>.start holds the second the scene
// calls mark() at (the engine's start-up before it is cut), <name>.log the duel's log.
async function recorded(browser: Browser, name: string, run: (page: Page, mark: () => void) => Promise<void>): Promise<void> {
  const dir = mkdtempSync(join(tmpdir(), "gl-media-"));
  const context = await browser.newContext({ viewport: SIZE, recordVideo: { dir, size: SIZE } });
  try {
    const page = await context.newPage();
    const t0 = Date.now();
    await run(page, () => writeFileSync(join(RAW, `${name}.start`), ((Date.now() - t0) / 1000).toFixed(2)));
    const log = await page.locator("#log li").allTextContents();
    if (log.length) writeFileSync(join(RAW, `${name}.log`), log.join("\n"));
    const video = page.video();
    await context.close();
    if (video) renameSync(await video.path(), join(RAW, `${name}.webm`));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// Plays your seat as a person might: a card while it can, then attacks, then End turn; passes on blocks and
// counters. Stops after turn `until` or at game over; calls `at` on each of your Main Phases with the turn.
async function play(page: Page, until: number, at: (turn: number) => Promise<void> = async () => {}): Promise<void> {
  const seen = new Set<number>();
  for (let i = 0; i < 4000; i++) {
    await settle(page);
    if ((await hook(page, (x) => x.state)) !== "deciding") return;
    const offers = await hook(page, (x) => x.offers());
    if (offers.length === 0) { await page.waitForTimeout(30); continue; }
    const turn = await turnOf(page);
    if (turn > until) return;
    const heading = (await page.textContent("#heading")) ?? "";
    const by = (p: (o: Offer) => boolean) => offers.find(p);
    if (heading === "Your Main Phase") {
      if (!seen.has(turn)) { seen.add(turn); await page.mouse.move(5, 5); await at(turn); }
      const card = by((o) => o.where === "table" && o.label.startsWith("play_card"));
      if (card) { await page.mouse.click(card.x, card.y); await page.mouse.move(5, 5); continue; }
      const attack = by((o) => o.where === "table" && o.label.split(" ")[0].split("/").includes("attack"));
      if (attack) {
        await page.mouse.click(attack.x, attack.y);
        await page.waitForTimeout(150);
        const menu = (await hook(page, (x) => x.offers())).find((o) => o.label === "Attack");
        if (menu) { await page.mouse.click(menu.x, menu.y); await page.waitForTimeout(150); }
        const target = (await hook(page, (x) => x.offers())).filter((o) => o.where === "table")[0];
        if (target) { await page.mouse.click(target.x, target.y); await page.mouse.move(5, 5); continue; }
      }
      const end = by((o) => o.label === "End turn");
      if (end) { await page.mouse.click(end.x, end.y); continue; }
    }
    const pass = by((o) => ["Do not block", "No more counters", "Keep hand", "Go first"].includes(o.label));
    const o = pass ?? offers.find((x) => x.where === "panel" && !x.label.startsWith("Cancel")) ?? offers[0];
    await page.mouse.click(o.x, o.y);
    await page.mouse.move(5, 5);
  }
}

async function boot(page: Page, speed: number, decks = false): Promise<void> {
  if (decks) expect((await page.request.put("/decks", { data: JSON.stringify(SAVED) })).ok()).toBe(true);
  await page.goto(`/?speed=${speed}&level=fast`);
  await page.waitForFunction(() => (globalThis as { grandline?: HookLike }).grandline?.engineUp === true, null, { timeout: 90_000 });
}

async function startDuel(page: Page, seed: number): Promise<void> {
  await openPlay(page);
  await page.click('#pick-you .deck-row[data-deck="saved:red"]');
  await page.click('#pick-ai .deck-row[data-deck="saved:yellow"]');
  await page.waitForSelector("#start-game:not([disabled])", { timeout: 60_000 });
  await page.fill("#seed-input", String(seed));
  await page.selectOption("#first", "me");
  await page.selectOption("#level", "fast");
  await page.waitForTimeout(600);
  await page.click("#start-game");
}

test("hero: the front screen, Play, and the first turns of a duel", async ({ browser }) => {
  test.setTimeout(10 * 60_000);
  await recorded(browser, "hero", async (page, mark) => {
    await boot(page, 0.8, true);
    await page.waitForTimeout(700);
    mark();
    await page.waitForTimeout(1500);
    await page.click("#go-play");
    await page.waitForTimeout(900);
    await startDuel(page, 7);
    await play(page, 5, async (turn) => {
      if (turn === 5) { await page.waitForTimeout(400); await still(page, "table"); }
    });
    await page.waitForTimeout(800);
  });
});

test("a duel to the result poster", async ({ browser }) => {
  test.setTimeout(15 * 60_000);
  await recorded(browser, "result", async (page, mark) => {
    await boot(page, 0.1, true);
    mark();
    await startDuel(page, 3);
    await play(page, 99);
    await page.mouse.move(5, 5);
    await page.waitForTimeout(2500);
  });
});

test("the collection, read on a card with no printed text", async ({ browser }) => {
  test.setTimeout(5 * 60_000);
  const page = await browser.newPage({ viewport: SIZE });
  await boot(page, 1);
  await page.click("#go-collection");
  await page.click('#collection-grid .cell[data-number="EB01-005"] [data-act="open"]');
  await page.mouse.move(5, 5);
  await page.waitForTimeout(1500);
  await still(page, "collection");
  await page.close();
});

test("a deck built until the engine calls it legal", async ({ browser }) => {
  test.setTimeout(10 * 60_000);
  await recorded(browser, "decks", async (page, mark) => {
    await boot(page, 1);
    await page.waitForTimeout(700);
    mark();
    await page.waitForTimeout(800);
    await page.click("#go-decks");
    await page.waitForTimeout(600);
    await page.click("#deck-new");
    await page.selectOption("#builder-set", "ST-01");
    await page.waitForTimeout(400);
    await page.click('#builder-grid .cell[data-number="ST01-001"] [data-act="leader"]');
    await page.waitForTimeout(500);
    const numbers = await page.locator("#builder-grid .grid-row:not([hidden]) .cell:not([hidden])")
      .evaluateAll((els) => els.map((e) => e.getAttribute("data-number") ?? ""));
    let size = 0;
    for (const n of numbers) {
      for (let k = 0; k < 4 && size < 50; k++, size++) {
        await page.click(`#builder-grid .cell[data-number="${n}"] [data-act="add"]`);
        await page.waitForTimeout(60);
      }
      if (size >= 50) break;
    }
    await expect(page.locator("#builder-stamp")).toHaveClass(/legal/, { timeout: 20_000 });
    await page.mouse.move(5, 5);
    await page.waitForTimeout(1500);
  });
});

test("the front screen before any card data is fetched", async ({ browser }) => {
  test.setTimeout(3 * 60_000);
  const empty = mkdtempSync(join(tmpdir(), "gl-nodata-"));
  const port = 1433;
  const bridge = spawn(process.execPath, [join(APP, "bridge", "bridge.ts"), "--port", String(port)],
    { env: { ...process.env, GRANDLINE_DATA: empty }, stdio: "ignore" });
  try {
    const page = await browser.newPage({ viewport: SIZE });
    await expect.poll(async () => (await page.request.get(`http://127.0.0.1:${port}/settings`).catch(() => null))?.ok() ?? false,
      { timeout: 30_000 }).toBe(true);
    await page.goto(`http://127.0.0.1:${port}/`);
    await page.waitForSelector("body[data-card-data='missing']", { timeout: 60_000 });
    await page.waitForTimeout(800);
    await still(page, "fetch-first");
    await page.close();
  } finally {
    bridge.kill("SIGTERM");
    rmSync(empty, { recursive: true, force: true });
  }
});
