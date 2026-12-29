# Grandline engine protocol, version 1

The contract between a Grandline client and the rules engine process. The engine is `engine/serve.py` today (Python
3.11, standard library only, engine2 inside); a later engine in another language must answer the same lines. Every
example below is a line captured from a real run of `serve.py` on 2026-11-25; long replies are shown indented (on
the wire each is one line) and a few are trimmed where marked.

## 1. Transport

- Start the engine as a child process: `python3 engine/serve.py`. It reads requests on stdin and writes replies on
  stdout, UTF-8, one JSON object per line, each line ended by `\n`.
- Every request is an object with `"op"` (the request name) and `"id"` (any JSON string or number; the reply repeats
  it). Requests are answered one at a time, in the order sent: exactly one reply line per non-blank request line.
- The engine writes nothing but replies: it never sends an unsolicited line. Logs go to stderr. Its startup
  self-checks take about 6 seconds before the first reply; requests sent meanwhile wait in the pipe.
- Closing stdin ends the process with exit code 0. One process holds any number of games, each named by `"game"`.
- Reply envelope: `{"id": <id>, "ok": true, "result": {...}}` or `{"id": <id>, "ok": false, "error": {"code": <code>,
  "message": <text>}}`. A line that is not JSON gets `"id": null`.

Error codes (the message is for people, the code is for programs):

| code | when |
|---|---|
| `bad_json` | the line is not JSON |
| `bad_request` | missing or wrong fields (seat not 1 or 2, unknown deck, unknown card number, ...) |
| `unknown_op` | no such request |
| `no_game` | the `game` named is not running |
| `game_over` | an `act` or `try` after the game ended |
| `not_your_decision` | the seat is not the one deciding now |
| `illegal_deck` | `start` with `check_decks` and a deck that breaks a deck rule (the message lists every reason) |
| `stale_decision` | `decision` was sent and is not the current decision number |
| `bad_choice` | `choice` is not one of the listed numbers |
| `illegal_choice` | an `answer` the rules do not allow now |
| `not_ai_seat` | `ai` was asked while a human seat is deciding |
| `truth_not_allowed` | `truth` on a game started without `allow_truth` |
| `rust_server_only` | the level `admiral` or a `review` was asked of a server without the learned player: `engine/serve.py`, or a Rust server whose weights file is missing |
| `internal` | the engine failed; the message names the place. The process keeps serving |

## 2. Seats, card ids, card numbers

- Seats are `1` and `2`. Each seat is `"human"` (a client answers its decisions) or `"ai"` (the engine's AI
  answers, when asked with `ai`).
- Every card in a game, every DON!! card included, has an `id`: a positive integer, unique in its game. Ids are a
  seeded shuffle, so an id says nothing about the deck list. In a game with no sealed seat (`start`'s `sealed`,
  section 5) an id is stable for that physical card for the whole game (it keeps its id when it moves between areas).
- In a game with a sealed seat ids belong to a seat, for both seats. That is every game between two people, and a solo
  match too: the browser host seals the computer's seat (all but the Guided First Game and matches saved before
  sealing). There each seat has its own id for a card, gets it
  when it first sees the card, and keeps it only while it can see or know the card. A card that leaves a seat's sight
  (into the other hand, a deck, face-down Life) has no id for that seat any more and comes back under a new one, so a
  seat cannot tell a card that returns from another copy of it. The same holds for hidden cards the other seat moves
  about where this seat cannot follow: once the other seat has looked at two or more of them together, or has put a card
  of its hand face-down into a deck or Life, this seat knows none of them any more, a card it had seen before included.
  Their moves then come with `"card": null`. When cards this seat does see (from the trash, or just revealed) are placed
  together in an order the other seat chose, their `card_moved` events come in the order of their ids, which says nothing
  about the order they lie in. Where one of them can be saved by a replacement, that is settled before the first of them
  moves, so no question comes between two of their moves. A client uses only ids it received for its own seat
  and treats an id it has not seen before as a new card. A battle's `attacker` or `target` is `null` for a seat once
  that card has left its sight (returned to the other hand while the battle goes on). `truth` takes `seat` (default 1) and gives that seat's ids,
  `null` for a card it has none for.
- A card `number` is the printed card number (`"ST01-001"`); `"DON"` is the number of every DON!! card. The printed
  record behind a number comes from the `cards` request.
- A card the seat may not see is never sent as data: no id and no number in the view, `"card": null` in events, and
  in a decision it is listed by id with `"number": null`, so the seat can still pick it blind. In a game with a sealed seat that
  id is a one-time id (`1`, `2`, ... in listed order, below every card id) that means nothing after the decision: the
  card's own id would let the seat follow a hidden card it had once been offered.

Areas, as named in views, decisions and events: `deck`, `hand`, `trash`, `life`, `leader_area`,
`character_area`, `stage_area`, `cost_area` (DON!! not given to a card), `don_deck`, `given_don` (DON!! given to a
Leader or Character), `resolving` (an Event or [Trigger] card while its effect resolves).

What a seat may see: the public areas (trash, Leader, Character and Stage areas, cost area, DON!! deck, resolving,
given DON!!), its own hand, face-up Life, and cards it was shown (revealed to both, or looked at by this seat) until
they move again. Hidden: the other seat's hand, the cards and order of every deck, face-down Life (your own too).

## 3. Requests

### hello
```json
{"id":1,"op":"hello"}
{"id":1,"ok":true,"result":{"protocol":1,"engine":"engine2","cards":2969,"decks":["ST-01","ST-02"],"ai_levels":["fast","full"],"seat_kinds":["human","ai"]}}
```

### decks
The deck lists the engine knows (`cards` pairs are `[number, copies]`).
```json
{"id":2,"op":"decks"}
{
  "id": 2,
  "ok": true,
  "result": {
    "decks": [
      {
        "id": "ST-01",
        "leader": "ST01-001",
        "cards": [
          ["ST01-002",4],
          ["ST01-003",4],
          ["ST01-004",4],
          ["ST01-005",4],
          ["ST01-006",4],
          ["ST01-007",4],
          ["ST01-008",4],
          ["ST01-009",4],
          ["ST01-010",4],
          ["ST01-011",2],
          ["ST01-012",2],
          ["ST01-013",2],
          ["ST01-014",2],
          ["ST01-015",2],
          ["ST01-016",2],
          ["ST01-017",2]
        ],
        "don": 10
      },
      {
        "id": "ST-02",
        "leader": "ST02-001",
        "cards": [
          ["ST02-002",4],
          ["ST02-003",2],
          ["ST02-004",4],
          ["ST02-005",2],
          ["ST02-006",4],
          ["ST02-007",4],
          ["ST02-008",4],
          ["ST02-009",2],
          ["ST02-010",2],
          ["ST02-011",4],
          ["ST02-012",4],
          ["ST02-013",2],
          ["ST02-014",4],
          ["ST02-015",2],
          ["ST02-016",4],
          ["ST02-017",2]
        ],
        "don": 10
      }
    ]
  }
}
```

