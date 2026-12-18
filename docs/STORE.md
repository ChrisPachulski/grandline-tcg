# Store and payments architecture

Status: built on `feat/pearls`. Payments ship switched off. Nothing here charges a real card until the
owner turns live payments on, and with payments off and no Pearls held a player never sees the second currency.

## The shape

```mermaid
flowchart TD
  player["Store screen<br/>Mac window or phone"] -->|"buy: item, count, currency, one-time id"| host["Host on the Mac<br/>the only place that decides"]
  host --> catalog["Catalog<br/>what is sold, for Berries, for Pearls, for money"]
  host --> ledger[("Ledger<br/>every amount in and out, each row Berries or Pearls")]
  host --> goods[("Captain<br/>cards, decks, sleeves, playmats, Wanted posters")]
  host --> orders[("Orders<br/>every money purchase and its state")]
  play["Matches, bounties, sets"] -->|"Berries only"| ledger
  orders -->|"a paid bundle: Pearls only"| ledger
  orders --> desk["Payment desk<br/>one small interface"]
  desk --> practice["Practice provider<br/>no money, for tests"]
  desk --> stripe["Stripe Checkout<br/>card details are typed here, never in Grandline"]
  stripe -->|"host asks: paid? refunded? disputed?"| desk
```

## The parts

| Part | Where | Job |
| --- | --- | --- |
| Catalog | `browser/web/store.json` plus the card catalog | Names every product, its Berries price, its Pearls price (`pearls`, null for none), the Pearl bundles sold for money and any direct money price (`cash`, null for none), and the poster odds and counter (`posters`). The name "Pearls" lives there too. New sets add their own packs and starter decks. |
| Ledger | `ledger` table in the host database (`browser/host_profiles.py`) | One row per amount, never edited, each with its `currency` (`berries` or `pearls`) and a `test` mark. A balance is the sum of one currency's rows; no query adds the two and no path turns one into the other. Each row has a unique source (`match:`, `claim:`, `buy:`, `convert:`, `order:`, `reverse:`, `hold:`, `release:`), so nothing is paid or charged twice, and a spend checks its own balance in the same transaction. Packs are bought 1, 5 or 10 at a time: one `buy:` row for the whole price and one `convert:` row for extra copies, in one change, each pack granted before the next is drawn so the rarer slots favor cards the earlier packs did not bring. Deleting a captain deletes its rows: the same device could make a captain with the same id again, and it must start at 0. A database from before Pearls gains the two columns on its first start, every existing row becoming Berries with its source and time unchanged; a second start changes nothing. |
| Posters | the captain record | `posters` (held, by rarity) and `packsOpened` (set packs opened), changed only inside a request's one-time id, like every captain change. A captain saved before has neither and counts as 0. |
| Orders | `orders` table in the host database | One row per cash purchase: captain, product, amount, currency, mode, provider, provider reference, payment, state, a note for the player, what was given, and times. A deleted captain's orders stay, with no captain. |
| Delivery | host | Gives the goods once, in the same database transaction that marks the order delivered, and records exactly what was given. |
| Payment desk | `browser/payments.py` | The interface below. The rest of the store never names a provider. |
| Reconciler | a thread in the host (`Store.reconcile`) | Asks the provider about every unfinished order, at start and every `GRANDLINE_PAYMENTS_POLL` seconds (15 by default), and reads refunds and disputes. Provider calls run outside the table lock. A closed browser or a lost connection never loses a paid order. |
| Setting | `settings` table in the host database | `off` (the default), `test` or `live`, and the desk test mode uses. Set at the host with `python3 browser/host.py payments --state <state> --mode test --provider practice`, like `drain`; the Mac app's state is `~/Library/Application Support/dev.grandline.client/host`. No page or guest can change it. |

## The payment desk

Each provider does four things:

1. `begin(order)`: make a checkout and return its address and reference.
2. `look(reference)`: return `open`, `paid`, `refunded`, `disputed` or `expired`, with the amount and currency. A refund or a
   dispute is reported here as well as in the events, because its event can be read before the host ever saw the order paid.
