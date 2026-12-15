// Boot: fonts and pictures, the PixiJS table (WebGPU first, MSAA off), the engine through the shell or
// the bridge, the start screen; then input wiring and the test hook.
import { Application, ImageSource, Texture } from "pixi.js";
import { CardArt } from "./cards";
import { Engine } from "./engine";
import { AI_SEAT, Game, ME, type GameOptions, type NetworkGameOptions, type Stats } from "./game";
import { BASE, G, MARGIN, setViewport, shellBoxes } from "./layout";
import { COLORS, fontsReady } from "./look";
import type { DeckRef, Seat } from "./protocol";
import { Table, type Mark } from "./table";
import { inShell, makeTransport, parseHostPort } from "./transport";
import { autoplay, type RunConfig } from "./autoplay";
import { tour, watchPage } from "./tour";
import { invoke } from "@tauri-apps/api/core";
import { Ui } from "./ui";
import { Catalog } from "./catalog";
import { Checks, Shell } from "./shell";
import { DeckStore } from "./store";
import type { Ctx } from "./screens/ctx";
import { HomeScreen } from "./screens/home";
import { PlayScreen } from "./screens/play";
import { DecksScreen } from "./screens/decks";
import { BuilderScreen } from "./screens/builder";
import { CollectionScreen } from "./screens/collection";

const params = new URLSearchParams(location.search);
const DEFAULT_DECKS: [DeckRef, DeckRef] = ["ST-01", "ST-02"];

function decksFromParams(): [DeckRef, DeckRef] | null {
  // Test runs may pass other decks (JSON), played unchecked; a person plays the decks chosen on Play.
  const raw = params.get("decks");
  if (!raw) return null;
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
  const s = shellBoxes();
  stage.style.setProperty("--W", G.W + "px");
  stage.style.setProperty("--H", G.H + "px");
  stage.style.setProperty("--col-w", s.column.w + "px");
  stage.style.setProperty("--grid-w", s.grid.w + "px");
  stage.style.transform = `scale(${G.fit})`;
  return G.fit;
}

async function main(): Promise<void> {
  if (inShell()) {
    const splash = document.createElement("section");
    splash.style.cssText = "position:fixed;inset:0;display:grid;place-content:center;text-align:center;gap:20px;background:#071b2c;color:#f3cc86;font:32px Georgia";
    splash.textContent = "Grandline";
    document.body.append(splash);
    try {
      const url = await invoke<string | null>("desktop_start");
      if (url) {
        location.replace(url);
        return;
      }
      splash.remove();
    } catch (error) {
      const message = document.createElement("p");
      message.style.fontSize = "16px";
      message.textContent = String(error);
      const classic = document.createElement("button");
      classic.textContent = "Open classic interface";
      classic.onclick = () => {
        splash.remove();
        void startClassic();
      };
      splash.append(message, classic);
      return;
    }
  }
  await startClassic();
}

