// The table on PixiJS: one CardView per card the seat can place (by card id where the view gives one,
// by area and index for face-down cards), laid out from the engine's view and moved by tweens. Input is
// hit-tested here (the Pixi event system is off), so the same test serves the mouse and the test hook.
//
// Three signs, never one frame for all: a card that may act wears an ochre rope frame; a card that is a
// legal target of the choice being asked gets four sea-foam sight brackets; a card already picked gets
// a red tack and lifts. Motion moves cards by position, rotation, scale and alpha only.
import {
  Application, Container, SmoothGraphics as Graphics, Sprite, Text, Texture, TilingSprite, ImageSource,
} from "pixi.js";
import { PAD, type CardArt } from "./cards";
import {
  BACK_HAND, CARD, CELL, DON_CARD, G, GRID_W, GUTTER, MARGIN, PILE, charSlot, colLeft, costSlot,
  deckPos, donDeckPos, handLift, handPose, leaderPos, lifeSlot, oppFanW, resolvingPos, stagePos, trashPos, zones, type Point,
  type Side, type Zone,
} from "./layout";
import { COLORS, FONT, TYPE } from "./look";
import type { Area, CardId, FieldCard, Seat, SeatView, View } from "./protocol";

export type Face = { kind: "face"; number: string } | { kind: "back" } | { kind: "donback" };
// act: may act now; pick: a legal target of the choice asked; picked: already chosen; source: the card
// whose effect is asking.
export type Mark = "none" | "act" | "pick" | "picked" | "source";

export interface Target {
  key: string;
  id: CardId | null;
  number: string | null;    // printed number when the seat may see it
  area: Area;
  seat: Seat;
  side: Side;
  x: number;
  y: number;
  rot: number;
  w: number;
  z: number;
  face: Face;
  power: number | null;     // Leaders and Characters on the field
  cost: number | null;      // Characters and Stages, hand cards
  don: number;              // given DON!! count
  field: FieldCard | null;  // the field card this shows, for the inspector
}

type Ease = (u: number) => number;
export const easeOut: Ease = (u) => 1 - (1 - u) ** 3;
export const easeInOut: Ease = (u) => (u < 0.5 ? 4 * u * u * u : 1 - (-2 * u + 2) ** 3 / 2);
const lerp = (a: number, b: number, k: number): number => a + (b - a) * k;

interface Tween { start: number; dur: number; ease: Ease; step: (k: number) => void; done: () => void }

class Tweens {
  private map = new Map<string, Tween>();
  add(key: string, dur: number, ease: Ease, step: (k: number) => void): Promise<void> {
    const old = this.map.get(key);
    if (old) {
      this.map.delete(key);
      old.done();
    }
    if (dur <= 0) {
      step(1);
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      this.map.set(key, { start: performance.now(), dur, ease, step, done: resolve });
    });
  }
  get active(): boolean {
    return this.map.size > 0;
  }
  // A step that throws ends its tween (reported once) so one bad motion cannot stall the table.
  update(now: number): void {
    for (const [key, tw] of this.map) {
      const u = Math.min(1, (now - tw.start) / tw.dur);
      let ok = true;
      try {
        // k reaches 1 only when the tween ends (an ease can round to 1 a hair before), so steps may finish on k >= 1.
        tw.step(u >= 1 ? 1 : Math.min(tw.ease(u), 0.999999));
      } catch (e) {
        ok = false;
        console.error("grandline: motion", key, e);
      }
      if ((u >= 1 || !ok) && this.map.get(key) === tw) {
        this.map.delete(key);
        tw.done();
      }
    }
  }
  finishAll(): void {
    const all = [...this.map.entries()];
    this.map.clear();
    for (const [key, tw] of all) {
      try {
        tw.step(1);
      } catch (e) {
        console.error("grandline: motion", key, e);
      }
      tw.done();
    }
  }
}

// ---- painted pieces: tags, plates and seals (text always on its own surface, never outlined) ----------

const label = (text: string, size: number, fill: number): Text =>
  new Text({ text, style: { fontFamily: FONT.label, fontSize: size, fill, letterSpacing: size <= TYPE.label ? 1 : 0.5 }, anchor: 0.5, roundPixels: true });

// A tarred tag: the string side's corners clipped, a reinforced hole, stencil lettering. Its name in foam,
// its count (if any) in ochre.
export function tagBox(name: string, count: string | null = null, fill: number = COLORS.pitch, ink: number = COLORS.foam): Container {
  const box = new Container();
  const a = label(name, TYPE.label, ink);
  const b = count !== null ? label(count, TYPE.label, fill === COLORS.pitch ? COLORS.ochre : ink) : null;
  const gap = b ? 6 : 0;
  const tw = Math.ceil(a.width + gap + (b ? b.width : 0));
  const h = 20, c = 5, w = tw + 22;
  const x0 = -w / 2, y0 = -h / 2;
  const g = new Graphics()
    .poly([x0 + c, y0, x0 + w, y0, x0 + w, y0 + h, x0 + c, y0 + h, x0, y0 + h - c, x0, y0 + c])
    .fill(fill).stroke({ width: 1.5, color: COLORS.ink })
    .circle(x0 + 6, 0, 1.8).fill(COLORS.ink);
  const tx = x0 + 14;
  a.anchor.set(0, 0.5);
  a.position.set(Math.round(tx), 0.5);
  box.addChild(g, a);
  if (b) {
    b.anchor.set(0, 0.5);
    b.position.set(Math.round(tx + a.width + gap), 0.5);
    box.addChild(b);
  }
  return box;
}

