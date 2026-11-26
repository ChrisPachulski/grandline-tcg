// Decks: the saved decks in the column (each with its Leader, colours and the engine's verdict) and, right
// of it, the chosen deck's planks (Open, Rename, Duplicate, Delete) over its cards in the card grid. New deck
// is in the nameboard. Rename and Delete ask in the nameboard first.
import { CardGrid } from "../grid";
import { $, cardView, deckRow, el, plank, tag } from "../parts";
import type { DeckCheck, ListedCard } from "../protocol";
import type { Screen } from "../shell";
import { contentsKey, deckSize, draftOf, type SavedDeck } from "../store";
import type { BuilderScreen } from "./builder";
import type { Ctx } from "./ctx";

interface Entry { card: ListedCard | null; number: string; count: number; leader: boolean }

export class DecksScreen implements Screen {
  readonly name = "decks";
  readonly el = $<HTMLDivElement>("#decks");
  private readonly list = $<HTMLDivElement>("#decks .deck-list");
  private readonly pane = $<HTMLDivElement>("#decks .pane");
  private readonly grid: CardGrid<Entry>;
  private readonly verdicts = new Map<string, DeckCheck>();  // by deck contents, never by id
  private readonly note = $<HTMLSpanElement>("#decks-note");
  selected: string | null = null;

