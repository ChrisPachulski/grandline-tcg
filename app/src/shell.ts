// The one shell of the screens outside the duel: which screen is up, Back and Esc (the same on every
// screen: Esc first closes what is open on the screen, then goes back), the question a screen asks in its
// nameboard, the filter row over the card grid, and the engine's deck checks (asked once per deck list).
import { CATEGORY_WORDS, COLORS, SORT_WORDS, type Filter, type SortKey } from "./catalog";
import type { Engine } from "./engine";
import { el, plank, tag } from "./parts";
import type { DeckCheck, DraftSpec } from "./protocol";

export type ScreenName = "home" | "settings" | "play" | "decks" | "builder" | "collection" | "duel";

export interface Screen {
  readonly name: ScreenName;
  readonly el: HTMLElement;
  enter?(): void;
  escape?(): boolean;  // closes what is open on the screen; false when nothing was
  back?(): void;       // where Back and Esc go (default: the front screen)
  layout?(): void;     // after a resize
  ready?(): void;      // the card list and the starter decks arrived
}

export class Shell {
  current: ScreenName = "home";
  private readonly screens = new Map<ScreenName, Screen>();
  private asking: Question | null = null;
  onChange: (s: ScreenName) => void = () => {};

  add(s: Screen): void {
    this.screens.set(s.name, s);
    s.el.querySelector<HTMLButtonElement>(".nameboard .back")?.addEventListener("click", () => this.back());
  }

  show(name: ScreenName): void {
    this.asking?.answer(false);
    for (const s of this.screens.values()) s.el.hidden = s.name !== name;
    this.current = name;
    this.screens.get(name)?.enter?.();
    this.onChange(name);
  }

  back(): void {
    if (this.current === "duel") return;
    const s = this.screens.get(this.current);
    if (s?.back) s.back();
    else if (this.current !== "home") this.show("home");
  }

  escape(): void {
    if (this.asking) {
      this.asking.answer(false);
      return;
    }
    if (this.screens.get(this.current)?.escape?.()) return;
    this.back();
  }

  layout(): void {
    for (const s of this.screens.values()) s.layout?.();
  }

  // Every screen fills what waited for the card list (the one up now and any opened before it came).
  ready(): void {
    for (const s of this.screens.values()) s.ready?.();
  }

  // The question a screen asks takes its nameboard: the title becomes the question and the board's right
  // end its answers, the yes last (the one red plank while asked). Esc and Back answer no. With a field,
  // the answer is the field's text.
  ask(screen: HTMLElement, question: string, no: string, yes: string, field: string | null = null): Promise<string | null> {
    this.asking?.answer(false);
    const q = new Question(screen.querySelector<HTMLElement>(".nameboard"), question, no, yes, field);
    this.asking = q;
    return q.done.then((v) => {
      if (this.asking === q) this.asking = null;
      return v;
    });
  }
}

class Question {
  readonly done: Promise<string | null>;
  private resolve: (v: string | null) => void = () => {};
  private readonly box: HTMLDivElement;
  private readonly input: HTMLInputElement | null = null;

  constructor(private readonly board: HTMLElement | null, question: string, no: string, yes: string, field: string | null) {
    this.done = new Promise((r) => { this.resolve = r; });
    this.box = el("div", "ask");
    const p = el("p", "question", question);
    p.setAttribute("role", "alert");
    this.box.append(p);
    if (field !== null) {
      this.input = el("input", "field");
      this.input.value = field;
      this.input.setAttribute("aria-label", question);
      this.input.maxLength = 60;
      this.input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          this.answer(true);
        }
      });
      this.box.append(this.input);
    }
    const noB = plank(no), yesB = plank(yes, "primary");
    noB.id = "ask-no";
    yesB.id = "ask-yes";
    noB.addEventListener("click", () => this.answer(false));
    yesB.addEventListener("click", () => this.answer(true));
    this.box.append(noB, yesB);
    board?.classList.add("asking");
    board?.append(this.box);
    (this.input ?? yesB).focus();
    this.input?.select();
  }

  answer(yes: boolean): void {
    this.board?.classList.remove("asking");
    this.box.remove();
    this.resolve(yes ? (this.input ? this.input.value.trim() : "yes") : null);
  }
}

// The engine's verdict on each deck, asked once per deck contents (a deck being built asks after each
// change, debounced by the builder).
export class Checks {
  private readonly cache = new Map<string, Promise<DeckCheck>>();
  constructor(private readonly engine: Engine) {}
  get(deck: string | DraftSpec): Promise<DeckCheck> {
    const key = JSON.stringify(deck);
    let p = this.cache.get(key);
    if (!p) {
      p = this.engine.checkDeck(deck);
      p.catch(() => this.cache.delete(key));
      this.cache.set(key, p);
    }
    return p;
  }
}

