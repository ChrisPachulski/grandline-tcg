// Types for the browser client (browser/web/*.js), which are plain scripts (not ES modules) sharing one global scope; JSDoc names
// them as Wire.View, Wire.Decision and so on. Two layers:
// 1. The engine's wire protocol, version 1 (engine/PROTOCOL.md is the contract): every request, reply, view,
//    decision kind and event kind serve.py names. engine/check_contract.py checks the op names (Results), error
//    codes (ErrorCode), decision kinds (DecisionKind) and event kinds (EventKind) against serve.py.
// 2. What browser/gui.py and browser/rooms.py add on top when they answer the page: labelled choices, the guided
//    lesson step, the token, settings, history and card records.
// Sets the protocol calls open (kind, do, purpose, reason, phase) carry their known members plus OpenString, so code
// that switches on them keeps a default branch for what it does not know.

declare namespace Wire {
  type OpenString = string & { readonly __open?: never };
  type Seat = 1 | 2;
  type SeatKind = "human" | "ai";
  type Difficulty = "deckhand" | "sailor" | "mate" | "rookie" | "fast" | "full";
  type RivalStyle = "pressure" | "control" | "guard";
  type AiLevel = Difficulty | "lesson" | "admiral" | `${Difficulty}:${RivalStyle}`;
  type CardId = number;
  type CardNumber = string;

  type Area =
    | "deck" | "hand" | "trash" | "life" | "leader_area" | "character_area" | "stage_area" | "cost_area"
    | "don_deck" | "given_don" | "resolving" | OpenString;
  type Phase = "setup" | "mulligan" | "refresh" | "draw" | "don" | "main" | "end" | "game_over" | OpenString;
  type BattleStep = "attack" | "block" | "counter" | "damage" | OpenString;

  type ErrorCode =
    | "bad_json" | "bad_request" | "unknown_op" | "no_game" | "game_over" | "not_your_decision" | "stale_decision"
    | "bad_choice" | "illegal_choice" | "not_ai_seat" | "truth_not_allowed" | "illegal_deck"
    | "rust_server_only" | "internal";

  // ---- requests (PROTOCOL.md section 3) -----------------------------------------------------------------

  type DeckEntry = CardNumber | [CardNumber, number];
  interface DeckSpec { leader: CardNumber; cards: DeckEntry[] }
  type DeckRef = string | DeckSpec;
  // A deck being built may have no Leader yet (check_deck only).
  interface DraftSpec { leader: CardNumber | null; cards: DeckEntry[] }

  interface HelloReq { op: "hello" }
  interface DecksReq { op: "decks" }
  interface CardsReq { op: "cards"; numbers?: CardNumber[]; deck?: string }
  interface CardListReq { op: "card_list" }
  interface CheckDeckReq { op: "check_deck"; deck: string | DraftSpec }
  interface StartReq {
    op: "start";
    decks?: [DeckRef, DeckRef];
    seats?: [SeatKind, SeatKind];
    seed?: number;
    first?: Seat | null;
    sealed?: Seat[];       // the seats whose hidden cards never decide who is asked; default both when two people play.
                           // With any seat sealed, card ids belong to a seat and last only while it can see the card
    id_seed?: number;      // what the card ids are shuffled from; default the seed
    allow_truth?: boolean;
    check_decks?: boolean;
  }
  interface ViewReq { op: "view"; game: string; seat: Seat }
  interface DecisionReq { op: "decision"; game: string; seat: Seat }
  interface ActReq { op: "act"; game: string; seat: Seat; decision?: number; choice?: number; answer?: Answer }
  interface TryReq { op: "try"; game: string; seat: Seat; decision?: number; choice?: number; answer?: Answer }
  interface AiReq { op: "ai"; game: string; repeat?: boolean; level?: AiLevel; capture?: boolean }
  interface EventsReq { op: "events"; game: string; seat: Seat; since: number }
  interface EndReq { op: "end"; game: string }
  interface TruthReq { op: "truth"; game: string; seat?: Seat }
  interface ReviewReq { op: "review"; game: string; seat: Seat; top?: number; quick?: boolean }

  type Request =
    | HelloReq | DecksReq | CardsReq | CardListReq | CheckDeckReq | StartReq | ViewReq | DecisionReq | ActReq
    | TryReq | AiReq | EventsReq | EndReq | TruthReq | ReviewReq;
  type Op = Request["op"];

  // ---- replies ------------------------------------------------------------------------------------------

  interface ProtocolError { code: ErrorCode | OpenString; message: string }
  type Envelope =
    | { id: number | string | null; ok: true; result: unknown }
    | { id: number | string | null; ok: false; error: ProtocolError };

  interface Hello {
    protocol: number;
    engine: string;
    cards: number;
    decks: string[];
    ai_levels: AiLevel[];
    seat_kinds: SeatKind[];
  }
  interface DeckList { id: string; leader: CardNumber; cards: [CardNumber, number][]; don: number }
  interface Decks { decks: DeckList[] }

