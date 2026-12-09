// One duel against the engine's AI: start, then answer the human seat's decisions until the game ends.
// After every answer and every AI move the events since the last one are shown in order, then the
// table settles on the engine's view. Nothing here knows a rule: the choices are the engine's.
import { Animator } from "./anim";
import type { CardArt } from "./cards";
import { EngineError, type Engine } from "./engine";
import { Presenter, type Pick } from "./present";
import {
  asAnswerable, isKnownEvent,
  type AiLevel, type DeckRef, type GameEvent, type GameResult, type Notify, type Seat, type View, type WireDecision,
} from "./protocol";
import type { Table } from "./table";
import type { Ui } from "./ui";
import { Names, PHASE_WORDS, resultWords } from "./words";

export const ME: Seat = 1;
export const AI_SEAT: Seat = 2;

// checkDecks: the engine refuses a deck check_deck would not call legal (always, except test decks).
export interface GameOptions { decks: [DeckRef, DeckRef]; seed: number | null; first: Seat | null; level: AiLevel; checkDecks: boolean }
export interface NetworkGameOptions { game: string; seed: number; seat: Seat; deck: DeckRef; opponentName: string; remoteEngine?: Engine }
export type ScreenState = "booting" | "start" | "animating" | "thinking" | "deciding" | "over" | "closed";

export interface Stats {
  presented: Record<string, number>;  // decisions the screen presented to the human seat, by kind
  refused: number;                    // act replies that were errors
  tryRefused: number;                 // built answers the engine's try did not accept
  checked: number;                    // built answers sent after try (the engine's list was capped)
  unpresentable: number;              // decisions the screen could not present
  errors: string[];
  games: { seed: number; result: GameResult | null; decisions: number }[];
}

class Left extends Error {}

export class Game {
  state: ScreenState = "start";
  readonly presenter: Presenter;
  readonly names: Names;
  readonly animator: Animator;
  view: View | null = null;
  game: string | null = null;
  seed = 0;
  seat: Seat = ME;
  private activeEngine: Engine;
  private lastSeq = 0;
  private leave: (() => void) | null = null;
  private wakeChange: (() => void) | null = null;
  private pendingChange = false;
  private gen = 0;  // the duel running now; work left over from a duel that was left checks it and stops
  private now = { turn: 0, phase: "Setup", seat: ME as Seat };
  onState: (s: ScreenState) => void = () => {};

  constructor(
    private readonly engine: Engine,
    private readonly art: CardArt,
    readonly table: Table,
    private readonly ui: Ui,
    readonly stats: Stats,
  ) {
    this.activeEngine = engine;
    this.names = new Names(art, ME);
    this.presenter = new Presenter(this.names);
    this.animator = new Animator(table, this.names, ME, (l, c) => ui.log(l, c), (t, p, w) => ui.setPlate(t, p, w),
      (title, numbers) => ui.showReveal(title, numbers));
  }

  private set(s: ScreenState): void {
    this.state = s;
    this.onState(s);
  }

  missingFaces(): Set<string> {
    return this.art.missing;
  }

  // Leaves a running game (its engine game is dropped).
  quitGame(): void {
    this.gen++;
    this.animator.skip();
    this.wakeChange?.();
    this.leave?.();
  }

  // Push notification from serve.py: wakes a network duel waiting on the remote seat's move.
  onNotify(note: Notify): void {
    if (note.notify === "changed" && "game" in note && note.game === this.game) {
      this.pendingChange = true;
      const wake = this.wakeChange;
      this.wakeChange = null;
      wake?.();
    } else if (note.notify === "table" && "table" in note && !note.table.open && this.game !== null) {
      this.quitGame();
    }
  }

