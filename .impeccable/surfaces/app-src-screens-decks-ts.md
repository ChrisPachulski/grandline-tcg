---
version: 1
slug: "app-src-screens-decks-ts"
primary_target: "app/src/screens/decks.ts"
related_targets: ["app/index.html","app/src/style.css","app/src/grid.ts"]
---

# Decks

Scope: Decks: the saved decks, and New, Open, Rename, Duplicate and Delete. Mode: operate.

Audience and task: find a saved deck, see what is in it and whether the engine calls it legal, open it to edit, or make a new one. Delete and Rename ask first.

Constraints: the engine decides what is legal (check_deck, start with check_decks); card faces unaltered; the three OFL faces and the six type sizes; one shell for every screen outside the duel (layout.ts shellBoxes: nameboard 56 at 16, body from 88, column at least 280, the grid's card 112 x 157 with a 30 foot, 12 and 10 gutters, fit scaling as the duel); Back and Esc the same on every screen; nothing borrowed from another card game's client.

## Direction contract

THESIS: Every screen outside the duel is one shell, the way the duel is one grid: a pitch nameboard across the head, a sailcloth column at the left that reads about the thing in hand (the deck's manifest, a card, the deck lists), and the one card grid filling the right at the duel's own card size. It refuses the category default of a deck list as a right-hand sidebar beside a card pool, and screens that each invent their own margins.

OWN-WORLD: Below deck on the same ship. The timber bulkhead is the ground; the pitch nameboard with brass nails carries Back at its left end, the screen's name in Fondamento 32 and the screen's planks at its right, the one vermilion plank last. Everything read sits on sailcloth in chart ink; cards hang on the timber at 112 x 157 with a tarred foot tag (name in foam, count in ochre); the six card colours are painted seals; the engine's verdict is a stamp (LEGAL in the victory stamp's teal, DRAFT in the ink stamp); the deck picked wears the red tack and an ink outline.

STORY: The player reads the saved decks in the column (newest first), clicks one, sees its cards in the grid with their counts and its verdict in the head row, and opens, renames, duplicates or deletes it; the question for Rename and Delete takes the nameboard and Esc answers no.

FIRST VIEWPORT: 1440 x 900 points. Nameboard (Back, "Decks", New deck). Left column: the saved decks as rows (Leader thumbnail 50 x 70, name, Leader and colours, verdict tag, card count). Head row over the grid: the card count and verdict tags at the left, Delete, Duplicate, Rename and Open (the one vermilion plank, last) at the right. The grid: the chosen deck's Leader then its cards, 9 columns of 112 x 157, a count tag under each.

FORM: structure 3 of 6 on my ranked list ("Manifest left"), the dealt lead of the roll, taken as locked because this was an unattended subagent run with no decision page (inferred from PRODUCT.md and DESIGN.md, as the brief directed); seed:79c1163eeda5948a. Ranked list: 1 column right as in the duel, 2 back-row band (verdict notice and Leader cell under the grid), 3 manifest left, 4 three zones, 5 deck first, 6 Leader wall funnel. Raise kept from 1: the card view is the duel inspector's reading. Signature move: the engine stamps the manifest LEGAL or DRAFT and re-stamps it, with a short press, when its verdict flips.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
