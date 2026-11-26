// What every screen outside the duel reads: the card faces, the engine, the card list, the saved decks,
// the engine's deck checks and the shell.
import type { CardArt } from "../cards";
import type { Catalog } from "../catalog";
import type { Engine } from "../engine";
import type { Thumbs } from "../grid";
import type { DeckList } from "../protocol";
import type { Checks, Shell } from "../shell";
import type { DeckStore } from "../store";
import type { Transport } from "../transport";

export interface Ctx {
  readonly art: CardArt;
  readonly engine: Engine;
  readonly transport: Transport;
  readonly store: DeckStore;
  readonly checks: Checks;
  readonly shell: Shell;
  readonly thumbs: Thumbs;
  thumb(number: string): string;
  catalog: Catalog | null;  // null until card_list arrives
  presets: DeckList[];      // the engine's own decks (ST-01, ST-02)
  engineUp: boolean;
  onReady: (() => void)[];  // run when the card list and the presets have arrived
}
