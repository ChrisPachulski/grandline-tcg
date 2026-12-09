// How the screens reach the engine: the Tauri shell (a child process the shell owns) or, in an
// ordinary browser, the development bridge (a WebSocket to serve.py's stdio). Both carry the engine's
// JSON lines unchanged; the shell or bridge also serves card faces and thumbnails, holds the settings and
// keeps the player's saved decks (a JSON text whose shape the screens own).
import { Channel, convertFileSrc, invoke } from "@tauri-apps/api/core";

export interface Settings {
  python: string;     // the interpreter that runs the engine
  engine: string;     // serve.py
  cards: string;      // the card image folder (<card number>.jpg)
  editable: boolean;  // the shell can save them; the bridge takes them from its command line
}

export interface LineChannel {
  open(onLine: (line: string) => void, onClose: (why: string) => void): Promise<void>;
  send(line: string): void;
  close(): Promise<void>;
}

export interface Transport extends LineChannel {
  readonly kind: "app" | "browser";
  connectTable(host: string, port: number): LineChannel;
  cardUrl(file: string): string;
  thumbUrl(file: string): string;  // the 300-wide copy of a face, for grids
  cardFiles(): Promise<string[]>;  // the file names in the card image folder
  loadDecks(): Promise<string>;    // the saved decks as JSON text ("[]" when none)
  saveDecks(text: string): Promise<void>;
  settings(): Promise<Settings>;
  saveSettings(s: Settings): Promise<void>;
  quit(): Promise<void>;
}

export const DEFAULT_TABLE_PORT = 1432;

export function parseHostPort(input: string, defaultPort = DEFAULT_TABLE_PORT): { host: string; port: number } | null {
  const trimmed = input.trim();
  if (!trimmed) return null;
  let host = "";
  let portText: string | null = null;
  if (trimmed.startsWith("[")) {
    const end = trimmed.indexOf("]");
    if (end < 0) return null;
    host = trimmed.slice(1, end);
    const rest = trimmed.slice(end + 1);
    if (rest.startsWith(":")) portText = rest.slice(1);
    else if (rest.length > 0) return null;
  } else {
    const colon = trimmed.lastIndexOf(":");
    if (colon >= 0) {
      host = trimmed.slice(0, colon);
      portText = trimmed.slice(colon + 1);
    } else {
      host = trimmed;
    }
  }
  if (!host) return null;
  const port = portText === null ? defaultPort : Number(portText);
  if (!Number.isInteger(port) || port < 1 || port > 65535) return null;
  return { host, port };
}

type ShellMsg = { kind: "line"; line: string } | { kind: "exit"; code: number | null; log: string };

export const inShell = (): boolean => "__TAURI_INTERNALS__" in window;

class ShellTransport implements Transport {
  readonly kind = "app";
  private sendChain: Promise<unknown> = Promise.resolve();
  async open(onLine: (line: string) => void, onClose: (why: string) => void): Promise<void> {
    const ch = new Channel<ShellMsg>();
    ch.onmessage = (m) => {
      if (m.kind === "line") onLine(m.line);
      else onClose(`the engine stopped (exit ${m.code ?? "signal"}); its log: ${m.log}`);
    };
    await invoke("engine_attach", { onMsg: ch });
  }
  send(line: string): void {
    // Chained so lines reach the engine's stdin in the order they were sent.
    this.sendChain = this.sendChain.then(() => invoke("engine_send", { line })).catch((e: unknown) => {
      console.error("engine_send failed", e);
    });
  }
  async close(): Promise<void> {
    await this.quit();
  }
  connectTable(host: string, port: number): LineChannel {
    let sendChain: Promise<unknown> = Promise.resolve();
    return {
      async open(onLine, onClose) {
        const ch = new Channel<ShellMsg>();
        ch.onmessage = (m) => {
          if (m.kind === "line") onLine(m.line);
          else onClose(m.log || "disconnected from host table");
        };
        await invoke("table_connect", { host, port, onMsg: ch });
      },
      send(line) {
        sendChain = sendChain.then(() => invoke("table_send", { line })).catch((e: unknown) => {
          console.error("table_send failed", e);
        });
      },
      async close() {
        await invoke("table_disconnect");
      },
    };
  }
  cardUrl(file: string): string {
    return convertFileSrc(file, "cards");
  }
  thumbUrl(file: string): string {
    return convertFileSrc("thumbs/" + file, "cards");
  }
  cardFiles(): Promise<string[]> {
    return invoke<string[]>("card_files");
  }
  loadDecks(): Promise<string> {
    return invoke<string>("decks_load");
  }
  async saveDecks(text: string): Promise<void> {
    await invoke("decks_save", { text });
  }
  settings(): Promise<Settings> {
    return invoke<Settings>("settings_get");
  }
  async saveSettings(s: Settings): Promise<void> {
    await invoke("settings_set", { settings: s });
  }
  async quit(): Promise<void> {
    await invoke("app_quit");
  }
}