### cards
Printed records, by `numbers` (a list) or by `deck` (a deck id: its distinct numbers, Leader included). Each ability
has the engine's ability id (the `effect` of an `activate_effect` choice) and its printed line.
```json
{"id":3,"op":"cards","numbers":["ST01-001","ST01-017"]}
{
  "id": 3,
  "ok": true,
  "result": {
    "cards": [
      {
        "number": "ST01-001",
        "name": "Monkey.D.Luffy",
        "category": "leader",
        "colors": ["Red"],
        "cost": null,
        "power": 5000,
        "counter": null,
        "life": 5,
        "attributes": ["Strike"],
        "types": ["Supernovas","Straw Hat Crew"],
        "effect": "[Activate: Main] [Once Per Turn] Give this Leader or 1 of your Characters up to 1 rested DON!! card.",
        "trigger": null,
        "keywords": [],
        "rarity": "L",
        "set": "ST-01",
        "abilities": [
          {
            "id": "ST01-001#1",
            "kind": "activate",
            "text": "[Activate: Main] [Once Per Turn] Give this Leader or 1 of your Characters up to 1 rested DON!! card."
          }
        ]
      },
      {
        "number": "ST01-017",
        "name": "Thousand Sunny",
        "category": "stage",
        "colors": ["Red"],
        "cost": 2,
        "power": null,
        "counter": null,
        "life": null,
        "attributes": [],
        "types": ["Straw Hat Crew"],
        "effect": "[Activate: Main] You may rest this Stage: Up to 1 {Straw Hat Crew} type Leader or Character card on your field gains +1000 power during this turn.",
        "trigger": null,
        "keywords": [],
        "rarity": "C",
        "set": "ST-01",
        "abilities": [
          {
            "id": "ST01-017#1",
            "kind": "activate",
            "text": "[Activate: Main] You may rest this Stage: Up to 1 {Straw Hat Crew} type Leader or Character card on your field gains +1000 power during this turn."
          }
        ]
      }
    ]
  }
}
```

### card_list
Every card the engine knows, for a collection or a deck builder: the printed record of `cards` without the
abilities, plus `banned` (on the official banned list) and `copy_limit` (4, or null for a card whose own text
allows any number). About 2 MB in one line; ask once. One card of the 2,969 shown:
```json
{"id":30,"op":"card_list"}
{"id":30,"ok":true,"result":{"cards":[{"number":"OP01-075","name":"Pacifista","category":"character","colors":["Blue"],"cost":4,"power":5000,"counter":null,"life":null,"attributes":["Special"],"types":["Biological Weapon","Navy"],"effect":"Under the rules of this game, you may have any number of this card in your deck.\n[Blocker] (After your opponent declares an attack, you may rest this card to make it the new target of the attack.)","trigger":null,"keywords":["Blocker"],"rarity":"C","set":"OP-01","banned":false,"copy_limit":null}]}}
```

### check_deck
Whether a deck may be played, by the deck rules of the Comprehensive Rules (5-1-2) and the banned list. `deck` is a
deck id or `{"leader": number or null, "cards": [number or [number, copies], ...]}`; a deck still being built may
have no Leader. `legal` is true only when `problems` is empty. `don`: the size of the DON!! deck this Leader plays
with. Each problem has a `code` for programs, a `message` for people and the card numbers it is about.

| code | rule |
|---|---|
| `leader` | exactly 1 Leader card (5-1-2) |
| `size` | exactly 50 cards (5-1-2) |
| `category` | only Character, Event and Stage cards (5-1-2-1) |
| `color` | only cards of a colour on the Leader (5-1-2-2) |
| `copies` | no more than 4 of one card number (5-1-2-3), unless the card's own text allows any number (5-1-2-4) |
| `leader_rule` | the Leader's own deck rule (5-1-2-4): a cost limit, a category's cost limit, or one type only |
| `unknown_rule` | the Leader has a deck rule the check cannot read (none in the current card data) |
| `banned` | the card is on the official banned list |

```json
{"id":31,"op":"check_deck","deck":"ST-01"}
{"id":31,"ok":true,"result":{"legal":true,"leader":"ST01-001","size":50,"needs":50,"don":10,"problems":[]}}
{"id":32,"op":"check_deck","deck":{"leader":"ST02-001","cards":[["ST01-002",6],["ST02-004",4]]}}
{"id":32,"ok":true,"result":{"legal":false,"leader":"ST02-001","size":10,"needs":50,"don":10,"problems":[{"code":"size","message":"The deck has 10 cards. It needs exactly 50.","cards":[]},{"code":"color","message":"Not a colour of the Leader (Green).","cards":["ST01-002"]},{"code":"copies","message":"More than 4 copies of one card number.","cards":["ST01-002"]}]}}
```

### start
`decks`: two decks, each a deck id or `{"leader": number, "cards": [number or [number, copies], ...]}` (default
`["ST-01", "ST-02"]`). `seats`: `["human"|"ai", "human"|"ai"]` (default `["human", "ai"]`). `seed`: an integer
(default: 128 random bits, returned in the reply so a host can replay the game; it is for the host alone). `first`: `1`, `2` or `null` (default `1`; `null`: a rolled seat gets a
`first_player` decision). `allow_truth`: `true` only for tests (see `truth`). `check_decks`: `true` refuses a deck
that `check_deck` would not call legal (error `illegal_deck`); without it only the Leader and the card categories
are checked, which the tests use to play decks built to reach one effect. `sealed`: the seats whose hidden cards
never decide who is asked (section 5); default `[1, 2]` when both seats are `"human"`, else `[]`. A host that plays
the AI against a person seals the AI's seat with `[2]`. `id_seed`: an integer the card ids are shuffled from (default:
the seed); a test that plays one game under two seeds gives both the same `id_seed`.
```json
{"id":4,"op":"start","decks":["ST-01","ST-02"],"seats":["human","ai"],"seed":7}
{"id":4,"ok":true,"result":{"game":"g1","seed":7,"seats":["human","ai"],"first_seat":1,"seq":1}}
```

