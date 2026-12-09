// Play: choose your deck and the AI's from the starter decks and your saved decks (each with its Leader,
// colours and the engine's verdict), then the seed, who goes first and the AI, and Start the duel. A deck
// the engine does not call legal cannot be started; the screen says why in the engine's words.
import { Catalog } from "../catalog";
import { $, deckRow, el, setFace, type DeckView } from "../parts";
import type { DeckCheck, DeckRef, TableView } from "../protocol";
import type { Screen } from "../shell";
import { contentsKey, deckSize, draftOf } from "../store";
import type { Ctx } from "./ctx";

const REMEMBER = "grandline.pick";

export interface GuestTableInfo { address: string; hostName: string; hostLeader: string }

export class PlayScreen implements Screen {
  readonly name = "play";
  readonly el = $<HTMLDivElement>("#start");
  readonly startButton = $<HTMLButtonElement>("#start-game");
  readonly openTableButton = $<HTMLButtonElement>("#table-open");
  readonly addrInput = $<HTMLInputElement>("#table-addr");
  readonly joinTableButton = $<HTMLButtonElement>("#table-join");
  readonly startTableButton = $<HTMLButtonElement>("#table-start");
  readonly closeTableButton = $<HTMLButtonElement>("#table-close");
  readonly leaveTableButton = $<HTMLButtonElement>("#table-leave");
  readonly tableStatus = $<HTMLElement>("#table-status");
  tableView: TableView = { open: false };
  guestTable: GuestTableInfo | null = null;
  you = "preset:ST-01";
  ai = "preset:ST-02";
  testDecks = false;                                         // the page was given decks (tests): those play, unchecked
  private readonly verdicts = new Map<string, DeckCheck>();  // by deck contents, never by id
  private failed = "";

