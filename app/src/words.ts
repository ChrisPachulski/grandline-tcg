// What happened and what is asked, in plain words. Names come from the card records; a card the seat
// may not see is "a face-down card". Kinds and reasons this client does not know get a neutral line.
import type { CardArt } from "./cards";
import type { Area, CardId, GameEvent, GameResult, Seat, YourDecision } from "./protocol";

export class Names {
  private byId = new Map<CardId, string>();
  constructor(private readonly art: CardArt, public me: Seat) {}
  learn(id: CardId, number: string | null): void {
    if (number) this.byId.set(id, number);
  }
  numberOf(id: CardId | null | undefined): string | null {
    return id === null || id === undefined ? null : this.byId.get(id) ?? null;
  }
  card(id: CardId | null | undefined): string {
    const n = this.numberOf(id);
    return n ? this.art.name(n) : "a card";
  }
  num(number: string | null): string {
    return this.art.name(number);
  }
  who(seat: Seat | null | undefined): string {
    return seat === this.me ? "You" : "The opponent";
  }
  whose(seat: Seat | null | undefined): string {
    return seat === this.me ? "your" : "the opponent's";
  }
  verb(seat: Seat | null | undefined, you: string, they: string): string {
    return seat === this.me ? you : they;
  }
}

const AREA_WORDS: Record<string, string> = {
  deck: "deck", hand: "hand", trash: "trash", life: "Life", leader_area: "Leader area", character_area: "Character area",
  stage_area: "Stage area", cost_area: "cost area", don_deck: "DON!! deck", given_don: "a card", resolving: "play",
};
export const areaWords = (a: Area): string => AREA_WORDS[a] ?? a.replace(/_/g, " ");

export const PHASE_WORDS: Record<string, string> = {
  setup: "Setup", mulligan: "Mulligan", refresh: "Refresh Phase", draw: "Draw Phase", don: "DON!! Phase",
  main: "Main Phase", end: "End Phase", game_over: "Game over",
};

const REASON_WORDS: Record<string, string> = {
  ko: "K.O.", counter: "as a counter", trigger: "for its [Trigger]", life: "from Life", rule_trash: "by rule",
};

export function resultWords(r: GameResult, me: Seat): string {
  const reason = r.reason === "life" ? "Life ran out" : r.reason === "deck" || r.reason === "deck_out" ? "a deck ran out" : r.reason;
  if (r.draw || r.winner === 0) return `A draw (${reason})`;
  return r.winner === me ? `You win (${reason})` : `You lose (${reason})`;
}

// One event as a log line, or null for events that only move things on the table.
export function eventWords(e: GameEvent, n: Names): string | null {
  switch (e.kind) {
    case "game_started": return "The game begins.";
    case "mulligan": return `${n.who(e.seat)} ${e.redraw ? n.verb(e.seat, "redraw", "redraws") : n.verb(e.seat, "keep", "keeps")} ${n.verb(e.seat, "your", "their")} opening hand.`;
    case "turn_started": return `Turn ${e.turn}: ${e.seat === n.me ? "your turn" : "the opponent's turn"}.`;
    case "phase_started": return null;
    case "card_moved": {
      if (e.reason === "play" || e.reason === "ko" || e.reason === "life_setup") return null;
      const name = e.card ? n.num(e.card.number) : "a card";
      if (e.reason === "draw") return `${n.who(e.seat)} ${n.verb(e.seat, "draw", "draws")} ${name}.`;
      if (e.reason === "don_phase") return `${n.who(e.seat)} ${n.verb(e.seat, "add", "adds")} 1 DON!! to the cost area.`;
      if (e.reason === "deal") return null;
      if (e.reason === "mulligan") return null;
      if (e.from === "life" && e.to === "hand") return `${n.who(e.seat)} ${n.verb(e.seat, "take", "takes")} ${name} from Life into hand.`;
      const why = REASON_WORDS[e.reason] ? ` (${REASON_WORDS[e.reason]})` : "";
      return `${name} moves from ${n.whose(e.seat)} ${areaWords(e.from)} to ${areaWords(e.to)}${why}.`;
    }
    case "card_played": return `${n.who(e.seat)} ${n.verb(e.seat, "play", "plays")} ${n.num(e.card.number)}${e.by_effect ? " by an effect" : ""}.`;
    case "event_activated": return `${n.who(e.seat)} ${n.verb(e.seat, "activate", "activates")} the Event ${n.num(e.card.number)}.`;
    case "trigger_activated": return `${n.num(e.card.number)}: its [Trigger] activates.`;
    case "effect_started": return e.card ? `${n.num(e.card.number)}: ${e.text}` : null;
    case "effect_ended": return null;
    case "card_rested": return null;
    case "card_set_active": return null;
    case "don_given": return `${n.who(e.seat)} ${n.verb(e.seat, "give", "gives")} 1 DON!! to ${n.card(e.card)}.`;
    case "don_taken_back": return `1 DON!! goes back from ${n.card(e.card)} to the cost area.`;
    case "don_returned": return `${e.count} DON!! ${e.count === 1 ? "goes" : "go"} back to ${n.whose(e.seat)} DON!! deck.`;
    case "attack_declared": return `${n.card(e.attacker)} attacks ${n.card(e.target)}.`;
    case "block_declared": return `${n.card(e.blocker)} blocks.`;
    case "counter_used": return `${n.who(e.seat)} ${n.verb(e.seat, "counter", "counters")} with ${n.num(e.card.number)}${e.power ? ` (+${e.power} to ${n.card(e.target)})` : ""}.`;
    case "battle_step": return null;
    case "battle_result": return `${n.card(e.attacker)} ${e.attacker_power} against ${n.card(e.target)} ${e.target_power}: the attack ${e.attacker_won ? "succeeds" : "fails"}.`;
    case "damage_dealt": return null;
    case "life_lost": return `${n.who(e.seat)} ${n.verb(e.seat, "lose", "loses")} a Life card (${e.life_count} left).`;
    case "knocked_out": return `${n.num(e.card.number)} is K.O.'d.`;
    case "battle_ended": return null;
    case "power_changed": return null;
    case "cards_revealed": return `${n.who(e.seat)} ${n.verb(e.seat, "reveal", "reveals")} ${e.cards.map((c) => n.num(c.number)).join(", ")}.`;
    case "cards_looked_at": return `${n.who(e.seat)} ${n.verb(e.seat, "look", "looks")} at ${e.count} card${e.count === 1 ? "" : "s"}${e.cards ? ": " + e.cards.map((c) => n.num(c.number)).join(", ") : ""}.`;
    case "deck_shuffled": return `${n.who(e.seat) === "You" ? "Your" : "The opponent's"} deck is shuffled.`;
    case "life_card_turned": return `A Life card of ${n.whose(e.seat)} is turned face-${e.face_up ? "up" : "down"}.`;
    case "replacement_applied": return `A replacement effect applies (${e.process}).`;
    case "game_over": return `Game over: ${resultWords({ winner: e.winner, draw: e.draw, reason: e.reason }, n.me)}.`;
    case "engine_note": return null;
  }
}