### view
The table as one seat may see it (section 4).
```json
{"id":5,"op":"view","game":"g1","seat":1}
{
  "id": 5,
  "ok": true,
  "result": {
    "game": "g1",
    "seat": 1,
    "seq": 1,
    "decision": 0,
    "turn": 0,
    "active_seat": 1,
    "first_seat": 1,
    "phase": "mulligan",
    "battle": null,
    "result": null,
    "you": {
      "seat": 1,
      "leader": {"id":174,"number":"ST01-001","rested":false,"power":5000,"don":[],"keywords":[]},
      "character_area": [],
      "stage_area": [],
      "cost_area": [],
      "don_active": 0,
      "don_rested": 0,
      "don_deck_count": 10,
      "hand": [
        {"id":194,"number":"ST01-004","category":"character","cost":2,"counter":0},
        {"id":111,"number":"ST01-010","category":"character","cost":4,"counter":1000},
        {"id":115,"number":"ST01-010","category":"character","cost":4,"counter":1000},
        {"id":213,"number":"ST01-013","category":"character","cost":3,"counter":0},
        {"id":192,"number":"ST01-007","category":"character","cost":1,"counter":1000}
      ],
      "hand_count": 5,
      "deck_count": 45,
      "life": [],
      "life_count": 0,
      "trash": [],
      "resolving": []
    },
    "opponent": {
      "seat": 2,
      "leader": {"id":146,"number":"ST02-001","rested":false,"power":5000,"don":[],"keywords":[]},
      "character_area": [],
      "stage_area": [],
      "cost_area": [],
      "don_active": 0,
      "don_rested": 0,
      "don_deck_count": 10,
      "hand": null,
      "hand_count": 5,
      "deck_count": 45,
      "life": [],
      "life_count": 0,
      "trash": [],
      "resolving": []
    }
  }
}
```

### decision
What the seat faces now (section 5). For a seat that is not deciding: `"kind": "waiting"`, who decides, and the
decision's kind only where the rules make it public (`first_player`, `mulligan`, `main`, `block`, `counter`;
anything inside an effect shows as `"effect"`).
```json
{"id":6,"op":"decision","game":"g1","seat":1}
{"id":6,"ok":true,"result":{"game":"g1","decision":0,"seq":1,"kind":"mulligan","deciding_seat":1,"yours":true,"choices":[{"n":0,"do":"keep_hand"},{"n":1,"do":"redraw_hand"}]}}
```
```json
{"id":10,"op":"decision","game":"g1","seat":1}
{"id":10,"ok":true,"result":{"game":"g1","decision":1,"seq":2,"kind":"waiting","deciding_seat":2,"yours":false,"waiting_on":"mulligan"}}
```

### act
Answers the decision: `"choice": n` (a listed choice) or `"answer": {...}` (an answer object, section 5). Send
`"decision"` (the number from the decision reply) so an answer to an old decision is refused, not misapplied. The
reply carries the events this seat saw from its own action; later AI or opponent actions are read with `events`.
```json
{"id":16,"op":"act","game":"g1","seat":1,"choice":0,"decision":2}
{
  "id": 16,
  "ok": true,
  "result": {
    "decision": 3,
    "seq": 23,
    "events": [
      {"seq":20,"kind":"card_rested","seat":1,"card":216},
      {
        "seq": 21,
        "kind": "card_moved",
        "seat": 1,
        "from": "hand",
        "to": "character_area",
        "reason": "play",
        "card": {"id":192,"number":"ST01-007"}
      },
      {
        "seq": 22,
        "kind": "card_played",
        "seat": 1,
        "card": {"id":192,"number":"ST01-007"},
        "from": "hand",
        "by_effect": false
      },
      {"seq":23,"kind":"power_changed","card":192,"power":1000}
    ]
  }
}
```
```json
{"id":9,"op":"act","game":"g1","seat":1,"answer":{"do":"keep_hand"}}
{"id":9,"ok":true,"result":{"decision":1,"seq":2,"events":[{"seq":2,"kind":"mulligan","seat":1,"redraw":false}]}}
```

### try
Applies a choice to a copy of the game and says whether the engine accepted it; the game itself does not change. For
tests, and for a client that wants to check a free-form `answer` before sending it.
```json
{"id":13,"op":"try","game":"g1","seat":1,"choice":0,"decision":2}
{"id":13,"ok":true,"result":{"accepted":true,"error":null}}
```

### ai
Local hosts can request `capture: true` to save a private `trace` array. Each entry contains the AI's
`seat`, the pre-action `decision`, and an `answer` to replay through `act` in order. Full search has
a time budget and can choose differently on a later run. Never include the trace in player-facing
responses. It can describe cards in a hidden hand. Without capture, the reply is unchanged.

Lets the engine's AI answer for AI seats: one decision, or with `"repeat": true` every decision until a human seat
decides or the game ends. `level`: `"full"` (default: the AI's normal think time, up to about 1.5 s for a Main Phase
decision) or `"fast"` (bounded search) or `"rookie"` (one step without multi-action attack plans)
or `"deckhand"`, `"sailor"` or `"mate"` (a Rookie that never defends, though `"deckhand:guard"` blocks, counters now and then, counters most of the time).
An optional suffix selects a preference for Leader damage, board control or preserving Life and Blockers.
For example, `"fast:pressure"`, `"full:control"` and `"rookie:guard"` use the same legal moves and visibility
as the plain levels. All three suffixes work with all six levels. `"lesson"` is reserved for the scripted tutorial.
`"admiral"` is the learned player: two networks trained by self-play and a search over hidden cards it deals itself
(`engine-rs/src/strong.rs`, weights `engine2/ai_strong.bin`). It never reads the opponent's deck list or a hidden card. Only
the Rust server (`grandline-engine serve`) plays it; `engine/serve.py` answers `rust_server_only`, and its
`hello.ai_levels` does not list it. The two servers are otherwise the same, so a client can keep its game on one and
ask the other for a move: start the same game there, replay the same answers and send `ai` with `capture`.
Read the complete supported list from `hello.ai_levels`. The reply says how many
decisions were played and nothing about them: read them as events, filtered for your seat.
```json
{"id":11,"op":"ai","game":"g1"}
{"id":11,"ok":true,"result":{"played":1,"decision":2,"seq":19,"game_over":false,"seconds":0}}
```
```json
{"id":4128,"op":"ai","game":"g10","repeat":true,"level":"fast"}
{"id":4128,"ok":true,"result":{"played":112,"decision":112,"seq":668,"game_over":true,"seconds":2.513}}
```

### events
Every event this seat may see with `seq` greater than `since` (0: the whole game), oldest first; `seq` in the
reply is the newest number so far. Events stay in memory for the whole game, so a client that reconnects replays
from 0.
```json
{"id":18,"op":"events","game":"g1","seat":1,"since":1}
{
  "id": 18,
  "ok": true,
  "result": {
    "seq": 23,
    "events": [
      {"seq":2,"kind":"mulligan","seat":1,"redraw":false},
      {"seq":3,"kind":"mulligan","seat":2,"redraw":false},
      {"seq":4,"kind":"card_moved","seat":1,"from":"deck","to":"life","reason":"life_setup","card":null},
      {"seq":5,"kind":"card_moved","seat":1,"from":"deck","to":"life","reason":"life_setup","card":null},
      {"seq":6,"kind":"card_moved","seat":1,"from":"deck","to":"life","reason":"life_setup","card":null},
      {"seq":7,"kind":"card_moved","seat":1,"from":"deck","to":"life","reason":"life_setup","card":null},
      "... 16 more events"
    ]
  }
}
```
(trimmed: the reply held 22 events; `...` marks the cut)

### end
Drops a game.
```json
{"id":23,"op":"end","game":"g1"}
{"id":23,"ok":true,"result":{"ended":"g1"}}
```

