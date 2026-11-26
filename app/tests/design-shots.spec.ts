// Design proof screenshots (not part of the regular run): GL_SHOTS=1 npx playwright test design-shots.
// At each shipped window size: the start screen, the mulligan, the table at rest on your turn, an attack
// being aimed (targets in brackets), a card inspected, and the game-over poster, into shots/design/.
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "shots", "design");
const SIZES = [[1440, 900], [1728, 1117], [2560, 1440]] as const;
interface Offer { label: string; x: number; y: number; where: "table" | "panel" }
type R = { x: number; y: number; w: number; h: number };
type AuditCard = R & { key: string; area: string; side: string; clickable: boolean };
type Audit = { G: Record<string, number>; cards: AuditCard[]; tags: (R & { key: string })[]; notice: R | null; column: R | null };
type HookLike = { state: string; engineUp: boolean; offers(): Offer[]; audit(): Audit; noticeFit(): { over: number; heading: string } };
const PILES = new Set(["trash", "life", "cost_area", "hand", "deck", "don_deck", "resolving"]);
const meet = (a: R, b: R, pad = 1) => a.x + a.w - pad > b.x && b.x + b.w - pad > a.x && a.y + a.h - pad > b.y && b.y + b.h - pad > a.y;
// The composition's checks: nothing under the notice or the column, no two zones' cards overlapping, card sizes.
function check(label: string, a: Audit) {
  const out: string[] = [];
  for (const c of a.cards) {
    if (a.notice && meet(c, a.notice)) out.push(`${c.key} (${c.area}${c.clickable ? ", clickable" : ""}) under the notice`);
    if (a.column && meet(c, a.column)) out.push(`${c.key} (${c.area}) under the column`);
  }
  for (let i = 0; i < a.cards.length; i++) for (let j = i + 1; j < a.cards.length; j++) {
    const p = a.cards[i], q = a.cards[j];
    if (p.area === q.area && PILES.has(p.area) && p.side === q.side) continue;
    if (meet(p, q)) out.push(`${p.key} (${p.area}) overlaps ${q.key} (${q.area})`);
  }
  // Nothing cut at the window's edges; tags never overlap; the tags nearest the top edge (theirs) clear it by
  // as much as the tags nearest the foot (yours) clear the foot.
  for (const c of a.cards) if (c.y < -0.5 || c.y + c.h > a.G.H + 0.5 || c.x < -0.5) out.push(`${c.key} (${c.area}) cut at the window's edge`);
  for (const t of a.tags) if (t.y < 0 || t.y + t.h > a.G.H || t.x < 0) out.push(`tag ${t.key} cut at the window's edge`);
  for (let i = 0; i < a.tags.length; i++) for (let j = i + 1; j < a.tags.length; j++) {
    if (meet(a.tags[i], a.tags[j])) out.push(`tag ${a.tags[i].key} overlaps tag ${a.tags[j].key}`);
  }
  const tagTop = a.tags.length ? Math.round(Math.min(...a.tags.map((t) => t.y))) : null;
  const tagFoot = a.tags.length ? Math.round(Math.min(...a.tags.map((t) => a.G.H - t.y - t.h))) : null;
  if (tagTop !== null && tagFoot !== null && Math.abs(tagTop - tagFoot) > 4) out.push(`edge tags uneven: top ${tagTop}, foot ${tagFoot}`);
  const chars = a.cards.filter((c) => c.area === "character_area" || c.area === "leader_area").map((c) => Math.min(c.w, c.h));
  const hand = a.cards.filter((c) => c.area === "hand" && c.side === "you");
  const handVisible = hand.length ? Math.round(Math.min(...hand.map((c) => Math.min(a.G.H, c.y + c.h) - c.y))) : null;
  return { label, problems: out, cardWidth: chars.length ? Math.min(...chars) : null, handVisible, tagTop, tagFoot, notice: a.notice, column: a.column, G: a.G, tags: a.tags };
}
const hook = <T>(page: Page, f: (h: HookLike) => T): Promise<T> =>
  page.evaluate(`(${f.toString()})(globalThis.grandline)`) as Promise<T>;
const settle = (page: Page) => page.waitForFunction(() => {
  const h = (globalThis as { grandline?: HookLike }).grandline;
  return ["deciding", "over", "closed", "start"].includes(h?.state ?? "");
}, null, { timeout: 60_000 });

test.skip(!process.env.GL_SHOTS, "design screenshots only on demand");

