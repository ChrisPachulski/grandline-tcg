"use strict";
// A solo game against the AI with the rules engine running in this page: the same request and reply lines as
// engine/serve.py, sent to the WebAssembly build instead of a server. Build steps: engine-rs/web/README.txt.

let wasm = null;
let nextId = 1;
let game = null;
const names = new Map();

function bytesIn(text) {
  const bytes = new TextEncoder().encode(text);
  const ptr = wasm.gl_alloc(bytes.length);
  new Uint8Array(wasm.memory.buffer, ptr, bytes.length).set(bytes);
  return [ptr, bytes.length];
}

function ask(op, params) {
  const [ptr, len] = bytesIn(JSON.stringify({ id: nextId++, op, ...params }));
  const out = wasm.gl_request(ptr, len);
  const text = new TextDecoder().decode(new Uint8Array(wasm.memory.buffer, out, wasm.gl_reply_len()));
  wasm.gl_free(ptr, len);
  const reply = JSON.parse(text);
  if (!reply.ok) throw new Error(`${reply.error.code}: ${reply.error.message}`);
  return reply.result;
}

function nameOf(number) {
  if (!number) return "a hidden card";
  if (!names.has(number)) names.set(number, ask("cards", { numbers: [number] }).cards[0].name);
  return `${names.get(number)} (${number})`;
}

function side(s, label) {
  const row = (c) => `${nameOf(c.number)}${c.power === undefined ? "" : ` ${c.power}`}${c.rested ? " rested" : ""}`;
  return `${label}: Life ${s.life_count}, hand ${s.hand_count}, deck ${s.deck_count}, DON!! ${s.don_active} active\n` +
    `  Leader ${row(s.leader)}\n  Characters: ${s.character_area.map(row).join("; ") || "none"}\n` +
    (s.hand ? `  Hand: ${s.hand.map((c) => `${nameOf(c.number)} cost ${c.cost}`).join("; ")}\n` : "");
}

function choiceText(c) {
  const rest = Object.entries(c).filter(([k]) => k !== "n" && k !== "do" && k !== "text")
    .map(([k, v]) => `${k} ${k === "number" ? nameOf(v) : JSON.stringify(v)}`).join(", ");
  return `${c.do.replaceAll("_", " ")}${rest ? `: ${rest}` : ""}${c.text ? ` — ${c.text}` : ""}`;
}

function show() {
  let d = ask("decision", { game, seat: 1 });
  while (d.kind === "waiting") {
    ask("ai", { game, level: "fast", repeat: true });
    d = ask("decision", { game, seat: 1 });
  }
  const v = ask("view", { game, seat: 1 });
  document.getElementById("table").textContent =
    `Turn ${v.turn}, ${v.phase} phase, seat ${v.active_seat} to play\n` + side(v.opponent, "AI") + side(v.you, "You");
  const box = document.getElementById("choices");
  box.replaceChildren();
  if (d.kind === "game_over") {
    document.getElementById("status").textContent = d.result.winner === 1 ? "You won." : "The AI won.";
    return;
  }
  document.getElementById("status").textContent = `Your decision: ${d.kind.replaceAll("_", " ")}${d.text ? ` — ${d.text}` : ""}`;
  for (const c of d.choices) {
    const b = document.createElement("button");
    b.textContent = choiceText(c);
    b.onclick = () => {
      ask("act", { game, seat: 1, choice: c.n, decision: d.decision });
      show();
    };
    box.append(b);
  }
}

async function begin() {
  const [module, bundle] = await Promise.all([
    WebAssembly.instantiateStreaming(fetch("grandline_engine.wasm"), {}),
    fetch("engine.json").then((r) => r.text()),
  ]);
  wasm = module.instance.exports;
  const [ptr, len] = bytesIn(bundle);
  if (!wasm.gl_load(ptr, len)) throw new Error("the engine did not accept engine.json");
  wasm.gl_free(ptr, len);
  const seed = crypto.getRandomValues(new Uint32Array(1))[0] % 2147483647 + 1;
  game = ask("start", { decks: ["ST-01", "ST-02"], seats: ["human", "ai"], seed, first: null }).game;
  show();
}

begin().catch((e) => {
  document.getElementById("status").textContent = `Could not start: ${e.message}`;
});
