---
name: Grandline
description: The duel client of an unofficial, fan-made One Piece Card Game program, drawn as a sea battle seen from your own ship.
colors:
  home-sea-blue: "#0b4f7c"
  far-sea-indigo: "#123a6b"
  centre-line-vermilion: "#d23a22"
  vermilion-plank: "#c9351f"
  vermilion-deep: "#a82a16"
  island-ochre: "#e2a93b"
  teal-deep: "#1f6e69"
  chart-ink: "#0f1b2d"
  sea-foam: "#eef6f7"
  sailcloth: "#efe3c6"
  sailcloth-shade: "#d9c7a0"
  parchment: "#e8d3a2"
  poster-ink: "#362416"
  timber: "#6b4423"
  timber-deep: "#3e2412"
  pitch: "#1b2636"
  driftwood: "#8c8578"
  brass: "#f6d48a"
  brass-shadow: "#9c6a1a"
typography:
  display:
    fontFamily: "Fondamento, serif"
    fontSize: "48px"
    fontWeight: 400
    lineHeight: 1
  name:
    fontFamily: "Fondamento, serif"
    fontSize: "22px"
    fontWeight: 400
    lineHeight: 1.2
  headline:
    fontFamily: "Alegreya Sans, sans-serif"
    fontSize: "22px"
    fontWeight: 500
    lineHeight: 1.15
  body:
    fontFamily: "Alegreya Sans, sans-serif"
    fontSize: "17px"
    fontWeight: 500
    lineHeight: 1.3
  small:
    fontFamily: "Alegreya Sans, sans-serif"
    fontSize: "15px"
    fontWeight: 500
    lineHeight: 1.3
  plank:
    fontFamily: "Stardos Stencil, serif"
    fontSize: "17px"
    fontWeight: 700
    letterSpacing: "0.04em"
  label:
    fontFamily: "Stardos Stencil, serif"
    fontSize: "13px"
    fontWeight: 700
    letterSpacing: "0.1em"
  numeral:
    fontFamily: "Stardos Stencil, serif"
    fontSize: "22px"
    fontWeight: 700
    letterSpacing: "0.04em"
  stamp:
    fontFamily: "Stardos Stencil, serif"
    fontSize: "32px"
    fontWeight: 700
    letterSpacing: "0.08em"
rounded:
  plank: "3px"
  plate: "3px"
  slot: "5px"
  card-face: "7px"
  seal: "9999px"
spacing:
  s1: "4px"
  s2: "8px"
  s3: "12px"
  s4: "16px"
  s5: "24px"
  s6: "32px"
  s7: "48px"
  gutter: "12px"
  row-gap: "10px"
  cell: "157px"
  pile-column: "78px"
  pitch: "169px"
  margin: "16px"
  column: "300px"
  shell-board: "56px"
  shell-body-top: "88px"
  shell-head: "40px"
  shell-column-min: "280px"
  grid-pitch-x: "124px"
  grid-pitch-y: "203px"
components:
  plank-primary:
    backgroundColor: "{colors.vermilion-plank}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.plank}"
    rounded: "{rounded.plank}"
    padding: "10px 26px 9px"
    height: "40px"
  plank-secondary:
    backgroundColor: "{colors.timber}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.plank}"
    rounded: "{rounded.plank}"
    padding: "10px 26px 9px"
    height: "40px"
  plank-small:
    backgroundColor: "{colors.timber}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.label}"
    rounded: "{rounded.plank}"
    padding: "7px 20px 6px"
    height: "30px"
  plank-disabled:
    backgroundColor: "{colors.driftwood}"
    textColor: "{colors.sailcloth-shade}"
    rounded: "{rounded.plank}"
  sheet-sailcloth:
    backgroundColor: "{colors.sailcloth}"
    textColor: "{colors.chart-ink}"
  board-turn:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.numeral}"
    height: "112px"
  notice:
    backgroundColor: "{colors.sailcloth}"
    textColor: "{colors.chart-ink}"
    typography: "{typography.headline}"
    width: "495px"
    height: "157px"
  column:
    backgroundColor: "{colors.sailcloth}"
    textColor: "{colors.chart-ink}"
    width: "300px"
  tag-tarred:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.label}"
    height: "20px"
  plate-power:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.plank}"
    rounded: "{rounded.plate}"
  plate-power-raised:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.island-ochre}"
  seal-cost:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.label}"
    rounded: "{rounded.seal}"
    size: "22px"
  plate-don:
    backgroundColor: "{colors.island-ochre}"
    textColor: "{colors.chart-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.plate}"
  card:
    width: "112px"
    height: "157px"
    rounded: "{rounded.slot}"
  pile-card:
    width: "72px"
    height: "101px"
    rounded: "{rounded.slot}"
  input-field:
    backgroundColor: "#fbf4e2"
    textColor: "{colors.chart-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.plank}"
    height: "40px"
  nameboard:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.sea-foam}"
    typography: "{typography.stamp}"
    rounded: "{rounded.plank}"
    height: "56px"
  grid-cell:
    width: "112px"
    height: "193px"
    rounded: "{rounded.slot}"
  deck-row:
    textColor: "{colors.chart-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.plank}"
    height: "78px"
  verdict-stamp:
    textColor: "{colors.teal-deep}"
    typography: "{typography.numeral}"
    width: "112px"
    height: "41px"
  verdict-tag-legal:
    backgroundColor: "{colors.pitch}"
    textColor: "{colors.island-ochre}"
    typography: "{typography.label}"
    height: "20px"
  verdict-tag-draft:
    textColor: "{colors.chart-ink}"
    typography: "{typography.label}"
    height: "20px"
  seal-color:
    size: "30px"
    rounded: "{rounded.seal}"
