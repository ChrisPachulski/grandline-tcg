// The DOM half of the screen: the notice (the question, what a click does, the planks, a card's actions) in
// its fixed place left of your Leader; the reading column (turn board, the choice's text and pick tray,
// then the log, the inspector, a pile or the revealed cards); the start screen and the game-over poster.
// Every control that answers a decision carries data-offer, so the browser test finds exactly what the
// screen offers. Both boxes are placed from layout.ts, the one owner of the composition.
import type { CardArt } from "./cards";
import { G, MARGIN, noticeBox } from "./layout";
import type { Button, Controls, TrayItem } from "./present";
import type { CardRecord, FieldCard } from "./protocol";

const $ = <T extends HTMLElement>(sel: string): T => {
  const el = document.querySelector<T>(sel);
  if (!el) throw new Error("missing element " + sel);
  return el;
};

export interface StartValues { seed: number | null; first: "roll" | "me" | "ai"; level: "full" | "fast" }
export interface OverInfo { kind: "win" | "lose" | "draw"; title: string; detail: string; face: string | null; name: string }

const PHASE_KNOTS = ["refresh", "draw", "don", "main", "end"];

export class Ui {
  readonly stage = $<HTMLDivElement>("#stage");
  private readonly turn = $<HTMLSpanElement>("#turn");
  private readonly phase = $<HTMLSpanElement>("#phase");
  private readonly whose = $<HTMLSpanElement>("#whose");
  private readonly knots = [...document.querySelectorAll<HTMLElement>("#phase-rope i")];
  private readonly heading = $<HTMLHeadingElement>("#heading");
  private readonly text = $<HTMLParagraphElement>("#text");
  private readonly hint = $<HTMLParagraphElement>("#hint");
  private readonly tray = $<HTMLDivElement>("#tray");
  private readonly buttons = $<HTMLDivElement>("#buttons");
  private readonly logBox = $<HTMLOListElement>("#log");
  private readonly seed = $<HTMLSpanElement>("#seed");
  private readonly notice = $<HTMLElement>("#notice");
  private readonly column = $<HTMLElement>("#column");
  private readonly choice = $<HTMLElement>("#choice");
  private readonly inspector = $<HTMLDivElement>("#inspector");
  private readonly pile = $<HTMLDivElement>("#pile");
  readonly startScreen = $<HTMLDivElement>("#start");
  readonly overScreen = $<HTMLDivElement>("#over");
  readonly status = $<HTMLParagraphElement>("#engine-status");
  readonly startButton = $<HTMLButtonElement>("#start-game");
  readonly quitButtons = [...document.querySelectorAll<HTMLButtonElement>(".quit")];
  readonly leaveButton = $<HTMLButtonElement>("#leave");
  readonly rematchButton = $<HTMLButtonElement>("#rematch");
  readonly backButton = $<HTMLButtonElement>("#back");
  readonly settingsForm = $<HTMLFormElement>("#settings");
  private lastLog: HTMLLIElement | null = null;
  private lastLogText = "";
  private lastLogCount = 1;

  constructor(private readonly art: CardArt) {
    $<HTMLButtonElement>("#pile-close").addEventListener("click", (e) => {
      e.stopPropagation();
      this.showPile("", null);
    });
    this.leaveButton.hidden = true;
  }

  // The notice and the column, placed from the geometry (again after a resize).
  place(): void {
    const n = noticeBox();
    Object.assign(this.notice.style, { left: n.x - n.w / 2 + "px", top: n.y - n.h / 2 + "px", width: n.w + "px", height: n.h + "px" });
    Object.assign(this.column.style, { left: G.columnX + "px", top: MARGIN + "px", width: G.columnW + "px", height: G.H - 2 * MARGIN + "px" });
    this.snapLog();
  }

  // The start screen's two Leaders.
  dressStart(you: string, ai: string): void {
    this.setImg($<HTMLImageElement>("#seat-you"), you);
    this.setImg($<HTMLImageElement>("#seat-ai"), ai);
  }

  setPlate(turn: number, phase: string, whose: string): void {
    this.turn.textContent = turn > 0 ? `Turn ${turn}` : "Setup";
    this.phase.textContent = phase === "Setup" ? "" : phase;
    this.whose.textContent = whose;
    this.whose.classList.toggle("theirs", whose !== "" && !/^your/i.test(whose));
    const p = phase.toLowerCase();
    const at = turn > 0 ? PHASE_KNOTS.findIndex((k) => p.startsWith(k)) : -1;
    this.knots.forEach((k, i) => k.classList.toggle("on", i === at));
  }
  setSeed(text: string): void {
    this.seed.textContent = text;
    this.leaveButton.hidden = text === "";
  }