3. `changes(since)`: return refunds and disputes from a little before a point in time, each with its own id. The host reads the
   last five minutes again, so events of the same second are never skipped, and handles each event id once.
4. `cancel(reference)`: close a checkout that is no longer wanted.

`practice` is a local page with Pay, Decline and Expire buttons, and Refund, Dispute, Win and Lose once paid. It exists for tests and
for trying the store, and answers only while the host is set to `test` with `practice`; in `off` or `live` its pages are not
found and its open orders expire. Anyone on a host set to `test` with `practice` can press Pay and get the goods for nothing, so
that setting is for trying the store, not for a host whose captains should earn everything. `stripe` uses hosted Checkout over HTTPS with Python's standard library: mode `payment`, cards only,
the price set by the host, the order id as `client_reference_id`, in the metadata and as `Idempotency-Key`, `Stripe-Version`
pinned to `2026-11-18.endive`, and a 10-second timeout. A lookup expands the session's payment intent and its latest charge
(`expand[]=payment_intent.latest_charge`) and reads the charge's `refunded` and `disputed`; a disputed charge's disputes are
listed by payment intent to tell open from won or lost. Refunds and disputes after delivery come from the events list
(`charge.refunded`, `charge.dispute.created`, `charge.dispute.closed`). Stripe lists events for 30 days only, so a host that
stays off for longer can miss a refund or a dispute of an order it already delivered. Tests point it at a stand-in with
`GRANDLINE_STRIPE_API`, which is honoured only for a loopback address.

## An order's life

```mermaid
flowchart TD
  created --> waiting["waiting for payment"]
  waiting --> paid
  waiting --> expired["expired or cancelled"]
  waiting --> review["review: wrong amount or currency, or already owned"]
  waiting --> refunded
  review --> refunded
  paid --> delivered
  delivered --> refunded["refunded: the goods go back"]
  delivered --> disputed
  disputed -->|won| delivered
  disputed -->|lost| refunded
```

- The host sets the price from the catalog. A price sent by a browser is ignored.
- An order is delivered only when the provider reports it paid, in the expected amount and currency. Paid and delivered are
  one step in the database; a payment in the wrong amount or currency is held as `review` and nothing is given. So is a payment
  for something the captain already owns: buying the same item with Berries closes the open checkout with the desk's `cancel`,
  and a payment that lands anyway is held for a refund. A refund of a held order, or of one paid after its captain was deleted
  (`unclaimed`), ends it as `refunded`.
- The order is saved before the provider is called. Its id is the provider's idempotency key, so a retry cannot make a second
  checkout. Stripe keeps these keys for at least 24 hours; an order still unsent after 23 hours is expired, never sent again.
- A second click, a repeated request or a second device buying the same item gets the order already open, if it is on the desk
  and mode set now. After the setting changes, buying again starts a new order. A test order whose desk is no longer set expires;
  a live one waits until live is set again, because it may have been paid.
- A refund takes back only what that order gave: its copies, its sleeve or playmat (the first one goes back on if it was worn),
  its Berries as far as the balance holds, never below 0, and every Pearl it gave, below 0 if they were spent (see below).
  Cards earned or pulled elsewhere stay. A dispute leaves the goods in place until it ends, except Pearls, which it holds at
  once. Only a full refund takes goods back; a partial refund changes nothing in the game.

## Why the host asks Stripe, and not the other way round

Stripe normally calls a public address when a payment succeeds. Grandline runs on a Mac at home with no public address, and opening
one would expose the game. So the host asks instead. Stripe's own rule is that the customer's return page must not be what
delivers the goods, and it is not: the reconciler is. This holds for card payments. Payment methods that settle days later, and
subscriptions, need Stripe's calls, so they stay off.

If Grandline is ever given to people who run their own hosts, the key cannot go with it. The `stripe` provider is then replaced by
one that talks to a small hosted service holding the key. Nothing else in the store changes.

## Keys and safety

- The key lives in the macOS Keychain of the host Mac, under `dev.grandline.payments`. It is never in the repository, the app, the
  database, a backup, a log or a page.
