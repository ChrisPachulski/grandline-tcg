---
name: Grandline
description: A private One Piece Card Game client drawn as night water on a ship's chart, with brass fittings and frost-white type.
colors:
  ink: "#071725"
  gold: "#f3cc86"
  frost: "#eff4ed"
  muted: "#adc4d0"
  line: "#94bfce38"
  mint: "#69e5c9"
  warn: "#ff9392"
  control: "#102c40"
  control-hover: "#1e465c"
  control-edge: "#7595aa70"
  field: "#051e30ef"
  selected: "#234658"
  gold-top: "#ffde9b"
  gold-bottom: "#e8b564"
  gold-hover: "#ffe3a7"
  gold-ink: "#281908"
  gold-edge: "#ffe2ad"
  gold-lip: "#875727"
  panel: "#071d2de8"
  panel-edge: "#99c0c84d"
  mast: "#061623eb"
  mast-edge: "#b8c2c74a"
typography:
  display:
    fontFamily: "Georgia, serif"
    fontSize: "clamp(36px, 4.4vw, 70px)"
    fontWeight: 500
    lineHeight: 1.12
    letterSpacing: "-0.035em"
  title:
    fontFamily: "Georgia, serif"
    fontSize: "29px"
    fontWeight: 500
    lineHeight: 1.12
  heading:
    fontFamily: "Georgia, serif"
    fontSize: "19px"
    fontWeight: 600
  body:
    fontFamily: "system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
  setup:
    fontFamily: "system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.25
  button:
    fontFamily: "system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
  label:
    fontFamily: "system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 700
    letterSpacing: "0.13em"
  set-sail:
    fontFamily: "Georgia, serif"
    fontSize: "24px"
    fontWeight: 600
  code:
    fontFamily: "monospace"
    fontSize: "12px"
rounded:
  control: "7px"
  panel: "14px"
  card-face: "6%"
  seal: "50%"
spacing:
  control-padding: "11px 17px"
  panel-padding: "20px 16px"
  panel-gap: "22px"
  header: "74px"
  header-narrow: "58px"
  mast: "76px"
  page-width: "min(1320px, 92%)"
components:
  button:
    backgroundColor: "{colors.control}"
    textColor: "{colors.frost}"
    borderColor: "{colors.control-edge}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: "11px 17px"
  button-hover:
    backgroundColor: "{colors.control-hover}"
    borderColor: "#bbdce2"
  button-gold:
    backgroundColor: "linear-gradient({colors.gold-top}, {colors.gold-bottom})"
    textColor: "{colors.gold-ink}"
    borderColor: "{colors.gold-edge}"
    shadow: "0 3px 0 {colors.gold-lip}, 0 6px 18px #0004"
    rounded: "{rounded.control}"
  set-sail:
    backgroundColor: "linear-gradient({colors.gold-top}, {colors.gold-bottom})"
    textColor: "{colors.gold-ink}"
    typography: "{typography.set-sail}"
    padding: "14px 32px"
    rounded: "{rounded.control}"
  set-sail-disabled:
    backgroundColor: "{colors.control}"
    textColor: "{colors.muted}"
    borderColor: "{colors.control-edge}"
  selected:
    backgroundColor: "{colors.selected}"
    textColor: "{colors.gold}"
    borderColor: "{colors.gold}"
  panel:
    backgroundColor: "{colors.panel}"
    borderColor: "{colors.panel-edge}"
    shadow: "0 10px 25px #00142944"
    rounded: "{rounded.panel}"
  mast:
    backgroundColor: "{colors.mast}"
    borderColor: "{colors.mast-edge}"
    height: "76px"
  input:
    backgroundColor: "{colors.field}"
    textColor: "{colors.frost}"
    borderColor: "{colors.control-edge}"
    rounded: "{rounded.control}"
  focus-ring:
    outline: "3px solid #f9d08b"
    offset: "2px"
    halo: "0 0 0 5px #041625"
---

# Design System: Grandline

## The look

Night water. The animated ocean (`#ocean`, with `chart.svg` laid over it; without WebGL the chart sits on a plain
teal gradient) fills every screen; on it sit dark translucent panels with a thin cool edge, frost-white text, and
brass gold for what matters now: the heading, the selected thing and the one primary button. Mint means something is ready or legal. The
official card faces are the only bright pictures, so everything of ours stays dark and flat enough to sit behind
them. One thing of ours is bright: the moon over the match table and its road on the water. It says where the table lies, the
Leaders stand in it, and it is dimmed behind every word. The captain's environment changes the weather of that scene, never its parts (see
"Environments and playmats"). The main menu and the duel are the reference; match setup, opponent
search, Events, the draft and Voyage use the same tokens, panels and buttons.

During a match on the night sea the chart is not laid over the water. It is there without WebGL, on one flat tint of the environment.

## Tokens

All tokens live in `:root` of `browser/web/table.css`. No other file defines a colour set.