// A plate laid over a printed number (power), or a float that says what just happened.
function plateBox(text: string, size: number, fill: number, ink: number): Container {
  const box = new Container();
  const t = label(text, size, ink);
  const w = Math.ceil(t.width) + 10, h = Math.ceil(size * 1.15) + 4;
  box.addChild(new Graphics().roundRect(-w / 2, -h / 2, w, h, 3).fill(fill).stroke({ width: 1.5, color: COLORS.ink }), t);
  t.position.set(0, 1);
  return box;
}

function sealBox(text: string, r: number, size: number, fill: number = COLORS.pitch, ink: number = COLORS.foam): Container {
  const box = new Container();
  const t = label(text, size, ink);
  t.position.set(0, 1);
  box.addChild(new Graphics().circle(0, 0, r).fill(fill).stroke({ width: 1.5, color: COLORS.ink }), t);
  return box;
}

export class CardView {
  readonly root = new Container();
  readonly sprite = new Sprite();
  readonly sign = new Graphics();
  private tack: Sprite | null = null;
  private powerBox: Container | null = null;
  private powerText = "";
  private costBox: Container | null = null;
  private costText = "";
  private donBox: Container | null = null;
  private donText = "";
  private orderBox: Container | null = null;
  orderTag = "";
  x = 0; y = 0; rot = 0; w: number = CARD.w; alpha = 1; lift = 0; zoom = 1; shake = 0;
  private inHand = false;
  platesLeft = false;   // a hand card: power under the cost on the left edge, which overlapping cards leave in view
  mark: Mark = "none";
  hot = false;          // the pointer is on it and it answers a click
  private placedRot = NaN;
  temporary = false;    // an event's flight that ends by removing the card
  faceKey = "";
  constructor(readonly key: string, public t: Target, private readonly tackTex: Texture) {
    this.sprite.anchor.set(0.5);
    this.root.addChild(this.sign, this.sprite);
  }
  get h(): number {
    return (this.w * 7) / 5;
  }
  destroy(): void {
    if (!this.root.destroyed) this.root.destroy({ children: true });
  }
  setTexture(tex: Texture, faceKey: string): void {
    if (this.faceKey === faceKey && this.sprite.texture === tex) return;
    this.faceKey = faceKey;
    this.sprite.texture = tex;
    this.size();
  }
  size(): void {
    const tw = this.sprite.texture.width, th = this.sprite.texture.height;
    this.sprite.width = (this.w * tw) / Math.max(1, tw - 2 * PAD);
    this.sprite.height = (this.h * th) / Math.max(1, th - 2 * PAD);
    this.drawSign();
    this.placeDecor();
  }
  private swap(old: Container | null, next: Container | null): Container | null {
    old?.destroy({ children: true });
    if (next) this.root.addChild(next);
    return next;
  }
  // Power over the printed power (top right); ochre when raised above the printed value.
  setPower(power: number | null, printed: number | null): void {
    const want = power === null ? "" : `${power}|${printed ?? ""}`;
    if (want === this.powerText) return;
    this.powerText = want;
    const raised = power !== null && printed !== null && power > printed;
    this.powerBox = this.swap(this.powerBox, power === null ? null : plateBox(String(power), TYPE.body, COLORS.pitch, raised ? COLORS.ochre : COLORS.foam));
    this.placeDecor();
  }
  // Cost over the printed cost (top left).
  setCost(cost: number | null): void {
    const want = cost === null ? "" : String(cost);
    if (want === this.costText) return;
    this.costText = want;
    this.costBox = this.swap(this.costBox, cost === null ? null : sealBox(want, 12, TYPE.label));
    this.placeDecor();
  }
  // Given DON!! (bottom right, over the printed card number).
  setDon(n: number): void {
    const want = n > 0 ? `DON!! ${n}` : "";
    if (want === this.donText) return;
    this.donText = want;
    this.donBox = this.swap(this.donBox, n > 0 ? plateBox(want, TYPE.label, COLORS.ochre, COLORS.ink) : null);
    this.placeDecor();
  }
  setOrder(text: string): void {
    if (text === this.orderTag) return;
    this.orderTag = text;
    this.orderBox = this.swap(this.orderBox, text ? sealBox(text, 17, TYPE.head) : null);
    this.placeDecor();
  }
  setMark(m: Mark): void {
    if (m === this.mark) return;
    this.mark = m;
    if (m !== "act" && m !== "pick") this.hot = false;
    this.drawSign();
  }
  // A hand card wears the same rope frame, thinner, so a row of six reads as six cards rather than a fence.
  setInHand(on: boolean): void {
    if (on === this.inHand) return;
    this.inHand = on;
    this.drawSign();
  }
  setHot(on: boolean): void {
    if (on === this.hot) return;
    this.hot = on;
    this.drawSign();
  }
  private drawSign(): void {
    const g = this.sign.clear();
    const w = this.w, h = this.h;
    if (this.tack) this.tack.visible = this.mark === "picked";
    if (this.mark === "act") {
      // The ochre rope frame: ochre between two ink edges, heavier under the pointer.
      const thin = this.inHand, o = thin ? 3 : 5, r = thin ? 6 : 7;
      const inkW = thin ? (this.hot ? 6 : 4.5) : this.hot ? 8 : 6.5, ropeW = thin ? (this.hot ? 3.5 : 2) : this.hot ? 5 : 3.5;
      g.roundRect(-w / 2 - o, -h / 2 - o, w + 2 * o, h + 2 * o, r).stroke({ width: inkW, color: COLORS.ink });
      g.roundRect(-w / 2 - o, -h / 2 - o, w + 2 * o, h + 2 * o, r).stroke({ width: ropeW, color: COLORS.ochre });
    } else if (this.mark === "pick") {
      // Four sight brackets at the corners; they close in under the pointer.
      const o = this.hot ? 3 : 7, arm = 16;
      for (const sx of [-1, 1]) for (const sy of [-1, 1]) {
        const cx = sx * (w / 2 + o), cy = sy * (h / 2 + o);
        const path = [cx - sx * arm, cy, cx, cy, cx, cy - sy * arm];
        g.poly(path, false).stroke({ width: 7.5, color: COLORS.ink, join: "miter", cap: "square" });
        g.poly(path, false).stroke({ width: 4, color: COLORS.foam, join: "miter", cap: "square" });
      }
    } else if (this.mark === "picked") {
      g.roundRect(-w / 2 - 3, -h / 2 - 3, w + 6, h + 6, 5).stroke({ width: 3, color: COLORS.ink });
      if (!this.tack) {
        this.tack = new Sprite(this.tackTex);
        this.tack.anchor.set(0.5, 0.55);
        this.tack.width = this.tack.height = 30;
        this.root.addChild(this.tack);
      }
      this.tack.visible = true;
    } else if (this.mark === "source") {
      g.roundRect(-w / 2 - 3, -h / 2 - 3, w + 6, h + 6, 5).stroke({ width: 2.5, color: COLORS.ink });
    }
    this.placeDecor();
  }
  private placeDecor(): void {
    // Plates sit on the printed spot they restate (in the card's own frame, so they follow a rested card)
    // and stay upright.
    this.placedRot = this.rot;
    const turned = Math.abs(Math.sin(this.rot)) > 0.5;
    const bw = turned ? this.h : this.w, bh = turned ? this.w : this.h;
    const cr = Math.cos(this.rot), sr = Math.sin(this.rot);
    const at = (box: Container | null, px: number, py: number) => {
      if (!box) return;
      // Where the printed spot is on screen, kept inside the card's turned box, back in the card's frame.
      const hx = Math.max(0, bw / 2 - box.width / 2 - 2), hy = Math.max(0, bh / 2 - box.height / 2 - 2);
      const sx = Math.max(-hx, Math.min(hx, px * cr - py * sr)), sy = Math.max(-hy, Math.min(hy, px * sr + py * cr));
      box.position.set(sx * cr + sy * sr, -sx * sr + sy * cr);
      box.rotation = -this.rot;
    };
    const w = this.w, h = this.h;
    const pw = this.powerBox ? this.powerBox.width : 0, ph = this.powerBox ? this.powerBox.height : 0;
    if (this.platesLeft) at(this.powerBox, -w / 2 + pw / 2 + 2, -h / 2 + 30 + ph / 2);
    else at(this.powerBox, w / 2 - pw / 2 - 2, -h / 2 + ph / 2 + 2);
    at(this.costBox, -w / 2 + 14, -h / 2 + 14);
    const dw = this.donBox ? this.donBox.width : 0, dh = this.donBox ? this.donBox.height : 0;
    at(this.donBox, w / 2 - dw / 2 - 2, h / 2 - dh / 2 - 2);
    at(this.orderBox, 0, 0);
    if (this.tack) {
      this.tack.position.set(0, -h / 2 + 2);
      this.tack.rotation = -this.rot;
    }
  }
  apply(): void {
    if (this.root.destroyed) return;
    this.root.position.set(this.x + this.shake, this.y - this.lift);
    this.root.rotation = this.rot;
    this.root.scale.set(this.zoom);
    this.root.alpha = this.alpha;
    if (this.rot !== this.placedRot) this.placeDecor();
  }
  contains(px: number, py: number): boolean {
    const dx = px - (this.x + this.shake), dy = py - (this.y - this.lift);
    const c = Math.cos(-this.rot), s = Math.sin(-this.rot);
    const lx = dx * c - dy * s, ly = dx * s + dy * c;
    return Math.abs(lx) <= (this.w * this.zoom) / 2 && Math.abs(ly) <= (this.h * this.zoom) / 2;
  }
}