for (const [w, h] of SIZES) {
  test(`design shots ${w}x${h}`, async ({ browser }) => {
    test.setTimeout(10 * 60_000);
    mkdirSync(OUT, { recursive: true });
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    const errors: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    const shot = (name: string) => page.screenshot({ path: join(OUT, `${name}-${w}x${h}.png`) });
    const audits: ReturnType<typeof check>[] = [];
    const audit = async (label: string) => audits.push(check(label, await hook(page, (x) => x.audit())));
    await page.goto("/?speed=0.25&level=fast");
    await page.waitForFunction(() => (globalThis as { grandline?: HookLike }).grandline?.engineUp === true, null, { timeout: 90_000 });
    await page.waitForTimeout(400);
    await shot("start");
    await page.fill("#seed-input", "7");
    await page.selectOption("#first", "me");
    await page.selectOption("#level", "fast");
    await page.click("#start-game");
    await settle(page);
    await page.waitForTimeout(500);
    await shot("mulligan");
    await audit("mulligan");
    let rested = false, aimed = false, inspected = false, blocked = false;
    let worst = { over: 0, heading: "" }, decisions = 0;
    for (let i = 0; i < 3000; i++) {
      await settle(page);
      const state = await hook(page, (x) => x.state);
      if (state !== "deciding") break;
      const offers = await hook(page, (x) => x.offers());
      if (offers.length === 0) { await page.waitForTimeout(30); continue; }
      const heading = (await page.textContent("#heading")) ?? "";
      const fit = await hook(page, (x) => x.noticeFit());
      if (fit.over > worst.over) worst = fit;
      decisions++;
      const turn = Number((await page.textContent("#turn"))?.replace(/\D/g, "") || 0);
      const by = (p: (o: Offer) => boolean) => offers.find(p);
      if (/block\?$/.test(heading) && !blocked && turn >= 2) {
        await page.mouse.move(5, 5);
        await page.waitForTimeout(400);
        await shot("block");
        await audit("block");
        blocked = true;
      }
      if (heading === "Your Main Phase") {
        if (!rested && turn >= 5) {
          await page.mouse.move(5, 5);
          await page.waitForTimeout(500);
          await shot("table");
          await audit("table");
          rested = true;
          // A hand card under the pointer: it rises, the card view opens in the column, the notice stays clear.
          const handCard = by((o) => o.where === "table" && o.label.startsWith("play_card"));
          if (handCard) {
            await page.mouse.move(handCard.x, handCard.y);
            await page.waitForTimeout(500);
            await shot("inspect");
            await audit("hover-hand");
            inspected = true;
            await page.mouse.move(5, 5);
          }
        }
        const play = by((o) => o.where === "table" && o.label.startsWith("play_card"));
        const attack = by((o) => o.where === "table" && o.label.split(" ")[0].split("/").includes("attack"));
        if (play && turn < 7) { await page.mouse.click(play.x, play.y); continue; }
        if (attack) {
          await page.mouse.click(attack.x, attack.y);
          await page.waitForTimeout(200);
          const menuAttack = (await hook(page, (x) => x.offers())).find((o) => o.label === "Attack");
          if (menuAttack) { await page.mouse.click(menuAttack.x, menuAttack.y); await page.waitForTimeout(200); }
          const targets = (await hook(page, (x) => x.offers())).filter((o) => o.where === "table");
          if (!aimed && turn >= 5 && targets.length > 0) {
            // The choice asked (targets in brackets) with the card view open on the target under the pointer.
            await page.mouse.move(targets[0].x, targets[0].y);
            await page.waitForTimeout(500);
            await shot("attack");
            await audit("attack");
            aimed = true;
          }
          const t = (await hook(page, (x) => x.offers())).filter((o) => o.where === "table")[0];
          if (t) { await page.mouse.click(t.x, t.y); continue; }
        }
        const end = by((o) => o.label === "End turn");
        if (end) { await page.mouse.click(end.x, end.y); continue; }
      }
      const pass = by((o) => ["Do not block", "No more counters", "Keep hand", "Go first"].includes(o.label));
      const o = pass ?? offers.find((x) => x.where === "panel" && !x.label.startsWith("Cancel")) ?? offers[0];
      await page.mouse.click(o.x, o.y);
    }
    await page.mouse.move(5, 5);
    await page.waitForTimeout(800);
    await shot("over");
    writeFileSync(join(OUT, `audit-${w}x${h}.json`), JSON.stringify({ audits, notice: { decisions, worst } }, null, 1));
    console.log(`${w}x${h} notice: ${decisions} decisions, worst overflow ${worst.over.toFixed(1)} at "${worst.heading}"`);
    for (const x of audits) console.log(`${w}x${h} ${x.label}: card ${x.cardWidth} hand shows ${x.handVisible} tags clear top ${x.tagTop} foot ${x.tagFoot} problems ${x.problems.length}${x.problems.length ? ": " + x.problems.slice(0, 6).join("; ") : ""}`);
    console.log(`${w}x${h}: rested ${rested} aimed ${aimed} inspected ${inspected} blocked ${blocked} errors ${errors.length} ${errors.slice(0, 3).join(" | ")}`);
    await page.close();
  });
}

