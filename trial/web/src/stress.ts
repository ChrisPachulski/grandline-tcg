import { ALL_IMAGES } from "./layout";

// 200 extra cards, each on its own Lissajous path with rotation and a 0.8..1.2 scale pulse.
export type Mover = {
  img: string;
  ax: number; ay: number;
  fx: number; fy: number;
  px: number; py: number;
  spin: number; rot0: number;
  pf: number; pp: number;
};
export type MoverPose = { x: number; y: number; rot: number; scale: number };

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const STRESS_COUNT = 200;
export const STRESS_W = 100;

export function makeMovers(n: number = STRESS_COUNT, seed = 20261125): Mover[] {
  const r = mulberry32(seed);
  const lerp = (a: number, b: number) => a + (b - a) * r();
  return Array.from({ length: n }, (_, i) => ({
    img: ALL_IMAGES[i % ALL_IMAGES.length],
    ax: lerp(260, 660), ay: lerp(160, 400),
    fx: lerp(0.08, 0.31), fy: lerp(0.07, 0.37),
    px: lerp(0, Math.PI * 2), py: lerp(0, Math.PI * 2),
    spin: lerp(-1.6, 1.6), rot0: lerp(0, Math.PI * 2),
    pf: lerp(0.3, 1.1), pp: lerp(0, Math.PI * 2),
  }));
}

const TAU = Math.PI * 2;
export function moverPose(m: Mover, t: number, out: MoverPose): MoverPose {
  out.x = 720 + m.ax * Math.sin(TAU * m.fx * t + m.px);
  out.y = 450 + m.ay * Math.sin(TAU * m.fy * t + m.py);
  out.rot = m.rot0 + m.spin * t;
  out.scale = 1 + 0.2 * Math.sin(TAU * m.pf * t + m.pp);
  return out;
}
