<h1 align="center">Grandline</h1>

<p align="center"><em>Your cards, your machine, your table. Nobody else's server.</em></p>

<p align="center">
  <img src="https://img.shields.io/badge/engine-Python%203.10%2B%2C%20stdlib%20only-111111?style=flat-square" alt="Engine: Python 3.10+, standard library only">
  <img src="https://img.shields.io/badge/client-Tauri%202%20%2B%20PixiJS-111111?style=flat-square" alt="Client: Tauri 2 and PixiJS">
  <img src="https://img.shields.io/badge/license-MIT-111111?style=flat-square" alt="License: MIT">
  <img src="https://img.shields.io/badge/central%20server-none-111111?style=flat-square" alt="Central server: none">
</p>

<p align="center"><img src="docs/media/hero.avif" alt="The front screen, then Play: two decks picked, the duel starts, cards are played and attack across the centre line while the log fills in the column" width="100%"><br><sub>The front screen, Play, and the first turns of a duel against the engine's AI.</sub></p>

You want to play the card game tonight: against a patient opponent, or against a friend across town. You do not
want an account, a store, a battle pass, or a stranger's server sitting between the two of you.

Grandline is an unofficial, fan-made desktop client and rules engine for the One Piece Card Game: a duel against the
engine's AI (or a friend on the same network), a deck builder and a collection browser. It is not affiliated with,
endorsed by or sponsored by Bandai or any rights holder; "One Piece" and the card game's names belong to their owners.

## What you get

- **The rules live in the engine.** `engine/serve.py` runs the game and lists every legal choice; the client only
  offers what the engine listed and decides nothing itself.
- **An AI opponent at two speeds.** Full or Fast, picked on the Play screen.
- **A deck builder the engine checks.** Add cards, and the stamp turns from DRAFT to LEGAL when the engine calls the
  deck legal; Import and Export read and write plain text lists.
- **The whole card list to browse.** Filter by colour, category, cost and set, or search by name, number, type or text.
- **Card data you fetch yourself, politely.** One request at a time, 2 s apart, and the fetcher stops at the first
  refusal instead of retrying.
- **Errata-safe card behaviour.** A hand-written card record is used only while the fetched text still matches the
  text it was written for, so a changed card is held back instead of played wrong.
