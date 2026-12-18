# Grandline

## What it is

Grandline is a private One Piece Card Game client for the owner and invited players. They play the real card game
against the AI or each other on the owner's home network. Grandline has its own identity. No code, files, message
shapes or screen layouts come from another card game's client (owner's mandate, 2026-11-25).

## Platform

Grandline uses a web interface in the browser and inside a Tauri 2 desktop shell on macOS. There is one client: the
Mac window and phones load the same pages, and the duel table is drawn in HTML and CSS.

- On Mac, support mouse and keyboard. Target the Intel iMac at 60 Hz (windows around 1440 x 900 to 2560 x 1440
  points) and the M4 Pro MacBook at 120 Hz (1512 x 982 and 1728 x 1117 points).
- On mobile, support touch and prioritize landscape play. Keep the cards, turn information and available actions
  readable and reachable on a phone-sized screen.

## Who uses it

The owner, who knows the card game well and has little patience for interface that looks unfinished, misaligned or
borrowed, and friends he teaches the game to, who have never played it and need to be told what they can do now.

## What it contains

### Play

Lead with the duel against the AI. Include deck selection, a deck builder, a guided first game, options and match
history. Keep Bot Match, Standard, Extra, Ranked, Friendly Battle and Draft. Match human opponents automatically
by format. Friendly Battle pairs two players for one game under Extra rules. Reserve manual invitation codes for
private friend challenges.

### Collection and progression

Players collect cards from set packs, starter decks and quests (daily, weekly and monthly Voyage bounties) and earn
captain XP. Collection counts track the copies a player owns. In Draft, players build from their own picks.

A captain kept on the Mac earns Berries, a currency that comes only from playing: completed matches, wins, bounties,
finished sets and copies beyond what a deck can hold. A finished set pays only for the cards gained on this Mac, not for
those a captain arrived with, and a captain never arrives with a card of a set still being collected. Berries are never sold. Berries buy set packs (one, five or ten at
a time, at the same price each), starter decks, sleeves and playmats in the Store. A second currency, Pearls, is bought
with money and buys the same things; it exists only once the owner turns payments on at the host (they are off by
default), and with payments off and none held it appears nowhere. Money buys only Pearls, in bundles of whole packs at a
flat rate. Single cards are not sold: set packs sometimes hold a Wanted poster, every six set packs opened give two, and a
poster turns into any one card of its rarity. Posters are never sold, and there is no battle pass or batch crafting.
(The owner withdrew the earlier "no store, no currency" rule on 2026-12-17, and chose the two currencies and posters the
same day; the Pearl architecture is built and switched off.) Every number lives in `browser/web/store.json`; how the
currencies and payments work is in `docs/STORE.md`.

Every card in the 64 sets listed in `browser/web/store.json` stays playable by everyone in constructed play, always,
whatever their collection, XP or rank. A set that is not on that list is collected: a constructed deck may use only
the copies its captain owns, until one year after the first day that Mac's host had the set; then it opens to
everyone. Draft, the guided game and the computer's deck never check ownership. The host decides ownership at every
door where a deck enters (check, save, solo start, queue, rooms and friend challenges). A browser-only server
(`gui.py` without the Mac host) has no store and no collected sets: everything stays open and its free packs work as
before.

Nothing a captain has is taken away: cards, decks, unopened packs, XP, ranks, sleeves, playmats and history survive
every update. Packs saved before the store each open one pack of any set for free.

## What matters, in order

1. The player always knows whose turn it is, what phase, what they can do now and what just happened.
2. Cards are the stars: the official card faces, large enough to read power, cost and the first line of text.
3. It feels like One Piece (the open sea, a ship's chart and brass) and like nothing else.
4. Sizes, spacing and alignment are exact and consistent from screen to screen. The owner's standing complaint about
   the previous build was sizing, spacing and layout that varied from screen to screen.
5. It is fast: display-rate motion, nothing that makes the player wait.

## Voice

Plain words, the card game's own terms (Leader, Character, Event, Stage, DON!!, Life, Trash, Counter, Blocker,
Trigger, active, rested). Short labels. No jokes in controls.

## Constraints

- The rules, legal choices and AI come from the engine (engine/PROTOCOL.md): the client never decides what is legal.
- Card faces are the official card images. The official card list stamps most of them "SAMPLE": the client shows a
  clean scan where one exists, else the stamped image with the stamp painted out and the result reviewed by eye. For 21
  cards whose lettering the painting garbled, the covered strip is rebuilt from real pictures of the same card, and on
  the 35 newest (ST37, ST38 and P-162) the see-through stamp is subtracted (`assets/cards/repaired`, private). Nothing
  else on a face is changed.
- The typefaces are the system's own: Georgia for headings and names, the system sans-serif for reading text and
  labels, and monospace for codes and tags. No font is downloaded.
