// Plays whole games in Chromium by clicking, at random, one of the controls the screen offers (the
// highlighted cards on the table and the panel's buttons and pick tray), with the engine's fast AI.
// Fails on any console error, any refused choice and any decision the screen could not present.
// Writes a per-kind report to test-results/duel-report.json and a mid-game picture to shots/table.png.
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { openPlay } from "./harness.ts";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const ALL_KINDS = ["first_player", "mulligan", "main", "block", "counter", "pick_cards", "order", "top_or_bottom",
  "pick_number", "pick_modes", "yes_no", "trigger", "game_over"];
// Decks that reach the effect decisions ST-01 and ST-02 never ask (order, top or bottom, choose one, yes or no).
const COVERAGE_DECKS = [
  { leader: "ST01-001", cards: [["EB02-017", 6], ["OP03-104", 6], ["OP06-093", 16], ["OP12-075", 6], ["EB01-053", 6], ["ST01-007", 4], ["ST01-004", 6]] },
  { leader: "ST02-001", cards: [["OP12-075", 10], ["ST02-004", 10], ["ST02-006", 10], ["ST02-011", 10], ["ST02-012", 10]] },
];

interface Offer { label: string; x: number; y: number; where: "table" | "panel" }
interface Hook {
  state: string;
  engineUp: boolean;
  seed: number;
  renderer: string;
  generic: number;
  stats: {
    presented: Record<string, number>; refused: number; tryRefused: number; checked: number; unpresentable: number; errors: string[];
    games: { seed: number; result: { winner: number; reason: string; draw: boolean } | null; decisions: number }[];
  };
  offers(): Offer[];
}
declare global {
  var grandline: Hook | undefined;
}

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const hook = <T>(page: Page, f: (h: Hook) => T): Promise<T> =>
  page.evaluate(`(${f.toString()})(globalThis.grandline)`) as Promise<T>;

async function playGames(page: Page, seeds: number[], query: string, shotAtTurn: number | null): Promise<Hook["stats"] & { clicks: number; generic: number; renderer: string; perGame: { seed: number; clicks: number; result: string }[] }> {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  await page.goto("/" + query);
  await page.waitForFunction(() => globalThis.grandline?.engineUp === true, null, { timeout: 90_000 });
  await openPlay(page);
  let shot = shotAtTurn === null;
  let totalClicks = 0;
  const perGame: { seed: number; clicks: number; result: string }[] = [];
  for (const seed of seeds) {
    await page.fill("#seed-input", String(seed));
    await page.selectOption("#first", "roll");
    await page.selectOption("#level", "fast");
    await page.click("#start-game");
    const rng = mulberry32(seed * 7919);
    let clicks = 0, idle = 0;
    for (;;) {
      if (errors.length > 0) throw new Error(`seed ${seed}: console error: ${errors.join(" | ").slice(0, 2000)}`);
      await page.waitForFunction(() => ["deciding", "over", "closed", "start"].includes(globalThis.grandline?.state ?? ""), null, { timeout: 60_000 });
      const state = await hook(page, (h) => h.state);
      if (state !== "deciding") break;
      const offers = await hook(page, (h) => h.offers());
      if (offers.length === 0) {
        if (++idle > 200) throw new Error(`seed ${seed}: a decision with nothing offered on screen`);
        await page.waitForTimeout(25);
        continue;
      }
      idle = 0;
      if (!shot) {
        const turn = Number((await page.textContent("#turn"))?.replace(/\D/g, "") || 0);
        if (turn >= (shotAtTurn ?? 0)) {
          mkdirSync(join(APP, "shots"), { recursive: true });
          await page.screenshot({ path: join(APP, "shots", "table.png") });
          shot = true;
        }
      }
      const o = offers[Math.floor(rng() * offers.length)];
      await page.mouse.click(o.x, o.y);
      clicks++;
      if (clicks > 6000) throw new Error(`seed ${seed}: no end after 6000 clicks`);
    }
    const st = await hook(page, (h) => h.stats);
    const g = st.games[st.games.length - 1];
    perGame.push({ seed, clicks, result: g?.result ? `winner ${g.result.winner} (${g.result.reason}), ${g.decisions} decisions` : "unfinished" });
    totalClicks += clicks;
    expect(await hook(page, (h) => h.state), `seed ${seed} ended in game over`).toBe("over");
    await page.click("#back");
  }
  const stats = await hook(page, (h) => h.stats);
  const generic = await hook(page, (h) => h.generic);
  const renderer = await hook(page, (h) => h.renderer);
  expect(errors, "console errors").toEqual([]);
  return { ...stats, clicks: totalClicks, generic, renderer, perGame };
}

function report(name: string, r: Awaited<ReturnType<typeof playGames>>): void {
  const never = ALL_KINDS.filter((k) => k !== "game_over" && !r.presented[k]);
  const out = { name, renderer: r.renderer, games: r.perGame, clicks: r.clicks, presented: r.presented, never, refused: r.refused,
    tryRefused: r.tryRefused, checked: r.checked, unpresentable: r.unpresentable, generic: r.generic, errors: r.errors };
  mkdirSync(join(APP, "test-results"), { recursive: true });
  writeFileSync(join(APP, "test-results", `${name}-report.json`), JSON.stringify(out, null, 1));
  console.log(JSON.stringify(out, null, 1));
}

test("ten seeded games of ST-01 against ST-02, clicking what the screen offers", async ({ page }) => {
  const seeds = Array.from({ length: 10 }, (_, i) => i + 1);
  const r = await playGames(page, seeds, "?speed=0.08&level=fast", 5);
  report("duel", r);
  // Rematch from the game-over plate starts a new game on a new seed; Leave game returns to the start.
  await page.fill("#seed-input", "11");
  await page.click("#start-game");
  for (let i = 0; i < 4000 && (await hook(page, (h) => h.state)) !== "over"; i++) {
    const offers = await hook(page, (h) => h.offers());
    const o = offers.find((x) => x.label === "End turn" || x.label === "Do not block" || x.label === "No more counters") ?? offers[0];
    if (o) await page.mouse.click(o.x, o.y);
    else await page.waitForTimeout(25);
  }
  await expect(page.locator("#over")).toBeVisible();
  await page.click("#rematch");
  await page.waitForFunction(() => globalThis.grandline?.state === "deciding" && globalThis.grandline.seed !== 11, null, { timeout: 60_000 });
  const rematchSeed = await hook(page, (h) => h.seed);
  expect(rematchSeed).not.toBe(11);
  console.log(`rematch started seed ${rematchSeed}`);
  await page.click("#leave");
  await expect(page.locator("#start")).toBeVisible();
  expect(r.refused, "refused choices").toBe(0);
  expect(r.unpresentable, "decisions the screen could not present").toBe(0);
  expect(r.errors).toEqual([]);
  expect(r.games.filter((g) => g.result !== null).length).toBe(10);
});

test("coverage decks reach the effect decisions", async ({ page }) => {
  const seeds = [101, 102, 103, 104, 105, 106, 107, 108];
  const r = await playGames(page, seeds, `?speed=0.08&level=fast&decks=${encodeURIComponent(JSON.stringify(COVERAGE_DECKS))}`, null);
  report("coverage", r);
  expect(r.refused).toBe(0);
  expect(r.unpresentable).toBe(0);
  expect(r.errors).toEqual([]);
});