const COLOR_PAINT: Record<string, string> = {
  Red: "#c8302a", Green: "#24875a", Blue: "#1d6fb8", Purple: "#7a3e9d", Black: "#22262b", Yellow: "#e9c21f",
};

// The head row over the card grid: words, the six colours, category, cost, set, sort, and how many cards
// show. The same row on the collection and the deck builder.
export class FilterBar {
  readonly el: HTMLDivElement;
  private readonly words = el("input", "field words");
  private readonly colors = new Map<string, HTMLButtonElement>();
  private readonly category = el("select", "field");
  private readonly cost = el("select", "field");
  private readonly set = el("select", "field");
  private readonly sort = el("select", "field");
  private readonly count = tag("Cards");
  private timer = 0;
  onChange: () => void = () => {};

  constructor(host: HTMLElement, id: string) {
    this.el = el("div", "filters");
    this.words.type = "search";
    this.words.placeholder = "Name, number, type or text";
    this.words.setAttribute("aria-label", "Words");
    this.words.id = id + "-words";
    this.words.addEventListener("input", () => {
      clearTimeout(this.timer);
      this.timer = window.setTimeout(() => this.onChange(), 120);
    });
    const seals = el("div", "seals");
    seals.setAttribute("role", "group");
    seals.setAttribute("aria-label", "Colours");
    for (const c of COLORS) {
      const b = el("button", "seal");
      b.type = "button";
      b.title = c;
      b.setAttribute("aria-label", c);
      b.setAttribute("aria-pressed", "false");
      b.dataset.color = c;
      b.style.setProperty("--paint", COLOR_PAINT[c] ?? "#000");
      b.addEventListener("click", () => {
        b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
        this.onChange();
      });
      this.colors.set(c, b);
      seals.append(b);
    }
    for (const [s, label] of [[this.category, "Category"], [this.cost, "Cost"], [this.set, "Set"], [this.sort, "Sort"]] as const) {
      s.setAttribute("aria-label", label);
      s.id = `${id}-${label.toLowerCase()}`;
      s.addEventListener("change", () => this.onChange());
    }
    for (const [k, w] of Object.entries(SORT_WORDS)) this.sort.append(new Option(`Sort by ${w.toLowerCase()}`, k));
    this.count.classList.add("count");
    this.count.id = id + "-count";
    this.el.append(this.words, seals, this.category, this.cost, this.set, this.sort, this.count);
    host.append(this.el);
  }

  // The choices each select offers (the builder narrows the categories; Leaders have no cost).
  options(categories: readonly string[], costs: readonly number[], sets: readonly string[]): void {
    const keep = (s: HTMLSelectElement) => s.value;
    const cat = keep(this.category), cost = keep(this.cost), set = keep(this.set);
    this.category.replaceChildren(...(categories.length > 1 ? [new Option("All categories", "")] : []),
      ...categories.map((c) => new Option(CATEGORY_WORDS[c] ?? c, c)));
    this.category.disabled = categories.length < 2;
    this.cost.replaceChildren(new Option("Any cost", ""), ...costs.map((c) => new Option(`Cost ${c}`, String(c))));
    this.cost.disabled = costs.length === 0;
    this.set.replaceChildren(new Option("All sets", ""), ...sets.map((s) => new Option(s, s)));
    this.category.value = [...this.category.options].some((o) => o.value === cat) ? cat : this.category.options[0]?.value ?? "";
    this.cost.value = [...this.cost.options].some((o) => o.value === cost) ? cost : "";
    this.set.value = set;
  }

  setColors(colors: readonly string[]): void {
    for (const [c, b] of this.colors) b.setAttribute("aria-pressed", String(colors.includes(c)));
  }

  clearWords(): void {
    this.words.value = "";
  }

  value(): Filter {
    return {
      words: this.words.value.trim(),
      colors: [...this.colors].filter(([, b]) => b.getAttribute("aria-pressed") === "true").map(([c]) => c),
      category: this.category.value,
      cost: this.cost.value === "" ? null : Number(this.cost.value),
      set: this.set.value,
      sort: (this.sort.value || "number") as SortKey,
    };
  }

  shown(n: number, of: number): void {
    this.count.replaceChildren(document.createTextNode("Cards "), el("b", "", n.toLocaleString("en-US")), document.createTextNode(` of ${of.toLocaleString("en-US")}`));
  }
}