// The notice is one fixed box: every decision kind (the coverage decks reach them all) must fit it at the
// smallest window. Random answers, like the duel test.
const COVERAGE_DECKS = [
  { leader: "ST01-001", cards: [["EB02-017", 6], ["OP03-104", 6], ["OP06-093", 16], ["OP12-075", 6], ["EB01-053", 6], ["ST01-007", 4], ["ST01-004", 6]] },
  { leader: "ST02-001", cards: [["OP12-075", 10], ["ST02-004", 10], ["ST02-006", 10], ["ST02-011", 10], ["ST02-012", 10]] },
];
test("the notice fits every decision kind at 1440x900", async ({ browser }) => {
  test.setTimeout(10 * 60_000);
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(`/?speed=0.08&level=fast&decks=${encodeURIComponent(JSON.stringify(COVERAGE_DECKS))}`);
  await page.waitForFunction(() => (globalThis as { grandline?: HookLike }).grandline?.engineUp === true, null, { timeout: 90_000 });
  const worst: Record<string, { over: number; heading: string }> = {};
  let n = 0;
  for (const seed of [101, 103, 106]) {
    await page.fill("#seed-input", String(seed));
    await page.click("#start-game");
    let a = (seed * 7919) >>> 0;
    const rand = () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    for (let i = 0; i < 3000; i++) {
      await settle(page);
      if ((await hook(page, (x) => x.state)) !== "deciding") break;
      const offers = await hook(page, (x) => x.offers());
      if (offers.length === 0) { await page.waitForTimeout(25); continue; }
      const fit = await hook(page, (x) => x.noticeFit());
      const kind = fit.heading.replace(/[^A-Za-z ]/g, "").split(" ").slice(0, 3).join(" ");
      if (!worst[kind] || fit.over > worst[kind].over) worst[kind] = fit;
      n++;
      const o = offers[Math.floor(rand() * offers.length)];
      await page.mouse.click(o.x, o.y);
    }
    await page.click("#back").catch(() => undefined);
  }
  const over = Object.values(worst).filter((x) => x.over > 0.5);
  writeFileSync(join(OUT, "notice-fit-1440x900.json"), JSON.stringify({ decisions: n, worst }, null, 1));
  console.log(`notice fit: ${n} decisions, ${Object.keys(worst).length} kinds of question, overflowing: ${over.map((x) => `${x.over.toFixed(0)} at "${x.heading}"`).join("; ") || "none"}`);
  await page.close();
});

// A "choose one" shows each option in the card's own words (the engine sends them), never "Option 1".
test("a choose one shows its printed options", async ({ browser }) => {
  test.setTimeout(10 * 60_000);
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(`/?speed=0.08&level=fast&decks=${encodeURIComponent(JSON.stringify(COVERAGE_DECKS))}`);
  await page.waitForFunction(() => (globalThis as { grandline?: HookLike }).grandline?.engineUp === true, null, { timeout: 90_000 });
  let words: string[] = [];
  for (const seed of [101, 102, 103, 104, 105, 106, 107, 108]) {
    await page.fill("#seed-input", String(seed));
    await page.click("#start-game");
    let a = (seed * 7919) >>> 0;
    const rand = () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    for (let i = 0; i < 3000 && words.length === 0; i++) {
      await settle(page);
      if ((await hook(page, (x) => x.state)) !== "deciding") break;
      const offers = await hook(page, (x) => x.offers());
      if (offers.length === 0) { await page.waitForTimeout(25); continue; }
      words = await page.locator("#tray .item.wide .words").allTextContents();
      if (words.length > 0) { await page.screenshot({ path: join(OUT, "modes-1440x900.png") }); break; }
      const o = offers[Math.floor(rand() * offers.length)];
      await page.mouse.click(o.x, o.y);
    }
    if (words.length > 0) break;
    await page.click("#back", { timeout: 2000 }).catch(() => page.click("#leave", { timeout: 2000 }).catch(() => undefined));
  }
  console.log(`choose one: ${JSON.stringify(words)}`);
  expect(words.length, "a choose one was met").toBeGreaterThan(1);
  expect(words.every((w) => w.length > 12 && !/^Option \d/.test(w)), "options are in the card's words").toBe(true);
  await page.close();
});
