// The deck builder. The column is the deck's manifest: its name, the Leader, the engine's verdict stamped
// on it (LEGAL or DRAFT, with every problem in the engine's words), the cards with their counts (cost order)
// and the cost curve. Right of it the filter row and the card grid: the Leaders while none is chosen, then
// the cards of the Leader's colours, each with its count between - and +. The engine is asked after every
// change (debounced); the + stops at a card's copy limit only as a convenience: the verdict is the engine's.
import type { Catalog } from "../catalog";
import { CardGrid } from "../grid";
import { $, cardView, colorWords, el, plank, setFace, stamp, tag } from "../parts";
import type { DeckCheck, ListedCard } from "../protocol";
import { FilterBar, type Screen } from "../shell";
import { contentsKey, deckSize, deckText, draftOf, parseDeckText, type SavedDeck } from "../store";
import type { Ctx } from "./ctx";

const DECK_CATEGORIES = ["character", "event", "stage"] as const;
const MAX_CURVE = 10;

export class BuilderScreen implements Screen {
  readonly name = "builder";
  readonly el = $<HTMLDivElement>("#builder");
  private readonly column = $<HTMLElement>("#builder .manifest");
  private readonly nameInput = $<HTMLInputElement>("#deck-name");
  private readonly note = $<HTMLSpanElement>("#builder-note");
  private readonly pane = $<HTMLDivElement>("#builder .pane");
  private readonly bar: FilterBar;
  private readonly grid: CardGrid<ListedCard>;
  private deck: SavedDeck = { id: "", name: "", leader: null, cards: [], saved: "" };
  private counts = new Map<string, number>();
  private choosingLeader = true;
  private check: DeckCheck | null = null;
  private checkedKey = "";  // the contents the shown verdict is about
  private problemCards = new Set<string>();
  private wasLegal: boolean | null = null;
  private asked = 0;
  private timer = 0;
  dirty = false;
  onSaved: (d: SavedDeck) => void = () => {};

  constructor(private readonly ctx: Ctx) {
    this.bar = new FilterBar($("#builder-head"), "builder");
    this.bar.onChange = () => this.filter(true);
    this.grid = new CardGrid<ListedCard>($("#builder-grid"), {
      face: (c) => c.number,
      name: (c) => c.name,
      marks: (c) => (this.problemCards.has(c.number) ? "problem" : "") + (c.number === this.deck.leader ? " on" : ""),
      foot: (c, foot) => this.foot(c, foot),
      act: (c, act) => {
        if (act === "open") this.showCard(c);
        else if (act === "add") this.add(c.number, 1);
        else if (act === "remove") this.add(c.number, -1);
        else if (act === "leader") this.setLeader(c.number);
      },
    }, ctx.thumbs);
    this.nameInput.addEventListener("input", () => {
      this.deck.name = this.nameInput.value;
      this.touch(false);
    });
    $("#deck-save").addEventListener("click", () => void this.save());
    $("#deck-export").addEventListener("click", () => this.exportText());
    $("#deck-import").addEventListener("click", () => this.importText());
    this.column.addEventListener("click", (e) => {
      const t = e.target instanceof Element ? e.target.closest<HTMLElement>("[data-act]") : null;
      if (!t) return;
      const n = t.closest<HTMLElement>("[data-number]")?.dataset.number ?? "";
      if (t.dataset.act === "add") this.add(n, 1);
      else if (t.dataset.act === "remove") this.add(n, -1);
      else if (t.dataset.act === "change-leader") this.chooseLeader();
      else if (t.dataset.act === "open" && n) {
        const c = this.ctx.catalog?.byNumber.get(n);
        if (c) this.showCard(c);
      }
    });
  }

  // Opens a saved deck (a working copy), or a new one with no Leader.
  open(d: SavedDeck | null): void {
    const src = d ?? this.ctx.store.blank();
    this.deck = { ...src, cards: src.cards.map(([n, k]) => [n, k]) };
    this.counts = new Map(this.deck.cards);
    this.dirty = false;
    this.check = null;
    this.wasLegal = null;
    this.problemCards.clear();
    this.choosingLeader = !this.deck.leader;
    this.nameInput.value = this.deck.name;
    this.note.textContent = this.ctx.store.problem ? "Saving is off: the saved decks could not be read" : d ? "" : "Not saved yet";
    this.bar.clearWords();
    this.closePane();
    this.ctx.shell.show("builder");
    this.modeFilters();
    this.filter(true);
    this.renderManifest();
    this.askEngine(0);
  }

  enter(): void {
    this.grid.layout();
  }

