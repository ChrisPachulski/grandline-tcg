# Grandline

An unofficial, fan-made desktop client and rules engine for the One Piece Card Game: a duel against the engine's AI
(or a friend on the same network), a deck builder and a collection browser. It is not affiliated with, endorsed by
or sponsored by Bandai or any rights holder; "One Piece" and the card game's names belong to their owners.

This repository holds code only: the rules engine (`engine/`, Python 3.10+, standard library), the client
(`app/`, Tauri 2 + TypeScript + PixiJS) and the card-data fetcher (`tools/fetch_cards.py`). It ships **no card
data and no card pictures**: each player fetches them from the official card list onto their own machine, into
`data/`, which git never tracks.

## First run: fetch the card data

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

## Engine tests

Every engine module checks itself when imported; with the card data fetched:

```sh
python3 engine/engine2/check.py   # spec audit and 24 seeded AI-vs-AI games with the rule invariants (read-only)
python3 engine/engine2/suite.py   # every record's scenario tests, the rules scenarios and a smoke run of every ability
```

## License

MIT (`LICENSE`) for the code and the project's own painted pieces in `app/public/`. The fonts in
`app/public/fonts/` keep their SIL Open Font License (the `OFL*.txt` files beside them). Card data and card pictures
are not part of this repository and no licence here covers them: each player fetches them for their own use.
