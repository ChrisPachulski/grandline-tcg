// Card records (from the engine's cards request) and card pictures: faces read from the card image
// folder through the shell or bridge, a drawn named placeholder for a face that is missing, and drawn
// backs. Faces carry a transparent margin of PAD source pixels so tilted edges filter smooth with MSAA off.
import { ImageSource, Texture } from "pixi.js";
import type { Engine } from "./engine";
import { CSS, FONT } from "./look";
import type { CardRecord } from "./protocol";
import type { Transport } from "./transport";

// What a placeholder face prints of a card.
type Shown = Pick<CardRecord, "name" | "category" | "cost" | "power">;

export const PAD = 6;
const FACE_W = 300, FACE_H = 420;  // drawn pictures (placeholders, backs), 5:7

const DON_RECORD: CardRecord = {
  number: "DON", name: "DON!!", category: "don", colors: [], cost: null, power: null, counter: null, life: null,
  attributes: [], types: [], effect: "", trigger: null, keywords: [], rarity: null, set: null, abilities: [],
};

function roundRect(g: OffscreenCanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number): void {
  g.beginPath();
  g.roundRect(x, y, w, h, r);
}

function wrap(g: OffscreenCanvasRenderingContext2D, text: string, width: number): string[] {
  const lines: string[] = [];
  let cur = "";
  for (const word of text.split(/\s+/)) {
    const next = cur ? cur + " " + word : word;
    if (g.measureText(next).width > width && cur) {
      lines.push(cur);
      cur = word;
    } else cur = next;
  }
  if (cur) lines.push(cur);
  return lines;
}

async function toTexture(canvas: OffscreenCanvas): Promise<Texture> {
  const bitmap = await createImageBitmap(canvas);
  return new Texture({ source: new ImageSource({ resource: bitmap, autoGenerateMipmaps: true }) });
}

function canvasFor(w: number, h: number): [OffscreenCanvas, OffscreenCanvasRenderingContext2D] {
  const c = new OffscreenCanvas(w + 2 * PAD, h + 2 * PAD);
  const g = c.getContext("2d");
  if (!g) throw new Error("no 2D canvas");
  g.translate(PAD, PAD);
  return [c, g];
}

function drawPlaceholder(rec: Shown | undefined, number: string): OffscreenCanvas {
  const [c, g] = canvasFor(FACE_W, FACE_H);
  roundRect(g, 0, 0, FACE_W, FACE_H, 16);
  g.fillStyle = CSS.sail;
  g.fill();
  g.lineWidth = 8;
  g.strokeStyle = CSS.ink;
  g.stroke();
  g.fillStyle = CSS.verm;
  g.fillRect(8, 8, FACE_W - 16, 54);
  g.fillStyle = CSS.sail;
  g.font = `30px ${FONT.label}`;
  g.textBaseline = "middle";
  g.fillText(number, 22, 36);
  g.fillStyle = CSS.ink;
  g.font = `38px ${FONT.name}`;
  g.textAlign = "center";
  const lines = wrap(g, rec?.name ?? "Unknown card", FACE_W - 40).slice(0, 4);
  lines.forEach((l, i) => g.fillText(l, FACE_W / 2, 150 + i * 44 - (lines.length - 1) * 22));
  g.font = `24px ${FONT.body}`;
  const sub = rec ? [rec.category, rec.cost !== null ? `cost ${rec.cost}` : "", rec.power !== null ? `${rec.power}` : ""]
    .filter(Boolean).join("  ") : "";
  g.fillText(sub, FACE_W / 2, 300);
  g.font = `20px ${FONT.body}`;
  g.fillText("no picture in the card folder", FACE_W / 2, FACE_H - 34);
  return c;
}

// Our own backs (no official back is in the card folder): chart ink with a sailcloth inner line and the Centre
// Line across the middle; the DON!! deck's back is tarred pitch with its name in ochre stencil.
function drawBack(don: boolean): OffscreenCanvas {
  const [c, g] = canvasFor(FACE_W, FACE_H);
  roundRect(g, 0, 0, FACE_W, FACE_H, 16);
  g.fillStyle = don ? CSS.pitch : CSS.ink;
  g.fill();
  g.lineWidth = 6;
  g.strokeStyle = CSS.ink;
  g.stroke();
  g.strokeStyle = CSS.sailShade;
  g.lineWidth = 4;
  roundRect(g, 18, 18, FACE_W - 36, FACE_H - 36, 8);
  g.stroke();
  if (don) {
    g.fillStyle = CSS.ochre;
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.font = `64px ${FONT.label}`;
    g.fillText("DON!!", FACE_W / 2, FACE_H / 2);
    return c;
  }
  g.fillStyle = CSS.ink;
  g.fillRect(18, FACE_H / 2 - 22, FACE_W - 36, 44);
  g.fillStyle = CSS.verm;
  g.fillRect(18, FACE_H / 2 - 14, FACE_W - 36, 28);
  g.strokeStyle = CSS.sailShade;
  g.lineWidth = 4;
  g.beginPath();
  g.arc(FACE_W / 2, FACE_H / 2, 70, 0, Math.PI * 2);
  g.stroke();
  return c;
}

