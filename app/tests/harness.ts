// Shared by the browser tests: the page's test hook, a seeded random, the way from the front screen to Play,
// and a direct line to an engine of the test's own (through the bridge) to compute what the screens must show.
import type { Page } from "@playwright/test";
import WebSocket from "ws";

export interface Offer { label: string; x: number; y: number; where: "table" | "panel" }

export const hookEval = <H, T>(page: Page, f: (h: H) => T): Promise<T> =>
  page.evaluate(`(${f.toString()})(globalThis.grandline)`) as Promise<T>;

export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// The front screen leads to Play (the deck pick, #start), where the duel's choices and Start are.
export async function openPlay(page: Page): Promise<void> {
  if (await page.isVisible("#start")) return;
  if (!(await page.isVisible("#home"))) await page.keyboard.press("Escape");
  await page.click("#go-play");
  await page.waitForSelector("#start:not([hidden])");
}

// Sends requests to a fresh engine through the bridge's /engine socket and returns the results in order.
export async function engineAsk(base: string, requests: Record<string, unknown>[]): Promise<unknown[]> {
  const url = new URL("/engine", base);
  url.protocol = "ws:";
  const ws = new WebSocket(url.href);
  await new Promise<void>((resolve, reject) => {
    ws.once("open", () => resolve());
    ws.once("error", reject);
  });
  const results: unknown[] = [];
  const done = new Promise<void>((resolve, reject) => {
    ws.on("message", (data) => {
      const reply = JSON.parse(String(data)) as { id: number; ok: boolean; result?: unknown; error?: { message: string } };
      if (!reply.ok) reject(new Error(reply.error?.message ?? "engine error"));
      results[reply.id - 1] = reply.result;
      if (results.filter((r) => r !== undefined).length === requests.length) resolve();
    });
  });
  requests.forEach((r, i) => ws.send(JSON.stringify({ id: i + 1, ...r })));
  await done;
  ws.close();
  return results;
}

// Sits between the page and its engine (Playwright routeWebSocket): replies to requests a named hold picks
// are kept back until that hold is released, so a test can make the engine slow at one exact step. Set up
// before the page loads; it serves every engine connection the page opens.
export interface EngineTap {
  hold(name: string, pick: (op: string, previousOp: string) => boolean): void;
  release(name: string): void;
  held(name: string): number;
  ops: string[];
}
export async function tapEngine(page: Page): Promise<EngineTap> {
  const holds = new Map<string, { pick: (op: string, prev: string) => boolean; kept: string[]; ids: Set<number>; armed: boolean }>();
  const ops: string[] = [];
  let send: ((m: string) => void) | null = null;
  await page.routeWebSocket(/\/engine$/, (ws) => {
    const server = ws.connectToServer();
    send = (m) => ws.send(m);
    ws.onMessage((m) => {
      const req = JSON.parse(String(m)) as { id: number; op: string };
      const prev = ops[ops.length - 1] ?? "";
      ops.push(req.op);
      for (const h of holds.values()) if (h.armed && h.pick(req.op, prev)) h.ids.add(req.id);
      server.send(m);
    });
    server.onMessage((m) => {
      const id = (JSON.parse(String(m)) as { id: number }).id;
      for (const h of holds.values()) {
        if (h.ids.has(id)) {
          h.kept.push(String(m));
          return;
        }
      }
      ws.send(m);
    });
  });
  return {
    ops,
    hold(name, pick) { holds.set(name, { pick, kept: [], ids: new Set(), armed: true }); },
    release(name) {
      const h = holds.get(name);
      if (!h) return;
      h.armed = false;
      h.ids.clear();
      for (const m of h.kept.splice(0)) send?.(m);
    },
    held(name) { return holds.get(name)?.kept.length ?? 0; },
  };
}

export interface Listed {
  number: string; name: string; category: string; colors: string[]; cost: number | null; power: number | null;
  types: string[]; effect: string | null; set: string | null; banned: boolean; copy_limit: number | null;
}