  // The card list arrived: a builder opened before it fills now.
  ready(): void {
    if (!this.deck.id) return;
    this.modeFilters();
    this.filter(true);
    this.renderManifest();
    this.askEngine(0);
  }

  layout(): void {
    this.grid.layout();
  }

  escape(): boolean {
    if (this.closePane()) return true;
    if (this.choosingLeader && this.deck.leader) {
      this.choosingLeader = false;
      this.modeFilters();
      this.filter(true);
      this.renderManifest();
      return true;
    }
    return false;
  }

  back(): void {
    if (!this.dirty) {
      this.ctx.shell.show("decks");
      return;
    }
    void this.ctx.shell.ask(this.el, "Leave without saving your changes?", "Stay", "Leave").then((yes) => {
      if (yes) this.ctx.shell.show("decks");
    });
  }

  private get catalog(): Catalog | null {
    return this.ctx.catalog;
  }

  // The filter row's choices for what the grid holds now, and the Leader's colours as the starting colours.
  private modeFilters(): void {
    const cat = this.catalog;
    if (!cat) return;
    if (this.choosingLeader) {
      this.bar.options(["leader"], [], cat.sets);
      this.bar.setColors([]);
    } else {
      this.bar.options(DECK_CATEGORIES, cat.costs, cat.sets);
      this.bar.setColors(cat.byNumber.get(this.deck.leader ?? "")?.colors ?? []);
    }
  }

  private filter(toTop: boolean): void {
    const cat = this.catalog;
    if (!cat) return;
    const f = this.bar.value();
    const allowed: readonly string[] = this.choosingLeader ? ["leader"] : DECK_CATEGORIES;
    const shown = cat.filter(f, allowed);
    this.grid.setItems(shown, toTop);
    this.bar.shown(shown.length, cat.cards.filter((c) => allowed.includes(c.category)).length);
  }

  private foot(c: ListedCard, foot: HTMLElement): void {
    if (this.choosingLeader) {
      foot.replaceChildren(c.number === this.deck.leader ? tag("Leader") : plank("Choose", "small wide", "leader"));
      return;
    }
    const n = this.counts.get(c.number) ?? 0;
    const minus = plank("\u2212", "small step", "remove");
    minus.disabled = n === 0;
    minus.setAttribute("aria-label", "Remove one " + c.name);
    const plus = plank("+", "small step", "add");
    plus.disabled = c.copy_limit !== null && n >= c.copy_limit;
    plus.setAttribute("aria-label", "Add one " + c.name);
    const t = tag("", String(n), "in-deck" + (n ? "" : " none"));
    if (c.copy_limit !== null) t.append(document.createTextNode("/" + c.copy_limit));
    foot.replaceChildren(minus, t, plus);
  }

  private add(number: string, by: number): void {
    const c = this.catalog?.byNumber.get(number);
    if (!c) return;
    const n = Math.max(0, (this.counts.get(number) ?? 0) + by);
    // Conveniences on adding only (no Leader into the 50, nothing past the copy limit); removing is never held.
    if (by > 0 && (c.category === "leader" || (c.copy_limit !== null && n > c.copy_limit))) return;
    if (n === 0) this.counts.delete(number);
    else this.counts.set(number, n);
    this.deck.cards = this.sorted();
    this.touch(true);
  }

  private setLeader(number: string): void {
    this.deck.leader = number;
    this.choosingLeader = false;
    this.modeFilters();
    this.filter(true);
    this.touch(true);
  }

  private chooseLeader(): void {
    this.choosingLeader = true;
    this.closePane();
    this.modeFilters();
    this.filter(true);
    this.renderManifest();
  }

  private touch(ask: boolean): void {
    this.dirty = true;
    this.note.textContent = "Not saved";
    this.renderManifest();
    this.grid.refresh();
    if (ask) this.askEngine(150);
  }

  // The deck's cards in cost order (then number), as the list and the export show them.
  private sorted(): [string, number][] {
    const cost = (n: string) => this.catalog?.byNumber.get(n)?.cost ?? 99;
    return [...this.counts].sort(([a], [b]) => cost(a) - cost(b) || a.localeCompare(b));
  }

  private askEngine(delay: number): void {
    clearTimeout(this.timer);
    const ticket = ++this.asked;
    this.timer = window.setTimeout(() => {
      const key = contentsKey(this.deck);
      void this.ctx.checks.get(draftOf(this.deck)).then((v) => {
        if (ticket !== this.asked) return;
        this.check = v;
        this.checkedKey = key;
        this.problemCards = new Set(v.problems.flatMap((p) => p.cards));
        this.renderManifest();
        this.grid.refresh();
      }).catch((e: unknown) => {
        if (ticket !== this.asked) return;
        this.check = null;
        this.note.textContent = "The engine could not check the deck: " + String(e instanceof Error ? e.message : e);
      });
    }, delay);
  }

