// The duel slice on PixiJS (WebGPU in WKWebView). One rAF loop drives tweens, the bench
// script and rendering; the canvas is only re-rendered on frames where something changed.
import {
  Application, Assets, BitmapFont, BitmapText, Container, ImageSource, Rectangle, SmoothGraphics as Graphics, Sprite, Text,
  Texture, TilingSprite, VERSION,
  type TextStyleOptions,
} from "pixi.js";
import { finish, save, savePng, type RunConfig } from "./config";
import {
  ALL_IMAGES, CARD_IDS, CARD_RATIO, COLORS, DON_ROW, FIELD, HAND, LEADER, TILE_SCALE, GROUND_URL,
  cardUrl, donX, fieldX, handPose,
} from "./layout";
import { makeMovers, moverPose, STRESS_W, type MoverPose } from "./stress";
import { summarize } from "./stats";

// Chosen from the renderer probe (README "Renderer"): WebGPU through PixiJS; WebGL2 only where
// the system web view has no WebGPU (macOS before 26).
const RENDERER_PREFERENCE: ("webgl" | "webgpu")[] = ["webgpu", "webgl"];

type GPUDeviceLike = { queue: { onSubmittedWorkDone(): Promise<void> } };
type Ease = (u: number) => number;
const easeOut: Ease = (u) => 1 - (1 - u) ** 3;
const easeInOut: Ease = (u) => (u < 0.5 ? 4 * u * u * u : 1 - (-2 * u + 2) ** 3 / 2);
const linear: Ease = (u) => u;
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;

type Tween = { start: number; dur: number; ease: Ease; step: (k: number) => void; done?: () => void };

class Tweens {
  private map = new Map<string, Tween>();
  add(key: string, start: number, dur: number, ease: Ease, step: (k: number) => void, done?: () => void): void {
    this.map.set(key, { start, dur, ease, step, done });
  }
  cancel(prefix: string): void {
    for (const key of [...this.map.keys()]) if (key.startsWith(prefix)) this.map.delete(key);
  }
  get active(): boolean {
    return this.map.size > 0;
  }
  update(now: number): void {
    for (const [key, tw] of this.map) {
      if (now < tw.start) continue;
      const u = Math.min(1, (now - tw.start) / tw.dur);
      tw.step(tw.ease(u));
      if (u >= 1 && this.map.get(key) === tw) {
        this.map.delete(key);
        tw.done?.();
      }
    }
  }
}

const stage = (s: string) => {
  (globalThis as { glStage?: string }).glStage = s;
  const d = (globalThis as { glDebug?: { marks: Record<string, number> } }).glDebug;
  if (d) d.marks[s] = performance.now();
};

// Card faces carry a transparent margin (PAD source pixels) so bilinear filtering smooths the
// edges of tilted cards. The canvas runs without MSAA: on an M4 Pro at 120 Hz, PixiJS's WebGPU
// MSAA pass cost about 20 ms a frame with the 200 stress cards (GPU-bound, 45 fps).
const PAD = 6;
const cardTextures = new Map<string, Texture>();
const cardTex = (id: string): Texture => cardTextures.get(id) ?? Texture.from(cardUrl(id));
async function padCardTextures(ids: string[], mipmaps: boolean): Promise<void> {
  await Promise.all(ids.map(async (id) => {
    const src = Texture.from(cardUrl(id)).source;
    const w = src.pixelWidth, h = src.pixelHeight;
    const canvas = new OffscreenCanvas(w + 2 * PAD, h + 2 * PAD);
    canvas.getContext("2d")!.drawImage(src.resource as CanvasImageSource, PAD, PAD, w, h);
    const bitmap = await createImageBitmap(canvas);
    // Free the scratch canvas and the unpadded decode now, not in a later GC pause.
    canvas.width = 0;
    canvas.height = 0;
    (src.resource as ImageBitmap).close?.();
    cardTextures.set(id, new Texture({ source: new ImageSource({ resource: bitmap, autoGenerateMipmaps: mipmaps }) }));
  }));
  await Assets.unload(ids.map(cardUrl));
}
// Sizes a card sprite so its face (inside the margin) is w x h points.
function sizeCard(s: Sprite, w: number, h: number): void {
  s.width = (w * s.texture.width) / (s.texture.width - 2 * PAD);
  s.height = (h * s.texture.height) / (s.texture.height - 2 * PAD);
}

