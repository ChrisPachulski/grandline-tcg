// Pieces the screens outside the duel share: element helpers, a card face with its placeholder, a pitch tag,
// a plank, the deck row (Play and Decks), the card view (collection and deck builder) and the stamp.
import type { CardArt } from "./cards";
import type { Catalog } from "./catalog";
import type { DeckCheck, ListedCard } from "./protocol";

export const $ = <T extends HTMLElement>(sel: string, root: ParentNode = document): T => {
  const el = root.querySelector<T>(sel);
  if (!el) throw new Error("missing element " + sel);
  return el;
};

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
}

export function plank(label: string, cls = "", act = ""): HTMLButtonElement {
  const b = el("button", cls, label);
  b.type = "button";
  if (act) b.dataset.act = act;
  return b;
}

// A tarred tag: foam lettering, the count part in ochre.
export function tag(text: string, count = "", cls = ""): HTMLSpanElement {
  const t = el("span", "tag" + (cls ? " " + cls : ""), text);
  if (count) t.append(el("b", "", count));
  return t;
}

// A face (or its 300-wide thumbnail) with the drawn placeholder when the card folder lacks it.
export function setFace(img: HTMLImageElement, number: string, art: CardArt, thumb: (n: string) => string, small = false): void {
  img.alt = art.name(number);
  img.draggable = false;
  img.onerror = () => {
    img.onerror = null;
    void art.placeholderUrl(number).then((u) => { img.src = u; });
  };
  if (!art.hasFace(number)) {
    void art.placeholderUrl(number).then((u) => { img.src = u; });
    return;
  }
  img.src = small ? thumb(number) : art.faceUrl(number);
}

export const colorWords = (colors: readonly string[]): string => colors.join(" and ");

// The engine's verdict on a deck as a stamp: LEGAL (it may be played) or DRAFT (it may not, yet).
export function stamp(check: DeckCheck | null, small = false): HTMLDivElement {
  const s = el("div", "verdict-stamp" + (small ? " small" : ""));
  if (!check) {
    s.classList.add("pending");
    s.textContent = "Checking";
    return s;
  }
  s.classList.add(check.legal ? "legal" : "draft");
  s.textContent = check.legal ? "Legal" : "Draft";
  return s;
}

export interface DeckView {
  key: string;  // "preset:ST-01" or "saved:<id>"
  name: string;
  leader: string | null;
  size: number;
  preset: boolean;
}

// One deck in a list: the Leader's thumbnail, the name, the Leader and colours, the engine's verdict.
export function deckRow(d: DeckView, check: DeckCheck | null, catalog: Catalog, art: CardArt, thumb: (n: string) => string, on: boolean): HTMLElement {
  const row = el("div", "deck-row" + (on ? " on" : ""));
  row.dataset.deck = d.key;
  row.tabIndex = 0;
  row.setAttribute("role", "option");
  row.setAttribute("aria-selected", String(on));
  const pic = el("div", "pic");
  if (d.leader) {
    const img = el("img");
    setFace(img, d.leader, art, thumb, true);
    pic.append(img);
  } else pic.classList.add("empty");
  const what = el("div", "what");
  const rec = d.leader ? catalog.byNumber.get(d.leader) : undefined;
  what.append(el("span", "name", d.name),
    el("span", "facts", rec ? `${rec.name} · ${colorWords(rec.colors)}` : "No Leader yet"),
    stamp(check, true), el("span", "size", `${d.size} card${d.size === 1 ? "" : "s"}`));
  row.append(pic, what);
  row.title = d.name;
  return row;
}

// The large face and everything printed on it, plus the facts of the card list (set, rarity, copies).
export function cardView(c: ListedCard, art: CardArt, thumb: (n: string) => string): HTMLElement {
  const box = el("div", "cardview");
  const img = el("img", "pic");
  setFace(img, c.number, art, thumb);
  const info = el("div", "info");
  info.append(el("p", "name", c.name));
  const items = [c.number, c.category, c.colors.join("/"), c.cost !== null ? `cost ${c.cost}` : "",
    c.power !== null ? `power ${c.power}` : "", c.counter ? `counter +${c.counter}` : "", c.life !== null ? `life ${c.life}` : ""]
    .filter(Boolean);
  const meta = el("p", "meta");
  items.forEach((t, i) => meta.append(el("span", "", i < items.length - 1 ? t + " \u00b7" : t), i < items.length - 1 ? " " : ""));
  info.append(meta);
  const types = [...c.attributes, ...c.types].join(" / ");
  if (types) info.append(el("p", "types", types));
  if (c.effect) info.append(el("p", "effect", c.effect));
  if (c.trigger) info.append(el("p", "trigger", c.trigger));
  const facts = [c.set ? `Set ${c.set}` : "", c.rarity ? `Rarity ${c.rarity}` : "",
    c.copy_limit === null ? "Any number of copies" : `Up to ${c.copy_limit} copies`].filter(Boolean).join("  \u00b7  ");
  info.append(el("p", "facts", facts));
  if (c.banned) info.append(el("p", "banned", "On the banned list"));
  box.append(img, info);
  return box;
}