  private renderManifest(): void {
    const cat = this.catalog;
    const leader = this.deck.leader ? cat?.byNumber.get(this.deck.leader) : undefined;
    // the Leader
    const lb = $("#builder .leader-block");
    const pic = el("div", "pic" + (leader ? "" : " empty"));
    if (leader) {
      const img = el("img");
      setFace(img, leader.number, this.ctx.art, (n) => this.ctx.thumb(n), true);
      img.dataset.act = "open";
      pic.dataset.number = leader.number;
      pic.append(img);
    }
    const what = el("div", "what");
    if (leader) {
      what.append(el("span", "name", leader.name),
        el("span", "facts", `${colorWords(leader.colors)} · Life ${leader.life ?? "-"}${this.check ? ` · DON!! ${this.check.don}` : ""}`));
      const change = plank(this.choosingLeader ? "Choosing a Leader" : "Change Leader", "small", "change-leader");
      change.id = "change-leader";
      change.disabled = this.choosingLeader;
      what.append(change);
    } else {
      what.append(el("span", "name", "No Leader yet"), el("span", "facts", "Choose one from the grid: its colours set the cards you can add."));
    }
    lb.replaceChildren(pic, what);
    // the verdict
    const vb = $("#builder .verdict");
    const size = deckSize(this.deck);
    const s = stamp(this.check);
    s.id = "builder-stamp";
    if (this.check && this.wasLegal !== this.check.legal) {
      if (this.wasLegal !== null) s.classList.add("press");
      this.wasLegal = this.check.legal;
    }
    const count = el("span", "size");
    count.id = "builder-size";
    count.append(el("b", "", String(size)), document.createTextNode(this.check ? ` of ${this.check.needs} cards` : " cards"));
    const head = el("div", "verdict-head");
    head.append(s, count);
    const problems = el("ol", "problems");
    problems.id = "builder-problems";
    this.check?.problems.forEach((p, i) => {
      const li = el("li", "", p.message);
      li.dataset.code = p.code;
      li.value = i + 1;
      problems.append(li);
    });
    vb.replaceChildren(head, problems);
    vb.classList.toggle("legal", this.check?.legal === true);
    // the cards, cost order
    const list = $("#builder .rows");
    // Two cards may share a name (three different Leaders carry one name): those rows also show their number.
    const named = new Map<string, number>();
    for (const [n] of this.deck.cards) {
      const nm = cat?.byNumber.get(n)?.name ?? n;
      named.set(nm, (named.get(nm) ?? 0) + 1);
    }
    const rows = this.deck.cards.map(([n, k]) => {
      const c = cat?.byNumber.get(n);
      const li = el("li", "row" + (this.problemCards.has(n) ? " problem" : ""));
      li.dataset.number = n;
      const seal = el("span", "seal-cost", c?.cost !== null && c?.cost !== undefined ? String(c.cost) : "-");
      const name = el("span", "name");
      name.append(el("span", "nm", c?.name ?? n));
      name.dataset.act = "open";
      name.title = `${c?.name ?? n} (${n})`;
      if ((named.get(c?.name ?? n) ?? 0) > 1) name.append(el("span", "number", n));
      const minus = plank("\u2212", "small step", "remove");
      minus.setAttribute("aria-label", "Remove one " + (c?.name ?? n));
      const plus = plank("+", "small step", "add");
      plus.disabled = !!c && (c.category === "leader" || (c.copy_limit !== null && k >= c.copy_limit));
      plus.setAttribute("aria-label", "Add one " + (c?.name ?? n));
      li.append(seal, name, el("span", "count", "\u00d7" + k), minus, plus);
      return li;
    });
    list.replaceChildren(...(rows.length ? rows : [el("li", "empty-note", leader ? "No cards yet. Use + under a card in the grid." : "Choose a Leader first.")]));
    $("#builder .cards-head").textContent = `Cards (${size})`;
    // the cost curve
    const curve = $("#builder .curve");
    const by = new Array<number>(MAX_CURVE + 1).fill(0);
    for (const [n, k] of this.deck.cards) {
      const cost = cat?.byNumber.get(n)?.cost;
      if (cost !== null && cost !== undefined) by[Math.min(MAX_CURVE, Math.max(0, cost))] += k;
    }
    const top = Math.max(4, ...by);
    curve.replaceChildren(...by.map((k, cost) => {
      const col = el("div", "bar-col");
      col.title = `Cost ${cost}: ${k} card${k === 1 ? "" : "s"}`;
      const bar = el("div", "bar");
      bar.style.height = Math.round((k / top) * 48) + "px";
      col.append(el("span", "n", k ? String(k) : ""), bar, el("span", "c", String(cost)));
      return col;
    }));
  }

