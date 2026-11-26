import { finish, fitViewport, loadConfig } from "./config";
import { runProbe } from "./probe";
import { runApp } from "./app";
import { Assets } from "pixi.js";

const dbg = { renders: 0, lastT: -1, marks: {} as Record<string, number> };
dbg.marks.script = performance.now();
(globalThis as { glDebug?: typeof dbg }).glDebug = dbg;
const cfg = await loadConfig();
dbg.marks.config = performance.now();
await fitViewport(1440, 900);
dbg.marks.fit = performance.now();
// A failed or stuck scripted run writes its error instead of hanging the orchestrator.
let failed = false;
const fail = (msg: string) => {
  if (failed || !cfg.out || !(cfg.bench || cfg.probe)) return;
  failed = true;
  void finish(cfg.out, JSON.stringify({ candidate: "web", error: msg, stage: (globalThis as { glStage?: string }).glStage, debug: dbg, now: performance.now(), visibility: document.visibilityState }));
};
window.addEventListener("error", (e) => fail(String(e.message)));
window.addEventListener("unhandledrejection", (e) => fail(String(e.reason)));
if (cfg.bench || cfg.probe) setTimeout(() => fail("watchdog: no result after 40 s"), 40000);

// Card images: fetched on the page (tauri:// scheme; a Pixi worker's own fetch cannot reach it)
// and decoded off the main thread with createImageBitmap.
await Assets.init({ preferences: { preferWorkers: false, preferCreateImageBitmap: true } });
try {
  if (cfg.probe) await runProbe(cfg);
  else await runApp(cfg);
} catch (e) {
  fail(String(e));
}
