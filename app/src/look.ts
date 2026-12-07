// The world's palette and faces (DESIGN.md). Each colour is a material: two seas meet at the Centre Line,
// timber and pitch carry the rail and tags, sailcloth and parchment carry what is read, ink outlines
// everything. Vermilion is paint and wax only: the primary plank, the Centre Line, the red tack, a seal.
export const HEX = {
  ink: "#0f1b2d",                                                             // chart ink: outlines, text on pale
  foam: "#eef6f7",                                                            // sea foam: text on dark and red
  sail: "#efe3c6",                                                            // sailcloth: sheets
  sailShade: "#d9c7a0",
  parchment: "#e8d3a2",                                                       // the log's slip, posters
  posterInk: "#362416",
  verm: "#d23a22",                                                            // centre line vermilion
  vermDeep: "#a82a16",
  ochre: "#e2a93b",                                                           // rope and straw: may act
  teal: "#2e8c86",
  timber: "#6b4423",
  timberDeep: "#3e2412",
  pitch: "#1b2636",                                                           // tarred board and tags
  seaYou: "#0b4f7c",                                                          // home-sea blue
  seaOpp: "#123a6b",                                                          // far-sea indigo
  driftwood: "#8c8578",
  brass: "#f6d48a",
} as const;
type Hex = typeof HEX;
export const COLORS = Object.fromEntries(Object.entries(HEX).map(([k, v]) => [k, parseInt(v.slice(1), 16)])) as { [K in keyof Hex]: number };
export const CSS = HEX;
export const FONT = {
  name: '"Fondamento", serif',
  label: '"Stardos Stencil", serif',
  body: '"Alegreya Sans", sans-serif',
} as const;
// The type scale (points): 13 labels, 15 small reading, 17 body and planks, 22 headings, 32 and 48 display.
export const TYPE = { label: 13, small: 15, body: 17, head: 22, title: 32, display: 48 } as const;
export const fontsReady = (): Promise<unknown> =>
  Promise.all([
    document.fonts.load('22px "Stardos Stencil"'),
    document.fonts.load('22px "Fondamento"'),
    document.fonts.load('22px "Alegreya Sans"'),
  ]);
