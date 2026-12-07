// The duel's geometry in design points: the composition lives here and only here. One point is one CSS
// pixel at 1440 x 900; the stage is scaled by `fit` (capped at 1.7, cards 190 wide, so they stop growing on big screens)
// and the design canvas grows in width or height to fill the window, so nothing letterboxes and the sea
// and the timber take up the rest.
//
// The table sits left of the reading column (turn board, then the log, on one sailcloth sheet). One grid:
// six square cells of 157 (a card turned on its side still fits its own cell) and a pile column of 78, with
// 12-point gutters, 1092 wide. Each seat, from the Centre Line outward:
//   front row: Life (c0), Characters (c1 to c5), Deck (pile column)
//   back row:  the notice (c0 to c2, yours; on their side the same place holds their DON!! deck and cost
//              area), Leader (c3), Stage (c4), cards resolving (c5), Trash (pile column)
//   outer row: yours: DON!! deck and cost area under the notice, your hand under c3 to the pile column;
//              theirs: their hand, a tight fan of small backs at the top-left, across from yours
// The rows are cut by arithmetic at 1440 x 900: four rows of 157, four gaps of 10 and the seam (20) take 688;
// your hand row takes 161 (the whole card), which leaves 51 for their row of backs. The opponent's half is
// yours turned about the Centre Line's middle, cards kept upright.
import type { Area, Seat } from "./protocol";

export const BASE = { w: 1440, h: 900 } as const;
export const MAX_FIT = 1.7;
export const CARD = { w: 112, h: 157 } as const;                             // what acts or is read
export const PILE = { w: 72, h: 101 } as const;                              // piles and DON!!: what is counted
export const DON_CARD = PILE;
export const HAND_CARD = CARD;
export const BACK_HAND = { w: 33, h: 46 } as const;                        // the opponent's hand, a tight fan
const BACK_STEP = 13, BACK_FAN_W = 150;                                       // fan: 13 apart, at most 150 wide
const EDGE_IN = 4;                                                            // their fan's clearance from the top edge
export const CELL = 157;
export const PILE_COL = 78;
export const GUTTER = 12;
export const PITCH = CELL + GUTTER;                                           // 169
export const GRID_W = 6 * CELL + PILE_COL + 6 * GUTTER;                      // 1092
export const MARGIN = 16;
export const COLUMN_W = 300;
export const MAX_COST_SLOTS = 10;
const SEAM = 20;
const ROW_GAP = 10;
const HAND_ROW = CARD.h + 4;                                                  // 161: your hand, whole
const BACKS_ROW = BASE.h - 4 * CELL - 4 * ROW_GAP - SEAM - HAND_ROW;         // 51: their hand of backs

export type Side = "you" | "opp";
export interface Point { x: number; y: number }
export interface Box { x: number; y: number; w: number; h: number }

// The live geometry; setViewport recomputes it for a window size.
export const G = {
  W: 1440, H: 900, fit: 1,
  x0: 16,                                                                    // left edge of the grid
  cx: 562,                                                                   // the table's centre (mirror axis)
  cy: 395,                                                                   // the Centre Line
  seam: SEAM,
  frontY: 483.5, backY: 650.5,                                               // row centres, your half
  outerTop: 739, outer: HAND_ROW as number,                                  // your hand row: top and height
  backsY: 27,                                                                // centre of their fan of backs
  columnX: 1124, columnW: COLUMN_W,                                          // the reading column
};

export function setViewport(iw: number, ih: number): typeof G {
  const fit = Math.min(iw / BASE.w, ih / BASE.h, MAX_FIT);
  const W = Math.max(BASE.w, Math.round(iw / fit)), H = Math.max(BASE.h, Math.round(ih / fit));
  const columnW = COLUMN_W + Math.min(60, (W - BASE.w) * 0.1);
  const columnX = W - MARGIN - columnW;
  const tableW = columnX - MARGIN - MARGIN;
  const x0 = Math.round(MARGIN + (tableW - GRID_W) / 2);
  // Height: the rows are fixed (see the head of this file); a taller window gives half its extra height to
  // the seam and a quarter to each edge.
  const spare = H - BASE.h;
  const seam = SEAM + spare / 2, edge = spare / 4;
  const backsY = edge + EDGE_IN + BACK_HAND.h / 2;
  const cy = edge + BACKS_ROW + ROW_GAP + 2 * CELL + ROW_GAP + seam / 2;
  const frontY = cy + seam / 2 + CELL / 2;
  const backY = frontY + CELL + ROW_GAP;
  const outerTop = backY + CELL / 2 + ROW_GAP;
  const outer = HAND_ROW;
  Object.assign(G, { W, H, fit, x0, cx: x0 + GRID_W / 2, cy, seam, frontY, backY, outerTop, outer, backsY, columnX, columnW });
  return G;
}

export const colLeft = (c: number): number => G.x0 + c * PITCH;              // c 0 to 5; 6 is the pile column
export const colX = (c: number): number => colLeft(c) + (c < 6 ? CELL : PILE_COL) / 2;
const spanBox = (c0: number, c1: number, y: number, h: number): Box => {
  const x = colLeft(c0), r = colLeft(c1) + (c1 < 6 ? CELL : PILE_COL);
  return { x: (x + r) / 2, y, w: r - x, h };
};

