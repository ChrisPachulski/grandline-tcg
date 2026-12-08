# Hosting a table

Grandline has no central server. There are no accounts, no lobby and no matchmaking, and the project's author runs
no server for anyone. Two people play at a **table** that one of them hosts: the host's own engine listens on a TCP
port, and the guest connects straight to it. If you fork Grandline or build your own client, you host your own
tables the same way. The only outside site the code downloads from is the official card list that
`tools/fetch_cards.py` reads.

```mermaid
%%{init: {"flowchart": {"defaultRenderer": "elk"}} }%%
flowchart TD
    H["Host's client"] -->|"stdin and stdout: any request"| E["Host's engine: engine/serve.py"]
    E -->|"listens on TCP 47474"| P["The table's port"]
    G["Guest's client"] -->|"JSON lines over TCP: seat 2 only"| P
    E --> D[("Host's card data in data/")]
    classDef source fill:#2a4858,stroke:#00f0ff,color:#e0e0e0
    classDef modelling fill:#3a3a1a,stroke:#ffcc00,color:#e0e0e0
    classDef output fill:#1a3a2a,stroke:#00ff88,color:#e0e0e0
    class H,G source
    class E,P modelling
    class D output
```

## What exists today

- **The engine hosts.** `engine/serve.py` opens a table (`open_table`), seats one guest (`sit`), starts the game
  (`start_table`) and holds the guest's connection to seat 2. The requests, replies and notifications are in
  [`engine/PROTOCOL.md`](engine/PROTOCOL.md), section "A table on the network".
- **The app does not yet open or join a table.** Its screens play against the engine's AI. A table screen (open,
  wait for a guest, join by address) is the next piece for anyone building on this; until then a table is opened
  through the protocol, as below.

## Try a table on one machine

The engine needs the card data first (`python3 tools/fetch_cards.py`, see [`README.md`](README.md)). It runs
its self-checks for about 6 seconds before it answers the first line.

Terminal 1, the host. Start the engine, then type the first line:

```sh
python3 engine/serve.py
```
```json
{"id":1,"op":"open_table","name":"Host","deck":"ST-01"}
```

The reply is the table: `"port": 47474` (or any free port when 47474 is taken) and `"addresses"`: the IPv4
address this machine would use to reach other networks, the addresses its name resolves to, and the name. A guest
connects to one of them, or to the address the host's network settings show.

Terminal 2, the guest. Connect to the port and sit down with a deck:

```sh
nc 127.0.0.1 47474
```
```json
{"id":1,"op":"sit","name":"Guest","deck":"ST-02"}
```

Back in terminal 1, the host first sees `{"notify":"table",...}` (a guest sat down), then starts the game:

```json
{"id":2,"op":"start_table","seed":7}
```

The guest hears `{"notify":"started","game":"g1","seat":2,...}`. From here each side asks `decision` for its own
seat and answers with `act` (PROTOCOL.md sections 3 and 5); `{"notify":"changed",...}` tells the other side to read
`events`. Closing terminal 1's engine closes the table.

## Reaching the host from another machine

Pick the first of these that fits. The engine listens on every IPv4 network the host machine is on, so on a
machine with a public address (a cloud server) block TCP 47474 in its firewall, whichever way the guest comes in.

1. **The same network.** The guest uses the host's address on that network: one of the addresses in the
   `open_table` reply, or the one the host's network settings show. The Mac firewall may
   ask whether Python may accept incoming connections: allow it for the session you are hosting.
2. **A private network both of you join** (Tailscale, ZeroTier, WireGuard). The guest connects to the host's address
   on that network (the VPN's own app shows it; the engine's list may include it). Nothing has to be opened on your router. This is the way to play across the internet.
3. **An SSH tunnel**, when the guest can log in to the host's machine:
   `ssh -N -L 47474:127.0.0.1:47474 you@host-machine`, then the guest connects to `127.0.0.1 47474`. Open the
   table with `"local": true` so it listens on 127.0.0.1 only and nobody else on the host's networks reaches it.
4. **A forwarded port** (TCP 47474 on your router to the host's machine). It works, but read the next section first:
   anyone who finds the port can sit down.

## Before you put a table on a network

The table is built for two people who know each other. As PROTOCOL.md section 8 says, it does not yet have:

- **A check of who sits.** The first connection to send `sit` sits, one guest at a time. Send `close_table` (or stop
  the engine) when you are done.
- **Encryption.** The lines are plain text; a VPN or SSH tunnel (options 2 and 3) encrypts them.
- **More than one guest, or watchers.** One host, one guest. No other guest connection can play seat 2, but the
  host's own connection may ask anything: the guest trusts the host, whose engine runs the game.
- **Protection from a stalled guest.** A guest whose connection stalls without closing holds up the host's engine
  while it writes to it.

Keep the seed to the host: anyone holding a game's seed and this engine can recompute every deck order (PROTOCOL.md
section 7).

## Running the host on a machine of your own

A home server or a small cloud machine can host. It needs Python 3.10 or newer (the engine uses the standard library
only), a copy of `engine/` and `tools/`, and its own run of `tools/fetch_cards.py`: the host's engine reads the card data on its own
machine. Nothing enforces where that data came from, so keep to the rule this project follows: every machine fetches
its own, and no machine hands card data or pictures to others. The host's seat is the engine process's
stdin and stdout, so on a server something has to play seat 1: a person over SSH, or a program you write that speaks
the protocol for them.

The browser bridge (`app/bridge/bridge.ts`) is not a server to expose. It listens on `127.0.0.1` only, starts one
engine process per WebSocket connection and serves your card folder: anyone who could reach it would start Python
processes on your machine and read your card pictures.

## Making your own

If you publish your own build or service, give it your own names so nobody reaches this project's by mistake:

| what | where |
|---|---|
| the table's default port (47474) | `TABLE_PORT` in `engine/serve.py` |
| the fetcher's User-Agent | `USER_AGENT` in `tools/fetch_cards.py` |
| the app's name and identifier | `productName` and `identifier` in `app/src-tauri/tauri.conf.json` |
| the project folder the app falls back to (`~/grandline-game`) | `project_dir` in `app/src-tauri/src/main.rs` |
