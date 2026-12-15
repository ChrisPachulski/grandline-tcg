// A scripted tour of the release app (GL_TOUR=1, GL_OUT=<dir>): the screens outside the duel driven through
// the controls a person clicks, in the real web view. Collection (cells in the DOM, thumbnails loaded through the
// cards scheme, one large face, five seconds of scrolling with every frame interval), Decks (a new deck with
// Leader ST01-001 built until the engine calls it legal, saved, then read back from the saved decks), Play (that
// deck against ST-02, played by the autoplay for three turns each or to game over). A step that fails records why
// and the tour goes on; tour-report.json (and tour-table.png) go to GL_OUT, then the app quits.
import { invoke } from "@tauri-apps/api/core";
import type { Application } from "pixi.js";
import { playTurns, type RunConfig } from "./autoplay";
import type { Game } from "./game";
import type { DeckStore } from "./store";
import type { Transport } from "./transport";
import type { Ui } from "./ui";

interface Offer { label: string; x: number; y: number; where: "table" | "panel" }
type Step = { name: string; ok: boolean; seconds: number; why?: string } & Record<string, unknown>;

// Console errors and failed image loads from boot on (installed before the screens are built).
export interface PageWatch { errors: string[]; failedImages: string[] }
export function watchPage(): PageWatch {
  const w: PageWatch = { errors: [], failedImages: [] };
  const error = console.error.bind(console);
  console.error = (...a: unknown[]) => {
    w.errors.push(a.map((x) => (x instanceof Error ? x.message : String(x))).join(" ").slice(0, 500));
    error(...a);
  };
  addEventListener("error", (e) => {
    const t = e.target;
    if (t instanceof HTMLImageElement) w.failedImages.push(t.currentSrc || t.src);
    else if (e instanceof ErrorEvent) w.errors.push("error: " + e.message);
  }, true);
  addEventListener("unhandledrejection", (e) => w.errors.push("unhandled rejection: " + String(e.reason)));
  return w;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const q = <T extends Element>(sel: string): T | null => document.querySelector<T>(sel);
function must<T extends Element>(sel: string): T {
  const e = q<T>(sel);
  if (!e) throw new Error("not on screen: " + sel);
  return e;
}
async function waitFor<T>(what: string, f: () => T | null | undefined | false, ms = 15000): Promise<T> {
  const t0 = performance.now();
  for (;;) {
    const v = f();
    if (v) return v;
    if (performance.now() - t0 > ms) throw new Error(`gave up after ${ms} ms waiting for ${what}`);
    await sleep(50);
  }
}
const click = (sel: string): void => (must<HTMLElement>(sel)).click();
function choose(sel: string, value: string): void {
  const s = must<HTMLSelectElement>(sel);
  s.value = value;
  s.dispatchEvent(new Event("change", { bubbles: true }));
}
const frames = (ms: number[]) => {
  const s = [...ms].sort((a, b) => a - b);
  const at = (p: number) => Number((s[Math.min(s.length - 1, Math.floor(p * s.length))] ?? 0).toFixed(2));
  return { count: s.length, p50: at(0.5), p95: at(0.95), max: Number((s[s.length - 1] ?? 0).toFixed(2)), over20ms: s.filter((x) => x > 20).length };
};

export async function tour(cfg: RunConfig, watch: PageWatch, game: Game, ui: Ui, app: Application, offers: () => Offer[],
  store: DeckStore, transport: Transport): Promise<void> {
  const t0 = performance.now();
  const steps: Step[] = [];
  let shot = "";
  const step = async (name: string, f: (s: Step) => Promise<void>) => {
    const s: Step = { name, ok: false, seconds: 0 };
    const at = performance.now();
    try {
      await f(s);
      s.ok = true;
    } catch (e) {
      s.why = String(e instanceof Error ? e.message : e);
    }
    s.seconds = Math.round((performance.now() - at) / 100) / 10;
    steps.push(s);
  };
  const home = async () => {
    for (let i = 0; i < 4 && !q("#home:not([hidden])"); i++) {
      dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      await sleep(150);
    }
    await waitFor("the front screen", () => q("#home:not([hidden])"));
  };
  let deckId = "";

  await step("collection", async (s) => {
    await waitFor("the card list", () => q("#door-collection .fact")?.textContent?.includes("cards available"), 60000);
    click("#go-collection");
    const cells = () => [...document.querySelectorAll<HTMLElement>("#collection-grid .grid-row:not([hidden]) .cell:not([hidden])")];
    await waitFor("grid cells", () => cells().length > 0);
    const imgs = () => cells().map((c) => c.querySelector<HTMLImageElement>(".face")).filter((i): i is HTMLImageElement => !!i);
    await waitFor("the visible thumbnails", () => imgs().every((i) => i.complete), 15000).catch(() => undefined);
    const shown = imgs();
    const schemes: Record<string, number> = {};
    for (const i of shown) {
      const p = (() => { try { return new URL(i.currentSrc || i.src).protocol; } catch { return "none"; } })();
      schemes[p] = (schemes[p] ?? 0) + 1;
    }
    s.count = q("#collection-count")?.textContent ?? "";
    s.cellsInDom = document.querySelectorAll("#collection-grid .cell").length;
    s.cellsShown = shown.length;
    s.thumbsLoaded = shown.filter((i) => i.naturalWidth > 0).length;
    s.thumbSchemes = schemes;
    s.thumbExample = shown[0]?.currentSrc || shown[0]?.src || "";
    const third = shown[2] ?? shown[0];
    if (!third) throw new Error("no thumbnail on screen");
    third.click();
    const face = await waitFor("the large face", () => {
      const f = q<HTMLImageElement>("#collection-view .cardview .pic");
      return f && f.complete && f.naturalWidth > 0 ? f : null;
    });
    s.largeFace = { card: third.closest<HTMLElement>(".cell")?.dataset.number ?? "", src: face.currentSrc || face.src, naturalWidth: face.naturalWidth, naturalHeight: face.naturalHeight };
    const sc = must<HTMLElement>("#collection-grid .grid-scroller");
    const intervals: number[] = [];
    await new Promise<void>((resolve) => {
      let last = 0;
      const start = performance.now();
      const tick = (now: number) => {
        if (last) intervals.push(now - last);
        last = now;
        if (now - start > 5000 || sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 1) {
          resolve();
          return;
        }
        sc.scrollTop += 48;
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    s.scroll = { ...frames(intervals), pointsPerFrame: 48, scrolledTo: sc.scrollTop, cellsInDomAfter: document.querySelectorAll("#collection-grid .cell").length };
    await home();
  });

  await step("decks", async (s) => {
    await home();
    click("#go-decks");
    click("#deck-new");
    await waitFor("the builder", () => q("#builder:not([hidden])"));
    choose("#builder-set", "ST-01");
    await waitFor("Leader ST01-001 in the grid", () => q('#builder-grid .cell[data-number="ST01-001"] [data-act="leader"]'));
    click('#builder-grid .cell[data-number="ST01-001"] [data-act="leader"]');
    await waitFor("the Leader chosen", () => q("#builder .leader-block .name")?.textContent === "Monkey.D.Luffy");
    const size = () => Number(q("#builder-size b")?.textContent ?? "0");
    const numbers = [...document.querySelectorAll<HTMLElement>("#builder-grid .grid-row:not([hidden]) .cell:not([hidden])")].map((c) => c.dataset.number ?? "");
    for (const n of numbers) {
      for (let k = 0; k < 4 && size() < 50; k++) {
        click(`#builder-grid .cell[data-number="${n}"] [data-act="add"]`);
        await sleep(20);
      }
      if (size() >= 50) break;
    }
    s.cards = size();
    const stamp = await waitFor("the engine's verdict", () => {
      const e = q("#builder-stamp");
      return e && (e.classList.contains("legal") || e.classList.contains("draft")) ? e : null;
    });
    await waitFor("the engine calling it legal", () => q("#builder-stamp.legal"), 10000).catch(() => undefined);
    s.verdict = stamp.classList.contains("legal") ? "legal" : "draft";
    s.problems = [...document.querySelectorAll("#builder-problems li")].map((li) => li.textContent ?? "");
    if (s.verdict !== "legal") throw new Error("the engine did not call the deck legal: " + (s.problems as string[]).join(" "));
    const name = "Tour " + new Date().toISOString().slice(0, 19).replace("T", " ");
    const input = must<HTMLInputElement>("#deck-name");
    input.value = name;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    click("#deck-save");
    s.note = await waitFor("the save", () => (/^Saved|^Not saved:|^Saving is off/.test(q("#builder-note")?.textContent ?? "") ? q("#builder-note")?.textContent : null));
    const file: unknown = JSON.parse(await transport.loadDecks());
    const found = Array.isArray(file) ? (file as { id?: string; name?: string; cards?: [string, number][] }[]).find((d) => d.name === name) : undefined;
    s.name = name;
    s.inFile = !!found;
    s.fileCards = found?.cards?.reduce((n, [, k]) => n + k, 0) ?? 0;
    if (!found?.id) throw new Error("the saved deck is not in the saved decks file");
    deckId = found.id;
    click("#builder .nameboard .back");
    await waitFor("Decks", () => q("#decks:not([hidden])"));
  });

  await step("play", async (s) => {
    if (!deckId) throw new Error("no saved deck from the decks step");
    await home();
    click("#go-play");
    await waitFor("Play", () => q("#start:not([hidden])"));
    click(`#pick-you .deck-row[data-deck="saved:${deckId}"]`);
    click('#pick-ai .deck-row[data-deck="preset:ST-02"]');
    await waitFor("Start the duel enabled", () => !must<HTMLButtonElement>("#start-game").disabled, 20000);
    const run = await playTurns({ ...cfg, autoplay: 3 }, game, ui, app, offers, 3);
    shot = run.shot;
    const r = run.report;
    s.state = r.state;
    s.turn = r.turn;
    s.seconds_played = r.seconds;
    s.yourLeader = game.view?.you.leader.number ?? null;
    s.opponentLeader = game.view?.opponent.leader.number ?? null;
    s.decisions = game.stats.presented;
    s.refused = game.stats.refused;
    s.unpresentable = game.stats.unpresentable;
    s.clicks = (r.clicks as string[] | undefined)?.length ?? 0;
    if (s.yourLeader !== "ST01-001") throw new Error("the duel did not play the tour's deck");
    if (game.stats.refused || game.stats.unpresentable) throw new Error("the engine refused a choice or a decision was not presented");
  });

  // The tour's own deck leaves the saved decks again (only that one, by id).
  if (deckId) {
    await step("cleanup", async (s) => {
      game.quitGame();
      await store.remove(deckId);
      s.removed = deckId;
    });
  }

  const report = {
    renderer: app.renderer.name,
    viewport: [innerWidth, innerHeight, devicePixelRatio],
    seconds: Math.round((performance.now() - t0) / 100) / 10,
    ok: steps.every((s) => s.ok),
    steps,
    consoleErrors: watch.errors,
    failedImages: watch.failedImages,
  };
  await invoke("save_out", { name: "tour-report.json", text: JSON.stringify(report, null, 1) }).catch((e: unknown) => console.warn("tour report", e));
  if (shot) await invoke("save_out", { name: "tour-table.png", png: shot }).catch(() => undefined);
  await invoke("app_quit");
}