  type Category = "leader" | "character" | "event" | "stage" | OpenString;
  interface Ability { id: string; kind: OpenString; text: string }
  interface CardRecord {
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
  interface Cards { cards: CardRecord[] }
  // card_list: every card, the printed record without abilities, with the banned list and the copy limit
  // (4, or null for a card whose own text allows any number).
  interface ListedCard extends Omit<CardRecord, "abilities"> { banned: boolean; copy_limit: number | null }
  interface CardList { cards: ListedCard[] }
  // missing: added by a private host to its 'unowned' problem, copies still to collect per card.
  interface DeckProblem { code: OpenString; message: string; cards: CardNumber[]; missing?: Record<CardNumber, number> }
  interface DeckCheck {
    legal: boolean; leader: CardNumber | null; size: number; needs: number; don: number; problems: DeckProblem[];
  }

  // seed: for the host alone, never sent to a seat: whoever holds it can recompute every deck order. A seed the engine
  // drew has 128 bits, more than a JavaScript number holds.
  // Between two people a CardId belongs to one seat and lasts while that seat can see or know the card (PROTOCOL.md 2).
  interface Started { game: string; seed: number; seats: [SeatKind, SeatKind]; first_seat: Seat | null; seq: number }
  interface ActResult { decision: number; seq: number; events: WireEvent[] }
  interface TryResult { accepted: boolean; error: string | null }
  interface AiTrace { seat: Seat; decision: number; answer: Answer }
  interface AiResult {
    played: number; decision: number; seq: number; game_over: boolean; seconds: number; trace?: AiTrace[];
  }
  interface EventsResult { seq: number; events: WireEvent[] }
  interface Ended { ended: string }
  interface TruthCard { id: CardId | null; number: CardNumber; face_up: boolean }
  interface TruthSeat {
    seat: Seat;
    deck: TruthCard[]; hand: TruthCard[]; life: TruthCard[]; trash: TruthCard[]; leader_area: TruthCard[];
    character_area: TruthCard[]; stage_area: TruthCard[]; don_deck: TruthCard[]; cost_area: TruthCard[];
    resolving: TruthCard[]; given_don: TruthCard[];
  }
  interface Truth { seats: TruthSeat[] }

  // The result of each op, by op name.
  interface Results {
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
    review: Review;
  }

  // ---- the match review (engine-rs/src/review.rs; the Rust server only), a finished game only -------------
  interface ReviewDecision {
    step: number;            // the decision number in the game
    kind: DecisionKind | OpenString;
    played: string;          // the answer played, in words
    better: string;          // the answer the review would have played
    chance_best: number;     // winning chance (0 to 1) after the better answer
    chance_played: number;
    lost: number;            // chance_best - chance_played, 0 under the noise floor
  }
  interface ReviewTurn { turn: number; own_turn: boolean; lost: number; decisions: number; worst: ReviewDecision | null }
  interface Review {
    seat: Seat;
    winner: Seat | 0;
    won: boolean;
    turns: ReviewTurn[];
    marked: number[];        // the turns that lost the most winning chance, worst first
    total_lost: number;
    chance: { turn: number; chance: number }[];   // the seat's winning chance at the end of each turn
  }

  // ---- the view (section 4) -----------------------------------------------------------------------------

  interface FieldCard {
    id: CardId;
    number: CardNumber;
    rested: boolean;
    power?: number;  // Leaders and Characters
    don?: CardId[];  // given DON!!
    keywords?: string[];
    cost?: number;   // Characters and Stages
    played_turn?: number;
  }
  interface CostDon { id: CardId; rested: boolean }
  interface HandCard { id: CardId; number: CardNumber; category: Category; cost: number; counter: number }
  type LifeCard = { face_up: false } | { face_up: true; id: CardId; number: CardNumber };
  interface PileCard { id: CardId; number: CardNumber }
  interface SeatView {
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
  // Between two people attacker or target is null once that card has left this seat's sight.
  interface Battle { attacker: CardId | null; target: CardId | null; step: BattleStep }
  interface GameResult { winner: 0 | Seat; draw: boolean; reason: OpenString;
    cause?: "away" | "clock" }  // a concession the host made for a matched player who left or did not choose (rooms.forfeit)
  interface View {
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

  // ---- decisions (section 5) ----------------------------------------------------------------------------

  type DecisionKind =
    | "first_player" | "mulligan" | "main" | "block" | "counter" | "pick_cards" | "order" | "top_or_bottom"
    | "pick_number" | "pick_modes" | "yes_no" | "trigger" | "game_over" | "waiting";

  interface OptionCard {
    id: CardId; number: CardNumber | null; seat: Seat | null; zone: Area | null;
    // A card of the deciding player's own deck, shown to them because they are searching it.
    searched?: true;
  }
  type N<T> = T & { n: number };

