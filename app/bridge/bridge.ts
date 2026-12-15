// Development and test bridge: lets the same screens run in an ordinary browser. Serves the built app
// (dist/), the card image folder at /cards/ (thumbnails at /cards/thumbs/), the settings at /settings, the
// saved decks at /decks (GET and PUT, one JSON text), and a WebSocket at /engine that starts one serve.py
// per connection and relays its JSON lines both ways (one line per message).
// Usage: node bridge/bridge.ts [--port 1430] [--python PATH] [--engine PATH] [--cards DIR] [--dist DIR] [--decks FILE]
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { createReadStream, existsSync, mkdirSync, openSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { createConnection } from "node:net";
import { homedir, tmpdir } from "node:os";
import { basename, dirname, extname, join, normalize, resolve, sep } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { WebSocketServer, type WebSocket } from "ws";

const HERE = dirname(fileURLToPath(import.meta.url));
const APP = resolve(HERE, "..");
const arg = (name: string, fallback: string): string => {
  const i = process.argv.indexOf("--" + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
};
const PORT = Number(arg("port", process.env.GRANDLINE_BRIDGE_PORT ?? "1430"));
const PYTHONS = [join(homedir(), "anaconda3", "bin", "python3"), "/opt/homebrew/bin/python3", "/usr/local/bin/python3"];
const DEFAULT_PYTHON = PYTHONS.find((p) => existsSync(p)) ?? PYTHONS[0];
const SETTINGS = {
  python: arg("python", process.env.GRANDLINE_PYTHON ?? DEFAULT_PYTHON),
  engine: arg("engine", process.env.GRANDLINE_ENGINE ?? resolve(APP, "..", "engine", "serve.py")),
  cards: arg("cards", process.env.GRANDLINE_CARDS ?? join(homedir(), "grandline-game", "assets", "cards")),
};
const DIST = arg("dist", join(APP, "dist"));
// One folder per port for the engines' stderr, removed when the bridge stops.
const LOGS = join(tmpdir(), `grandline-bridge-${PORT}`);
mkdirSync(LOGS, { recursive: true });
// Saved decks live with the logs unless --decks names a file, so each bridge run starts with none.
const DECKS = arg("decks", process.env.GRANDLINE_DECKS ?? join(LOGS, "decks.json"));
let served = 0;

const TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".png": "image/png",
  ".jpg": "image/jpeg", ".ttf": "font/ttf", ".txt": "text/plain", ".json": "application/json", ".svg": "image/svg+xml",
};

function sendFile(path: string, res: import("node:http").ServerResponse): void {
  if (!existsSync(path) || !statSync(path).isFile()) {
    res.writeHead(404, { "content-type": "text/plain" }).end("not found");
    return;
  }
  res.writeHead(200, { "content-type": TYPES[extname(path)] ?? "application/octet-stream", "cache-control": "no-cache" });
  createReadStream(path).pipe(res);
}

const server = createServer((req, res) => {
  const url = new URL(req.url ?? "/", "http://localhost");
  if (url.pathname === "/settings") {
    res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(SETTINGS));
    return;
  }
  if (url.pathname === "/cards/") {
    const names = existsSync(SETTINGS.cards) ? readdirSync(SETTINGS.cards).filter((n) => /\.(jpg|png)$/i.test(n)) : [];
    res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(names));
    return;
  }
  if (url.pathname === "/decks" && req.method === "PUT") {
    let body = "";
    req.on("data", (d: Buffer) => { body += d.toString("utf8"); });
    req.on("end", () => {
      try {
        JSON.parse(body);
        writeFileSync(DECKS, body);
        res.writeHead(204).end();
      } catch (e) {
        res.writeHead(400, { "content-type": "text/plain" }).end("decks are not JSON: " + String(e));
      }
    });
    return;
  }
  if (url.pathname === "/decks") {
    res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" }).end(existsSync(DECKS) ? readFileSync(DECKS, "utf8") : "[]");
    return;
  }
  if (url.pathname.startsWith("/cards/thumbs/")) {
    const name = basename(decodeURIComponent(url.pathname.slice(14)));
    const thumb = join(SETTINGS.cards, "thumbs", name);
    sendFile(existsSync(thumb) ? thumb : join(SETTINGS.cards, name), res);
    return;
  }
  if (url.pathname.startsWith("/cards/")) {
    sendFile(join(SETTINGS.cards, basename(decodeURIComponent(url.pathname.slice(7)))), res);
    return;
  }
  const rel = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, "");
  const path = resolve(DIST, rel || "index.html");
  if (!path.startsWith(DIST + sep) && path !== DIST) {
    res.writeHead(403).end();
    return;
  }
  sendFile(existsSync(path) && statSync(path).isDirectory() ? join(path, "index.html") : path, res);
});

