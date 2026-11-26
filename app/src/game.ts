// One duel against the engine's AI: start, then answer the human seat's decisions until the game ends.
// After every answer and every AI move the events since the last one are shown in order, then the
// table settles on the engine's view. Nothing here knows a rule: the choices are the engine's.
import { Animator } from "./anim";
import type { CardArt } from "./cards";
import { EngineError, type Engine } from "./engine";
import { Presenter, type Pick } from "./present";
import {
  asAnswerable, isKnownEvent,
  type AiLevel, type DeckRef, type GameEvent, type GameResult, type Seat, type View, type WireDecision,
} from "./protocol";
import type { Table } from "./table";
import type { Ui } from "./ui";
import { Names, PHASE_WORDS, resultWords } from "./words";

export const ME: Seat = 1;
export const AI_SEAT: Seat = 2;

// checkDecks: the engine refuses a deck check_deck would not call legal (always, except test decks).
export interface GameOptions { decks: [DeckRef, DeckRef]; seed: number | null; first: Seat | null; level: AiLevel; checkDecks: boolean }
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
  private lastSeq = 0;
  private leave: (() => void) | null = null;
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
    this.leave?.();
  }

  async run(o: GameOptions): Promise<GameResult | null> {
    const left = new Promise<never>((_, reject) => { this.leave = () => reject(new Left()); });
    left.catch(() => {});
    const race = <T>(p: Promise<T>): Promise<T> => Promise.race([p, left]);
    const gen = ++this.gen;
    this.ui.clearLog();
    this.ui.setPlate(0, "Setup", "");
    this.ui.setSeed("");
    this.presenter.clear();
    this.set("thinking");
    this.ui.waiting("Setting up the table...");
    const started = await this.engine.start({ decks: o.decks, seats: ["human", "ai"], seed: o.seed ?? undefined, first: o.first, check_decks: o.checkDecks || undefined });
    this.game = started.game;
    this.seed = started.seed;
    this.lastSeq = 0;
    this.now = { turn: 0, phase: "Setup", seat: ME };
    this.ui.setSeed(`seed ${started.seed}`);
    const record = { seed: started.seed, result: null as GameResult | null, decisions: 0 };
    this.stats.games.push(record);
    try {
      await this.learnDecks(o.decks);
      const v0 = await this.engine.view(started.game, ME);
      await this.learn(v0, []);
      this.view = v0;
      await this.table.settle(v0, 0);
      this.platefromView(v0);
      let error = "";
      for (;;) {
        const d: WireDecision = await race(this.engine.decision(started.game, ME));
        if (d.kind === "waiting") {
          this.set("thinking");
          this.ui.waiting("The opponent is thinking...", "waiting_on" in d ? String(d.waiting_on) : "");
          await race(this.engine.ai(started.game, o.level));
          await race(this.sync(started.game, gen));
          continue;
        }
        await race(this.sync(started.game, gen));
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
          this.ui.waiting(resultWords(dd.result, ME));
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
          const tr = await race(this.engine.try(started.game, ME, d.decision, { answer: pick.answer }));
          if (!tr.accepted) {
            this.stats.tryRefused++;
            error = `Not allowed: ${tr.error?.message ?? "the engine refused it"}.`;
            continue;
          }
        }
        try {
          await race(this.engine.act(started.game, ME, d.decision, "check" in pick ? { answer: pick.answer } : { choice: pick.choice }));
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
        await this.engine.end(started.game).catch(() => undefined);
        return null;
      }
      this.fail(String(e instanceof Error ? e.message : e));
      throw e;
    } finally {
      this.leave = null;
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
    this.ui.setPlate(v.turn, this.now.phase, v.turn === 0 ? "" : v.active_seat === ME ? "Your turn" : "Opponent's turn");
  }

  private async learnDecks(decks: [DeckRef, DeckRef]): Promise<void> {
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
  private async sync(game: string, gen: number): Promise<void> {
    const alive = () => gen === this.gen;
    const ev = await this.engine.events(game, ME, this.lastSeq);
    if (!alive()) return;
    const v = await this.engine.view(game, ME);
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