const RESTED = Math.PI / 2;

// Layout of one view: every card the seat may place, keyed for continuity between views.
export function layoutView(v: View): Map<string, Target> {
  const out = new Map<string, Target>();
  const add = (t: Target) => out.set(t.key, t);
  const sides: [SeatView, Side][] = [[v.you, "you"], [v.opponent, "opp"]];
  const base = { power: null, cost: null, don: 0, field: null } as const;
  for (const [s, side] of sides) {
    const seat = s.seat;
    const fieldCard = (c: FieldCard, area: Area, p: Point, z: number) => {
      add({
        key: "c" + c.id, id: c.id, number: c.number, area, seat, side, x: p.x, y: p.y, rot: c.rested ? RESTED : 0,
        w: CARD.w, z, face: { kind: "face", number: c.number }, power: c.power ?? null, cost: c.cost ?? null,
        don: c.don?.length ?? 0, field: c,
      });
      // Given DON!! lie under their card, hidden; the card's DON!! plate counts them.
      (c.don ?? []).forEach((d) => add({
        ...base, key: "c" + d, id: d, number: "DON", area: "given_don", seat, side, x: p.x, y: p.y, rot: 0,
        w: DON_CARD.w * 0.8, z: z - 1, face: { kind: "face", number: "DON" },
      }));
    };
    fieldCard(s.leader, "leader_area", leaderPos(side), 30);
    s.character_area.forEach((c, i) => fieldCard(c, "character_area", charSlot(side, i), 32 + i * 2));
    s.stage_area.forEach((c, i) => fieldCard(c, "stage_area", stagePos(side, i), 30 + i));
    s.cost_area.forEach((d, i) => add({
      ...base, key: "c" + d.id, id: d.id, number: "DON", area: "cost_area", seat, side, ...costSlot(side, i, s.cost_area.length),
      rot: d.rested ? RESTED : 0, w: DON_CARD.w, z: 20 + i, face: { kind: "face", number: "DON" },
    }));
    // Piles: one back for the deck, every trash card stacked with the newest on top.
    add({ ...base, key: `deck${seat}`, id: null, number: null, area: "deck", seat, side, ...deckPos(side), rot: 0, w: PILE.w, z: 12, face: { kind: "back" } });
    if (s.don_deck_count > 0) {
      add({ ...base, key: `dondeck${seat}`, id: null, number: null, area: "don_deck", seat, side, ...donDeckPos(side), rot: 0, w: DON_CARD.w, z: 12, face: { kind: "donback" } });
    }
    s.trash.forEach((c, i) => add({
      ...base, key: "c" + c.id, id: c.id, number: c.number, area: "trash", seat, side, ...trashPos(side), rot: 0, w: PILE.w,
      z: 13 + Math.min(i, 40) * 0.01, face: { kind: "face", number: c.number },
    }));
    s.resolving.forEach((c, i) => add({
      ...base, key: "c" + c.id, id: c.id, number: c.number, area: "resolving", seat, side, ...resolvingPos(side, i), rot: 0,
      w: CARD.w, z: 60 + i, face: { kind: "face", number: c.number },
    }));
    s.life.forEach((c, k) => {
      const p = lifeSlot(side, k, s.life.length);
      const z = 15 - k * 0.1;
      add({
        ...base, key: c.face_up ? "c" + c.id : `life${seat}-${k}`, id: c.face_up ? c.id : null, number: c.face_up ? c.number : null,
        area: "life", seat, side, ...p, rot: RESTED, w: CARD.w, z, face: c.face_up ? { kind: "face", number: c.number } : { kind: "back" },
      });
    });
    if (s.hand) {
      const n = s.hand.length;
      s.hand.forEach((c, i) => add({
        ...base, key: "c" + c.id, id: c.id, number: c.number, area: "hand", seat, side, ...handPose(side, i, n),
        w: CARD.w, z: 70 + i, face: { kind: "face", number: c.number }, cost: c.cost,
      }));
    } else {
      for (let i = 0; i < s.hand_count; i++) {
        add({
          ...base, key: `hand${seat}-${i}`, id: null, number: null, area: "hand", seat, side, ...handPose(side, i, s.hand_count),
          w: BACK_HAND.w, z: 70 + i, face: { kind: "back" },
        });
      }
    }
  }
  return out;
}

