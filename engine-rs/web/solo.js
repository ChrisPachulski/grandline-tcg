"use strict";
// A solo game against the computer with the rules engine running in this page: the request and reply lines of
// engine/PROTOCOL.md go to the engine built to WebAssembly (engine-rs/src/web.rs), not to a server. After the
// page has loaded nothing more is fetched. How to build: engine-rs/web/README.txt.
//
// Address options, for checks: seed=N (the game's seed), level=fast|rookie|full, noclock=1 (the computer's
// search ends on its counts, so a game can be played again move for move), auto=1 (the page plays your seat too,
// picking by a fixed rule from the seed), games=N (with auto: play N games, seeds seed..seed+N-1).

const options = new URLSearchParams(location.search);
const level = options.get("level") || "fast";
const noClock = options.get("noclock") === "1";
const auto = options.get("auto") === "1";
const el = (id) => document.getElementById(id);

let wasm = null;
let nextId = 1;
let game = null;
let seen = 0;
const names = new Map();
const labels = new Map();
// what a check reads: every request line with the digest after it, and how long things took
const record = { lines: [], digests: [], replies: [], aiMs: [], loadMs: 0, results: [], error: null };

function bytesIn(text) {
  const bytes = new TextEncoder().encode(text);
  const ptr = wasm.gl_alloc(bytes.length);
  new Uint8Array(wasm.memory.buffer, ptr, bytes.length).set(bytes);
  return [ptr, bytes.length];
}

function textOut(ptr) {
  return new TextDecoder().decode(new Uint8Array(wasm.memory.buffer, ptr, wasm.gl_reply_len()));
}

function digest(id) {
  const [ptr, len] = bytesIn(id);
  const out = textOut(wasm.gl_digest(ptr, len));
  wasm.gl_free(ptr, len);
  return out;
}

function ask(op, params) {
  const line = JSON.stringify({ id: nextId++, op, ...params });
  const [ptr, len] = bytesIn(line);
  const started = performance.now();
  const text = textOut(wasm.gl_request(ptr, len));
  const took = performance.now() - started;
  wasm.gl_free(ptr, len);
  const reply = JSON.parse(text);
  if (op === "ai" && reply.ok) record.aiMs.push(took / Math.max(1, reply.result.played));
  if (auto) {
    record.lines.push(line);
    record.replies.push(text);
    record.digests.push(digest((params && params.game) || (reply.ok && reply.result.game) || ""));
  }
  if (!reply.ok) throw new Error(`${reply.error.code}: ${reply.error.message}`);
  return reply.result;
}

function nameOf(number) {
  if (!number) return "a hidden card";
  if (!names.has(number)) names.set(number, ask("cards", { numbers: [number] }).cards[0].name);
  return names.get(number);
}

function card(c, extra) {
  const bits = [nameOf(c.number)];
  if (c.power !== undefined) bits.push(`${c.power} power`);
  if (c.don && c.don.length) bits.push(`${c.don.length} DON!!`);
  if (c.rested) bits.push("rested");
  if (extra) bits.push(extra);
  labels.set(c.id, nameOf(c.number));
  return bits.join(", ");
}

function side(s, box) {
  const rows = [
    `Life ${s.life_count} · hand ${s.hand_count} · deck ${s.deck_count} · DON!! ${s.don_active} active, ${s.don_rested} rested`,
    `Leader: ${card(s.leader)}`,
    `Characters: ${s.character_area.map((c) => card(c)).join("; ") || "none"}`,
  ];
  if (s.stage_area.length) rows.push(`Stage: ${s.stage_area.map((c) => card(c)).join("; ")}`);
  if (s.hand) rows.push(`Hand: ${s.hand.map((c) => card(c, `cost ${c.cost}`)).join("; ") || "empty"}`);
  box.replaceChildren(...rows.map((text) => Object.assign(document.createElement("div"), { className: "row", textContent: text })));
}

const who = (id) => labels.get(id) || "a card";

function choiceText(c) {
  const plain = {
    go_first: "Go first", go_second: "Go second", keep_hand: "Keep this hand", redraw_hand: "Draw a new hand",
    end_turn: "End the turn", no_block: "Do not block", no_counter: "No more counters", yes: "Yes", no: "No",
    use_trigger: "Use the Trigger", skip_trigger: "Do not use the Trigger",
  }[c.do];
  if (plain) return plain;
  if (c.do === "play_card") return `Play ${nameOf(c.number)} (cost ${c.cost})`;
  if (c.do === "give_don") return `Give 1 DON!! to ${who(c.card)}`;
  if (c.do === "attack") return `Attack with ${who(c.card)}: ${who(c.target)}`;
  if (c.do === "block") return `Block with ${who(c.card)}`;
  if (c.do === "counter") return `Counter with ${nameOf(c.number)} (+${c.counter})`;
  if (c.do === "activate_effect") return `Use ${nameOf(c.number)}: ${c.text}`;
  if (c.do === "pick_cards") return c.cards.length ? `Choose ${c.cards.map(who).join(", ")}` : "Choose none";
  if (c.do === "pick_number") return `Choose ${c.value}`;
  if (c.do === "pick_modes") return `Option ${c.modes.map((m) => m + 1).join(" and ")}`;
  if (c.do === "top_or_bottom") return `Top: ${c.top.map(who).join(", ") || "none"}. Bottom: ${c.bottom.map(who).join(", ") || "none"}`;
  if (c.do === "order") return `In this order: ${c.order.map((x) => (typeof x === "number" ? who(x) : x)).join(", ")}`;
  return c.do.replaceAll("_", " ");
}