export class CardArt {
  readonly records = new Map<string, CardRecord>([["DON", DON_RECORD]]);
  private readonly listed = new Map<string, Shown>();  // the card list's rows, for stand-ins drawn before a record
  private faces = new Map<string, Texture>();
  private loading = new Map<string, Promise<void>>();
  private placeholders = new Map<string, { t: Texture; known: boolean }>();  // known: drawn with the card's name
  private placeholderUrls = new Map<string, { url: string; known: boolean }>();
  readonly missing = new Set<string>();
  private files: Set<string> | null = null;  // the card folder's files; a face not there is drawn as a placeholder
  back: Texture = Texture.WHITE;
  donBack: Texture = Texture.WHITE;
  onLoaded: () => void = () => {};

  constructor(private readonly transport: Transport) {}

  async init(): Promise<void> {
    this.back = await toTexture(drawBack(false));
    this.donBack = await toTexture(drawBack(true));
    await this.rescan();
  }

  // Reads the card folder's list again (after the folder setting changes).
  async rescan(): Promise<void> {
    try {
      this.files = new Set(await this.transport.cardFiles());
    } catch (e) {
      console.warn("card folder list unavailable; every face is fetched", e);
      this.files = null;
    }
  }

  hasFace(number: string): boolean {
    return this.files === null || this.files.has(number + ".jpg");
  }

  // Fetches the printed records of numbers not yet known (one request for all of them).
  async ensure(engine: Engine, numbers: Iterable<string | null>): Promise<void> {
    const want = [...new Set([...numbers].filter((n): n is string => !!n && !this.records.has(n)))];
    if (want.length === 0) return;
    const got = await engine.cards(want);
    for (const r of got.cards) this.records.set(r.number, r);
  }

  name(number: string | null): string {
    if (!number) return "a face-down card";
    return this.shown(number)?.name ?? number;
  }

  faceUrl(number: string): string {
    return this.transport.cardUrl(number + ".jpg");
  }

  // The face if loaded, else the placeholder while it loads (onLoaded fires when a face arrives).
  face(number: string): Texture {
    if (this.missing.has(number)) return this.placeholder(number);
    const t = this.faces.get(number);
    if (t) return t;
    if (!this.loading.has(number)) this.loading.set(number, this.load(number));
    return this.placeholder(number);
  }

  // What a stand-in shows of a card: its record, else its row in the card list.
  listCards(cards: Iterable<Shown & { number: string }>): void {
    for (const c of cards) this.listed.set(c.number, c);
  }

  private shown(number: string): Shown | undefined {
    return this.records.get(number) ?? this.listed.get(number);
  }

  // A stand-in drawn before anything is known of its card is drawn again, with the name, once it is known.
  private placeholder(number: string): Texture {
    const rec = this.shown(number);
    const had = this.placeholders.get(number);
    if (had && (had.known || !rec)) return had.t;
    const bitmap = drawPlaceholder(rec, number).transferToImageBitmap();
    const t = new Texture({ source: new ImageSource({ resource: bitmap, autoGenerateMipmaps: true }) });
    this.placeholders.set(number, { t, known: !!rec });
    return t;
  }

  // A data URL of the placeholder for DOM pictures whose face is missing.
  async placeholderUrl(number: string): Promise<string> {
    const rec = this.shown(number);
    const have = this.placeholderUrls.get(number);
    if (have && (have.known || !rec)) return have.url;
    const blob = await drawPlaceholder(rec, number).convertToBlob({ type: "image/png" });
    const url = URL.createObjectURL(blob);
    if (have) URL.revokeObjectURL(have.url);
    this.placeholderUrls.set(number, { url, known: !!rec });
    return url;
  }

  private async load(number: string): Promise<void> {
    try {
      if (!this.hasFace(number)) throw new Error("not in the card folder");
      const r = await fetch(this.faceUrl(number));
      if (!r.ok) throw new Error(String(r.status));
      const img = await createImageBitmap(await r.blob());
      const [c, g] = canvasFor(img.width, img.height);
      g.drawImage(img, 0, 0);
      img.close();
      this.faces.set(number, await toTexture(c));
      // Scratch canvas freed now, not in a later GC pause.
      c.width = 0;
      c.height = 0;
    } catch {
      this.missing.add(number);
      this.faces.set(number, this.placeholder(number));
    }
    this.onLoaded();
  }

  // Starts loading faces ahead of need (a deck list at game start).
  preload(numbers: Iterable<string>): Promise<unknown> {
    return Promise.all([...numbers].map((n) => {
      this.face(n);
      return this.loading.get(n);
    }));
  }
}
