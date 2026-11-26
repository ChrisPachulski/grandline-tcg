// The one card grid (collection, deck builder, saved decks). Fixed cells: the duel's card (112 x 157) with a
// 30-point foot strip 6 under it, 12 apart in a row and 10 between rows, as many columns as the shell gives.
// Virtual: only the rows near the viewport are in the DOM, recycled as it scrolls, and a row's thumbnails
// load when the row is placed. Clicks are read once at the scroll box: the face opens the card, controls in
// the foot carry data-act.
import { CARD, GRID_CELL, SHELL, shellBoxes } from "./layout";

export interface GridSpec<T> {
  face(item: T): string;                   // the card number whose thumbnail is the face
  name(item: T): string;                   // the face's alternative text
  foot(item: T, foot: HTMLElement): void;  // fills the strip under the face
  act(item: T, act: string): void;         // "open" for the face, else the foot control's data-act
  marks?(item: T): string;                 // extra classes on the cell ("on", "problem")
}
export interface Thumbs {
  thumb(number: string): string;
  fallback(number: string): Promise<string>;
}

const PITCH_X = CARD.w + SHELL.colGap;       // 124
const PITCH_Y = GRID_CELL.h + SHELL.rowGap;  // 203
const OVERSCAN = 2;

interface Cell { el: HTMLDivElement; img: HTMLImageElement; foot: HTMLDivElement; face: string }
interface Row { el: HTMLDivElement; cells: Cell[]; index: number }

export class CardGrid<T> {
  readonly scroller: HTMLDivElement;
  private readonly sizer: HTMLDivElement;
  private items: readonly T[] = [];
  private cols = 0;
  private live = new Map<number, Row>();
  private free: Row[] = [];
  private queued = false;

  constructor(host: HTMLElement, private readonly spec: GridSpec<T>, private readonly thumbs: Thumbs) {
    this.scroller = document.createElement("div");
    this.scroller.className = "grid-scroller";
    this.sizer = document.createElement("div");
    this.sizer.className = "grid-sizer";
    this.scroller.append(this.sizer);
    host.append(this.scroller);
    this.scroller.addEventListener("scroll", () => this.queue(), { passive: true });
    this.scroller.addEventListener("click", (e) => this.click(e.target));
    this.scroller.addEventListener("keydown", (e) => {
      if ((e.key === "Enter" || e.key === " ") && e.target instanceof HTMLImageElement) {
        e.preventDefault();
        this.click(e.target);
      }
    });
  }

  get count(): number {
    return this.items.length;
  }

  setItems(items: readonly T[], toTop = true): void {
    this.items = items;
    if (toTop) this.scroller.scrollTop = 0;
    this.layout();
  }

  // After a resize (the column count comes from the shell) or new items.
  layout(): void {
    const cols = shellBoxes().cols;
    if (cols !== this.cols) {
      this.cols = cols;
      for (const r of [...this.live.values(), ...this.free]) r.el.remove();
      this.live.clear();
      this.free = [];
    }
    const rows = Math.ceil(this.items.length / this.cols);
    this.sizer.style.height = (rows ? rows * PITCH_Y - SHELL.rowGap : 0) + "px";
    this.render(true);
  }

  // Refills the rows in the DOM (counts or marks changed).
  refresh(): void {
    this.render(true);
  }

  // Rows in the DOM now, for the test's node bound.
  rowsLive(): number {
    return this.live.size;
  }

  private click(target: EventTarget | null): void {
    if (!(target instanceof Element)) return;
    const control = target.closest<HTMLElement>("[data-act]");
    const cell = target.closest<HTMLElement>(".cell");
    if (!control || !cell || (control instanceof HTMLButtonElement && control.disabled)) return;
    const item = this.items[Number(cell.dataset.item)];
    if (item !== undefined) this.spec.act(item, control.dataset.act ?? "");
  }

  private queue(): void {
    if (this.queued) return;
    this.queued = true;
    requestAnimationFrame(() => {
      this.queued = false;
      this.render(false);
    });
  }

  private render(all: boolean): void {
    const top = this.scroller.scrollTop;
    const h = this.scroller.clientHeight;
    const rows = Math.ceil(this.items.length / this.cols);
    const first = Math.max(0, Math.floor(top / PITCH_Y) - OVERSCAN);
    const last = Math.min(rows - 1, Math.floor((top + h) / PITCH_Y) + OVERSCAN);
    for (const [i, r] of this.live) {
      if (i < first || i > last) {
        this.live.delete(i);
        r.el.hidden = true;
        for (const c of r.cells) c.el.removeAttribute("data-number");
        this.free.push(r);
      }
    }
    for (let i = first; i <= last; i++) {
      let r = this.live.get(i);
      if (!r) {
        r = this.free.pop() ?? this.makeRow();
        r.index = i;
        r.el.hidden = false;
        r.el.style.transform = `translateY(${i * PITCH_Y}px)`;
        this.live.set(i, r);
        this.fill(r);
      } else if (all) this.fill(r);
    }
  }

  private makeRow(): Row {
    const el = document.createElement("div");
    el.className = "grid-row";
    const cells: Cell[] = [];
    for (let c = 0; c < this.cols; c++) {
      const cellEl = document.createElement("div");
      cellEl.className = "cell";
      cellEl.style.left = c * PITCH_X + "px";
      const img = document.createElement("img");
      img.className = "face";
      img.decoding = "async";
      img.draggable = false;
      img.tabIndex = 0;
      img.dataset.act = "open";
      const foot = document.createElement("div");
      foot.className = "foot";
      cellEl.append(img, foot);
      el.append(cellEl);
      const cell: Cell = { el: cellEl, img, foot, face: "" };
      img.addEventListener("error", () => {
        const n = cell.face;
        if (!n || img.src.startsWith("blob:")) return;
        void this.thumbs.fallback(n).then((u) => { if (cell.face === n) img.src = u; });
      });
      cells.push(cell);
    }
    this.sizer.append(el);
    return { el, cells, index: -1 };
  }

  private fill(r: Row): void {
    r.cells.forEach((cell, c) => {
      const at = r.index * this.cols + c;
      const item = this.items[at];
      cell.el.hidden = item === undefined;
      if (item === undefined) {
        cell.el.removeAttribute("data-number");
        return;
      }
      cell.el.dataset.item = String(at);
      const face = this.spec.face(item);
      cell.el.dataset.number = face;
      if (cell.face !== face) {
        cell.face = face;
        cell.img.removeAttribute("src");
        cell.img.alt = this.spec.name(item);
        cell.img.src = this.thumbs.thumb(face);
      }
      cell.el.className = "cell" + (this.spec.marks ? " " + this.spec.marks(item) : "");
      this.spec.foot(item, cell.foot);
    });
  }
}