  type FirstPlayerChoice = N<{ do: "go_first" }> | N<{ do: "go_second" }>;
  type MulliganChoice = N<{ do: "keep_hand" }> | N<{ do: "redraw_hand" }>;
  type PlayCardChoice = N<{ do: "play_card"; card: CardId; number: CardNumber; category: Category; cost: number }>;
  type GiveDonChoice = N<{ do: "give_don"; card: CardId; don?: CardId }>;
  type ActivateChoice = N<{ do: "activate_effect"; card: CardId; number: CardNumber; effect: string; text: string }>;
  type AttackChoice = N<{ do: "attack"; card: CardId; target: CardId }>;
  type EndTurnChoice = N<{ do: "end_turn" }>;
  type MainChoice = PlayCardChoice | GiveDonChoice | ActivateChoice | AttackChoice | EndTurnChoice;
  type BlockChoice = N<{ do: "block"; card: CardId }> | N<{ do: "no_block" }>;
  type CounterCardChoice = N<{
    do: "counter"; card: CardId; number: CardNumber; category: Category; counter: number; target?: CardId;
  }>;
  type CounterChoice = CounterCardChoice | N<{ do: "no_counter" }>;
  type PickCardsChoice = N<{ do: "pick_cards"; cards: CardId[] }>;
  type OrderChoice = N<{ do: "order"; order: number[] }>;
  type TopOrBottomChoice = N<{ do: "top_or_bottom"; top: CardId[]; bottom: CardId[] }>;
  type PickNumberChoice = N<{ do: "pick_number"; value: number }>;
  type PickModesChoice = N<{ do: "pick_modes"; modes: number[] }>;
  type YesNoChoice = N<{ do: "yes" }> | N<{ do: "no" }>;
  type TriggerChoice = N<{ do: "use_trigger" }> | N<{ do: "skip_trigger" }>;
  type AnyChoice =
    | FirstPlayerChoice | MulliganChoice | MainChoice | BlockChoice | CounterChoice | PickCardsChoice | OrderChoice
    | TopOrBottomChoice | PickNumberChoice | PickModesChoice | YesNoChoice | TriggerChoice;

  // An answer is a choice object without its number (or another answer with the same verb the rules allow).
  type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;
  type Answer = DistributiveOmit<AnyChoice, "n">;

  interface DecisionBase { game: string; decision: number; seq: number; deciding_seat: 0 | Seat }
  interface Yours<K extends DecisionKind, C> extends DecisionBase { kind: K; yours: true; choices: C[] }
  interface EffectContext {
    purpose: OpenString | null;  // target, ko, discard, don_minus, life, optional_effect, optional_cost, ...
    ability: string | null;
    text: string;
    source: OptionCard | null;
  }

  type FirstPlayerDecision = Yours<"first_player", FirstPlayerChoice>;
  type MulliganDecision = Yours<"mulligan", MulliganChoice>;
  type MainDecision = Yours<"main", MainChoice>;
  type BlockDecision = Yours<"block", BlockChoice> & { attacker: CardId; target: CardId };
  type CounterDecision = Yours<"counter", CounterChoice> & { attacker: CardId; target: CardId };
  type PickCardsDecision = Yours<"pick_cards", PickCardsChoice> & EffectContext & {
    options: OptionCard[]; min: number; max: number; paying_cost: boolean; set_rule: boolean;
  };
  interface EffectItem { effect: number; ability: string; text: string; card: OptionCard | null }
  type OrderDecision = Yours<"order", OrderChoice> & EffectContext & {
    cards?: OptionCard[]; effects?: EffectItem[]; one_end_for_all?: boolean;
  };
  type TopOrBottomDecision = Yours<"top_or_bottom", TopOrBottomChoice> & EffectContext & {
    cards: OptionCard[]; one_end_for_all: boolean;
  };
  type PickNumberDecision = Yours<"pick_number", PickNumberChoice> & EffectContext & { min: number; max: number };
  type PickModesDecision = Yours<"pick_modes", PickModesChoice> & EffectContext & {
    count: number; pick: number; mode_texts: string[];
  };
  type YesNoDecision = Yours<"yes_no", YesNoChoice> & EffectContext & { target?: OptionCard; process?: string | null };
  type TriggerDecision = Yours<"trigger", TriggerChoice> & EffectContext & { card: OptionCard };
  interface GameOverDecision extends DecisionBase { kind: "game_over"; yours: false; result: GameResult }
  interface WaitingDecision extends DecisionBase { kind: "waiting"; yours: false; waiting_on: OpenString }

  type YourDecision =
    | FirstPlayerDecision | MulliganDecision | MainDecision | BlockDecision | CounterDecision | PickCardsDecision
    | OrderDecision | TopOrBottomDecision | PickNumberDecision | PickModesDecision | YesNoDecision | TriggerDecision;
  type Decision = YourDecision | GameOverDecision | WaitingDecision;
  // What the wire can hold: a kind this client knows, or one added to the protocol after it (section 7).
  interface UnknownDecision extends DecisionBase { kind: OpenString; yours: boolean; choices?: unknown[] }
  type WireDecision = Decision | UnknownDecision;
  // Lists the engine caps (section 5): pick_cards 256, order 24, top_or_bottom 256 choices. A list this long may
  // not hold every legal answer.

