// Renderer probe: the stress scene (static table + 200 moving cards) on one backend,
// 2 s warm-up then 10 s of rAF intervals, written as JSON. Chooses the renderer; not the bench.
import { Application, Assets, Container, Sprite, Texture, TilingSprite, type Renderer } from "pixi.js";
import { finish, type RunConfig } from "./config";
import { ALL_IMAGES, CARD_IDS, CARD_RATIO, DON_ROW, FIELD, HAND, LEADER, TILE_SCALE, GROUND_URL, cardUrl, donX, fieldX, handPose } from "./layout";
import { makeMovers, moverPose, STRESS_W, type MoverPose } from "./stress";
import { summarize } from "./stats";

const stage = (s: string) => { (globalThis as { glStage?: string }).glStage = s; };

type Static = { id: string; x: number; y: number; w: number; rot: number };

function staticTable(): Static[] {
  const out: Static[] = [];
  out.push({ id: CARD_IDS[0], x: LEADER.ours.x, y: LEADER.ours.y, w: LEADER.w, rot: 0 });
  out.push({ id: CARD_IDS[17], x: LEADER.theirs.x, y: LEADER.theirs.y, w: LEADER.w, rot: 0 });
  for (let i = 0; i < FIELD.n; i++) {
    out.push({ id: CARD_IDS[18 + i], x: fieldX(i), y: FIELD.yTheirs, w: FIELD.w, rot: 0 });
    out.push({ id: CARD_IDS[1 + i], x: fieldX(i), y: FIELD.yOurs, w: FIELD.w, rot: 0 });
  }
  for (let i = 0; i < DON_ROW.n; i++) out.push({ id: "DON", x: donX(i), y: DON_ROW.y, w: DON_ROW.w, rot: 0 });
  for (let i = 0; i < HAND.n; i++) {
    const p = handPose(i, HAND.n);
    out.push({ id: CARD_IDS[6 + i], x: p.x, y: p.y, w: HAND.w, rot: p.rot });
  }
  return out;
}

export async function runProbe(cfg: RunConfig): Promise<void> {
  const kind = cfg.probe ?? "webgl";
  const movers = makeMovers();
  const pose: MoverPose = { x: 0, y: 0, rot: 0, scale: 1 };
  let update: (t: number) => void;
  let rendererName = kind;

  if (kind === "css") {
    const root = document.createElement("div");
    root.style.cssText =
      "position:fixed;inset:0;overflow:hidden;background:url(/wall_timber.png) repeat;background-size:" +
      1500 * TILE_SCALE + "px " + 1080 * TILE_SCALE + "px;";
    document.body.appendChild(root);
    const mk = (id: string, w: number) => {
      const img = new Image();
      img.src = cardUrl(id);
      img.draggable = false;
      img.style.cssText = `position:absolute;left:0;top:0;width:${w}px;height:${w * CARD_RATIO}px;transform-origin:50% 50%;will-change:transform;`;
      root.appendChild(img);
      return img;
    };
    for (const s of staticTable()) {
      const img = mk(s.id, s.w);
      img.style.transform = `translate3d(${s.x - s.w / 2}px,${s.y - (s.w * CARD_RATIO) / 2}px,0) rotate(${s.rot}rad)`;
    }
    const imgs = movers.map((m) => mk(m.img, STRESS_W));
    await Promise.all([...root.querySelectorAll("img")].map((i) => (i as HTMLImageElement).decode().catch(() => {})));
    const hw = STRESS_W / 2, hh = (STRESS_W * CARD_RATIO) / 2;
    update = (t) => {
      for (let i = 0; i < movers.length; i++) {
        moverPose(movers[i], t, pose);
        imgs[i].style.transform = `translate3d(${pose.x - hw}px,${pose.y - hh}px,0) rotate(${pose.rot}rad) scale(${pose.scale})`;
      }
    };
    rendererName = "CSS transforms (DOM img, composited layers)";
  } else {
    stage("pixi init");
    const app = new Application();
    await app.init({
      preference: kind === "webgpu" ? ["webgpu"] : ["webgl"],
      resizeTo: window,
      antialias: true,
      autoDensity: true,
      resolution: window.devicePixelRatio,
      autoStart: false,
      background: 0x1c2430,
    });
    document.body.appendChild(app.canvas);
    stage("assets");
    const urls = [...ALL_IMAGES.map(cardUrl), GROUND_URL];
    await Assets.load(urls.map((src) => ({ src, data: { autoGenerateMipmaps: true } })));
    const tex = (id: string) => Texture.from(cardUrl(id));
    const ground = new TilingSprite({ texture: Texture.from(GROUND_URL), width: 4000, height: 3000 });
    ground.tileScale.set(TILE_SCALE);
    app.stage.addChild(ground);
    for (const s of staticTable()) {
      const sp = new Sprite(tex(s.id));
      sp.anchor.set(0.5);
      sp.width = s.w; sp.height = s.w * CARD_RATIO;
      sp.position.set(s.x, s.y); sp.rotation = s.rot;
      app.stage.addChild(sp);
    }
    const layer = new Container();
    app.stage.addChild(layer);
    const sprites = movers.map((m) => {
      const sp = new Sprite(tex(m.img));
      sp.anchor.set(0.5);
      layer.addChild(sp);
      return sp;
    });
    const sx = sprites.map((s) => STRESS_W / s.texture.width);
    const sy = sprites.map((s) => (STRESS_W * CARD_RATIO) / s.texture.height);
    update = (t) => {
      for (let i = 0; i < movers.length; i++) {
        moverPose(movers[i], t, pose);
        const sp = sprites[i];
        sp.position.set(pose.x, pose.y);
        sp.rotation = pose.rot;
        sp.scale.set(sx[i] * pose.scale, sy[i] * pose.scale);
      }
      app.render();
    };
    rendererName = `PixiJS ${(app.renderer as Renderer).name}`;
  }

  stage("loop");
  const deltas: number[] = [];
  let t0 = -1, last = -1;
  await new Promise<void>((resolve) => {
    const loop = (ts: number) => {
      if (t0 < 0) t0 = ts;
      const t = (ts - t0) / 1000;
      const d = (globalThis as unknown as { glDebug: { renders: number; lastT: number } }).glDebug;
      d.lastT = t;
      update(t);
      d.renders++;
      if (last >= 0 && t > 2) deltas.push(ts - last);
      last = ts;
      if (t < 12) requestAnimationFrame(loop);
      else resolve();
    };
    requestAnimationFrame(loop);
  });
  const hz = cfg.display_hz > 0 ? cfg.display_hz : 60;
  let step = Infinity, prev = performance.now();
  for (let i = 0; i < 200000; i++) {
    const n = performance.now();
    if (n > prev) { step = Math.min(step, n - prev); prev = n; }
  }
  const result = { probe: kind, renderer: rendererName, isolated: self.crossOriginIsolated, timer_step_ms: step, display_hz: hz, dpr: window.devicePixelRatio, stress: summarize(deltas, 1.5 * (1000 / hz)) };
  if (cfg.out) await finish(cfg.out, JSON.stringify(result, null, 2));
}
