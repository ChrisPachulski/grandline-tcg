// Turns the engine's decision into controls: highlighted table cards, buttons, a pick tray, a card menu.
// Only what the engine listed is offered; an answer the screen builds step by step (a set, an order, a
// top/bottom split) offers only next steps that still lead to a listed choice. Where the engine capped
// the list (section 5), any complete answer is offered and the controller checks it with try first.
import type { Names } from "./words";
import { HINTS, decisionHeading, purposeWords } from "./words";
import type { Mark } from "./table";
import {
  CHOICE_CAPS,
  type AnyChoice, type Answer, type CardId, type CounterCardChoice, type MainChoice, type OptionCard, type View,
  type YourDecision,
} from "./protocol";

export type Pick = { choice: number; label: string } | { answer: Answer; label: string; check: true };

export interface Button { key: string; label: string; run: () => void; primary?: boolean; disabled?: boolean }
export interface TrayItem {
  key: string;
  number: string | null;                                               // face to show; null: a face-down card
  text?: string;                                                       // an effect or a mode, shown as words
  wide?: boolean;                                                      // words that need the column's whole width
  tag?: string;                                                        // its place in the answer so far
  on?: boolean;                                                        // chosen
  run?: () => void;                                                    // clicking the item (absent: not clickable now)
  buttons?: Button[];                                                  // per-item controls (top / bottom)
}
export interface Controls {
  kind: string;
  heading: string;
  text: string;
  hint: string;
  cards: Map<string, { mark: Mark; label: string; run: () => void }>;  // clickable table cards
  marks: Map<string, Mark>;                                            // shown, not clickable
  tags: Map<string, string>;
  buttons: Button[];
  tray: { title: string; items: TrayItem[] } | null;
  menu: { card: string; items: Button[] } | null;
  aimFrom: string | null;                                              // a card the pointer line starts from (aiming an attack or a DON!!)
}

const ck = (id: CardId | null | undefined): string => "c" + id;
const sameSet = (a: number[], b: number[]) => a.length === b.length && a.every((x) => b.includes(x));
const subset = (a: number[], b: number[]) => a.every((x) => b.includes(x));
const isPrefix = (p: number[], s: number[]) => p.length <= s.length && p.every((x, i) => s[i] === x);

export class Presenter {
  private d: YourDecision | null = null;
  private view: View | null = null;
  private resolve: ((p: Pick) => void) | null = null;
  controls: Controls | null = null;
  generic = 0;  // choices shown only as their verb (a do this client does not know)
  onChange: (c: Controls | null) => void = () => {};

  constructor(private readonly names: Names) {}

  present(d: YourDecision, view: View, error = ""): Promise<Pick> {
    this.d = d;
    this.view = view;
    return new Promise((resolve) => {
      this.resolve = resolve;
      this.build(error);
    });
  }

  clear(): void {
    this.d = null;
    this.resolve = null;
    this.controls = null;
    this.onChange(null);
  }

  private finish(p: Pick): void {
    const r = this.resolve;
    this.clear();
    r?.(p);
  }
  private choose(c: AnyChoice, label: string): void {
    this.finish({ choice: c.n, label });
  }

  clickCard(key: string): boolean {
    const hit = this.controls?.cards.get(key);
    if (!hit) return false;
    hit.run();
    return true;
  }
  cancel(): void {
    if (this.d) this.build("");
  }

  private base(heading: string, text = "", hint = ""): Controls {
    return {
      kind: this.d?.kind ?? "", heading, text, hint, cards: new Map(), marks: new Map(), tags: new Map(), buttons: [],
      tray: null, menu: null, aimFrom: null,
    };
  }
  private show(c: Controls): void {
    this.controls = c;
    this.onChange(c);
  }