---

# Design System: Grandline

## Overview

**Creative North Star: "The Crew's Ship"**

Everything the player touches is a thing a pirate crew keeps aboard: a plank painted with a word, a flag on a
halyard, a wanted poster, a sheet of sailcloth lashed up to read from, a parchment slip, a tarred tag on a string,
a rope with knots in it, a red tack. It is drawn the way the manga draws things: flat paint, a confident ink line,
halftone dots for tone. No gradients for volume, no glow, no lens light.

The duel is a sea battle seen from your own ship. The table fills the window left of a reading column: two
seas (yours home-sea blue, theirs far-sea indigo) meet at the Centre Line, and each seat's zones sit on one grid,
mirrored about that line. The column is one sailcloth sheet tacked to the ship's timber: the turn board at its head,
then the log, and everything that is read at length (a card's full text, a pick tray, a trash, revealed cards). The
question the game asks you is a notice in one fixed place, left of your Leader, with its one red plank; nothing ever
opens over a card. Official card faces are the only fully rendered pictures on screen; every surface of ours is
flat enough to sit behind them.

The screens before and after a duel (the front screen, Play, Decks, the deck builder, the collection, Settings) are
below deck on the same ship: one shell on the timber bulkhead. A pitch nameboard runs across the head; a sailcloth
column down the left reads about the thing in hand (a deck's manifest, a card, the deck lists); the one card grid fills
the right, the duel's own card hung on the timber with a tarred foot tag. The game-over poster is the ship's notice
board: a wanted poster stamped with the result over a navy halftone wash.

**Key Characteristics:**
- One grid for the whole duel: six square cells of 157 points and a pile column of 78, 12-point gutters; what acts
  or is read is 112 x 157, what is counted (piles, DON!!) is 72 x 101.
- Pale surfaces carry what is read (sailcloth, parchment); dark ones carry what is counted (pitch tags and plates).
- Three signs for three states of a card, never one frame for all.
- One vermilion plank a screen, always at the right end of the notice by your Leader.
- Painted pieces are the project's own rasters; planks, tags, plates and seals are drawn in code in the same flat hand.
- One shell for every screen outside the duel: the nameboard, the column at the left, the head row and the grid, at
  the same boxes on every screen; the grid's card is the duel's card.

## Colors

A full palette where each colour is a material, committed at the scale of whole surfaces.

### Primary
- **Centre Line Vermilion** (centre-line-vermilion): the Centre Line between the seats, the red tack on a picked card, a loss
  plate ("-1 LIFE", "K.O."), the attack stroke. Paint and wax only.
- **Vermilion Plank** (vermilion-plank): the primary plank's paint, one shade deeper than the Centre Line so its
  sea-foam lettering keeps 4.8:1. **Vermilion Deep** (vermilion-deep): the plank's lower edge, the defeat stamp,
  problem lines in the log.

### Secondary
- **Island Ochre** (island-ochre): rope and straw. The "may act" frame, the aim line, counts on tags, a raised
  power, the DON!! plate, the current phase name, the focus ring.
- **Brass** (brass, brass-shadow): nail heads on planks and the turn board. Fittings only.
- **Teal Deep** (teal-deep): the victory stamp's lettering only.

### Neutral
- **Home Sea Blue** (home-sea-blue) and **Far Sea Indigo** (far-sea-indigo): your sea and theirs, the duel's
  floor, with a sea-foam halftone at 7% and chart lines on the grid's gutters at 8%.
- **Chart Ink** (chart-ink): every outline and all text on pale surfaces. **Sea Foam** (sea-foam): text on pitch,
  timber and vermilion; the legal-target brackets on the sea.
- **Sailcloth** (sailcloth, sailcloth-shade): the notice, the reading column, the start sheet. **Parchment**
  (parchment, poster-ink): the wanted poster.
- **Timber** (timber, timber-deep): the ship's side behind the column, secondary planks, the start screen's wall. **Pitch** (pitch): the turn
  board, every tag, power plate and cost seal. **Driftwood** (driftwood): disabled planks.

### Named Rules
**The Two Seas Rule.** Your half is home-sea blue, theirs far-sea indigo; they meet at the Centre Line without
blending.

**The One Red Rule.** At rest a screen has one vermilion plank (the primary answer) and the turn pennant when it is
your turn. Tacks, stamps, the Centre Line and loss plates are wax and paint, not controls.

**The Light Surface Rule.** Text that is read sits on sailcloth or parchment in chart ink; text that counts sits on a
pitch tag in sea foam. Nothing is written straight on the sea or the timber.

**The Contrast Floor Rule.** Body and label text reach 4.5:1 (sea foam on vermilion plank 4.8, on pitch 14, ink on
sailcloth 13, ochre on pitch 7.3); display and stamp lettering 3:1. Secondary text on sailcloth is chart ink at 78%
(6.9:1), never grey.

## Typography

**Name Font:** Fondamento (serif fallback)
**Reading Font:** Alegreya Sans Medium (sans-serif fallback)
**Label Font:** Stardos Stencil Bold (serif fallback)

**Character:** Fondamento is a name written by hand; Alegreya Sans is the crew's plain writing; Stardos Stencil is
paint through a stencil, for every plank, tag, count and number.

### Hierarchy
- **Display** (Fondamento 400, 48, 1): reserved; no screen uses it now (the front screen's name sits in its nameboard).
- **Title** (Fondamento 400, 32, 1): a screen's name in its nameboard, sea foam on pitch.
- **Name** (Fondamento 400, 22, 1.2): a card's or Leader's name (inspector, start seats, poster).
- **Headline** (Alegreya Sans 500, 22, 1.15): the prompt's question, balanced over at most two lines.
- **Body** (Alegreya Sans 500, 17): fields, the game-over detail. **Small** (Alegreya Sans 500, 15, 1.3): prompt
  text and hint, the log, card text in the inspector; measure held under 62 characters.
- **Plank** (Stardos Stencil 700, 17, 0.04em): planks and the power plate.
- **Label** (Stardos Stencil 700, 13, 0.1em, capitals): tags, field labels, the phase, cost seals, DON!! plates.
- **Numeral** (Stardos Stencil 700, 22): the turn number, floats, order seals. **Stamp** (Stardos Stencil 700, 32).

### Named Rules
**The Six Sizes Rule.** 13, 15, 17, 22, 32, 48 and nothing else, on the canvas and in the DOM alike. Rank comes
from face, case and surface before size.

**No Outlined Text.** Text never gets a glow, a shadow or a stroke to survive a busy ground. A float is a plate.

## Layout

The design canvas is 1440 x 900 points scaled by fit = min(window width / 1440, window height / 900, 1.7); the
canvas grows in width (wider windows) or height (taller ones) to fill the window, so nothing letterboxes. Past fit
1.7 (cards 190 wide) cards stop growing and the sea and the timber take the room: the grid stays centred in the
table area, the column widens by at most 60 points, and extra height goes half to the seam and a quarter to each
edge. A 2560 x 1440 window is bound by its height (1440 / 900 = 1.6): cards reach 179 of the 190 cap and the
extra width goes to the seas either side of the grid (72 points each).

**The composition.** The table area runs from the left margin (16) to the column, which stands 16 from the right
edge, 300 wide (up to 360), full height less the margins. The grid is six square cells of 157 (a card turned on its
side still fits its own cell: a cell is as wide as a card is tall) and a pile column of 78, with 12-point gutters:
1092 wide, centred in the table area. Each seat is mirrored (point-symmetric) about the Centre Line:
- front row: Life (c0), Characters (c1 to c5, the middle one over the Leader), Deck (pile column);
- back row: the notice (c0 to c2, 495 x 157; on the opponent's side the same place holds their DON!! deck and cost
  area), Leader (c3), Stage (c4), cards resolving (c5), Trash (pile column);
- outer row: yours holds your DON!! deck and cost area under the notice and your hand under c3 to the pile column;
  theirs holds their hand as a tight fan of small backs (33 x 46, 13 apart, at most 150 wide) with its count tag just right of the fan (never over the backs),
  at the top-left, in the place that mirrors your hand, so their Leader and Characters lead their half.

**The row arithmetic at 1440 x 900.** Four rows of 157 (628), four gaps of 10 (40) and the seam (20) take 688.
Your hand row takes 161, the whole card, so its cost, power and name band always show; that leaves 51 for the
opponent's fan of backs. Top to bottom: their fan (51), 10, their back row (157), 10, their front row (157), the
seam (20) with the Centre Line at its middle, your front row (157), 10, your back row (157), 10, your hand row (161). A
hand card rises 12 under the pointer, into the gap, never over the notice. Your DON!! deck and cost area hang from the
hand's top line, so their tags clear the window's foot by 29 points, as the opponent's hand tag clears the top.

**Sizes by window** (points; double for retina pixels):

| window | fit | canvas | card (acts or is read) | pile and DON!! | column |
|---|---|---|---|---|---|
| 1440 x 900 | 1.00 | 1440 x 900 | 112 x 157 | 72 x 101 | 300 |
| 1512 x 982 | 1.05 | 1440 x 935 | 118 x 165 | 76 x 106 | 315 |
| 1728 x 1117 | 1.20 | 1440 x 931 | 134 x 188 | 86 x 121 | 360 |
| 2560 x 1440 | 1.60 | 1600 x 900 | 179 x 251 | 115 x 162 | 506 |

**Spacing.** 4, 8, 12, 16, 24, 32, 48. Gutters are 12 between cells, 10 between rows, 16 at the margins.

### The shell (the screens outside the duel)

The same design canvas and fit as the duel (one point is one CSS pixel at 1440 x 900; the stage is scaled by fit), so a
card is the same number of points on every screen. All boxes come from `shellBoxes()` in `app/src/layout.ts`:
- **Nameboard:** 16 from the top and both sides, 56 tall.
- **Body:** from 88 (16 under the nameboard) to 16 above the foot.
- **Column:** the sailcloth sheet at the left of the body (x 16), full body height.
- **Head row:** right of the column (16 apart), 40 tall, at the body's top: the filter row or the screen's planks.
- **Grid:** 12 under the head row. Cells are the duel's card (112 x 157) with a 30-point foot strip 6 under the face:
  112 x 193, 12 apart in a row and 10 between rows (pitch 124 x 203). The grid takes as many columns as fit beside a
  column of at least 280; the column takes what is left, so the grid's last column ends exactly on the right margin.
  The scrollbar (8 points, sailcloth shade with an ink edge) sits in the right margin.
- **Play** mirrors the column: your decks at the left, the AI's in the same box at the right margin, the matchup sheet
  full height between them. **The front screen** holds three door sheets in equal thirds of the body, margin to margin.

| window | fit | canvas | column | grid columns | grid width |
|---|---|---|---|---|---|
| 1440 x 900 | 1.00 | 1440 x 900 | 288 | 9 | 1104 |
| 1728 x 1117 | 1.20 | 1440 x 931 | 288 | 9 | 1104 |
| 2560 x 1440 | 1.60 | 1600 x 900 | 324 | 10 | 1228 |

### Named Rules
**The One Shell Rule.** Every screen outside the duel is built from the same boxes (nameboard, body, column, head row,
grid); a screen fills them, it never moves them. Back is always the nameboard's left end; Esc first closes what is open
on the screen (a question, a card view, the Leader choice), then goes back.

**The Fixed Cell Rule.** A zone never moves or resizes; only its contents change. A DON!! keeps its place in the
cost area; a rested card turns inside its own square cell.

**The Nothing Over A Card Rule.** The notice and the column have their own places; menus, trays, text, piles and
the large card read in them, never over the table. Only the attack and aim lines cross the table, thin, between
their two ends.

**The Foot Tag Rule.** Every pile and count hangs one tarred tag inside the foot of its cell (name in foam, count in
ochre), kept inside the grid; a single-card zone shows a faint outline when empty and no label when filled.

## Elevation & Depth

Flat paint with one soft drop. Sheets drop `0 3px 6px rgba(0,0,0,0.4)` (the poster `0 6px 14px rgba(0,0,0,0.5)`);
planks rest at `0 3px 8px rgba(0,0,0,0.4)` with a 3-point darker lower edge, lift 2 points on hover and sink 1 on
press. The sea meets the timber at a 3-point ink edge. On the table, depth is order, not shadow: cards, then tags,
then the attack and aim lines, then floats.

### Named Rules
**The Line Between Ends Rule.** The attack stroke (6 ink, 2.5 vermilion) and the aim line (5 ink, 2.5 ochre) run
over the cards from the acting card's edge to the target's near edge, where the attack's arrowhead sits; neither
crosses either end's face.

## Shapes

Planks are rectangles with a 3-point radius, a 2-point ink outline and a brass nail head 9 points in from each end.
Tags clip their two string-side corners at 5 points and carry a hole. Plates are 3-point rectangles; seals are
circles (cost 22 across, order 34). Empty slots are 5-point outlines in sea foam at 30%. Sheets take their painted
edge from the project's own sailcloth (grommets and hem) and parchment slip (burnt rim) over a flat reading surface.

## Components

### Planks
- **Primary:** vermilion plank, sea-foam stencil 17, padding 10 26 9, height 40; always last in its row (the right end of the notice).
- **Secondary:** bare timber, same lettering. **Small:** label size, height 30 (Leave game, Close, Top and Bottom).
- **Hover / Press / Focus:** lift 2 with a deeper drop, sink 1, a 3-point ochre ring 3 out on keyboard focus.
- **Disabled:** driftwood with sailcloth-shade lettering.

### The three signs (table and pick tray)
- **May act:** an ochre rope frame (ochre 3.5 between ink edges, 5 out from the card); in the hand the same frame is
  thinner (ochre 2, 3 out), so a row of cards that may all act reads as cards, not a fence; heavier under the pointer.
- **Legal target of the choice asked:** four sea-foam sight brackets with ink edges, 7 out; they close to 3 under
  the pointer. In the pick tray they are ink brackets on sailcloth.
- **Already picked:** a red tack at the top centre, a 3-point ink outline, and the card lifts 8.
- The card whose effect is asking wears a plain 2.5-point ink outline. Who attacks whom is the attack stroke.

### Card plates
Power over the printed power (top right, pitch plate, foam; ochre when raised above the printed value); cost seal
over the printed cost (top left); DON!! plate (ochre, ink) at the bottom right. In your hand, where cards overlap, the power sits under the cost
on the left edge. Plates stay upright and inside the card when it is rested.

### The notice
One sailcloth sheet, 495 x 157, left of your Leader in your back row, at every window size (scaled by fit). The question (headline,
balanced over at most two lines), then the hint (small, 78% ink) saying what a click does in the signs' own words,
with the planks at its right. A card's actions (Attack, Give 1 DON!!, an effect) are small planks here, before the
plank that backs out; a long effect label ends in an ellipsis and keeps its full words as its title. While the
opponent acts the notice says so.

### The reading column
One sailcloth sheet on the ship's timber, right of the table.
- **Turn board** (head, 112 tall): three tarred planks with nail heads. Top: the pennant (red with foam lettering for
  your turn, ochre with ink for the opponent's). Middle: "Turn N" (numeral) and the phase (label, ochre). Bottom: the
  phase rope, five knots (Refresh, Draw, DON!!, Main, End), the current one red.
- **Choice** (under the board, only when the choice has them): the card's text and the pick tray, faces 72 x 101
  with the same signs in ink.
- **Log** (the rest): turns as stencilled heads over a thin ink rule, lines in small; newest at the bottom. Over it,
  while they are wanted: the inspector (the face at the column's width, the name, a stencilled line of numbers,
  types, the full text, the trigger and a pitch plate of its state now), a trash (with Close), revealed cards.
- **Foot:** the seed and Leave game.

### The screens outside the duel
- **Nameboard:** a tarred board with four brass nails, 2-point ink edge: Back (a secondary plank) at its left end, the
  screen's name (Title), a note in small sea foam where a screen reports (Not saved, Saved as a draft), and the screen's
  planks at its right end, the one vermilion plank last. **A question a screen asks** (Delete? Leave without saving?
  Rename) takes the nameboard: the name gives way to the question in body sea foam, the answers sit at the right end,
  no first and yes last as the vermilion plank; Esc answers no.
- **Grid cell:** the face (112 x 157, 5-point radius, a soft drop, lifts 2 under the pointer, ochre focus ring) and
  its foot strip. Collection: the card number on a tarred tag (vermilion deep when banned). Builder: a 30-point minus
  plank, the in-deck tag (count in ochre, the copy limit in foam; vermilion deep when the engine names the card in a
  problem) and a plus plank that stops at the copy limit. Decks: the copies tag (LEADER for the Leader). The card read
  in the column wears a sailcloth ring inside an ink edge, drawn inside the face so nothing is clipped.
- **Deck row:** 78 tall: the Leader's thumbnail (50 x 70), the name (body), the Leader and colours (small, 78% ink),
  the verdict tag and the card count (label). The deck picked wears the duel's picked sign: a 3-point ink outline and
  the red tack on the thumbnail.
- **Verdict:** the engine's check_deck, never the client's. On the builder's manifest it is a stamp (112 x 41, turned
  6 degrees): LEGAL on the victory stamp in teal deep, DRAFT on the ink stamp; it presses in (scale 1.35 to 1 with a
  fade, 200 ms) when the verdict flips; under reduced motion it simply appears. Beside it the size ("50 of 50 cards"), under it the
  engine's problems numbered in vermilion deep, and the cards they name marked in the list and the grid. In a deck row
  it is a tag: LEGAL in ochre on pitch, DRAFT in ink inside an ink outline on sailcloth.
- **Filter row (head):** the words field, six colour seals (30 across, ink edge: off is sailcloth with a 5-point ring of
  the card colour, on is filled with it), category, cost, set and sort selects (small type), and the count tag
  ("Cards 534 of 2,969", 40 tall) at the right end.
- **Card view:** the duel inspector's reading on the column: the face at the column's width, the name, the stencilled
  line of numbers, types, the text, the trigger, then the set, rarity and copy limit; "On the banned list" in
  vermilion deep.
- **Manifest (deck builder column):** the name field; the Leader (72 x 101) with colours, Life, DON!! and Change
  Leader; the verdict; the cards in cost order (a pitch cost seal, the name, the count, minus and plus planks 26
  across); the cost curve at the foot (costs 0 to 10, pitch bars up to 48 tall, the count over each, the cost under an
  ink rule).
- **Front screen:** three door sheets: the faces each door leads to at 150 x 210 (Play: your Leader and the AI's
  tilted 4 degrees apart; Decks: the Leader saved last or an empty slot; Collection: three Characters fanned), the
  plank (Play is the vermilion one), one fact line in small 78% ink.
- **Game over:** a navy halftone wash over the table; the wanted poster (400 x 525) with the winner's Leader in its
  window and name band; a stamp across it (YOU WIN, YOU LOSE, DRAW); the detail line; Back to start, Quit, Rematch.

### Motion
Cards fly 220 to 300 ms (cubic in-out) between places; a card rests or stands in 160 ms; the attack stroke grows
from the attacker's edge by scaling its length (200 to 220 ms) and its head appears on the target's near edge; floats rise 28 and fade over
760 ms; the turn pennant crosses the Centre Line in 900 ms; hover lifts take 110 ms. Only position, rotation, scale and
alpha move on the canvas; a frame is drawn only when something changed; any click skips the motion in progress.

## Do's and Don'ts

### Do:
- **Do** place every zone on the grid and keep it at its size (cards 112 x 157, piles and DON!! 72 x 101).
- **Do** use the three signs exactly: ochre frame for may act, sea-foam brackets for legal target, red tack for picked.
- **Do** keep one vermilion plank, at the right end of the notice, and name in the hint what a click does.
- **Do** give every read thing a pale sheet and ink text, every count a pitch tag.
- **Do** keep text at 4.5:1 or better, measured, and stick to the six type sizes.
- **Do** build every screen outside the duel from the shell's boxes, and show the engine's verdict, never the client's.

### Don't:
- **Don't** draw a line across either end's face, or outline text to make it readable.
- **Don't** add glow, flare, ember, smoke or bokeh, or render wood, metal or paper with photographic gradients.
- **Don't** put a second vermilion plank on a screen, or use red for anything that is not paint or wax.
- **Don't** letterbox the window, open anything over a card, or let cards grow past fit 1.7 (190 wide).
- **Don't** put a small label above a heading (a kicker); fold it into the line under the name.
- **Don't** open a dialog over a screen: a question takes the nameboard, a card view or a pane takes the column.
