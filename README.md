<h1 align="center">
  <img src="app/src-tauri/icons/128x128@2x.png" width="152" alt="A straw hat with a red band"><br>
  Grandline
</h1>

<p align="center">
  <em>The sea is yours. So is the server.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/cards-3%2C004-c9962f?style=flat-square" alt="3,004 cards">
  <img src="https://img.shields.io/badge/macOS-app-0b3a4f?style=flat-square" alt="macOS app">
  <img src="https://img.shields.io/badge/python-3.11%2B-0b3a4f?style=flat-square" alt="Python 3.11 or newer">
</p>

Every card night stalls on the same four words: *can they do that?* Somebody reaches for the rulebook. Somebody else squints at a paragraph printed on two square inches of cardboard. The turn goes cold.

Grandline is a One Piece Card Game client for macOS, phones and the terminal, with the referee built in. Your Mac hosts the table. Nobody signs in to anything.

<p align="center">
  <img src="docs/images/play.webp" width="960" alt="Luffy is dragged onto the rival's Leader and hits, Nico Robin is dragged from the hand onto the sea, and Rin's attack is stopped with two counters">
</p>

<sub>An unofficial fan project, not made or endorsed by the owners of the One Piece Card Game. Its card pictures are not in this repository: without them the game draws a readable face for every card.</sub>

## What you get

- **A referee who read every card.** The rules engine works out the legal moves and the table offers you those, nothing else.
- **Cards you can read.** Point at one and it opens large, with its rules text beside it.
- **3,004 cards, written as data.** The engine reads what each card does from a file. Four of them are strange enough to need code of their own, and even those are never named in the rules.
- **Company, or none.** Play the AI, find a match on your Wi-Fi, or challenge someone from your friends list or with a code.
- **A crossing to sail.** In the Mac app, fifteen meetings with three rivals, each with its own deck and its own problem. Beat one with your own cards and a recruit joins your crew. Then there are weekly contracts, the Rivals' Cup and expeditions.
- **More than one match.** Build decks that are checked as you edit, draft a set against three bots, earn Berries by playing and open set packs, chase a daily bounty.
- **A game you can walk away from.** The Mac app saves captains, decks and open games on your Mac, and picks up where you left off.

## Quick start

You need Python 3.11 or newer. That is the whole list.

```sh
git clone https://github.com/ChrisPachulski/grandline-tcg.git
cd grandline-tcg
python3 browser/gui.py --port 8787
```

It answers with an address:

```
Grandline  http://127.0.0.1:8787/  (Ctrl+C to stop)
```

Open it, press **Set sail** and choose your crew.

| Rather have | Do this |
| --- | --- |
| The Mac app | Open Grandline.app. It brings its own service. [Build notes](app/README.md). |
| The strongest computer, **Admiral** | `tools/play_admiral.sh`. It needs Rust as well: it builds the Rust server (about a minute the first time) and opens the table with the level. The Mac app brings its own. |
| A friend on their phone | In the Mac app choose **Multiplayer**, a deck, then **Find match**. Open the address it shows on the phone. |
| No pictures at all | `python3 browser/play.py` |

<p align="center">
  <img src="docs/images/table.jpg" alt="The counter step on the night sea: Kid attacks Luffy, 5000 against 5000, and the two counters that hold stand beside the hand with their numbers">
</p>