// ---- the ground: two seas, the Centre Line, chart lines on the grid's gutters, zone marks and tags -------

function dotTexture(): Texture {
  const c = new OffscreenCanvas(12, 12);
  const g = c.getContext("2d");
  if (!g) throw new Error("no 2D canvas");
  g.fillStyle = "#eef6f7";
  g.beginPath();
  g.arc(6, 6, 1.5, 0, Math.PI * 2);
  g.fill();
  return new Texture({ source: new ImageSource({ resource: c.transferToImageBitmap(), addressMode: "repeat" }) });
}

const ZONE_NAMES: Partial<Record<Zone["key"], string>> = {
  life: "LIFE", deck: "DECK", don_deck: "DON!! DECK", cost: "ACTIVE DON!!", trash: "TRASH", hand: "HAND",
};

export interface Sprites { tack: Texture; pennantRed: Texture; pennantOchre: Texture; timber: Texture }

export class Table {
  readonly views = new Map<string, CardView>();
  private readonly tweens = new Tweens();
  private readonly ground = new Container();
  private readonly zoneLayer = new Container();
  private readonly battleLayer = new Container();
  private readonly aimLine = new Graphics();
  private readonly cardsLayer = new Container();
  private readonly tagLayer = new Container();
  private readonly fxLayer = new Container();
  private readonly dots = dotTexture();
  private dirty = true;
  private targets = new Map<string, Target>();
  private view: View | null = null;
  private zoneKey = "";
  hoverKey: string | null = null;
  speed = 1;  // animation speed factor (test runs go faster)

  constructor(readonly app: Application, private readonly art: CardArt, private readonly sprites: Sprites) {
    this.cardsLayer.sortableChildren = true;
    // Zone tags hang over the cards; the attack and aim lines run over both, between their two ends.
    app.stage.addChild(this.ground, this.zoneLayer, this.cardsLayer, this.tagLayer, this.battleLayer, this.aimLine, this.fxLayer);
    this.paintGround();
    art.onLoaded = () => this.refreshFaces();
  }

