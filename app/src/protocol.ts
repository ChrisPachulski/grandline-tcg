// The engine's wire protocol, version 1 (engine/PROTOCOL.md is the contract), as TypeScript types.
// Every request, reply, view, decision kind and event kind the protocol names. Sets the protocol calls
// open (kind, do, purpose, reason, phase) are typed with their known members plus OpenString, so code
// that switches on them keeps a default branch for what it does not know.

export type OpenString = string & { readonly __open?: never };
export type Seat = 1 | 2;
export type SeatKind = "human" | "ai";
export type AiLevel = "fast" | "full";
export type CardId = number;
export type CardNumber = string;

export type Area =
  | "deck" | "hand" | "trash" | "life" | "leader_area" | "character_area" | "stage_area" | "cost_area"
  | "don_deck" | "given_don" | "resolving" | OpenString;
export type Phase = "setup" | "mulligan" | "refresh" | "draw" | "don" | "main" | "end" | "game_over" | OpenString;
export type BattleStep = "attack" | "block" | "counter" | "damage" | OpenString;

export type ErrorCode =
  | "bad_json" | "bad_request" | "unknown_op" | "no_game" | "game_over" | "not_your_decision" | "stale_decision"
  | "bad_choice" | "illegal_choice" | "not_ai_seat" | "truth_not_allowed" | "illegal_deck" | "not_allowed" | "internal"
  | OpenString;

// ---- requests -------------------------------------------------------------------------------------------

export type DeckEntry = CardNumber | [CardNumber, number];
export interface DeckSpec { leader: CardNumber; cards: DeckEntry[] }
export type DeckRef = string | DeckSpec;
// A deck being built may have no Leader yet (check_deck only).
export interface DraftSpec { leader: CardNumber | null; cards: DeckEntry[] }

export interface HelloReq { op: "hello" }
export interface DecksReq { op: "decks" }
export interface CardsReq { op: "cards"; numbers?: CardNumber[]; deck?: string }
export interface CardListReq { op: "card_list" }
export interface CheckDeckReq { op: "check_deck"; deck: string | DraftSpec }
export interface StartReq {
  op: "start";
  decks?: [DeckRef, DeckRef];
  seats?: [SeatKind, SeatKind];
  seed?: number;
  first?: Seat | null;
  allow_truth?: boolean;
  check_decks?: boolean;
}
export interface ViewReq { op: "view"; game: string; seat: Seat }
export interface DecisionReq { op: "decision"; game: string; seat: Seat }
export interface ActReq { op: "act"; game: string; seat: Seat; decision?: number; choice?: number; answer?: Answer }
export interface TryReq { op: "try"; game: string; seat: Seat; decision?: number; choice?: number; answer?: Answer }
export interface AiReq { op: "ai"; game: string; repeat?: boolean; level?: AiLevel; capture?: boolean }
export interface EventsReq { op: "events"; game: string; seat: Seat; since: number }
export interface EndReq { op: "end"; game: string }
export interface TruthReq { op: "truth"; game: string }
export interface OpenTableReq { op: "open_table"; name?: string; deck?: DeckRef; port?: number; local?: boolean }
export interface CloseTableReq { op: "close_table" }
export interface TableReq { op: "table" }
export interface SitReq { op: "sit"; name?: string; deck?: DeckRef }
export interface LeaveReq { op: "leave" }
export interface StartTableReq { op: "start_table"; seed?: number; first?: Seat | null }

export type Request =
  | HelloReq | DecksReq | CardsReq | CardListReq | CheckDeckReq | StartReq | ViewReq | DecisionReq | ActReq | TryReq | AiReq | EventsReq | EndReq
  | TruthReq | OpenTableReq | CloseTableReq | TableReq | SitReq | LeaveReq | StartTableReq;
export type Op = Request["op"];

// ---- replies --------------------------------------------------------------------------------------------

export interface ProtocolError { code: ErrorCode; message: string }
export type Envelope =
  | { id: number | string | null; ok: true; result: unknown }
  | { id: number | string | null; ok: false; error: ProtocolError };

export interface Hello {
  protocol: number;
  engine: string;
  cards: number;
  decks: string[];
  ai_levels: AiLevel[];
  seat_kinds: SeatKind[];
}
export interface DeckList { id: string; leader: CardNumber; cards: [CardNumber, number][]; don: number }
export interface Decks { decks: DeckList[] }