export const turn = (p: Point, side: Side): Point => (side === "you" ? p : { x: 2 * G.cx - p.x, y: 2 * G.cy - p.y });
const turnBox = (b: Box, side: Side): Box => ({ ...b, ...turn(b, side) });

// Your hand row: the hand and, under the notice, your DON!! deck and cost area, hanging from one top line
// (so the DON!! tags clear the window's foot by as much as their fan clears its top). On the opponent's
// side the DON!! sit in their back row, in the notice's mirror place.
const outerCardY = (): number => G.outerTop + 2 + CARD.h / 2;
const donY = (side: Side): number => (side === "you" ? G.outerTop + 2 + PILE.h / 2 : G.backY);

export const charSlot = (side: Side, i: number): Point =>
  turn({ x: colX(1 + Math.min(i, 4)) + Math.max(0, i - 4) * 28, y: G.frontY }, side);
export const lifeCell = (side: Side): Point => turn({ x: colX(0), y: G.frontY }, side);
export const deckPos = (side: Side): Point => turn({ x: colX(6), y: G.frontY }, side);
export const leaderPos = (side: Side): Point => turn({ x: colX(3), y: G.backY }, side);
export const stagePos = (side: Side, i: number): Point => turn({ x: colX(4) + i * 24, y: G.backY }, side);
export const resolvingPos = (side: Side, i: number): Point => turn({ x: colX(5) - i * 20, y: G.backY + i * 8 }, side);
export const trashPos = (side: Side): Point => turn({ x: colX(6), y: G.backY }, side);
export const donDeckPos = (side: Side): Point => turn({ x: colLeft(0) + PILE.w / 2, y: donY(side) }, side);

// The notice: your prompt, in one fixed place left of your Leader.
export const noticeBox = (): Box => spanBox(0, 2, G.backY, CELL);

// Cost area: ten fixed DON!! places right of the DON!! deck, under the notice (a DON!! keeps its place).
const COST_LEFT = (): number => colLeft(0) + PILE.w + GUTTER;
const COST_SPAN = 3 * CELL + 2 * GUTTER - PILE.w - GUTTER;                    // 411
export function costSlot(side: Side, i: number, n: number): Point {
  // Places run so that a rested DON!! (turned, PILE.h wide) still stays inside the span.
  const step = (COST_SPAN - PILE.h) / (Math.max(n, MAX_COST_SLOTS) - 1);
  return turn({ x: COST_LEFT() + PILE.h / 2 + i * step, y: donY(side) }, side);
}
export const costSpan = (side: Side): Box => turnBox({ x: COST_LEFT() + COST_SPAN / 2, y: donY(side), w: COST_SPAN, h: PILE.h }, side);

// Life: face-down cards laid sideways in a stack filling the cell, the top card (index 0) nearest the
// Centre Line.
export function lifeSlot(side: Side, k: number, n = 5): Point {
  const span = CELL - CARD.w;                                                 // 45: the stack's travel
  const step = n > 1 ? Math.min(11, span / (n - 1)) : 0;
  const top = G.frontY - ((n - 1) * step) / 2;
  return turn({ x: colX(0), y: top + k * step }, side);
}

// Hands: yours along the hand row from c3 to the pile column (closing up past five cards); theirs as a
// tight fan of small backs at the top-left, in the place that mirrors yours, so their Leader and Characters
// lead their half and the count is read on its tag.
export interface Pose extends Point { rot: number }
const HAND_LEFT = (): number => colLeft(3);
const HAND_W = 3 * CELL + PILE_COL + 3 * GUTTER;                              // 585
export function handPose(side: Side, i: number, n: number): Pose {
  if (side === "you") {
    const step = n > 1 ? Math.min(CARD.w + GUTTER, (HAND_W - CARD.w) / (n - 1)) : 0;
    const width = (n - 1) * step + CARD.w;
    const left = HAND_LEFT() + (HAND_W - width) / 2;
    return { x: left + CARD.w / 2 + i * step, y: outerCardY(), rot: 0 };
  }
  const step = n > 1 ? Math.min(BACK_STEP, (BACK_FAN_W - BACK_HAND.w) / (n - 1)) : 0;
  return { x: oppHandX() + ((n - 1) / 2 - i) * step, y: G.backsY, rot: 0 };
}
// How wide their fan of n backs is (its HAND tag sits just right of it, never over the backs).
export const oppFanW = (n: number): number =>
  n > 0 ? (n - 1) * (n > 1 ? Math.min(BACK_STEP, (BACK_FAN_W - BACK_HAND.w) / (n - 1)) : 0) + BACK_HAND.w : 0;
function oppHandX(): number {
  return 2 * G.cx - (HAND_LEFT() + HAND_W / 2);
}
// How far a hand card rises under the pointer (it already shows whole; rising says "this one").
export const handLift = (): number => 12;