| The crossing | The arenas |
| --- | --- |
| ![Fifteen meetings on the left, the next rival and this week's contracts on the right](docs/images/crossing.jpg) | ![Beacon Bay, the first of twelve arenas, with a striped lighthouse and two ships](docs/images/arenas.jpg) |
| **A recruit after a win** | **The deck builder** |
| ![Three cards are offered after a win, one is chosen and takes the place of the card that does least](docs/images/recruit.webp) | ![A deck of 47 cards: the engine says that it needs exactly 50](docs/images/builder.jpg) |

## How it works

Four ways in, one set of rules. Every client asks the same engine what is legal, and the engine never sends a player a card they should not see.

```mermaid
%%{init: {"flowchart": {"defaultRenderer": "elk"}} }%%
graph TD
  window["Grandline.app window"] --> desktop["browser/desktop.py"]
  phone["Phone on your Wi-Fi"] -->|"the address Multiplayer shows"| desktop
  page["Any browser on this Mac"] --> gui["browser/gui.py"]
  shell["Terminal"] --> play["browser/play.py"]
  desktop --> serve{{"engine/serve.py"}}
  desktop & gui -->|"the level Admiral: its moves only"| rust{{"engine-rs: the Rust server"}}
  gui -->|"one JSON line in, one out"| serve
  play --> serve
  desktop -->|"captains, decks, open games"| saves[("host/grandline.sqlite3")]
  serve --> rules["engine2: rules, legal moves, AI"]
  effects[("Card effects, as data")] --> rules
  effects --> rust
  classDef way fill:#2a4858,stroke:#00f0ff,color:#e0e0e0
  classDef service fill:#3a3a1a,stroke:#ffcc00,color:#e0e0e0
  classDef store fill:#1a1a2a,stroke:#8888cc,color:#c0c0c0
  classDef engine fill:#1a3a2a,stroke:#00ff88,color:#e0e0e0
  class window,phone,page,shell way
  class desktop,gui,play service
  class saves,effects store
  class serve,rules,rust engine
```

## At the table

<p align="center">
  <img src="docs/images/ask.webp" width="960" alt="Jack is dragged onto the sea, his question appears beside him, a card is dragged from the hand to pay for it and one DON!! is added">
</p>

What a card asks stands on the table beside that card. A card it asks for can be dragged there. Every card of yours can be picked up; one that has no move goes back and says why. The clock button beside **Moves** opens the battle log.

Keep or redraw the opening hand. Point at a card to read it, or select it to enlarge it; on your turn it also says why a card of yours cannot act, for example because it was played this turn. **Moves** opens the list of your legal moves, and the sliders icon can keep that list beside the table. **End your turn** asks first when you have done nothing that turn and could, and once when an ability of yours can still be used. Cards you saw go into your opponent's hand stay listed beside its Hand count for as long as they are certainly there; select the count to read them. When a choice has too many combinations to list, **Choose a different set** or **Choose a different order** lets you build your own. On phones, rotate sideways for a move panel beside the board or use the controls under the hand in portrait.

| Gesture | Result |
| --- | --- |
| Drag a playable hand card onto your field | Play it and pay its cost. |
| Drag the gold DON!! stack to your Leader or Character | Attach one DON!!. You can also tap the stack and then the recipient. |
| Drag an attacker onto a highlighted enemy | Attack. Alternatively select the attacker, choose **Choose attack target**, then pick the enemy. |
| Drag a blocker to the attacker or a counter to a defender | Respond to an attack. The attacker wins ties. Only a counter on the card under attack changes this battle: those stand first in the list, and the others say that they do not help. |
| Release outside the highlighted area or press Escape | Cancel a drag. |

Use the sliders icon to change card animation speed, pause the water or choose **Night sea**, **3D arena** or **Flat**. **Off** also takes away the light that cards throw on the water when they act, and the meeting of the two Leaders before a new match. The device's reduced motion setting takes priority. When 3D is unavailable, the regular table still works.

### Arenas

Choose **Arenas** on the main menu. Pick a port and a view. **Explore** lets you turn the scene by dragging, zoom with the wheel or pinch, and switch between the ship and an empty table. The arrow keys turn, **+** and **−** zoom, **Home** resets and **Escape** returns to the gallery.

Choose **Set sail** for match setup, or select one of twelve positions and choose **Practice** to go straight to a decision. On the table, use the camera button or the sliders to choose **Harbor**, **Overhead**, **Ringside** or **Wide**. Wide shows more of both shores and keeps your hand at its usual size. The view stays on this device.

**New match** controls both decks, turn order, AI strength and the optional seed. A browser-only server holds one shared solo game alongside its private multiplayer rooms. The Mac app keeps one for each captain. Reload to resume. Starting another match replaces the solo game, unless it counts: a Draft, Sealed or ranked match stays the open one until it ends or you concede it, whatever way you leave the table, and **New match** leads back to it. **Concede** in the table's header gives up a solo match at any moment, also while the computer is thinking: it ends as a loss, stays in Match history and pays nothing: no XP, Berries or pack, and no progress toward bounties or achievements. The browser-only server keeps no save after shutdown; a Draft or Sealed match that was open then counts as a loss of the run, which the run's page says beforehand.

**Take back** in the header (key **Z**) puts you before the last question you answered in a Bot Match, against Classic AI or a rival at any level, and again before the one before that, as far as your opening hand. The computer's moves up to there stay as they were; after it the computer thinks again. You see nothing you had not seen, but you can act on what you have seen since, so the first one asks and makes the match practice: it pays no XP, Berries or pack, earns no rival star and counts toward no bounty or achievement. The result and Match history say how many moves were taken back, and the recording shows the line that was finally played. It waits while the computer decides, ends with the match, and does not exist in ranked matches, Draft, Sealed, the guided games or a match between two people.

### Practice a decision

1. Open **Match history → Practice turn 9** for a sample, or **Watch → Review** on a finished solo match. Pick a turn on **Life by turn** for your first decision that turn. The list includes your responses on your opponent’s turn.
2. For an attack, choose **Compare DON!!**. The example opens here. Try adding 0, 3 and 5. Each number shows how Veteran responded to the same attack. Other opponents can play differently.
3. Choose **Practice here**, or start with the extra DON!! already attached. Press the attack with the two card names, drag the attacker to the target or make a different move. **Undo** or **Z** goes back one of your moves. **Restart** restores the decision you picked.
4. **Compare** puts your new position beside the original reply. The signed numbers show the difference from the recording. **Replay** returns to the exact step you were watching.

Practice hides the opponent’s hand, uses its own table and leaves the original match, any open game, rank and rewards alone. Leave practice and its moves disappear. You can always start again from a kept recording. Guided games and multiplayer matches have no practice mode.

**Hint** (the compass in a narrow window) lets you compare legal moves in Bot Match or replay practice. The card number and text come from the actual card. Where Admiral is available, it suggests one of the listed moves. Reading a suggestion never plays it. Use the gold button to make the selected move.

**Ask Admiral** in Review looks for up to three decisions to revisit in a game played to its conclusion. The percentages are the local model’s estimates using information available at that decision. You can still review and practice without Admiral, including after conceding.

A card search shows the group you looked at, with ineligible cards dimmed. You can inspect those cards. Only legal picks have a **Choose** button. To keep all copy numbers visible, open the table settings and select **Always show card copy numbers**.

### Live coach and training

- Check **Live coach** in Arenas or in table settings for Bot Match and practice. Select the recommendation to compare moves. Choose a different move from the list to ask about it. The gold button plays your selection.
- With Admiral available, the coach compares moves on the same 40 possible deals. It simulates both sides for up to two turns, then estimates the chance of winning. A close call means the difference is small or uncertain. A suggested follow-up can change after the opponent responds.
- Choose **Training → Start challenge** to make up your own mind first. Select a card or **Choose move**, check the answer and choose **Play my move** to play on. The first answer of the day sets when the position comes up again.
- Choose **Match history → Watch → Review → Save as drill** to practice a decision from your own solo match. After a review you can save all of Admiral’s marked turns at once. The training list on this device needs the original recording. To remove a drill, revisit that decision and choose **Saved to training**.

### Prepare for an event

Choose a **Practice deck** and **Event date** in Training. The **Practice schedule** uses the last 20 counted games with your Leader. When possible, it keeps the opponent you lost to most and rotates the other tournament lists. Those lists come from the local tournament shelf. The schedule gives priority to useful rematches and does not measure current online popularity.

Start with coached cups. Two and three days before the event, practice with a 25-minute clock and coaching off. The day before the event, review two decisions. On event day, warm up with one. **Set up** carries the selected deck, opponents and settings to the cup. You can change them before you start. A cup already under way keeps its original settings.

### Harbor Cup

Open **Arenas → Harbor Cup** for three fresh practice matches. Pick a deck, three different tournament lists and a computer level. A win earns three points and a draw earns one. You can allow coaching before the first deal. Each round is played without take-backs. The cup has its own table and pays no rewards.

Choose untimed rounds or 10, 25 or 35 minutes per round. The host starts the clock when the round is dealt. It runs during both players’ turns, even while you are away. Running out of time costs the round. The clock stops between rounds.

**Cup** returns to the standings. **Review** opens a completed round and lets you try a different move. Keep the tab and server open to resume. Cup records are temporary. They go away when you clear the cup, the host restarts or the practice session expires.

### Draw odds

Open a deck and choose **Breakdown** or **Test hand**, then **Draw odds**. Choose one card number or a group. Ask for at least one, at least two in total, or one of each number. The calculation uses the exact list on screen. It assumes a random shuffle without searches or other effects. **With one redraw** assumes you keep a hit and shuffle all five back on a miss. Comparing copy counts leaves the list unchanged.

## The captain's manual

Everything else the game does, folded so you can find it. Open what you need.

<details>
<summary><strong>macOS app</strong> · where your captains live, backups and sharing</summary>

### macOS app

The app keeps captains, collections, decks, history, ranks and drafts in one
database on the Mac (`~/Library/Application Support/dev.grandline.client/host/`),
so a port change keeps the Mac window's captain: the key of the first captain
linked from the window is kept in `host/window.key` (mode 0600). On first use,
each browser of the app sends its existing library there once and keeps its own
copy unchanged. A damaged saved part pauses that until you choose to go on
without it in Captain sync. At startup the app makes one copy a day in
`host/backups/` when something changed and keeps the newest 14 of its own copies.
An open game that no longer replays after an update is dropped, and the record of
all open games at that moment is kept in `host/unfinished-<time>.json`; the other
open games go on, and captains, friends and results stay. A run whose match was
dropped this way goes on without a result for it.
Settings → Maintenance lists the captains with **Reconnect a device**, which shows
a one-use, two-minute code to type in Captain sync on the phone. The Wi-Fi
share link uses the Mac's `.local` name, with the number address as a fallback;
a phone linked through the number can choose **Use the permanent address**. If a captain from before this version appears
missing, preserve both profiles: the [offline WebKit recovery guide](docs/WEBKIT_RECOVERY.md)
explains how to compare and stage a complete historical profile on a disposable copy.

Grandline.app 0.4.1 opens the ocean menu inside the Mac window. The bundle contains the web UI, local service and rules engine. The normal build uses your existing Python 3.11+ interpreter. The private portable build, made for one Mac architecture (arm64 or x86_64), includes a relocatable runtime. Both accept your existing local art folder. No terminal or separately started web server is needed.

Choose **Multiplayer**, a deck, then **Find match**. On a trusted Wi-Fi network the desktop search opens a guest listener and displays the address for a second device. Open that link on the phone, choose a deck and press **Find match**. Only private friend invitations use codes. Sharing stops when the app quits. The app uses its own local storage, separate from external browsers. See the [Mac build and launch notes](app/README.md).

</details>

<details>
<summary><strong>Standalone browser</strong> · the same table without the app</summary>

### Standalone browser

Play solo or invite a friend to a private browser table. The terminal client supports solo play. The Python engine and card data run locally using the standard library. Run from the repository root with Python 3.11 or newer.

```sh
python3 browser/gui.py --port 8787
```

Open [the main menu](http://127.0.0.1:8787/). If the port is busy, use `python3 browser/gui.py --port 0` and open the address printed by the server.

This is the same client the [Mac app](app/README.md) opens, and it uses the same rules process. The full local art library goes in `assets/cards/` with small images in `assets/cards/thumbs/`. Card faces and thumbnails can substitute for each other. If both are missing the client renders an original seascape with the card number, name and stats. Maintenance distinguishes scans from illustrations. Select the card to read its effects. Private scans stay local.

</details>

<details>
<summary><strong>Main menu</strong> · finding your way, resuming and replaying</summary>

### Main menu

The app opens on the main menu. **Set sail** (**New match** while a game is open) opens match setup. **My decks** lists starter decks, drafts and playable decks. Browse **Card collection** to inspect, favorite or start a deck from any eligible card. **Store** sells packs, starter decks, sleeves and playmats for Berries earned by playing. **Settings** controls motion, water and new match defaults. **How to play** has the course, seven short illustrated texts and the list of keys.

**The course** (How to play → Course) leads from the first text to real matches, one step after another: the seven texts, seven guided games, the three rival captains at Rookie, Veteran and Captain, and a ranked match. A check marks what is done, and each step opens its own screen with the choices made. A guided game marks one move at a time and says why. The first is a whole match; the six after it are short, and most begin in the middle of one: what DON!! is for, how to defend, when a hit on your Life helps, cards that ask a question, who can be attacked, and planning the last hits over two turns. They pay nothing, count in nothing and can be played again. The main menu of a new captain names the next step in one line until the course is done or you take the line away; the Course page brings it back. What is done is kept with the captain, in the browser or on the Mac.

**Bot Match → Choose rival** pairs a captain with whichever opponent deck you select. Rin races for Leader damage, Mako tries to remove rested Characters and Nori protects Life and keeps Blockers ready. You can also play Classic AI. The guided lesson and human matchmaking have their own opponents.

Earn one star per rival per difficulty. Rookie considers the immediate move. Veteran plans combinations and attaches enough DON!! to meet a target’s power. Captain searches more lines and considers extra DON!! against possible counters. Winning offers the next uncleared challenge alongside a rematch. You can pick any level from the start. Stars come from completed Bot Match wins in which no move was taken back, without altering the XP, currency or ranked reward rules.

Select the helm in a match to return to the menu. **Resume match** requests the server’s current table. In the primary desktop window a solo match is saved after each accepted decision. The rules engine replays the seed and decisions on demand after a restart. It verifies the board and legal choices before resuming. Unreadable saves are kept beside the original path. Standalone browser sessions and live multiplayer require the original server. **Match history** stores the most recent 100 completed results locally. **Replay setup** reuses the decks and seed, not the move sequence. It appears for solo results kept in the browser.

**Match history → Records** shows how you are doing: won, lost and drawn, your longest winning run, the average turns of a win and of a loss, and tables by your Leader, by opposing Leader, for each pair of Leaders with at least three matches, by rival captain and level, by kind of match, and going first against going second. Every line says how many matches it rests on. A conceded match is a loss for the side that gave up and is also counted apart. Lessons and practice matches with a move taken back are left out. Choose a format, or the last 30 days or 20 matches (the last 20 of the chosen format). Select any figure or row to open its matches in Match history, and from there watch a recorded one. Lessons count in nothing. A captain kept on the Mac has every result counted, also those older than the 100 that Match history lists; one kept in a browser has the newest 100. Matches from before this page did not always write down who went first, or the level of Classic AI: those are shown as not recorded.

**Watch the match**, on the result of a solo match and in Match history (**Watch**), plays a finished match again on your table, step by step: forward, back, to the start of each turn, by a slider or the list of turns, and by itself at normal or double speed. The battle log follows. You see what you saw then; **Show Rin's hand** (or the computer's) also lays out the cards the match kept from you, since it is over. Drafts and ranked matches against the computer are recorded too. Matches between two people are not.

A recording is the match's settings and the decisions in order, about 1 KB. The Mac keeps the newest 100 for each captain in its database; a captain kept in a browser has them in that browser. The rules engine plays the decisions again and must end where the match did. A recording survives an update of the app, the cards or the season: it also holds a digest of how the match ended (the position, the result, the computer's hand and every event of the battle log), and one from another version is shown when it still comes out exactly so. If a rule or a card in it plays differently now, it is refused with "recorded with older rules", and so is a recording from another version made before recordings held that digest. Matches from before recordings existed have none.