  private build(error: string): void {
    const d = this.d;
    if (!d) return;
    const heading = decisionHeading(d, this.names);
    const text = "text" in d && typeof d.text === "string" ? d.text : "";
    const c = this.base(heading, text, (error ? error + " " : "") + (HINTS[d.kind] ?? ""));
    switch (d.kind) {
      case "first_player":
      case "mulligan":
      case "yes_no":
      case "trigger": {
        const words: Record<string, string> = {
          go_first: "Go first", go_second: "Go second", keep_hand: "Keep hand", redraw_hand: "Redraw hand", yes: "Yes",
          no: "No", use_trigger: "Use the [Trigger]", skip_trigger: "Skip it",
        };
        for (const ch of d.choices as AnyChoice[]) {
          const label = words[ch.do] ?? this.genericLabel(ch);
          c.buttons.push({ key: ch.do, label, run: () => this.choose(ch, label), primary: ch.n === 0 });
        }
        if (d.kind === "trigger") c.tray = { title: "The [Trigger] card", items: [{ key: "trigger", number: d.card.number }] };
        if (d.kind === "yes_no" && d.target !== undefined) c.marks.set(ck(d.target), "pick");
        if (d.kind === "yes_no" && d.source) c.marks.set(ck(d.source.id), "source");
        break;
      }
      case "main": { this.main(c); return; }
      case "block": {
        // Who attacks whom is the attack line on the table.
        for (const ch of d.choices) {
          if (ch.do === "block") {
            const label = `Block with ${this.names.card(ch.card)}`;
            c.cards.set(ck(ch.card), { mark: "act", label, run: () => this.choose(ch, label) });
          } else if (ch.do === "no_block") c.buttons.push({ key: "no_block", label: "Do not block", run: () => this.choose(ch, "No block"), primary: true });
          else this.genericButton(c, ch);
        }
        break;
      }
      case "counter": { this.counter(c, null); return; }
      case "pick_cards": { this.pickCards(c, []); return; }
      case "order": { this.order(c, []); return; }
      case "top_or_bottom": { this.topOrBottom(c, [], []); return; }
      case "pick_number": {
        const sorted = [...d.choices].sort((a, b) => a.value - b.value);
        for (const ch of sorted) c.buttons.push({ key: "n" + ch.value, label: String(ch.value), run: () => this.choose(ch, `Number ${ch.value}`) });
        break;
      }
      case "pick_modes": { this.pickModes(c, []); return; }
    }
    this.show(c);
  }

  private genericLabel(ch: AnyChoice): string {
    this.generic++;
    return String(ch.do).replace(/_/g, " ");
  }
  private genericButton(c: Controls, ch: AnyChoice): void {
    const label = this.genericLabel(ch);
    c.buttons.push({ key: "g" + ch.n, label, run: () => this.choose(ch, label) });
  }

  // ---- Main Phase ----------------------------------------------------------------------------------------

  private main(c: Controls): void {
    const d = this.d;
    if (!d || d.kind !== "main") return;
    const byCard = new Map<CardId, MainChoice[]>();
    const gives: MainChoice[] = [];
    for (const ch of d.choices) {
      if (ch.do === "end_turn") c.buttons.push({ key: "end_turn", label: "End turn", run: () => this.choose(ch, "End turn"), primary: true });
      else if (ch.do === "play_card" || ch.do === "activate_effect" || ch.do === "attack" || ch.do === "give_don") {
        byCard.set(ch.card, [...(byCard.get(ch.card) ?? []), ch]);
        if (ch.do === "give_don") gives.push(ch);
      } else this.genericButton(c, ch);
    }
    for (const [card, list] of byCard) {
      c.cards.set(ck(card), { mark: "act", label: `${list.map((ch) => ch.do).join("/")} ${this.names.card(card)}`, run: () => this.cardActions(card, list) });
    }
    // The newest active DON!! in the cost area (the one on top of the row) starts a give; the engine picks
    // which DON!! card goes, so one handle is enough and the row keeps one frame.
    if (gives.length > 0 && this.view) {
      const active = this.view.you.cost_area.filter((don) => !don.rested);
      const top = active[active.length - 1];
      if (top && !c.cards.has(ck(top.id))) c.cards.set(ck(top.id), { mark: "act", label: "Give 1 DON!!", run: () => this.giveMode() });
    }
    this.show(c);
  }

