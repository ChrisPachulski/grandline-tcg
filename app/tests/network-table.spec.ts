// End-to-end test of hosting a network table in the browser UI while a real TCP guest connects, sits,
// receives push notifications, and plays through mulligan and Main Phase turns against the host.
import { expect, test } from "@playwright/test";
import { createConnection, type Socket } from "node:net";
import { hookEval, openPlay, type Offer } from "./harness.ts";

interface NetHook {
  state: string;
  engineUp: boolean;
  catalogReady: boolean;
  tableView: { open: false } | { open: true; port: number; game: string | null; guest: { name: string; connected: boolean } | null };
  offers(): Offer[];
}

class TcpGuest {
  private readonly sock: Socket;
  private buf = "";
  private readonly waiters: ((msg: Record<string, unknown>) => void)[] = [];
  readonly notes: Record<string, unknown>[] = [];
  closed = false;

  constructor(sock: Socket) {
    this.sock = sock;
    sock.setEncoding("utf8");
    sock.on("data", (chunk: string) => {
      this.buf += chunk;
      for (;;) {
        const idx = this.buf.indexOf("\n");
        if (idx < 0) break;
        const line = this.buf.slice(0, idx).trim();
        this.buf = this.buf.slice(idx + 1);
        if (!line) continue;
        const msg = JSON.parse(line) as Record<string, unknown>;
        const next = this.waiters.shift();
        if (next) next(msg);
        else this.notes.push(msg);
      }
    });
    sock.on("close", () => { this.closed = true; });
  }

  static connect(port: number): Promise<TcpGuest> {
    return new Promise((resolve, reject) => {
      const sock = createConnection({ host: "127.0.0.1", port });
      sock.once("connect", () => resolve(new TcpGuest(sock)));
      sock.once("error", reject);
    });
  }

  private nextIncoming(): Promise<Record<string, unknown>> {
    return new Promise((resolve) => this.waiters.push(resolve));
  }

  async rpc(id: number, req: Record<string, unknown>): Promise<Record<string, unknown>> {
    this.sock.write(JSON.stringify({ id, ...req }) + "\n");
    for (;;) {
      const idx = this.notes.findIndex((m) => !("notify" in m) && m.id === id);
      if (idx >= 0) return this.notes.splice(idx, 1)[0];
      const msg = await this.nextIncoming();
      if (!("notify" in msg) && msg.id === id) return msg;
      this.notes.push(msg);
    }
  }

  async waitForNotify(kind: string, pred: (m: Record<string, unknown>) => boolean = () => true): Promise<Record<string, unknown>> {
    const idx = this.notes.findIndex((m) => m.notify === kind && pred(m));
    if (idx >= 0) return this.notes.splice(idx, 1)[0];
    for (;;) {
      const msg = await this.nextIncoming();
      if (msg.notify === kind && pred(msg)) return msg;
      this.notes.push(msg);
    }
  }

  close(): void {
    this.sock.destroy();
  }
}

