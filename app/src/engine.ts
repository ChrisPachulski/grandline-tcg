// A typed client for the engine: one request in flight at a time (the engine answers in order, one
// reply per request), replies matched by id, failures raised as EngineError with the protocol's code.
import {
  parseIncoming,
  type ActReq, type AiLevel, type Answer, type DeckRef, type DraftSpec, type ErrorCode, type Notify, type Op,
  type RequestOf, type Results, type Seat, type SeatKind,
} from "./protocol";
import type { LineChannel } from "./transport";

export class EngineError extends Error {
  constructor(readonly code: ErrorCode, message: string, readonly op: string) {
    super(`${op}: ${code}: ${message}`);
  }
}

interface Pending { id: number; line: string; op: string; resolve: (v: unknown) => void; reject: (e: Error) => void }

export class Engine {
  private nextId = 1;
  private queue: Pending[] = [];
  private inflight: Pending | null = null;
  private closed: string | null = null;
  onClose: (why: string) => void = () => {};
  onNotify: (note: Notify) => void = () => {};
  log: (dir: "out" | "in", line: string) => void = () => {};

  constructor(private readonly transport: LineChannel) {}

  async open(): Promise<void> {
    await this.transport.open((line) => this.receive(line), (why) => this.close(why));
  }

  async disconnect(): Promise<void> {
    await this.transport.close();
  }

  request<K extends Op>(req: RequestOf<K>): Promise<Results[K]> {
    if (this.closed) return Promise.reject(new EngineError("internal", this.closed, req.op));
    const id = this.nextId++;
    const line = JSON.stringify({ id, ...req });
    return new Promise<Results[K]>((resolve, reject) => {
      this.queue.push({ id, line, op: req.op, resolve: (v) => resolve(v as Results[K]), reject });
      this.pump();
    });
  }

  private pump(): void {
    if (this.inflight || this.queue.length === 0) return;
    this.inflight = this.queue.shift() ?? null;
    if (!this.inflight) return;
    this.log("out", this.inflight.line);
    this.transport.send(this.inflight.line);
  }

  private receive(line: string): void {
    this.log("in", line);
    const msg = parseIncoming(line);
    if (msg?.kind === "notify") {
      this.onNotify(msg.note);
      return;
    }
    const env = msg?.envelope ?? null;
    const p = this.inflight;
    if (!env || !p || env.id !== p.id) {
      console.warn("engine line with no matching request", line.slice(0, 200));
      return;
    }
    this.inflight = null;
    if (env.ok) p.resolve(env.result);
    else p.reject(new EngineError(env.error.code, env.error.message, p.op));
    this.pump();
  }

  private close(why: string): void {
    this.closed = why;
    const all = [...(this.inflight ? [this.inflight] : []), ...this.queue];
    this.inflight = null;
    this.queue = [];
    for (const p of all) p.reject(new EngineError("internal", why, p.op));
    this.onClose(why);
  }

  // ---- the requests, typed ----
  hello() { return this.request<"hello">({ op: "hello" }); }
  decks() { return this.request<"decks">({ op: "decks" }); }
  cards(numbers: string[]) { return this.request<"cards">({ op: "cards", numbers }); }
  cardList() { return this.request<"card_list">({ op: "card_list" }); }
  checkDeck(deck: string | DraftSpec) { return this.request<"check_deck">({ op: "check_deck", deck }); }
  start(o: { decks: [DeckRef, DeckRef]; seats: [SeatKind, SeatKind]; seed?: number; first?: Seat | null; check_decks?: boolean }) {
    return this.request<"start">({ op: "start", ...o });
  }
  view(game: string, seat: Seat) { return this.request<"view">({ op: "view", game, seat }); }
  decision(game: string, seat: Seat) { return this.request<"decision">({ op: "decision", game, seat }); }
  act(game: string, seat: Seat, decision: number, pick: { choice: number } | { answer: Answer }) {
    const req: ActReq = { op: "act", game, seat, decision, ...pick };
    return this.request<"act">(req);
  }
  try(game: string, seat: Seat, decision: number, pick: { choice: number } | { answer: Answer }) {
    return this.request<"try">({ op: "try", game, seat, decision, ...pick });
  }
  ai(game: string, level: AiLevel, repeat = false) { return this.request<"ai">({ op: "ai", game, level, repeat }); }
  events(game: string, seat: Seat, since: number) { return this.request<"events">({ op: "events", game, seat, since }); }
  end(game: string) { return this.request<"end">({ op: "end", game }); }
  openTable(o: { name?: string; deck?: DeckRef; port?: number; local?: boolean } = {}) { return this.request<"open_table">({ op: "open_table", ...o }); }
  closeTable() { return this.request<"close_table">({ op: "close_table" }); }
  table() { return this.request<"table">({ op: "table" }); }
  sit(o: { name?: string; deck?: DeckRef } = {}) { return this.request<"sit">({ op: "sit", ...o }); }
  leave() { return this.request<"leave">({ op: "leave" }); }
  startTable(o: { seed?: number; first?: Seat | null } = {}) { return this.request<"start_table">({ op: "start_table", ...o }); }
}