**Report a problem**, in the table's settings (the sliders) and in **Settings**, asks what went wrong and saves one file. The Mac app writes it to `~/Library/Application Support/dev.grandline.client/reports/` and can show it in Finder; a browser downloads it. It holds your words, the versions of the app and the card data, the window's size and settings, the battle log, the table as you saw it, and a solo match up to that point, so the exact position can be played again. It holds no captain, no names and nothing of other matches. Nothing is sent: you choose who gets the file. Two things stay out: a match between two people, which would show the other hand, and in a browser a solo match that is still going on, because its record holds the shuffle. **Match history → Open a report** reads such a file and replays its match. It need not come from the same version of Grandline, as long as the match still comes out the same.

</details>

<details>
<summary><strong>Captain and collection</strong> · levels, Berries, the Store, the binder and dressing the table</summary>

### Captain and collection

Select the portrait to choose a name and avatar. In the Mac app your captain is kept on the Mac and follows every linked device. A browser-only server (`gui.py`) keeps one local captain for its address. Every 250 XP raises your level. A completed match grants 100 XP, with 50 extra XP for a win. In the Mac app it also pays 100 Berries, 150 for a win; with a browser-only server it grants a pack instead. A solo match you concede, or one in which you took a move back, grants none of this. With a browser-only server the page keeps XP, packs and progress itself and applies these rules itself: the server tells it that such a match earned nothing, but holds no record that could enforce it. Returning to a completed result does not grant another reward. On first use, previous results in this browser count toward progress.