  async run(o: GameOptions): Promise<GameResult | null> {
    const left = new Promise<never>((_, reject) => { this.leave = () => reject(new Left()); });
    left.catch(() => {});
    const race = <T>(p: Promise<T>): Promise<T> => Promise.race([p, left]);
    const gen = ++this.gen;
    this.activeEngine = this.engine;
    this.seat = ME;
    this.ui.clearLog();
    this.ui.setPlate(0, "Setup", "");
    this.ui.setSeed("");
    this.presenter.clear();
    this.set("thinking");
    this.ui.waiting("Setting up the table...");
    const started = await this.engine.start({ decks: o.decks, seats: ["human", "ai"], seed: o.seed ?? undefined, first: o.first, check_decks: o.checkDecks || undefined });
    return this.playLoop(started.game, started.seed, ME, o.decks, { kind: "ai", level: o.level }, gen, race, true);
  }

  async runNetwork(o: NetworkGameOptions): Promise<GameResult | null> {
    const left = new Promise<never>((_, reject) => { this.leave = () => reject(new Left()); });
    left.catch(() => {});
    const race = <T>(p: Promise<T>): Promise<T> => Promise.race([p, left]);
    const gen = ++this.gen;
    this.activeEngine = o.remoteEngine ?? this.engine;
    this.seat = o.seat;
    this.ui.clearLog();
    this.ui.setPlate(0, "Setup", "");
    this.ui.setSeed("");
    this.presenter.clear();
    this.set("thinking");
    this.ui.waiting("Setting up the table...");
    return this.playLoop(o.game, o.seed, o.seat, [o.deck], { kind: "network", opponentName: o.opponentName }, gen, race, false);
  }

  private waitForChange(): Promise<void> {
    if (this.pendingChange) {
      this.pendingChange = false;
      return Promise.resolve();
    }
    return new Promise<void>((resolve) => {
      const done = () => {
        clearTimeout(timer);
        if (this.wakeChange === done) this.wakeChange = null;
        this.pendingChange = false;
        resolve();
      };
      const timer = setTimeout(done, 1000);
      this.wakeChange = done;
    });
  }

  private async playLoop(
    gameId: string,
    seed: number,
    seat: Seat,
    decks: DeckRef[],
    mode: { kind: "ai"; level: AiLevel } | { kind: "network"; opponentName: string },
    gen: number,
    race: <T>(p: Promise<T>) => Promise<T>,
    endOnLeave: boolean,
  ): Promise<GameResult | null> {
    this.game = gameId;
    this.seed = seed;
    this.names.me = seat;
    this.animator.me = seat;
    this.lastSeq = 0;
    this.pendingChange = false;
    this.now = { turn: 0, phase: "Setup", seat };
    this.ui.setSeed(seed ? `seed ${seed}` : "network table");
    const record = { seed, result: null as GameResult | null, decisions: 0 };
    this.stats.games.push(record);
    try {
      await this.learnDecks(decks);
      const v0 = await this.activeEngine.view(gameId, seat);
      await this.learn(v0, []);
      this.view = v0;
      await this.table.settle(v0, 0);
      this.platefromView(v0);
      let error = "";
      for (;;) {
        this.pendingChange = false;
        const d: WireDecision = await race(this.activeEngine.decision(gameId, seat));
        if (d.kind === "waiting") {
          this.set("thinking");
          if (mode.kind === "ai") {
            this.ui.waiting("The opponent is thinking...", "waiting_on" in d ? String(d.waiting_on) : "");
            await race(this.activeEngine.ai(gameId, mode.level));
          } else {
            this.ui.waiting(`Waiting for ${mode.opponentName}...`, "waiting_on" in d ? String(d.waiting_on) : "");
            await race(this.waitForChange());
          }
          await race(this.sync(gameId, seat, gen));
          continue;
        }
        await race(this.sync(gameId, seat, gen));
        const known = asAnswerable(d);
        if (!known) {
          this.stats.unpresentable++;
          this.fail(`this screen cannot present a "${d.kind}" decision`);
          return null;
        }
        if (known.kind === "game_over") {
          const dd = known;
          record.result = dd.result;
          this.set("over");
          this.ui.waiting(resultWords(dd.result, seat));
          return dd.result;
        }
        const view = this.view;
        if (!view) throw new Error("no view");
        this.stats.presented[known.kind] = (this.stats.presented[known.kind] ?? 0) + 1;
        record.decisions++;
        this.set("deciding");
        const pick: Pick = await race(this.presenter.present(known, view, error));
        error = "";
        this.set("thinking");
        if ("check" in pick) {
          this.stats.checked++;
          const tr = await race(this.activeEngine.try(gameId, seat, d.decision, { answer: pick.answer }));
          if (!tr.accepted) {
            this.stats.tryRefused++;
            error = `Not allowed: ${tr.error?.message ?? "the engine refused it"}.`;
            continue;
          }
        }
        try {
          await race(this.activeEngine.act(gameId, seat, d.decision, "check" in pick ? { answer: pick.answer } : { choice: pick.choice }));
        } catch (e) {
          if (!(e instanceof EngineError)) throw e;
          this.stats.refused++;
          this.fail(`the engine refused "${pick.label}": ${e.message}`);
          error = `Refused: ${e.message}.`;
        }
      }
    } catch (e) {
      if (e instanceof Left) {
        this.presenter.clear();
        if (endOnLeave) await this.activeEngine.end(gameId).catch(() => undefined);
        return null;
      }
      this.fail(String(e instanceof Error ? e.message : e));
      throw e;
    } finally {
      this.leave = null;
      this.wakeChange = null;
    }
  }

