---
version: 1
slug: "app-src-screens-collection-ts"
primary_target: "app/src/screens/collection.ts"
related_targets: ["app/index.html","app/src/style.css","app/src/grid.ts","app/src/catalog.ts"]
---

# Collection

Scope: the collection: all 2,969 cards, all owned, filtered, sorted and read. Mode: operate.

Audience and task: find a card by colour, category, cost, set or words (name, number, types, effect text), see how many show, and read it large with its text and facts.

Constraints: the engine decides what is legal (check_deck, start with check_decks); card faces unaltered; the three OFL faces and the six type sizes; one shell for every screen outside the duel (layout.ts shellBoxes: nameboard 56 at 16, body from 88, column at least 280, the grid's card 112 x 157 with a 30 foot, 12 and 10 gutters, fit scaling as the duel); Back and Esc the same on every screen; nothing borrowed from another card game's client.

## Direction contract

THESIS: Every screen outside the duel is one shell, the way the duel is one grid: a pitch nameboard across the head, a sailcloth column at the left that reads about the thing in hand (the deck's manifest, a card, the deck lists), and the one card grid filling the right at the duel's own card size. It refuses the category default of a deck list as a right-hand sidebar beside a card pool, and screens that each invent their own margins.

OWN-WORLD: Below deck on the same ship. The timber bulkhead is the ground; the pitch nameboard with brass nails carries Back at its left end, the screen's name in Fondamento 32 and the screen's planks at its right, the one vermilion plank last. Everything read sits on sailcloth in chart ink; cards hang on the timber at 112 x 157 with a tarred foot tag (name in foam, count in ochre); the six card colours are painted seals; the engine's verdict is a stamp (LEGAL in the victory stamp's teal, DRAFT in the ink stamp); the deck picked wears the red tack and an ink outline.

STORY: The player narrows the grid with the head row, reads the count, clicks a face, and reads that card in the column (the face at the column's width, the name, a stencilled line of numbers, types, the text, the trigger, the set, rarity and copy limit).

FIRST VIEWPORT: 1440 x 900 points. Nameboard (Back, "Collection"). Left column: the card view of the card clicked (the first shown until then). Head row: words, six colour seals, category, cost, set, sort, "Cards N of 2,969" as a tag at the right end. Grid: 9 columns of 112 x 157 on the 124 x 203 pitch, the card number on a tarred tag under each, virtual (about nine rows in the DOM), thumbnails loaded as rows are placed.

FORM: structure 3 of 6 on my ranked list ("Manifest left"), the dealt lead of the roll, taken as locked because this was an unattended subagent run with no decision page (inferred from PRODUCT.md and DESIGN.md, as the brief directed); seed:79c1163eeda5948a. Ranked list: 1 column right as in the duel, 2 back-row band (verdict notice and Leader cell under the grid), 3 manifest left, 4 three zones, 5 deck first, 6 Leader wall funnel. Raise kept from 1: the card view is the duel inspector's reading. Signature move: the engine stamps the manifest LEGAL or DRAFT and re-stamps it, with a short press, when its verdict flips.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