  // The seas, halftone, chart lines on the grid's gutters, the Centre Line, and the ship's timber behind the
  // reading column, for the current geometry (again after a resize).
  paintGround(): void {
    for (const c of this.ground.removeChildren()) c.destroy();
    const { W, H, cy, x0 } = G;
    const sea = G.columnX - MARGIN / 2;
    const seas = new Graphics().rect(0, 0, sea, cy).fill(COLORS.seaOpp).rect(0, cy, sea, H - cy).fill(COLORS.seaYou);
    const tone = new TilingSprite({ texture: this.dots, width: sea, height: H });
    tone.alpha = 0.07;
    const chart = new Graphics();
    const xs = [x0 - GUTTER / 2, ...[1, 2, 3, 4, 5, 6].map((c) => colLeft(c) - GUTTER / 2), x0 + GRID_W + GUTTER / 2];
    for (const x of xs) chart.moveTo(x, 0).lineTo(x, H);
    const half = CELL / 2;
    const ys = [G.frontY + half + (G.backY - half - G.frontY - half) / 2, G.backY + half + (G.outerTop - G.backY - half) / 2];
    for (const y of ys) {
      chart.moveTo(0, y).lineTo(sea, y);
      chart.moveTo(0, 2 * cy - y).lineTo(sea, 2 * cy - y);
    }
    chart.stroke({ width: 1, color: COLORS.foam, alpha: 0.08 });
    const red = new Graphics().rect(0, cy - 5, sea, 10).fill(COLORS.ink).rect(0, cy - 3, sea, 6).fill(COLORS.verm);
    const wall = new TilingSprite({ texture: this.sprites.timber, width: W - sea, height: H });
    wall.position.set(sea, 0);
    wall.tileScale.set(0.5);
    const edge = new Graphics().rect(sea - 3, 0, 3, H).fill(COLORS.ink);
    this.ground.addChild(seas, tone, chart, red, wall, edge);
    this.zoneKey = "";
    this.dirty = true;
  }

  // A faint outline on every empty zone; a tag inside the foot of each pile and count's cell, over its cards.
  private paintZones(v: View): void {
    const counts = (s: SeatView): Partial<Record<Zone["key"], string>> => ({
      life: String(s.life_count), deck: String(s.deck_count), don_deck: String(s.don_deck_count),
      cost: `${s.don_active}/${s.cost_area.length}`, trash: String(s.trash.length), hand: String(s.hand_count),
    });
    const filled = (s: SeatView, key: Zone["key"]): boolean => {
      if (key.startsWith("char")) return s.character_area.length > Number(key.slice(4));
      if (key === "stage") return s.stage_area.length > 0;
      if (key === "life") return s.life_count > 0;
      if (key === "deck") return s.deck_count > 0;
      if (key === "trash") return s.trash.length > 0;
      if (key === "don_deck") return s.don_deck_count > 0;
      if (key === "cost") return s.cost_area.length > 0;
      return true;
    };
    const sig = JSON.stringify([G.W, G.H, [v.you, v.opponent].map((s) => [counts(s), zones("you").map((z) => filled(s, z.key))])]);
    if (sig === this.zoneKey) return;
    this.zoneKey = sig;
    for (const c of this.zoneLayer.removeChildren()) c.destroy({ children: true });
    for (const c of this.tagLayer.removeChildren()) c.destroy({ children: true });
    const marks = new Graphics();
    for (const [s, side] of [[v.you, "you"], [v.opponent, "opp"]] as const) {
      const n = counts(s);
      for (const z of zones(side)) {
        if (!filled(s, z.key) && z.key !== "hand") marks.roundRect(z.x - z.w / 2, z.y - z.h / 2, z.w, z.h, 5);
        const name = ZONE_NAMES[z.key];
        if (!name) continue;
        const tag = tagBox(name, n[z.key] ?? null);
        tag.label = `${side}:${z.key}`;
        // Centred on its zone, but kept inside the grid (the DON!! deck sits at the grid's edge).
        const half = tag.width / 2;
        // Their HAND tag sits just right of the fan, never over the small backs.
        const x = z.key === "hand" ? z.x + oppFanW(s.hand_count) / 2 + 6 + half : z.x;
        tag.position.set(Math.round(Math.max(G.x0 + half, Math.min(G.x0 + GRID_W - half, x))), Math.round(z.tagY));
        this.tagLayer.addChild(tag);
      }
    }
    marks.stroke({ width: 1.5, color: COLORS.foam, alpha: 0.3 });
    this.zoneLayer.addChild(marks);
  }

  private tex(face: Face): [Texture, string] {
    if (face.kind === "back") return [this.art.back, "back"];
    if (face.kind === "donback") return [this.art.donBack, "donback"];
    return [this.art.face(face.number), face.number];
  }

  private refreshFaces(): void {
    for (const v of this.views.values()) {
      const [tex, key] = this.tex(v.t.face);
      v.faceKey = "";
      v.setTexture(tex, key);
    }
    this.dirty = true;
  }

  // Draws the frame when something changed (no frame is rendered for an idle table).
  frame(now: number): void {
    if (this.tweens.active) {
      this.tweens.update(now);
      this.dirty = true;
    }
    if (this.dirty) {
      this.dirty = false;
      try {
        this.app.render();
      } catch (e) {
        console.error("grandline: render", e);
      }
    }
  }
  markDirty(): void {
    this.dirty = true;
  }
  get busy(): boolean {
    return this.tweens.active;
  }
  skip(): void {
    this.tweens.finishAll();
    this.dirty = true;
  }

  // After a window resize: the ground again, every card straight to its new place.
  relayout(): void {
    this.paintGround();
    if (this.view) void this.settle(this.view, 0);
  }