  // ---- events (section 6) -------------------------------------------------------------------------------

  type EventKind =
    | "game_started" | "mulligan" | "turn_started" | "phase_started" | "card_moved" | "card_played"
    | "event_activated" | "trigger_activated" | "effect_started" | "effect_ended" | "card_rested"
    | "card_set_active" | "don_given" | "don_taken_back" | "don_returned" | "attack_declared" | "block_declared"
    | "counter_used" | "battle_step" | "battle_result" | "damage_dealt" | "life_lost" | "knocked_out"
    | "battle_ended" | "power_changed" | "cards_revealed" | "cards_looked_at" | "deck_shuffled"
    | "life_card_turned" | "replacement_applied" | "game_over" | "engine_note";

  interface EventCard { id: CardId; number: CardNumber }
  interface Ev<K extends EventKind> { seq: number; kind: K }
  type GameStartedEvent = Ev<"game_started"> & { seats: [SeatKind, SeatKind]; first_seat: Seat | null };
  type MulliganEvent = Ev<"mulligan"> & { seat: Seat; redraw: boolean };
  type TurnStartedEvent = Ev<"turn_started"> & { turn: number; seat: Seat };
  type PhaseStartedEvent = Ev<"phase_started"> & { phase: Phase; seat: Seat };
  type CardMovedEvent = Ev<"card_moved"> & {
    seat: Seat; from: Area; to: Area; reason: OpenString; card: EventCard | null;
  };
  type CardPlayedEvent = Ev<"card_played"> & { seat: Seat; card: EventCard; from: Area; by_effect: boolean };
  type EventActivatedEvent = Ev<"event_activated"> & { seat: Seat; card: EventCard };
  type TriggerActivatedEvent = Ev<"trigger_activated"> & { seat: Seat; card: EventCard };
  type EffectStartedEvent = Ev<"effect_started"> & { card: EventCard | null; ability: string; text: string };
  type EffectEndedEvent = Ev<"effect_ended"> & { card: EventCard | null; ability: string; text: string };
  type CardRestedEvent = Ev<"card_rested"> & { seat: Seat; card: CardId | null };
  type CardSetActiveEvent = Ev<"card_set_active"> & { seat: Seat; card: CardId | null };
  type DonGivenEvent = Ev<"don_given"> & { seat: Seat; don: CardId | null; card: CardId | null };
  type DonTakenBackEvent = Ev<"don_taken_back"> & { seat: Seat; don: CardId | null; card: CardId | null };
  type DonReturnedEvent = Ev<"don_returned"> & { seat: Seat; dons: CardId[]; count: number };
  type AttackDeclaredEvent = Ev<"attack_declared"> & { seat: Seat; attacker: CardId; target: CardId };
  type BlockDeclaredEvent = Ev<"block_declared"> & { seat: Seat; blocker: CardId; attacker: CardId };
  type CounterUsedEvent = Ev<"counter_used"> & {
    seat: Seat; card: EventCard | null; target: CardId | null; power: number;
  };
  type BattleStepEvent = Ev<"battle_step"> & { step: BattleStep };
  type BattleResultEvent = Ev<"battle_result"> & {
    attacker: CardId; target: CardId; attacker_power: number; target_power: number; attacker_won: boolean;
  };
  type DamageDealtEvent = Ev<"damage_dealt"> & { seat: Seat; attacker: CardId | null };
  type LifeLostEvent = Ev<"life_lost"> & { seat: Seat; life_count: number; to: Area };
  type KnockedOutEvent = Ev<"knocked_out"> & { seat: Seat; card: EventCard };
  type BattleEndedEvent = Ev<"battle_ended"> & { attacker: CardId; target: CardId };
  type PowerChangedEvent = Ev<"power_changed"> & { card: CardId | null; power: number };
  type CardsRevealedEvent = Ev<"cards_revealed"> & { seat: Seat; cards: EventCard[] };
  type CardsLookedAtEvent = Ev<"cards_looked_at"> & {
    seat: Seat; owner: Seat; count: number; cards: EventCard[] | null;
  };
  type DeckShuffledEvent = Ev<"deck_shuffled"> & { seat: Seat };
  type LifeCardTurnedEvent = Ev<"life_card_turned"> & {
    seat: Seat; face_up: boolean; card: EventCard | { id: CardId; number: null };
  };
  type ReplacementAppliedEvent = Ev<"replacement_applied"> & { seat: Seat; card: CardId | null; process: string };
  type GameOverEvent = Ev<"game_over"> & { winner: 0 | Seat; loser: 0 | Seat; reason: OpenString; draw: boolean };
  type EngineNoteEvent = Ev<"engine_note"> & { type: string };

