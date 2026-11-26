// Table layout in logical points from the window's top left (SPEC.md "Layout").
export const CARD_RATIO = 7 / 5;

export const COLORS = {
  ink: 0x0f1b2d,
  sail: 0xefe3c6,
  verm: 0xcd4942,
  pitch: 0x1c2430,
} as const;

export const CARD_IDS: string[] = [
  ...Array.from({ length: 17 }, (_, i) => `ST01-${String(i + 1).padStart(3, "0")}`),
  ...Array.from({ length: 17 }, (_, i) => `ST02-${String(i + 1).padStart(3, "0")}`),
];
export const ALL_IMAGES: string[] = [...CARD_IDS, "DON"];
// Absolute URLs: Pixi's resolver turns a root-relative path on the tauri:// scheme into tauri://cards/...
export const assetUrl = (path: string): string => new URL(path, location.href).href;
export const cardUrl = (id: string): string => assetUrl(`/cards/${id}.jpg`);
export const GROUND_URL = assetUrl("/wall_timber.png");

export const HAND = { n: 7, w: 150, y: 820, step: 100, cx: 720, maxTilt: 8, sag: 18 };
export const FIELD = { n: 5, w: 130, yOurs: 520, yTheirs: 250, x0: 400, x1: 1040 };
export const LEADER = { w: 150, ours: { x: 200, y: 520 }, theirs: { x: 1240, y: 250 } };
export const DON_ROW = { n: 10, w: 60, y: 680, x0: 400 };
export const TILE_SCALE = 0.5;

export const fieldX = (i: number): number => FIELD.x0 + ((FIELD.x1 - FIELD.x0) * i) / (FIELD.n - 1);
export const donX = (i: number): number => DON_ROW.x0 + i * (DON_ROW.w / 2);

export type Pose = { x: number; y: number; rot: number };

// Hand of n cards closed up around the centre; 7 cards span x 420..1020 with 8 degrees at the ends.
export function handPose(i: number, n: number): Pose {
  const u = n > 1 ? (i - (n - 1) / 2) / 3 : 0;
  return {
    x: HAND.cx + (i - (n - 1) / 2) * HAND.step,
    y: HAND.y + HAND.sag * u * u,
    rot: (HAND.maxTilt * u * Math.PI) / 180,
  };
}