  private cardActions(card: CardId, list: MainChoice[]): void {
    const items: Button[] = [];
    const name = this.names.card(card);
    const attacks = list.filter((ch) => ch.do === "attack");
    for (const ch of list) {
      if (ch.do === "play_card") items.push({ key: "play", label: `Play ${name} (cost ${ch.cost})`, run: () => this.choose(ch, `Play ${name}`) });
      else if (ch.do === "activate_effect") items.push({ key: "act" + ch.n, label: `Activate: ${ch.text}`, run: () => this.choose(ch, `Activate ${name}`) });
      else if (ch.do === "give_don") items.push({ key: "give", label: `Give 1 DON!! to ${name}`, run: () => this.choose(ch, `Give DON!! to ${name}`) });
    }
    if (attacks.length > 0) items.unshift({ key: "attack", label: "Attack", run: () => this.attackMode(card) });
    if (items.length === 1) {
      items[0].run();
      return;
    }
    const c = this.base(`${name}: what will it do?`, "", "Choose an action, or Cancel.");
    c.marks.set(ck(card), "picked");
    c.menu = { card: ck(card), items };
    c.buttons.push({ key: "cancel", label: "Cancel", run: () => this.cancel() });
    this.show(c);
  }

  private attackMode(attacker: CardId): void {
    const d = this.d;
    if (!d || d.kind !== "main") return;
    const name = this.names.card(attacker);
    const c = this.base(`${name} attacks: choose the target`, "", "Click a card of the opponent's inside the white brackets to attack it, or Cancel.");
    c.marks.set(ck(attacker), "picked");
    c.aimFrom = ck(attacker);
    for (const ch of d.choices) {
      if (ch.do !== "attack" || ch.card !== attacker) continue;
      const label = `${name} attacks ${this.names.card(ch.target)}`;
      c.cards.set(ck(ch.target), { mark: "pick", label, run: () => this.choose(ch, label) });
    }
    c.buttons.push({ key: "cancel", label: "Cancel", run: () => this.cancel() });
    this.show(c);
  }

  private giveMode(): void {
    const d = this.d;
    if (!d || d.kind !== "main") return;
    const c = this.base("Give 1 DON!!: to which card?", "", "Click your Leader or a Character inside the white brackets, or Cancel.");
    for (const ch of d.choices) {
      if (ch.do !== "give_don") continue;
      const label = `Give 1 DON!! to ${this.names.card(ch.card)}`;
      c.cards.set(ck(ch.card), { mark: "pick", label, run: () => this.choose(ch, label) });
    }
    c.buttons.push({ key: "cancel", label: "Cancel", run: () => this.cancel() });
    this.show(c);
  }

  // ---- Counter Step --------------------------------------------------------------------------------------

  private counter(c: Controls, picked: CardId | null): void {
    const d = this.d;
    if (!d || d.kind !== "counter") return;
    const byCard = new Map<CardId, CounterCardChoice[]>();
    for (const ch of d.choices) {
      if (ch.do === "counter") byCard.set(ch.card, [...(byCard.get(ch.card) ?? []), ch]);
      else if (ch.do === "no_counter") {
        if (picked === null) c.buttons.push({ key: "no_counter", label: "No more counters", run: () => this.choose(ch, "No counter"), primary: true });
      } else this.genericButton(c, ch);
    }
    if (picked !== null) {
      const list = byCard.get(picked) ?? [];
      const name = this.names.card(picked);
      c.heading = `Counter with ${name}: which card gets it?`;
      c.hint = "Click your card inside the white brackets to give it the counter, or Cancel.";
      c.marks.set(ck(picked), "picked");
      for (const ch of list) {
        const label = `Counter with ${name} on ${this.names.card(ch.target)}`;
        if (ch.target !== undefined) c.cards.set(ck(ch.target), { mark: "pick", label, run: () => this.choose(ch, label) });
      }
      c.buttons.push({ key: "cancel", label: "Cancel", run: () => this.cancel() });
      this.show(c);
      return;
    }
    for (const [card, list] of byCard) {
      const name = this.names.card(card);
      const first = list[0];
      const label = `Counter with ${name}${first.counter ? ` (+${first.counter})` : ""}`;
      const run = list.length === 1 ? () => this.choose(first, label) : () => this.counter(this.base(c.heading, c.text, c.hint), card);
      c.cards.set(ck(card), { mark: "act", label, run });
    }
    this.show(c);
  }

  // ---- answers built step by step ------------------------------------------------------------------------

