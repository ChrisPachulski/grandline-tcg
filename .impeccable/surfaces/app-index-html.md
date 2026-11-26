---
version: 1
slug: "app-index-html"
primary_target: "app/index.html"
related_targets: ["app/src/layout.ts","app/src/table.ts","app/src/style.css"]
---

# Duel screen

Scope: the duel against the AI (table, notice, reading column, start, mulligan, game over). Mode: operate.

Audience and task: the owner (knows the game, no patience for loose layout) and friends learning it. Every moment: whose turn, which phase, what may act, what a click does, what just happened.

Constraints: the engine decides what is legal; card faces unaltered; three OFL faces only; motion on the canvas by transform and opacity; MSAA off; test hooks (data-offer, #turn, #start-game, #rematch, #back, #leave) keep working. Characters at least 112 points wide at 1440 x 900; card size capped at fit 1.7 (190 wide). The composition lives in app/src/layout.ts alone, so the owner can overrule it there.

## Direction contract

THESIS: The duel is a sea battle seen from your own ship, and the cards are the stars: height, the scarce dimension on 16:10 screens, goes to cards; width, the spare one, holds a reading column. The question the game asks sits as a notice in one fixed place by your Leader and nothing ever opens over a card. It refuses the category default of a prompt that floats over the board and a menu that pops up on the card.

OWN-WORLD: Two seas (Grand Line blue yours, New World indigo theirs) meeting at a vermilion Red Line; halftone tone and chart lines on the grid's gutters; the ship's timber behind a sailcloth reading column; tarred pitch tags with sea-foam stencil for every label, count and power; planks for buttons, the primary one vermilion; ochre rope frame, sea-foam sight brackets and a red tack as the three signs.

STORY: The player reads the board at a glance (two mirrored seats on one grid), sees which cards may act, reads the notice by their Leader and its red plank, clicks, and reads in the column what happened and what a card says.

FIRST VIEWPORT: 1440 x 900 points. The table left of a 300-point column (turn board at its head, then the log; the card view, pick tray, trash and revealed cards open there). Grid: six square 157-point cells and a 78-point pile column, 12 gutters, 1092 wide. Rows top to bottom: the opponent's hand (51: a tight fan of small backs at the top-left, across from yours), their back row (Trash, resolving, Stage, Leader, their DON!! deck and cost area in the notice's mirror place), their front row (Deck, Characters, Life), the Red Line seam (20), your front row (Life, Characters, Deck), your back row (the notice 495 x 157 at c0 to c2 with the red plank at its right end, Leader, Stage, resolving, Trash), your hand row (161: DON!! deck and cost area under the notice, the hand whole under the rest). Cards 112 x 157; piles and DON!! 72 x 101; fit capped at 1.7.

FORM: structure 7 of 7 on my ranked list ("Notice board"), a dealt card of the roll, locked by the team lead for the owner (2026-11-25 20:05) over the dealt lead (structure 6, built first and replaced); seed:5799a826c4298542. Raises kept from declined challengers: split-flap board (fixed cells; only contents change), design annual (quiet outlines for empty slots), slide rack (six type sizes; rank by face, case and surface).

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
