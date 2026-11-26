// Boot: fonts and pictures, the PixiJS table (WebGPU first, MSAA off), the engine through the shell or
// the bridge, the start screen; then input wiring and the test hook.
import { Application, ImageSource, Texture } from "pixi.js";
import { CardArt } from "./cards";
import { Engine } from "./engine";
import { AI_SEAT, Game, ME, type GameOptions, type Stats } from "./game";
import { BASE, G, MARGIN, setViewport } from "./layout";
import { COLORS, fontsReady } from "./look";
import type { DeckRef, Seat } from "./protocol";
import { Table, type Mark } from "./table";
import { inShell, makeTransport } from "./transport";
import { autoplay, type RunConfig } from "./autoplay";
import { invoke } from "@tauri-apps/api/core";
import { Ui } from "./ui";

const params = new URLSearchParams(location.search);
const DEFAULT_DECKS: [DeckRef, DeckRef] = ["ST-01", "ST-02"];

function decksFromParams(): [DeckRef, DeckRef] {
  // Test runs may pass other decks (JSON); a person always gets ST-01 against ST-02.
  const raw = params.get("decks");
  if (!raw) return DEFAULT_DECKS;
  try {
    const v: unknown = JSON.parse(raw);
    if (Array.isArray(v) && v.length === 2) return [v[0] as DeckRef, v[1] as DeckRef];
  } catch {
    console.warn("decks parameter is not JSON; using ST-01 against ST-02");
  }
  return DEFAULT_DECKS;
}

async function loadTexture(url: string, repeat = false): Promise<Texture> {
  const r = await fetch(new URL(url, location.href).href);
  const bitmap = await createImageBitmap(await r.blob());
  return new Texture({ source: new ImageSource({ resource: bitmap, autoGenerateMipmaps: !repeat, addressMode: repeat ? "repeat" : "clamp-to-edge" }) });
}

// The design canvas fills the window: its width or height grows past 1440 x 900 with the window's shape and
// the stage is scaled by fit, so no edge is letterboxed and a card is the same number of points everywhere.
function fitStage(stage: HTMLElement): number {
  setViewport(innerWidth, innerHeight);
  stage.style.setProperty("--W", G.W + "px");
  stage.style.setProperty("--H", G.H + "px");
  stage.style.transform = `scale(${G.fit})`;
  return G.fit;
}