| Token | Value | Use |
|---|---|---|
| `--ink` | #071725 | page background behind the ocean |
| `--frost` | #eff4ed | text |
| `--muted` | #adc4d0 | secondary text, labels, placeholders |
| `--gold` | #f3cc86 | headings on panels, selection, brand, focus |
| `--mint` | #69e5c9 | ready, legal, "player waiting" |
| `--warn` | #ff9392 | Life, problems |
| `--line` | #94bfce38 | rules and dividers |
| `--control` / `--control-hover` / `--control-edge` | #102c40 / #1e465c / #7595aa70 | buttons and inputs |
| `--field` | #051e30ef | search and filter fields |
| `--selected` | #234658 | the chosen item of a set |
| `--gold-face` | linear-gradient(#ffde9b, #e8b564) | primary button face, with `--gold-ink` #281908, `--gold-edge` #ffe2ad, `--gold-hover` #ffe3a7, `--gold-shadow` 0 3px 0 #875727, 0 6px 18px #0004 |
| `--panel` / `--panel-edge` / `--panel-shadow` | #071d2de8 / #99c0c84d / 0 10px 25px #00142944 | panels |
| `--mast` / `--mast-edge` | #061623eb / #b8c2c74a | top bars and footers |
| `--radius` / `--panel-radius` | 7px / 14px | controls / panels |
| `--head` / `--body` / `--mono` | Georgia, serif / system-ui, sans-serif / monospace | type |

Text contrast is measured on the rendered screens, glyphs against the pixels around them: at least 4.5:1, 3:1 for
text 24px and larger. Against the panel colour, frost is 15.4:1, muted 9.5:1, gold 11.3:1 and mint 11.2:1; gold on
`--selected` is 6.6:1; gold ink on the gold face is 9.1:1 at its darkest.

## Type

Three stacks and nothing downloaded: `var(--head)` (Georgia) for headings, names and the primary set-sail button;
`var(--body)` (system-ui) for everything read or clicked; `var(--mono)` for codes and tags (deck legality tags,
friend and pairing codes, digests). Body is 15px/1.45; the setup screens read at 18px/1.25. Headings are Georgia
500 (h1 clamp(36px, 4.4vw, 70px) at the table and clamp(36px, 4vw, 60px) on pages, h2 29px) or 600 (h3 19px). Labels (`small`) are 11px, 700, capitals, 0.13em
tracking, muted or gold.

## Spacing and layout

Header 74px (58px at 800px and narrower); menu bar (`.mast`) 76px; page body min(1320px, 92%) wide. Controls pad
11px 17px; panels 12 to 46px inside, 20 to 22px apart. Setup screens are three rows (bar, stage, footer) that fit the
window without scrolling: format list, matchup and deck list side by side above 900px, the deck list as an overlay
below that. Breakpoints stay where the files put them: width steps from 1210 down to 410, short-landscape steps
from 775 down to 340 high. Windows taller than 982px let hand cards grow past 165px at the card's own proportions, up to 11%
of the window's width, with the move list beside the table or tucked away; a fuller hand makes them smaller, down to 165px,
before the strip scrolls. From 1700px wide the Life pips stay beside the heart
however long the row, and with the list tucked away given DON!! keeps off the copy number of the card before it. Below 1280px
the menu bar's brand shows only its helm, so every menu label keeps one line.

## The table

Table settings and Settings keep the choice of **Night sea** (the default), **3D arena** or **Flat** on the device.
All three use the same controls, card faces, actions and rules.

**Harbor and arenas.** The main menu gives the gold action to playing or continuing a match. Arenas and Training
stand beside each other below it. Six other destinations share the lower edge. The featured cards still open for inspection.
On the first visit a small harbor sits behind the menu. A chosen sea environment or an explicit Night sea or Flat preference
keeps the regular water on the menu.

The gallery opens onto twelve coastal scenes modeled in `islands.js` and drawn in `harborlight.js`. **Explore** turns the
camera around the model. The four play cameras keep each card's controls on the card. The table has a brass
edge, a compass and the captain's playmat. The brightest trim follows the active side. The wide layout shows only backs
for a hidden hand and the deck. The top of the public Trash can show its face. Narrow layouts give the space back to
the card rows and keep the counts. Reduced motion and Still water hold every scene still.

**Night sea.** The mat has no panel, rows or lines: the water behind the page is the table, seen from the rail. The moon stands behind the
rival's Leader and its road runs down through both Leaders to you. A row has the Leader in the middle, Characters outwards from there
and the Stage at the right end, on an arc: your wings lead, theirs stand back. Everything of the row is sized by the mat, so the same
picture serves with the list beside it and without. An empty place is a ring on the water. Life is a row of lanterns beside its
count, the deck and the Trash are small piles, and active DON!! are small cards; low windows and phones keep the numbers and drop the pictures.
The scene mirrors the face-up cards on the table, the cards in your own hand and the lanterns, all of them read off the page: a sleeve,
the rival's hand and face-down Life have no mirror, and no card has one before it is dealt. An attack turns the road to its colour. Before the first turn the moon stands
between the two captains with VS cut into it, then it goes to its place. The header's status line is not shown here, because the centre line and the dock say the same.

The scene follows the cards while they move and reads nothing of the page while they rest. When frames come late for a while it gets
cheaper by itself, for that visit: first the cards stop riding the swell, then the water is drawn coarser. The water behind a card that lies
still, and behind an upright phone's list, is not drawn at all.

**Flat.** The rows of slots on a tinted mat, the Leader at the left, on the water of the other screens. A captain's playmat covers the mat here.

### Environments and playmats

An **environment** is the weather of the night sea and the colour of the water on every other screen. All are free and all are the same scene:
the light over the rival's Leader, its road, the mirrors, the lanterns. They are drawn by one shader in `seas.js`, each from its own short list
of colours and lines, and saved by their place in `styles.sky` of `store.json`, so a new one goes at the end.

| Environment | What is its own |
|---|---|
| Tropical (the first, and what a new captain has) | a warm moon and the river of stars, two low islands, one with palms, and moonlight folded on the sand of a lagoon |
| Sunset | the sun low behind the Leader and cut by bars of cloud, a sky that burns down to the sides, wine and copper water |
| Moonlit | the night sea as it was first drawn |
| Storm | the moon behind a bank of cloud, a pale skyline under it, a higher steel sea with foam, and lightning far off about every nine seconds: one flash with one soft return, never a flicker |
| Northern lights | curtains of green and violet over a black sky, and all of them again in the water |
| Before dawn | no wind: the longest mirrors, a band of rose, a pale moon and the morning star |

- Night stays night: the faces are the brightest things, and every text keeps its contrast in every environment and over every playmat. A bright
  skyline gives way at the sides, where the players' numbers stand.
- With still water, motion off or reduced motion each is one picture, the same one each time. The storm's shows its lightning.
- One may cost no more for each frame than the night sea did before there was a choice.
- No sun with rays, and nothing that stands between the players and their cards.

A **playmat** on the night sea is light in the water under its owner's cards: a cloth as wide as the row, lying from a little behind its feet
towards the eye, seen through the waves. The sea keeps the rest. Each is drawn once, as light on black, in `seas.js`: Chart (rhumb lines from a
compass rose and the border of a sea chart, the quietest because everyone starts with it), Felt (green baize with a stitched edge), Teak (planks
with lit seams and brass), Tide pool (rings out of two shallows, bubbles), Brass (the graduated rings of an instrument) and Starboard (joined
constellations). On an upright phone the numbers and the hand leave only its upper end in view, and it is brighter there. In a match between two people each
player sees their own only, because the room does not send the other's choice.

## Buttons

- **Default:** control fill, control edge, frost text, 600 weight, 7px radius. Hover lightens the fill and edge;
  press sinks 1px.
- **Gold** (`.gold`, `.setSail`): the one primary action on a screen. Gold face, gold ink, a darker lip under it.
  On setup screens the label is Georgia 600 24px. Hover is a flat pale gold.
- **Disabled:** default buttons fade to 46%; a disabled set-sail turns into a plain control with muted text, so it
  never looks like a primary action and stays readable.
- **Focus:** a 3px #f9d08b ring 2px outside with a dark halo; inside the scrolling deck list it is drawn inward.

**Report** (`#rival`, a shield) stands after Concede in the match header, only on a host open to everyone. Its sheet has four reasons, one
box for never meeting again, and Send as its gold button, enabled once something is chosen. It has no text field.

**Play online**, the sheet for a visitor without a captain there, shows one form at a time: Sign in, or Create a captain once that is opened.

## Panels and selection

Panels (`.box`, `.quiet`, `.record`, the format list, the deck list, the draft list, Voyage bounties and
ranks) are `--panel` with `--panel-edge` and `--panel-radius`. The deck-list overlay on small screens is the same
colour without transparency. On the setup screens a selected item is `--selected` with a gold edge and gold text
(frost text in the deck list); in lists it also gets a 4 to 5px gold bar at its left. Hover is the control-hover fill
with a light edge; cards, links, menu doors, event choices, recent plays and the swap-crews button turn gold instead.
Tabs: the current one is gold with a gold underline, hover is frost with a faint underline. A player waiting is a mint
dot with "Player ready"; it never changes the item's fill or edge.

## Bot Match rivals

The rival picker uses three captain emblems. Each opponent can pilot the selected deck. The three stars follow the difficulty order from Rookie to Veteran to Captain. The early test climbs in smaller steps: Deckhand, chosen for a newcomer, never blocks or counters; Sailor and Mate, in Rookie's place, let fewer attacks through. Keep all levels selectable and separate the rival choice from the deck picker. The captain’s line appears on the opening hand and at the result when space permits. A victory can offer a higher challenge alongside the existing rematch.

## The picture on a reading face

The site shows the scans of the cards (GRANDLINE_CARDS names their folder; the owner's decision of 29 December 2026). A card without one, and a host without that folder, gets a face drawn to be read: cost, name and power in the head, the full text below, and between them one emblem that belongs to the card's name (browser/emblems.py). The same character always carries the same emblem, in cream on a field of the card's color; a small gold mark at both sides and the pattern of the field tell its cards apart. Nothing may cover the name, the power or the middle of the picture: the copy number lies in the picture's lower corner, the Rested stamp on the text. A wide crop shows the picture band alone.

## The crossing and its Berries

A rival counts only for a deck of the captain's own cards, and every other deck still plays. Say what a match brought in this order: Berries for the rival, a poster, the next rival, the recruit. One gold button at a time; while a recruit waits, it is that one. Prices stand on the button that spends them. A lost match pays too and leads to its review, never to a purchase.

## Tournament decks

Above the deck list of Set sail stand two buttons, **All decks** and **Tournament**, drawn like the tabs over them and a size smaller; on low
landscape screens they share the search's row. A tournament row has the event as its name, the Leader under it, then the placing and the event's
last day in monospace where other rows have their code: "1st · Dec 13, 2026 · Legal". A chosen one says the same under its Leader. In My decks the
badge on the picture is the placing and the day. No row names a player.

## Deck builder

The deck column keeps one height for its middle: the tabs List, Breakdown and Test hand swap what fills it, with the
50-card meter under them. Breakdown bars are muted, never gold or mint, because a curve is information and not a
choice; counts sit above the bars and costs below. Card types and counters are small control-coloured tiles, number
over label. Below 620px high in landscape the Leader shows as its picture beside the deck name, and the five test
cards share one row. Copy list, Paste list and Delete sit with Duplicate in the top bar and wrap to their own row on
narrow portrait screens. Pasting and a refused copy open a sheet over the whole builder, like card details: the
text box in monospace, then what was read ("Roronoa Zoro · 48 cards"), the lines left out with their number, words and reason in the
warning amber, and **Use this list** as the sheet's one gold button, enabled as soon as one card was read. A name that fits several
cards has its line repeated in frost with a list of those cards beside it, under it on narrow screens. Nothing is picked beforehand.

## Store, pack opening and binder

The Store is an ordinary page: the title with the purse at its right (the balance in Georgia gold on a panel), one line
saying how Berries are earned, then the tabs Packs, Starter decks and Table drawn like the captain tabs. While Pearls show
(payments on, or Pearls held or owed) the purse holds both balances, each after its mark (a gold ringed coin for Berries, a
solid frost pearl with a glint for Pearls: different in shape and in colour, from the existing tokens), and a Pearls tab
follows Table only while they can be bought. Every tab keeps one line; on a narrow screen the bar scrolls sideways inside
itself and keeps the chosen tab in view.

Packs open on a shop window, one panel holding one set large: its wrapper, its three rarest cards whole (a hover or tap
reads them up close), the code with the gold Collect until line where it applies, the set's name in Georgia, a mint
progress bar up to 320px wide and the buying controls. The controls are Open free pack on a line of its own when the
captain has one, then Buy 1, Buy 5 and Buy 10 together on one line at the same price each with the total on the button.
On phones in portrait the controls span the window. Up to 1100px wide the three cards normally sit under the controls.
On landscape screens at least 600px wide and at most 500px high, fan the three cards beside the wrapper and keep the
controls in a second column. Keep the tabs beside the balance, with the practice payment warning visible when applicable. The window's one main action is the page's one gold
button: the free pack if there is one, else Buy 1 while it is affordable; nothing else in the Store is gold. A button
the balance cannot pay is disabled, and one line under the controls says how many Berries short of one pack the captain
is and what a finished match pays. While Pearls show, each currency has its own line of Buy 1, 5 and 10, Berries first, led by
its mark over its name in small capitals in the mark's colour (on a phone the mark and name sit above the line); every
price button also carries its currency's name for screen readers, and a Pearls line says only how many are missing. The
three cards are a little smaller then (184px at most), so both lines fit beside them. Under the controls one small line with the poster icon gives the Wanted posters held and "3 of 6 packs to
the next posters". "What's in a pack" folds along the window's foot; opened, it is three small tables (slots, extra
copies, poster chances) with the rarities written out, and the poster counter in words. At 1280x800 the whole window and the top of the shelf show; on a phone the controls
show on the first screen. The window opens on the newest set, a set still being collected first.

Under it the shelf lists every set as one button: the wrapper, the name (two lines at most) and the count collected.
Pressing it puts that set in the window, marks it with the selected fill and a gold edge, keeps the focus and scrolls
the window into view when it is off screen. A wrapper is a brass foil with crimped ends around a square window of
illustration and the code on a dark band. The illustration is cropped from a card with no rules text where the set has
one, so no cost, power, name or text ever shows; otherwise a tighter crop keeps to the art.

Starter decks are products: the Leader large with three of the deck's rarest cards fanned behind it, the code, name,
colors and "You have N of 51", and the buy buttons. Pressing a deck opens a sheet with every card face and its count,
and the same buttons. Decks already owned come after the ones for sale, darker and with muted names. Table draws
sleeves at card proportions in a gold edge and playmats at 16:9 as they lie on the night sea, in the environment the captain has now, drawn by the
table's own shader; pressing one opens a sheet with it larger and its Buy or Wear.

Customize shows the same small table on every environment (with the playmat worn now) and every playmat (on the environment chosen now), two
in a row, three on low landscape screens, with the name under the picture. The chosen one has the selected fill, a gold edge and gold text. One line
says what a playmat is: "Light in the water under your cards. In Flat view it covers the table." Without WebGL the plain samples stand there.

The Store link in the menu bar and the main menu carries the balance on a small gold tag with dark digits and no
shadow; from 1440px down and on narrow phones it sits on the chest icon's corner, so the labels keep one line. Berries
always show with thousands separators.

Pack opening fills the window under the menu bar and never scrolls: one row with the pack name and set name, the count,
Show all and Done at one size (gold on Show all while a card is face down, then on Done), then the cards, six by two in landscape and three by four in portrait, as large as the height and the width left allow, each with its note right under it.
Several packs bought at once open one at a time: the count reads "Pack 2 of 5", Done becomes Next pack (Summary on the
last) with All packs beside it, and gold moves from Show all to Next pack. The summary lists every card of the purchase
with its tag in a grid that scrolls inside the window, under one line of new cards and Berries from extra copies, and
the gold Done. A reload comes back to the same pack.
Cards lie face down in the captain's sleeve and turn in 360ms; with reduced motion or motion off they are all face up.
New (mint) and +N Berries (gold) sit on dark tags under each card, never on its face; a pack bought with Pearls shows
+N Pearls. Posters found or earned are named on one gold line with the poster icon below the cards, never as a card,
once every card is face up: "Wanted poster found: Rare." or "Wanted posters found: 2 Common, Super Rare · For every 6
packs: Uncommon, Rare.", then "Use it" or "Use them from a card's close-up."

On a newly purchased set pack the wrapper tears along a shared seam and the sleeved backs fan out to fixed targets. A tap, key or resize skips the deal immediately. The reveal controls remain available throughout. Highlights appears once all cards are turned. Its gallery puts rare pulls first, shows each printing once and keeps the art, name and copy count together. The full multi-pack summary preserves the purchased order and all conversion tags.

The binder opens on a grid of set tiles: a cropped picture from the set, the code in Georgia over the set's name, the
gold Collect until line where it applies, a mint bar and the set reward ("Reward: 1,190 Berries"). A set page has All sets, the code, the progress, the reward (its
claim is the page's one gold button) and a link to the set's packs. Cards not owned are greyed and darkened; the
favorite star and the copy count sit in the label under the face. In the deck builder a collected card shows how many
are owned under its number, amber when the list needs more, and the check line opens with a gold link to the Store.
A card's close-up in the collection shows one line and one plain button, "Use a Rare poster", only while the captain
holds a poster of its rarity and fewer copies than a deck holds. A set's reward counts only cards gained on this Mac;
when every card of a set came with the captain, its tile and page say "No reward: these cards came with you".

While Pearls show, a starter deck (and its sheet) and a sleeve or playmat have two plain buttons, never gold,
each its mark, price and currency word: "300 Berries" and "500 Pearls". With Pearls hidden the one button reads "Buy ·
300" as it always has. A question about Pearls gives their money value ("for 100
Pearls, about $1.00"). A Pearl balance below 0 after a refund shows as one amber line under the Berries line, saying
what is owed and that Pearls cannot be spent until it is made good. The Pearls tab is one line, "100 Pearls cost about
$1.00", and a grid of bundles, each a panel with its amount in Georgia and its money price as the button: no badge,
bonus, countdown or crossed-out price.

With payments on, a price in money is a plain button with the chest icon, never gold: on each Pearl bundle, and beside
Buy on a starter deck or a style only if the catalog gives it a direct price. Test mode adds one dashed gold line, "Test payments", under the
Berries line, and an Orders tab lists each purchase as a panel with its date, name, price, a note and its state: mint
when delivered, gold while waiting, amber when held. The practice payment page and the page a provider returns to are
plain host pages in the same ink, Georgia and gold.

Sleeves, and playmats in the Flat view, are CSS gradients only, like the first three: Kraken (teal scales), Lantern (an amber glow) and
Mapmaker (a fine chart grid); Tide pool (two soft teal pools), Brass (faint brass rings and compass sectors) and
Starboard (a star field on night blue).

## Card states

On the board and in the hand, a copy number appears when the same name occurs twice, during inspection or focus, and
when the tucked list is open. The table setting **Always show card copy numbers** restores all tags. Accessible names and
move labels retain the numbers in either setting.

Legal: mint ring and glow, on a card with a move of its own: to be played, attack, activate, block, counter or be picked.
Being able to receive a DON!! is not one, since DON!! comes from the stack: such a card has no ring and an ordinary pointer,
its dialog still offers **+1 DON!!**, and pressing or dragging the stack marks every card that can take one. A guided game
rings the card its step names even then, with the ordinary pointer, and brings it into view where the hand is wider than the window.
Preview: 3px gold outline. Picked in the draft: 3px gold outline. Attacking: coral outline (#ff897c); defending: sky outline (#85dcff). Rested: turned 7 degrees, desaturated. Power and counts sit on
dark tags (#061522) with a thin grey edge.

The tags show what the engine reports now, not what is printed. Power is mint above the printed power, `--warn` below it
and frost when unchanged. A Character or Stage whose cost has changed gets a gold cost tag over its printed cost, with or
without given DON!!, so only one cost ever shows; an unchanged cost gets none. The +N DON!! tag hangs on the card's top
edge and the copy tag moves down below it; beside a cost tag it rises to sit clear above the card instead, and on short
landscape screens, where there is no room above, it stays on the art under the cost and copy tags. The battle arrow stops
short of it. Where cards are too small for a cost tag and a three-figure copy number side by side, both draw in their edges,
the number goes under the printed power and the DON!! tag rises above the card. Where "+10 DON!!" would meet the tag beside it,
the same words are set closer, and 8 to 9px small. Each keyword the card has now, granted ones included, is a mark
on the same dark tag above the power: shield (Blocker), double chevron (Rush, with a C for Rush: Character), crossed swords (Double Attack), flame
(Banish), struck-out shield (Unblockable). Any other keyword shows its first letters. On small cards the marks share one
tag. None of these covers the copy tag, the DON!! tag, the power or the Rested stamp.

A Life card turned face up is a small picture with a gold edge under the Life count, top card first, and its pip is gold.
It opens the close-up and the inspection dialog like any card. Face-down Life is only ever a pip.

## The table from the keyboard

`keys.js` presses what stands on the page and decides nothing itself. **1 to 9** make the first nine moves of the list while it is open, and of
an open card's dialog; each of those moves wears its number on a small outlined tag at its left, in muted monospace, drawn only where there
is a mouse. **Enter** or **Space** press the gold button, which therefore wears no number, and **E** ends the turn, both with the questions
above under **End your turn**. **Z** takes the last move back in a Bot Match. **M** opens and closes the list where it is tucked away. The **arrow keys** go along your cards and between their rows,
with the focus ring and the close-up; the first press goes to a card that has a move, and Enter opens the card. **Escape** closes what is
open, as everywhere, and then leaves the card.

- A button the keyboard went to keeps Enter and Space for itself. One the mouse pressed does not: Enter then means the gold button.
- A card that has the focus keeps it while other steps draw the table anew, so that Enter never means the gold button by surprise. A move of the
  player's own ends that.
- No key does anything in a field, in a dialog that has one, behind a question, with a modifier, while the table is busy or on another page, and
  a held key counts once. A replay has its own keys.
- **How to play** lists them under **Keys**, left out where there is no mouse.

## Choosing on the cards

A decision about cards can be answered on them; the side panel's list stays complete beside it. Every card on offer carries
one **Choose** control, wherever it is drawn: control fill, a mint edge because it is legal, 28px tall for a mouse. It sits
between the card's tags, as near the middle as they leave room for, and never on the copy, power, cost, DON!! or keyword
tags. A legal control never looks disabled: on a rested card it keeps its full colour and stays off the Rested stamp, which
moves up under the top tags when the card is too crowded for both. A lower label comes next, then a label on the card's top
edge. For a Life Trigger the control reads **Use**. By touch and on phone-sized
screens a 40px band of the card takes the tap while only the label is drawn. Anywhere else on the card opens it as before.

For a pick of several, Choose turns into **Chosen**: the selected fill, gold edge and gold text, with the 3px gold outline
round the card. Once there is no room for one more, the other controls go away until one is taken back. What belongs to no
single card sits at the right end of the centre line (on a row of its own on a portrait phone, in the dock while the move
list is tucked away): the count in gold
("1 of 2"), **Choose none** where the engine offers it, and **Confirm**, which is then the table's one gold button and is
enabled only for an answer the engine can take. The controls fade while cards are still moving.

### The tray

For a choice from a group the player just looked at, the tray shows the whole visible group in its original order.
Cards outside the options have a muted face and the words **Not eligible**. They can be read and have no Choose control.
Only faces the server has already shown this seat are eligible for this treatment.

Cards that are not on the board or in the hand (looked at from a deck, in a Trash, Life, DON!!, and every order or top or
bottom decision) are laid out large in the tray: an ink panel with the panel edge and radius over the two boards, with the
hand left in view. On phone-sized screens it takes the whole mat. It never covers the side panel. The heading and the rule
text stand above the faces, what to do next in gold after them. Faces are as large as fit at once, up to 260px wide or the
width of a hand card if that is more, and never smaller than a card in the hand or, in larger windows, than 166px; more than
that scroll inside the tray. Each has its control under it, full width, so nothing
of the face is covered, and the copy tag keeps off the printed power. A card the seat may not see is the captain's sleeve.
DON!! cards say Active, Rested or who they were given to, and the two ends of a Life pile say which is which.

An order puts a gold number on the top edge of each chosen card. Top or bottom gives each card two controls and shows the
result in two lanes under the faces, as small numbered pictures; 1 is always nearest the top. Both have Reset beside Confirm.
**Show table**, or Escape, puts the tray away and leaves **Show cards** on the centre line with the picks kept. The tray
opens once the table has settled and takes the focus once; Tab passes through it into the side panel.

## The move list tucked away

Table settings has **Move list**: "Beside the table" or "Tucked away", kept on the device with the motion setting. Until the player
chooses, the night sea has it tucked away and the flat view beside the table; a choice then holds in both. Tucked away counts only where the panel stands beside the mat
(from 801px wide, and landscape phones); an upright phone keeps the list under the hand. A guided game always shows the
whole panel, because its instructions live in it.

A finished match stays on the night sea: the result stands where the dock stood, the hand slides aside for it whole, the table keeps its rows, and **Battle log** is in the
header. In the flat view the result has the whole panel.

The mat then has the whole width and the cards grow into it. On the night sea a board card takes what the numbers at both ends leave,
up to 15.4% of the window's height (13.2% for the rival's). In the flat view it is as wide as its seventh of the row, up to 14.4%
of the window's height, or more on tall windows as long as 52px stay free above and below it. On a landscape phone it fills
its row but for 6px. Hand cards keep their height and are never cropped on a tall window. More DON!! under your Leader starts at the card's left edge, clear of the Trash count.

**The dock** stands at the right end of the hand's row, never over a card, the hand or the centre line: the phase in gold
Georgia with **Moves** and the count of legal moves at its right, the text of a decision, the count
first ("Choose 0–1 to pay the cost.") and then the rule text (cut with an ellipsis; the list has it whole), so the count is
never cut, the newest line of the battle log, and the answers at the foot. The gold button is the one the panel would
show. Yes and no, numbers and options stand there too, at most four (two on a landscape phone) and only while every label
fits; sentences get a row each. The count, Choose none and Confirm for cards stand in the dock instead of on the centre line.
On the shortest phones the log line gives way to the rule text, and both give way while the tray is put away, except that the
text of a pick of several takes the heading's place there, on two lines.

**Moves** opens the panel itself as a sheet over the right of the mat: the same list, buttons and order, and the battle log,
on opaque ink. Its close button or Escape puts it away and Moves has the focus again; so does an answer, so the cards are
seen moving. The computer's own steps leave it open. What it covers is out of Tab's reach. Escape closes it before the tray.

**Nothing is ever only in a closed list.** For each decision `tucked.mount()` takes every choice the engine offered and asks
whether it can be given by a button in the dock, by a control on the cards, in the tray or beside them, or from the dialog of
a card on the table or in a Trash (which is also what can be dragged). The Trash button and a face-up Life card wear the mint
ring of a legal card while a card there can be used. It never asks what kind of decision it is. If a single
choice fails that, the sheet opens by itself, and the player may still close it. A new kind of decision therefore needs no
work here to stay playable.

**Questions stand on the table** (the owner's decision of 29 December 2026: cards are clicked and dragged, no panel opens by
itself). An answer that no card can give is asked in a small panel right of the card that asks, clear of the DON!!, or left of
it when there is no room. A card asked for from the hand can be dragged onto your side or your Trash, and the card that asks can
be drawn to its target. Every card of yours can be picked up; one without a move goes back and says why. The battle log opens
from its own button in the dock; beside the table it is folded.

## Watching a match again

A finished solo match can be watched from its result and from Match history (`#watch`), on the table the player uses,
with the same motion, light and sound. The server replays the record and sends every step. The page puts one on the table
and works out no rule. A step taken forward plays as it was seen. Any other jump, back or by turn, is simply there.

The controls (`watch.js`, `.watch`) are one element that stands where the answers of a match stand: in the dock beside the hand, in
the side panel, under the hand on an upright phone, and on a panel under the opening hand. From top to bottom: **Replay** in gold
Georgia with the step ("41 / 94") and a close button; what the player chose or the newest line of the log; a slider; start of the
turn, back, play, forward, start of the next turn and **2×** at one height, play the widest; the list of turns. None of them is gold,
because nothing here is a step into something new. While the slider is dragged only the count and the turn follow. Left and Right step,
once for each press, and Space plays. The battle log ends where the step does. On landscape phones the turn list stands beside the tape, and under the opening
cards the slider goes.

**The computer's hand** is offered only once the match is over: **Show Rin's hand** lays small faces in the controls under "Rin's hand ·
hidden in the match". It never stands on the table, because the player never saw it there. No card in a replay is legal, marked or
pressable but to read it.

Match history has a plain **Watch** beside **Match details** for each match that can be watched; in the details it is the gold button, and
**Replay setup** is then a plain one. A match recorded before an update is offered the same way: the server plays it again and shows it only
where it ends exactly as it did. Where it comes out differently the page says "recorded with older rules" and nothing of the replay is shown; a
recording too old to say how it ended says so in the details and keeps Replay setup alone. A match between two people is not recorded, and its details say so. A match with moves taken back is recorded as it was finally played.

### Review and practice

**Review** and **Try here** sit in the header, outside the replay controls. The review opens a decision list grouped by
turn. Each entry points to the position before the action it names. The opening shows the hand size and turn order
before Life is dealt. **Life by turn** shows both players’ recorded Life
at the end of each turn. Selecting a turn picks the first decision the player could make there. A turn with no decision
stays visible and dim. **Ask Admiral** marks up to three turns. Each row pairs the original play and its estimated
chance with the proposed move and its estimate. Selecting a row seeks the recording and keeps the suggestion visible
at that decision in practice. The computer’s hand stays put away when returning from practice.

**Compare DON!!** keeps the recorded attacker and target in view while the player changes the amount attached.
Each amount names Veteran’s response. The numbers below show whether the attack resolved and what each side kept. **Practice turn 9** in
Match history uses this same path and a recorded tournament-deck match. An experiment can start with the selected
amount attached. The planned attack gets a button while the engine offers that exact attacker and target. Declaring
the attack is still the player’s decision.

For a captain with no finished matches, the example introduces its two Leaders and asks how many DON!! to give Zoro.
**Practice turn 9** is the gold action. Once a game is recorded the example shrinks to one row above the matches.
Filtered results from Records show only the matching games.

The practice table uses the same moves, card controls and effects as a Bot Match. Its header says **Practice** and offers
Undo, Restart, Compare and Replay. It has no concession, rank or reward controls. **Compare** shows the starting
position, the original reply up to the next player decision and the position reached in practice. Signed changes use
the original reply as the baseline. Returning to the replay
restores the frame the player was looking at, including a result or a computer turn.

**Hint** in Bot Match or practice opens a move guide. The selector uses the current legal answers. Facts about a move
come from the current board and card record. Only a suggestion from Admiral gets its name. Choosing another move while
the suggestion is arriving keeps that selection. A separate button plays the move.

The optional **Live coach** puts a compass on the suggested source, a dashed edge on a target and the reason beside
the hand. On an upright phone it shares the move list. In a search it travels with the tray. **Compare moves** distinguishes
current costs from possible results. Continuing to play dismisses any advice that was still being computed.

In **Training**, a challenge withholds advice until the player has chosen an answer. Show the comparison before
committing the move. In **Harbor Cup**, the header gives the round, the clock and the way back to the results.
Only a cup that allowed coaching at the start offers advice. Ordinary practice controls return for a finished round's replay.

The builder's **Draw odds** sheet shows the result and the list of exact card numbers side by side. On an upright phone
the two scroll separately. Comparisons affect only the sheet. Closing it returns to the same deck and test hand.

## Records

Records (`#records`, `records.js`) is the second view of Match history: the two are tabs drawn like the captain tabs, **Matches** and
**Records**, and the menu bar marks Match history for both. It is counted from the finished matches the captain has, and nothing is estimated.

One line says what is counted, then two lists, format and time. A row of figures follows, each a panel with its number first (system sans, 27px,
so that all numbers hang from one line), its label and what it is a share or an average of. Then tables, two beside each other above 1000px and
one under the other below: your Leaders, opposing Leaders, Leader against Leader, rival captains, kinds of match, turn order. A table is a panel
with a gold Georgia heading, small capitals over the columns, a thin line between rows, and **Played** first, so that a small sample shows.
Numbers end on one line in tabular figures. A column for draws is there only while a row has one. A Leader is a small face, the name and the card number
in monospace, because many Leaders share a name. There is no chart, no colour for good or bad, and no gold button.

- Leader against Leader lists pairs of at least three matches, as rows and not as a grid of columns, which a phone could not hold; one line counts the rest.
- A list longer than eight rows ends with **Show all N**.
- Every figure and row is a button. It opens Match history with only its matches, under a line with **‹ Records**, what they are in gold and
  **Show all matches**. The way back keeps the filters and puts the focus on the same row.
- What an old match did not write down is a row of its own ("Not recorded"), never a guess.
- A captain without a match gets the quiet panel with **Play solo**; a filter that fits nothing says which one and offers **Show all matches**.

## The course

The course (`#course`, `course.js`) is the first of two views of How to play, drawn as tabs like the captain tabs: **Course** and **Short texts**. The menu
bar marks How to play for both.

At the top stands the next step: its kind in small gold capitals, its name, "6 of 24 steps" with a mint bar, and the page's one gold button, which says what
it opens. Under it the whole way in four panels, one under the other: Read, Guided games, Rival captains, Ranked. A step is a control-coloured button with its
number in a ring; done, the ring and a check are mint; the next one has the selected fill, a gold edge and a gold name. The rivals are three beside each
other and a level to a row, on a phone too. Every step can be opened at any time and none is locked.

A step only opens the screen it is played on, with the choices made: the text, Set sail with the lesson or the rival and level, Ranked against the computer.
Nothing starts by itself. On Set sail the right panel lists the guided games while that format is chosen; where the panel is not shown, the foot
names the lesson and links to **All lessons**.

**On the main menu** the course is one line under the doors, text on the water without a box: "Course" in gold capitals, "Next: …" and a small cross that
takes it away for good. It is there for a captain who has begun the course or has finished fewer than three matches, and not while a match is
open, because Resume match is then the next thing. It ends with the course.

**A guided game** says "Step 3 of 14" in gold and then at most two sentences: what to do and why now. A number in them is one the player can see on the
table. The opponent is "the computer"; Kid or Luffy is always the card. An order is laid out as the step wants it and only Confirm is left. Where a
lesson has made its point it ends there, in the middle of its match: the centre line and the result read "Lesson complete" and one or two sentences sum it up,
then **Next** with the next lesson in gold, Play again and Watch the match. On low screens the helm gives way to them.

## Reporting a problem

**Report a problem** is a plain button at the foot of the table's settings and of Settings. The form has one text box, one line on
what else goes in, one line that nothing is sent anywhere, and the gold **Save report**. The answer names the file in monospace, with
**Show in Finder** on the Mac. Match history opens a report with **Open a report**: the words, the versions, the log folded away and
the gold **Watch the match**, which starts on the step the report is about.

## More DON!! for one card

A card that just got a DON!! wears two plain buttons under its power tag while the engine still offers it another: **+1 DON!!**
and, when at least two are left, **All**. They are control-coloured with the mint edge of a legal move, never gold, because
End your turn is the gold button here. Each gift flies as the first one did, the repeats at Quick speed, one reply at a time.
Anything else the player does takes the buttons away. On phone-sized screens your row makes room for them, so they stand on
no tag and no hand card.

## Card close-up

Pointing at any card drawn smaller than 300px (table, opening hand, trash, deck builder, collection, draft) opens
`#closeup` after 140ms: the whole card up to 520px tall, and beside it the name, numbers and rules text at 17px. It sits
on the side with the most room, stays inside the window and takes no clicks. A click, drag, scroll or key press puts it
away. On touch a tap opens the inspection dialog instead. Cards in hand lift 4px on hover and never grow, because the
strip they scroll in cuts off anything taller. Their copy tag (#157) sits on the art, off the printed name.

In your main phase the close-up and the inspection dialog of a card of yours that has no move of its own say why, in one gold
line under its numbers: "Rested, so it cannot attack.", "Played this turn, so it cannot attack yet." or "Costs 5 DON!!. You
have 3 active." Where the words would then be taller than the room beside the card, their column is wider. The server writes the line (`play.unable`) from what this seat sees. Where it is not sure, for example when
another card's effect may be the cause, there is no line. A full Character area never stops a card, so it is no reason.

## Motion

Buttons ease fill and edge in 150ms and sink 1px on press. Menu doors slide 5px on hover. Setup screens rise in
(360ms ease-out) and leader cards turn in (500ms); the search line runs a 2s loop. Duel moves are animated in
`motion.js` (roughly 330 to 610ms per step, 1.1s for the opening deal), halved by the Quick setting. The light a step throws
on the sea may outlast it, by up to 0.9s, because nobody waits for it: see "Light on the water". Motion off stops
the duel motion and the setup entrances; `prefers-reduced-motion` stops everything.

On the night sea the cards ride the swell, a few pixels each at its own pace; a card with a control under it (+1 DON!!) lies still, so the control does not drift under the pointer. Motion off, Still water and reduced motion all hold the
scene as one still picture, the same one each time, and the cards lie still.

Each turn opens with a gold Georgia banner on the centre line ("Your turn", "Rin’s turn", 1.1s, it never holds up play; a
long captain name takes smaller letters). The end of a match is announced once in the same place for 1.6s: "Victory" in
gold, "Defeat" and "Draw" in frost, with the result's own sound; then the line reads "Match complete", which is all there is with motion off or reduced. A banner never outlives its table:
it goes when the player leaves or a new match is drawn. On the night sea a banner is its words on a soft shade, without the strip, so that no card or number is covered; and the result's own heading waits until the banner has gone, so the result is said once at a time. A Life hit flashes the losing side's board in the Life colour and shakes it (your side harder), and each hit, block, K.O., counter, Life loss, draw, play, DON!! and turn start has its
own sound, cued by `motion.js` as its motion lands; with motion off, `sound.js` cues once per reply instead.

### Light on the water

Every action of a card lights the sea under the table (`effects.js`). The light is the ocean's own: the folds of refracted light
that `shallows()` works out for the water also fill each effect, so it needs no picture and no WebGL. It lies on one canvas
over the mat's surface and under everything on the mat. No card face, tag or number is ever covered, and the canvas is taken away
when the last effect ends.

One idea for each moment, so that several in a row can still be told apart:

| Moment | What the water does |
|---|---|
| A Character or Stage is played | the card's own outline runs out as a ring and rounds off |
| An Event or a Life Trigger is used | a tide runs from its card along its player's half |
| An attack | two lines of foam open behind the attacker; a wave breaks over the target and runs on the same way |
| An attack that fails | the wave is thrown back at the attacker, in the defender's colour |
| A block | a straight wall of water stands across the attack's way, and the blow runs back off it |
| A counter | rings close in on the card, and bubbles rise past it |
| A K.O. | a whirlpool opens where the card stood and closes over it |
| A Life card is lost | the ice around the Leader breaks into plates, and one crack runs to the Life count |
| An ability | a compass rose opens behind the card and swings to north |

- **Colour** is the acting card's: red, green, blue, purple, black (moonlight around ink) or yellow. A card of two colours has one
  on each side. A K.O. and a lost Life take the colour of the card that caused them. These six belong to cards alone and are no tokens.
- **Weight** follows the cost, from one small ring at cost 1 to three wide ones with a high spray at cost 8. A Leader's attack
  weighs as much as that. From about cost 5, and for a Leader's hit, the ocean behind the table ripples too.
- **The keyword that matters** is named on the card for 0.9s: Rush or Unblockable when it attacks, Blocker when it blocks,
  Double Attack and Banish when it hits a Leader. It is a word from the card's `keywords` as the server sent them, never one the
  page works out.
- An effect uses only cards the events name or the board shows. A card without a number has none.
- Sizes are measured in card widths, so a phone gets the same effects, smaller.
- Motion off and reduced motion draw none of it. Still water keeps the effects but not the ripple in the ocean.

**The face-off.** A new match opens with both Leaders and both captains' names for 1.5s (Quick: 0.75s), before the opening deal. Each
comes in on water of its colour, you from the left and the rival from the right (below and above on an upright phone). Where the
waters meet the helm turns once, with its own sound, and the cards leave for their portraits on the opening screen. Any click or
key ends it at once. It is shown once for each match, never on a reload or when a match is resumed, and not at all with motion off or
reduced. The guided games have it too: it shows a new player who the two Leaders are.

### Packs, results and rewards

On **Show all**, the remaining cards turn in order with a 28ms stagger. Super Rares catch a blue glint and Secret
Rares a gold one only after turning. Quick halves the timing. With motion off or reduced, show the faces immediately
and keep the static rarity edge. A victory turns the helm once. Rank promotions are labelled on the result.
Show the awarded amount after a successful bounty or set claim. A completed set keeps its completion label in the
binder even after the reward is claimed.

## Combat and public information

The centre line carries the turn number and active captain. In combat the two power totals stay visible while
long names shorten. The higher total is underlined on larger screens, with ties going to the attacker.
The attacker draws back before contact. A block intercepts the attack and a repelled attacker bounces farther.
A K.O. carries the visible character toward its own Trash. Public abilities open a compass rose behind the source and briefly show
its name. Life loss uses a sealed back, never a hidden card image. The effect and Life cues take no input.
Off and reduced motion keep the static turn and power information.

From the declaration to the end of the counter step an arrow runs from the attacker to its current target, and moves to
the Blocker when one steps in: coral for an attack on you, sky for yours. It draws itself in 320ms; with motion off or
reduced it is simply there. It passes behind the centre line's text and takes no input. Dragging an attacker draws the
same arrow to the pointer: it snaps to a legal target while the carried card fades, so the target stays readable.

While you defend, the centre line ends with what is left to do: "Need +2000" in `--warn` (the difference plus 1000,
because ties go to the attacker) or "Holding" in mint. The attacking player's line has no such tag.

In the counter step the list and a card's dialog put the counters for the card under attack first, with a mint edge. A counter
for any other card stays a legal button under them, but as an outline without a fill, in muted type, with "Does not help in
this battle" under its target. The engine names the card under attack; the page only compares the two. The log line names
the card that got the power: "You counter with Karoo (+1000) on Jinbe."

An Event, Life Trigger or Counter shows its face for 900ms on the half of the player who used it, right of centre, never
over the hand and never taking input: a mint edge for yours, gold for the rival's. Only a card the event names is shown.
Two cards used at once stand side by side; the pair moves in from the edge, and shrinks if it must, so both stay whole
with 8px to spare at the sides of the window.

On a portrait phone the moves are two columns of buttons. A row is as tall as its longest label, and an attack puts its
target on a line of its own under the attacker: a label never leaves its button and never loses a name or copy number.

In the main phase the list holds plays, activations and attacks first and the "+1 DON!!" rows last, because DON!! also comes from its
stack. A list with rows below its edge fades out over its last 44px. The small pictures of a choice wrap; none is cut off.

A decision says what it is for: the sixth Character asks "Your Character area is full. Choose 1 Character to trash", a count names what
it counts ("Give 2 DON!!", never "Number 2"), and a declined Life Trigger says that the card goes to the hand. These words are put
together in `table.js` from the decision's `purpose`; the labels the server sends are part of saved matches and stay as they are.

**End your turn** ends the turn at once, except when nothing was done in it and another move is on offer: then the page's own
question asks "End your turn? You have not made a move this turn." with Cancel and End turn. The server says when the turn is
untouched (`play.untouched`), so a reload changes nothing. An ability that can still be used is asked about too, by name ("You can still use
Nami’s ability."), once in a turn: after Cancel the next press ends it. DON!! or attackers left over never ask, and a guided game never does.

**Cards you have seen go into the rival's hand** stay beside its Hand count while they are certainly there: up to three small faces and
"2 seen" in mint, and the count opens the list with their rules text. Windows too small for the piles' pictures keep the words only. The
server decides what is certain (`play.seen_hand`): a copy played or discarded takes the name off, and a card that leaves that hand
face-down clears the list, because it may be any of them. A card shown from the hand itself and kept there is in the battle log only.

In the battle log a card carries its copy tag while a namesake is on the table, Leaders included, and an effect that changes power has
a line with the amount. Power from given DON!!, a Counter or an effect that runs out has none.

Every short label of an Activate says what the ability does under the card's name, in muted type and two lines at most,
without the tags printed before it. The card's dialog has the whole text.

## One name for the opponent

The opponent has one name on the table, the one beside their Life: the rival's in Bot Match, the friend's captain name, else
"Computer". The centre line, the turn banner, the battle log, the dock and the title of their Trash all use it. Two captains
with the same name, or a friend called "You", read "Opponent". The log is written by the server and the board by the page, so
`RIVALS` in `gui.py` and `rival_name` in `rooms.py` follow `rivals` in `play.js` and `playerName` in `table.js`.

## The table's header

In a solo match on the Flat table, the turn status stays centered while there is room. It moves toward the brand to
keep every button clear when **Hint** and **Take back** share a row. At 1150px and below, the table carries the turn
and the panel carries the question.

Beside the settings button sits the sound toggle: the same square, fill and edge, the note struck through while audio is
off. It turns the whole mix on and off without leaving the table; the four levels are in Settings. In a match against a
person the header ends with a plain button, never gold or red: **Concede** where a win is at stake, **End table** in a
friend's challenge. Both ask first. On small screens it shrinks to its white flag, like the other header buttons. A solo
match has **Concede** too, after New match, for as long as it is under way; meanwhile Decks and How to play shrink to their
icons up to 1500px wide, and New match up to 1250px, so the flat view's status between them and the brand keeps clear. It asks "Concede this match? Rin will win."
(or "The computer will win."), and it is the one header button that still answers while the computer is deciding. Its
result reads "Defeat" and "You conceded" with no reward line, because a solo match given up pays nothing. For a match of a run or a ranked one
the question ends with what it costs: "It counts as a loss for your run." or "for your rank."

### Take back

A Bot Match has **Take back** before New match: a plain button with an arrow that turns back, never gold, because it is a way out of a
slip and not the next step. The server says whether the match allows it and whether it can be pressed now; the page has no rule about it. It is
faded until the first answer and while the computer decides, it goes with the end of the match, and where it is not allowed it is not
there at all. With it in the header Decks and How to play are icons up to 1850px wide, New match and Take back up to 1439px, and an upright phone leaves Decks out.

The first one in a match asks, in the page's own question, and says what it costs: practice, without rewards. Later ones do not ask.
The earlier question is simply there, without motion, like a step back in a replay. The result has one muted line, "Practice · 2 moves
taken back · no rewards", no reward line and no rival star, and the match's line in Match history ends with the count.

## Shared addresses

Where the Mac shares its table (opponent search, friends, an invite code) each address is a row: which network it is
for, the address, which wraps rather than being cut, and a plain **Copy** button at its right. Copy says "Copied"; when
the clipboard refuses, the address is left selected and the notice says so.

The addresses of a private table carry its code (`/?code=ABC234#friends`). A friend who opens one lands on **Private code**
with the code filled in and focused, and **Join friend** is the gold button there. A plain `#friends` address opens on the
Friends tab.

## Events

The left panel lists the events like formats, Draft and Sealed, each with what it asks in one line ("6 packs · 40-card deck"), because
small windows hide the words around it. The one looked at last opens first; the window, the runs under way and the shelf are its own.

One set at a time stands in a window: up to three of its rarest cards, its code, its name in Georgia, what its packs
hold and the page's one gold button (Start draft or Start Sealed, Resume, Continue or Results). On a portrait phone the window shows one
card. Under it, **Your drafts** (or **Your Sealed runs**) lists the runs under way with their record, and only while there are any. Then the shelf
of **Sets**, newest first: equal tiles with a cropped picture, the code and the name. Pressing a tile puts that set in the
window and marks the tile with the selected fill and a gold edge. On the deck step of a draft the Leader list has a full
row on a portrait phone, so the number of cards after each name always shows.

**Sealed** opens its packs on the pack opening screen, without the notes about the collection, and its summary ends with **Build deck** in
gold. The run's page is the draft's deck step: every opened card with its copies in the deck under it, the deck's first and the others
darkened, and beside them the Leader, the breakdown, the record, the four captains and the level they play at. A captain not met yet is
the helm and a number; the next one has a gold edge. The gold button is **Build deck** until the deck is legal, then **Play captain N**.
The deck builder shows the opened cards and the set's Leaders alone, "2 opened" under a card, without what belongs to saved decks: the
deck list, the name, Duplicate, Paste list and Delete. It has **Build for me**, **Done** and the gold **Play captain N**, and no Save,
because every change is kept.

**A match of a run is settled once.** While it is open the gold button of the run's page is **Resume match**, in the place of Play next crew
and Play captain N. Any other start of a solo match, from Set sail too, asks instead of beginning: "Your Sealed match is still open. It counts for your
run, so finish it or concede it before you start another.", with **Resume match** in gold. Once the deck is ready the text under the Leader says
"A match stays open until it ends or you concede it." and, on a browser-only table, that the match counts as a loss if the server stops; when that
has happened the page says so once. A ranked match against the computer asks the same way, with "rank" for "run".

## Do and don't

- **Do** take every colour, radius, panel and button from the tokens in `table.css`.
- **Do** keep one gold button per screen and say in its label what it starts.
- **Do** measure contrast on the rendered screen and keep hover, selected, disabled, focus and waiting distinct.
- **Do** hang paired things from one line: the two seats, the set tiles on the Events shelf and a row of bounties share
  their tops and sizes whatever their text, and a copy count sits under a card face, never on its printed numbers.
- **Do** run `node browser/test_look.cjs` after a style change; it measures those pairs to half a pixel, and the night sea at eight
  sizes: nothing covered or cut, and every text on the water at its contrast. It measures the first three environments and
  `node browser/test_environments.cjs` the others.
- **Don't** add web fonts, painted textures, paper or wood surfaces, or anything under `/design/`.
- **Don't** use red for an action; red is Life, problems and attacks.
- **Don't** put light panels on the sea or text straight on bright water without a shadow.