Both starter decks are included in your inventory. In the Mac app, **Store** (in the top bar and the main menu, beside your balance) sells for Berries, which are earned by playing. All prices and odds are in `browser/web/store.json`.

- **Packs:** a 100-Berry pack for every set with enough cards, newest first, plus one Promo pack for cards no set pack or starter deck holds. A pack has 12 different cards: six Common, three Uncommon, one Leader or Common (half each), one Rare, and one Rare, Super Rare or Secret Rare (70, 25 and 5 percent). Rare and higher slots favour cards you lack, and a set without a rarity uses the next lower one. A copy beyond what a deck can hold (four, one for a Leader) turns into Berries as it is opened: C 2, UC 4, R, L and P 8, SR 25, SEC 80. Each pack saved before the store opens one pack of any set for free.
- **Starter decks:** each one whole, once, for 300 Berries. A deck whose cards you already own shows as owned.
- **Table:** three more sleeves and three more playmats at 300 each, the playmats shown on the night table in your environment. The first three of each stay free.
- **Wanted posters:** single cards are not sold. A set pack (free ones too) may hold a poster beside its 12 cards: Common 1 in 3, Uncommon 1 in 5, Rare 1 in 15, Super Rare 1 in 30, Secret Rare 1 in 60. Every six set packs you open also give an Uncommon and a Rare poster, a Super Rare instead of the Rare every fifth time. Promo packs and starter decks bring none. Open a card's close-up in **Card collection** and choose **Use a … poster** to turn one into a copy of that card; Leaders and promo cards take a Rare poster, and a card you hold as many copies of as a deck can use is refused. Posters are never sold.

A bought pack lies face down: turn cards one at a time with a tap, click or Enter, or choose **Show all**. New cards are marked and extra copies show the Berries they paid. With reduced motion every card shows at once, and a reload keeps the pack on screen; **Your last pack** in the Store opens it again.

After the last card turns over, **Highlights** displays the pulls by rarity at full size. Swipe, use the arrow buttons or press the left and right arrow keys to browse. **View last pull** opens those card numbers in the binder. Browsing a pack again never buys it a second time.

**Card collection** opens on every set with your progress. **Closest first** puts available rewards first, followed by sets in progress with the fewest gaps. Open a set and choose its missing count to see what to look for. The link to that set in the Store only selects the pack, leaving purchase confirmation to you. A set's page dims the cards you lack and, once you hold one of each, pays 10 Berries per card in the set, once. Search and the filters still reach every card; choose **Owned** or **Missing** to track copies.

Every card in the 64 sets listed in `browser/web/store.json` is playable by everyone. A set that arrives later with a roster update is collected on that Mac: a constructed deck may hold only the copies you own until a year after the host first had the set, then it opens to everyone. The deck builder shows owned counts on those cards and links to the Store, and such a deck saves as a draft. The host checks every door a deck goes through; Draft, the guided game and the computer's deck never check ownership.

With a browser-only server (`gui.py`) there is no store and nothing is collected. **Store** there holds the welcome pack, then three color pairs of free five-card packs that favour missing cards.

Pearls are the second currency: bought with money, never earned, and only once payments are on. They buy what Berries buy (a pack 100, a starter deck 500, a sleeve or playmat 200), and a pack bought with Pearls pays extra copies in Pearls. With payments off and no Pearls held, Pearls appear nowhere. A refunded or lost-dispute Pearl purchase takes back every Pearl it gave, leaving the balance below 0 if they were spent; until that is made good only Pearls stop.

Payments are off unless the person at the host turns them on with `python3 -B browser/host.py payments --state <state> --mode test` (`--provider practice`, the default, or `stripe` with a test key) or `--mode live`. The Mac app's state folder is `~/Library/Application Support/dev.grandline.client/host`. With payments on, the Store gains a **Pearls** tab selling Pearl bundles for money (500 for $4.99 up to 5,000 for $49.99, placeholder prices), every product shows a Pearls price beside its Berries one, the Store gains an **Orders** tab with every purchase and its state, and test mode says so on the page. The payment page opens in the Mac's browser from the Mac window and in the same tab on a phone; the host delivers once the provider reports the payment, even if the page was closed. Money buys only Pearls; packs are never sold for money directly. `docs/STORE.md` describes both currencies, posters, the orders, the ledger, the practice desk and Stripe.

**Customize** changes the environment, playmat and sleeves, each shown as it looks on the night table. The six environments are free: **Tropical** (a warm night over a lagoon, with palms on the skyline), **Sunset**, **Moonlit**, **Storm** (lightning far off), **Northern lights** and **Before dawn**. Each changes the sky and the sea of the night table and the colour of the water everywhere else. Your playmat lies as light in the water under your cards, or covers the table in the Flat view. Against another person each of you sees your own. Select **Settings → Audio** to enable the original soundtrack and surf, adjust master, music, ambience and effects levels, or preview cues. Audio is off initially. The music note on the home screen toggles the mix.

</details>

<details>
<summary><strong>Multiplayer</strong> · queues, friends, private codes and your Wi-Fi</summary>

### Multiplayer

Use separate browsers or profiles for independent collections. Everyone must connect to the same Grandline server. Two independent desktop windows hosting their own servers do not share a queue. On a second Mac open the address shown by the first Mac.