  private fail(msg: string): void {
    this.stats.errors.push(msg);
    console.error("grandline:", msg);
    this.ui.log("Problem: " + msg, "problem");
  }

  private platefromView(v: View): void {
    this.now.turn = v.turn;
    this.now.phase = PHASE_WORDS[v.phase] ?? v.phase;
    this.now.seat = v.active_seat;
    this.ui.setPlate(v.turn, this.now.phase, v.turn === 0 ? "" : v.active_seat === this.seat ? "Your turn" : "Opponent's turn");
  }

  private async learnDecks(decks: DeckRef[]): Promise<void> {
    const numbers: string[] = [];
    for (const d of decks) {
      if (typeof d === "string") {
        const got = await this.engine.request<"cards">({ op: "cards", deck: d });
        for (const r of got.cards) this.art.records.set(r.number, r);
        numbers.push(...got.cards.map((r) => r.number));
      } else {
        const ns = [d.leader, ...d.cards.map((c) => (typeof c === "string" ? c : c[0]))];
        await this.art.ensure(this.engine, ns);
        numbers.push(...ns);
      }
    }
    void this.art.preload([...numbers, "DON"]);
  }

  // Card records for every number in a view or events, and the names of the cards it shows.
  private async learn(v: View, events: GameEvent[]): Promise<void> {
    const nums: (string | null)[] = [];
    for (const s of [v.you, v.opponent]) {
      const shown = [s.leader, ...s.character_area, ...s.stage_area, ...s.trash, ...s.resolving, ...(s.hand ?? [])];
      for (const c of shown) {
        nums.push(c.number);
        this.names.learn(c.id, c.number);
      }
      for (const c of s.life) if (c.face_up) {
        nums.push(c.number);
        this.names.learn(c.id, c.number);
      }
    }
    for (const e of events) {
      const card = "card" in e ? e.card : null;
      if (card && typeof card === "object") nums.push(card.number);
      if (e.kind === "cards_revealed") nums.push(...e.cards.map((c) => c.number));
      if (e.kind === "cards_looked_at") nums.push(...(e.cards ?? []).map((c) => c.number));
    }
    await this.art.ensure(this.engine, nums);
  }

  // A sync still pending when its duel is left touches nothing afterwards: after every wait it checks that
  // its duel (gen) is still the one running.
  private async sync(game: string, seat: Seat, gen: number): Promise<void> {
    const alive = () => gen === this.gen;
    const ev = await this.activeEngine.events(game, seat, this.lastSeq);
    if (!alive()) return;
    const v = await this.activeEngine.view(game, seat);
    if (!alive()) return;
    this.lastSeq = ev.seq;
    const known = ev.events.filter(isKnownEvent);
    await this.learn(v, known);
    if (!alive()) return;
    if (known.length === 0 && this.view && this.view.seq === v.seq) {
      this.view = v;
      return;
    }
    this.set("animating");
    await this.animator.play(known, v, this.now, alive);
    if (!alive()) return;
    this.view = v;
    this.platefromView(v);
  }
}