  type GameEvent =
    | GameStartedEvent | MulliganEvent | TurnStartedEvent | PhaseStartedEvent | CardMovedEvent | CardPlayedEvent
    | EventActivatedEvent | TriggerActivatedEvent | EffectStartedEvent | EffectEndedEvent | CardRestedEvent
    | CardSetActiveEvent | DonGivenEvent | DonTakenBackEvent | DonReturnedEvent | AttackDeclaredEvent
    | BlockDeclaredEvent | CounterUsedEvent | BattleStepEvent | BattleResultEvent | DamageDealtEvent | LifeLostEvent
    | KnockedOutEvent | BattleEndedEvent | PowerChangedEvent | CardsRevealedEvent | CardsLookedAtEvent
    | DeckShuffledEvent | LifeCardTurnedEvent | ReplacementAppliedEvent | GameOverEvent | EngineNoteEvent;
  interface UnknownEvent { seq: number; kind: OpenString }
  type WireEvent = GameEvent | UnknownEvent;

  // ---- what browser/gui.py and browser/rooms.py add ----------------------------------------------------

  // A card record in the server's library: card_list plus standard (legal in the current Standard rotation);
  // banned follows the format snapshot (browser/web/formats.json), not the engine's list.
  type LibraryCard = ListedCard & { standard: boolean };
  // A choice with its words (play.choice_text).
  type Labelled<C> = C & { label: string };
  // A decision as the page receives it: every choice labelled; lesson is the step number (from 1) of a guided
  // game, whose decisions list only the marked choice.
  type TableAsk<D = WireDecision> = D extends { choices: (infer C)[] }
    ? Omit<D, "choices"> & { choices: Labelled<C>[]; lesson?: number }
    : D;

  // POST /table {op: "state" | "new" | "move" | "advance" | "concede" | "takeback"}: the solo table (gui.Table.step, Table.update).
  // concede needs the token alone and ends the match as a loss with reason "concession", whoever is deciding.
  // takeback answers with the state of the question the player answered last, as it was then, under a new token (replays.take_back).
  interface SoloSettings {
    deck: DeckRef;
    opponent?: DeckRef;    // the computer's deck list: sent only once the match is over (Rematch, Next rival, Replay)
    first: "you" | "ai" | "roll";
    level: Difficulty | "admiral";   // admiral: no rival style; only where the catalog says admiral
    style?: RivalStyle;
    seed?: number;         // sent only once the match is over (the history's Seed line and Replay)
    sealed?: boolean;      // the computer's seat is sealed (PROTOCOL.md 5); absent in the lesson and in older saves
    mode: OpenString;      // a key of formats.MODES
    draft?: unknown;       // the draft record a draft match started from
    pool?: unknown;        // the Sealed run a match of it started from
    lesson?: string;       // mode guided: the game of the course; absent for the Guided First Game
  }
  // How far a guided game of the course is: the words of the step it marks, or of its end once its point is made. The match can
  // still be open then; the result says winner 1 and reason "lesson" (gui.Table.told).
  interface CourseStep { id: string; title: string; step: number; steps: number; say?: string; end?: string }
  // A game of the course as the catalog lists it (formats.course). Its line stays on the server.
  interface CourseGame { id: string; title: string; topic: string; about: string; deck: string; opponent: string; steps?: number }
  interface TableState {
    token: string;                          // sent back with the next new, move, advance, concede or takeback
    settings: SoloSettings;
    view: View;                             // seat 1
    ask: TableAsk;
    history: string[];                      // the battle log in words, oldest first, at most 150 lines
    cards: Record<CardNumber, LibraryCard>; // the records of both decks
    events: WireEvent[];                    // what the last move or advance caused; empty for every other op
    saveWarning?: "save failed" | "incompatible";
    untouched?: true;                       // your main phase offers more than ending the turn, and nothing was done in it yet
    unable?: Record<string, string>;        // in your main phase: card id -> why that card of yours has no move, where it is certain
    looked?: EventCard[];                   // entire visible group, only during this seat's corresponding pick
    seen_hand?: CardNumber[];               // cards this seat saw go into the rival's hand and that are certainly still there (play.seen_hand)
    takeback?: boolean;                     // whether a move can be taken back now; left out of a match that never allows it and once it is over
    takebacks?: number;                     // how many moves were taken back in this match: from the first one on it is practice
    binding?: true;                         // an open event or ranked match: no new one takes its place before it ends or is conceded (gui.Table.binding)
    course?: CourseStep;                    // only in a guided game of the course
    earned?: 0;                             // sent once the match was conceded, or ended as practice: it pays nothing and counts toward no reward
    replay?: true;                          // never sent: the page marks a step of a recorded match with it (watch.js)
  }