Green markers on Play and Ranked show where a human is waiting. Standard and Extra each have an unranked and a ranked queue. Friendly Battle opens the unranked Extra queue. The first two players to press **Find match** with valid decks in the same queue automatically start a best-of-one game. The server validates each deck and the game decides who gets first choice. Discovery exposes only queue availability. **Cancel** leaves a search. A disconnected search expires after 15 seconds without a heartbeat. Reload the same tab to resume. In a match found this way, a rival who stays disconnected for two minutes while you wait loses it, and so does a player who leaves one decision open for three, or whose own decisions add up to thirty minutes in the match; the last minute is counted down. Tables between friends have no clock. On a host open to everyone (`--public`, see `docs/RELEASE.md`) online play needs a captain, which you create with a sign-in name and password and open on any device, names are checked, and **Report** in the header of a match reports or blocks the other player. To play solo choose **Play against AI** or Bot Match. An empty queue never silently switches to a bot.

**Profile → Friends & challenges** opens your device friend card. Select **Connect this device** on each browser, share the displayed tag and accept the request on the second device. Keep Friends open on both sides. Choose a deck and challenge a connected friend, then accept with a legal deck. No room code is needed. The primary desktop host keeps mutual links in its application support folder. For a persistent standalone list, supply `--friend-file /path/to/private/friends.json`. Without that option the CLI list lasts one host session. A device key stays in browser storage and is presented to that host. On the Mac app, friendships belong to the linked captain. Only use trusted networks. Clearing site data loses this device identity.

While a captain is kept only in this browser, **Profile → Transfer library** saves a local JSON copy of your captain name, portrait, style, collection and decks. A merge previews changes, retains existing decks, checks the incoming lists with the current server and keeps the higher count per card. Use it with a trusted host. It excludes friend keys, seats, rewards, ranks and history. Once a captain is kept on the Mac the button is replaced by **Captain sync → Manage devices & data → Export synced data**.

**Play a friend → Private code** retains the manual challenge. Choose **Get friend code** or enter an invitation on the same server. The host can choose who starts. No private table appears in discovery. Active games expire after two idle hours. The Mac app saves open games and brings them back after a restart. A browser-only server loses them when it stops.

For two devices on a trusted private network, the host can optionally start the app with its own private IPv4 address. For example, if the host address is 192.168.1.25, run

```sh
python3 browser/gui.py --lan-address 192.168.1.25 --port 8787
```

In the Mac app, sharing a table also opens it on this Mac's Tailscale address when Tailscale is on: **Away from home** shows a `100.x` link that works for friends you let into your tailnet, from anywhere, encrypted by Tailscale. Only that address and this Mac's Tailscale name are accepted there, nothing is opened to the public internet, and sharing ends when you quit Grandline.

Keep using the same link on each device. **Use the permanent address** stays on the network you joined.
On Wi-Fi it points to the Mac’s local name when available. On Tailscale it points to the Mac’s Tailscale number,
including when the Mac has no Wi-Fi connection. A browser treats these as separate sites. If you switch links and
see a new captain, use **Reconnect a device** on the hosting Mac to link the existing captain.

Both players open the exact printed address. The default launch stays on loopback. The optional LAN server uses plain HTTP and exposes the shared solo table as well. Keep it off the public internet. Browser data at a LAN address is separate from data at 127.0.0.1. There is no public matchmaking or cloud profile.

</details>

<details>
<summary><strong>Deck builder</strong> · fifty cards and a strict checker</summary>

### Deck builder

Open **Decks** to edit a starter, load a saved list or choose an empty deck. Select a Leader and use the plus and minus buttons to build a 50-card list. Remove a copy first if the list is already full. Search by number, name, type or effect. Turn off the Leader colors filter to browse the entire catalog. Select a card image for its full details.

The engine checks the list as you edit. **Save draft** keeps incomplete lists. **Save deck** makes a legal deck available to both seats in New match. **Duplicate** creates a separate working copy. **Play deck** opens match setup with the edited list. Save before reloading. The list reads by cost, then card number; the saved order is unchanged.

Beside the list, **Breakdown** shows the cost curve (0 to 7 and 8+), the Character, Event and Stage counts and how many cards carry each printed counter. A card with no cost or counter is counted apart. **Test hand** draws five random cards from the list, or every card when there are fewer, and **Draw again** redraws. It never starts a game or saves anything.

**Copy list** puts one `4xOP01-016` line per card on the clipboard, the Leader first as 1x. If the clipboard is refused, the list opens selected in a text box instead. **Paste list** reads the plain lists other sites and chats use: `4xOP01-016`, `4 x OP01-016`, `OP01-016 x4`, `4 OP01-016 Nami`, `4 Nami (OP01-016)` or `4 Nami`, in any letter case, with the Leader on a line of its own (`Leader: OP01-001` works too). A number or name without a count is one copy. Blank lines, headings such as `Characters (30)` and comment lines starting with `#`, `//`, `;` or `--` are skipped. A name must be the card's whole name; when several cards of the Leader's colors carry it, they are listed beside that line and you pick one. Every line that was not understood is named with the reason and left out, and the rest can be used. Nothing changes until **Use this list**, which asks first when there are unsaved edits. The pasted list is a new unsaved deck, and the engine checks it as usual. **Delete**, in the builder and on each saved deck in **My decks**, asks for confirmation naming the deck. Starter decks and templates cannot be deleted. On a Mac-kept captain a deck saved since on another device is not deleted: reload and try again. An open match or draft keeps its own copy of the list. In the Mac app decks are kept with your captain on the Mac. With a browser-only server they are stored in this browser for the exact local address, including the port. Preferences always stay in the browser.

</details>

<details>
<summary><strong>Play and formats</strong> · Standard, Extra, Draft, Sealed, ranks and bounties</summary>

### Play and formats

Play opens Set sail as a full-window screen. Select a format, pick either Leader to browse the corresponding deck shelf, or swap the crews. Back and Escape return to the previous page. The interface lists the owner's 36 starter decks, 108 preconstructed decks, the ST37 and ST38 sample decks and 18 tournament decks alongside saved decks. Each is evaluated against the engine and a dated restriction snapshot. Sixteen of the starters are Extra-only: ST-01 to ST-11, ST-15, ST-16, ST-17, ST-19 and ST-20.