async function main(): Promise<void> {
  const transport = makeTransport();
  const art = new CardArt(transport);
  const ui = new Ui(art);
  if (inShell() && Math.abs(innerHeight - BASE.h) < 48 && Math.abs(innerWidth - BASE.w) < 48) {
    // The first window: make its viewport exactly the design size (see the shell's fit_viewport).
    await invoke("fit_viewport", { w: BASE.w, h: BASE.h, seenW: innerWidth, seenH: innerHeight }).catch(() => undefined);
    const t = performance.now();
    while ((innerWidth !== BASE.w || innerHeight !== BASE.h) && performance.now() - t < 500) await new Promise((r) => setTimeout(r, 10));
  }
  fitStage(ui.stage);
  ui.place();
  await fontsReady();
  await art.init();
  ui.dressStart("ST01-001", "ST02-001");

  const app = new Application();
  await app.init({
    preference: ["webgpu", "webgl"],
    width: G.W,
    height: G.H,
    antialias: false,
    autoDensity: true,
    resolution: devicePixelRatio * G.fit,
    autoStart: false,
    background: COLORS.seaYou,
    powerPreference: "high-performance",
  });
  app.stage.eventMode = "none";
  app.stage.interactiveChildren = false;
  const host = document.querySelector<HTMLDivElement>("#canvas-host");
  if (!host) throw new Error("no canvas host");
  host.appendChild(app.canvas);
  const [tack, pennantRed, pennantOchre] = await Promise.all(["/tack_red.png", "/pennant_red.png", "/pennant_ochre.png"].map((u) => loadTexture(u)));
  const timber = await loadTexture("/wall_timber.png", true);
  const table = new Table(app, art, { tack, pennantRed, pennantOchre, timber });
  table.speed = Number(params.get("speed") ?? "1") || 1;
  addEventListener("resize", () => {
    fitStage(ui.stage);
    ui.place();
    app.renderer.resize(G.W, G.H, devicePixelRatio * G.fit);
    table.relayout();
    ui.inspect(null, null, null);
  });
  // Animation frames drive the table; when the web view stops them (window covered, display asleep) a
  // slow timer keeps motions finishing so the game itself never waits on the screen.
  let lastFrame = performance.now();
  const loop = (now: number) => {
    requestAnimationFrame(loop);
    lastFrame = performance.now();
    table.frame(now);
  };
  requestAnimationFrame(loop);
  setInterval(() => {
    const now = performance.now();
    if (now - lastFrame > 250) table.frame(now);
  }, 100);

  const stats: Stats = { presented: {}, refused: 0, tryRefused: 0, checked: 0, unpresentable: 0, errors: [], games: [] };
  const engine = new Engine(transport);
  const game = new Game(engine, art, table, ui, stats);
  let engineUp = false;
  engine.onClose = (why) => {
    engineUp = false;
    game.state = "closed";
    ui.status.textContent = "The engine stopped: " + why;
    ui.startButton.disabled = true;
  };

  // ---- the decision controls on the table ----
  game.presenter.onChange = (c) => {
    const marks = new Map<string, Mark>();
    if (c) {
      for (const [k, m] of c.marks) if (m !== "none") marks.set(k, m);
      for (const [k, v] of c.cards) if (v.mark !== "none") marks.set(k, v.mark);
    }
    table.setMarks(marks);
    table.setOrderTags(c?.tags ?? new Map());
    table.aim(null, null);
    ui.render(c);
  };

  const toDesign = (e: PointerEvent | MouseEvent) => {
    const r = app.canvas.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * G.W, y: ((e.clientY - r.top) / r.height) * G.H };
  };
  app.canvas.addEventListener("pointermove", (e) => {
    const p = toDesign(e);
    const v = p.x < G.columnX - MARGIN / 2 ? table.pick(p.x, p.y) : null;
    const clickable = !!v && game.state === "deciding" && !!game.presenter.controls?.cards.has(v.key);
    table.hover(v ? v.key : null, clickable);
    app.canvas.style.cursor = clickable ? "pointer" : "default";
    ui.inspect(v?.t.number ?? null, v?.t.field ?? null, v ? { x: v.x } : null);
    const aimFrom = game.presenter.controls?.aimFrom;
    table.aim(aimFrom ? table.pos(aimFrom) : null, aimFrom ? p : null, aimFrom ?? null, clickable && v ? v.key : null);
  });
  app.canvas.addEventListener("pointerleave", () => {
    table.hover(null, false);
    ui.inspect(null, null, null);
  });
  app.canvas.addEventListener("click", (e) => {
    if (game.state === "animating") {
      game.animator.skip();
      return;
    }
    const p = toDesign(e);
    const v = table.pick(p.x, p.y);
    if (v && game.state === "deciding" && game.presenter.clickCard(v.key)) return;
    // A trash that is not part of the decision opens for reading.
    if (v && v.t.area === "trash" && game.view) {
      const mine = v.t.seat === ME;
      const trash = mine ? game.view.you.trash : game.view.opponent.trash;
      ui.showPile(mine ? "Your trash" : "The opponent's trash", trash.map((c) => c.number));
      return;
    }
    ui.showPile("", null);
    const c = game.presenter.controls;
    if (game.state === "deciding" && c && (c.menu || c.aimFrom)) game.presenter.cancel();
  });
  // A click anywhere skips the motion in progress.
  ui.stage.addEventListener("click", () => {
    if (game.state === "animating") game.animator.skip();
  });
  addEventListener("keydown", (e) => {
    if (e.key === "Escape") game.presenter.cancel();
  });

  // ---- start, game over, rematch, leave, quit ----
  let lastOptions: GameOptions | null = null;
  const play = async (o: GameOptions) => {
    lastOptions = o;
    ui.showStart(false);
    ui.showOver(null);
    try {
      const result = await game.run(o);
      if (game.state === "over" && result) {
        const reason = result.reason === "life" ? "Life ran out" : result.reason === "deck" || result.reason === "deck_out" ? "A deck ran out" : result.reason;
        const kind = result.draw || result.winner === 0 ? "draw" : result.winner === ME ? "win" : "lose";
        const leader = kind === "lose" ? game.view?.opponent.leader : game.view?.you.leader;
        ui.showOver({
          kind, title: kind === "draw" ? "DRAW" : kind === "win" ? "YOU WIN" : "YOU LOSE",
          detail: `${reason}. Seed ${game.seed}.`, face: leader?.number ?? null, name: leader ? art.name(leader.number) : "",
        });
      } else if (game.state !== "closed") {
        game.state = "start";
        ui.showStart(true);
      }
    } catch (e) {
      ui.status.textContent = "The game stopped: " + String(e instanceof Error ? e.message : e);
      game.state = "start";
      ui.showStart(true);
    }
  };
  ui.startButton.addEventListener("click", () => {
    const v = ui.startValues();
    const first: Seat | null = v.first === "me" ? ME : v.first === "ai" ? AI_SEAT : null;
    void play({ decks: decksFromParams(), seed: v.seed, first, level: v.level });
  });
  ui.rematchButton.addEventListener("click", () => {
    if (lastOptions) void play({ ...lastOptions, seed: null });
  });
  ui.backButton.addEventListener("click", () => {
    ui.showOver(null);
    game.state = "start";
    ui.showStart(true);
  });
  ui.leaveButton.addEventListener("click", () => game.quitGame());
  for (const q of ui.quitButtons) {
    q.addEventListener("click", () => {
      game.quitGame();
      game.state = "closed";
      ui.status.textContent = "Quitting...";
      void transport.quit();
    });
  }
  if (params.get("level") === "fast") {
    const sel = document.querySelector<HTMLSelectElement>("#level");
    if (sel) sel.value = "fast";
  }

  // ---- settings (the shell saves them; the bridge shows them) ----
  const form = ui.settingsForm;
  const field = (name: string) => form.querySelector<HTMLInputElement>(`input[name="${name}"]`);
  void transport.settings().then((s) => {
    for (const k of ["python", "engine", "cards"] as const) {
      const f = field(k);
      if (f) {
        f.value = s[k];
        f.readOnly = !s.editable;
      }
    }
    const save = form.querySelector<HTMLButtonElement>("button");
    if (save) save.hidden = !s.editable;
  }).catch((e: unknown) => console.warn("settings", e));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const s = { python: field("python")?.value ?? "", engine: field("engine")?.value ?? "", cards: field("cards")?.value ?? "", editable: true };
    void transport.saveSettings(s).then(async () => {
      ui.status.textContent = "Saved. Restarting the engine...";
      game.quitGame();
      await invoke("engine_restart");
      location.reload();
    }).catch((err: unknown) => { ui.status.textContent = "Could not save: " + String(err); });
  });

  // ---- the engine ----
  game.state = "booting";
  ui.status.textContent = "Starting the rules engine (about 6 seconds)...";
  ui.startButton.disabled = true;
  try {
    await engine.open();
    const hello = await engine.hello();
    engineUp = true;
    game.state = "start";
    ui.status.textContent = `Engine ready: ${hello.engine}, protocol ${hello.protocol}, ${hello.cards} cards.`;
    ui.startButton.disabled = false;
    // Faces of the two decks load and reach the GPU while the start screen is up.
    const numbers = ["DON"];
    for (const deck of ["ST-01", "ST-02"]) {
      const got = await engine.request<"cards">({ op: "cards", deck });
      for (const r of got.cards) art.records.set(r.number, r);
      numbers.push(...got.cards.map((r) => r.number));
    }
    await art.preload(numbers);
    table.warm(numbers);
  } catch (e) {
    ui.status.textContent = "Could not start the engine: " + String(e instanceof Error ? e.message : e);
  }

  // ---- what the browser test reads: the state, the stats, and every control the screen offers ----
  const hook = {
    get state() { return game.state; },
    get engineUp() { return engineUp; },
    get seed() { return game.seed; },
    stats,
    get generic() { return game.presenter.generic; },
    renderer: app.renderer.name,
    // The composition as placed, in design points, for the design screenshots' geometry audit.
    audit() {
      const rectOf = (sel: string) => {
        const el = document.querySelector<HTMLElement>(sel);
        if (!el || el.hidden) return null;
        const r = el.getBoundingClientRect(), s = ui.stage.getBoundingClientRect();
        return { x: (r.left - s.left) / G.fit, y: (r.top - s.top) / G.fit, w: r.width / G.fit, h: r.height / G.fit };
      };
      const clickable = game.presenter.controls?.cards ?? new Map();
      const cards = [...table.views.values()].filter((v) => v.alpha > 0.5 && v.t.area !== "given_don").map((v) => {
        const turned = Math.abs(Math.sin(v.rot)) > 0.5;
        const w = (turned ? v.h : v.w) * v.zoom, h = (turned ? v.w : v.h) * v.zoom;
        return { key: v.key, area: v.t.area, side: v.t.side, x: v.x - w / 2, y: v.y - v.lift - h / 2, w, h, clickable: clickable.has(v.key) };
      });
      return { G: { ...G }, cards, tags: table.tagBoxes(), notice: rectOf("#notice"), column: rectOf("#column") };
    },
    // How far the notice's words and planks overflow its fixed box (0 when they fit), and the question shown.
    noticeFit() {
      const n = document.querySelector<HTMLElement>("#notice");
      const h = document.querySelector<HTMLElement>("#heading");
      if (!n) return { over: 0, heading: "" };
      const kids = [...n.children].map((k) => (k as HTMLElement).getBoundingClientRect());
      const box = n.getBoundingClientRect();
      const top = Math.min(...kids.map((k) => k.top)), bottom = Math.max(...kids.map((k) => k.bottom));
      const inner = box.height - 28;
      return { over: Math.max(0, (bottom - top) / G.fit - inner), heading: h?.textContent ?? "" };
    },
    offers(): { label: string; x: number; y: number; where: "table" | "panel" }[] {
      if (game.state !== "deciding") return [];
      const out: { label: string; x: number; y: number; where: "table" | "panel" }[] = [];
      const r = app.canvas.getBoundingClientRect();
      for (const [key, c] of game.presenter.controls?.cards ?? []) {
        const p = table.clickPoint(key);
        if (!p) continue;
        const x = r.left + (p.x / G.W) * r.width, y = r.top + (p.y / G.H) * r.height;
        if (document.elementFromPoint(x, y) === app.canvas) out.push({ label: c.label, x, y, where: "table" });
      }
      for (const el of document.querySelectorAll<HTMLElement>("[data-offer]")) {
        const b = el.getBoundingClientRect();
        if (b.width === 0 || b.height === 0) continue;
        const x = b.left + b.width / 2, y = b.top + Math.min(b.height / 2, 20);
        const top = document.elementFromPoint(x, y);
        if (top && (top === el || el.contains(top))) out.push({ label: el.dataset.offer ?? "", x, y, where: "panel" });
      }
      return out;
    },
  };
  (globalThis as { grandline?: typeof hook }).grandline = hook;

  if (inShell() && engineUp) {
    const cfg = await invoke<RunConfig>("run_config");
    if (cfg.autoplay !== null) await autoplay(cfg, game, ui, app, () => hook.offers());
  }
}

void main().catch((e: unknown) => {
  console.error("grandline: boot failed", e);
  const s = document.querySelector("#engine-status");
  if (s) s.textContent = "Could not start: " + String(e instanceof Error ? e.message : e);
});