export type Category = "leader" | "character" | "event" | "stage" | OpenString;
export interface Ability { id: string; kind: OpenString; text: string }
export interface CardRecord {
  number: CardNumber;
  name: string;
  category: Category;
  colors: string[];
  cost: number | null;
  power: number | null;
  counter: number | null;
  life: number | null;
  attributes: string[];
  types: string[];
  effect: string | null;
  trigger: string | null;
  keywords: string[];
  rarity: string | null;
  set: string | null;
  abilities: Ability[];
}
export interface Cards { cards: CardRecord[] }
// card_list: every card, the printed record without abilities, with the banned list and the copy limit
// (4, or null for a card whose own text allows any number).
export interface ListedCard extends Omit<CardRecord, "abilities"> { banned: boolean; copy_limit: number | null }
export interface CardList { cards: ListedCard[] }
export interface DeckProblem { code: OpenString; message: string; cards: CardNumber[] }
export interface DeckCheck { legal: boolean; leader: CardNumber | null; size: number; needs: number; don: number; problems: DeckProblem[] }

export interface Started { game: string; seed: number; seats: [SeatKind, SeatKind]; first_seat: Seat | null; seq: number }
export interface ActResult { decision: number; seq: number; events: WireEvent[] }
export interface TryResult { accepted: boolean; error: ProtocolError | null }
export interface AiResult { played: number; decision: number; seq: number; game_over: boolean; seconds: number; trace?: { seat: Seat; decision: number; answer: Answer }[] }
export interface EventsResult { seq: number; events: WireEvent[] }
export interface Ended { ended: string }
export interface TruthCard { id: CardId; number: CardNumber; face_up: boolean }
export interface TruthSeat {
  seat: Seat;
  deck: TruthCard[]; hand: TruthCard[]; life: TruthCard[]; trash: TruthCard[]; leader_area: TruthCard[];
  character_area: TruthCard[]; stage_area: TruthCard[]; don_deck: TruthCard[]; cost_area: TruthCard[];
  resolving: TruthCard[]; given_don: TruthCard[];
}
export interface Truth { seats: TruthSeat[] }
export interface TableHost { name: string; leader: CardNumber }
export interface TableGuest { name: string; leader: CardNumber; connected: boolean }
export type TableView =
  | { open: false }
  | { open: true; port: number; addresses: string[]; game: string | null; host: TableHost; guest: TableGuest | null };
export type SatResult = Extract<TableView, { open: true }> & { seat: Seat };
export interface TableStarted extends Started { seat: Seat; table: TableView }

export type TableNotify = { notify: "table"; table: TableView };
export type StartedNotify = { notify: "started"; game: string; seat: Seat; table: TableView };
export type ChangedNotify = { notify: "changed"; game: string; seq: number };
export type UnknownNotify = { notify: OpenString };
export type Notify = TableNotify | StartedNotify | ChangedNotify | UnknownNotify;
export const NOTIFY_KINDS = ["table", "started", "changed"] as const;

export interface Results {
  hello: Hello;
  decks: Decks;
  cards: Cards;
  card_list: CardList;
  check_deck: DeckCheck;
  start: Started;
  view: View;
  decision: WireDecision;
  act: ActResult;
  try: TryResult;
  ai: AiResult;
  events: EventsResult;
  end: Ended;
  truth: Truth;
  open_table: TableView;
  close_table: { open: false };
  table: TableView;
  sit: SatResult;
  leave: TableView;
  start_table: TableStarted;
}
export type RequestOf<K extends Op> = Extract<Request, { op: K }>;

// ---- the view (section 4) -------------------------------------------------------------------------------

export interface FieldCard {
  id: CardId;
  number: CardNumber;
  rested: boolean;
  power?: number;  // Leaders and Characters
  don?: CardId[];  // given DON!!
  keywords?: string[];
  cost?: number;   // Characters and Stages
  played_turn?: number;
}
export interface CostDon { id: CardId; rested: boolean }
export interface HandCard { id: CardId; number: CardNumber; category: Category; cost: number; counter: number }
export type LifeCard = { face_up: false } | { face_up: true; id: CardId; number: CardNumber };
export interface PileCard { id: CardId; number: CardNumber }
export interface SeatView {
  seat: Seat;
  leader: FieldCard;
  character_area: FieldCard[];
  stage_area: FieldCard[];
  cost_area: CostDon[];
  don_active: number;
  don_rested: number;
  don_deck_count: number;
  hand: HandCard[] | null;
  hand_count: number;
  deck_count: number;
  life: LifeCard[];
  life_count: number;
  trash: PileCard[];
  resolving: PileCard[];
}
export interface Battle { attacker: CardId; target: CardId; step: BattleStep }
export interface GameResult { winner: 0 | Seat; draw: boolean; reason: OpenString }
export interface View {
  game: string;
  seat: Seat;
  seq: number;
  decision: number;
  turn: number;
  active_seat: Seat;
  first_seat: 0 | Seat;
  phase: Phase;
  battle: Battle | null;
  result: GameResult | null;
  you: SeatView;
  opponent: SeatView;
}