  private showCard(c: ListedCard): void {
    this.pane.replaceChildren(this.paneHead(c.name), cardView(c, this.ctx.art, (n) => this.ctx.thumb(n)));
    this.pane.hidden = false;
  }

  private paneHead(title: string): HTMLElement {
    const head = el("div", "pane-head");
    const close = plank("Close", "small");
    close.addEventListener("click", () => this.closePane());
    head.append(el("h3", "section", title), close);
    return head;
  }

  private closePane(): boolean {
    if (this.pane.hidden) return false;
    this.pane.hidden = true;
    this.pane.replaceChildren();
    return true;
  }

  private exportText(): void {
    const text = deckText(this.deck);
    const area = el("textarea", "field deck-text");
    area.readOnly = true;
    area.value = text;
    area.id = "deck-text";
    area.setAttribute("aria-label", "The deck as text");
    const hint = el("p", "note", "One line per card: copies, x, card number. The Leader is the first line.");
    this.pane.replaceChildren(this.paneHead("Export"), hint, area);
    this.pane.hidden = false;
    area.select();
    void navigator.clipboard?.writeText(text).then(() => { hint.textContent = "Copied. One line per card: copies, x, card number; the Leader first."; }).catch(() => undefined);
  }

  private importText(): void {
    const area = el("textarea", "field deck-text");
    area.id = "deck-text";
    area.placeholder = "1xOP01-001\n4xOP01-004\n...";
    area.setAttribute("aria-label", "Deck text to import");
    const msg = el("p", "note", "Paste one line per card (4xOP01-004). It replaces the deck's Leader and cards.");
    const use = plank("Use this list", "", "");
    use.id = "deck-import-use";
    use.addEventListener("click", () => {
      const cat = this.catalog;
      if (!cat) return;
      const got = parseDeckText(area.value, cat);
      const notes: string[] = [];
      if (got.unknown.length) notes.push("Not read (not a card line): " + got.unknown.slice(0, 6).join(", ") + (got.unknown.length > 6 ? "..." : ""));
      if (got.leaderLines.length > 1 || (got.leaderLines.length === 1 && !got.leader)) {
        notes.push(`Leader lines: ${got.leaderLines.join(", ")}. ${got.leader ? "The first written 1x is the Leader; the others" : "With no Leader line written 1x, they"} are in the deck as written, and the engine's check lists them.`);
      }
      if (notes.length) {
        msg.textContent = notes.join(" ");
        msg.classList.add("problem");
        if (!got.leader && got.cards.length === 0) return;
      }
      this.deck.leader = got.leader;
      this.counts = new Map(got.cards);
      this.deck.cards = this.sorted();
      this.choosingLeader = !this.deck.leader;
      this.modeFilters();
      this.filter(true);
      this.touch(true);
      if (!notes.length) this.closePane();
    });
    const acts = el("div", "pane-acts");
    acts.append(use);
    this.pane.replaceChildren(this.paneHead("Import"), msg, area, acts);
    this.pane.hidden = false;
    area.focus();
  }

  async save(): Promise<void> {
    this.deck.name = this.nameInput.value.trim() || this.ctx.store.freeName("New deck", this.deck.id);
    this.nameInput.value = this.deck.name;
    const written = this.snapshot();
    try {
      const saved = await this.ctx.store.put({ ...this.deck, cards: this.deck.cards.map(([n, k]) => [n, k]) });
      this.deck.saved = saved.saved;
      this.onSaved(saved);
      if (this.snapshot() !== written) {
        this.note.textContent = "Saved as it was; changed since, not saved";
        return;
      }
      this.dirty = false;
      const v = this.check && this.checkedKey === contentsKey(this.deck) ? this.check : null;
      this.note.textContent = !v ? "Saved (the engine is still checking it)" : v.legal ? "Saved" : "Saved as a draft: not playable until the engine calls it legal";
    } catch (e) {
      this.note.textContent = "Not saved: " + String(e instanceof Error ? e.message : e);
    }
  }

  // What a save writes: the name, the Leader and the cards.
  private snapshot(): string {
    return JSON.stringify([this.nameInput.value.trim() || this.deck.name, this.deck.leader, this.deck.cards]);
  }
}