function eventText(e) {
  const seat = e.seat === 1 ? "You" : "The computer";
  const of = (c) => (c && c.number ? nameOf(c.number) : "a card");
  switch (e.kind) {
    case "turn_started": return `— Turn ${e.turn}: ${e.seat === 1 ? "yours" : "the computer's"} —`;
    case "card_played": return `${seat} played ${of(e.card)}.`;
    case "event_activated": return `${seat} used ${of(e.card)}.`;
    case "attack_declared": return `${seat} attacked ${who(e.target)} with ${who(e.attacker)}.`;
    case "block_declared": return `${seat} blocked with ${who(e.blocker)}.`;
    case "counter_used": return `${seat} countered: +${e.power}.`;
    case "knocked_out": return `${of(e.card)} was K.O.'d.`;
    case "life_lost": return `${seat} lost a Life card (${e.life_count} left).`;
    case "trigger_activated": return `${seat} used the Trigger of ${of(e.card)}.`;
    case "game_over": return e.winner === 1 ? "You won." : e.winner === 2 ? "The computer won." : "A draw.";
    default: return null;
  }
}

function tell(events) {
  const lines = events.map(eventText).filter(Boolean);
  if (!lines.length) return;
  const log = el("log");
  log.textContent += `${lines.join("\n")}\n`;
  log.scrollTop = log.scrollHeight;
}

// The page's own seat when auto=1: a fixed rule from the seed, so the same game can be played anywhere.
let pickState = 1;
function autoPick(count) {
  pickState = (Math.imul(pickState, 1103515245) + 12345) >>> 0;
  return (pickState >>> 8) % count;
}

function refresh() {
  let d = ask("decision", { game, seat: 1 });
  while (d.kind === "waiting") {
    ask("ai", { game, level, repeat: true });
    d = ask("decision", { game, seat: 1 });
  }
  const view = ask("view", { game, seat: 1 });
  labels.clear();
  side(view.opponent, el("opponent"));
  side(view.you, el("you"));
  const news = ask("events", { game, seat: 1, since: seen });
  seen = news.seq;
  tell(news.events);
  const box = el("choices");
  box.replaceChildren();
  if (d.kind === "game_over") {
    el("status").textContent = d.result.winner === 1 ? "You won." : d.result.winner === 2 ? "The computer won." : "A draw.";
    el("again").hidden = false;
    return null;
  }
  el("status").textContent = `Turn ${view.turn}. ${d.text || `Your move: ${d.kind.replaceAll("_", " ")}`}`;
  for (const c of d.choices) {
    const button = document.createElement("button");
    button.textContent = choiceText(c);
    button.onclick = () => {
      ask("act", { game, seat: 1, choice: c.n, decision: d.decision });
      refresh();
    };
    box.append(button);
  }
  return d;
}

function begin(seed) {
  el("again").hidden = true;
  el("log").textContent = "";
  seen = 0;
  pickState = seed >>> 0 || 1;
  // The computer's seat is sealed, as the game's own solo host seals it (browser/gui.py): what it is asked never tells its hand.
  game = ask("start", { decks: ["ST-01", "ST-02"], seats: ["human", "ai"], sealed: [2], seed, first: null }).game;
  return refresh();
}

function playAlone(seed) {
  let d = begin(seed);
  while (d) {
    ask("act", { game, seat: 1, choice: autoPick(d.choices.length), decision: d.decision });
    d = refresh();
  }
  record.results.push({ seed, game, digest: digest(game), status: el("status").textContent });
  ask("end", { game });
}

// A gzip file's contents. A server that says the file is gzip-encoded has the browser unpack it already.
async function gunzipped(response) {
  const bytes = await response.arrayBuffer();
  const head = new Uint8Array(bytes, 0, 2);
  if (head[0] !== 0x1f || head[1] !== 0x8b) return bytes;
  return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
}

async function load() {
  const started = performance.now();
  const imports = { env: { gl_now: () => (noClock ? 0 : performance.now() / 1000) } };
  const [bytes, bundle] = await Promise.all([
    fetch("grandline_engine.wasm.gz").then(gunzipped),
    fetch("engine.json.gz").then(gunzipped).then((b) => new TextDecoder().decode(b)),
  ]);
  wasm = (await WebAssembly.instantiate(bytes, imports)).instance.exports;
  const [ptr, len] = bytesIn(bundle);
  if (!wasm.gl_load(ptr, len)) throw new Error("the engine did not accept its card data");
  wasm.gl_free(ptr, len);
  ask("hello", {});
  record.loadMs = performance.now() - started;
  const seed = Number(options.get("seed")) || (crypto.getRandomValues(new Uint32Array(1))[0] % 2147483647) + 1;
  el("again").onclick = () => begin((crypto.getRandomValues(new Uint32Array(1))[0] % 2147483647) + 1);
  if (!auto) {
    begin(seed);
    return;
  }
  const games = options.has("games") ? Number(options.get("games")) : 1;
  for (let k = 0; k < games; k++) playAlone(seed + k);
}

window.grandline = { record, memory: () => (wasm ? wasm.memory.buffer.byteLength : 0), done: false };
load().catch((e) => {
  record.error = String(e && e.stack ? e.stack : e);
  el("status").textContent = `Could not go on: ${e.message}`;
}).finally(() => {
  window.grandline.done = true;
});