test("host opens a network table in Play, TCP guest joins and plays through mulligan and turn 1", async ({ page }) => {
  test.setTimeout(45_000);
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));

  await page.goto("/?speed=0.08&local=1");
  await page.waitForFunction(() => (globalThis as { grandline?: NetHook }).grandline?.catalogReady === true, null, { timeout: 90_000 });
  await openPlay(page);
  await expect(page.locator("#table-open")).toBeEnabled();

  await page.click("#table-open");
  await expect(page.locator("#table-close")).toBeVisible();
  await expect(page.locator("#table-status")).toContainText("waiting for a guest");

  const opened = await hookEval<NetHook, NetHook["tableView"]>(page, (h) => h.tableView);
  expect(opened.open).toBe(true);
  if (!opened.open) throw new Error("table did not open");

  const guest = await TcpGuest.connect(opened.port);
  try {
    const sat = await guest.rpc(1, { op: "sit", name: "ZoroGuest", deck: "ST-02" });
    expect(sat.ok).toBe(true);

    // Host Play screen receives push notify: table and reveals Start table duel
    await expect(page.locator("#table-status")).toContainText("ZoroGuest");
    await expect(page.locator("#table-start")).toBeVisible();

    // Host sets deterministic seed + Host goes first and starts the table duel
    await page.fill("#seed-input", "7");
    await page.selectOption("#first", "me");
    await page.click("#table-start");

    const startedNote = await guest.waitForNotify("started");
    const gameId = String(startedNote.game);
    expect(startedNote.seat).toBe(2);

    // Host (seat 1) reaches mulligan in Chromium and keeps hand
    await page.waitForFunction(() => (globalThis as { grandline?: NetHook }).grandline?.state === "deciding", null, { timeout: 30_000 });
    const hostMull = await hookEval<NetHook, Offer[]>(page, (h) => h.offers());
    const keep = hostMull.find((o) => o.label === "Keep hand");
    expect(keep).toBeTruthy();
    if (!keep) throw new Error("Keep hand button missing");
    await page.mouse.click(keep.x, keep.y);

    // Guest receives notify: changed after seat 1's keep_hand (seq > 1) and keeps seat 2 hand over TCP
    const afterHostKeep = await guest.waitForNotify("changed", (m) => Number(m.seq ?? 0) > 1);
    const seqAfterHostKeep = Number(afterHostKeep.seq);
    const guestKeep = await guest.rpc(2, { op: "act", game: gameId, seat: 2, answer: { do: "keep_hand" } });
    expect(guestKeep.ok).toBe(true);
    const seqAfterGuestKeep = Number((guestKeep.result as { seq: number }).seq);

    // Host automatically wakes via notify: changed and reaches Main Phase (End turn offered)
    await page.waitForFunction(() => {
      const h = (globalThis as { grandline?: NetHook }).grandline;
      return h?.state === "deciding" && h.offers().some((o) => o.label === "End turn");
    }, null, { timeout: 20_000 });
    const hostMain = await hookEval<NetHook, Offer[]>(page, (h) => h.offers());
    const endTurn = hostMain.find((o) => o.label === "End turn");
    expect(endTurn).toBeTruthy();
    if (!endTurn) throw new Error("End turn button missing");
    await page.mouse.click(endTurn.x, endTurn.y);

    // Guest wakes via notify: changed (seq > seqAfterGuestKeep) and verifies seat 2 is now deciding Main Phase
    await guest.waitForNotify("changed", (m) => Number(m.seq ?? 0) > seqAfterGuestKeep);
    const guestDec = await guest.rpc(3, { op: "decision", game: gameId, seat: 2 });
    expect(guestDec.ok).toBe(true);
    expect((guestDec.result as { kind: string }).kind).toBe("main");
    expect(seqAfterHostKeep).toBeGreaterThan(1);

    // Host leaves the duel and closes the table; guest receives closed table notice
    await page.click("#leave");
    await expect(page.locator("#start")).toBeVisible();
    await page.click("#table-close");
    await expect(page.locator("#table-open")).toBeVisible();
    const closedNote = await guest.waitForNotify("table");
    expect((closedNote.table as { open: boolean }).open).toBe(false);
  } finally {
    guest.close();
  }

  expect(errors).toEqual([]);
});