// Where a card arriving in an area goes when the final view does not place it there (it moved on).
export function areaAnchor(side: Side, area: Area): Point {
  switch (area) {
    case "deck": return deckPos(side);
    case "hand": return side === "you" ? { x: HAND_LEFT() + HAND_W / 2, y: outerCardY() } : { x: oppHandX(), y: G.backsY };
    case "trash": return trashPos(side);
    case "life": return lifeSlot(side, 0);
    case "leader_area": return leaderPos(side);
    case "character_area": return charSlot(side, 2);
    case "stage_area": return stagePos(side, 0);
    case "cost_area": return costSlot(side, 4, 10);
    case "don_deck": return donDeckPos(side);
    case "given_don": return leaderPos(side);
    case "resolving": return resolvingPos(side, 0);
    default: return { x: G.cx, y: G.cy };
  }
}

export const sideOf = (seat: Seat | null | undefined, me: Seat): Side => (seat === me ? "you" : "opp");

// ---- the screens outside the duel (front, play, decks, deck builder, collection, settings) -------------
// One shell for all of them, in the duel's design points and scaled by the same fit: the nameboard across
// the head (16 from each edge, 56 tall), then the body 16 under it. A screen with cards has a sailcloth
// column at the left and, right of it, a head row (40) and the card grid 12 under that. The grid's card is
// the duel's (112 x 157) with a 30-point foot strip 6 under the face, 12 apart in a row and 10 between rows.
// The grid takes as many columns as fit beside a column of at least 280 and the column takes the rest, so
// both edges sit exactly on the margins at every window size.
export const SHELL = { board: 56, head: 40, headGap: 12, minColumn: 280, footGap: 6, foot: 30, colGap: GUTTER, rowGap: ROW_GAP } as const;
export const GRID_CELL = { w: CARD.w, h: CARD.h + SHELL.footGap + SHELL.foot } as const;  // 112 x 193
export interface ShellBoxes {
  W: number; H: number;
  board: Box;   // the nameboard
  body: Box;    // everything under it
  column: Box;  // the sailcloth column, left
  head: Box;    // the head row over the grid
  grid: Box;    // the grid's cards (scroll box)
  cols: number;
}
// Boxes here are top-left based (x, y is the top-left corner), unlike the duel's centred boxes.
export function shellBoxes(W: number = G.W, H: number = G.H): ShellBoxes {
  const cols = Math.max(1, Math.floor((W - 3 * MARGIN - SHELL.minColumn + GUTTER) / (CARD.w + GUTTER)));
  const gridW = cols * (CARD.w + GUTTER) - GUTTER;
  const columnW = W - 3 * MARGIN - gridW;
  const bodyY = MARGIN + SHELL.board + MARGIN;
  const bodyH = H - bodyY - MARGIN;
  const gx = MARGIN + columnW + MARGIN;
  return {
    W, H, cols,
    board: { x: MARGIN, y: MARGIN, w: W - 2 * MARGIN, h: SHELL.board },
    body: { x: MARGIN, y: bodyY, w: W - 2 * MARGIN, h: bodyH },
    column: { x: MARGIN, y: bodyY, w: columnW, h: bodyH },
    head: { x: gx, y: bodyY, w: gridW, h: SHELL.head },
    grid: { x: gx, y: bodyY + SHELL.head + SHELL.headGap, w: gridW, h: bodyH - SHELL.head - SHELL.headGap },
  };
}

// The zones of one seat: where each sits and the size of what it holds, and where its tag hangs (inside the
// foot of its cell, over the cards). The table outlines an empty zone and hangs the tags.
export type ZoneKey = "life" | "char0" | "char1" | "char2" | "char3" | "char4" | "deck" | "don_deck" | "cost" | "leader" | "stage" | "trash" | "hand";
export interface Zone extends Box { key: ZoneKey; tagY: number }
export function zones(side: Side): Zone[] {
  const foot = (y: number, h: number) => y + h / 2 - 10;
  const cardZone = (key: ZoneKey, p: Point, size: { w: number; h: number } = CARD): Zone => ({ key, ...p, ...size, tagY: foot(p.y, CELL) });
  const flip = side === "opp";
  const out: Zone[] = [
    { key: "life", ...lifeCell(side), w: CARD.h, h: CELL, tagY: foot(lifeCell(side).y, CELL) },
    ...[0, 1, 2, 3, 4].map((i) => cardZone(`char${i}` as ZoneKey, charSlot(side, i))),
    cardZone("deck", deckPos(side), PILE),
    cardZone("leader", leaderPos(side)),
    cardZone("stage", stagePos(side, 0)),
    cardZone("trash", trashPos(side), PILE),
  ];
  const dd = donDeckPos(side), cs = costSpan(side);
  out.push({ key: "don_deck", ...dd, ...PILE, tagY: foot(dd.y, CELL) }, { key: "cost", ...cs, tagY: foot(cs.y, CELL) });
  if (flip) out.push({ key: "hand", x: oppHandX(), y: G.backsY, w: BACK_FAN_W, h: BACK_HAND.h, tagY: foot(G.backsY, BACK_HAND.h) });
  return out;
}
