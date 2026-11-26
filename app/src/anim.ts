// What happened, shown in order from the event list: each event gets a short motion on the table and
// its line in the log; the table then settles on the engine's view. A click skips the rest.
import { CARD, DON_CARD, areaAnchor, sideOf, lifeSlot, leaderPos, type Point } from "./layout";
import type { GameEvent, Seat, View } from "./protocol";
import { layoutView, type Table, type Target } from "./table";
import { PHASE_WORDS, eventWords, type Names } from "./words";

const QUICK_REASONS = new Set(["life_setup", "deal", "mulligan", "don_phase", "draw"]);

export class Animator {
  private skipping = false;
  constructor(
    private readonly table: Table,
    private readonly names: Names,
    private readonly me: Seat,
    private readonly log: (line: string, cls?: string) => void,
    private readonly plate: (turn: number, phase: string, whose: string) => void,
    private readonly reveal: (title: string | null, numbers?: string[]) => void,
  ) {}

  skip(): void {
    this.skipping = true;
    this.table.skip();
  }

  private wait(ms: number): Promise<void> {
    if (this.skipping || ms <= 0) return Promise.resolve();
    const t = ms * this.table.speed;
    return new Promise((r) => setTimeout(r, t));
  }

  // Plays the events, then settles the table on the final view.
  // alive: false once the duel these events belong to was left; the rest is dropped, nothing more is drawn or logged.
  async play(events: GameEvent[], final: View, turnNow: { turn: number; phase: string; seat: Seat }, alive: () => boolean = () => true): Promise<void> {
    this.skipping = false;
    const targets = new Map<string, Target>();
    for (const e of events) {
      if (!alive()) return;
      const line = eventWords(e, this.names);
      if (line) this.log(line, e.kind === "turn_started" ? "turn" : e.kind === "game_over" ? "over" : "");
      await this.one(e, final, targets, turnNow);
    }
    await this.wait(60);
    this.reveal(null);
    if (!alive()) return;
    await this.table.settle(final, this.skipping ? 0 : 200);
    this.skipping = false;
  }

  private place(key: string, seat: Seat, area: string, number: string | null, fallback: Point, w: number): Target {
    const side = sideOf(seat, this.me);
    return {
      key, id: null, number, area, seat, side, x: fallback.x, y: fallback.y, rot: 0, w, z: 200,
      face: number ? { kind: "face", number } : { kind: "back" }, power: null, cost: null, don: 0, field: null,
    };
  }