const NUM_STYLE: TextStyleOptions = { fontFamily: "Stardos Stencil", fontSize: 22, fill: COLORS.sail };

type Zone = "hand" | "flying" | "field" | "leader" | "theirs" | "trash";

class Card {
  readonly view = new Container();
  readonly sprite: Sprite;
  readonly plate = new Container();
  readonly ring = new Graphics();
  x = 0; y = 0; rot = 0; scale = 1; lift = 0; shake = 0;
  w: number;
  zone: Zone;
  rested = false;
  slot = -1;
  constructor(readonly id: string, readonly key: string, w: number, zone: Zone, readonly power: number) {
    this.w = w;
    this.zone = zone;
    this.sprite = new Sprite(cardTex(id));
    this.sprite.anchor.set(0.5);
    this.view.addChild(this.sprite, this.plate, this.ring);
    const label = new Text({ text: String(power), style: NUM_STYLE, anchor: 0.5, roundPixels: true });
    const pw = Math.ceil(label.width) + 20, ph = 30;
    this.plate.addChild(new Graphics().roundRect(-pw / 2, -ph / 2, pw, ph, 5).fill(COLORS.pitch), label);
    this.plate.visible = zone !== "hand";
    this.ring.visible = false;
    this.setWidth(w);
  }
  get h(): number {
    return this.w * CARD_RATIO;
  }
  setWidth(w: number): void {
    this.w = w;
    sizeCard(this.sprite, w, w * CARD_RATIO);
    this.plate.position.set(0, this.h / 2 - 22);
    this.ring.clear().roundRect(-w / 2 - 5, -this.h / 2 - 5, w + 10, this.h + 10, 8).stroke({ width: 4, color: COLORS.verm });
  }
  apply(): void {
    this.view.position.set(this.x + this.shake, this.y - this.lift);
    this.view.rotation = this.rot;
    this.view.scale.set(this.scale);
  }
  contains(px: number, py: number): boolean {
    const dx = px - (this.x + this.shake), dy = py - (this.y - this.lift);
    const c = Math.cos(-this.rot), s = Math.sin(-this.rot);
    const lx = dx * c - dy * s, ly = dx * s + dy * c;
    return Math.abs(lx) <= (this.w * this.scale) / 2 && Math.abs(ly) <= (this.h * this.scale) / 2;
  }
}

