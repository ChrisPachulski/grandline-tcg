---
version: 1
slug: "app-src-screens-builder-ts"
primary_target: "app/src/screens/builder.ts"
related_targets: ["app/index.html","app/src/style.css","app/src/grid.ts","app/src/shell.ts"]
---

# Deck builder

Scope: the deck builder: a Leader, 50 cards, the engine's verdict live, save (a draft when not legal), import and export as text. Mode: operate.

Audience and task: build a deck by clicks. The client never decides legality: it narrows the grid to the Leader's colours and stops + at a card's copy limit as conveniences; the verdict shown is always the engine's check_deck, asked after each change (debounced), every problem in its words, its cards marked.

Constraints: the engine decides what is legal (check_deck, start with check_decks); card faces unaltered; the three OFL faces and the six type sizes; one shell for every screen outside the duel (layout.ts shellBoxes: nameboard 56 at 16, body from 88, column at least 280, the grid's card 112 x 157 with a 30 foot, 12 and 10 gutters, fit scaling as the duel); Back and Esc the same on every screen; nothing borrowed from another card game's client.

## Direction contract

THESIS: Every screen outside the duel is one shell, the way the duel is one grid: a pitch nameboard across the head, a sailcloth column at the left that reads about the thing in hand (the deck's manifest, a card, the deck lists), and the one card grid filling the right at the duel's own card size. It refuses the category default of a deck list as a right-hand sidebar beside a card pool, and screens that each invent their own margins.

OWN-WORLD: Below deck on the same ship. The timber bulkhead is the ground; the pitch nameboard with brass nails carries Back at its left end, the screen's name in Fondamento 32 and the screen's planks at its right, the one vermilion plank last. Everything read sits on sailcloth in chart ink; cards hang on the timber at 112 x 157 with a tarred foot tag (name in foam, count in ochre); the six card colours are painted seals; the engine's verdict is a stamp (LEGAL in the victory stamp's teal, DRAFT in the ink stamp); the deck picked wears the red tack and an ink outline.

STORY: The player chooses a Leader from the grid (the Leaders while none is chosen), then adds and removes cards with - and + under each face; the manifest in the column updates at once (count, cost-ordered list, cost curve) and the engine stamps it LEGAL or DRAFT with every problem listed and its cards marked in vermilion deep; Save keeps it (a draft is marked so and cannot be played).

FIRST VIEWPORT: 1440 x 900 points. Nameboard (Back, "Deck builder", the save note, Import, Export, Save as the one vermilion plank). Left column, the manifest: the name field; the Leader (72 x 101) with its colours, Life and DON!!, and Change Leader; the stamp and "50 of 50 cards" with the numbered problems; the cards in cost order (cost seal, name, count, - and +); the cost curve, 0 to 10, at the column's foot. Head row: words, six colour seals, category, cost, set, sort, the count tag. Grid: 9 columns of 112 x 157, each with - , count/limit, + in its foot.

FORM: structure 3 of 6 on my ranked list ("Manifest left"), the dealt lead of the roll, taken as locked because this was an unattended subagent run with no decision page (inferred from PRODUCT.md and DESIGN.md, as the brief directed); seed:79c1163eeda5948a. Ranked list: 1 column right as in the duel, 2 back-row band (verdict notice and Leader cell under the grid), 3 manifest left, 4 three zones, 5 deck first, 6 Leader wall funnel. Raise kept from 1: the card view is the duel inspector's reading. Signature move: the engine stamps the manifest LEGAL or DRAFT and re-stamps it, with a short press, when its verdict flips.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