test("two browser windows play each other via Host table and Join table", async ({ browser }) => {
  test.setTimeout(60_000);
  const hostCtx = await browser.newContext();
  const guestCtx = await browser.newContext();
  const hostPage = await hostCtx.newPage();
  const guestPage = await guestCtx.newPage();
  const errors: string[] = [];
  for (const [tag, p] of [["host", hostPage], ["guest", guestPage]] as const) {
    p.on("console", (m) => { if (m.type() === "error") errors.push(`${tag}: ${m.text()}`); });
    p.on("pageerror", (e) => errors.push(`${tag} pageerror: ${e.message}`));
  }

  try {
    await Promise.all([
      hostPage.goto("/?speed=0.08&local=1"),
      guestPage.goto("/?speed=0.08&local=1"),
    ]);
    await Promise.all([
      hostPage.waitForFunction(() => (globalThis as { grandline?: NetHook }).grandline?.catalogReady === true, null, { timeout: 30_000 }),
      guestPage.waitForFunction(() => (globalThis as { grandline?: NetHook }).grandline?.catalogReady === true, null, { timeout: 30_000 }),
    ]);
    await Promise.all([openPlay(hostPage), openPlay(guestPage)]);

    // Host opens a table on an ephemeral localhost port
    await hostPage.click("#table-open");
    await expect(hostPage.locator("#table-close")).toBeVisible();
    const opened = await hookEval<NetHook, NetHook["tableView"]>(hostPage, (h) => h.tableView);
    expect(opened.open).toBe(true);
    if (!opened.open) throw new Error("host table did not open");

    // Guest browser joins host's TCP table through the Play screen Join table control
    await guestPage.fill("#table-addr", `127.0.0.1:${opened.port}`);
    await guestPage.click("#table-join");
    await expect(guestPage.locator("#table-leave")).toBeVisible();
    await expect(guestPage.locator("#table-status")).toContainText("waiting for host to start");

    // Host sees Guest ready and starts the table duel
    await expect(hostPage.locator("#table-start")).toBeVisible();
    await hostPage.fill("#seed-input", "7");
    await hostPage.selectOption("#first", "me");
    await hostPage.click("#table-start");

    // Host keeps opening hand in Chromium #1
    await hostPage.waitForFunction(() => {
      const h = (globalThis as { grandline?: NetHook }).grandline;
      return h?.state === "deciding" && h.offers().some((o) => o.label === "Keep hand");
    }, null, { timeout: 20_000 });
    const hKeep = (await hookEval<NetHook, Offer[]>(hostPage, (h) => h.offers())).find((o) => o.label === "Keep hand");
    if (!hKeep) throw new Error("host Keep hand missing");
    await hostPage.mouse.click(hKeep.x, hKeep.y);

    // Guest automatically enters the duel and keeps opening hand in Chromium #2
    await guestPage.waitForFunction(() => {
      const h = (globalThis as { grandline?: NetHook }).grandline;
      return h?.state === "deciding" && h.offers().some((o) => o.label === "Keep hand");
    }, null, { timeout: 20_000 });
    const gKeep = (await hookEval<NetHook, Offer[]>(guestPage, (h) => h.offers())).find((o) => o.label === "Keep hand");
    if (!gKeep) throw new Error("guest Keep hand missing");
    await guestPage.mouse.click(gKeep.x, gKeep.y);

    // Host wakes in Main Phase (turn 1) and ends turn
    await hostPage.waitForFunction(() => {
      const h = (globalThis as { grandline?: NetHook }).grandline;
      return h?.state === "deciding" && h.offers().some((o) => o.label === "End turn");
    }, null, { timeout: 20_000 });
    const hEnd = (await hookEval<NetHook, Offer[]>(hostPage, (h) => h.offers())).find((o) => o.label === "End turn");
    if (!hEnd) throw new Error("host End turn missing");
    await hostPage.mouse.click(hEnd.x, hEnd.y);

    // Guest wakes in seat 2's Main Phase (turn 2) with End turn offered in Chromium #2
    await guestPage.waitForFunction(() => {
      const h = (globalThis as { grandline?: NetHook }).grandline;
      return h?.state === "deciding" && h.offers().some((o) => o.label === "End turn");
    }, null, { timeout: 20_000 });
    const gEnd = (await hookEval<NetHook, Offer[]>(guestPage, (h) => h.offers())).find((o) => o.label === "End turn");
    if (!gEnd) throw new Error("guest End turn missing");
    await guestPage.mouse.click(gEnd.x, gEnd.y);

    // Host leaves and closes the table; Guest returns to Play with Join table available again
    await hostPage.click("#leave");
    await expect(hostPage.locator("#start")).toBeVisible();
    await hostPage.click("#table-close");
    await expect(hostPage.locator("#table-open")).toBeVisible();
    await expect(guestPage.locator("#start")).toBeVisible();
    await expect(guestPage.locator("#table-join")).toBeVisible();
  } finally {
    await hostCtx.close();
    await guestCtx.close();
  }

  expect(errors).toEqual([]);
});
