// A scripted run of the release app (GL_AUTOPLAY=<turns>): starts a game and answers each decision by
// clicking, at random, one of the controls the screen offers (the same events a mouse makes), until
// the given turn ends; then writes a report and a picture of the table to GL_OUT and quits.
import { invoke } from "@tauri-apps/api/core";
import type { Application } from "pixi.js";
import type { Game } from "./game";
import type { Ui } from "./ui";

export interface RunConfig { autoplay: number | null; out: string | null; seed: number | null; tour: boolean }
interface Offer { label: string; x: number; y: number; where: "table" | "panel" }

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function autoplay(cfg: RunConfig, game: Game, ui: Ui, app: Application, offers: () => Offer[]): Promise<void> {
  const { report, shot } = await playTurns(cfg, game, ui, app, offers, cfg.autoplay ?? 2);
  await invoke("save_out", { name: "app-run.json", text: JSON.stringify(report, null, 1) });
  await invoke("save_out", { name: "app-table.png", png: shot });
  await invoke("app_quit");
}

// Starts a game with the decks chosen on Play and clicks offered controls at random until both players have had
// `turns` turns or the game ends; returns the run's report and a picture of the table.
export async function playTurns(cfg: RunConfig, game: Game, ui: Ui, app: Application, offers: () => Offer[], turns: number): Promise<{ report: Record<string, unknown>; shot: string }> {
  const clicks: string[] = [];
  const t0 = performance.now();
  let rng = cfg.seed ?? 1;
  const rand = (n: number) => {
    rng = (rng * 1103515245 + 12345) % 2147483648;
    return rng % n;
  };
  const seedInput = document.querySelector<HTMLInputElement>("#seed-input");
  if (seedInput) seedInput.value = String(cfg.seed ?? 7);
  ui.startButton.click();
  const click = (o: Offer) => {
    const el = document.elementFromPoint(o.x, o.y);
    el?.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: o.x, clientY: o.y, view: window }));
  };
  let shot = "";
  let lastTurn = -1;
  let actions = 0;
  while (performance.now() - t0 < 180000) {
    await sleep(30);
    if (game.state === "over" || game.state === "closed") break;
    if (game.state !== "deciding") continue;
    const turn = game.view?.turn ?? 0;
    if (turn > turns * 2) break;
    if (!shot && turn >= turns * 2 && game.view?.active_seat === 1) {
      await sleep(400);
      shot = await app.renderer.extract.base64({ target: app.stage, format: "png" });
    }
    const list = offers();
    if (list.length === 0) continue;
    // A random offer, but End turn only after a few other actions in the turn (so the run shows play).
    if (turn !== lastTurn) {
      lastTurn = turn;
      actions = 0;
    }
    const others = list.filter((o) => o.label !== "End turn");
    const end = list.find((o) => o.label === "End turn");
    const pick = end && (actions >= 4 || others.length === 0) ? end : (others.length ? others : list)[rand(others.length || list.length)];
    actions++;
    clicks.push(`turn ${turn}: ${pick.where}: ${pick.label}`);
    click(pick);
  }
  if (!shot) shot = await app.renderer.extract.base64({ target: app.stage, format: "png" });
  const log = [...document.querySelectorAll("#log li")].map((li) => li.textContent ?? "");
  const v = game.view;
  const report = {
    renderer: app.renderer.name,
    viewport: [innerWidth, innerHeight, devicePixelRatio],
    missingFaces: [...game.missingFaces()],
    seed: game.seed,
    state: game.state,
    turn: v?.turn,
    phase: v?.phase,
    seconds: Math.round((performance.now() - t0) / 100) / 10,
    you: v ? { life: v.you.life_count, hand: v.you.hand_count, field: v.you.character_area.map((c) => c.number), don: v.you.cost_area.length } : null,
    opponent: v ? { life: v.opponent.life_count, hand: v.opponent.hand_count, field: v.opponent.character_area.map((c) => c.number), don: v.opponent.cost_area.length } : null,
    stats: game.stats,
    clicks,
    log,
  };
  return { report, shot };
}