- **Tables you host.** Your own engine hosts a game for one friend; there is no central server, and nobody (the
  author included) runs one for you. See [Play with a friend](#play-with-a-friend).

## Quick start

You need Python 3.10 or newer, and Node with npm and Rust to build the app (macOS). The universal build needs both
of Rust's Mac targets: `rustup target add x86_64-apple-darwin aarch64-apple-darwin`.

1. Fetch the card data (one request at a time; the engine starts only once every series is in):

   ```sh
   python3 tools/fetch_cards.py
   ```

2. Build the app and open it:

   ```sh
   cd app
   npm install
   npm run tauri build -- --target universal-apple-darwin
   open "src-tauri/target/universal-apple-darwin/release/bundle/macos/Grandline.app"
   ```

3. Click **Play**, pick two decks and **Start the duel**.

Before step 1 the front screen tells you what is missing instead of failing:

<p align="center"><img src="docs/media/fetch-first.webp" alt="The front screen before any card data is fetched: Play says to run python3 tools/fetch_cards.py first" width="70%"></p>

<table>
  <tr>
    <td width="50%"><img src="docs/media/table.webp" alt="The duel table on your turn five: your Characters in your sea, the opponent's above the centre line, the turn board and log in the column"><br><sub>Your Main Phase: cards in an ochre frame can act; the log in the column says what just happened.</sub></td>
    <td width="50%"><img src="docs/media/result.avif" alt="A fast duel played to its end, then the game-over poster: WANTED over the winning Leader, stamped YOU LOSE"><br><sub>A duel to the end: the winner's Leader on a wanted poster, with Rematch and Choose decks.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/decks.avif" alt="Decks, New deck, a Leader chosen, cards added four at a time until the stamp turns from DRAFT to LEGAL at 50 cards"><br><sub>A deck built card by card; at 50 the engine stamps it LEGAL.</sub></td>
    <td><img src="docs/media/collection.webp" alt="The collection: a grid of cards with filters for colour, category, cost and set"><br><sub>The collection: filters for colour, category, cost and set, and a search, over every card.</sub></td>
  </tr>
</table>

<sub>Card pictures are fetched by each player, so this page shows none: every card here is the stand-in the client
draws when a picture is not in the card folder. The duels in these clips use Characters with no printed text.</sub>


## How it works

```mermaid
%%{init: {"flowchart": {"defaultRenderer": "elk"}} }%%
flowchart TD
    site[/"The official English card list"/]
    fetch{{"tools/fetch_cards.py"}}
    data[("data/: cards.json, census.json, compiled_specs.json, cards/")]
    app["app/: Tauri 2 shell and PixiJS screens"]
    serve["engine/serve.py: JSON lines on stdin and stdout"]
    rules["engine/engine2: rules, effects, AI"]
    specs[("engine/cards/effects: card records by number and text_hash")]
    guest["A friend's client"]
    site -->|"one request at a time"| fetch
    fetch -->|"text, pictures, compiled records"| data
    app -->|"requests: start, decision, act"| serve
    serve --> rules
    rules --> specs
    rules --> data
    app -.->|"card pictures"| data
    guest -.->|"TCP 47474, seat 2"| serve
    classDef source fill:#2a4858,stroke:#00f0ff,color:#e0e0e0
    classDef staging fill:#1a1a2a,stroke:#8888cc,color:#c0c0c0
    classDef output fill:#1a3a2a,stroke:#00ff88,color:#e0e0e0
    classDef modelling fill:#3a3a1a,stroke:#ffcc00,color:#e0e0e0
    class site,guest source
    class fetch staging
    class data,specs output
    class app,serve,rules modelling
```

The app starts `engine/serve.py` as a child process and speaks protocol 1 to it (`engine/PROTOCOL.md`). The engine
reads the card text you fetched, and the effect records in `engine/cards/effects/` say what each card does by card
number and mechanics; none of them holds printed card text.

## First run: fetch the card data

This repository holds code and the project's own pictures and fonts: the rules engine (`engine/`, Python 3.10+, standard library), the client
(`app/`, Tauri 2 + TypeScript + PixiJS) and the card-data fetcher (`tools/fetch_cards.py`). It ships **no card
data and no card pictures**: each player fetches them from the official card list onto their own machine, into
`data/`, which git never tracks.

```sh
python3 tools/fetch_cards.py            # every series: card data, then pictures (one request at a time)
python3 tools/fetch_cards.py --no-images  # card data only (about 60 requests)
python3 tools/fetch_cards.py --list       # the series of the card list
python3 tools/fetch_cards.py --sets ST-01 # one series (the engine starts only once every series is in)
```

The fetcher waits between requests (`--delay`, 2 s by default, never under 1 s), sends one request at a time and
stops at the first refusal (HTTP 403 or 429) or failure, without retrying: run it again later and it keeps what it
already has. It writes `data/cards.json`, then `data/census.json` and `data/compiled_specs.json` (built locally
by the engine's effect compiler from the fetched text), and `data/cards/<number>.jpg` with `data/cards/thumbs/`
(pictures need Pillow or macOS `sips`). `GRANDLINE_DATA` names another data folder. Until the data is there, the
engine answers every request with `no_card_data` and the app's front screen says "Fetch card data first".

Card behaviour lives in `engine/cards/effects/`: hand-written effect records (card number, mechanics and scenario
tests, no card text) and the compiler that turns the fetched card text into records on your machine. A record is
used only while the fetched text still hashes to the `text_hash` it was written for, so an errata holds a card
back instead of playing it wrong.

## Build and run the app (macOS)

```sh
cd app
npm install
npm run tauri build -- --target universal-apple-darwin
open "src-tauri/target/universal-apple-darwin/release/bundle/macos/Grandline.app"
```

Details, settings and the scripted runs (`GL_AUTOPLAY`, `GL_TOUR`): `app/README.md`. The engine's JSON-lines
protocol: `engine/PROTOCOL.md`. Design record: `DESIGN.md`, `PRODUCT.md`.

## Play with a friend

Grandline has no accounts, no lobby and no central server. One of the two players hosts a **table**: their own
engine listens on TCP port 47474 and the friend's client connects straight to it. Over the internet, the safe way is a
private network you both join (Tailscale, ZeroTier, WireGuard) or an SSH tunnel; the table has no check of who sits
and no encryption of its own. The engine hosts tables today; the app does not yet have a screen to open or join one.

[`HOSTING.md`](HOSTING.md) walks through a table in two terminals, the ways to reach a host, what to know before
you open one to a network, and what to rename when you publish a build of your own.

## Engine tests

Every engine module checks itself when imported; with the card data fetched:

```sh
python3 engine/engine2/check.py   # spec audit and 24 seeded AI-vs-AI games with the rule invariants (read-only)
python3 engine/engine2/suite.py   # every record's scenario tests, the rules scenarios and a smoke run of every ability
```

`suite.py` rewrites the tracked reports `engine/playable.json` and `engine/engine2/check_cards.json` (they come out
unchanged when nothing changed). Two terminal programs drive the engine without the app: `python3 engine/play.py`
(you play ST-01 against the AI, choosing by number) and `python3 engine/selfplay.py` (seeded AI-against-AI games that
check no seat sees what it may not).

## The pictures on this page

<details>
<summary>How the clips and stills above are made, so a fork can make its own</summary>

`app/tests/media.spec.ts` records them in the browser build with the card data fetched and no card pictures, so
every face is the client's own stand-in; its duels play decks of Characters with no printed text, and it writes each
duel's log beside its video so you can check no card text reached the screen. `tools/make_media.sh` turns the
recordings into the AVIF clips and WebP stills in `docs/media/`.

```sh
mkdir -p /tmp/no-pictures
cd app && npm run build
GL_MEDIA=1 GRANDLINE_CARDS=/tmp/no-pictures npx playwright test media
cd .. && sh tools/make_media.sh   # needs ffmpeg (libaom-av1) and cwebp
```

</details>

## License

MIT (`LICENSE`) for the code and the project's own painted pieces in `app/public/`. The fonts in
`app/public/fonts/` keep their SIL Open Font License (the `OFL*.txt` files beside them). Card data and card pictures
are not part of this repository and no licence here covers them: each player fetches them for their own use.
