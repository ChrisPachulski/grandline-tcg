// The front screen: the nameboard (Settings, Quit) and three doors on the bulkhead, each a sailcloth sheet
// with the faces it leads to, its plank and one line of fact: Play (the matchup chosen last), Decks (the
// saved decks) and Collection (every card).
import { $, el, setFace } from "../parts";
import type { Screen } from "../shell";
import type { Ctx } from "./ctx";

const FAN = ["ST01-012", "ST02-007", "ST01-006"];  // three Characters of the starter decks for the Collection door

export class HomeScreen implements Screen {
  readonly name = "home";
  readonly el = $<HTMLDivElement>("#home");
  status = "Loading...";

  constructor(private readonly ctx: Ctx, private readonly matchup: () => { you: string | null; ai: string | null; words: string }) {
    $("#go-play").addEventListener("click", () => ctx.shell.show("play"));
    $("#go-decks").addEventListener("click", () => ctx.shell.show("decks"));
    $("#go-collection").addEventListener("click", () => ctx.shell.show("collection"));
    $("#go-settings").addEventListener("click", () => ctx.shell.show("settings"));
    for (const [door, to] of [["#door-play", "play"], ["#door-decks", "decks"], ["#door-collection", "collection"]] as const) {
      $(door + " .pics").addEventListener("click", () => ctx.shell.show(to));
    }
  }

  escape(): boolean {
    return true;  // the front screen has nowhere to go back to
  }

  enter(): void {
    this.render();
  }

  ready(): void {
    this.render();
  }

  render(): void {
    const faces = (sel: string, numbers: (string | null)[]) => {
      const box = $(sel + " .pics");
      box.replaceChildren(...numbers.map((n) => {
        if (!n || (!this.ctx.catalog && !this.ctx.art.hasFace(n))) return el("div", "slot");
        const img = el("img");
        setFace(img, n, this.ctx.art, (x) => this.ctx.thumb(x), true);
        return img;
      }));
      box.dataset.n = String(numbers.length);
    };
    const m = this.matchup();
    faces("#door-play", [m.you, m.ai]);
    $("#home-status").textContent = this.ctx.engineUp ? m.words : this.status;
    const latest = [...this.ctx.store.decks].sort((a, b) => b.saved.localeCompare(a.saved))[0];
    faces("#door-decks", [latest?.leader ?? null]);
    const n = this.ctx.store.decks.length;
    $("#door-decks .fact").textContent = n === 0 ? "No saved decks yet" : n === 1 ? "1 saved deck" : `${n} saved decks`;
    faces("#door-collection", FAN);
    const all = this.ctx.catalog?.cards.length;
    $("#door-collection .fact").textContent = all ? `${all.toLocaleString("en-US")} cards available` : "Loading the cards...";
  }
}