  private capped(): boolean {
    const d = this.d;
    if (!d) return false;
    const cap = CHOICE_CAPS[d.kind];
    return cap !== undefined && d.choices.length >= cap;
  }

  private optionItem(o: OptionCard, on: boolean, run: (() => void) | undefined, tag?: string): TrayItem {
    return { key: "o" + o.id, number: o.number, on, run, tag, text: o.number ? undefined : `face-down (${o.zone ?? "?"})` };
  }

  private pickCards(c: Controls, sel: CardId[]): void {
    const d = this.d;
    if (!d || d.kind !== "pick_cards") return;
    const capped = this.capped();
    const sets = d.choices.map((ch) => ch.cards);
    const canAdd = (id: CardId) =>
      capped ? sel.length < d.max : sets.some((s) => s.includes(id) && subset(sel, s) && !sel.includes(id));
    const toggle = (id: CardId) => () => this.pickCards(this.base(c.heading, c.text, c.hint),
      sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]);
    const items: TrayItem[] = [];
    for (const o of d.options) {
      const on = sel.includes(o.id);
      const run = on || canAdd(o.id) ? toggle(o.id) : undefined;
      items.push(this.optionItem(o, on, run));
      const key = ck(o.id);
      if (run) c.cards.set(key, { mark: on ? "picked" : "pick", label: `${on ? "Unpick" : "Pick"} ${this.names.num(o.number)}`, run });
      else if (on) c.marks.set(key, "picked");
    }
    if (d.source) c.marks.set(ck(d.source.id), c.marks.get(ck(d.source.id)) ?? "source");
    c.tray = { title: d.paying_cost ? "Pay the cost" : purposeWords(d.purpose) || "Choose", items };
    const match = d.choices.find((ch) => sameSet(ch.cards, sel));
    const label = sel.length === 0 ? "Choose none" : `Confirm (${sel.length})`;
    if (match) c.buttons.push({ key: "confirm", label, primary: true, run: () => this.choose(match, `Pick ${sel.map((i) => this.names.card(i)).join(", ") || "none"}`) });
    else if (capped && sel.length >= d.min && sel.length <= d.max) {
      c.buttons.push({ key: "confirm", label, primary: true, run: () => this.finish({ answer: { do: "pick_cards", cards: sel }, label: "Pick (checked)", check: true }) });
    } else c.buttons.push({ key: "confirm", label, primary: true, disabled: true, run: () => {} });
    if (sel.length > 0) c.buttons.push({ key: "clear", label: "Clear", run: () => this.pickCards(this.base(c.heading, c.text, c.hint), []) });
    this.show(c);
  }

  private order(c: Controls, seq: number[]): void {
    const d = this.d;
    if (!d || d.kind !== "order") return;
    const capped = this.capped();
    const orders = d.choices.map((ch) => ch.order);
    const items: { id: number; number: string | null; text?: string; card?: string }[] = d.effects
      ? d.effects.map((e) => ({ id: e.effect, number: null, text: e.text }))
      : (d.cards ?? []).map((o) => ({ id: o.id, number: o.number, card: ck(o.id) }));
    const total = items.length;
    const canNext = (id: number) =>
      !seq.includes(id) && (capped || orders.some((o) => isPrefix([...seq, id], o)));
    const tray: TrayItem[] = items.map((it) => {
      const at = seq.indexOf(it.id);
      const run = canNext(it.id) ? () => this.order(this.base(c.heading, c.text, c.hint), [...seq, it.id]) : undefined;
      if (run && it.card) c.cards.set(it.card, { mark: "pick", label: `Next: ${this.names.num(it.number)}`, run });
      if (at >= 0 && it.card) c.tags.set(it.card, String(at + 1));
      return { key: "i" + it.id, number: it.number, text: it.text, on: at >= 0, tag: at >= 0 ? String(at + 1) : undefined, run };
    });
    c.tray = { title: d.purpose === "effects" ? "Effects, first to last" : "Cards, first to last", items: tray };
    const match = d.choices.find((ch) => ch.order.length === seq.length && isPrefix(seq, ch.order));
    if (match && seq.length === total) c.buttons.push({ key: "confirm", label: "Confirm", primary: true, run: () => this.choose(match, "Order") });
    else if (capped && seq.length === total) {
      c.buttons.push({ key: "confirm", label: "Confirm", primary: true, run: () => this.finish({ answer: { do: "order", order: seq }, label: "Order (checked)", check: true }) });
    } else c.buttons.push({ key: "confirm", label: "Confirm", primary: true, disabled: true, run: () => {} });
    if (seq.length > 0) c.buttons.push({ key: "reset", label: "Start again", run: () => this.order(this.base(c.heading, c.text, c.hint), []) });
    this.show(c);
  }

  private topOrBottom(c: Controls, top: CardId[], bottom: CardId[]): void {
    const d = this.d;
    if (!d || d.kind !== "top_or_bottom") return;
    const capped = this.capped();
    const fits = (t: CardId[], b: CardId[]) => capped || d.choices.some((ch) => isPrefix(t, ch.top) && isPrefix(b, ch.bottom));
    const again = (t: CardId[], b: CardId[]) => () => this.topOrBottom(this.base(c.heading, c.text, c.hint), t, b);
    const items: TrayItem[] = d.cards.map((o) => {
      const ti = top.indexOf(o.id), bi = bottom.indexOf(o.id);
      const placed = ti >= 0 || bi >= 0;
      const tag = ti >= 0 ? `Top ${ti + 1}` : bi >= 0 ? `Bottom ${bi + 1}` : undefined;
      const buttons: Button[] = placed ? [] : [
        { key: "top", label: "Top", disabled: !fits([...top, o.id], bottom), run: again([...top, o.id], bottom) },
        { key: "bottom", label: "Bottom", disabled: !fits(top, [...bottom, o.id]), run: again(top, [...bottom, o.id]) },
      ];
      return { ...this.optionItem(o, placed, undefined, tag), buttons };
    });
    c.tray = { title: "Each card: top or bottom (first sent is nearest that end's top)", items };
    const done = top.length + bottom.length === d.cards.length;
    const match = d.choices.find((ch) => ch.top.length === top.length && ch.bottom.length === bottom.length && isPrefix(top, ch.top) && isPrefix(bottom, ch.bottom));
    if (done && match) c.buttons.push({ key: "confirm", label: "Confirm", primary: true, run: () => this.choose(match, "Top or bottom") });
    else if (done && capped) {
      c.buttons.push({ key: "confirm", label: "Confirm", primary: true, run: () => this.finish({ answer: { do: "top_or_bottom", top, bottom }, label: "Top or bottom (checked)", check: true }) });
    } else c.buttons.push({ key: "confirm", label: "Confirm", primary: true, disabled: true, run: () => {} });
    if (top.length + bottom.length > 0) c.buttons.push({ key: "reset", label: "Start again", run: again([], []) });
    this.show(c);
  }

  private pickModes(c: Controls, sel: number[]): void {
    const d = this.d;
    if (!d || d.kind !== "pick_modes") return;
    const sets = d.choices.map((ch) => ch.modes);
    const items: TrayItem[] = [];
    for (let m = 0; m < d.count; m++) {
      const on = sel.includes(m);
      const can = on || sets.some((s) => s.includes(m) && subset(sel, s));
      const run = can ? () => this.pickModes(this.base(c.heading, c.text, c.hint), on ? sel.filter((x) => x !== m) : [...sel, m]) : undefined;
      items.push({ key: "m" + m, number: null, text: d.mode_texts?.[m] ?? `Option ${m + 1}`, wide: !!d.mode_texts, on, run });
    }
    c.tray = { title: d.mode_texts ? (d.pick === 1 ? "Choose one" : `Choose ${d.pick}`) : "The options are in the card's text, in order", items };
    if (d.source) c.marks.set(ck(d.source.id), "source");
    const match = d.choices.find((ch) => sameSet(ch.modes, sel));
    if (match) c.buttons.push({ key: "confirm", label: "Confirm", primary: true, run: () => this.choose(match, d.mode_texts ? sel.map((m) => d.mode_texts?.[m] ?? "").join(" / ") : `Modes ${sel.map((m) => m + 1).join(", ")}`) });
    else c.buttons.push({ key: "confirm", label: "Confirm", primary: true, disabled: true, run: () => {} });
    this.show(c);
  }
}