- Use a restricted key that can only write Checkout Sessions and read payments, refunds, disputes and their events.
- Payments have three settings: `off` (the default), `test` and `live`. A live key is refused unless the setting is `live`, and a
  test key is refused when it is.
- Card numbers never reach Grandline. Stripe's page takes them.
- Guests can buy only for the captain their own device is linked to.
- The key is read with `security find-generic-password -s dev.grandline.payments -w` on each call and never kept; any error text
  shaped like a key is removed before it is shown or logged.

## Two currencies

| | Berries | Pearls |
| --- | --- | --- |
| Come from | play only: matches, bounties, finished sets, extra copies of packs bought with Berries | money only: a bundle bought through the payment desk; extra copies of packs bought with Pearls |
| Sold for money | never | in bundles: 500 for 4.99, 1,000 for 9.99, 2,000 for 19.99, 5,000 for 49.99 (placeholders, USD) |
| Buy | set packs 100 (1, 5 or 10), the promo pack 100, starter decks 300, sleeves and playmats 300 | set packs 100, the promo pack 100, starter decks 500, sleeves and playmats 200 |
| Shown | always, to a captain kept on the Mac | only while payments are on, or while the captain holds or owes some |

The rate is flat, 100 Pearls for each 1.00, with no volume bonus, so "100 Pearls cost about $1.00" is honest for every
bundle; every bundle is a whole number of packs, so nobody is left with Pearls they cannot use. Every Pearl price is shown
with its money value, in the confirm question too. Wanted posters are sold for neither.

A purchase names its currency: the page sends item, count, currency and a one-time id, and the host sets the price. No
currency means Berries, so pages from before keep working. An unknown currency, Pearls for something with no Pearl price,
or a one-time id used again with another currency is refused, with nothing changed. Extra copies pay in the currency the
pack was bought with (the Berries value scaled by the two pack prices), so no Pearl ever becomes a Berry.

**Refunds and disputes.** A refunded Pearl bundle, or one whose dispute is lost, takes back every Pearl it gave. If some
were spent, the Pearl balance goes below 0: the captain cannot spend Pearls until it is made good (a later bundle does),
and Berries, cards, goods and play are untouched. No Berries are ever taken for a Pearl debt. Otherwise a player could buy,
spend, refund and keep the goods. A dispute holds the bundle's Pearls at once (`hold:`); a dispute won gives them back
(`release:`), a dispute lost keeps them taken, and a refund after a hold takes nothing more.

**Test against live.** Rows from a test order, and spends made while the host is set to test, are marked `test`. In test
mode a captain's Pearls are its test Pearls; in off and live they are its live Pearls. Test Pearls never count once the host
is live, and live ones never count in test. Goods bought with test Pearls stay with the captain: going live does not take
them back, so a host used for trying the store should not be the one later set live, or its captains should be told.

**Payments turned off.** Buying more Pearls stops; the live balance and every Pearl price stay usable, so a player keeps
what they paid for. With no Pearls held, Pearls disappear again.

**Deleting and moving a captain.** The delete question names the Pearls that will be lost; they are not refunded. Pairing
another device, a recovery key and switching captains move devices, never balances: a balance lives only in the ledger,
under one captain id. Exporting synced data, the browser's library transfer and bringing a library to the host carry
cards and decks, never Berries or Pearls, and a record brought with a balance in it starts at 0. A backup is a whole copy
of the host for restoring it, not a second host: never run two hosts from copies of one database, or both would deliver.

## Captains brought in

A new captain can arrive with a collection: a browser library brought to the host, or the opening collection a page
sends when it links. The host checks what it can and keeps these rules.

1. **No card of a set still in its collecting year.** Those cards are dropped as the captain is made; the library is not
   refused, every other card comes across, and a saved deck that used them stays a draft until they are collected here.
   Cards of open sets come across as before.