const PURPOSE_WORDS: Record<string, string> = {
  target: "Choose the target", ko: "Choose what to K.O.", discard: "Choose cards to trash from your hand",
  don_minus: "Choose DON!! to return (DON!! -1)", don_give: "Choose who gets the DON!!", life: "Life cards",
  optional_effect: "Use this effect?", optional_cost: "Pay this cost?", trash_for_sixth: "Your Character area is full: choose one to trash",
  whose_cards: "Whose cards?", hidden_pick: "Choose a face-down card", bottom: "Order them for the bottom of the deck",
  look: "How many to look at?", mode: "Choose one", effects: "Order the effects",
};
export const purposeWords = (p: string | null | undefined): string => (p ? PURPOSE_WORDS[p] ?? p.replace(/_/g, " ") : "");

// The prompt's heading for a decision.
export function decisionHeading(d: YourDecision, n: Names): string {
  switch (d.kind) {
    case "first_player": return "You won the roll: go first or second?";
    case "mulligan": return "Keep this opening hand, or redraw it once?";
    case "main": return "Your Main Phase";
    case "block": return `${n.card(d.attacker)} attacks ${n.card(d.target)}: block?`;
    case "counter": return `${n.card(d.attacker)} attacks ${n.card(d.target)}: counter?`;
    case "pick_cards": {
      const range = d.min === d.max ? `${d.min}` : d.min === 0 ? `up to ${d.max}` : `${d.min} to ${d.max}`;
      return `${purposeWords(d.purpose) || "Choose cards"} (${range})`;
    }
    case "order": return purposeWords(d.purpose) || "Put them in order";
    case "top_or_bottom": return d.one_end_for_all ? "Top or bottom (all to one end)" : "Top or bottom";
    case "pick_number": return `${purposeWords(d.purpose) || "Choose a number"} (${d.min} to ${d.max})`;
    case "pick_modes": return `Choose ${d.pick} of ${d.count}`;
    case "yes_no": return purposeWords(d.purpose) || "Yes or no?";
    case "trigger": return "A [Trigger] from your Life: use it?";
  }
}

export const HINTS: Record<string, string> = {
  main: "Cards in an ochre frame may act: click a hand card to play it, your Leader or a Character to attack or use it, an active DON!! to give it.",
  block: "Click a Character in an ochre frame to block with it.",
  counter: "Click a hand card in an ochre frame to use its counter.",
  pick_cards: "Click the cards inside the white brackets to choose them (a red tack marks each one chosen), then Confirm.",
  order: "Click the cards in order, first to last, then Confirm.",
  top_or_bottom: "Send each card to the top or the bottom, then Confirm.",
};