class BridgeTransport implements Transport {
  readonly kind = "browser";
  private ws: WebSocket | null = null;
  open(onLine: (line: string) => void, onClose: (why: string) => void): Promise<void> {
    const url = new URL("/engine", location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(url.href);
    this.ws = ws;
    ws.onmessage = (e: MessageEvent<unknown>) => {
      if (typeof e.data === "string") onLine(e.data);
    };
    return new Promise((resolve, reject) => {
      ws.onopen = () => resolve();
      ws.onerror = () => reject(new Error("could not reach the bridge at " + url.href));
      ws.onclose = (e) => onClose(`the bridge closed the engine (${e.code} ${e.reason})`);
    });
  }
  send(line: string): void {
    this.ws?.send(line);
  }
  async close(): Promise<void> {
    await this.quit();
  }
  connectTable(host: string, port: number): LineChannel {
    let ws: WebSocket | null = null;
    return {
      open(onLine, onClose) {
        const url = new URL("/table", location.href);
        url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
        url.searchParams.set("host", host);
        url.searchParams.set("port", String(port));
        const sock = new WebSocket(url.href);
        ws = sock;
        sock.onmessage = (e: MessageEvent<unknown>) => {
          if (typeof e.data === "string") onLine(e.data);
        };
        return new Promise((resolve, reject) => {
          let opened = false;
          sock.onopen = () => { opened = true; resolve(); };
          sock.onerror = () => { if (!opened) reject(new Error(`could not connect to ${host}:${port}`)); };
          sock.onclose = (e) => {
            if (!opened) reject(new Error(e.reason || `could not connect to ${host}:${port}`));
            else onClose(e.reason || `host table closed (${e.code})`);
          };
        });
      },
      send(line) {
        ws?.send(line);
      },
      async close() {
        ws?.close(1000, "leave");
        ws = null;
      },
    };
  }
  cardUrl(file: string): string {
    return new URL("/cards/" + encodeURIComponent(file), location.href).href;
  }
  thumbUrl(file: string): string {
    return new URL("/cards/thumbs/" + encodeURIComponent(file), location.href).href;
  }
  async cardFiles(): Promise<string[]> {
    const r = await fetch(new URL("/cards/", location.href));
    return (await r.json()) as string[];
  }
  async loadDecks(): Promise<string> {
    const r = await fetch(new URL("/decks", location.href));
    if (!r.ok) throw new Error(`the bridge answered ${r.status}`);
    return r.text();
  }
  async saveDecks(text: string): Promise<void> {
    const r = await fetch(new URL("/decks", location.href), { method: "PUT", body: text });
    if (!r.ok) throw new Error("the bridge did not save the decks: " + (await r.text()));
  }
  async settings(): Promise<Settings> {
    const r = await fetch(new URL("/settings", location.href));
    const s = (await r.json()) as Omit<Settings, "editable">;
    return { ...s, editable: false };
  }
  async saveSettings(): Promise<void> {
    throw new Error("the bridge takes its settings from its command line");
  }
  async quit(): Promise<void> {
    this.ws?.close(1000, "quit");
    this.ws = null;
  }
}

export const makeTransport = (): Transport => (inShell() ? new ShellTransport() : new BridgeTransport());
