# Store and payments architecture

Status: built on `feat/store`. Payments ship switched off. Nothing here charges a real card until the
owner turns live payments on.

## The shape

```mermaid
flowchart TD
  player["Store screen<br/>Mac window or phone"] -->|"buy, with a one-time id"| host["Host on the Mac<br/>the only place that decides"]
  host --> catalog["Catalog<br/>what is sold, and for what"]
  host --> orders[("Orders<br/>every cash purchase and its state")]
  host --> ledger[("Berries ledger<br/>every amount in and out")]
  host --> goods[("Captain<br/>cards, decks, sleeves, playmats")]
  orders --> desk["Payment desk<br/>one small interface"]
  desk --> practice["Practice provider<br/>no money, for tests"]
  desk --> stripe["Stripe Checkout<br/>card details are typed here, never in Grandline"]
  stripe -->|"host asks: paid? refunded? disputed?"| desk
```

## The parts

| Part | Where | Job |
| --- | --- | --- |
| Catalog | `browser/web/store.json` plus the card catalog | Names every product, its Berries price and, if it may be sold for money, its cash price. New sets add their own packs and starter decks. |
| Ledger | `ledger` table in the host database (`browser/host_profiles.py`) | One row per amount of Berries, never edited. The balance is the sum. Each row has a unique source (`match:`, `claim:`, `buy:`, `convert:`, `order:`, `reverse:`), so nothing is paid or charged twice, and a spend checks the balance in the same transaction. Deleting a captain deletes its rows: the same device could make a captain with the same id again, and it must start at 0. |
| Orders | `orders` table in the host database | One row per cash purchase: captain, product, amount, currency, mode, provider, provider reference, payment, state, a note for the player, what was given, and times. A deleted captain's orders stay, with no captain. |
| Delivery | host | Gives the goods once, in the same database transaction that marks the order delivered, and records exactly what was given. |
| Payment desk | `browser/payments.py` | The interface below. The rest of the store never names a provider. |
| Reconciler | a thread in the host (`Store.reconcile`) | Asks the provider about every unfinished order, at start and every `GRANDLINE_PAYMENTS_POLL` seconds (15 by default), and reads refunds and disputes. Provider calls run outside the table lock. A closed browser or a lost connection never loses a paid order. |
| Setting | `settings` table in the host database | `off` (the default), `test` or `live`, and the desk test mode uses. Set at the host with `python3 browser/host.py payments --state <state> --mode test --provider practice`, like `drain`; the Mac app's state is `~/Library/Application Support/dev.grandline.client/host`. No page or guest can change it. |

## The payment desk

Each provider does four things:

1. `begin(order)`: make a checkout and return its address and reference.
2. `look(reference)`: return `open`, `paid` or `expired`, with the amount and currency.
3. `changes(since)`: return refunds and disputes after a point in time.
4. `cancel(reference)`: close a checkout that is no longer wanted.

`practice` is a local page with Pay, Decline and Expire buttons, and Refund, Dispute, Win and Lose once paid. It exists for tests and
for trying the store, and answers only while the host is set to `test` with `practice`; in `off` or `live` its pages are not
found and its open orders expire. `stripe` uses hosted Checkout over HTTPS with Python's standard library: mode `payment`, cards only,
the price set by the host, the order id as `client_reference_id`, in the metadata and as `Idempotency-Key`, `Stripe-Version`
pinned to `2026-11-18.endive`, and a 10-second timeout. Refunds and disputes come from the events list
(`charge.refunded`, `charge.dispute.created`, `charge.dispute.closed`). Tests point it at a stand-in with
`GRANDLINE_STRIPE_API`, which is honoured only for a loopback address.

## An order's life

```mermaid
flowchart TD
  created --> waiting["waiting for payment"]
  waiting --> paid
  waiting --> expired["expired or cancelled"]
  waiting --> review["review: paid the wrong amount or currency"]
  paid --> delivered
  delivered --> refunded["refunded: the goods go back"]
  delivered --> disputed
  disputed -->|won| delivered
  disputed -->|lost| refunded
```

- The host sets the price from the catalog. A price sent by a browser is ignored.
- An order is delivered only when the provider reports it paid, in the expected amount and currency. Paid and delivered are
  one step in the database; a payment in the wrong amount or currency is held as `review` and nothing is given.
- The order is saved before the provider is called. Its id is the provider's idempotency key, so a retry cannot make a second
  checkout. Stripe keeps these keys for at least 24 hours; an order still unsent after 23 hours is expired, never sent again.
- A second click, a repeated request or a second device buying the same item gets the order already open.
- A refund takes back only what that order gave: its copies, its sleeve or playmat (the first one goes back on if it was worn),
  and its Berries as far as the balance holds, never below 0. Cards earned or pulled elsewhere stay. A dispute leaves the goods in
  place until it ends.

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

## What money can buy

Starter decks, sleeves and playmats: the player sees exactly what they get, and a refund can take it back. Packs are bought with
earned Berries only, because paying money for a random result is regulated as gambling or restricted in some countries. The
catalog can also hold Berries bundles; none is configured, since they would buy packs indirectly.

## Packaging

The Mac app lists its Python files one by one in `app/src-tauri/tauri.conf.json`. Until `browser/payments.py` is added there, the
packaged app still opens and sells for Berries only: the setting reads as `off`.

## Before live payments

1. Permission to sell the card art. Grandline uses official One Piece card pictures, and payment providers do not allow selling
   goods that infringe someone else's rights.
2. A Stripe account in the seller's name, and a choice about who handles sales tax. Stripe offers a service that does, for eligible
   digital goods.
3. An HTTPS page for customers to return to. Stripe's test mode takes plain local addresses; its documentation requires HTTPS
   return addresses in live mode for account onboarding, so confirm the same rule for Checkout.
4. Refund terms, a contact address and a price in each currency sold.
5. A full rehearsal in Stripe's test mode: paid, declined, abandoned, connection lost after paying, refunded and disputed.
