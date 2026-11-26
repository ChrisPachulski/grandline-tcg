// The player's saved decks: one JSON text the shell or bridge keeps (an array of SavedDeck), and the deck
// text lines ("4xOP01-001") for import and export. Whether a deck may be played is never stored: it is the
// engine's check_deck, asked when a deck is shown.
//
// The file is never lost to a bad read or a failed write: when it cannot be read the store refuses to write
// (and says why); entries it cannot read stay in the file as they were, in their places; writes reach the
// transport one at a time in order, and memory changes only after the write it depends on succeeded.
import type { Catalog } from "./catalog";
import type { DraftSpec } from "./protocol";
import type { Transport } from "./transport";

export interface SavedDeck {
  id: string;
  name: string;
  leader: string | null;
  cards: [string, number][];  // [card number, copies]; the Leader is not here unless written here
  saved: string;              // when it was last saved (ISO time)
}

export const deckSize = (d: { cards: [string, number][] }): number => d.cards.reduce((n, [, k]) => n + k, 0);
export const draftOf = (d: { leader: string | null; cards: [string, number][] }): DraftSpec =>
  ({ leader: d.leader, cards: d.cards.filter(([, k]) => k > 0).map(([n, k]) => [n, k]) });
// The contents that decide a verdict (the engine's check is asked per contents, never per id).
export const contentsKey = (d: { leader: string | null; cards: [string, number][] }): string => JSON.stringify(draftOf(d));
const newId = (): string => "d" + Date.now().toString(36) + Math.floor(Math.random() * 1e6).toString(36);
const copyOf = (d: SavedDeck): SavedDeck => ({ ...d, cards: d.cards.map(([n, k]) => [n, k]) });
const message = (e: unknown): string => String(e instanceof Error ? e.message : e);
function freeIn(base: string, decks: SavedDeck[]): string {
  const taken = new Set(decks.map((d) => d.name));
  if (!taken.has(base)) return base;
  for (let i = 2; ; i++) if (!taken.has(`${base} ${i}`)) return `${base} ${i}`;
}

function isDeck(v: unknown): v is SavedDeck {
  if (typeof v !== "object" || v === null) return false;
  const d = v as Record<string, unknown>;
  return typeof d.id === "string" && typeof d.name === "string" && (d.leader === null || typeof d.leader === "string") &&
    Array.isArray(d.cards) && d.cards.every((e) => Array.isArray(e) && typeof e[0] === "string" && typeof e[1] === "number");
}

// One place in the file: a deck this store reads (by id) or an entry kept exactly as it was.
type Slot = { id: string } | { kept: unknown };

export class DeckStore {
  decks: SavedDeck[] = [];
  problem = "";          // why the file could not be read; while set, nothing is written
  unreadable = 0;  // entries kept in the file untouched because they are not decks this store reads
  private slots: Slot[] = [];
  private queue: Promise<unknown> = Promise.resolve();
  constructor(private readonly transport: Transport) {}

  async load(): Promise<void> {
    this.decks = [];
    this.slots = [];
    this.unreadable = 0;
    this.problem = "";
    let text: string;
    try {
      text = await this.transport.loadDecks();
    } catch (e) {
      this.problem = `The saved decks could not be read (${message(e)}). Nothing is saved until they can be.`;
      console.warn(this.problem);
      return;
    }
    let v: unknown;
    try {
      v = JSON.parse(text);
    } catch (e) {
      this.problem = `The saved decks file is not readable (${message(e)}). Nothing is saved until it is fixed.`;
      console.warn(this.problem);
      return;
    }
    if (!Array.isArray(v)) {
      this.problem = "The saved decks file does not hold a list of decks. Nothing is saved until it is fixed.";
      console.warn(this.problem);
      return;
    }
    const seen = new Set<string>();
    for (const e of v) {
      if (isDeck(e) && !seen.has(e.id)) {
        seen.add(e.id);
        this.decks.push(copyOf(e));
        this.slots.push({ id: e.id });
      } else {
        this.slots.push({ kept: e });
        this.unreadable++;
      }
    }
  }

  get(id: string): SavedDeck | undefined {
    return this.decks.find((d) => d.id === id);
  }