async function startClassic(): Promise<void> {
  document.getElementById("stage")?.style.removeProperty("visibility");
  const watch = inShell() ? watchPage() : null;  // console errors and failed image loads, for a scripted tour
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

  // ---- the screens before and after a duel: one shell, Back and Esc the same on every one ----
  const engine = new Engine(transport);
  const shell = new Shell();
  const store = new DeckStore(transport);
  const ctx: Ctx = {
    art, engine, transport, store, shell, checks: new Checks(engine),
    thumb: (n) => transport.thumbUrl(n + ".jpg"),
    thumbs: { thumb: (n) => (art.hasFace(n) ? transport.thumbUrl(n + ".jpg") : ""), fallback: (n) => art.placeholderUrl(n) },
    catalog: null, presets: [], engineUp: false, onReady: [],
  };
  const playScreen = new PlayScreen(ctx);
  const testDecks = decksFromParams();
  playScreen.testDecks = testDecks !== null;
  const home = new HomeScreen(ctx, () => playScreen.matchup());
  const builder = new BuilderScreen(ctx);
  const decksScreen = new DecksScreen(ctx, builder);
  const collection = new CollectionScreen(ctx);
  builder.onSaved = (d) => decksScreen.select(d.id);
  const settingsScreen = { name: "settings" as const, el: document.querySelector<HTMLElement>("#settings-screen") ?? document.body };
  for (const s of [home, playScreen, decksScreen, builder, collection, settingsScreen]) shell.add(s);
  shell.add({ name: "duel", el: document.createElement("div") });
  const say = (text: string) => {
    ui.status.textContent = text;
    home.status = text;
    if (shell.current === "home") home.render();
  };
  await fontsReady();
  await art.init();
  await store.load();
  if (store.problem) say(store.problem);
  else say("Starting the rules engine...");
  ui.startButton.disabled = true;
  shell.show("home");

  // Start spawning the engine right away so Python loads in parallel with WebGPU and table setup.
  let engineUp = false;
  let closedEarly: string | null = null;
  engine.onClose = (why) => {
    engineUp = false;
    ctx.engineUp = false;
    closedEarly = why;
    say("The engine stopped: " + why);
    ui.startButton.disabled = true;
  };
  const engineBoot = engine.open().then(() => engine.hello()).then(
    (hello) => ({ ok: true as const, hello }),
    (error: unknown) => ({ ok: false as const, error }),
  );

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
    shell.layout();
    app.renderer.resize(G.W, G.H, devicePixelRatio * G.fit);
    table.relayout();
    ui.inspect(null, null, null);
  });
  // Animation frames drive the table; when the web view stops them (window covered, display asleep) a
  // slow timer keeps motions finishing so the game itself never waits on the screen.
  // While another screen covers the table nothing is drawn: no frame callback, no slow timer, the canvas
  // hidden; the loop starts again when the duel comes back.
  // The slow timer exists only while the duel is up. Every render of the table is counted (the frame loop,
  // the slow timer, the warm-up) for the test's check that nothing is drawn under another screen.
  let lastFrame = performance.now();
  let looping = false;
  let watchdog = 0;
  let tableRenders = 0;
  const renderer = app.renderer as unknown as { render: (...a: unknown[]) => unknown };
  const render = renderer.render.bind(renderer);
  renderer.render = (...a: unknown[]) => {
    tableRenders++;
    return render(...a);
  };
  const loop = (now: number) => {
    if (shell.current !== "duel") {
      looping = false;
      return;
    }
    requestAnimationFrame(loop);
    lastFrame = performance.now();
    table.frame(now);
  };
  const tableLive = (on: boolean) => {
    host.style.visibility = on ? "visible" : "hidden";
    if (on && !looping) {
      looping = true;
      requestAnimationFrame(loop);
    }
    if (on && !watchdog) {
      watchdog = window.setInterval(() => {
        const now = performance.now();
        if (now - lastFrame > 250) table.frame(now);
      }, 100);
    }
    if (!on && watchdog) {
      clearInterval(watchdog);
      watchdog = 0;
    }
  };
  shell.onChange = (s) => tableLive(s === "duel");
  tableLive(shell.current === "duel");

  const stats: Stats = { presented: {}, refused: 0, tryRefused: 0, checked: 0, unpresentable: 0, errors: [], games: [] };
  const game = new Game(engine, art, table, ui, stats);
  const stateLog: { s: string; t: number }[] = [];
  let leftAt = 0;
  game.onState = (s) => {
    stateLog.push({ s, t: performance.now() });
    if (stateLog.length > 400) stateLog.splice(0, 200);
  };
  engine.onClose = (why) => {
    engineUp = false;
    ctx.engineUp = false;
    game.state = "closed";
    say("The engine stopped: " + why);
    ui.startButton.disabled = true;
  };
  if (closedEarly !== null) game.state = "closed";
  engine.onNotify = (note) => {
    if (note.notify === "table" && "table" in note) playScreen.setTable(note.table);
    game.onNotify(note);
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
      const mine = v.t.seat === game.seat;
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
    if (e.key !== "Escape") return;
    if (shell.current === "duel") game.presenter.cancel();
    else {
      e.preventDefault();
      shell.escape();
    }
  });

  // ---- start, game over, rematch, leave, quit ----
  let lastOptions: GameOptions | null = null;
  const finishDuel = (result: Awaited<ReturnType<Game["run"]>>) => {
    if (game.state === "over" && result) {
      const reason = result.reason === "life" ? "Life ran out" : result.reason === "deck" || result.reason === "deck_out" ? "A deck ran out" : result.reason;
      const kind = result.draw || result.winner === 0 ? "draw" : result.winner === game.seat ? "win" : "lose";
      const leader = kind === "lose" ? game.view?.opponent.leader : game.view?.you.leader;
      ui.showOver({
        kind, title: kind === "draw" ? "DRAW" : kind === "win" ? "YOU WIN" : "YOU LOSE",
        detail: `${reason}. Seed ${game.seed}.`, face: leader?.number ?? null, name: leader ? art.name(leader.number) : "",
      });
    } else if (game.state !== "closed") {
      game.state = "start";
      shell.show("play");
    }
  };
  const play = async (o: GameOptions) => {
    lastOptions = o;
    shell.show("duel");
    ui.showOver(null);
    try {
      finishDuel(await game.run(o));
    } catch (e) {
      say("The game stopped: " + String(e instanceof Error ? e.message : e));
      game.state = "start";
      shell.show("play");
    }
  };
  const playNetwork = async (o: NetworkGameOptions) => {
    lastOptions = null;
    shell.show("duel");
    ui.showOver(null);
    try {
      finishDuel(await game.runNetwork(o));
    } catch (e) {
      say("The table game stopped: " + String(e instanceof Error ? e.message : e));
      game.state = "start";
      shell.show("play");
    }
  };
  ui.startButton.addEventListener("click", () => {
    const v = ui.startValues();
    const first: Seat | null = v.first === "me" ? ME : v.first === "ai" ? AI_SEAT : null;
    const decks = testDecks ?? playScreen.decks();
    if (!decks) return;
    void play({ decks, seed: v.seed, first, level: v.level, checkDecks: testDecks === null });
  });
  playScreen.openTableButton.addEventListener("click", () => {
    const deck = playScreen.yourDeck();
    if (!deck) return;
    const local = params.get("local") === "1";
    const port = local ? 0 : undefined;
    void engine.openTable({ name: "Host", deck, port, local }).then((t) => {
      playScreen.setTable(t);
    }).catch((e: unknown) => say("Could not open table: " + String(e instanceof Error ? e.message : e)));
  });
  playScreen.closeTableButton.addEventListener("click", () => {
    void engine.closeTable().then((t) => {
      playScreen.setTable(t);
    }).catch((e: unknown) => say("Could not close table: " + String(e instanceof Error ? e.message : e)));
  });
  playScreen.startTableButton.addEventListener("click", () => {
    const deck = playScreen.yourDeck();
    if (!deck) return;
    const v = ui.startValues();
    const first: Seat | null = v.first === "me" ? ME : v.first === "ai" ? AI_SEAT : null;
    const guestName = playScreen.tableView.open && playScreen.tableView.guest ? playScreen.tableView.guest.name : "Guest";
    void engine.startTable({ seed: v.seed ?? undefined, first }).then((started) => {
      playScreen.setTable(started.table);
      void playNetwork({ game: started.game, seed: started.seed, seat: started.seat, deck, opponentName: guestName });
    }).catch((e: unknown) => say("Could not start table duel: " + String(e instanceof Error ? e.message : e)));
  });

  // ---- join a remote host's table as seat 2 ----
  let guestEngine: Engine | null = null;
  let guestDeck: DeckRef | null = null;
  let guestHostName = "Host";
  const dropGuest = async (tellLeave: boolean) => {
    const ge = guestEngine;
    guestEngine = null;
    guestDeck = null;
    playScreen.setGuestTable(null);
    if (ge) {
      ge.onClose = () => {};
      ge.onNotify = () => {};
      if (tellLeave) await ge.leave().catch(() => undefined);
      await ge.disconnect().catch(() => undefined);
    }
  };
  playScreen.joinTableButton.addEventListener("click", () => {
    const deck = playScreen.yourDeck();
    if (!deck) return;
    const parsed = parseHostPort(playScreen.addrInput.value);
    if (!parsed) {
      say("Enter a valid host:port address to join.");
      return;
    }
    const address = `${parsed.host}:${parsed.port}`;
    void dropGuest(false).then(async () => {
      const remote = new Engine(transport.connectTable(parsed.host, parsed.port));
      guestEngine = remote;
      guestDeck = deck;
      remote.onClose = (why) => {
        if (guestEngine !== remote) return;
        guestEngine = null;
        guestDeck = null;
        playScreen.setGuestTable(null);
        say("Disconnected from host table: " + why);
        if (shell.current === "duel") game.quitGame();
      };
      remote.onNotify = (note) => {
        if (guestEngine !== remote) return;
        if (note.notify === "table" && "table" in note) {
          if (!note.table.open) {
            void dropGuest(false);
            if (shell.current === "duel") game.quitGame();
          } else {
            guestHostName = note.table.host.name;
            playScreen.setGuestTable({ address, hostName: note.table.host.name, hostLeader: note.table.host.leader });
          }
          return;
        }
        if (note.notify === "started" && "game" in note && "seat" in note) {
          const d = guestDeck ?? deck;
          void playNetwork({
            game: note.game,
            seed: 0,
            seat: note.seat,
            deck: d,
            opponentName: guestHostName,
            remoteEngine: remote,
          });
          return;
        }
        game.onNotify(note);
      };
      await remote.open();
      const sat = await remote.sit({ name: "Guest", deck });
      guestHostName = sat.host.name;
      playScreen.setGuestTable({ address, hostName: sat.host.name, hostLeader: sat.host.leader });
      say(`Joined table at ${address}.`);
    }).catch((e: unknown) => {
      void dropGuest(false);
      say("Could not join table: " + String(e instanceof Error ? e.message : e));
    });
  });
  playScreen.leaveTableButton.addEventListener("click", () => {
    void dropGuest(true).then(() => say("Left the host table."));
  });
  ui.rematchButton.addEventListener("click", () => {
    if (lastOptions) void play({ ...lastOptions, seed: null });
  });
  ui.backButton.addEventListener("click", () => {
    ui.showOver(null);
    game.state = "start";
    shell.show("play");
  });
  ui.leaveButton.addEventListener("click", () => {
    leftAt = performance.now();
    game.quitGame();
  });
  for (const q of ui.quitButtons) {
    q.addEventListener("click", () => {
      game.quitGame();
      game.state = "closed";
      say("Quitting...");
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
    const note = document.querySelector<HTMLElement>("#settings-note");
    void transport.saveSettings(s).then(async () => {
      if (note) note.textContent = "Saved. Restarting the engine...";
      game.quitGame();
      await invoke("engine_restart");
      location.reload();
    }).catch((err: unknown) => { if (note) note.textContent = "Could not save: " + String(err); });
  });

  // ---- the engine ----
  let warmed = false;
  if (game.state !== "closed") game.state = "booting";
  try {
    const booted = await engineBoot;
    if (!booted.ok) throw booted.error;
    const hello = booted.hello;
    engineUp = true;
    ctx.engineUp = true;
    game.state = "start";
    say(`Engine ready: ${hello.engine}, protocol ${hello.protocol}, ${hello.cards} cards.`);
    // The card list (asked once) and the engine's own decks, for the screens before a duel.
    const [list, presets] = await Promise.all([engine.cardList(), engine.decks()]);
    art.listCards(list.cards);
    ctx.catalog = new Catalog(list.cards);
    ctx.presets = presets.decks;
    shell.ready();
    // Faces of the two decks load and reach the GPU while the start screen is up.
    const numbers = ["DON"];
    for (const deck of ["ST-01", "ST-02"]) {
      const got = await engine.request<"cards">({ op: "cards", deck });
      for (const r of got.cards) art.records.set(r.number, r);
      numbers.push(...got.cards.map((r) => r.number));
    }
    await art.preload(numbers);
    table.warm(numbers);
    warmed = true;
  } catch (e) {
    say("Could not start the engine: " + String(e instanceof Error ? e.message : e));
  }

  // ---- what the browser test reads: the state, the stats, and every control the screen offers ----
  const hook = {
    get state() { return game.state; },
    get engineUp() { return engineUp; },
    get seed() { return game.seed; },
    stats,
    get generic() { return game.presenter.generic; },
    renderer: app.renderer.name,
    get screen() { return shell.current; },
    get tableRenders() { return tableRenders; },
    get watchdog() { return watchdog !== 0; },
    get warmed() { return warmed; },
    get stateLog() { return stateLog; },
    get leftAt() { return leftAt; },
    get catalogReady() { return ctx.catalog !== null; },
    get tableView() { return playScreen.tableView; },
    // The shell as placed, in design points, for the screens' geometry audit: the boxes of the nameboard, the
    // column, the head row and the grid, every visible grid card, and any text cut by its own box.
    shellAudit() {
      const s = ui.stage.getBoundingClientRect();
      const box = (e: Element) => {
        const r = e.getBoundingClientRect();
        return { x: (r.left - s.left) / G.fit, y: (r.top - s.top) / G.fit, w: r.width / G.fit, h: r.height / G.fit };
      };
      const screen = document.querySelector<HTMLElement>(".screen:not([hidden])");
      if (!screen) return null;
      const one = (sel: string) => {
        const e = screen.querySelector(sel);
        return e && (e as HTMLElement).offsetParent !== null ? box(e) : null;
      };
      const scroller = screen.querySelector(".grid-scroller");
      const view = scroller ? box(scroller) : null;
      const cards = [...screen.querySelectorAll(".grid-row:not([hidden]) .cell:not([hidden])")].map((c) => ({ ...box(c), face: box(c.querySelector(".face") ?? c) }))
        .filter((c) => view && c.y + c.h > view.y && c.y < view.y + view.h);
      // Text wider than its own box (an ellipsis is a deliberate cut and is counted apart), and anything
      // outside the window; what sits in a scroll box counts only where the box shows it.
      const cut: string[] = [];
      let ellipsized = 0;
      for (const e of screen.querySelectorAll<HTMLElement>("button, .tag, .name, .facts, .title, .fact, h2, h3, h4, p, label, .count, .size, select, input, .verdict-stamp, li")) {
        if (e.offsetParent === null) continue;
        const cs = getComputedStyle(e);
        const r = box(e);
        const clip = e.closest(".grid-scroller, .deck-list, .rows, .pane, #collection-view");
        if (clip) {
          const c = box(clip);
          if (r.y + r.h <= c.y || r.y >= c.y + c.h) continue;
        }
        const name = `${e.tagName.toLowerCase()}.${e.className}: "${(e.textContent ?? "").slice(0, 40)}"`;
        if (cs.display !== "inline" && e.scrollWidth > e.clientWidth + 1) {
          if (cs.textOverflow === "ellipsis") ellipsized++;
          else cut.push("text wider than its box: " + name);
        }
        if (!clip && r.w > 0 && (r.x < -0.5 || r.y < -0.5 || r.x + r.w > G.W + 0.5 || r.y + r.h > G.H + 0.5)) cut.push("outside the window: " + name);
      }
      return {
        screen: screen.id, G: { W: G.W, H: G.H, fit: G.fit }, expect: shellBoxes(),
        board: one(".nameboard"), column: one(".column"), head: one(".head"), grid: view, centre: one(".centre"), right: one(".column.right"),
        doors: [...screen.querySelectorAll(".door")].map(box),
        cards, cut, ellipsized, nodes: document.getElementsByTagName("*").length,
      };
    },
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
    if (cfg.tour && watch) await tour(cfg, watch, game, ui, app, () => hook.offers(), store, transport);
    else if (cfg.autoplay !== null) await autoplay(cfg, game, ui, app, () => hook.offers());
  }
}

void main().catch((e: unknown) => {
  console.error("grandline: boot failed", e);
  const s = document.querySelector("#engine-status");
  if (s) s.textContent = "Could not start: " + String(e instanceof Error ? e.message : e);
});