  private async one(e: GameEvent, final: View, _t: Map<string, Target>, now: { turn: number; phase: string; seat: Seat }): Promise<void> {
    const t = this.table;
    const fast = this.skipping;
    switch (e.kind) {
      case "turn_started":
        now.turn = e.turn;
        now.seat = e.seat;
        this.plate(e.turn, now.phase, e.seat === this.me ? "Your turn" : "Opponent's turn");
        if (!fast) void t.banner(e.seat === this.me ? "Your turn" : "Opponent's turn", e.seat === this.me);
        return this.wait(320);
      case "phase_started":
        now.phase = PHASE_WORDS[e.phase] ?? e.phase;
        this.plate(now.turn, now.phase, now.seat === this.me ? "Your turn" : "Opponent's turn");
        return;
      case "card_moved": {
        const side = sideOf(e.seat, this.me);
        const key = e.card ? "c" + e.card.id : `t${e.seq}`;
        if (e.card) this.names.learn(e.card.id, e.card.number);
        const fin = e.card ? layoutTarget(final, key) : undefined;
        const lands = fin && fin.area === e.to;
        const from = t.pos(key) ?? areaAnchor(side, e.from);
        const to: Point & { rot?: number } = lands && fin ? { x: fin.x, y: fin.y, rot: fin.rot } : areaAnchor(side, e.to);
        const number = e.card?.number ?? null;
        const shape = lands && fin ? fin : this.place(key, e.seat, e.to, number, to, e.to === "cost_area" || e.to === "don_deck" ? DON_CARD.w : CARD.w);
        const temporary = !lands;
        const quick = QUICK_REASONS.has(e.reason);
        const flight = t.fly(key, { ...shape, face: number ? { kind: "face", number } : shape.face }, from, to, fast ? 0 : quick ? 220 : 300, temporary);
        if (quick) return this.wait(e.reason === "draw" ? 160 : 70);
        await flight;
        return;
      }
      case "card_rested":
        void t.rest("c" + e.card, true, fast ? 0 : 160);
        return this.wait(40);
      case "card_set_active":
        void t.rest("c" + e.card, false, fast ? 0 : 160);
        return this.wait(15);
      case "don_given": {
        const carrier = t.pos("c" + e.card);
        const tgt = layoutTarget(final, "c" + e.don);
        if (carrier && tgt) await t.fly("c" + e.don, tgt, null, tgt.area === "given_don" ? { x: tgt.x, y: tgt.y } : { x: carrier.x, y: carrier.y }, fast ? 0 : 240, false);
        return;
      }
      case "don_taken_back":
      case "don_returned":
        return this.wait(120);
      case "attack_declared": {
        const a = t.pos("c" + e.attacker), b = t.pos("c" + e.target);
        if (a && b) await t.attackLine(a, b, fast ? 0 : 220, "c" + e.target, "c" + e.attacker);
        return this.wait(200);
      }
      case "block_declared": {
        const a = t.pos("c" + e.attacker), b = t.pos("c" + e.blocker);
        if (a && b) await t.attackLine(a, b, fast ? 0 : 200, "c" + e.blocker, "c" + e.attacker);
        return this.wait(150);
      }
      case "counter_used": {
        const at = e.target !== null ? t.pos("c" + e.target) : null;
        if (at && e.power) void t.float(at, `+${e.power}`, "gain");
        this.names.learn(e.card.id, e.card.number);
        return this.wait(260);
      }
      case "battle_result": {
        const at = t.pos("c" + e.target);
        if (at) void t.float({ x: at.x, y: at.y - 20 }, `${e.attacker_power} against ${e.target_power}`, "info");
        return this.wait(320);
      }
      case "damage_dealt":
        void t.shake("c" + (e.seat === this.me ? final.you.leader.id : final.opponent.leader.id));
        return this.wait(80);
      case "life_lost": {
        const side = sideOf(e.seat, this.me);
        void t.float(lifeSlot(side, 0), "-1 LIFE", "loss");
        return this.wait(260);
      }
      case "knocked_out":
        this.names.learn(e.card.id, e.card.number);
        void t.float(t.pos("c" + e.card.id) ?? leaderPos(sideOf(e.seat, this.me)), "K.O.", "loss");
        await t.shake("c" + e.card.id, fast ? 0 : 280);
        return;
      case "battle_ended":
        t.clearBattle();
        return;
      case "power_changed":
        t.setPower("c" + e.card, e.power);
        return;
      case "card_played":
      case "event_activated":
      case "trigger_activated":
        this.names.learn(e.card.id, e.card.number);
        return this.wait(80);
      case "cards_revealed":
        for (const c of e.cards) this.names.learn(c.id, c.number);
        this.reveal(`${this.names.who(e.seat)} ${this.names.verb(e.seat, "reveal", "reveals")}`, e.cards.map((c) => c.number));
        return this.wait(1100);
      case "cards_looked_at":
        for (const c of e.cards ?? []) this.names.learn(c.id, c.number);
        if (e.cards && e.cards.length > 0) {
          this.reveal(`You look at ${e.cards.length} card${e.cards.length === 1 ? "" : "s"}`, e.cards.map((c) => c.number));
          return this.wait(900);
        }
        return this.wait(120);
      case "effect_started":
        if (e.card) this.names.learn(e.card.id, e.card.number);
        return this.wait(120);
      default:
        return;
    }
  }
}

const layoutCache = new WeakMap<View, Map<string, Target>>();
function layoutTarget(v: View, key: string): Target | undefined {
  let m = layoutCache.get(v);
  if (!m) {
    m = layoutView(v);
    layoutCache.set(v, m);
  }
  return m.get(key);
}