  constructor(private readonly ctx: Ctx) {
    try {
      const v = JSON.parse(localStorage.getItem(REMEMBER) ?? "null") as { you?: string; ai?: string } | null;
      if (v?.you) this.you = v.you;
      if (v?.ai) this.ai = v.ai;
    } catch {
      localStorage.removeItem(REMEMBER);
    }
    for (const [sel, side] of [["#pick-you", "you"], ["#pick-ai", "ai"]] as const) {
      const list = $(sel + " .deck-list");
      const choose = (t: EventTarget | null) => {
        const row = t instanceof Element ? t.closest<HTMLElement>(".deck-row") : null;
        if (!row?.dataset.deck) return;
        this[side] = row.dataset.deck;
        localStorage.setItem(REMEMBER, JSON.stringify({ you: this.you, ai: this.ai }));
        this.render();
      };
      list.addEventListener("click", (e) => choose(e.target));
      list.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          choose(e.target);
        }
      });
    }
  }

  views(): DeckView[] {
    const presets: DeckView[] = this.ctx.presets.map((p) => ({
      key: "preset:" + p.id, name: `Starter deck ${p.id}`, leader: p.leader, size: p.cards.reduce((n, [, k]) => n + k, 0), preset: true,
    }));
    const saved: DeckView[] = this.ctx.store.decks.map((d) => ({ key: "saved:" + d.id, name: d.name, leader: d.leader, size: deckSize(d), preset: false }));
    return [...presets, ...saved];
  }

  private ref(key: string): DeckRef | null {
    if (key.startsWith("preset:")) return key.slice(7);
    const d = this.ctx.store.get(key.slice(6));
    if (!d?.leader) return null;
    return { leader: d.leader, cards: draftOf(d).cards };
  }

  private checkOf(key: string): Promise<DeckCheck> | null {
    if (key.startsWith("preset:")) return this.ctx.checks.get(key.slice(7));
    const d = this.ctx.store.get(key.slice(6));
    return d ? this.ctx.checks.get(draftOf(d)) : null;
  }

  // What decides a deck's verdict: a starter deck's id, or a saved deck's Leader and cards.
  private contents(key: string): string {
    if (key.startsWith("preset:")) return key;
    const d = this.ctx.store.get(key.slice(6));
    return d ? contentsKey(d) : key;
  }

  private verdictOf(key: string): DeckCheck | null {
    return this.verdicts.get(this.contents(key)) ?? null;
  }

  decks(): [DeckRef, DeckRef] | null {
    const a = this.ref(this.you), b = this.ref(this.ai);
    return a && b ? [a, b] : null;
  }

  yourDeck(): DeckRef | null {
    return this.ref(this.you);
  }

  setTable(t: TableView): void {
    this.tableView = t;
    this.renderTable();
  }

  setGuestTable(info: GuestTableInfo | null): void {
    this.guestTable = info;
    this.renderTable();
  }

  private renderTable(): void {
    const t = this.tableView;
    const g = this.guestTable;
    const canPick = this.ctx.engineUp && (this.testDecks || (this.legal(this.you) && this.yourDeck() !== null));
    if (g) {
      const lead = this.ctx.catalog?.name(g.hostLeader) ?? g.hostLeader;
      this.tableStatus.textContent = `Seated at ${g.address} against ${g.hostName} (${lead}) — waiting for host to start.`;
      this.openTableButton.hidden = true;
      this.addrInput.hidden = true;
      this.joinTableButton.hidden = true;
      this.startTableButton.hidden = true;
      this.closeTableButton.hidden = true;
      this.leaveTableButton.hidden = false;
      return;
    }
    this.leaveTableButton.hidden = true;
    if (!t.open) {
      this.tableStatus.textContent = "Network table: host or join a table on your network.";
      this.openTableButton.hidden = false;
      this.openTableButton.disabled = !canPick;
      this.addrInput.hidden = false;
      this.joinTableButton.hidden = false;
      this.joinTableButton.disabled = !canPick;
      this.startTableButton.hidden = true;
      this.closeTableButton.hidden = true;
      return;
    }
    const addr = `${t.addresses[0] ?? "127.0.0.1"}:${t.port}`;
    this.openTableButton.hidden = true;
    this.addrInput.hidden = true;
    this.joinTableButton.hidden = true;
    this.closeTableButton.hidden = false;
    if (!t.guest) {
      this.tableStatus.textContent = `Table open at ${addr} — waiting for a guest.`;
      this.startTableButton.hidden = true;
    } else if (t.guest.connected) {
      const lead = this.ctx.catalog?.name(t.guest.leader) ?? t.guest.leader;
      this.tableStatus.textContent = `Table at ${addr} — ${t.guest.name} (${lead}) ready.`;
      this.startTableButton.hidden = false;
      this.startTableButton.disabled = false;
    } else {
      this.tableStatus.textContent = `Table at ${addr} — ${t.guest.name} disconnected.`;
      this.startTableButton.hidden = true;
    }
  }

  // The Leaders of the chosen decks and the matchup in words (the front screen's Play door).
  matchup(): { you: string | null; ai: string | null; words: string } {
    const v = this.views();
    const you = v.find((d) => d.key === this.you), ai = v.find((d) => d.key === this.ai);
    return { you: you?.leader ?? null, ai: ai?.leader ?? null, words: you && ai ? `${you.name} against ${ai.name}` : "" };
  }

  ready(): void {
    this.render();
    void this.verify();
  }

  enter(): void {
    const keys = new Set(this.views().map((d) => d.key));
    if (!keys.has(this.you)) this.you = "preset:ST-01";
    if (!keys.has(this.ai)) this.ai = "preset:ST-02";
    this.render();
    void this.verify();
  }

  // Asks the engine about every deck shown (cached per deck contents), then shows the verdicts.
  async verify(): Promise<void> {
    if (!this.ctx.engineUp) return;
    try {
      await Promise.all(this.views().map(async (d) => {
        const at = this.contents(d.key);
        if (this.verdicts.has(at)) return;
        const p = this.checkOf(d.key);
        if (p) this.verdicts.set(at, await p);
      }));
      this.failed = "";
    } catch (e) {
      this.failed = "The engine could not check the decks: " + String(e instanceof Error ? e.message : e);
    }
    if (this.ctx.shell.current === "play") this.render();
  }

  // Legal only by a verdict on the deck's present contents: a check still pending is not legal.
  legal(key: string): boolean {
    return this.verdictOf(key)?.legal === true;
  }

  render(): void {
    const views = this.views();
    for (const [sel, chosen] of [["#pick-you", this.you], ["#pick-ai", this.ai]] as const) {
      const list = $(sel + " .deck-list");
      const group = (title: string, ds: DeckView[], empty: string) => [
        el("h3", "group", title),
        ...(ds.length ? ds.map((d) => deckRow(d, this.verdictOf(d.key), this.ctx.catalog ?? emptyCatalog(), this.ctx.art, (n) => this.ctx.thumb(n), d.key === chosen))
          : [el("p", "empty-note", empty)]),
      ];
      list.replaceChildren(...group("Starter decks", views.filter((d) => d.preset), "The engine lists no starter decks."),
        ...group("Saved decks", views.filter((d) => !d.preset), "No saved decks yet. Decks, then New deck, builds one."));
    }
    const seat = (side: "you" | "ai", key: string) => {
      const d = views.find((x) => x.key === key);
      const img = $<HTMLImageElement>(`#seat-${side}`);
      if (d?.leader) setFace(img, d.leader, this.ctx.art, (n) => this.ctx.thumb(n));
      img.hidden = !d?.leader;
      $(`#seat-${side}-leader`).textContent = d?.leader ? this.ctx.catalog?.name(d.leader) ?? this.ctx.art.name(d.leader) : "No Leader";
      $(`#seat-${side}-deck`).textContent = d ? (side === "you" ? "You, with " : "The AI, with ") + d.name : "";
    };
    seat("you", this.you);
    seat("ai", this.ai);
    const lines: HTMLElement[] = [];
    if (this.testDecks) lines.push(el("p", "note", "Test decks given to the page play instead of these, unchecked."));
    else {
      for (const [who, key] of [["Your deck", this.you], ["The AI's deck", this.ai]] as const) {
        const v = this.verdictOf(key);
        if (!v || v.legal) continue;
        const p = el("p", "problem");
        p.append(el("b", "", `${who} cannot be played. `), document.createTextNode(v.problems.map((x) => x.message).join(" ")));
        lines.push(p);
      }
      if (this.failed) lines.push(el("p", "problem", this.failed));
      else if (this.ctx.engineUp && (!this.verdictOf(this.you) || !this.verdictOf(this.ai))) lines.push(el("p", "note", "Checking the decks..."));
    }
    $("#pick-problems").replaceChildren(...lines);
    this.startButton.disabled = !this.ctx.engineUp || (!this.testDecks && !(this.legal(this.you) && this.legal(this.ai) && this.decks()));
    this.renderTable();
  }
}

let none: Catalog | null = null;
const emptyCatalog = (): Catalog => (none ??= new Catalog([]));
