// Every card the engine knows (card_list, asked once at boot), and the filters the collection and the deck
// builder share. Filtering here is a reading aid only: what a deck may hold is the engine's check_deck.
import type { ListedCard } from "./protocol";

export const COLORS = ["Red", "Green", "Blue", "Purple", "Black", "Yellow"] as const;
export const CATEGORY_WORDS: Record<string, string> = { leader: "Leader", character: "Character", event: "Event", stage: "Stage" };
export type SortKey = "number" | "name" | "cost" | "power";
export const SORT_WORDS: Record<SortKey, string> = { number: "Number", name: "Name", cost: "Cost", power: "Power" };

export interface Filter {
  words: string;     // every word must appear in the name, number, types or effect text
  colors: string[];  // any of these (none: every colour)
  category: string;  // "" for every category the screen allows
  cost: number | null;
  set: string;  // "" for every set
  sort: SortKey;
}
export const NO_FILTER: Filter = { words: "", colors: [], category: "", cost: null, set: "", sort: "number" };

export class Catalog {
  readonly cards: ListedCard[];
  readonly byNumber = new Map<string, ListedCard>();
  readonly sets: string[];
  readonly costs: number[];
  private readonly hay = new Map<string, string>();

  constructor(cards: ListedCard[]) {
    this.cards = [...cards].sort((a, b) => a.number.localeCompare(b.number));
    for (const c of this.cards) {
      this.byNumber.set(c.number, c);
      this.hay.set(c.number, [c.name, c.number, c.types.join(" "), c.effect ?? ""].join("\n").toLowerCase());
    }
    this.sets = [...new Set(this.cards.map((c) => c.set ?? "").filter(Boolean))].sort();
    this.costs = [...new Set(this.cards.map((c) => c.cost).filter((c): c is number => c !== null))].sort((a, b) => a - b);
  }

  name(number: string | null): string {
    return number ? this.byNumber.get(number)?.name ?? number : "";
  }

  // The cards a filter shows; `allowed` limits the categories (the builder's grid holds Leaders or the rest).
  filter(f: Filter, allowed: readonly string[] | null = null): ListedCard[] {
    const words = f.words.toLowerCase().split(/\s+/).filter(Boolean);
    const out = this.cards.filter((c) => {
      if (allowed && !allowed.includes(c.category)) return false;
      if (f.category && c.category !== f.category) return false;
      if (f.colors.length && !c.colors.some((k) => f.colors.includes(k))) return false;
      if (f.cost !== null && c.cost !== f.cost) return false;
      if (f.set && c.set !== f.set) return false;
      if (words.length) {
        const h = this.hay.get(c.number) ?? "";
        if (!words.every((w) => h.includes(w))) return false;
      }
      return true;
    });
    return sortCards(out, f.sort);
  }
}

export function sortCards(cards: ListedCard[], key: SortKey): ListedCard[] {
  const num = (a: ListedCard, b: ListedCard) => a.number.localeCompare(b.number);
  const by: Record<SortKey, (a: ListedCard, b: ListedCard) => number> = {
    number: num,
    name: (a, b) => a.name.localeCompare(b.name) || num(a, b),
    cost: (a, b) => (a.cost ?? -1) - (b.cost ?? -1) || num(a, b),
    power: (a, b) => (b.power ?? -1) - (a.power ?? -1) || num(a, b),
  };
  return cards.sort(by[key]);
}