const engines = new Set<ChildProcessWithoutNullStreams>();
const wss = new WebSocketServer({ noServer: true });
server.on("upgrade", (req, socket, head) => {
  const url = new URL(req.url ?? "/", "http://localhost");
  if (url.pathname === "/engine") {
    wss.handleUpgrade(req, socket, head, (ws) => attach(ws));
    return;
  }
  if (url.pathname === "/table") {
    const host = (url.searchParams.get("host") ?? "").trim();
    const port = Number(url.searchParams.get("port") ?? "");
    if (!host || !Number.isInteger(port) || port < 1 || port > 65535) {
      socket.destroy();
      return;
    }
    wss.handleUpgrade(req, socket, head, (ws) => attachTable(ws, host, port));
    return;
  }
  socket.destroy();
});

function attachTable(ws: WebSocket, host: string, port: number): void {
  const tcp = createConnection({ host, port });
  let buf = "";
  tcp.setEncoding("utf8");
  tcp.on("data", (chunk: string) => {
    buf += chunk;
    for (;;) {
      const idx = buf.indexOf("\n");
      if (idx < 0) break;
      const line = buf.slice(0, idx);
      buf = buf.slice(idx + 1);
      if (line.trim() && ws.readyState === ws.OPEN) ws.send(line);
    }
  });
  tcp.on("error", (e) => {
    if (ws.readyState === ws.OPEN) ws.close(1011, `table connection error: ${e.message}`);
  });
  tcp.on("close", () => {
    if (ws.readyState === ws.OPEN) ws.close(1000, "host table closed");
  });
  ws.on("message", (data) => {
    const line = String(data).replace(/\n/g, " ");
    if (!tcp.destroyed && tcp.writable) tcp.write(line + "\n");
  });
  ws.on("close", () => {
    tcp.destroy();
  });
}

function attach(ws: WebSocket): void {
  const log = join(LOGS, `serve-${++served}.log`);
  const child = spawn(SETTINGS.python, [SETTINGS.engine], {
    stdio: ["pipe", "pipe", openSync(log, "w")],
    env: { GRANDLINE_SKIP_CHECKS: "1", ...process.env },
  }) as unknown as ChildProcessWithoutNullStreams;
  engines.add(child);
  const lines = createInterface({ input: child.stdout });
  lines.on("line", (line) => {
    if (ws.readyState === ws.OPEN) ws.send(line);
  });
  child.on("exit", (code) => {
    engines.delete(child);
    if (ws.readyState === ws.OPEN) ws.close(1011, `engine exited ${code ?? "by signal"}; log ${log}`);
  });
  child.on("error", (e) => {
    if (ws.readyState === ws.OPEN) ws.close(1011, "could not start the engine: " + e.message);
  });
  ws.on("message", (data) => {
    const line = String(data).replace(/\n/g, " ");
    if (child.stdin.writable) child.stdin.write(line + "\n");
  });
  ws.on("close", () => {
    // Closing stdin ends serve.py (exit 0); a stuck one is killed.
    child.stdin.end();
    const t = setTimeout(() => child.kill("SIGKILL"), 3000);
    child.once("exit", () => clearTimeout(t));
  });
}

function shutdown(): void {
  for (const c of engines) {
    c.stdin.end();
    c.kill("SIGTERM");
  }
  wss.close();
  setTimeout(() => rmSync(LOGS, { recursive: true, force: true }), 500);
  server.close(() => setTimeout(() => process.exit(0), 600));
  setTimeout(() => process.exit(0), 2000).unref();
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

server.listen(PORT, "127.0.0.1", () => {
  console.log(`grandline bridge on http://127.0.0.1:${PORT} (engine ${SETTINGS.engine}, cards ${SETTINGS.cards}, logs ${LOGS})`);
});