  log(line: string, cls = ""): void {
    if (line === this.lastLogText && this.lastLog) {
      this.lastLogCount++;
      this.lastLog.textContent = `${line} (x${this.lastLogCount})`;
    } else {
      const li = document.createElement("li");
      li.textContent = line;
      if (cls) li.className = cls;
      this.logBox.appendChild(li);
      this.lastLog = li;
      this.lastLogText = line;
      this.lastLogCount = 1;
      while (this.logBox.childElementCount > 400) this.logBox.firstElementChild?.remove();
    }
    this.snapLog();
  }

  // Shows the newest lines with the top line whole: the scroll stops on a line's top edge, and the foot takes
  // the remainder as padding.
  snapLog(): void {
    const box = this.logBox;
    box.style.paddingBottom = "0px";
    const pad = parseFloat(getComputedStyle(box).paddingTop) || 0;
    const over = box.scrollHeight - box.clientHeight;
    if (over <= 0) {
      box.scrollTop = 0;
      return;
    }
    let at = over;
    for (const li of box.children) {
      const top = (li as HTMLElement).offsetTop - pad;
      if (top >= over - 0.5) {
        at = top;
        break;
      }
    }
    box.style.paddingBottom = Math.max(0, at - over) + "px";
    box.scrollTop = box.scrollHeight - box.clientHeight;
  }
  clearLog(): void {
    this.logBox.replaceChildren();
    this.lastLog = null;
    this.lastLogText = "";
  }

  // A thinking or waiting line where the prompt goes.
  waiting(heading: string, text = ""): void {
    this.heading.textContent = heading;
    this.hint.textContent = text;
    this.text.textContent = "";
    this.tray.replaceChildren();
    this.tray.hidden = true;
    this.choice.hidden = true;
    this.buttons.replaceChildren();
  }