  private make(key: string, t: Target, at?: Point): CardView {
    const v = new CardView(key, t, this.sprites.tack);
    v.w = t.w;
    v.x = at?.x ?? t.x;
    v.y = at?.y ?? t.y;
    v.rot = t.rot;
    const [tex, fk] = this.tex(t.face);
    v.setTexture(tex, fk);
    v.root.zIndex = t.z;
    this.cardsLayer.addChild(v.root);
    this.views.set(key, v);
    v.apply();
    return v;
  }

  private dress(v: CardView, t: Target): void {
    v.t = t;
    const [tex, fk] = this.tex(t.face);
    v.setTexture(tex, fk);
    if (v.w !== t.w) {
      v.w = t.w;
      v.size();
    }
    v.root.zIndex = t.z;
    const rec = t.number && t.number !== "DON" ? this.art.records.get(t.number) : undefined;
    const onField = t.area === "leader_area" || t.area === "character_area";
    const inHand = t.area === "hand" && t.side === "you";
    v.platesLeft = inHand;
    v.setInHand(inHand);
    const power = onField ? t.power : inHand && rec?.category === "character" ? rec.power : null;
    v.setPower(power, rec?.power ?? null);
    v.setCost(t.area === "character_area" || t.area === "stage_area" || inHand ? t.cost ?? rec?.cost ?? null : null);
    v.setDon(t.don);
  }

  // The zone tags as placed, in design points, for the geometry audit.
  tagBoxes(): { key: string; x: number; y: number; w: number; h: number }[] {
    return this.tagLayer.children.map((c) => {
      const b = c.getBounds();
      return { key: c.label, x: b.x, y: b.y, w: b.width, h: b.height };
    });
  }

  // Moves every card to where the view puts it; cards the view no longer has fade out.
  settle(view: View, dur: number): Promise<void> {
    this.view = view;
    this.targets = layoutView(view);
    this.paintZones(view);
    const waits: Promise<void>[] = [];
    for (const [key, t] of this.targets) {
      let v = this.views.get(key);
      if (!v) {
        v = this.make(key, t);
        v.alpha = 0;
      }
      v.temporary = false;
      this.dress(v, t);
      waits.push(this.moveTo(v, t, dur * this.speed));
    }
    for (const [key, v] of [...this.views]) {
      if (this.targets.has(key)) continue;
      this.views.delete(key);
      if (v.temporary) continue;  // its flight removes it on landing
      const a0 = v.alpha;
      waits.push(this.tweens.add(key + ":fade", dur * this.speed * 0.6, easeOut, (k) => {
        if (v.root.destroyed) return;
        v.alpha = lerp(a0, 0, k);
        v.apply();
        if (k >= 1) v.destroy();
      }));
    }
    this.drawBattle(view);
    this.dirty = true;
    return Promise.all(waits).then(() => undefined);
  }

  private moveTo(v: CardView, t: Target, dur: number, ease: Ease = easeOut): Promise<void> {
    const x0 = v.x, y0 = v.y, r0 = v.rot, a0 = v.alpha;
    const dr = t.rot - r0;
    if (Math.abs(dr) < 1e-4 && Math.abs(t.x - x0) < 0.5 && Math.abs(t.y - y0) < 0.5 && a0 === 1) {
      v.apply();
      return Promise.resolve();
    }
    return this.tweens.add(v.key + ":pose", dur, ease, (k) => {
      v.x = lerp(x0, t.x, k);
      v.y = lerp(y0, t.y, k);
      v.rot = r0 + dr * k;
      v.alpha = lerp(a0, 1, k);
      v.apply();
    });
  }

  target(key: string): Target | undefined {
    return this.targets.get(key);
  }
  pos(key: string): Point | null {
    const v = this.views.get(key);
    return v ? { x: v.x, y: v.y } : null;
  }
  // The card's box on the table (design points), for placing a menu beside it.
  box(key: string): { x: number; y: number; w: number; h: number } | null {
    const v = this.views.get(key);
    if (!v) return null;
    const turned = Math.abs(Math.sin(v.rot)) > 0.5;
    return { x: v.x, y: v.y, w: turned ? v.h : v.w, h: turned ? v.w : v.h };
  }

  // A card flies from a point to a point (an event's motion); a temporary card is removed on landing.
  fly(key: string, t: Target, from: Point | null, to: Point & { rot?: number }, dur: number, temporary: boolean): Promise<void> {
    let v = this.views.get(key);
    if (!v) v = this.make(key, t, from ?? to);
    else if (from) {
      v.x = from.x;
      v.y = from.y;
    }
    const card = v;
    card.temporary = temporary;
    this.dress(card, { ...t, z: 200 });
    card.root.zIndex = 200;
    const done = this.moveTo(card, { ...t, x: to.x, y: to.y, rot: to.rot ?? t.rot }, dur * this.speed, easeInOut);
    return done.then(() => {
      if (card.root.destroyed) return;
      card.root.zIndex = t.z;
      if (temporary) {
        if (this.views.get(key) === card) this.views.delete(key);
        card.destroy();
        this.dirty = true;
      }
    });
  }

  rest(key: string, rested: boolean, dur: number): Promise<void> {
    const v = this.views.get(key);
    if (!v) return Promise.resolve();
    const r0 = v.rot, r1 = rested ? RESTED : 0;
    return this.tweens.add(key + ":pose", dur * this.speed, easeOut, (k) => {
      v.rot = lerp(r0, r1, k);
      v.apply();
    });
  }

