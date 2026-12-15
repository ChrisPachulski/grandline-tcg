// The collection: every card available for play. The column is the card view (the large face, its text and facts);
// right of it the filter row (words, colours, category, cost, set, sort, how many show) over the card grid.
// A click on a face reads that card in the column.
import { CardGrid } from "../grid";
import { $, cardView, el, tag } from "../parts";
import type { ListedCard } from "../protocol";
import { FilterBar, type Screen } from "../shell";
import type { Ctx } from "./ctx";

export class CollectionScreen implements Screen {
  readonly name = "collection";
  readonly el = $<HTMLDivElement>("#collection");
  private readonly view = $<HTMLElement>("#collection-view");
  readonly bar: FilterBar;
  readonly grid: CardGrid<ListedCard>;
  private shown: ListedCard[] = [];
  private reading: string | null = null;
  private filled = false;

  constructor(private readonly ctx: Ctx) {
    this.bar = new FilterBar($("#collection-head"), "collection");
    this.bar.onChange = () => this.filter();
    this.grid = new CardGrid<ListedCard>($("#collection-grid"), {
      face: (c) => c.number,
      name: (c) => c.name,
      marks: (c) => (c.number === this.reading ? "on" : ""),
      foot: (c, foot) => foot.replaceChildren(tag(c.number, "", c.banned ? "banned" : "")),
      act: (c, act) => {
        if (act === "open") this.read(c);
      },
    }, ctx.thumbs);
  }

  enter(): void {
    if (!this.filled) this.fill();
    else this.grid.layout();
  }

  layout(): void {
    this.grid.layout();
  }

  ready(): void {
    this.fill();
  }

  // Called when the card list arrives (and on first entry).
  fill(): void {
    const cat = this.ctx.catalog;
    if (!cat) {
      this.view.replaceChildren(el("p", "empty-note", "Loading the cards..."));
      return;
    }
    this.filled = true;
    this.bar.options(["leader", "character", "event", "stage"], cat.costs, cat.sets);
    this.filter();
  }

  private filter(): void {
    const cat = this.ctx.catalog;
    if (!cat) return;
    this.shown = cat.filter(this.bar.value());
    this.grid.setItems(this.shown);
    this.bar.shown(this.shown.length, cat.cards.length);
    if (!this.shown.some((c) => c.number === this.reading)) this.read(this.shown[0] ?? null);
  }

  read(c: ListedCard | null): void {
    this.reading = c?.number ?? null;
    this.view.replaceChildren(c ? cardView(c, this.ctx.art, (n) => this.ctx.thumb(n)) : el("p", "empty-note", "No card matches these filters."));
    this.grid.refresh();
  }
}