  constructor(private readonly ctx: Ctx, private readonly builder: BuilderScreen) {
    this.grid = new CardGrid<Entry>($("#decks-grid"), {
      face: (e) => e.number,
      name: (e) => e.card?.name ?? e.number,
      foot: (e, foot) => foot.replaceChildren(e.leader ? tag("Leader") : tag("", "\u00d7" + e.count, "in-deck")),
      act: (e, act) => {
        if (act === "open" && e.card) this.showCard(e.card);
      },
    }, ctx.thumbs);
    const choose = (t: EventTarget | null) => {
      const row = t instanceof Element ? t.closest<HTMLElement>(".deck-row") : null;
      if (!row?.dataset.deck) return;
      this.selected = row.dataset.deck.slice(6);
      this.closePane();
      this.render();
    };
    this.list.addEventListener("click", (e) => choose(e.target));
    this.list.addEventListener("dblclick", () => this.openSelected());
    this.list.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        choose(e.target);
      }
    });
    $("#deck-new").addEventListener("click", () => builder.open(null));
    $("#deck-open").addEventListener("click", () => this.openSelected());
    $("#deck-rename").addEventListener("click", () => void this.rename());
    $("#deck-duplicate").addEventListener("click", () => void this.duplicate());
    $("#deck-delete").addEventListener("click", () => void this.remove());
  }

  private get deck(): SavedDeck | undefined {
    return this.selected ? this.ctx.store.get(this.selected) : undefined;
  }

  enter(): void {
    this.note.textContent = "";
    if (!this.deck) this.selected = [...this.ctx.store.decks].sort((a, b) => b.saved.localeCompare(a.saved))[0]?.id ?? null;
    this.closePane();
    this.render();
    void this.verify();
  }

  layout(): void {
    this.grid.layout();
  }

  ready(): void {
    this.render();
    void this.verify();
  }

  private verdictOf(d: SavedDeck): DeckCheck | undefined {
    return this.verdicts.get(contentsKey(d));
  }

  escape(): boolean {
    return this.closePane();
  }

  select(id: string): void {
    this.selected = id;
  }

  private async verify(): Promise<void> {
    if (!this.ctx.engineUp) return;
    await Promise.all(this.ctx.store.decks.map(async (d) => {
      const at = contentsKey(d);
      try {
        this.verdicts.set(at, await this.ctx.checks.get(draftOf(d)));
      } catch {
        this.verdicts.delete(at);
      }
    }));
    if (this.ctx.shell.current === "decks") this.render();
  }

  render(): void {
    const decks = [...this.ctx.store.decks].sort((a, b) => b.saved.localeCompare(a.saved));
    const cat = this.ctx.catalog;
    $("#decks .section").textContent = `Saved decks (${decks.length})`;
    const store = this.ctx.store;
    const warnings = [
      ...(store.problem ? [el("p", "problem store-problem", store.problem)] : []),
      ...(store.unreadable ? [el("p", "note store-kept", `${store.unreadable} entr${store.unreadable === 1 ? "y" : "ies"} in the saved decks file could not be read as a deck and ${store.unreadable === 1 ? "is" : "are"} kept in the file unchanged.`)] : []),
    ];
    this.list.replaceChildren(...warnings, ...(decks.length && cat
      ? decks.map((d) => deckRow({ key: "saved:" + d.id, name: d.name, leader: d.leader, size: deckSize(d), preset: false },
        this.verdictOf(d) ?? null, cat, this.ctx.art, (n) => this.ctx.thumb(n), d.id === this.selected))
      : [el("p", "empty-note", decks.length ? "Loading the cards..." : store.problem ? "" : "No saved decks yet. New deck starts one: choose a Leader, then add 50 cards.")]));
    const d = this.deck;
    for (const id of ["#deck-open", "#deck-rename", "#deck-duplicate", "#deck-delete"]) $<HTMLButtonElement>(id).disabled = !d;
    $("#deck-new").classList.toggle("primary", decks.length === 0);
    $("#deck-open").classList.toggle("primary", decks.length > 0);
    const v = d ? this.verdictOf(d) : undefined;
    const info = $("#decks-info");
    info.replaceChildren(...(d ? [tag("Cards", String(deckSize(d))), v ? (v.legal ? tag("Legal") : tag("Draft", `${v.problems.length} problem${v.problems.length === 1 ? "" : "s"}`)) : tag("Checking")] : []));
    const entries: Entry[] = d ? [
      ...(d.leader ? [{ card: cat?.byNumber.get(d.leader) ?? null, number: d.leader, count: 1, leader: true }] : []),
      ...d.cards.map(([n, k]) => ({ card: cat?.byNumber.get(n) ?? null, number: n, count: k, leader: false })),
    ] : [];
    this.grid.setItems(entries);
  }

  private openSelected(): void {
    const d = this.deck;
    if (d) this.builder.open(d);
  }

  private async rename(): Promise<void> {
    const d = this.deck;
    if (!d) return;
    const name = await this.ctx.shell.ask(this.el, "Rename the deck", "Cancel", "Rename", d.name);
    if (!name) return;
    await this.write(this.ctx.store.rename(d.id, this.ctx.store.freeName(name, d.id)), "Renamed", "Not renamed");
  }

  private async duplicate(): Promise<void> {
    const d = this.deck;
    if (!d) return;
    let copy: SavedDeck | null = null;
    await this.write(this.ctx.store.duplicate(d.id).then((c) => { copy = c; }), "Duplicated", "Not duplicated");
    if (copy) this.selected = (copy as SavedDeck).id;
    this.render();
    void this.verify();
  }

  private async remove(): Promise<void> {
    const d = this.deck;
    if (!d) return;
    const yes = await this.ctx.shell.ask(this.el, `Delete "${d.name}"? This cannot be undone.`, "Keep it", "Delete");
    if (!yes) return;
    if (await this.write(this.ctx.store.remove(d.id), "Deleted", "Not deleted")) this.selected = null;
    this.render();
  }

  // Waits for a store write and says how it went in the nameboard; the store changes nothing on a failure.
  private async write(p: Promise<unknown>, done: string, failed: string): Promise<boolean> {
    try {
      await p;
      this.note.textContent = done;
      this.note.classList.remove("failed");
      return true;
    } catch (e) {
      this.note.textContent = `${failed}: ${String(e instanceof Error ? e.message : e)}`;
      this.note.classList.add("failed");
      return false;
    } finally {
      this.render();
    }
  }

  private showCard(c: ListedCard): void {
    const head = el("div", "pane-head");
    const close = plank("Close", "small");
    close.addEventListener("click", () => this.closePane());
    head.append(el("h3", "section", c.name), close);
    this.pane.replaceChildren(head, cardView(c, this.ctx.art, (n) => this.ctx.thumb(n)));
    this.pane.hidden = false;
  }

  private closePane(): boolean {
    if (this.pane.hidden) return false;
    this.pane.hidden = true;
    this.pane.replaceChildren();
    return true;
  }
}