  private button(b: Button, cls = ""): HTMLButtonElement {
    const el = document.createElement("button");
    el.type = "button";
    el.textContent = b.label;
    el.className = ((b.primary ? "primary " : "") + cls).trim();
    el.disabled = !!b.disabled;
    if (!b.disabled) el.dataset.offer = b.label;
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (!el.disabled) b.run();
    });
    return el;
  }

  private setImg(img: HTMLImageElement, number: string): void {
    img.alt = this.art.name(number);
    img.draggable = false;
    if (!this.art.hasFace(number)) {
      void this.art.placeholderUrl(number).then((u) => { img.src = u; });
      return;
    }
    img.src = this.art.faceUrl(number);
    img.onerror = () => {
      img.onerror = null;
      void this.art.placeholderUrl(number).then((u) => { img.src = u; });
    };
  }

  private picture(number: string | null): HTMLElement {
    if (!number) {
      const back = document.createElement("div");
      back.className = "pic back";
      back.textContent = "Face-down";
      return back;
    }
    const img = document.createElement("img");
    img.className = "pic";
    this.setImg(img, number);
    return img;
  }

  private trayItem(it: TrayItem): HTMLElement {
    const box = document.createElement("div");
    box.className = "item" + (it.on ? " on" : "") + (it.run ? " can" : "") + (it.wide ? " wide" : "");
    if (it.number || !it.text) {
      const pic = this.picture(it.number);
      const n = it.number;
      if (n) {
        pic.addEventListener("pointerenter", () => this.inspect(n, null, { x: 0 }));
        pic.addEventListener("pointerleave", () => this.inspect(null, null, null));
      }
      box.appendChild(pic);
    }
    if (it.text) {
      const t = document.createElement("div");
      t.className = "words";
      t.textContent = it.text;
      box.appendChild(t);
    }
    if (it.tag) {
      const tag = document.createElement("div");
      tag.className = "tag";
      tag.textContent = it.tag;
      box.appendChild(tag);
    }
    if (it.run) {
      const run = it.run;
      box.dataset.offer = (it.on ? "unpick " : "pick ") + (it.number ? this.art.name(it.number) : it.text ?? it.key);
      box.addEventListener("click", (ev) => {
        ev.stopPropagation();
        run();
      });
    }
    if (it.number) box.dataset.number = it.number;
    for (const b of it.buttons ?? []) box.appendChild(this.button(b, "small"));
    return box;
  }

  render(c: Controls | null): void {
    if (!c) return;
    this.heading.textContent = c.heading;
    this.hint.textContent = c.hint;
    // The choice's long text and pick tray read in the column, under the board; never over the table.
    this.text.textContent = c.text;
    this.tray.replaceChildren();
    this.tray.hidden = !c.tray;
    if (c.tray) {
      const title = document.createElement("h3");
      title.textContent = c.tray.title;
      const grid = document.createElement("div");
      grid.className = "grid";
      for (const it of c.tray.items) grid.appendChild(this.trayItem(it));
      this.tray.append(title, grid);
    }
    this.choice.hidden = !c.tray && !c.text;
    // A card's actions are planks in the notice, before the plank that backs out.
    const menu = (c.menu?.items ?? []).map((b) => {
      const el = this.button(b, "small");
      el.title = b.label;
      return el;
    });
    this.buttons.classList.toggle("menu", menu.length > 0);
    this.buttons.replaceChildren(...menu, ...c.buttons.map((b) => this.button(b, menu.length > 0 ? "small" : "")));
  }

  // The large picture of a card with its printed text and, on the field, its state now; on the far side of
  // the table from the pointer, at the head of the grid.
  inspect(number: string | null, field: FieldCard | null, near: { x: number } | null): void {
    if (!number || !near) {
      this.inspector.hidden = true;
      return;
    }
    const rec: CardRecord | undefined = this.art.records.get(number);
    const img = this.picture(number);
    const info = document.createElement("div");
    info.className = "info";
    const line = (cls: string, text: string | null | undefined) => {
      if (!text) return;
      const p = document.createElement("p");
      p.className = cls;
      p.textContent = text;
      info.appendChild(p);
    };
    line("name", rec?.name ?? number);
    if (rec) {
      const items = [number, rec.category, rec.colors.join("/"), rec.cost !== null ? `cost ${rec.cost}` : "",
        rec.power !== null ? `power ${rec.power}` : "", rec.counter ? `counter +${rec.counter}` : "",
        rec.life !== null ? `life ${rec.life}` : ""].filter(Boolean);
      const meta = document.createElement("p");
      meta.className = "meta";
      items.forEach((t, i) => {
        const s = document.createElement("span");
        s.textContent = i < items.length - 1 ? t + " \u00b7" : t;
        meta.append(s, i < items.length - 1 ? " " : "");
      });
      info.appendChild(meta);
      line("types", [...rec.attributes, ...rec.types].join(" / "));
      line("effect", rec.effect);
      line("trigger", rec.trigger);
    }
    if (field) {
      const now = [field.power !== undefined ? `power now ${field.power}` : "", field.rested ? "rested" : "active",
        field.don?.length ? `DON!! ${field.don.length}` : "", field.keywords?.length ? field.keywords.join(", ") : ""]
        .filter(Boolean).join("  ·  ");
      line("now", now);
    }
    this.inspector.replaceChildren(img, info);
    this.inspector.hidden = false;
    void near;
  }

  // Cards an effect revealed or let you look at, over the seam while the events play.
  showReveal(title: string | null, numbers: string[] = []): void {
    const box = $<HTMLDivElement>("#reveal");
    if (title === null) {
      box.hidden = true;
      return;
    }
    $<HTMLHeadingElement>("#reveal-title").textContent = title;
    box.querySelector(".grid")?.replaceChildren(...numbers.map((n) => this.picture(n)));
    box.hidden = false;
  }

  // Every card of a pile (a trash), each inspectable by pointing at it.
  showPile(title: string, numbers: string[] | null): void {
    if (!numbers) {
      this.pile.hidden = true;
      return;
    }
    $<HTMLHeadingElement>("#pile-title").textContent = `${title} (${numbers.length}), top card last`;
    const grid = this.pile.querySelector(".grid");
    if (!grid) return;
    grid.replaceChildren(...numbers.map((n) => {
      const pic = this.picture(n);
      pic.addEventListener("pointerenter", () => this.inspect(n, null, { x: 0 }));
      pic.addEventListener("pointerleave", () => this.inspect(null, null, null));
      return pic;
    }));
    this.pile.hidden = false;
  }

  startValues(): StartValues {
    const seedText = $<HTMLInputElement>("#seed-input").value.trim();
    const seed = /^\d+$/.test(seedText) ? Number(seedText) : null;
    const first = $<HTMLSelectElement>("#first").value;
    const level = $<HTMLSelectElement>("#level").value;
    return {
      seed,
      first: first === "me" || first === "ai" ? first : "roll",
      level: level === "fast" ? "fast" : "full",
    };
  }

  showStart(on: boolean): void {
    this.startScreen.hidden = !on;
  }
  showOver(o: OverInfo | null): void {
    this.overScreen.hidden = o === null;
    if (!o) return;
    const stamp = $<HTMLDivElement>("#over-title");
    stamp.textContent = o.title;
    stamp.className = "stamp " + o.kind;
    $<HTMLDivElement>("#over-name").textContent = o.name;
    $<HTMLParagraphElement>("#over-detail").textContent = o.detail;
    const face = $<HTMLImageElement>("#over-face");
    if (o.face) this.setImg(face, o.face);
    face.hidden = !o.face;
  }
}