// ---- decisions (section 5) ------------------------------------------------------------------------------

export interface OptionCard { id: CardId; number: CardNumber | null; seat: Seat | null; zone: Area | null }
type N<T> = T & { n: number };

export type FirstPlayerChoice = N<{ do: "go_first" }> | N<{ do: "go_second" }>;
export type MulliganChoice = N<{ do: "keep_hand" }> | N<{ do: "redraw_hand" }>;
export type PlayCardChoice = N<{ do: "play_card"; card: CardId; number: CardNumber; category: Category; cost: number }>;
export type GiveDonChoice = N<{ do: "give_don"; card: CardId; don?: CardId }>;
export type ActivateChoice = N<{ do: "activate_effect"; card: CardId; number: CardNumber; effect: string; text: string }>;
export type AttackChoice = N<{ do: "attack"; card: CardId; target: CardId }>;
export type EndTurnChoice = N<{ do: "end_turn" }>;
export type MainChoice = PlayCardChoice | GiveDonChoice | ActivateChoice | AttackChoice | EndTurnChoice;
export type BlockChoice = N<{ do: "block"; card: CardId }> | N<{ do: "no_block" }>;
export type CounterCardChoice = N<{
  do: "counter"; card: CardId; number: CardNumber; category: Category; counter: number; target?: CardId;
}>;
export type CounterChoice = CounterCardChoice | N<{ do: "no_counter" }>;
export type PickCardsChoice = N<{ do: "pick_cards"; cards: CardId[] }>;
export type OrderChoice = N<{ do: "order"; order: number[] }>;
export type TopOrBottomChoice = N<{ do: "top_or_bottom"; top: CardId[]; bottom: CardId[] }>;
export type PickNumberChoice = N<{ do: "pick_number"; value: number }>;
export type PickModesChoice = N<{ do: "pick_modes"; modes: number[] }>;
export type YesNoChoice = N<{ do: "yes" }> | N<{ do: "no" }>;
export type TriggerChoice = N<{ do: "use_trigger" }> | N<{ do: "skip_trigger" }>;
export type AnyChoice =
  | FirstPlayerChoice | MulliganChoice | MainChoice | BlockChoice | CounterChoice | PickCardsChoice | OrderChoice
  | TopOrBottomChoice | PickNumberChoice | PickModesChoice | YesNoChoice | TriggerChoice;

// An answer is a choice object without its number (or another answer with the same verb the rules allow).
type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;
export type Answer = DistributiveOmit<AnyChoice, "n">;

interface DecisionBase { game: string; decision: number; seq: number; deciding_seat: 0 | Seat }
interface Yours<K extends string, C> extends DecisionBase { kind: K; yours: true; choices: C[] }
export interface EffectContext {
  purpose: OpenString | null;  // target, ko, discard, don_minus, life, optional_effect, optional_cost, ...
  ability: string;
  text: string;
  source: OptionCard | null;
}

export type FirstPlayerDecision = Yours<"first_player", FirstPlayerChoice>;
export type MulliganDecision = Yours<"mulligan", MulliganChoice>;
export type MainDecision = Yours<"main", MainChoice>;
export type BlockDecision = Yours<"block", BlockChoice> & { attacker: CardId; target: CardId };
export type CounterDecision = Yours<"counter", CounterChoice> & { attacker: CardId; target: CardId };
export type PickCardsDecision = Yours<"pick_cards", PickCardsChoice> & EffectContext & {
  options: OptionCard[]; min: number; max: number; paying_cost: boolean; set_rule: boolean;
};
export interface EffectItem { effect: number; ability: string; text: string; card: OptionCard | CardId | null }
export type OrderDecision = Yours<"order", OrderChoice> & EffectContext & {
  cards?: OptionCard[]; effects?: EffectItem[]; one_end_for_all?: boolean;
};
export type TopOrBottomDecision = Yours<"top_or_bottom", TopOrBottomChoice> & EffectContext & {
  cards: OptionCard[]; one_end_for_all: boolean;
};
export type PickNumberDecision = Yours<"pick_number", PickNumberChoice> & EffectContext & { min: number; max: number };
export type PickModesDecision = Yours<"pick_modes", PickModesChoice> & EffectContext & { count: number; pick: number; mode_texts: string[] | null };
export type YesNoDecision = Yours<"yes_no", YesNoChoice> & EffectContext & { target?: CardId; process?: string };
export type TriggerDecision = Yours<"trigger", TriggerChoice> & EffectContext & { card: OptionCard };
export interface GameOverDecision extends DecisionBase { kind: "game_over"; yours: false; result: GameResult }
export interface WaitingDecision extends DecisionBase { kind: "waiting"; yours: false; waiting_on: OpenString }