  blank(): SavedDeck {
    return { id: newId(), name: this.freeName("New deck"), leader: null, cards: [], saved: "" };
  }

  // A name no other saved deck has ("New deck", "New deck 2", ...).
  freeName(base: string, except = ""): string {
    return freeIn(base, this.decks.filter((d) => d.id !== except));
  }

  put(d: SavedDeck): Promise<SavedDeck> {
    const copy: SavedDeck = { ...copyOf(d), cards: d.cards.filter(([, k]) => k > 0).map(([n, k]) => [n, k]), saved: new Date().toISOString() };
    return this.commit((decks) => (decks.some((x) => x.id === d.id) ? decks.map((x) => (x.id === d.id ? copy : x)) : [...decks, copy])).then(() => copyOf(copy));
  }

  // The copy's name is chosen inside the queued write, against the decks as they are then.
  duplicate(id: string): Promise<SavedDeck | null> {
    let made: SavedDeck | null = null;
    return this.commit((decks) => {
      const d = decks.find((x) => x.id === id);
      if (!d) return decks;
      const copy: SavedDeck = { ...copyOf(d), id: newId(), name: freeIn(d.name + " copy", decks), saved: new Date().toISOString() };
      made = copy;
      return [...decks, copy];
    }).then(() => made);
  }

  rename(id: string, name: string): Promise<void> {
    return this.commit((decks) => decks.map((d) => (d.id === id ? { ...d, name } : d)));
  }

  remove(id: string): Promise<void> {
    return this.commit((decks) => decks.filter((d) => d.id !== id));
  }

  // One write: after every write queued before it, refused while the file could not be read; memory takes
  // the change only when the transport has written it.
  private commit(change: (decks: SavedDeck[]) => SavedDeck[]): Promise<void> {
    const job = this.queue.then(async () => {
      if (this.problem) throw new Error(this.problem);
      const next = change(this.decks.map(copyOf));
      const ids = new Map(next.map((d) => [d.id, d]));
      const slots: Slot[] = [];
      const entries: unknown[] = [];
      for (const s of this.slots) {
        if ("kept" in s) {
          slots.push(s);
          entries.push(s.kept);
        } else if (ids.has(s.id)) {
          slots.push(s);
          entries.push(ids.get(s.id));
          ids.delete(s.id);
        }
      }
      for (const d of ids.values()) {
        slots.push({ id: d.id });
        entries.push(d);
      }
      await this.transport.saveDecks(JSON.stringify(entries, null, 1));
      this.decks = next;
      this.slots = slots;
    });
    this.queue = job.catch(() => undefined);
    return job;
  }
}

// "1xOP01-001" for the Leader, then "4xOP01-004" per card, cost order as the list shows them.
export function deckText(d: { leader: string | null; cards: [string, number][] }): string {
  return [...(d.leader ? [`1x${d.leader}`] : []), ...d.cards.filter(([, k]) => k > 0).map(([n, k]) => `${k}x${n}`)].join("\n");
}

// Reads deck text lines. The first Leader line written "1x" sets the Leader; any other Leader line (a second
// Leader, or a Leader with another quantity) goes into the deck exactly as written, so the engine's check
// reports it; lines that are not a known card come back unread. Nothing is corrected.
export function parseDeckText(text: string, catalog: Catalog): { leader: string | null; cards: [string, number][]; unknown: string[]; leaderLines: string[] } {
  let leader: string | null = null;
  const counts = new Map<string, number>();
  const unknown: string[] = [];
  const leaderLines: string[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const m = /^(\d+)\s*x?\s+([A-Za-z0-9-]+)$|^(\d+)x([A-Za-z0-9-]+)$/.exec(line);
    const k = m ? Number(m[1] ?? m[3]) : 0;
    const n = m ? (m[2] ?? m[4] ?? "").toUpperCase() : "";
    const card = catalog.byNumber.get(n);
    if (!m || !card || k < 1) {
      unknown.push(line);
      continue;
    }
    if (card.category === "leader") {
      leaderLines.push(line);
      if (leader === null && k === 1) {
        leader = n;
        continue;
      }
    }
    counts.set(n, (counts.get(n) ?? 0) + k);
  }
  return { leader, cards: [...counts], unknown, leaderLines };
}