### review
The Rust server only (`engine/serve.py` answers `rust_server_only`). The match review of a finished game for one seat:
for every turn the winning chance that seat's answers gave away, the `marked` turns that lost the most (at most `top`,
default 3, worst first), and for each turn its costliest decision: what was `played`, what the learned player would have
played (`better`), and the winning chance after each. The answers are judged from what that seat could see at the time;
`chance` is the reading at the end of each turn. Refused with `bad_request` until the game is over. It replays the whole
game in about five seconds; `"quick": true` searches less. Ask before `end`.
```json
{"id":30,"op":"review","game":"g3","seat":1,"quick":true}
{"id":30,"ok":true,"result":{"seat":1,"winner":2,"won":false,"turns":[{"turn":5,"own_turn":true,"lost":0.24,"decisions":4,"worst":{"step":21,"kind":"main","played":"End the turn","better":"Attack Kaido with Monkey.D.Luffy","chance_best":0.47,"chance_played":0.23,"lost":0.24}}],"marked":[5],"total_lost":0.24,"chance":[{"turn":5,"chance":0.31}]}}
```

### truth (tests only)
Every card of both seats with its number, deck order and face-down Life included. Refused unless the game was started
with `"allow_truth": true`. A game a person plays must never allow it.
```json
{"id":25,"op":"truth","game":"g2"}
{
  "id": 25,
  "ok": true,
  "result": {
    "seats": [
      {
        "seat": 1,
        "deck": [{"id":148,"number":"ST01-005","face_up":false},{"id":176,"number":"ST01-010","face_up":false},"..."],
        "hand": [],
        "life": ["..."],
        "trash": [],
        "leader_area": [{"id":165,"number":"ST01-001","face_up":false}],
        "character_area": [],
        "stage_area": [],
        "don_deck": [{"id":177,"number":"DON","face_up":false},"..."],
        "cost_area": [],
        "resolving": [],
        "given_don": []
      },
      "... seat 2 the same way"
    ]
  }
}
```
(trimmed: `...` marks cut list items)

### Errors, as captured
```json
{"id":20,"op":"frobnicate"}
{"id":20,"ok":false,"error":{"code":"unknown_op","message":"unknown op 'frobnicate'"}}
{not json
{"id":null,"ok":false,"error":{"code":"bad_json","message":"Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"}}
{"id":22,"op":"start","decks":["ST-01"],"seats":["human"]}
{"id":22,"ok":false,"error":{"code":"bad_request","message":"decks: two decks; seats: two of [\"human\", \"ai\"]"}}
{"id":21,"op":"view","game":"g99","seat":1}
{"id":21,"ok":false,"error":{"code":"no_game","message":"no game 'g99'"}}
{"id":7,"op":"act","game":"g1","seat":2,"choice":0}
{"id":7,"ok":false,"error":{"code":"not_your_decision","message":"seat 1 is deciding"}}
{"id":8,"op":"act","game":"g1","seat":1,"choice":9}
{"id":8,"ok":false,"error":{"code":"bad_choice","message":"choice 9 is not one of 0..1"}}
{"id":14,"op":"act","game":"g1","seat":1,"choice":0,"decision":1}
{"id":14,"ok":false,"error":{"code":"stale_decision","message":"decision 1 is gone; the current one is 2"}}
{"id":15,"op":"act","game":"g1","seat":1,"answer":{"do":"attack","card":999,"target":998}}
{"id":15,"ok":false,"error":{"code":"illegal_choice","message":"not a legal answer now: {\"do\": \"attack\", \"card\": 999, \"target\": 998}"}}
{"id":17,"op":"ai","game":"g1"}
{"id":17,"ok":false,"error":{"code":"not_ai_seat","message":"seat 1 is deciding and is not an AI seat"}}
{"id":19,"op":"truth","game":"g1"}
{"id":19,"ok":false,"error":{"code":"truth_not_allowed","message":"start the game with allow_truth to read hidden cards"}}
{"id":4129,"op":"act","game":"g10","seat":1,"choice":0}
{"id":4129,"ok":false,"error":{"code":"game_over","message":"the game is over"}}
{"id":4126,"op":"ai","game":"g9","repeat":true,"level":"fast"}
{"id":4126,"ok":true,"result":{"played":0,"decision":80,"seq":500,"game_over":true,"seconds":0.0}}
```
The last pair: `ai` after the game ended is not an error; it plays nothing and says `"game_over": true`.

## 4. The view

`view` returns, for seat `seat`:

| field | meaning |
|---|---|
| `game`, `seat` | the game and the seat this view is for |
| `seq` | the newest event number when the view was taken |
| `decision` | the current decision's number (how many decisions have been answered) |
| `turn` | game turn, counting both players' turns (0 during setup) |
| `active_seat`, `first_seat` | whose turn it is; who went first (0 before it is decided) |
| `phase` | `setup`, `mulligan`, `refresh`, `draw`, `don`, `main`, `end`, `game_over` |
| `battle` | `null`, or `{"attacker": id, "target": id, "step": "attack" or "block" or "counter" or "damage"}` |
| `result` | `null`, or after the game `{"winner": 0, 1 or 2, "draw": bool, "reason": text}` |
| `you`, `opponent` | one block per seat, below |

Seat block: `seat`; `leader` (a field card); `character_area` and `stage_area` (field cards in play order);
`cost_area` (each DON!! as `{"id", "rested"}`), `don_active`, `don_rested`, `don_deck_count`; `hand` (your own:
`{"id", "number", "category", "cost", "counter"}`, cost being what playing it costs now and counter what it gives
now; the opponent's: `null`), `hand_count`; `deck_count` (decks are never listed); `life` (top card first:
`{"face_up": false}`, or `{"face_up": true, "id", "number"}`), `life_count`; `trash` and `resolving` (each
`{"id", "number"}`).

Field card: `id`, `number`, `rested`; Leaders and Characters add `power` (now, every effect counted), `don` (ids of
given DON!!) and `keywords` (now: printed and granted, minus negated); Characters and Stages add `cost` (now) and
`played_turn`.