export type YourDecision =
  | FirstPlayerDecision | MulliganDecision | MainDecision | BlockDecision | CounterDecision | PickCardsDecision
  | OrderDecision | TopOrBottomDecision | PickNumberDecision | PickModesDecision | YesNoDecision | TriggerDecision;
export type Decision = YourDecision | GameOverDecision | WaitingDecision;
export type DecisionKind = Decision["kind"];
// What the wire can hold: a kind this client knows, or one added to the protocol after it (section 7).
export interface UnknownDecision extends DecisionBase { kind: OpenString; yours: boolean; choices?: unknown[] }
export type WireDecision = Decision | UnknownDecision;
export const DECISION_KINDS: readonly DecisionKind[] = [
  "first_player", "mulligan", "main", "block", "counter", "pick_cards", "order", "top_or_bottom", "pick_number",
  "pick_modes", "yes_no", "trigger", "game_over", "waiting",
];
// Lists the engine caps (section 5): a list this long may not hold every legal answer.
export const CHOICE_CAPS: Partial<Record<DecisionKind, number>> = { pick_cards: 256, order: 24, top_or_bottom: 256 };

// ---- events (section 6) ---------------------------------------------------------------------------------

export interface EventCard { id: CardId; number: CardNumber }
interface Ev<K extends string> { seq: number; kind: K }
export type GameStartedEvent = Ev<"game_started"> & { seats: [SeatKind, SeatKind]; first_seat: Seat | null };
export type MulliganEvent = Ev<"mulligan"> & { seat: Seat; redraw: boolean };
export type TurnStartedEvent = Ev<"turn_started"> & { turn: number; seat: Seat };
export type PhaseStartedEvent = Ev<"phase_started"> & { phase: Phase; seat: Seat };
export type CardMovedEvent = Ev<"card_moved"> & {
  seat: Seat; from: Area; to: Area; reason: OpenString; card: EventCard | null;
};
export type CardPlayedEvent = Ev<"card_played"> & { seat: Seat; card: EventCard; from: Area; by_effect: boolean };
export type EventActivatedEvent = Ev<"event_activated"> & { seat: Seat; card: EventCard };
export type TriggerActivatedEvent = Ev<"trigger_activated"> & { seat: Seat; card: EventCard };
export type EffectStartedEvent = Ev<"effect_started"> & { card: EventCard | null; ability: string; text: string };
export type EffectEndedEvent = Ev<"effect_ended"> & { card: EventCard | null; ability: string; text: string };
export type CardRestedEvent = Ev<"card_rested"> & { seat: Seat; card: CardId };
export type CardSetActiveEvent = Ev<"card_set_active"> & { seat: Seat; card: CardId };
export type DonGivenEvent = Ev<"don_given"> & { seat: Seat; don: CardId; card: CardId };
export type DonTakenBackEvent = Ev<"don_taken_back"> & { seat: Seat; don: CardId; card: CardId };
export type DonReturnedEvent = Ev<"don_returned"> & { seat: Seat; dons: CardId[]; count: number };
export type AttackDeclaredEvent = Ev<"attack_declared"> & { seat: Seat; attacker: CardId; target: CardId };
export type BlockDeclaredEvent = Ev<"block_declared"> & { seat: Seat; blocker: CardId; attacker: CardId };
export type CounterUsedEvent = Ev<"counter_used"> & { seat: Seat; card: EventCard; target: CardId | null; power: number };
export type BattleStepEvent = Ev<"battle_step"> & { step: BattleStep };
export type BattleResultEvent = Ev<"battle_result"> & {
  attacker: CardId; target: CardId; attacker_power: number; target_power: number; attacker_won: boolean;
};
export type DamageDealtEvent = Ev<"damage_dealt"> & { seat: Seat; attacker: CardId };
export type LifeLostEvent = Ev<"life_lost"> & { seat: Seat; life_count: number; to: Area };
export type KnockedOutEvent = Ev<"knocked_out"> & { seat: Seat; card: EventCard };
export type BattleEndedEvent = Ev<"battle_ended"> & { attacker: CardId; target: CardId };
export type PowerChangedEvent = Ev<"power_changed"> & { card: CardId; power: number };
export type CardsRevealedEvent = Ev<"cards_revealed"> & { seat: Seat; cards: EventCard[] };
export type CardsLookedAtEvent = Ev<"cards_looked_at"> & { seat: Seat; owner: Seat; count: number; cards: EventCard[] | null };
export type DeckShuffledEvent = Ev<"deck_shuffled"> & { seat: Seat };
export type LifeCardTurnedEvent = Ev<"life_card_turned"> & { seat: Seat; face_up: boolean; card: EventCard | CardId | null };
export type ReplacementAppliedEvent = Ev<"replacement_applied"> & { seat: Seat; card: EventCard | CardId | null; process: string };
export type GameOverEvent = Ev<"game_over"> & { winner: 0 | Seat; loser: 0 | Seat; reason: OpenString; draw: boolean };
export type EngineNoteEvent = Ev<"engine_note"> & { type: string };

