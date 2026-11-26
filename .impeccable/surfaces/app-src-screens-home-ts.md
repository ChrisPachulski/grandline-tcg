---
version: 1
slug: "app-src-screens-home-ts"
primary_target: "app/src/screens/home.ts"
related_targets: ["app/index.html","app/src/style.css","app/src/shell.ts"]
---

# Front screen

Scope: the front screen: the way into Play, Decks, Collection, Settings and Quit. Mode: operate.

Audience and task: the owner and the friends he teaches; open the app and go where you mean to in one click. No dead entries (the guided first game and options come later and are not shown).

Constraints: the engine decides what is legal (check_deck, start with check_decks); card faces unaltered; the three OFL faces and the six type sizes; one shell for every screen outside the duel (layout.ts shellBoxes: nameboard 56 at 16, body from 88, column at least 280, the grid's card 112 x 157 with a 30 foot, 12 and 10 gutters, fit scaling as the duel); Back and Esc the same on every screen; nothing borrowed from another card game's client.

## Direction contract

THESIS: Every screen outside the duel is one shell, the way the duel is one grid: a pitch nameboard across the head, a sailcloth column at the left that reads about the thing in hand (the deck's manifest, a card, the deck lists), and the one card grid filling the right at the duel's own card size. It refuses the category default of a deck list as a right-hand sidebar beside a card pool, and screens that each invent their own margins.

OWN-WORLD: Below deck on the same ship. The timber bulkhead is the ground; the pitch nameboard with brass nails carries Back at its left end, the screen's name in Fondamento 32 and the screen's planks at its right, the one vermilion plank last. Everything read sits on sailcloth in chart ink; cards hang on the timber at 112 x 157 with a tarred foot tag (name in foam, count in ochre); the six card colours are painted seals; the engine's verdict is a stamp (LEGAL in the victory stamp's teal, DRAFT in the ink stamp); the deck picked wears the red tack and an ink outline.

STORY: The player sees three doors on the bulkhead, each showing the faces it leads to and one plain fact (the matchup chosen last, how many decks are saved, 2,969 cards all owned), and clicks the one they want; Settings and Quit wait at the nameboard's right end.

FIRST VIEWPORT: 1440 x 900 points. Nameboard 16 from each edge, 56 tall: "Grandline" at its left, Settings and Quit at its right. Under it three sailcloth door sheets, equal thirds of the body (16 apart, margin to margin), centred in the body's height: Play (your Leader and the AI's, 150 x 210, tilted 4 degrees apart; the one vermilion plank), Decks (the Leader of the deck saved last, or an empty slot), Collection (three Characters fanned); a fact line under each plank.

FORM: structure 3 of 6 on my ranked list ("Manifest left"), the dealt lead of the roll, taken as locked because this was an unattended subagent run with no decision page (inferred from PRODUCT.md and DESIGN.md, as the brief directed); seed:79c1163eeda5948a. Ranked list: 1 column right as in the duel, 2 back-row band (verdict notice and Leader cell under the grid), 3 manifest left, 4 three zones, 5 deck first, 6 Leader wall funnel. Raise kept from 1: the card view is the duel inspector's reading. Signature move: the engine stamps the manifest LEGAL or DRAFT and re-stamps it, with a short press, when its verdict flips.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