  // One Sealed run (pools.py): opened counts the packs seen, results are by match token, null for a draw. version is the host's.
  interface PoolRun { edition: string; rules: number; seed: number; opened: number; leader: CardNumber | null; chosen: CardNumber[]; level: OpenString;
    results: Record<string, boolean | null>; version?: number }
  // POST /table {op: "pool", pool: PoolRun, build} (pools.state): the packs the seed deals, the Leaders lent, the check of the deck so far,
  // the Leaders of the captains already met and, when build was asked for, a deck. A host keeps the run and sends it back.
  interface PoolState { packs: CardNumber[][]; leaders: CardNumber[]; check: { legal: boolean; don: number; problems: DeckProblem[] }; met: CardNumber[];
    suggest?: { leader: CardNumber; chosen: CardNumber[] }; run?: PoolRun }
  // An event's deck in the deck builder (library.js): the cards and copies it may use, its size, and who checks and keeps it.
  interface EventDeck { title: string; play: string; size: number; leader: CardNumber | null; cards: [CardNumber, number][]; leaders: CardNumber[];
    copies: Map<CardNumber, number>; check(deck: BuiltDeck): Promise<PoolState["check"]>; suggest(): Promise<BuiltDeck>; start(): void; left(deck: BuiltDeck): void }
  interface BuiltDeck { leader: CardNumber | null; cards: [CardNumber, number][] }

  // POST /list {list, picks: a line's text -> the card number picked for it} (lists.read): a pasted deck list as a deck.
  // missed: the lines left out and why. choices: the names that fit several cards; number is the pick, null until there is one.
  interface ReadList {
    leader: CardNumber | null; cards: [CardNumber, number][]; size: number;
    missed: { line: number; text: string; why: string }[];
    choices: { line: number; text: string; copies: number; options: CardNumber[]; number: CardNumber | null }[];
  }

  // POST /replay (gui.Handler.replay, replays.py): finished solo matches step by step, and problem reports.
  // {op: "list"} -> Recordings; {op: "record", token} -> Recording, for a browser that keeps its own history;
  // {op: "watch", token | record} -> Replay; {op: "report", text, window, log, view, step, token | record} -> SavedReport.
  interface Recordings { rules: string; kept: Record<string, boolean> }  // match token -> can be asked for; one from other rules may still be refused
  // record: packed by the server, never read by the page. lasting: it says how the match ended, so another version can try it.
  interface Recording { record: string; rules: string; lasting?: true }
  interface ReplayFrame {
    view: View;                    // seat 1, as it was sent in the match
    ask: { kind: OpenString; decision: number; seq: number; yours: boolean; deciding_seat: 0 | Seat; purpose?: string | null; text?: string; result?: GameResult };
    events: WireEvent[];           // what the step before this position caused
    log: string[];                 // the lines this step added to the battle log
    did?: string;                  // your own answer that led here, in the words of its button
    rival?: CardNumber[];          // the computer's hand; only in a match that is over
  }
  interface Replay {
    frames: ReplayFrame[]; cards: Record<CardNumber, LibraryCard>; settings: { mode: OpenString; level: OpenString; style?: RivalStyle };
    // With study:true, only after verifying a finished non-lesson. Attacks index frames before the player chose.
    study?: { ticket: string; review: boolean; attacks: number[] };
    example?: number;              // POST /replay {op: "example"} opens a bundled recording at this decision
  }
  // Browser service commands on /replay only. No new engine messages. A practice state has no live game settings or rewards.
  type StudyRequest = { ticket: string; profileDevice?: string } & (
    { op: "coach" } | { op: "explore"; step: number } |
    { op: "practice"; action: "state" | "release" } |
    { op: "practice"; action: "start"; step: number; boost?: number } |
    { op: "practice"; action: "move" | "advance" | "undo" | "reset" | "leave" | "concede"; token: string; decision: number; choice?: number; answer?: Answer }
  );
  interface ExampleRequest {
    op: "example"; profileDevice?: string;
    exercise?: "pressure" | "search" | "pick" | "defend" | "finish" | "attack" |
      "order" | "mulligan" | "curve" | "cost" | "rescue" | "counter";
  }
  type CupLevel = "fast" | "full" | "admiral";
  type CupMinutes = 0 | 10 | 25 | 35;
  type CupRequest = { op: "cup"; profileDevice?: string } & (
    { action: "begin"; deck: DeckRef; opponents: [string, string, string]; level: CupLevel; minutes: CupMinutes; assisted?: boolean } |
    { action: "status"; ticket: string } |
    { action: "next"; ticket: string; after: 1 | 2 } |
    { action: "record"; ticket: string; number: 1 | 2 | 3 }
  );
  interface CupResult extends GameResult { turn: number; seconds: number; replay: boolean }
  interface CupStatus {
    round: 1 | 2 | 3; leader: CardNumber; opponents: [CardNumber, CardNumber, CardNumber];
    level: CupLevel; minutes: CupMinutes; remaining: number | null; assisted: boolean; results: CupResult[];
  }
  type CupReply = (CupStatus & { ticket: string }) | { record: string };
  interface HintRequest { op: "hint"; token: string; decision: number; ticket?: string; profileDevice?: string; forecast?: boolean; focus?: number }
  interface ForecastRow {
    choice: number; chance: number; close: boolean;
    life: number; hand: number; board: number; rivalLife: number; rivalHand: number; rivalBoard: number;
    outcomes: {next: number | null; frequency: number; searches: number; blocks: number; counters: number; lifeHits: number; wins: number; losses: number};
  }
  interface Hint {
    decision: number; choice: number | null; // only an index into the player's own legal moves
    forecast?: { samples: number; turns: number; rows: ForecastRow[] };
  }
  interface PracticeState extends Pick<TableState, "token"|"view"|"ask"|"history"|"cards"|"events"|"untouched"|"unable"|"looked"|"seen_hand"> {
    settings: Replay["settings"]; earned: 0; practice: { step: number; count: number; moves: string[] };
    cup?: CupStatus;
  }
  interface AttackTrials {
    step: number; level: "fast";
    lines: { don: number; left: number; power: number; defense: number; blocked: boolean; blocker: string | null;
             counters: number; life: number; hand: number; ko: boolean; landed: boolean | null; result: GameResult | null }[];
  }
  interface ProblemReport {
    format: "grandline-report"; version: 1; made: string; text: string; app: string; rules: string;
    window: Record<string, number | string>;
    match: string | null;          // a Recording's record; null for a match between two people, or one still under way in a browser
    step: number | null;           // the position the report is about
    log: string[]; view: View | null;
  }
  // The Mac window writes the file and says where (saved); any other page gets the report to download.
  interface SavedReport { name: string; whole: boolean; saved?: string; report?: ProblemReport }