A view in the middle of a game (seat 1, turn 6, the opponent's Main Phase):
```json
{"id":170,"op":"view","game":"g2","seat":1}
{
  "id": 170,
  "ok": true,
  "result": {
    "game": "g2",
    "seat": 1,
    "seq": 164,
    "decision": 25,
    "turn": 6,
    "active_seat": 2,
    "first_seat": 1,
    "phase": "main",
    "battle": null,
    "result": null,
    "you": {
      "seat": 1,
      "leader": {"id":165,"number":"ST01-001","rested":true,"power":5000,"don":[],"keywords":[]},
      "character_area": [
        {
          "id": 215,
          "number": "ST01-013",
          "rested": true,
          "power": 6000,
          "don": [134],
          "keywords": [],
          "cost": 3,
          "played_turn": 3
        },
        {
          "id": 148,
          "number": "ST01-005",
          "rested": false,
          "power": 5000,
          "don": [],
          "keywords": [],
          "cost": 3,
          "played_turn": 5
        }
      ],
      "stage_area": [],
      "cost_area": [{"id":131,"rested":true},{"id":109,"rested":true},{"id":177,"rested":true},{"id":192,"rested":false}],
      "don_active": 1,
      "don_rested": 3,
      "don_deck_count": 5,
      "hand": [
        {"id":176,"number":"ST01-010","category":"character","cost":4,"counter":1000},
        {"id":115,"number":"ST01-008","category":"character","cost":3,"counter":1000},
        {"id":101,"number":"ST01-005","category":"character","cost":3,"counter":0},
        {"id":102,"number":"ST01-011","category":"character","cost":2,"counter":2000},
        {"id":107,"number":"ST01-014","category":"event","cost":1,"counter":0},
        {"id":210,"number":"ST01-016","category":"event","cost":1,"counter":0}
      ],
      "hand_count": 6,
      "deck_count": 38,
      "life": [{"face_up":false},{"face_up":false},{"face_up":false},{"face_up":false}],
      "life_count": 4,
      "trash": [],
      "resolving": []
    },
    "opponent": {
      "seat": 2,
      "leader": {"id":195,"number":"ST02-001","rested":false,"power":5000,"don":[],"keywords":[]},
      "character_area": [
        {
          "id": 146,
          "number": "ST02-011",
          "rested": false,
          "power": 4000,
          "don": [],
          "keywords": [],
          "cost": 2,
          "played_turn": 2
        },
        {
          "id": 163,
          "number": "ST02-006",
          "rested": false,
          "power": 6000,
          "don": [],
          "keywords": [],
          "cost": 4,
          "played_turn": 4
        }
      ],
      "stage_area": [],
      "cost_area": [
        {"id":111,"rested":false},
        {"id":138,"rested":false},
        {"id":205,"rested":false},
        {"id":159,"rested":false},
        {"id":140,"rested":false},
        {"id":178,"rested":false}
      ],
      "don_active": 6,
      "don_rested": 0,
      "don_deck_count": 4,
      "hand": null,
      "hand_count": 7,
      "deck_count": 37,
      "life": [{"face_up":false},{"face_up":false},{"face_up":false}],
      "life_count": 3,
      "trash": [{"id":125,"number":"ST02-012"}],
      "resolving": []
    }
  }
}
```

## 5. Decisions

Every `decision` reply has `game`, `decision` (its number: send it back with `act`), `seq`, `kind`,
`deciding_seat`, `yours`, and when `yours` is true `choices`: a numbered list, each `{"n": number, "do": verb,
...}`. Answer with `"choice": n`, or with `"answer"` set to a choice object (its `n` and descriptive fields such as
`number`, `text` and `cost` may be left out) or to any other answer with the same verb that the rules allow (a set
of cards not listed, an order not listed).

Decisions inside an effect (`pick_cards`, `order`, `top_or_bottom`, `pick_number`, `pick_modes`, `yes_no`,
`trigger`) also carry `purpose` (the engine's reason: `target`, `ko`, `discard`, `don_minus`, `life`,
`optional_effect`, `optional_cost`, `trash_for_sixth`, `whose_cards`, `hidden_pick`, ...: for display and logs,
not a closed set), `ability` (the ability id), `text` (its printed line) and `source` (the card whose effect asks,
as an option card).

Option card: `{"id", "number" (null when this seat may not see it), "seat" (owner), "zone" (its area)}`. A player who
searches their own deck looks at it: in that `pick_cards` the deciding seat gets the number of each card it may take, with
`"searched": true` on the card. Nobody else is told (`waiting` names no card, and no event shows a card before it moves). The
same mark is on the `source` of a `trash_for_sixth` whose new Character was found that way.

Purpose `trash_for_sixth`: the Character area is full (5), so one of the `options` goes to the trash before `source`, the
Character being played, takes its place. `text` is only the effect that plays it, or empty when it is played from the hand.

| kind | what to draw | `do` verbs and their fields |
|---|---|---|
| `first_player` | go first or second | `go_first`, `go_second` |
| `mulligan` | keep the opening hand or redraw it once | `keep_hand`, `redraw_hand` |
| `main` | Main Phase actions | `play_card` (`card`, `number`, `category`, `cost`); `give_don` (`card`: who gets 1 DON!!; an answer may add `don`: which one); `activate_effect` (`card`, `number`, `effect`, `text`); `attack` (`card`, `target`); `end_turn` |
| `block` | the defender may block; `attacker`, `target` | `block` (`card`), `no_block` |
| `counter` | Counter Step; `attacker`, `target` | `counter` (`card`, `number`, `category`, `counter`; a Character card adds `target`, the card that gets the Counter; a [Counter] Event has none), `no_counter` |
| `pick_cards` | pick from `min` to `max` of `options`; `paying_cost`: the pick pays a cost; `set_rule`: the set as a whole has a limit (a total cost, distinct names) | `pick_cards` (`cards`: ids) |
| `order` | order `cards`, or simultaneous effects (purpose `effects`: `effects`, each `{"effect", "ability", "text", "card"}`) | `order` (`order`: card ids, or effect numbers) |
| `top_or_bottom` | split `cards` between top and bottom; `one_end_for_all`: all go to one end | `top_or_bottom` (`top`, `bottom`: ids, top first) |
| `pick_number` | a number from `min` to `max` | `pick_number` (`value`) |
| `pick_modes` | choose `pick` of the `count` options of a "choose one"; `mode_texts`: `count` strings, one per option, never null: the card's own words, else a short description of the option, else `Option 1`, `Option 2` | `pick_modes` (`modes`: indices from 0) |
| `yes_no` | "you may"; a replacement adds `target` and `process` | `yes`, `no` |
| `trigger` | use the [Trigger] of the Life card `card` (shown to its owner) | `use_trigger`, `skip_trigger` |
| `game_over` | `result` | none |
| `waiting` | another seat decides: `deciding_seat`, `waiting_on` | none |

With purpose `life_top_or_bottom` the two `options` are the ends of a Life pile, the top card first.

A game with a sealed seat (`start`'s `sealed`: both seats when two people play) hides more: card ids belong to a
seat (section 2), a card the deciding seat may not see is listed under a one-time id, and a sealed seat's hidden cards
never decide whether it is asked. What follows holds for a sealed seat. The defender
gets the `counter` decision whenever it holds a card, even when `no_counter` is the only choice. The owner gets a
`trigger` decision for every Life card it takes for damage; a card with no [Trigger] it can use has `ability` null, an
empty `text` and `skip_trigger` as its only choice. A pick from a hand, a deck, Life or looked-at cards is asked even
when nothing or everything must be taken (`options` may be empty), and two or more cards placed together are always
ordered. An optional effect, cost or replacement that cannot be carried out is still asked, with `no` its only
choice; so is an effect a [Trigger] starts whose cost only certain cards in hand can pay. None of this is asked when
facts both seats can see settle it: too few cards in the hand, a face-up Life card, every card of an area or none to
take, face-up cards of one number to order. The cards of a sealed hand are offered to the other seat, and revealed to
it, in an order that does not say which of them came last. With five Characters out, the Character being played from a hand, a deck or Life is shown to both seats
(`cards_revealed`) before its owner is asked which Character to trash. Otherwise an attack that went straight to
damage would tell the attacker that the defender holds no Counter card, the other seat could count the questions an
effect asked, and it would see a cost paid for a card it had not been shown. A seat that is not sealed is asked as
before.

Paying costs: playing a card rests that many active DON!! with no further question (`cost` on the `play_card` choice
says how many). Effect costs that need a choice arrive as `pick_cards` with `paying_cost: true` (which DON!! to
return for DON!! -1, which card to trash); an optional cost arrives as `yes_no` with purpose `optional_cost`.

Lists are capped: `pick_cards` lists at most 256 sets, `order` 24 orders, `top_or_bottom` 256 splits. Any other
answer the rules allow is accepted through `answer`.

Captured examples:

**first_player**
```json
{"id":26,"op":"decision","game":"g2","seat":1}
{"id":26,"ok":true,"result":{"game":"g2","decision":0,"seq":1,"kind":"first_player","deciding_seat":1,"yours":true,"choices":[{"n":0,"do":"go_first"},{"n":1,"do":"go_second"}]}}
```

**main**
```json
{"id":12,"op":"decision","game":"g1","seat":1}
{
  "id": 12,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 2,
    "seq": 19,
    "kind": "main",
    "deciding_seat": 1,
    "yours": true,
    "choices": [
      {"n":0,"do":"play_card","card":192,"number":"ST01-007","category":"character","cost":1},
      {"n":1,"do":"give_don","card":174},
      {
        "n": 2,
        "do": "activate_effect",
        "card": 174,
        "number": "ST01-001",
        "effect": "ST01-001#1",
        "text": "[Activate: Main] [Once Per Turn] Give this Leader or 1 of your Characters up to 1 rested DON!! card."
      },
      {"n":3,"do":"end_turn"}
    ]
  }
}
```

**block**
```json
{"id":383,"op":"decision","game":"g2","seat":2}
{"id":383,"ok":true,"result":{"game":"g2","decision":68,"seq":391,"kind":"block","deciding_seat":2,"yours":true,"choices":[{"n":0,"do":"block","card":182},{"n":1,"do":"no_block"}],"attacker":215,"target":163}}
```

**counter**
```json
{"id":83,"op":"decision","game":"g2","seat":2}
{
  "id": 83,
  "ok": true,
  "result": {
    "game": "g2",
    "decision": 10,
    "seq": 67,
    "kind": "counter",
    "deciding_seat": 2,
    "yours": true,
    "choices": [
      {"n":0,"do":"counter","card":125,"number":"ST02-012","category":"character","counter":1000,"target":195},
      {"n":1,"do":"counter","card":125,"number":"ST02-012","category":"character","counter":1000,"target":146},
      {"n":2,"do":"counter","card":163,"number":"ST02-006","category":"character","counter":1000,"target":195},
      {"n":3,"do":"counter","card":163,"number":"ST02-006","category":"character","counter":1000,"target":146},
      "... 5 more choices"
    ],
    "attacker": 165,
    "target": 195
  }
}
```
(trimmed: the reply listed 9 choices; `...` marks the cut)

**pick_cards** (a target)
```json
{"id":32,"op":"decision","game":"g1","seat":1}
{
  "id": 32,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 6,
    "seq": 48,
    "kind": "pick_cards",
    "deciding_seat": 1,
    "yours": true,
    "choices": [{"n":0,"do":"pick_cards","cards":[162]},{"n":1,"do":"pick_cards","cards":[]}],
    "purpose": "target",
    "ability": "EB01-053#1",
    "text": "[On Play] Place up to 1 of your opponent's Characters with a cost of 3 or less at the top or bottom of your opponent's Life cards face-up.",
    "source": {"id":215,"number":"EB01-053","seat":1,"zone":"character_area"},
    "options": [{"id":162,"number":"ST01-006","seat":2,"zone":"character_area"}],
    "min": 0,
    "max": 1,
    "paying_cost": false,
    "set_rule": false
  }
}
```

**pick_cards** paying a cost (DON!! -1)
```json
{"id":2223,"op":"decision","game":"g4","seat":2}
{
  "id": 2223,
  "ok": true,
  "result": {
    "game": "g4",
    "decision": 13,
    "seq": 63,
    "kind": "pick_cards",
    "deciding_seat": 2,
    "yours": true,
    "choices": [{"n":0,"do":"pick_cards","cards":[147]},{"n":1,"do":"pick_cards","cards":[187]}],
    "purpose": "don_minus",
    "ability": "OP12-075#2",
    "text": "[Trigger] DON!! −1: Play this card.",
    "source": {"id":105,"number":"OP12-075","seat":2,"zone":"resolving"},
    "options": [
      {"id":147,"number":"DON","seat":2,"zone":"cost_area"},
      {"id":187,"number":"DON","seat":2,"zone":"cost_area"}
    ],
    "min": 1,
    "max": 1,
    "paying_cost": true,
    "set_rule": false
  }
}
```

**order** (looked-at cards going to the bottom of the deck)
```json
{"id":132,"op":"decision","game":"g1","seat":1}
{
  "id": 132,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 26,
    "seq": 149,
    "kind": "order",
    "deciding_seat": 1,
    "yours": true,
    "choices": [
      {"n":0,"do":"order","order":[151,149,191,119,155]},
      {"n":1,"do":"order","order":[151,149,191,155,119]},
      {"n":2,"do":"order","order":[151,149,119,191,155]},
      "... 21 more choices"
    ],
    "purpose": "bottom",
    "ability": "EB02-017#1",
    "text": "[On Play] Look at 5 cards from the top of your deck; reveal up to 1 {Straw Hat Crew} type card other than [Nami] and add it to your hand. Then, place the rest at the bottom of your deck in any order.",
    "source": {"id":115,"number":"EB02-017","seat":1,"zone":"character_area"},
    "cards": [
      {"id":151,"number":"P-046","seat":1,"zone":"deck"},
      {"id":149,"number":"EB01-053","seat":1,"zone":"deck"},
      {"id":191,"number":"OP06-093","seat":1,"zone":"deck"},
      {"id":119,"number":"OP12-075","seat":1,"zone":"deck"},
      {"id":155,"number":"EB02-024","seat":1,"zone":"deck"}
    ],
    "one_end_for_all": false
  }
}
```
(trimmed: the reply listed 24 choices; `...` marks the cut)

**top_or_bottom**
```json
{"id":212,"op":"decision","game":"g1","seat":1}
{
  "id": 212,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 42,
    "seq": 229,
    "kind": "top_or_bottom",
    "deciding_seat": 1,
    "yours": true,
    "choices": [
      {"n":0,"do":"top_or_bottom","top":[161],"bottom":[]},
      {"n":1,"do":"top_or_bottom","top":[],"bottom":[161]}
    ],
    "purpose": "life",
    "ability": "OP03-104#2",
    "text": "[On Play] Look at up to 1 card from the top of your or your opponent's Life cards, and place it at the top or bottom of the Life cards.",
    "source": {"id":210,"number":"OP03-104","seat":1,"zone":"character_area"},
    "cards": [{"id":161,"number":"OP04-048","seat":1,"zone":"life"}],
    "one_end_for_all": false
  }
}
```

**pick_number**
```json
{"id":207,"op":"decision","game":"g1","seat":1}
{
  "id": 207,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 41,
    "seq": 228,
    "kind": "pick_number",
    "deciding_seat": 1,
    "yours": true,
    "choices": [{"n":0,"do":"pick_number","value":1},{"n":1,"do":"pick_number","value":0}],
    "purpose": "look",
    "ability": "OP03-104#2",
    "text": "[On Play] Look at up to 1 card from the top of your or your opponent's Life cards, and place it at the top or bottom of the Life cards.",
    "source": {"id":210,"number":"OP03-104","seat":1,"zone":"character_area"},
    "min": 0,
    "max": 1
  }
}
```

**pick_modes**
```json
{"id":82,"op":"decision","game":"g1","seat":1}
{
  "id": 82,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 16,
    "seq": 118,
    "kind": "pick_modes",
    "deciding_seat": 1,
    "yours": true,
    "choices": [{"n":0,"do":"pick_modes","modes":[0]},{"n":1,"do":"pick_modes","modes":[1]}],
    "purpose": "mode",
    "ability": "OP06-093#1",
    "text": "[On Play] If your opponent has 5 or more cards in their hand, choose one:",
    "source": {"id":148,"number":"OP06-093","seat":1,"zone":"character_area"},
    "count": 2,
    "pick": 1,
    "mode_texts": ["Your opponent trashes 1 card from their hand.","Give up to 1 of your opponent's Characters −3 cost during this turn."]
  }
}
```

**yes_no**
```json
{"id":568,"op":"decision","game":"g1","seat":2}
{
  "id": 568,
  "ok": true,
  "result": {
    "game": "g1",
    "decision": 113,
    "seq": 575,
    "kind": "yes_no",
    "deciding_seat": 2,
    "yours": true,
    "choices": [{"n":0,"do":"yes"},{"n":1,"do":"no"}],
    "purpose": "optional_effect",
    "ability": "OP12-075#1",
    "text": "[On Play] K.O. up to 1 of your opponent's Characters with a cost of 3 or less. Then, your opponent may add 1 DON!! card from their DON!! deck and set it as active.",
    "source": {"id":145,"number":"OP12-075","seat":1,"zone":"character_area"}
  }
}
```

**trigger**
```json
{"id":110,"op":"decision","game":"g2","seat":1}
{
  "id": 110,
  "ok": true,
  "result": {
    "game": "g2",
    "decision": 15,
    "seq": 100,
    "kind": "trigger",
    "deciding_seat": 1,
    "yours": true,
    "choices": [{"n":0,"do":"use_trigger"},{"n":1,"do":"skip_trigger"}],
    "purpose": null,
    "ability": "ST01-014#2",
    "text": "[Trigger] Up to 1 of your Leader or Character cards gains +1000 power during this turn.",
    "source": {"id":107,"number":"ST01-014","seat":1,"zone":"life"},
    "card": {"id":107,"number":"ST01-014","seat":1,"zone":"life"}
  }
}
```

**game_over**
```json
{"id":562,"op":"decision","game":"g2","seat":1}
{"id":562,"ok":true,"result":{"game":"g2","decision":104,"seq":643,"kind":"game_over","deciding_seat":0,"yours":false,"result":{"winner":2,"draw":false,"reason":"life"}}}
```

## 6. Events

Each event has `seq` (per game, rising by one per event; both seats share the numbering, and a seat simply does not
receive an event that is not its to see) and `kind`. Events come in the order the engine did things; the
`power_changed` events of an action come at its end. A client animates by walking them in `seq` order.

| kind | fields | hidden information |
|---|---|---|
| `game_started` | `seats`, `first_seat` (null: to be decided) | |
| `mulligan` | `seat`, `redraw` | |
| `turn_started` | `turn`, `seat` | |
| `phase_started` | `phase`, `seat` | |
| `card_moved` | `seat` (owner), `from`, `to`, `reason`, `card` | `card` is null unless this seat saw the card leave or arrive (a draw: the owner gets the card, the opponent null) |
| `card_played` | `seat`, `card`, `from`, `by_effect` | public |
| `event_activated` | `seat`, `card` | public |
| `trigger_activated` | `seat`, `card` | public (the card is revealed) |
| `effect_started`, `effect_ended` | `card`, `ability`, `text` | `card` null while its card is hidden from this seat |
| `card_rested`, `card_set_active` | `seat`, `card` (id) | |
| `don_given` | `seat`, `don`, `card` (the receiver) | |
| `don_taken_back` | `seat`, `don`, `card` (the former carrier); the DON!! returns to the cost area rested | |
| `don_returned` | `seat`, `dons`, `count` (DON!! back to the DON!! deck) | |
| `attack_declared` | `seat`, `attacker`, `target` | |
| `block_declared` | `seat`, `blocker`, `attacker` | |
| `counter_used` | `seat`, `card`, `target`, `power` (0 for a [Counter] Event) | |
| `battle_step` | `step`: `attack`, `block`, `counter`, `damage` | |
| `battle_result` | `attacker`, `target`, `attacker_power`, `target_power`, `attacker_won` | |
| `damage_dealt` | `seat` (who takes it), `attacker` | |
| `life_lost` | `seat`, `life_count` (left), `to` | the card itself is in the matching `card_moved` |
| `knocked_out` | `seat`, `card` | public |
| `battle_ended` | `attacker`, `target` | |
| `power_changed` | `card`, `power` (now) | |
| `cards_revealed` | `seat` (who reveals), `cards` | shown to both |
| `cards_looked_at` | `seat` (who looks), `owner`, `count`, `cards` | `cards` only for the seat that looked, else null |
| `deck_shuffled` | `seat` | |
| `life_card_turned` | `seat`, `face_up`, `card` | number only when turned face-up (not yet seen in a run) |
| `replacement_applied` | `seat`, `card`, `process` | (not yet seen in a run) |
| `game_over` | `winner` (0: a draw), `loser`, `reason`, `draw` | |
| `engine_note` | `type` | an engine event this protocol does not name yet; ignore it |

`card` in an event is `{"id", "number"}` where the event can carry a card's identity, or a bare id for a card on
the table (rested, set active, power, DON!! carrier). `reason` in `card_moved` is the engine's word for why
(`draw`, `deal`, `mulligan`, `life_setup`, `don_phase`, `play`, `ko`, `counter`, `trigger`, `life`,
`rule_trash`, ...): good for logs and animation hints, not a closed set.

Captured examples (`card_moved:hidden` and `cards_looked_at:theirs` are the same kinds as another seat sees them):

- attack_declared: `{"seq":64,"kind":"attack_declared","seat":1,"attacker":165,"target":195}`
- battle_ended: `{"seq":73,"kind":"battle_ended","attacker":165,"target":195}`
- battle_result: `{"seq":69,"kind":"battle_result","attacker":165,"target":195,"attacker_power":5000,"target_power":5000,"attacker_won":true}`
- battle_step: `{"seq":65,"kind":"battle_step","step":"attack"}`
- block_declared: `{"seq":405,"kind":"block_declared","seat":2,"blocker":182,"attacker":165}`
- card_moved: `{"seq":28,"kind":"card_moved","seat":1,"from":"don_deck","to":"cost_area","reason":"don_phase","card":{"id":177,"number":"DON"}}`
- card_moved:hidden: `{"seq":3,"kind":"card_moved","seat":2,"from":"hand","to":"deck","reason":"mulligan","card":null}`
- card_played: `{"seq":42,"kind":"card_played","seat":2,"card":{"id":146,"number":"ST02-011"},"from":"hand","by_effect":false}`
- card_rested: `{"seq":39,"kind":"card_rested","seat":2,"card":111}`
- card_set_active: `{"seq":77,"kind":"card_set_active","seat":2,"card":111}`
- cards_looked_at: `{"seq":148,"kind":"cards_looked_at","seat":1,"owner":1,"count":5,"cards":[{"id":151,"number":"P-046"},{"id":149,"number":"EB01-053"},{"id":191,"number":"OP06-093"},{"id":119,"number":"OP12-075"},{"id":155,"number":"EB02-024"}]}`
- cards_looked_at:theirs: `{"seq":148,"kind":"cards_looked_at","seat":1,"owner":1,"count":5,"cards":null}`
- cards_revealed: `{"seq":239,"kind":"cards_revealed","seat":1,"cards":[{"id":206,"number":"OP01-098"}]}`
- counter_used: `{"seq":133,"kind":"counter_used","seat":2,"card":{"id":125,"number":"ST02-012"},"target":195,"power":1000}`
- damage_dealt: `{"seq":70,"kind":"damage_dealt","seat":2,"attacker":165}`
- deck_shuffled: `{"seq":90,"kind":"deck_shuffled","seat":2}`
- don_given: `{"seq":60,"kind":"don_given","seat":1,"don":177,"card":215}`
- don_returned: `{"seq":201,"kind":"don_returned","seat":2,"dons":[189],"count":1}`
- don_taken_back: `{"seq":107,"kind":"don_taken_back","seat":1,"don":177,"card":215}`
- effect_ended: `{"seq":61,"kind":"effect_ended","card":{"id":165,"number":"ST01-001"},"ability":"ST01-001#1","text":"[Activate: Main] [Once Per Turn] Give this Leader or 1 of your Characters up to 1 rested DON!! card."}`
- effect_started: `{"seq":59,"kind":"effect_started","card":{"id":165,"number":"ST01-001"},"ability":"ST01-001#1","text":"[Activate: Main] [Once Per Turn] Give this Leader or 1 of your Characters up to 1 rested DON!! card."}`
- event_activated: `{"seq":179,"kind":"event_activated","seat":1,"card":{"id":107,"number":"ST01-014"}}`
- game_over: `{"seq":643,"kind":"game_over","winner":2,"loser":1,"reason":"life","draw":false}`
- game_started: `{"seq":1,"kind":"game_started","seats":["ai","ai"],"first_seat":null}`
- knocked_out: `{"seq":269,"kind":"knocked_out","seat":2,"card":{"id":146,"number":"ST02-011"}}`
- life_lost: `{"seq":72,"kind":"life_lost","seat":2,"life_count":4,"to":"hand"}`
- mulligan: `{"seq":2,"kind":"mulligan","seat":1,"redraw":false}`
- phase_started: `{"seq":25,"kind":"phase_started","phase":"refresh","seat":1}`
- power_changed: `{"seq":43,"kind":"power_changed","card":146,"power":4000}`
- trigger_activated: `{"seq":63,"kind":"trigger_activated","seat":1,"card":{"id":195,"number":"ST02-015"}}`
- turn_started: `{"seq":24,"kind":"turn_started","turn":1,"seat":1}`

## 7. What a client must never assume

- That it can see what the protocol does not send. Hidden cards have no number anywhere and no id in the view or
  events. Do not infer them from ids: ids are shuffled.
- That an id means the same card to the other seat, or that a card keeps its id after it left this seat's sight
  (in a game with a sealed seat neither holds: section 2).
- That a seed is harmless. Anyone holding the seed and this engine can recompute every deck order, and the card ids
  are shuffled from it. Only the `start` reply carries it, for the host: no view, decision, event or error does. A
  host that seats two people lets the engine draw the seed (128 random bits), or draws at least as many itself, and
  never sends it to a client: a short seed could be found from the card ids by trying every seed.
- That `truth` exists in a real game. It is a test request, refused unless the game opted in.
- That `choices` lists every legal answer: `pick_cards`, `order` and `top_or_bottom` are capped (section 5).
- That a choice number means the same thing in a later decision. Send `decision` with every `act`.
- That its own `act` is the only thing that happened. AI and opponent actions add events; after every `act` and
  `ai`, read `events` since the last `seq` handled.
- That every event names a card, or that `card` is always an object: it can be null or a bare id, by kind.
- That another seat's `decision` and `view` are for its eyes. A client asks only for its own seat.
- That the sets of `kind`, `do`, `purpose`, `reason` and `phase` values are closed. New ones can appear; ignore
  what you do not know (`engine_note` is the engine saying it has an event this protocol has not named).
- That objects have a fixed set of fields. New fields can be added anywhere; ignore unknown ones.
- That deck lists are legal. The engine plays any deck it is given.
- That the engine is quick: a full-AI Main Phase decision can take about 1.5 s, and the process about 6 s to start.
- That the engine is Python. The lines hold integers, strings, booleans, null, lists and objects only, tagged by
  strings under `kind` and `do` (a Rust client can read them as `#[serde(tag = "kind")]` enums).

## 8. Not covered yet

- Saving, loading or replaying a game from a file; undo; concede; rematch; time limits.
- Which effect caused a move or a K.O. (`card_moved` has a `reason`, not the causing card).
- The words of a second choice inside one ability: `mode_texts` only numbers the options there (`Option 1`, `Option 2`).
- The exact limit behind `set_rule` on a `pick_cards` (the engine checks it; the client only learns one exists).
- A hand card revealed by an effect shows in the events, not in the view; Life cards a seat looked at stay hidden in
  the view.
- `order` of simultaneous effects (purpose `effects`) was answered in self-play but has no captured example here;
  `life_card_turned` and `replacement_applied` have not occurred in any run yet.
