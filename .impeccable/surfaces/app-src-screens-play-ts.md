---
version: 1
slug: "app-src-screens-play-ts"
primary_target: "app/src/screens/play.ts"
related_targets: ["app/index.html","app/src/style.css","app/src/parts.ts"]
---

# Play (deck pick)

Scope: Play: choose your deck and the AI's, the seed, who goes first and the AI, then Start the duel. Mode: operate.

Audience and task: pick two decks the engine calls legal and start; a deck the engine refuses says why in its own words and cannot start. Test hooks #start, #seed-input, #first, #level, #start-game keep working.

Constraints: the engine decides what is legal (check_deck, start with check_decks); card faces unaltered; the three OFL faces and the six type sizes; one shell for every screen outside the duel (layout.ts shellBoxes: nameboard 56 at 16, body from 88, column at least 280, the grid's card 112 x 157 with a 30 foot, 12 and 10 gutters, fit scaling as the duel); Back and Esc the same on every screen; nothing borrowed from another card game's client.

## Direction contract

THESIS: Every screen outside the duel is one shell, the way the duel is one grid: a pitch nameboard across the head, a sailcloth column at the left that reads about the thing in hand (the deck's manifest, a card, the deck lists), and the one card grid filling the right at the duel's own card size. It refuses the category default of a deck list as a right-hand sidebar beside a card pool, and screens that each invent their own margins.

OWN-WORLD: Below deck on the same ship. The timber bulkhead is the ground; the pitch nameboard with brass nails carries Back at its left end, the screen's name in Fondamento 32 and the screen's planks at its right, the one vermilion plank last. Everything read sits on sailcloth in chart ink; cards hang on the timber at 112 x 157 with a tarred foot tag (name in foam, count in ochre); the six card colours are painted seals; the engine's verdict is a stamp (LEGAL in the victory stamp's teal, DRAFT in the ink stamp); the deck picked wears the red tack and an ink outline.

STORY: The player reads two mirrored deck lists (starter decks, then saved decks), each row with the Leader, colours, card count and the engine's verdict tag, picks one on each side (the red tack marks it), sees the two Leaders face each other in the centre, reads any problem in the engine's words, and starts.

FIRST VIEWPORT: 1440 x 900 points. Nameboard (Back, "Play"). Body: your deck list in the left column (the same box as every screen's column, 288 wide at this size), the AI's list in the mirrored column at the right margin, and between them one full-height sailcloth sheet: the two Leaders at 150 x 210 with names and "against", the problems line, the three fields, Start the duel (the one vermilion plank) at the right, the engine status under it.

FORM: structure 3 of 6 on my ranked list ("Manifest left"), the dealt lead of the roll, taken as locked because this was an unattended subagent run with no decision page (inferred from PRODUCT.md and DESIGN.md, as the brief directed); seed:79c1163eeda5948a. Ranked list: 1 column right as in the duel, 2 back-row band (verdict notice and Leader cell under the grid), 3 manifest left, 4 three zones, 5 deck first, 6 Leader wall funnel. Raise kept from 1: the card view is the duel inspector's reading. Signature move: the engine stamps the manifest LEGAL or DRAFT and re-stamps it, with a short press, when its verdict flips.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance.