- Bot Match is open practice using constructed decks. Standard uses the 2026–27 rotation and includes eligible reprints. Extra allows every block. Each uses the dated restrictions in `browser/web/formats.json`. The standalone format policy calls the engine for deck composition and Leader restrictions, replacing the older individual ban flags with the November 27 snapshot and enforcing banned pairs. The engine protocol is unchanged.
- **Tournament** above the deck list shows only the lists that placed at a recent official event, one for each Leader, with the event, the placing and its last day. Give one to the computer, under any rival and at every level, or take it yourself; **My decks → Tournament decks** has them to copy from. They are open to everyone like any other list, because every card in them is from a set that is open to everyone. A list with a card of a set still being collected would follow that set's rule: the computer may play it, a captain needs the copies.
  - Every list comes from Bandai's own [tournament data](https://d.bandai-tcg-plus.com/open/tournament), and each names its page in `browser/web/tournaments.json`. Fifteen are from regionals of November and December 2026 played with the English cards, three from the Flame-Flame Fruit Coliseum in Japan, for Leaders none of the regionals had. All are legal in Standard.
- Standard Ranked and Extra Ranked support human and AI opponents with a local Deck Rank. Friendly Battle matches humans under Extra rules. Guided games mark one legal move at a time without paying rewards: the Guided First Game through a fixed beginner match, and six short ones after it. Those six are recorded lines in `browser/web/course.json`, both sides' choices from a fixed seed with the two included starter decks and the words of each step. The computer's part is played from the line, so a change to the AI cannot break them; a change to the rules engine can, and `browser/test_course.py` then names the step.
- Events offers a draft of 16 booster sets: every set in the Store with at least two two-color Leaders that can each play a 30-card deck of different cards from it. Each bot takes a two-color Leader nobody else has while one is free; in a set with only two, two bots share one. Six twelve-card packs pass around three bots and one player. The picks and draft results are saved locally. Choose a set Leader and 30 matching cards from your pool. The run ends at three wins or two losses. Only the bots can receive on-color filler if their pool falls short. Draft Rank and Deck Rank are separate.
- Events also offers Sealed, in 19 sets: every set in the Store with at least two Leaders that can each fill a deck from it, which is every set of the draft, OP-07, OP-17 and EB-01. You open six packs of the set and build a 40-card deck from those 72 cards alone, in the deck builder, which keeps every change and has the engine check it. The run is played against four computer captains, one after another, and ends at three wins or two losses. Between matches you may rebuild the deck. A run survives a reload and a restart; its matches count toward Draft Rank and pay what a draft match pays. The cards opened stay in the event: they are not added to your collection.
  - The rules follow Bandai's [Sealed Format Rules](https://en.onepiece-cardgame.com/pdf/tournament_rules_manual_op03.pdf): six packs each, a deck of 40 with 10 DON!!, cards of any color whatever the Leader's, no limit on copies, no banned or restricted cards, and cards left over may be swapped in between games. The [first edition of the sheet](https://en.onepiece-cardgame.com/pdf/tournament_rules_manual_op02.pdf) adds that every other card text holds, so a Leader's own deck rule does too.
  - Bandai lends a special six-color Leader at its [Sealed Battle](https://en.onepiece-cardgame.com/events/2024/sealed_battle_vol2/) events (the first sheet let players bring any Leader). That Leader is not in the card data, so here the Leaders of the chosen set are lent and no pack holds one. Bandai suggests Swiss rounds and names no length for a run; three wins or two losses, and four captains, are this client's choice. So is keeping the cards in the event, where Bandai lets players keep them.
  - Each captain opens six packs of the same set, takes the Leader its best cards serve most (none twice while one is free), and fills 40 places by a card's worth, whether the Leader meets what the card asks of its Leader, and what the curve still needs. They play at the level you choose on the run's page. Every number is in `browser/web/events.json`; the code calls a run a pool, because a sealed seat is something else (`HANDBOOK.md`).
- Each match of a Draft or Sealed run is settled once. Leaving the table, reloading or quitting the Mac app keeps it as it stands, with **Resume match** in the menu and on the run's page, and no other solo match starts before it. Conceding it is a loss of the run, and so is **Concede solo game** in Captain sync, which stands there for **Discard solo game** while such a match is open. A ranked match against the computer is held the same way and costs its step of Deck Rank when conceded.
- Voyage shows recent opponents, one-time achievements, rotating daily bounties, a weekly win chest and a monthly goal. One daily swap is allowed. Local calendar periods reset at midnight, with Monday beginning each week. Claim rewards before reset: in the Mac app a daily bounty or an achievement pays 100 Berries, the weekly chest 300 and the monthly goal 500; with a browser-only server each pays a pack. In the Mac app completed games and rank changes are kept with the captain on the Mac; with a browser-only server they are stored per browser origin. There is no online ladder.

</details>

<details>
<summary><strong>Terminal client</strong> · a whole match in text</summary>

### Terminal client

```sh
python3 browser/play.py
```

You play seat 1 with ST-01 against ST-02 and go first by default. To play the other side with a seeded shuffle, a roll for who chooses turn order, and quicker AI turns, run

```sh
python3 browser/play.py 7 --deck ST-02 --first roll --level fast
```

Use `--first you` or `--first ai` to set the starter directly. The default `full` AI uses a time budget. Choose `fast` for repeatable games with the same seed and moves.

</details>

<details>
<summary><strong>Terminal controls</strong> · what to type when it is your turn</summary>

### Terminal controls

A new match opens with its two Leaders; any click or key goes straight to the cards. Choose whether to keep or redraw your opening hand. On your main turn, select from the numbered moves to play cards, give DON!!, use effects, attack, or end your turn. The attacker wins a tie. When defending, check the current power totals and the recipient of each counter. An unblocked winning attack on a Leader with no Life left ends the game.

| Input | Action |
| --- | --- |
| A listed number | Make that choice. Card IDs marked with # identify individual copies. |
| `t #194` or `t 194` | Inspect a currently visible card by ID. Printed numbers such as `t ST01-004` also work. |
| `a 31 42 9` or `a 31 / 42 9` | Supply card IDs in order or split them between top and bottom when the numbered choices are only examples. |
| `v` | Show the table and current choices again. |
| `trash` | Inspect both public trash piles. |
| `p` | End your main phase, decline blocking, or finish countering. Acts immediately. |
| `q` | Quit without saving. |

</details>

<details>
<summary><strong>Keys at the table</strong> · playing without the mouse</summary>

### Keys at the table

| Key | Action |
| --- | --- |
| **1** to **9** | Make the move with that number, while the move list or a card is open. |
| **Enter** or **Space** | Press the gold button of this step. On a card or a button you reached with the keyboard, press that one. |
| **E** | End your turn. A turn in which you did nothing, or with an ability left to use, asks first, as the button does. |
| **Z** | Take back your last move, in a Bot Match. The first time in a match asks. |
| **M** | Open or close the move list, where it is tucked away. |
| Arrow keys | Go from card to card on your side. **Enter** opens the card with its moves. |
| **Esc** | Close what is open, or leave the card. |

In a replay **Left** and **Right** step back and on, and **Space** plays or pauses. Keys do nothing while you type, while a dialog with fields is open or behind a question, and a key held down counts once.

</details>

## Below deck

For whoever keeps her afloat.

Run the commands below from the directory containing this README, `PRODUCT.md` and `check`.
In the shared workspace that directory is `~/grandline-game/release`. Its `engine/` is the source of
truth. The sibling `../engine/` is an older prototype. The browser and terminal clients use the release
engine with the selected compatible roster. The Mac app opens the bundled browser client.

<details>
<summary><strong>Verification</strong> · what to run before you trust a change</summary>

### Verification

Use `./tools/check_snapshot.sh HEAD` to check a committed release in a temporary directory.
It runs `./check fast` and `./check full` and compares both regenerated roster files with the commit.
Uncommitted edits are excluded. See the [verification prerequisites](docs/RELEASE.md#verification-gates).

Run `./check client` for the Python integration tests and all browser scenarios, including private friend
challenges. Each test file runs as a step of its own, several side by side (one per processor; set
`GRANDLINE_CHECK_JOBS` to change that), each in a disposable home directory with its own loopback tables. It looks for Playwright
in `app/node_modules` and uses an existing Chromium installation. Set `PLAYWRIGHT_BROWSERS_PATH` if your
browser cache is elsewhere. No software is installed by this command.

For the Python portion alone, run `./check client-python`; for the browser scenarios alone, `./check client-browser`.
These commands use the project virtual
environment when available and otherwise require Python 3.11 or newer on PATH. The separate `fast` and
`full` gates still require the development environment. The full gate includes the browser
scenarios. `./check fast` also lints and type-checks the browser client: Ruff and Pyright on `browser/*.py`,
`tsc-rs` and `tsc` on `browser/web/*.js` with `browser/web/types.d.ts`, and Biome on the same scripts. CI installs
Playwright's Chromium and runs `./check ci` on one of GitHub's Macs, when someone starts it (`gh workflow run CI`): every tier but the paired-game leak check, in one pool.

```sh
python3 -m unittest discover -s browser -v
python3 engine/selfplay.py 4 fast starter
python3 engine/selfplay.py 3 fast wide
```

Self-play checks each offered action on a copy and compares seat visibility with engine state. The separate `engine/engine2/suite.py` program also regenerates two JSON files. Run it in a disposable copy to preserve the originals.

See the [engine protocol](engine/PROTOCOL.md) for custom decks and the JSON-lines interface.

#### Browser checks

If Node, Playwright and Chromium are already available, run `node browser/test_gui.cjs` and `node browser/test_gui_screens.cjs`. For a global Playwright installation, use `NODE_PATH=$(npm root -g) node browser/test_gui.cjs`. These tools are optional and only used for automated testing. Each opens a separate temporary local table; between them they play seven matches, including two landscape phone sizes and a recorded winning line. The animation checks require WebGL in Chromium.

Run `node browser/test_interactions.cjs` with the same module path to exercise mouse and touch drags, invalid drops, tap targeting, settings, deck editing, saving and a complete custom-deck match.

Run `node browser/test_builder.cjs` with the same module path for the deck breakdown, list order, test hand, list text and deck deletion in browser storage and on a private host.

Run `node browser/test_menus.cjs` with the same module path for menu navigation, saved settings, favorites, deck drafts, resume, history and replay.

Run `node browser/test_records.cjs` with the same module path for Records: the figures against a history worked out by hand, then the page for a captain kept in a browser and one kept on the Mac.

Run `node browser/test_tournaments.cjs` with the same module path for the tournament decks in Set sail and My decks; `browser/test_tournaments.py` checks every list and that the file is what its pages give.

Run `browser/test_lists.py` for the shapes a pasted deck list may come in. `node browser/test_builder.cjs` covers the deck builder with the same module path.

Run `node browser/test_keys.cjs` with the same module path for playing the table from the keyboard in both views.

Run `node browser/test_takeback.cjs` with the same module path for taking moves back by button and key, at three sizes in both views, and what such a match shows and pays; `browser/test_takeback.py` proves that the position is exactly the one of that question (the engine's whole state, over seeded matches), that the page is sent nothing else, and that only a Bot Match allows it. `browser/test_leak_takebacks.py` tries the parts of the hidden-information check that take moves back.

Run `node browser/test_watch.cjs` with the same module path for watching a match again and for problem reports; `browser/test_replays.py` proves that every step equals the one that was played, that a record from another version is shown only when it ends as it did, that changed ones are refused, and what a report leaves out.

Run `node browser/test_crew.cjs` for profile persistence, preferences, pack acquisition, audio output and mobile layouts. Run `node browser/test_store_menu.cjs`, `test_store_buying.cjs`, `test_store_shelves.cjs`, `test_store_binder.cjs` and `test_store_payments.cjs` for the Store, pack opening at four window sizes, the binder, owned cards in the deck builder and a set invented in a temporary roster; `browser/test_store.py` proves the economy, every ownership door, a future set and a host database made by the previous build; `browser/test_payments.py` proves cash orders against the practice desk and a Stripe stand-in on this machine, with no account or key; `browser/test_pearls.py` and `node browser/test_pearls.cjs` prove the two currencies, refunds into a Pearl debt, test against live Pearls and Wanted posters. Run `node browser/test_multiplayer.cjs` for discovery, cancellation, reload and a complete automatic match. Append `--friends` to test the separate invitation path. Run `node browser/test_discovery.cjs` for live format markers and automatic ranked pairing. Use the same Node module path as above.

</details>

<details>
<summary><strong>Maintenance and MCP</strong> · new cards, restrictions and rosters</summary>

### Maintenance and MCP

Settings → Maintenance shows the running engine, rooms and local roster. **Check all cards & restrictions** reads the [official English index](https://en.onepiece-cardgame.com/cardlist/), every listed series, the [active restrictions](https://en.onepiece-cardgame.com/news/restriction.html), and the [errata page](https://en.onepiece-cardgame.com/rules/errata_card/) with the correction notices the rules page links. A corrected card whose new wording is not in the local cards is reported for review, also while the card list still prints the old one. An optional 12-hour check runs only while the desktop app is open. The check runs in the background, never installs data and never restarts an active game. The latest full report in `~/grandline-game/maintenance/full.json` takes precedence over a quick index comparison. Failed checks, missing reports, a different corpus or an age over 24 hours cannot certify freshness.

```sh
python3 -B browser/operations.py roster_status
python3 -B browser/operations.py server_status --port 48787
python3 -B browser/operations.py roster_compare --candidate /path/to/candidate/cards.json
python3 -B browser/operations.py check_index --save-report
python3 -B browser/operations.py mcp
```

For agents, the last command is a read-only stdio server. Configure a client with an absolute script path and optional fixed candidate and port arguments. The three tools are roster_status, server_status and roster_compare. Configure the candidate at process launch. No tool accepts arbitrary paths, mutates cards or manages processes. The adapter follows the [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle) and [tool interface](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

#### Preparing a roster on the development Mac

Use a new output directory outside the checkout. The full scan stores its HTML there for offline reproduction. The verifier needs the existing development environment. The shipped game and ordinary checks use Python's standard library.

```sh
run="$HOME/grandline-game/maintenance/runs/$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -B browser/roster.py "$run" --verify --save-report
.venv/bin/python -B browser/roster.py "$run-replay" --offline "$run/official" --verify
```

Inspect `scan.json`, `conflicts.json`, `held.json` and `result.json`. The comparison retains existing image provenance. Existing edits, removals, missing corrections and changed restrictions stop preview creation for manual review. New numbers are compiled against the current engine. Property checks and the scenario suite run on the full trial, then again after excluding unsupported additions. Review tournament dates, printing conflicts, art rights, block exceptions, deck construction and gameplay before selecting a build. The checker cannot establish release dates or automatically author missing effects. Cached replays never publish freshness.

#### Refreshing the tournament decks

The shelf is refreshed by hand; no check fetches deck lists. Keep each event's page as `browser/test_pages/tournament-<place>.html` in the form of the ones there: the event, its last day, its region, Bandai's address, and for each deck the placing, the Leader and the card numbers with their copies. Leave out everything else, players' names first. A picture on Bandai's page without a printed count is one copy. Then rebuild the file, check it, and see how the computer plays the lists (a sixth of them at a time, one to three minutes each):

```sh
python3 browser/tournaments.py
python3 -m unittest browser/test_tournaments.py
python3 engine/eval_decks.py 1/6
```

Each Leader gets the best placed list, then the newest, that passes the deck check for Standard. The refused ones are named with the reason under `left` in `browser/web/tournaments.json`.

#### Schedule an approved local release

An approved, additive preview can be staged for a future local date. Use the version obtained through your trusted review process and name the earliest eligible day. This schedules data only and never downloads code or starts a system service.

```sh
python3 -B browser/roster_store.py schedule --preview "$run/preview" --review "$run/result.json" --id "$reviewed_version" --on "$release_day"
python3 -B browser/roster_store.py status
```

The next desktop launch on or after that date rechecks the baseline, rules, receipt and all seven files before atomically switching the selection. Running processes stay pinned. An unattended verification run can use `browser/roster.py` with `--verify --schedule-id "$reviewed_version" --on "$release_day"`. The exact reviewed checksum must match. Use `roster_store.py apply-due` before a standalone host restart, `cancel` to withdraw the pending release, or `rollback` after activation. A blocked schedule leaves the previous selection intact. The 12-hour source comparison remains read-only.

#### Selecting a reviewed preview

Transfer the verified `preview` directory and its `result.json` review file to a Mac with the matching engine. The version is a content checksum, not a signature. Only use locally trusted builds. From the matching checkout, run the following commands individually as needed.

```sh
python3 -B browser/roster_store.py status
python3 -B browser/roster_store.py activate --preview "$run/preview" --id "$reviewed_version" --review "$run/result.json"
python3 -B browser/roster_store.py rollback
python3 -B browser/roster_store.py bundled
```

Use the reviewed `version` from the verifier for `reviewed_version`. The optional review file makes held cards searchable in Card collection → Collection only. These entries never enter the engine, packs, draft or deck builder.

Selection under `~/grandline-game/maintenance/rosters` takes effect on the next launch of the browser, packaged desktop or browser/play.py terminal client. Finish games before relaunching. Already running processes keep their original data. Each process uses the bundled engine code with seven data files from its verified selection. An incompatible or damaged selection falls back to the bundled roster. No scheduled system job or global MCP configuration is required.

Run `node browser/test_formats.cjs` with the same module path as above for full-screen Play, Standard, ranked results, a complete lesson, Friendly Battle navigation and a draft including reload and deck construction. Run `node browser/test_course.cjs` (or with `night` or `flat` for one view of the table) to walk every guided game of the course, and `node browser/test_course_page.cjs` for the Course page, its line on the main menu and its progress in a browser and in the Mac app. Run `node browser/test_pools.cjs` for Sealed from choosing the set to a finished match, in a browser and with a captain kept on the Mac (`GL_SHOTS_DIR=<folder>` saves a picture of each screen at three sizes); `browser/test_pools.py` proves its packs, deck check, captains' decks and records. Run `node browser/test_fair_runs.cjs` for every way out of a Draft or Sealed match, on a browser-only table and in the Mac app (`GL_SHOTS_DIR` works here too); `browser/test_fair_runs.py` proves that each leads back to the same match or counts as one loss.

</details>

<details>
<summary><strong>Private release checks</strong> · before a build goes on another Mac</summary>

### Private release checks

Run `python3 -B browser/check_bundle.py /path/to/Grandline.app` against each assembled copy. It checks the Mac architectures (both for a universal build; with `--portable`, the one `--arch` names, by default this Mac's own), code signature, app version and runtime files against the checkout. It does not certify notarization, data rights or visual quality. The [release checklist](docs/RELEASE.md) covers those separately.

Run `python3 -B -m unittest discover -s browser` and `node browser/test_voyage.cjs` in addition to the preceding browser checks. In the Mac app an open solo game is kept with its captain in `host/grandline.sqlite3`. A window with no captain yet keeps it in `~/Library/Application Support/dev.grandline.client/solo.json`. A second Grandline window open at the same time uses session-only play to protect the primary save.

</details>

| Read this | For |
| --- | --- |
| [PRODUCT.md](PRODUCT.md) | What Grandline is for, and who plays it |
| [DESIGN.md](DESIGN.md) | Colors, type, panels and motion |
| [Engine protocol](engine/PROTOCOL.md) | Custom decks and the JSON-lines interface |
| [Release checklist](docs/RELEASE.md) | Building a private Mac app, and what a public one would still need |
| [WebKit recovery](docs/WEBKIT_RECOVERY.md) | Bringing back a captain from an older app |
| [AGENTS.md](AGENTS.md) | The rules for anyone, or anything, editing the code |

## License

The code is under the [MIT License](LICENSE). The One Piece Card Game, its card names, card texts and pictures belong to their owners and are not covered by it.