  // POST /room: two-player tables (rooms.Rooms.update).
  interface RoomPlayer { name: string; face: CardNumber; leader: CardNumber; online: boolean }
  interface RoomState extends Omit<TableState, "settings" | "saveWarning"> {
    settings: { level: "human"; mode?: OpenString };  // mode: the matchmaking queue
    players: RoomPlayer[];
  }
  interface Room {
    code: string;
    seat: Seat;
    first: "host" | "guest" | "roll";
    started: boolean;
    players: RoomPlayer[];
    direct?: true;
    queue?: OpenString;    // standard, extra, standard_ranked or extra_ranked
    key?: string;          // the seat's key, on create, join and find
    finished?: boolean;
    rematch?: boolean[];   // who asked for a rematch, per seat (private rooms)
    departed?: boolean;    // a player released the finished room
    conduct?: true;        // a host open to everyone: the other captain can be reported or blocked
    away?: number;         // matched games: seconds until the disconnected rival loses the match
    clock?: { seat: Seat; left: number };  // matched games: who has to choose, and the seconds left for it
    state?: RoomState;     // absent before the game starts and when nothing changed since token and decision
  }
  type RoomReply = Room | { left: true } | { waiting: Record<string, 0 | 1> };

  // GET /catalog (gui.Table.catalog). The desktop server adds desktop and temporaryProfile; with its captains
  // database open it adds privateHost and autoLink, the Mac window's windowKey once linked, unfinished when an open
  // game was set aside, storageIssue when the database could not be read, and permanent for phones it shares with.
  interface FormatDeck {
    id: string; leader: CardNumber; cards: [CardNumber, number][]; standard: boolean; problems: DeckProblem[];
    [field: string]: unknown;
  }
  interface Catalog {
    cards: Record<CardNumber, LibraryCard>;
    held: Record<CardNumber, { number: CardNumber; held: true; [field: string]: unknown }>;
    starters: DeckList[];
    // events: the sets a pod can draft, newest first. draftRules: the rules a new draft begins under. pool: Sealed (events.json) and its sets.
    formats: { decks: FormatDeck[]; season: string; asOf: string; pairs: unknown; events: string[]; draftRules: number;
      pool: { name: string; rules: number; packs: number; deck: number; wins: number; losses: number; captains: number; sets: string[]; [field: string]: unknown } };
    guest?: boolean;
    admiral?: true;                   // the level Admiral can be played here (gui.py, offer_admiral)
    desktop?: true;
    temporaryProfile?: boolean;
    privateHost?: true;
    autoLink?: true;
    publicHost?: true;     // open to strangers: blocks can be made and taken back
    trial?: true;          // the early test: a few decks, the computer and one queue (trial.py)
    windowKey?: string;
    unfinished?: { file: string; reason: string; count: number | null; kept: number } | null;
    storageIssue?: string;
    permanent?: string;
    shop: Shop;                       // what the store sells, worked out from the catalog (formats.shop)
    store: StoreRules;                // browser/web/store.json
    course: { texts: string[]; games: CourseGame[] };   // the short texts by name, in the order of guides in menus.js, and the guided games
    collect?: Record<string, string>; // a private host's collectible sets: set -> the day it opens to everyone
  }
  interface Shop { packs: string[]; starters: string[]; promo: CardNumber[]; names: Record<string, string> }
  interface StoreRules {
    currency: string; match: { completed: number; win: number }; bounty: Record<"once" | "day" | "week" | "month", number>;
    pack: { price: number; counts: number[]; size: number; slots: { count: number; odds: Record<string, number> }[]; lower: Record<string, string>;
      missingFirst: string[]; sells: Record<string, number> };
    promo: { price: number; size: number }; starter: { price: number }; convert: Record<string, number>; complete: number;
    collectDays: number; styles: { price: number; free: number; sky: string[]; sleeve: string[]; mat: string[] }; open: string[];
    // Pearls, bought with money: prices in Pearls (null: not sold for Pearls), what they are worth, and the switch for packs.
    pearls: { name: string; worth: { pearls: number; amount: number }; packs: boolean; pack: number | null; promo: number | null;
      starter: number | null; style: number | null };
    // Wanted posters: the rarities, Leader and promo cards taking a Rare one, 1 in N per set pack, and the counter.
    posters: { rarities: string[]; for: Record<string, string>; pack: Record<string, number>; every: number; give: string[];
      upgrade: { every: number; from: string; to: string } };
    cash: { currency: string; starter: number | null; style: number | null; bundles: { id: string; pearls: number; amount: number }[] };
    [field: string]: unknown;
  }
  // The pack a captain opened last: picks in slot order, fresh when the captain had no copy, berries for a duplicate
  // (pearls instead when it was bought with Pearls), and the posters it brought: found beside the cards, earned by the counter.
  // Several packs bought at once are listed in packs, in the order they were drawn; one pack keeps the fields at the top.
  interface OpenedPack { picks: CardNumber[]; fresh?: boolean[]; berries?: number[]; pearls?: number[]; found?: string[]; earned?: string[] }
  interface Opened { id?: string; kind?: "pack" | "starter"; set?: string; name: string; picks?: CardNumber[]; fresh?: boolean[]; berries?: number[];
    pearls?: number[]; found?: string[]; earned?: string[]; packs?: OpenedPack[] }