export type GameEvent =
  | GameStartedEvent | MulliganEvent | TurnStartedEvent | PhaseStartedEvent | CardMovedEvent | CardPlayedEvent
  | EventActivatedEvent | TriggerActivatedEvent | EffectStartedEvent | EffectEndedEvent | CardRestedEvent
  | CardSetActiveEvent | DonGivenEvent | DonTakenBackEvent | DonReturnedEvent | AttackDeclaredEvent
  | BlockDeclaredEvent | CounterUsedEvent | BattleStepEvent | BattleResultEvent | DamageDealtEvent | LifeLostEvent
  | KnockedOutEvent | BattleEndedEvent | PowerChangedEvent | CardsRevealedEvent | CardsLookedAtEvent
  | DeckShuffledEvent | LifeCardTurnedEvent | ReplacementAppliedEvent | GameOverEvent | EngineNoteEvent;
export type EventKind = GameEvent["kind"];
export interface UnknownEvent { seq: number; kind: OpenString }
export type WireEvent = GameEvent | UnknownEvent;
export const EVENT_KINDS: readonly EventKind[] = [
  "game_started", "mulligan", "turn_started", "phase_started", "card_moved", "card_played", "event_activated",
  "trigger_activated", "effect_started", "effect_ended", "card_rested", "card_set_active", "don_given",
  "don_taken_back", "don_returned", "attack_declared", "block_declared", "counter_used", "battle_step",
  "battle_result", "damage_dealt", "life_lost", "knocked_out", "battle_ended", "power_changed", "cards_revealed",
  "cards_looked_at", "deck_shuffled", "life_card_turned", "replacement_applied", "game_over", "engine_note",
];

// ---- narrowing helpers (the wire holds unknown JSON; these are the only places it is trusted) ----------

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

export function parseEnvelope(line: string): Envelope | null {
  let v: unknown;
  try {
    v = JSON.parse(line);
  } catch {
    return null;
  }
  if (!isRecord(v) || typeof v.ok !== "boolean") return null;
  const id = typeof v.id === "number" || typeof v.id === "string" ? v.id : null;
  if (v.ok) return { id, ok: true, result: v.result };
  const err = isRecord(v.error) ? v.error : {};
  return {
    id,
    ok: false,
    error: { code: typeof err.code === "string" ? err.code : "internal", message: String(err.message ?? "") },
  };
}

export type Incoming = { kind: "reply"; envelope: Envelope } | { kind: "notify"; note: Notify };

export function parseIncoming(line: string): Incoming | null {
  let v: unknown;
  try {
    v = JSON.parse(line);
  } catch {
    return null;
  }
  if (!isRecord(v)) return null;
  if (typeof v.notify === "string") return { kind: "notify", note: v as Notify };
  if (typeof v.ok !== "boolean") return null;
  const id = typeof v.id === "number" || typeof v.id === "string" ? v.id : null;
  if (v.ok) return { kind: "reply", envelope: { id, ok: true, result: v.result } };
  const err = isRecord(v.error) ? v.error : {};
  return {
    kind: "reply",
    envelope: {
      id,
      ok: false,
      error: { code: typeof err.code === "string" ? err.code : "internal", message: String(err.message ?? "") },
    },
  };
}

export const isKnownDecision = (d: WireDecision): d is Decision => (DECISION_KINDS as readonly string[]).includes(d.kind);
// A decision the seat answers or the game's end; null for waiting and for kinds this client does not know.
export const asAnswerable = (d: WireDecision): YourDecision | GameOverDecision | null =>
  d.kind !== "waiting" && isKnownDecision(d) ? (d as YourDecision | GameOverDecision) : null;
export const isKnownEvent = (e: WireEvent): e is GameEvent => (EVENT_KINDS as readonly string[]).includes(e.kind);