  setPower(key: string, power: number): void {
    const v = this.views.get(key);
    if (v && v.t.power !== null) {
      const rec = v.t.number ? this.art.records.get(v.t.number) : undefined;
      v.setPower(power, rec?.power ?? null);
      this.dirty = true;
    }
  }

  shake(key: string, dur = 260): Promise<void> {
    const v = this.views.get(key);
    if (!v) return Promise.resolve();
    return this.tweens.add(key + ":shake", dur * this.speed, (u) => u, (k) => {
      v.shake = k >= 1 ? 0 : Math.sin(k * Math.PI * 6) * 6 * (1 - k);
      v.apply();
    });
  }

  // How far from a card's centre, along a unit direction, its edge lies (plus a little air).
  private edge(key: string | null, ux: number, uy: number, air: number): number {
    const b = key ? this.box(key) : null;
    const hw = (b ? b.w : CARD.w) / 2 + air, hh = (b ? b.h : CARD.h) / 2 + air;
    return Math.min(Math.abs(ux) > 1e-6 ? hw / Math.abs(ux) : Infinity, Math.abs(uy) > 1e-6 ? hh / Math.abs(uy) : Infinity);
  }

  // The attack: a thin vermilion stroke between ink edges, drawn over the cards between the two ends, from
  // the attacker's edge to an arrowhead on the target's near edge (never across either end's face). It is
  // drawn once along +x and laid on the line by position and rotation; it grows by scaling its length.
  private drawAttack(from: Point, to: Point, targetKey: string | null, fromKey: string | null): { bar: Graphics; head: Graphics } {
    for (const c of this.battleLayer.removeChildren()) c.destroy();
    const dx = to.x - from.x, dy = to.y - from.y, len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const start = Math.min(len / 2, this.edge(fromKey, ux, uy, 2));
    const tip = Math.max(start + 20, len - this.edge(targetKey, ux, uy, 1));
    const bar = new Graphics().moveTo(0, 0).lineTo(tip - 12 - start, 0).stroke({ width: 6, color: COLORS.ink, cap: "round" })
      .moveTo(0, 0).lineTo(tip - 12 - start, 0).stroke({ width: 2.5, color: COLORS.verm, cap: "round" });
    bar.position.set(start, 0);
    const head = new Graphics().poly([tip, 0, tip - 17, 9, tip - 17, -9]).fill(COLORS.verm).stroke({ width: 2, color: COLORS.ink, join: "round" });
    this.battleLayer.addChild(bar, head);
    this.battleLayer.position.set(from.x, from.y);
    this.battleLayer.rotation = Math.atan2(dy, dx);
    return { bar, head };
  }
  attackLine(from: Point, to: Point, dur: number, targetKey: string | null = null, fromKey: string | null = null): Promise<void> {
    const { bar, head } = this.drawAttack(from, to, targetKey, fromKey);
    bar.scale.x = 0;
    head.alpha = 0;
    return this.tweens.add("battle:line", dur * this.speed, easeOut, (k) => {
      bar.scale.x = k;
      head.alpha = k >= 1 ? 1 : 0;
    });
  }
  clearBattle(): void {
    for (const c of this.battleLayer.removeChildren()) c.destroy();
    this.dirty = true;
  }
  private drawBattle(view: View): void {
    for (const c of this.battleLayer.removeChildren()) c.destroy();
    if (!view.battle) return;
    const ta = this.targets.get("c" + view.battle.attacker), tt = this.targets.get("c" + view.battle.target);
    if (!ta || !tt) return;
    this.drawAttack(ta, tt, "c" + view.battle.target, "c" + view.battle.attacker);
  }
  // The line that follows the pointer while an attack or a DON!! is being aimed: thin ochre over the cards,
  // from the aiming card's edge.
  // When the pointer is on a card that answers the aim, the line stops at that card's near edge.
  aim(from: Point | null, to: Point | null, fromKey: string | null = null, toKey: string | null = null): void {
    const g = this.aimLine.clear();
    if (from && to) {
      const end = toKey ? this.pos(toKey) ?? to : to;
      const dx = end.x - from.x, dy = end.y - from.y, len = Math.hypot(dx, dy) || 1;
      const ux = dx / len, uy = dy / len;
      const start = this.edge(fromKey, ux, uy, 2);
      const stop = toKey ? len - this.edge(toKey, ux, uy, 2) : len;
      if (start < stop) {
        const sx = from.x + ux * start, sy = from.y + uy * start, ex = from.x + ux * stop, ey = from.y + uy * stop;
        g.moveTo(sx, sy).lineTo(ex, ey).stroke({ width: 5, color: COLORS.ink, cap: "round" });
        g.moveTo(sx, sy).lineTo(ex, ey).stroke({ width: 2.5, color: COLORS.ochre, cap: "round" });
      }
    }
    this.dirty = true;
  }

  // What just happened, said on a plate that rises a little and fades (never outlined text).
  float(at: Point, text: string, tone: "info" | "loss" | "gain" = "info"): Promise<void> {
    const fill = tone === "loss" ? COLORS.verm : tone === "gain" ? COLORS.ochre : COLORS.pitch;
    const ink = tone === "gain" ? COLORS.ink : COLORS.foam;
    const box = plateBox(text, TYPE.head, fill, ink);
    box.position.set(at.x, at.y);
    this.fxLayer.addChild(box);
    const key = "float:" + Math.random().toString(36).slice(2);
    return this.tweens.add(key, 760 * this.speed, easeOut, (k) => {
      if (box.destroyed) return;
      box.y = at.y - 28 * k;
      box.alpha = k < 0.65 ? 1 : 1 - (k - 0.65) / 0.35;
      if (k >= 1) box.destroy({ children: true });
    });
  }