  // POST /profile on a private host or the Mac app (host_profiles.Profiles.request). Shapes as stored.
  interface ProfileResult {
    token: string; mode: OpenString; seat: Seat; result: GameResult; turn: number;
    finished: number;                 // ms since 1970
    you: CardNumber;
    opponent: CardNumber | null;      // null for a result moved from a Voyage receipt without its match entry
    name: string; face: CardNumber | null; before: number; after: number; human: boolean;
    unlisted?: true;                  // counted in Voyage, not shown in History
    brought?: true;                   // brought in with a library, marked once by the host: never counts for a bounty
    first?: boolean;                  // this captain went first; absent where it was not written down
    style?: RivalStyle; level?: OpenString; // Bot Match only: the rival captain, if any, and the computer's level
  }
  interface ProfileRecord {
    revision: number; appearance: number;
    captain: { name: string; face: CardNumber; sky: number; mat: number; sleeve: number; owned: Record<CardNumber, number>;
      xp: number; packs: number; started: true; awards: Record<string, number>; claimed: Record<string, true>;
      last?: Opened; berries?: number; paid?: Record<string, number>; bought?: Record<string, true>; styles?: string[];
      pearls?: number;                // below 0 while a refunded Pearl purchase is owed
      posters?: Record<string, number>; packsOpened?: number;
      course?: Record<string, true>;  // the course: "text:play", "game:don", and "hidden" for its line on the main menu; absent until something is
      arrived?: CardNumber[] };          // the cards it arrived with beyond the starter collection, written once by the host
    decks: Record<string, { id: string; name: string; deck: DeckSpec; legal: boolean; version: number }>;
    rank: number; draftRank?: number; swap?: string; results: ProfileResult[];
    drafts?: Record<string, { edition: string; seed: number; picks: number[]; chosen: CardNumber[]; leader: CardNumber | null;
      results: Record<string, boolean | null>; version: number; rules?: number }>;
    pools?: Record<string, PoolRun>;
    used?: number;                    // seconds since 1970, the last change
  }
  // POST /desktop/captains and /desktop/reconnect: the Mac window only.
  interface MacCaptain { id: string; name: string; face: CardNumber; used: number; devices: number; xp: number; matches: number }
  // POST /desktop/share: the .local address and the number address of the guest listener.
  interface ShareReply { url: string; fallback: string }

  // Any reply from the page's server that failed: a message for people.
  interface ServerError { error: string }
}

// Objects the scripts publish on window: crew (crew.js), hub (menus.js), motion (motion.js), effects (effects.js),
// audioDeck (sound.js) and watcher (watch.js).
// Each file also binds its object to a global const, whose type the window property takes.
interface Window {
  crew: typeof crew;
  shop: typeof shop;
  hub: typeof hub;
  motion: typeof motion;
  effects: typeof effects;
  audioDeck: typeof audioDeck;
  watcher: typeof watcher;
}

// Safari before 14.1 named the Web Audio constructor webkitAudioContext (sound.js falls back to it).
interface Window { webkitAudioContext?: typeof AudioContext }
