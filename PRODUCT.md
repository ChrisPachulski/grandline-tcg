# Grandline

## What it is

An unofficial, fan-made client for the One Piece Card Game: players play the real card game on their own Macs,
against the engine's AI or each other on the same network. It is its own program. It has no relation to any other
card game's client: no code, files, message shapes or screen layouts come from one.

## Platform

web

The screens are a web interface (TypeScript, PixiJS on WebGPU for the table) inside a Tauri 2 desktop shell. Desktop
only: Intel and Apple silicon Macs at 60 Hz and 120 Hz, windows from about 1440 x 900 to 2560 x 1440 points. Mouse and keyboard. No phone or tablet layout.

## Who uses it

Players who know the card game well and have little patience for interface that looks unfinished, misaligned or
borrowed, and newcomers being taught the game, who have never played it and need to be told what they can do now.

## What it contains

The duel (against the AI first), deck pick, a deck builder and a collection with every card owned; a guided first
game and options come next. No store, packs, currencies, battle pass, daily quests or crafting: nothing is sold and nothing is
unlocked.

## What matters, in order

1. The player always knows whose turn it is, what phase, what they can do now and what just happened.
2. Cards are the stars: the official card faces, large enough to read power, cost and the first line of text.
3. It feels like One Piece (a ship's timber, wanted posters, sailcloth, ink, one red) and like nothing else.
4. Sizes, spacing and alignment are exact and consistent from screen to screen.
5. It is fast: display-rate motion, nothing that makes the player wait.

## Voice

Plain words, the card game's own terms (Leader, Character, Event, Stage, DON!!, Life, Trash, Counter, Blocker,
Trigger, active, rested). Short labels. No jokes in controls.

## Constraints

- The rules, legal choices and AI come from the engine (engine/PROTOCOL.md): the client never decides what is legal.
- Card faces are the official card images, fetched by each player from the official card list
  (`tools/fetch_cards.py`) into a local folder git never tracks, stored as JPEG and shown whole (the list stamps
  most of them "SAMPLE"): nothing is drawn over a face, cropped or retouched.
- The typefaces are Fondamento (names and headings), Stardos Stencil (numbers and labels) and Alegreya Sans (reading
  text), all under the OFL. The painted pieces (timber, planks, tags, posters, rope) are the project's own.