  // Whose turn it is, on a pennant that crosses the Centre Line once.
  banner(text: string, yours: boolean): Promise<void> {
    const box = new Container();
    const p = new Sprite(yours ? this.sprites.pennantRed : this.sprites.pennantOchre);
    p.anchor.set(0.5);
    p.width = 320;
    p.height = 80;
    const t = label(text.toUpperCase(), TYPE.head, yours ? COLORS.foam : COLORS.ink);
    t.position.set(-16, 2);
    box.addChild(p, t);
    box.position.set(G.cx, G.cy);
    this.fxLayer.addChild(box);
    const key = "banner:" + Math.random().toString(36).slice(2);
    return this.tweens.add(key, 900 * this.speed, (u) => u, (k) => {
      if (box.destroyed) return;
      box.x = G.cx + (k < 0.25 ? (1 - easeOut(k / 0.25)) * -40 : 0);
      box.alpha = k < 0.2 ? k / 0.2 : k > 0.75 ? 1 - (k - 0.75) / 0.25 : 1;
      if (k >= 1) box.destroy({ children: true });
    });
  }

  setMarks(marks: Map<string, Mark>): void {
    for (const [key, v] of this.views) {
      const m = marks.get(key) ?? "none";
      v.setMark(m);
      const lift = m === "picked" ? 8 : 0;
      if (lift !== v.lift && !(v.t.area === "hand" && key === this.hoverKey)) {
        const l0 = v.lift;
        void this.tweens.add(key + ":lift", 120, easeOut, (k) => {
          v.lift = lerp(l0, lift, k);
          v.apply();
        });
      }
    }
    this.dirty = true;
  }
  setOrderTags(tags: Map<string, string>): void {
    for (const [key, v] of this.views) v.setOrder(tags.get(key) ?? "");
    this.dirty = true;
  }

  // Pointer feedback: your hand card under the pointer rises a little; a card that answers a click
  // strengthens its sign.
  hover(key: string | null, clickable: boolean): void {
    if (key === this.hoverKey) {
      const v = key ? this.views.get(key) : undefined;
      if (v && v.hot !== clickable) {
        v.setHot(clickable);
        this.dirty = true;
      }
      return;
    }
    const prev = this.hoverKey ? this.views.get(this.hoverKey) : undefined;
    this.hoverKey = key;
    if (prev) {
      prev.setHot(false);
      if (prev.t.area === "hand" && prev.t.side === "you") {
        const l0 = prev.lift, to = prev.mark === "picked" ? 8 : 0;
        void this.tweens.add(prev.key + ":lift", 110, easeOut, (k) => {
          prev.lift = lerp(l0, to, k);
          prev.apply();
          if (k >= 1) prev.root.zIndex = prev.t.z;
        });
      }
    }
    const v = key ? this.views.get(key) : undefined;
    if (v) {
      v.setHot(clickable);
      if (v.t.area === "hand" && v.t.side === "you") {
        v.root.zIndex = 150;
        const l0 = v.lift;
        void this.tweens.add(v.key + ":lift", 110, easeOut, (k) => {
          v.lift = lerp(l0, handLift(), k);
          v.apply();
        });
      }
    }
    this.dirty = true;
  }

  // The topmost card under a point (design points), or null.
  pick(x: number, y: number, only?: (v: CardView) => boolean): CardView | null {
    let best: CardView | null = null;
    for (const v of this.views.values()) {
      if (v.alpha < 0.5 || (only && !only(v))) continue;
      if (!v.contains(x, y)) continue;
      if (!best || v.root.zIndex > best.root.zIndex) best = v;
    }
    return best;
  }

  // Draws every given face once, unseen under the start screen, so the GPU uploads the textures and builds
  // its pipelines before play (the first use of each otherwise hitches in WebGPU).
  warm(numbers: string[]): void {
    const box = new Container();
    numbers.forEach((n, i) => {
      const s = new Sprite(this.art.face(n));
      s.width = 40;
      s.height = 56;
      s.position.set((i % 20) * 42, Math.floor(i / 20) * 58);
      box.addChild(s);
    });
    box.alpha = 0.02;
    this.app.stage.addChild(box);
    this.app.render();
    box.destroy({ children: true });
    this.dirty = true;
  }

  // A point inside the card that no other card covers (for the test hook), or null.
  clickPoint(key: string): Point | null {
    const v = this.views.get(key);
    if (!v) return null;
    const turned = Math.abs(Math.sin(v.rot)) > 0.5;
    const hw = ((turned ? v.h : v.w) * v.zoom) / 2 - 4, hh = ((turned ? v.w : v.h) * v.zoom) / 2 - 4;
    const cx = v.x + v.shake, cy = v.y - v.lift;
    for (const [fx, fy] of [[0, 0], [-0.7, 0], [-0.7, -0.7], [-0.7, 0.7], [0, -0.7], [0, 0.7], [0.7, 0], [0.7, -0.7], [0.7, 0.7]]) {
      const p = { x: cx + fx * hw, y: cy + fy * hh };
      if (this.pick(p.x, p.y) === v) return p;
    }
    return null;
  }
}