export async function runApp(cfg: RunConfig): Promise<void> {
  stage("init");
  // GL_DIAG (diagnosis only, comma list): res1, msaa, webgl, nomip, one (one texture for the
  // stress cards), nofps (shell skips the fps plugin). Any value also records frame costs.
  const diagOpts = new Set((cfg.diag ?? "").split(",").map((s) => s.trim()).filter(Boolean));
  const app = new Application();
  const fontsReady = Promise.all([
    document.fonts.load('22px "Stardos Stencil"'),
    document.fonts.load('22px "Fondamento"'),
    document.fonts.load('22px "Alegreya Sans"'),
  ]);
  const assetsReady = Assets.load(
    [...ALL_IMAGES.map(cardUrl), GROUND_URL].map((src) => ({ src, data: { autoGenerateMipmaps: !diagOpts.has("nomip") } })),
  );
  void fontsReady.then(() => stage("fonts"));
  void assetsReady.then(() => stage("assets"));
  await Promise.all([
    app.init({
      preference: diagOpts.has("webgl") ? ["webgl"] : RENDERER_PREFERENCE,
      resizeTo: window,
      antialias: diagOpts.has("msaa"),
      autoDensity: true,
      resolution: diagOpts.has("res1") ? 1 : window.devicePixelRatio,
      autoStart: false,
      background: COLORS.pitch,
      powerPreference: "high-performance",
    }).then(() => stage("renderer")),
    fontsReady,
    assetsReady,
  ]);
  await padCardTextures(ALL_IMAGES, !diagOpts.has("nomip"));
  stage("scene");
  app.stage.eventMode = "none";
  app.stage.interactiveChildren = false;

  const tweens = new Tweens();
  let needsRender = true;

  // ---- scene ---------------------------------------------------------------
  const ground = new TilingSprite({ texture: Texture.from(GROUND_URL), width: 4096, height: 4096 });
  ground.tileScale.set(TILE_SCALE);
  const slots = new Graphics();
  for (let i = 0; i < FIELD.n; i++) {
    const w = FIELD.w, h = w * CARD_RATIO;
    slots.roundRect(fieldX(i) - w / 2, FIELD.yOurs - h / 2, w, h, 8).stroke({ width: 2, color: COLORS.sail, alpha: 0.35 });
  }
  const fieldLayer = new Container();
  const handLayer = new Container();
  handLayer.sortableChildren = true;
  const fxLayer = new Container();
  const uiLayer = new Container();
  const stressLayer = new Container();
  app.stage.addChild(ground, slots, fieldLayer, handLayer, fxLayer, uiLayer, stressLayer);

  const powerOf = (i: number) => 1000 * (2 + ((i * 3) % 6));
  for (let i = 0; i < DON_ROW.n; i++) {
    const s = new Sprite(cardTex("DON"));
    s.anchor.set(0.5);
    sizeCard(s, DON_ROW.w, DON_ROW.w * CARD_RATIO);
    s.position.set(donX(i), DON_ROW.y);
    fieldLayer.addChild(s);
  }
  const ourLeader = new Card(CARD_IDS[0], "L0", LEADER.w, "leader", 5000);
  ourLeader.x = LEADER.ours.x; ourLeader.y = LEADER.ours.y;
  const theirLeader = new Card(CARD_IDS[17], "L1", LEADER.w, "theirs", 5000);
  theirLeader.x = LEADER.theirs.x; theirLeader.y = LEADER.theirs.y;
  const theirs: Card[] = [theirLeader];
  for (let i = 0; i < FIELD.n; i++) {
    const c = new Card(CARD_IDS[18 + i], `T${i}`, FIELD.w, "theirs", powerOf(i + 1));
    c.x = fieldX(i); c.y = FIELD.yTheirs;
    theirs.push(c);
  }
  for (const c of [ourLeader, ...theirs]) {
    fieldLayer.addChild(c.view);
    c.apply();
  }
  const mine: Card[] = Array.from({ length: HAND.n }, (_, i) => new Card(CARD_IDS[1 + i], `H${i}`, HAND.w, "hand", powerOf(i + 3)));
  let hand: Card[] = [...mine];
  const field: (Card | null)[] = Array(FIELD.n).fill(null);

  const layoutHand = (animate: boolean, now: number) => {
    hand.forEach((c, i) => {
      const p = handPose(i, hand.length);
      c.view.zIndex = i;
      if (!animate) {
        tweens.cancel(c.key + ":pose");
        c.x = p.x; c.y = p.y; c.rot = p.rot;
        c.apply();
        return;
      }
      const fx = c.x, fy = c.y, fr = c.rot;
      tweens.add(c.key + ":pose", now, 200, easeOut, (k) => {
        c.x = lerp(fx, p.x, k); c.y = lerp(fy, p.y, k); c.rot = lerp(fr, p.rot, k);
        c.apply();
      });
    });
  };
  for (const c of mine) handLayer.addChild(c.view);
  layoutHand(false, 0);

  // Turn label (top right): a bitmap font so a new turn number only moves glyph quads
  // (a canvas Text would redraw and re-upload its texture, which hitched on END TURN).
  BitmapFont.install({
    name: "TurnLabel",
    chars: "Turn 0123456789:MainPhase",
    resolution: window.devicePixelRatio,
    padding: 4,
    style: { fontFamily: "Stardos Stencil", fontSize: 22, fill: COLORS.sail },
  });
  const turnText = new BitmapText({ text: "Turn 00: Main Phase", style: { fontFamily: "TurnLabel", fontSize: 22 }, anchor: 0.5, roundPixels: true });
  const PLATE = { w: Math.ceil(turnText.width) + 32, h: 40 };
  const turnPlate = new Graphics().roundRect(-PLATE.w / 2, -PLATE.h / 2, PLATE.w, PLATE.h, 6).fill(COLORS.pitch);
  const turnBox = new Container();
  turnBox.addChild(turnPlate, turnText);
  uiLayer.addChild(turnBox);
  let turn = 3;
  const setTurnText = () => {
    turnText.text = `Turn ${turn}: Main Phase`;
    needsRender = true;
  };
  setTurnText();
  const BTN = { w: 280, h: 64, margin: 24 };
  const button = new Container();
  const buttonFace = new Graphics().roundRect(-BTN.w / 2, -BTN.h / 2, BTN.w, BTN.h, 6).fill(COLORS.verm);
  const buttonText = new Text({
    text: "END TURN",
    style: { fontFamily: "Stardos Stencil", fontSize: 30, fill: COLORS.sail, letterSpacing: 2 },
    anchor: 0.5,
    roundPixels: true,
  });
  button.addChild(buttonFace, buttonText);
  uiLayer.addChild(button);
  const placeUi = () => {
    const sw = app.screen.width, sh = app.screen.height;
    turnBox.position.set(Math.round(sw - 24 - PLATE.w / 2), 24 + PLATE.h / 2);
    button.position.set(Math.round(sw - BTN.margin - BTN.w / 2), Math.round(sh - BTN.margin - BTN.h / 2));
    needsRender = true;
  };
  placeUi();
  app.renderer.on("resize", placeUi);
  const inButton = (px: number, py: number) =>
    Math.abs(px - button.x) <= BTN.w / 2 && Math.abs(py - button.y) <= BTN.h / 2;

  // Attack effects: one line, a small pool of floating numbers.
  const line = new Graphics();
  fxLayer.addChild(line);
  const floats: Text[] = [];
  const floatText = () => {
    let t = floats.find((f) => !f.visible);
    if (!t) {
      t = new Text({
        text: "-1000",
        style: { fontFamily: "Stardos Stencil", fontSize: 30, fill: COLORS.verm, stroke: { color: COLORS.ink, width: 5 } },
        anchor: 0.5,
        roundPixels: true,
      });
      floats.push(t);
      fxLayer.addChild(t);
    }
    t.visible = true;
    return t;
  };

  // ---- behaviour -----------------------------------------------------------
  let hovered: Card | null = null;
  let selected: Card | null = null;

  const setHover = (card: Card | null, now: number) => {
    if (card === hovered) return;
    const prev = hovered;
    hovered = card;
    if (prev && prev.zone === "hand") {
      const l0 = prev.lift, s0 = prev.scale;
      tweens.add(prev.key + ":hover", now, 120, easeOut, (k) => {
        prev.lift = lerp(l0, 0, k); prev.scale = lerp(s0, 1, k);
        prev.apply();
      }, () => { prev.view.zIndex = hand.indexOf(prev); });
    }
    if (card) {
      card.view.zIndex = 100;
      const l0 = card.lift, s0 = card.scale;
      tweens.add(card.key + ":hover", now, 120, easeOut, (k) => {
        card.lift = lerp(l0, 40, k); card.scale = lerp(s0, 1.15, k);
        card.apply();
      });
    }
  };

  const setSelected = (card: Card | null) => {
    if (selected) selected.ring.visible = false;
    selected = card;
    if (card) card.ring.visible = true;
    needsRender = true;
  };

  const land = (c: Card) => {
    c.zone = "field";
    c.setWidth(FIELD.w);
    c.scale = 1; c.lift = 0;
    c.plate.visible = true;
    fieldLayer.addChild(c.view);
    c.apply();
  };

  const play = (c: Card, now: number) => {
    let slot = field.indexOf(null);
    if (slot < 0) {
      // Field full: the leftmost character is trashed to free its slot (keeps the loop going).
      const old = field[0]!;
      tweens.cancel(old.key + ":");
      old.zone = "trash"; old.view.visible = false; old.slot = -1;
      if (selected === old) setSelected(null);
      field[0] = null;
      slot = 0;
    }
    field[slot] = c;
    c.slot = slot;
    hand = hand.filter((h) => h !== c);
    if (hovered === c) hovered = null;
    c.zone = "flying";
    c.view.zIndex = 200;
    const fx = c.x, fy = c.y, fr = c.rot, fl = c.lift, fs = c.scale;
    const tx = fieldX(slot), ty = FIELD.yOurs, ts = FIELD.w / HAND.w;
    tweens.cancel(c.key + ":");
    tweens.add(c.key + ":pose", now, 300, easeInOut, (k) => {
      c.x = lerp(fx, tx, k); c.y = lerp(fy, ty, k); c.rot = lerp(fr, 0, k);
      c.lift = lerp(fl, 0, k); c.scale = lerp(fs, ts, k);
      c.apply();
    }, () => land(c));
    layoutHand(true, now);
  };

  const resetHand = () => {
    for (const c of mine) {
      tweens.cancel(c.key + ":");
      c.zone = "hand"; c.rested = false; c.slot = -1; c.lift = 0; c.scale = 1; c.shake = 0;
      c.setWidth(HAND.w);
      c.plate.visible = false;
      c.ring.visible = false;
      c.view.visible = true;
      handLayer.addChild(c.view);
    }
    field.fill(null);
    hand = [...mine];
    hovered = null;
    setSelected(null);
    layoutHand(false, 0);
    needsRender = true;
  };

  const attack = (a: Card, target: Card, now: number) => {
    setSelected(null);
    a.rested = true;
    const r0 = a.rot;
    tweens.add(a.key + ":rot", now, 150, easeOut, (k) => { a.rot = lerp(r0, Math.PI / 2, k); a.apply(); });
    const ax = a.x, ay = a.y, bx = target.x, by = target.y;
    line.alpha = 1;
    tweens.add("fx:line", now, 150, linear, (k) => {
      line.clear().moveTo(ax, ay).lineTo(lerp(ax, bx, k), lerp(ay, by, k)).stroke({ width: 6, color: COLORS.verm, cap: "round" });
    });
    tweens.add("fx:linefade", now + 400, 250, linear, (k) => { line.alpha = 1 - k; });
    tweens.add(target.key + ":shake", now + 150, 250, linear, (k) => {
      target.shake = 8 * Math.sin(k * Math.PI * 6) * (1 - k);
      target.apply();
    });
    const t = floatText();
    t.alpha = 1;
    t.position.set(bx, by);
    tweens.add("fx:float:" + floats.indexOf(t), now + 150, 600, easeOut, (k) => {
      t.position.set(bx, Math.round(by - 60 * k));
      t.alpha = 1 - k;
    }, () => { t.visible = false; });
  };

  const endTurn = (now: number) => {
    setSelected(null);
    for (const c of [ourLeader, ...field]) {
      if (!c || !c.rested) continue;
      c.rested = false;
      const r0 = c.rot;
      tweens.add(c.key + ":rot", now, 250, easeOut, (k) => { c.rot = lerp(r0, 0, k); c.apply(); });
    }
    turn += 1;
    setTurnText();
  };

  // ---- input (real pointer and the bench script share these) ---------------
  const handAt = (px: number, py: number): Card | null => {
    if (hovered && hovered.zone === "hand") {
      const lift = hovered.lift, sc = hovered.scale;
      hovered.lift = 0; hovered.scale = 1;
      const atRest = hovered.contains(px, py);
      hovered.lift = lift; hovered.scale = sc;
      if (atRest || hovered.contains(px, py)) return hovered;
    }
    for (let i = hand.length - 1; i >= 0; i--) if (hand[i].contains(px, py)) return hand[i];
    return null;
  };
  const pointerMove = (px: number, py: number, now: number) => setHover(handAt(px, py), now);
  const pointerDown = (px: number, py: number, now: number) => {
    if (inButton(px, py)) {
      endTurn(now);
      if (hand.length === 0 && !cfg.bench) resetHand();
      return;
    }
    const h = handAt(px, py);
    if (h) {
      play(h, now);
      return;
    }
    const own = [ourLeader, ...field].find((c) => c && c.zone !== "flying" && c.contains(px, py));
    if (own) {
      setSelected(own.rested || selected === own ? null : own);
      return;
    }
    const target = theirs.find((c) => c.contains(px, py));
    if (target && selected) {
      attack(selected, target, now);
      return;
    }
    setSelected(null);
  };
  const toLocal = (e: PointerEvent) => {
    const r = app.canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top] as const;
  };
  app.canvas.addEventListener("pointermove", (e) => {
    const [x, y] = toLocal(e);
    pointerMove(x, y, performance.now());
  });
  app.canvas.addEventListener("pointerleave", () => setHover(null, performance.now()));
  app.canvas.addEventListener("pointerdown", (e) => {
    const [x, y] = toLocal(e);
    pointerDown(x, y, performance.now());
  });

  // ---- stress layer ----------------------------------------------------------
  const movers = makeMovers();
  const stressSprites: Sprite[] = [];
  const sx: number[] = [], sy: number[] = [];
  let stressOn = false, stressT0 = 0;
  const pose: MoverPose = { x: 0, y: 0, rot: 0, scale: 1 };
  const setStress = (on: boolean, now: number) => {
    if (on && stressSprites.length === 0) {
      for (const m of movers) {
        const s = new Sprite(cardTex(diagOpts.has("one") ? "DON" : m.img));
        s.anchor.set(0.5);
        stressSprites.push(s);
        sx.push(STRESS_W / (s.texture.width - 2 * PAD));
        sy.push((STRESS_W * CARD_RATIO) / (s.texture.height - 2 * PAD));
        stressLayer.addChild(s);
      }
    }
    stressOn = on;
    stressT0 = now;
    stressLayer.visible = on;
    needsRender = true;
  };
  const updateStress = (now: number) => {
    const t = (now - stressT0) / 1000;
    for (let i = 0; i < stressSprites.length; i++) {
      moverPose(movers[i], t, pose);
      const s = stressSprites[i];
      s.position.set(pose.x, pose.y);
      s.rotation = pose.rot;
      s.scale.set(sx[i] * pose.scale, sy[i] * pose.scale);
    }
  };
  window.addEventListener("keydown", (e) => {
    if (!cfg.bench && (e.key === "s" || e.key === "S")) setStress(!stressOn, performance.now());
  });

  // ---- bench script ----------------------------------------------------------
  const phases: Record<"idle" | "interact" | "stress", number[]> = { idle: [], interact: [], stress: [] };
  let t0 = -1, lastTs = -1, nextStep = 5000, stepN = 0, playN = 0, targetN = 0;
  let lastPlayed: Card | null = null;
  let firstFrameMs = -1, firstTs = -1;
  const hitches: { t: number; ms: number; step: number }[] = [];
  const budgetGuess = 1.5 * (1000 / (cfg.display_hz > 0 ? cfg.display_hz : 60));
  const center = (c: Card) => [c.x + c.shake, c.y - c.lift] as const;
  const benchStep = (now: number) => {
    switch (stepN++ % 4) {
      case 0: {
        if (hand.length === 0) resetHand();
        const c = hand[playN % hand.length];
        pointerMove(...center(c), now);
        break;
      }
      case 1: {
        const c = hovered ?? hand[playN % hand.length];
        pointerDown(...center(c), now);
        lastPlayed = c;
        playN++;
        break;
      }
      case 2: {
        const a = lastPlayed && lastPlayed.zone === "field" && !lastPlayed.rested
          ? lastPlayed
          : [ourLeader, ...field].find((c) => c && c.zone === "field" && !c.rested) ?? ourLeader;
        pointerDown(...center(a), now);
        const target = theirs[1 + (targetN++ % FIELD.n)];
        pointerDown(...center(target), now);
        break;
      }
      case 3:
        pointerDown(button.x, button.y, now);
        break;
    }
  };
  const writeBench = async () => {
    const r = app.renderer as unknown as {
      name: string;
      gl?: WebGL2RenderingContext;
      gpu?: { adapter?: { info?: { vendor?: string; architecture?: string } } };
    };
    const info = r.gpu?.adapter?.info;
    const glName = r.gl
      ? ` (${r.gl.getParameter(r.gl.VERSION)}; ${r.gl.getParameter(r.gl.RENDERER)})`
      : info ? ` (adapter ${info.vendor || "?"} ${info.architecture || ""})`.replace(/ \)$/, ")") : "";
    let hz = cfg.display_hz;
    if (!(hz > 0)) {
      const s = [...phases.idle].sort((a, b) => a - b);
      hz = s.length ? Math.round(1000 / s[Math.floor(s.length / 2)]) : 60;
    }
    const budget = 1.5 * (1000 / hz);
    const out = {
      candidate: "web",
      renderer: `PixiJS ${VERSION} ${r.name}${glName} in WKWebView (Tauri 2), no MSAA (padded card edges, SmoothGraphics), resolution = devicePixelRatio${diagOpts.size ? " DIAG " + [...diagOpts].join(",") : ""}`,
      display_hz: hz,
      window_px: [app.canvas.width, app.canvas.height],
      scale: window.devicePixelRatio,
      first_frame_ms: Math.round(firstFrameMs * 10) / 10,
      phases: {
        idle: summarize(phases.idle, budget),
        interact: summarize(phases.interact, budget),
        stress: summarize(phases.stress, budget),
      },
    };
    if (cfg.out) {
      await save(cfg.out.replace(/\.json$/, "") + ".diag.json", JSON.stringify({
        diag: [...diagOpts],
        costs: Object.fromEntries(Object.entries(costs).map(([k, v]) => [k, {
          renders: v.cb.length,
          callback_ms: summarize(v.cb, 0),
          gpu_done_ms: summarize(v.gpu, 0),
        }])),
        over_budget_frames: hitches,
        startup_ms: { page_origin_after_process_start: performance.timeOrigin - cfg.process_start_epoch_ms, ...diag?.marks },
      }));
      await finish(cfg.out, JSON.stringify(out, null, 2));
    }
  };

  // GL_SHOT: a PNG of the rendered table (alone: at rest after 1 s, then quit; with GL_BENCH
  // and GL_SHOT_AT: at that bench time, without quitting; such bench runs are not kept).
  let shotTaken = false;
  const takeShot = (quit: boolean) => {
    shotTaken = true;
    const frame = new Rectangle(0, 0, app.screen.width, app.screen.height);
    void app.renderer.extract
      .base64({ target: app.stage, format: "png", frame })
      .then((png) => savePng(cfg.shot!, png, quit));
  };

  // ---- the one loop ------------------------------------------------------------
  const measureCosts = diagOpts.size > 0;
  const costs = { idle: { cb: [] as number[], gpu: [] as number[] }, interact: { cb: [] as number[], gpu: [] as number[] }, stress: { cb: [] as number[], gpu: [] as number[] } };
  const gpuDevice = (app.renderer as unknown as { gpu?: { device?: GPUDeviceLike } }).gpu?.device;
  let finished = false;
  const frame = (ts: number) => {
    if (finished) return;
    if (firstTs < 0) { firstTs = ts; if (diag) diag.marks.raf1 = ts; }
    else if (firstFrameMs < 0) { firstFrameMs = performance.timeOrigin + ts - cfg.process_start_epoch_ms; if (diag) diag.marks.raf2 = ts; }
    if (cfg.bench) {
      if (t0 < 0) t0 = ts;
      const t = ts - t0;
      if (lastTs >= 0) {
        const d = ts - lastTs;
        phases[t < 5000 ? "idle" : t < 15000 ? "interact" : "stress"].push(d);
        if (d > budgetGuess) hitches.push({ t: Math.round(t) / 1000, ms: d, step: stepN });
      }
      lastTs = ts;
      if (t >= 15000 && !stressOn) setStress(true, ts);
      while (t >= nextStep && nextStep < 30000) {
        benchStep(nextStep + t0);
        nextStep += 500;
      }
      if (t >= 30000) {
        finished = true;
        void writeBench();
        return;
      }
    }
    if (cfg.shot && !shotTaken && firstTs >= 0) {
      const at = cfg.bench ? cfg.shot_at_ms : 1000;
      if (at >= 0 && ts - firstTs >= at) takeShot(!cfg.bench);
    }
    const animating = tweens.active || stressOn;
    const c0 = performance.now();
    if (tweens.active) tweens.update(ts);
    if (stressOn) updateStress(ts);
    if (animating || needsRender) {
      app.render();
      needsRender = false;
      if (measureCosts && t0 >= 0) {
        const bucket = costs[ts - t0 < 5000 ? "idle" : ts - t0 < 15000 ? "interact" : "stress"];
        const c1 = performance.now();
        bucket.cb.push(c1 - c0);
        if (gpuDevice) void gpuDevice.queue.onSubmittedWorkDone().then(() => bucket.gpu.push(performance.now() - c1));
      }
    }
    requestAnimationFrame(frame);
  };
  app.renderer.on("resize", () => { needsRender = true; });

  // Warm-up while the canvas is still detached: draw every texture, text, line and ring once so
  // texture uploads, mipmaps and GPU pipelines are built before the first presented frame.
  stage("warm-up");
  setStress(true, 0);
  updateStress(0);
  for (const c of [ourLeader, ...theirs, ...mine]) { c.plate.visible = true; c.ring.visible = true; }
  line.clear().moveTo(400, 520).lineTo(400, 250).stroke({ width: 6, color: COLORS.verm, cap: "round" });
  const warmFloat = floatText();
  warmFloat.position.set(400, 250);
  app.render();
  const gpu = (app.renderer as unknown as { gpu?: { device?: GPUDeviceLike } }).gpu;
  if (gpu?.device) await gpu.device.queue.onSubmittedWorkDone();
  setStress(false, 0);
  for (const c of [ourLeader, ...theirs, ...mine]) { c.plate.visible = c.zone !== "hand"; c.ring.visible = false; }
  line.clear();
  warmFloat.visible = false;
  needsRender = true;
  document.body.appendChild(app.canvas);
  stage("loop");
  requestAnimationFrame(frame);
  const diag = (globalThis as { glDebug?: { marks: Record<string, number> } }).glDebug;
}
