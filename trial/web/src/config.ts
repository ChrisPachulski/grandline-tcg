import { invoke } from "@tauri-apps/api/core";

export type RunConfig = {
  bench: boolean;
  out: string | null;
  probe: string | null;
  shot: string | null;
  shot_at_ms: number;
  diag: string | null;
  display_hz: number;
  process_start_epoch_ms: number;
};

export async function loadConfig(): Promise<RunConfig> {
  try {
    return await invoke<RunConfig>("run_config");
  } catch {
    // Plain browser (vite dev without the shell): interactive, no bench.
    return { bench: false, out: null, probe: null, shot: null, shot_at_ms: -1, diag: null, display_hz: 0, process_start_epoch_ms: performance.timeOrigin };
  }
}

export async function finish(path: string, json: string): Promise<void> {
  await invoke("finish", { path, json });
}

export async function save(path: string, json: string): Promise<void> {
  await invoke("save", { path, json });
}

// Sizes the window so the viewport is 1440 x 900 points; resolves once the page sees it.
export async function fitViewport(w: number, h: number): Promise<void> {
  if (innerWidth === w && innerHeight === h) return;
  try {
    await invoke("fit_viewport", { w, h, seenW: innerWidth, seenH: innerHeight });
  } catch {
    return;
  }
  const t0 = performance.now();
  while ((innerWidth !== w || innerHeight !== h) && performance.now() - t0 < 500) {
    await new Promise((r) => setTimeout(r, 10));
  }
}

export async function savePng(path: string, dataUrl: string, quit: boolean): Promise<void> {
  await invoke("save_png", { path, b64: dataUrl, quit });
}