2. **A finished set pays only for cards gained here.** When the captain is made, the host writes the card numbers it
   arrived with into its record (`arrived`), once; no request can change that list afterwards. The cards of the host's
   own starter collection are not on it, since every captain gets them here. A finished set pays `complete` Berries for
   each of its cards not on the list; when every card came with the captain, the claim is refused as "Nothing to claim"
   and the binder says "No reward: these cards came with you". A captain with no list (every captain made before this
   rule, and one made with the starter collection alone) arrived with nothing, so its rewards are as before.
3. **Bounties come only from games this host recorded.** Results and receipts brought in with a library stay in Match
   history, marked `brought` once as the captain is made (no request can set or clear the mark afterwards), and never
   count toward a bounty: not the one-time ones, nor the daily, weekly or monthly ones. A brought-in result or receipt
   dated more than a day after it arrives makes the history unreadable, and no captain is made. Games recorded before
   this rule carry no mark and count as before.
4. **At most 10 free packs come along.** A library or an opening collection declaring more starts with 10; the rest are
   dropped, not refused. Captains that already exist keep what they have.

## Wanted posters

Single cards are not sold, for either currency. A poster has a rarity (Common, Uncommon, Rare, Super Rare, Secret Rare)
and turns into one copy of any card of that rarity the captain chooses; Leaders and promo cards take a Rare poster. A card
already at its copy limit is refused.

- Each set pack, free ones included, draws once for a poster beside its 12 cards: Common 1 in 3, Uncommon 1 in 5, Rare
  1 in 15, Super Rare 1 in 30, Secret Rare 1 in 60, or none.
- Every 6 set packs opened give one Uncommon and one Rare poster; every fifth time the Rare is a Super Rare. Buying 5 or 10
  packs counts each pack. Promo packs and starter decks count for nothing and hold no poster.
- The host decides and records it: `op: poster` with a card number and a one-time id, in one transaction, replay-safe and
  never below 0. A card gained this way counts for collecting a set exactly like a pulled one.
- A pack's saved shape gains `found` (the poster drawn) and `earned` (the counter's) beside its cards; a captain saved
  before reads as having none.

## What money can buy

Pearls, and through Pearls everything Berries buy, packs included. That is paying money for a random result, which is
regulated as gambling or restricted in some countries; see "Before live payments". The pack odds are shown before buying,
and every Pearl price shows its money value. `pearls.packs` in `store.json` is one switch that takes every pack off sale
for Pearls and changes nothing else. A starter deck, sleeve or playmat can also have a direct money price in `cash`; the
shipped catalog sets them to null, and the order path still works the day one is set (its tests run from a test catalog).

## Packaging

The Mac app lists its Python files one by one in `app/src-tauri/tauri.conf.json`; `browser/payments.py` is among them. A build
without it still opens and sells for Berries only: the setting reads as `off`, and live Pearls already held stay usable. In the Mac window a payment page opens in the
Mac's own browser, so that page says to go back to the Grandline app rather than linking to a second copy of it.

## Before live payments

1. Permission to sell the card art. Grandline uses official One Piece card pictures, and payment providers do not allow selling
   goods that infringe someone else's rights.
2. A Stripe account in the seller's name, and a choice about who handles sales tax. Stripe offers a service that does, for eligible
   digital goods.
3. An HTTPS page for customers to return to. Stripe's test mode takes plain local addresses; its documentation requires HTTPS
   return addresses in live mode for account onboarding, so confirm the same rule for Checkout.
4. Refund terms, a contact address and a price in each currency sold.
5. A full rehearsal in Stripe's test mode: paid, declined, abandoned, connection lost after paying, refunded and disputed.
6. Odds shown before buying (they are, under "What's in a pack"), and the money value beside every Pearl price (it is).
7. In January 2025 the US FTC announced a settlement with the maker of Genshin Impact: odds and exchange rates must be
   disclosed, loot boxes must also be sold directly for dollars, and none sold to under-16s without a parent's consent. It
   binds that company only, but it is the clearest guide; a lawyer should confirm what applies. Some countries restrict paid
   random packs altogether, so `pearls.packs` takes packs off sale for Pearls without touching anything else.
8. Purchased balances: refund terms for Pearls, and what happens to unspent Pearls if the host is retired.
