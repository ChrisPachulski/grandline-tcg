# Grandline

## What it is

A private client for the One Piece Card Game: the owner and people he invites play the real card game on their own
Macs, against the game's AI or each other on his home network. It is its own program. It has no relation to any other
card game's client: no code, files, message shapes or screen layouts come from one (owner's mandate, 2026-11-25).

## Platform

web

The screens are a web interface (TypeScript, PixiJS on WebGPU for the table) inside a Tauri 2 desktop shell. Desktop
only: an Intel iMac at 60 Hz (windows around 1440 x 900 to 2560 x 1440 points) and an M4 Pro MacBook at 120 Hz
(1512 x 982 and 1728 x 1117 points). Mouse and keyboard. No phone or tablet layout.

## Who uses it

The owner, who knows the card game well and has little patience for interface that looks unfinished, misaligned or
borrowed, and friends he teaches the game to, who have never played it and need to be told what they can do now.

## What it contains

The duel (against the AI first), deck pick, a deck builder and a collection with every card owned, a guided first
game, and options. No store, packs, currencies, battle pass, daily quests or crafting: nothing is sold and nothing is
unlocked.

## What matters, in order

1. The player always knows whose turn it is, what phase, what they can do now and what just happened.
2. Cards are the stars: the official card faces, large enough to read power, cost and the first line of text.
3. It feels like One Piece (a ship's timber, wanted posters, sailcloth, ink, one red) and like nothing else.
4. Sizes, spacing and alignment are exact and consistent from screen to screen. The owner's standing complaint about
   the previous build was sizing, spacing and layout that varied from screen to screen.
5. It is fast: display-rate motion, nothing that makes the player wait.

## Voice

Plain words, the card game's own terms (Leader, Character, Event, Stage, DON!!, Life, Trash, Counter, Blocker,
Trigger, active, rested). Short labels. No jokes in controls.

## Constraints

- The rules, legal choices and AI come from the engine (engine/PROTOCOL.md): the client never decides what is legal.
- Card faces are the official card images. The official card list stamps most of them "SAMPLE": the client shows a
  clean scan where one exists, else the stamped image with the stamp painted out and the result reviewed by eye, else
  (21 cards, lettering the cleaning garbled) the stamped image. Nothing else on a face is changed.
- The typefaces are Fondamento (names and headings), Stardos Stencil (numbers and labels) and Alegreya Sans (reading
  text), all under the OFL. The painted pieces (timber, planks, tags, posters, rope) are the project's own.
