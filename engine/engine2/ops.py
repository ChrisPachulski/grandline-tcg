"""Engine v2 op handlers (effects.md 3.4, work item E4): one handler per step op of the effect vocabulary over the
core primitives, the control ops of the runner (if, may, mode, delayed, activate_self), and the cost checks the cost
runner reads before an ability may start (CR 8-3-1-3). Each handler returns next, child, frame, wait or stop.
"""

###############
# Imports and constants
###############

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core

QUANTITY = ("up_to", "n", "all", "up_to_total", "any_number")
FROM_ZONE = {"hand": "hand", "trash": "trash", "deck": "deck", "looked": "looked", "revealed": "revealed",
             "life": "life"}
DELAYED = {"end_of_this_turn": "end_of_turn", "end_of_this_battle": "battle",
           "start_of_opponents_main": "start_of_main", "end_of_opponents_turn": "end_of_turn"}
REST_ZONES = core.FIELD_ZONES + ("cost_area",)
PLAYER_KEYS = {"side", "all"}  # an 'all' selector naming only a side is a rule on that player ("your opponent ...")

LOOK_AREA = {"deck_top": "deck", "life": "life", "life_top": "life", "hand": "hand"}  # a look or reveal zone's area


###############
# Shared helpers
###############


def side_seat(f: dict, side: str | None) -> int:
    """Seat a step's side names: you by default, or the opponent."""
    return core.other(f["controller"]) if side == "opponent" else f["controller"]


def chooser_of(f: dict, step: dict, default: int = 0) -> int:
    """Who decides a step's choices: the controller unless the step names the opponent (or a default seat)."""
    if step.get("chooser") == "opponent":
        return core.other(f["controller"])
    return f["controller"] if step.get("chooser") == "you" else default or f["controller"]


def hits(state: dict, ids: list[int]) -> list[tuple[int, str, dict]]:
    """Located objects of iids, unknown ones skipped."""
    return [h for h in (core.locate(state, i) for i in ids) if h]


def frame_ctx(f: dict) -> dict:
    """The evaluation context a live row keeps of its creating effect."""
    return {"controller": f["controller"], "src": list(f["src"]), "vars": json.loads(json.dumps(f["vars"])),
            "last": {}, "looked": [], "event": None, "did": None}


def new_rows(state: dict, f: dict, kind: str, ids: list[int], until: str | None, **fields: object) -> None:
    """One continuous-effect row with fixed (iid, oid) targets (rules_gap 5.6)."""
    targets = [[h[2]["iid"], h[2]["oid"]] for h in hits(state, ids)]
    if targets:
        core.add_row(state, {"kind": kind, "targets": targets, "source": list(f["src"]), "controller": f["controller"],
                             "ctx": frame_ctx(f), "until": core.until_of(state, until, f["controller"]), **fields})


def live_row(state: dict, f: dict, kind: str, sel: dict, until: str | None, **fields: object) -> None:
    """A row whose targets are a filter read live (player-wide prohibitions and permissions)."""
    core.add_row(state, {"kind": kind, "filter": sel, "source": list(f["src"]), "controller": f["controller"],
                         "ctx": frame_ctx(f), "until": core.until_of(state, until, f["controller"]), **fields})


def is_live(sel: dict) -> bool:
    """A selector with no quantity and no ref names every match now and later."""
    return "ref" not in sel and not any(k in sel for k in ("up_to", "n", "up_to_total", "any_number"))


def ask_number(state: dict, f: dict, key: str, seat: int, low: int, high: int, purpose: str) -> int | None:
    """A number decision, skipped when only one value is possible."""
    if low >= high:
        return high
    got = core.asked(state, f, key, {"seat": seat, "kind": "number", "purpose": purpose, "min": low, "max": high,
                                     "source": f["src"][0], "ability": f["ab"]})
    return got if isinstance(got, int) else None


def field_dons(p: dict) -> list[tuple[tuple[str, object], dict]]:
    """(where, DON!!) on a player's field: cost area rested or active, or the card it is given to (CR 8-3-1-6)."""
    return [(("cost_area", d["rested"]), d) for d in p["cost_area"]] + [
        (("given", c["iid"]), d) for c in core.field(p) for d in c["attached_don"]]


def pick_dons(state: dict, f: dict, seat: int, n: int, key: str, purpose: str, chooser: int) -> list[int] | None:
    """n of a seat's field DON!!, asked only when they differ (where they are, which card holds them; RG 3.9)."""
    dons = field_dons(core.player(state, seat))
    if len({where for where, _ in dons}) <= 1 or len(dons) <= n:
        return [d["iid"] for _, d in dons[:n]]
    got = core.asked(state, f, key, {"seat": chooser, "kind": "choose", "purpose": purpose, "min": n, "max": n,
                                     "options": [d["iid"] for _, d in dons], "source": f["src"][0],
                                     "ability": f["ab"], "zone": "don_field"})
    return got if isinstance(got, list) else None


def ordered(state: dict, f: dict, ids: list[int], purpose: str, seat: int = 0) -> list[int] | None:
    """The owner (or the given seat) orders two or more distinct cards placed together (CR 3-1-7)."""
    found = hits(state, ids)
    asker = seat or (found[0][0] if found else 0)
    # sealed: whether cards the other seat cannot see differ is hidden from it, so two or more are always ordered
    alike = len({h[2]["num"] for h in found}) < 2
    if alike and not (len(found) > 1 and core.sealed(state, asker) and any(core.unseen(f, h[1], h[2]) for h in found)):
        return ids
    got = core.asked(state, f, f"order_{purpose}", {"seat": asker, "kind": "order", "purpose": purpose,
                                                    "ids": ids, "source": f["src"][0], "ability": f["ab"],
                                                    **({"forced": True} if alike else {})})
    return got if isinstance(got, list) else None


def life_target(state: dict, f: dict, seat: int, pos: str, key: str) -> int | None:
    """The top or bottom Life card; 'choose' asks which end (CR 3-10-2)."""
    life = core.player(state, seat)["life"]
    if pos != "choose" or len(life) < 2:
        return life[-1 if pos == "bottom" else 0]["iid"]
    got = core.asked(state, f, key, {"seat": f["controller"], "kind": "choose", "purpose": "life_top_or_bottom",
                                     "min": 1, "max": 1, "options": [life[0]["iid"], life[-1]["iid"]],
                                     "source": f["src"][0], "ability": f["ab"], "zone": "life"})
    return got[0] if got else None


def move_each(state: dict, ev: list[dict], ids: list[int], mover: Callable) -> list[int]:
    """Apply a primitive to each located object; the iids it acted on."""
    return [h[2]["iid"] for h in hits(state, ids) if mover(h)]


def removable(state: dict, hit: tuple[int, str, dict], cause: dict | None) -> bool:
    """False for a cost-area DON!! and a field card that 'cannot be removed' by this effect (as op_ko, CR 1-3-3)."""
    return hit[1] != "cost_area" and (hit[1] not in core.FIELD_ZONES
                                      or not core.restricted(state, hit[0], hit[1], hit[2], "remove", cause))


FITS: dict[str, Callable] = {  # what a targeted op may act on; its handler and its cost check share it (CR 1-3-3)
    "ko": lambda state, cause, h: h[1] in core.KO_ZONES and not core.barred(state, "ko", h, cause),
    "trash": lambda state, cause, h: h[1] not in ("leader", "trash") and removable(state, h, cause),
    "rest": lambda state, cause, h: h[1] in REST_ZONES and not h[2]["rested"] and not core.restricted(
        state, h[0], h[1], h[2], "rest", cause),
    "set_active": lambda state, cause, h: h[1] in REST_ZONES and h[2]["rested"] and not core.restricted(
        state, h[0], h[1], h[2], "become_active", cause),
    "bounce": lambda state, cause, h: h[1] in ("characters", "stage") and removable(state, h, cause),
    "to_deck": lambda state, cause, h: h[1] != "leader" and removable(state, h, cause),
    "to_hand": lambda state, cause, h: h[1] not in ("leader", "hand") and removable(state, h, cause),
    "to_life": lambda state, cause, h: h[1] != "leader" and removable(state, h, cause),
    "power": lambda state, cause, h: h[1] in core.FIELD_ZONES,
    "play": lambda state, cause, h: core.category(h[2]) in ("character", "stage") and h[1] not in core.FIELD_ZONES
    and not core.restricted(state, h[0], h[1], h[2], "play_by_effect") and not core.player_restricted(
        state, h[0], "play", h)}


def each(state: dict, ev: list[dict], f: dict, ids: list[int], mover: Callable, process: str,
         cause: dict | None, placed: bool = False) -> list[int] | str:
    """move_each one card at a time; a replacement of the process may pause it: 'wait' or 'frame' (R3, CR 8-1-3-4).
    placed: the ids are in an order one seat chose. In a sealed game every replacement is then settled before the first
    card moves, over the cards as they lie: one settled between two moves would tell the other seat which card went first."""
    done = f["answers"].setdefault("_each", {"i": 0, "acted": [], "covered": []})
    paying = f["phase"] == "cost"
    settle = placed and len(ids) > 1 and bool(state.get("sealed"))
    if settle and "lying" not in done:
        done["lying"] = [[c["iid"], c["oid"]] for p in state["players"] for zone in core.ZONES for c in p[zone]
                         if c["iid"] in ids]
    line = [iid for iid, _ in done["lying"]] if settle else ids

    def still(iid: int) -> tuple | None:
        """The card where it lies, unless a replacement covered it or, settled first, it has become a new object since."""
        hit = core.locate(state, iid) if iid not in done["covered"] else None
        return hit if hit and (not settle or [iid, hit[2]["oid"]] in done["lying"]) else None

    def act(hit: tuple, iid: int) -> None:
        """Process one card that no replacement took."""
        if mover(hit):
            done["acted"].append(iid)
        else:
            f["short"] = f.get("short") or paying                              # a part it could not pay (8-3-1-3-1)

    for k in range(done["i"], len(line)):
        hit = still(line[k])
        if hit:
            # a card an earlier replacement already covered is no longer being processed: no later one reaches it
            rest = [i for i in line[k + 1:] if i not in done["covered"]]
            got = core.replace_step(state, ev, f, process, hit, cause, f"rep{k}", hits(state, rest))
            if got != "go":
                done["i"] = k + (got == "replaced")
                f["short"] = f.get("short") or (paying and got == "replaced")  # a replaced cost is unpaid (8-3-1-7)
                if got == "replaced":                                          # one replacement covers them all
                    done["covered"] += state["frames"][-1]["last"]["it"]
                return "wait" if got == "wait" else "frame"
            if not settle:
                act(hit, line[k])
        done["i"] = k + 1
    for iid in ids if settle else ():
        hit = still(iid)
        if hit:
            act(hit, iid)
    return done["acted"]


###############
# Card-moving ops
###############


@core.op("choose")
def op_choose(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Pick cards for later steps (bound to 'as' and 'it'); no action of its own."""
    ids = core.pick(state, f, step["target"], "t", chooser=chooser_of(f, step))
    if ids is None:
        return "wait"
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("ko")
def op_ko(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """K.O. Characters (Stages when named) by effect (CR 10-2-1, 1-3-1); "cannot be K.O.'d" ones not offered."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", purpose="ko", chooser=chooser_of(f, step),
                    fit=lambda h: FITS["ko"](state, cause, h))
    if ids is None:
        return "wait"
    got = each(state, ev, f, ids, lambda h: core.ko(state, ev, h[2], cause), "ko", cause)
    if isinstance(got, str):
        return got
    core.bind(f, step, got)
    return "next"


@core.op("trash")
def op_trash(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Trash cards from the field or a hand (not a K.O., CR 10-2-1-3)."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", chooser=chooser_of(f, step),
                    fit=lambda h: FITS["trash"](state, cause, h))
    if ids is None:
        return "wait"
    got = each(state, ev, f, ids, lambda h: core.remove(
        state, ev, h[2], "trash", "discard" if h[1] == "hand" else "trash", cause) is not None, "remove", cause)
    if isinstance(got, str):
        return got
    core.bind(f, step, got)
    return "next"


@core.op("rest")
def op_rest(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Rest active cards or cost-area DON!! (CR 1-3-2-1: an already rested card is not offered)."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", chooser=chooser_of(f, step),
                    fit=lambda h: FITS["rest"](state, cause, h))
    if ids is None:
        return "wait"
    got = each(state, ev, f, ids, lambda h: core.rest(state, ev, h[2], cause), "rest", cause)
    if isinstance(got, str):
        return got
    core.bind(f, step, got, moved=False)
    return "next"


def don_lock(state: dict, f: dict, hit: tuple) -> bool:
    """A player who cannot set DON!! active by Character effects (restrict_player) keeps them rested."""
    src = core.locate(state, f["src"][0])
    return (hit[1] == "cost_area" and src is not None and core.category(src[2]) == "character"
            and core.player_restricted(state, hit[0], "set_don_active_by_character_effect"))


@core.op("set_active")
def op_set_active(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Set rested cards or cost-area DON!! active (rest beats active, CR 1-3-8, via restrictions)."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", chooser=chooser_of(f, step),
                    fit=lambda h: FITS["set_active"](state, cause, h) and not don_lock(state, f, h))
    if ids is None:
        return "wait"
    core.bind(f, step, move_each(state, ev, ids, lambda h: core.set_active(state, ev, h[2], cause)), moved=False)
    return "next"


@core.op("bounce")
def op_bounce(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Return Characters or Stages to their owner's hand."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", chooser=chooser_of(f, step),
                    fit=lambda h: FITS["bounce"](state, cause, h))
    if ids is None:
        return "wait"
    got = each(state, ev, f, ids, lambda h: core.remove(state, ev, h[2], "hand", "bounce", cause) is not None,
               "remove", cause)
    if isinstance(got, str):
        return got
    core.bind(f, step, got)
    return "next"


@core.op("to_deck")
def op_to_deck(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Place cards at the top or bottom of their owner's deck; the owner orders them (CR 3-1-7), 'choose' splits."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", chooser=chooser_of(f, step),
                    fit=lambda h: FITS["to_deck"](state, cause, h))
    if ids is None:
        return "wait"
    if step["pos"] in ("choose", "top_or_bottom") and ids:
        whole = {"whole": True} if step["pos"] == "top_or_bottom" else {}  # one end for all (Streusen Q&A)
        split = core.asked(state, f, "split", {"seat": f["controller"], "kind": "top_bottom", "purpose": "deck",
                                               "ids": ids, "source": f["src"][0], "ability": f["ab"], **whole})
        if split is None:
            return "wait"
        top, bottom = split["top"], split["bottom"]
    else:
        order = ordered(state, f, ids, step["pos"]) if step["pos"] in ("top", "bottom") else ids
        if order is None:
            return "wait"
        top, bottom = (order, []) if step["pos"] == "top" else ([], order)
    got = each(state, ev, f, list(reversed(top)) + bottom, lambda h: core.remove(
        state, ev, h[2], "deck", "deck_top" if h[2]["iid"] in top else "deck_bottom", cause,
        top=h[2]["iid"] in top) is not None, "remove", cause, placed=True)
    if isinstance(got, str):
        return got
    core.bind(f, step, got)
    return "next"


@core.op("to_hand")
def op_to_hand(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Add cards to their owner's hand; a card from a secret area is revealed first (CR 11-2-1)."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, step["target"], "t", default=FROM_ZONE.get(step.get("from") or "", "field"),
                    fit=lambda h: FITS["to_hand"](state, cause, h))
    if ids is None:
        return "wait"
    secret = [h[2]["iid"] for h in hits(state, ids) if h[1] in ("deck", "life")]
    if (secret or (step.get("reveal") and ids)) and "_each" not in f["answers"]:
        core.emit(state, ev, {"type": "reveal", "seat": f["controller"], "iids": list(ids)})
    got = each(state, ev, f, ids, lambda h: core.remove(
        state, ev, h[2], "hand", "search" if h[1] == "deck" else "to_hand", cause) is not None, "remove", cause)
    if isinstance(got, str):
        return got
    core.bind(f, step, got)
    return "next"


def play_selector(step: dict) -> dict:
    """The play target, 'hand_or_trash' read as a union of the two zones."""
    sel = step["target"]
    if step.get("from") != "hand_or_trash" or "zone" in sel:
        return sel
    filters = {k: v for k, v in sel.items() if k not in QUANTITY}
    return {**{k: v for k, v in sel.items() if k in QUANTITY}, "any_of": [{**filters, "zone": z} for z in
                                                                         ("hand", "trash")]}


@core.op("play")
def op_play(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Play Characters or Stages by effect (CR 3-7, 3-8): fifth-Character trash, Stage replacement, [On Play]."""
    cause = core.cause_of(f)
    ids = core.pick(state, f, play_selector(step), "t", default=FROM_ZONE.get(step.get("from") or "", "hand"),
                    fit=lambda h: FITS["play"](state, cause, h), masked=True)
    if ids is None:
        return "wait"
    a = f["answers"]
    for k, iid in enumerate(ids):
        hit = core.locate(state, iid)
        if (k >= a.get("_done", 0) and hit and hit[1] not in core.FIELD_ZONES
                and core.play_card(state, ev, f, hit[2], step.get("rested", False), True, f"sixth{k}") == "wait"):
            return "wait"
        a["_done"] = k + 1
    core.bind(f, step, ids)
    return "next"


@core.op("play_event")
def op_play_event(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Activate Events' [Main] effects without paying their cost; each Event goes to the trash and resolves."""
    ids = core.pick(state, f, step["target"], "t", default=FROM_ZONE.get(step.get("from") or "", "hand"),
                    fit=lambda h: core.category(h[2]) == "event" and core.window_ability(h[2]["num"], "main"), masked=True)
    if ids is None:
        return "wait"
    f["stack"][-1]["i"] += 1
    for seat, zone, obj in reversed(hits(state, ids)):
        card = obj if zone == "trash" else core.move(state, ev, obj, "trash", "event")
        if zone == "hand":  # an Event activated from the hand is an Event activation, a trash [Main] is not (Q&A)
            core.emit(state, ev, {"type": "event_cast", "seat": seat, "iid": card["iid"], "num": card["num"]})
        core.push_frame(state, seat, card, core.window_ability(card["num"], "main")["id"])
    return "child"


@core.op("draw")
def op_draw(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Draw N, draw up to N (a number, CR 4-5-4) or draw until the hand holds N; 'cannot draw by your own effects'."""
    seat = side_seat(f, step.get("side"))
    hand = core.player(state, seat)["hand"]
    n = max(0, step["until_count"] - len(hand)) if "until_count" in step else core.num(state, f, step.get("n", 1))
    if seat == f["controller"] and core.player_restricted(state, seat, "draw_by_own_effect"):
        return "next"
    if step.get("up_to"):
        n = ask_number(state, f, "n", seat, 0, n, "draw")
        if n is None:
            return "wait"
    f["acted"] += core.draw(state, ev, seat, n, "draw_effect", core.cause_of(f))
    return "next"


@core.op("discard")
def op_discard(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """A player trashes cards from their hand (CR 10-2-14); the hand's owner picks unless the step says otherwise."""
    seat = side_seat(f, step["side"])
    hand = core.player(state, seat)["hand"]
    n = max(0, len(hand) - step["until_count"]) if "until_count" in step else core.num(state, f, step.get("n", 1))
    side = "you" if seat == f["controller"] else "opponent"
    sel = {**step.get("target", {}), "side": side, "zone": "hand", ("up_to" if step.get("up_to") else "n"): n}
    ids = core.pick(state, f, sel, "t", default="hand", purpose="discard", chooser=chooser_of(f, step, seat))
    if ids is None:
        return "wait"
    cause = core.cause_of(f)
    core.bind(f, step, move_each(state, ev, ids, lambda h: h[1] == "hand" and bool(
        core.move(state, ev, h[2], "trash", "discard", cause=cause))))
    return "next"


@core.op("mill")
def op_mill(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Trash cards from the top of a deck one at a time (CR 3-2-3); a deck at 0 loses at once."""
    seat = side_seat(f, step["side"])
    n = core.num(state, f, step["n"])
    if step.get("up_to"):
        n = ask_number(state, f, "n", seat, 0, n, "mill")
        if n is None:
            return "wait"
    deck, done = core.player(state, seat)["deck"], []
    while len(done) < n and deck and state["phase"] != "game_over":
        done.append(deck[0]["iid"])
        core.move(state, ev, deck[0], "trash", "mill", cause=core.cause_of(f))
    core.bind(f, step, done)
    return "next"


@core.op("to_life")
def op_to_life(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Add cards to the top or bottom of their owner's Life, face-up if stated (CR 2-9-4, 3-10-2-1)."""
    seat, cause = side_seat(f, step.get("side")), core.cause_of(f)
    if "target" in step:
        ids = core.pick(state, f, step["target"], "t", fit=lambda h: FITS["to_life"](state, cause, h))
    elif step["source"] == "deck_top":
        n = min(step.get("n", 1), len(core.player(state, seat)["deck"]))
        n = ask_number(state, f, "n", f["controller"], 0, n, "to_life") if step.get("up_to") else n
        if n is None:
            return "wait"
        ids = [c["iid"] for c in core.player(state, seat)["deck"][:n]]
    else:
        ids = core.pick(state, f, {"side": "you", "zone": "hand", "n": step.get("n", 1)}, "t", default="hand")
    if ids is None:
        return "wait"
    if step["pos"] == "choose" and ids:
        split = core.asked(state, f, "split", {"seat": f["controller"], "kind": "top_bottom", "purpose": "life",
                                               "ids": ids, "source": f["src"][0], "ability": f["ab"]})
        if split is None:
            return "wait"
        top, bottom = split["top"], split["bottom"]
    else:
        # 'look at all of your opponent's Life cards and place them back in any order': the player who looked orders
        order = ordered(state, f, ids, "life", f["controller"]) if step.get("order") else ids
        if order is None:
            return "wait"
        top, bottom = (order, []) if step["pos"] == "top" else ([], order)
    def face(h: tuple) -> bool:
        """Face-up if stated; a card from Life keeps its face (CR 3-10-3, official Q&A), others face-down."""
        return step["face_up"] if "face_up" in step else h[1] == "life" and h[2]["face_up"]
    got = each(state, ev, f, list(reversed(top)) + bottom, lambda h: core.remove(
        state, ev, h[2], "life", "to_life", cause, top=h[2]["iid"] in top, face_up=face(h)) is not None, "remove",
        cause, placed=True)
    if isinstance(got, str):
        return got
    core.bind(f, step, got)
    return "next"


def life_away(state: dict, ev: list[dict], f: dict, step: dict, dst: str) -> str:
    """Life cards to a hand or the trash by effect (no [Trigger]: that needs damage, CR 4-6-3)."""
    seat = side_seat(f, step["side"])
    life = core.player(state, seat)["life"]
    n = max(0, len(life) - step["until_count"]) if "until_count" in step else step.get("n", 1)
    if dst == "hand" and seat == f["controller"] and core.player_restricted(state, seat, "life_to_hand_by_own_effect"):
        f["short"] = f.get("short") or f["phase"] == "cost"  # no Life card moves: a cost is not paid (CR 8-3-1-3-1)
        return "next"
    # 'up to': the effect's controller picks how many ('trash up to 1 card from the top of your opponent's Life')
    if step.get("up_to"):
        n = ask_number(state, f, "n", chooser_of(f, step), 0, min(n, len(life)), "life")
        if n is None:
            return "wait"
    a = f["answers"]
    while a.get("_done", 0) < n and life:
        k = a.get("_done", 0)
        iid = life_target(state, f, seat, step["pos"], f"pos{k}")
        if iid is None:
            return "wait"
        if dst == "hand":
            got = core.replace_step(state, ev, f, "life_to_hand", core.find(state, iid), core.cause_of(f), f"rep{k}")
            if got == "wait":
                return "wait"
            a["_done"] = k + (got == "replaced")
            if got == "replaced":
                f["short"] = f.get("short") or f["phase"] == "cost"  # a replaced cost is not paid (CR 8-3-1-7)
                return "frame"
        core.take_life(state, ev, seat, core.find(state, iid)[2], dst, "life_effect")
        a["_done"] = k + 1
        f["acted"] += 1
    return "next"


@core.op("life_to_hand")
def op_life_to_hand(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Add Life cards to the hand."""
    return life_away(state, ev, f, step, "hand")


@core.op("life_trash")
def op_life_trash(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Trash Life cards."""
    return life_away(state, ev, f, step, "trash")


def life_top(state: dict, ctx: dict, step: dict) -> list[tuple[int, str, dict]]:
    """The Life cards a life_face step names: 'N cards from the top' are the top N (CR 3-10-2), else every match."""
    sel = {**step["target"], "zone": "life"}
    found = core.matches(state, ctx, sel, "life")
    pos = step.get("pos", "top")
    if pos == "choose":  # 'from the top or bottom of your Life cards': the end cards that can still turn
        ends = [h for h in found if h[2]["iid"] in {x[2]["iid"] for x in found[:1] + found[-1:]}]
        return [h for h in ends if h[2]["face_up"] is not step["face_up"]]
    found = found[::-1] if pos == "bottom" else found
    span = core.quantity(sel, len(found), False)
    return found[:span[1]] if span else found


@core.op("life_face")
def op_life_face(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Turn the named Life cards face-up or face-down; one already so stays (CR 1-3-2-1) and leaves a cost unpaid."""
    want = step["face_up"]
    top = life_top(state, f, step)
    if step.get("pos") == "choose" and len(top) > 1:
        got = core.asked(state, f, "end", {"seat": f["controller"], "kind": "choose", "purpose": "life_top_or_bottom",
                                           "min": 1, "max": 1, "options": [h[2]["iid"] for h in top],
                                           "source": f["src"][0], "ability": f["ab"], "zone": "life"})
        if got is None:
            return "wait"
        top = [h for h in top if h[2]["iid"] in got]
    chosen = [h for h in top if h[2]["face_up"] is not want]
    f["short"] = f.get("short") or (f["phase"] == "cost" and len(chosen) < max(len(top), step["target"].get("n", 0)))
    for seat, _, obj in chosen:
        obj["face_up"] = want
        core.emit(state, ev, {"type": "face", "seat": seat, "iid": obj["iid"], "face_up": want})
    core.bind(f, step, [h[2]["iid"] for h in chosen], moved=False)
    return "next"


def whose(state: dict, f: dict, step: dict) -> int | None:
    """'Your or your opponent's' cards: the controller picks a player by their Leader (one with cards there only)."""
    seats = [s for s in (f["controller"], core.other(f["controller"]))
             if core.player(state, s)[LOOK_AREA[step["zone"]]]] or [f["controller"]]
    if len(seats) == 1:
        return seats[0]
    leads = [core.player(state, s)["leader"][0]["iid"] for s in seats]
    got = core.asked(state, f, "whose", {"seat": f["controller"], "kind": "choose", "purpose": "whose_cards", "min": 1,
                                         "max": 1, "options": leads, "source": f["src"][0], "ability": f["ab"],
                                         "zone": "leader"})
    return None if got is None else core.find(state, got[0])[0]


def shown_hand(state: dict, p: dict, viewer: int = 0) -> list[int]:
    """A hand as the other seat is shown it: a sealed hand in an order that does not say which card came last."""
    ids = [c["iid"] for c in p["hand"]]
    return core.dealt_blind(state, ids) if core.sealed(state, p["seat"]) and viewer != p["seat"] else ids


@core.op("look")
def op_look(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Look at secret cards (private to the controller, CR 11-3); they become the 'looked' set and 'it'."""
    seat = whose(state, f, step) if step["side"] == "either" else side_seat(f, step["side"])
    if seat is None:
        return "wait"
    p = core.player(state, seat)
    zone, n = step["zone"], step.get("n", 1)
    if step.get("up_to"):                       # 'look at up to N': the controller picks how many (0 looks at none)
        n = ask_number(state, f, "n", f["controller"], 0, min(n, len(p[LOOK_AREA[zone]])), "look")
        if n is None:
            return "wait"
    life = p["life"] if step.get("all") or "n" not in step else p["life"][:n]
    cards = {"deck_top": p["deck"][:n], "life": life, "life_top": p["life"][:n], "hand": p["hand"]}[zone]
    f["looked"] = [c["iid"] for c in cards] if zone != "hand" else shown_hand(state, p, f["controller"])
    core.bind(f, step, f["looked"], moved=False)
    core.emit(state, ev, {"type": "look", "seat": f["controller"], "owner": p["seat"], "iids": list(f["looked"])})
    return "next"


@core.op("reveal")
def op_reveal(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Reveal cards from the top of a deck or Life, or chosen hand cards (CR 11-2-2)."""
    p = core.player(state, side_seat(f, step.get("side")))
    if step["zone"] == "hand":
        ids = core.pick(state, f, {"zone": "hand", **step.get("target", {})}, "t", default="hand")
        if ids is None:
            return "wait"
    else:
        cards = p["deck"] if step["zone"] == "deck_top" else p["life"]
        n = min(step.get("n", 1), len(cards))
        n = ask_number(state, f, "n", f["controller"], 0, n, "reveal") if step.get("up_to") else n  # 'reveal up to N'
        if n is None:
            return "wait"
        ids = [c["iid"] for c in cards[:n]]
        f["looked"] = list(ids)
    f["last"] = {**f["last"], "revealed": list(ids)}
    core.bind(f, step, ids, moved=False)
    core.emit(state, ev, {"type": "reveal", "seat": f["controller"], "iids": list(ids)})
    return "next"


@core.op("choose_hidden")
def op_choose_hidden(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Pick face-down cards of a secret area by position, then reveal them (effects.md 5 hidden pick)."""
    p = core.player(state, side_seat(f, step["side"]))
    zone, n = step.get("zone", "hand"), step["n"]
    ids = shown_hand(state, p, f["controller"]) if zone == "hand" else [c["iid"] for c in p[zone]]
    if ids and len(ids) <= n and "hidden" not in f["answers"]:
        f["answers"]["hidden"] = ids
        state["picked"].append(ids)  # every card is taken: nothing to choose (D7)
    picked = ids if len(ids) <= n else core.asked(state, f, "hidden", {
        "seat": f["controller"], "kind": "choose", "purpose": "hidden_pick", "min": n, "max": n, "options": ids,
        "source": f["src"][0], "ability": f["ab"], "zone": zone, "hidden": True})
    if not isinstance(picked, list):
        return "wait"
    if step.get("reveal"):
        f["last"] = {**f["last"], "revealed": list(picked)}
        core.emit(state, ev, {"type": "reveal", "seat": p["seat"], "iids": list(picked)})
    core.bind(f, step, picked, moved=False)
    return "next"


@core.op("shuffle")
def op_shuffle(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Shuffle a deck (CR 3-2-4)."""
    p = core.player(state, side_seat(f, step["side"]))
    p["deck"] = core.shuffled(state, p["deck"])
    core.emit(state, ev, {"type": "shuffle", "seat": p["seat"]})
    return "next"


###############
# DON!! ops
###############


@core.op("rest_don")
def op_rest_don(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Cost (1): rest N active DON!! of the cost area (CR 8-3-1-5); short of N pays what it can and fails."""
    active = [d for d in core.player(state, f["controller"])["cost_area"] if not d["rested"]]
    for don in active[:step["n"]]:
        core.rest(state, ev, don)
    core.bind(f, step, [d["iid"] for d in active[:step["n"]]], moved=False)
    return "next" if len(active) >= step["n"] else "stop"


@core.op("don_minus")
def op_don_minus(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Cost DON!! -X: return X DON!! of the field to the DON!! deck, chosen when they differ (CR 8-3-1-6)."""
    seat, n = f["controller"], step["n"]
    ids = pick_dons(state, f, seat, n, "dons", "don_minus", seat)
    if ids is None:
        return "wait"
    core.return_dons(state, ev, seat, [h[2] for h in hits(state, ids)], core.cause_of(f))
    core.bind(f, step, ids, moved=False)
    return "next" if len(ids) >= n else "stop"


@core.op("don_return")
def op_don_return(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """A player returns DON!! of their field to their DON!! deck (they choose which unless stated)."""
    seat = side_seat(f, step["side"])
    if step.get("rested_to_cost_area"):
        return given_to_cost_area(state, ev, f, step, seat)
    dons = field_dons(core.player(state, seat))
    n = step.get("n", 1)
    if "until_count" in step:
        n = max(0, len(dons) - core.num(state, f, step["until_count"]))
    if step.get("or_more"):
        n = ask_number(state, f, "n", seat, n, len(dons), "don_return")
        if n is None:
            return "wait"
    if step.get("active"):  # 'return N of your active DON!!': interchangeable, so no pick
        ids = [d["iid"] for d in core.player(state, seat)["cost_area"] if not d["rested"]][:n]
    else:
        ids = pick_dons(state, f, seat, min(n, len(dons)), "dons", "don_return", chooser_of(f, step, seat))
    if ids is None:
        return "wait"
    core.return_dons(state, ev, seat, [h[2] for h in hits(state, ids)], core.cause_of(f))
    core.bind(f, step, ids, moved=False)
    return "next" if len(ids) >= n or f["phase"] != "cost" else "stop"


def given_to_cost_area(state: dict, ev: list[dict], f: dict, step: dict, seat: int) -> str:
    """'Return N of your currently given DON!! to your cost area rested': given ones only, from any cards (Q&A)."""
    n = step.get("n", 1)
    given = [(("given", c["iid"]), d) for c in core.field(core.player(state, seat)) for d in c["attached_don"]]
    ids = [d["iid"] for _, d in given[:n]] if len({w for w, _ in given}) <= 1 or len(given) <= n else core.asked(
        state, f, "dons", {"seat": seat, "kind": "choose", "purpose": "don_return", "min": n, "max": n,
                           "options": [d["iid"] for _, d in given], "source": f["src"][0], "ability": f["ab"],
                           "zone": "don_given"})
    if not isinstance(ids, list):
        return "wait"
    p = core.player(state, seat)
    for iid in ids:
        carrier = core.carrier_of(p, iid)
        core.detach(state, ev, seat, carrier, next(d for d in carrier["attached_don"] if d["iid"] == iid))
    core.bind(f, step, ids, moved=False)
    return "next" if len(ids) >= n or f["phase"] != "cost" else "stop"


@core.op("don_add")
def op_don_add(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Add DON!! from the DON!! deck to the cost area, active or rested."""
    seat = side_seat(f, step.get("side"))
    n = min(step["n"], len(core.player(state, seat)["don_deck"]))
    if step.get("up_to"):
        n = ask_number(state, f, "n", chooser_of(f, step, seat), 0, n, "don_add")
        if n is None:
            return "wait"
    f["acted"] += core.add_don(state, ev, seat, n, step["rested"])
    return "next"


@core.op("don_give")
def op_don_give(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Give DON!! (rested, active or already given ones) to their owner's Leader or Characters (CR 6-5-5-1)."""
    p = core.player(state, side_seat(f, step.get("source_side")))
    paying = f["phase"] == "cost" and not step.get("up_to")
    if not give_pool(p, step, 0):
        f["short"] = f.get("short") or paying  # nothing to give: a cost not paid in full (CR 8-3-1-3-1)
        return "next"
    sel = step["to"]
    # only this step's own up-to pick of the card can give 0 by choosing none; to a card fixed before it (a ref, a
    # name bound earlier, every match) 'up to' gives 0 to N
    forced = "ref" in sel or not any(k in sel for k in QUANTITY)
    if step.get("up_to") and "n" in sel:
        sel = {**{k: v for k, v in sel.items() if k != "n"}, "up_to": sel["n"]}
    carriers = core.pick(state, f, sel, "to", purpose="don_give",
                         fit=lambda h: h[1] in ("leader", "characters") and h[0] == p["seat"])
    if carriers is None:
        return "wait"
    a = f["answers"]
    for k, carrier in enumerate(hits(state, carriers if step.get("each") else carriers[:1])):
        if k < a.get("_given", 0):
            continue
        pool = give_pool(p, step, carrier[2]["iid"])
        count = min(step["n"], len(pool))
        f["short"] = f.get("short") or (paying and count < step["n"])  # fewer than N given (CR 8-3-1-3-1)
        if step.get("up_to"):                   # 'up to': 0 when the card to give to is not a choice
            count = ask_number(state, f, f"n{k}", f["controller"], 0 if forced else min(1, count), count, "don_give")
        dons = None if count is None else pick_given(state, f, pool, count, f"dons{k}")
        if dons is None:
            return "wait"
        for don in dons:
            core.give_don(state, ev, don, carrier[2])
        a["_given"] = k + 1
    core.bind(f, step, carriers, moved=False)
    return "next"


def give_pool(p: dict, step: dict, carrier: int) -> list[dict]:
    """DON!! a don_give may give: given ones but the carrier's own, or cost-area ones in the stated state, else any."""
    if step.get("given"):
        return [d for c in core.field(p) if c["iid"] != carrier for d in c["attached_don"]]
    return [d for d in p["cost_area"] if "rested" not in step or d["rested"] is step["rested"]]  # Arlong Q&A


def pick_given(state: dict, f: dict, pool: list[dict], count: int, key: str) -> list[dict] | None:
    """count DON!! of the pool; the giver picks when they differ (rested or active, which card holds them)."""
    if count <= 0 or len(pool) <= count:
        return pool[:max(count, 0)]
    where = {d["iid"]: w for w, d in field_dons(core.player(state, core.find(state, pool[0]["iid"])[0]))}
    if len({where[d["iid"]] for d in pool}) <= 1:
        return pool[:count]
    got = core.asked(state, f, key, {"seat": f["controller"], "kind": "choose", "purpose": "don_give", "min": count,
                                     "max": count, "options": [d["iid"] for d in pool], "source": f["src"][0],
                                     "ability": f["ab"], "zone": "don_field"})
    return None if got is None else [d for d in pool if d["iid"] in got]


###############
# Continuous-effect ops (rows of rules_gap 5.6)
###############


@core.op("power", "cost", "counter")
def op_change(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """+/- power or cost, or a Counter value (the highest counts, CR 2-10-4), for a duration; the amount is read now."""
    ids = core.pick(state, f, step["target"], "t", fit=lambda h: step["op"] != "power" or h[1] in core.FIELD_ZONES)
    if ids is None:
        return "wait"
    new_rows(state, f, step["op"], ids, step.get("until"), amount=core.num(state, f, step["amount"]))
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("base_power", "base_cost", "set_cost")
def op_base(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Base power / base cost becomes N (the highest such effect wins, CR 4-9-2)."""
    ids = core.pick(state, f, step["target"], "t")
    if ids is None:
        return "wait"
    kind = "base_power" if step["op"] == "base_power" else "base_cost"
    new_rows(state, f, kind, ids, step.get("until"), n=core.num(state, f, step["n"]))
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("set_power_zero")
def op_set_power_zero(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Set Power to 0: minus the current power, nothing when already negative (CR 4-12)."""
    ids = core.pick(state, f, step["target"], "t", fit=lambda h: h[1] in core.FIELD_ZONES)
    if ids is None:
        return "wait"
    for seat, zone, obj in hits(state, ids):
        now = core.power_at(state, seat, zone, obj)
        if now > 0:
            new_rows(state, f, "power", [obj["iid"]], step.get("until"), amount=-now)
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("keyword", "negate")
def op_grant(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Grant a keyword, or negate effects (CR 8-2), for a duration; '[On Play] effects are negated' is a live rule."""
    fields = {"keyword": step["keyword"]} if step["op"] == "keyword" else {"timing": step["timing"]} if (
        "timing" in step) else {}
    if "timing" in fields and is_live(step["target"]):
        live_row(state, f, "negate", step["target"], step.get("until"), **fields)
        return "next"
    ids = core.pick(state, f, step["target"], "t")
    if ids is None:
        return "wait"
    new_rows(state, f, step["op"], ids, step.get("until"), **fields)
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("restrict", "permit")
def op_restrict(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Prohibitions and permissions: player-wide ones live; an 'all' set with a card filter fixed on resolving."""
    extra = {k: step[k] for k in ("what", "by", "by_filter", "except") if k in step}
    if step.get("while_attacking"):
        extra["attackers"] = [h[2]["iid"] for h in core.matches(state, f, step["while_attacking"])]
    sel = step["target"]  # fixed set: review-engine-1 #8 and review-engine-3 #3, each from an official Q&A
    if is_live(sel) and (not sel.get("all") or set(sel) <= PLAYER_KEYS):
        live_row(state, f, step["op"], sel, step.get("until"), **extra)
        return "next"
    ids = core.pick(state, f, sel, "t")
    if ids is None:
        return "wait"
    new_rows(state, f, step["op"], ids, step.get("until"), **extra)
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("restrict_player")
def op_restrict_player(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """A player cannot play / add Life / set DON!! active / ... for a duration (you by default)."""
    core.add_row(state, {"kind": "restrict_player", "what": step["what"], "seat": side_seat(f, step.get("side")),
                         "filter": step.get("target"), "source": list(f["src"]), "controller": f["controller"],
                         "ctx": frame_ctx(f), "until": core.until_of(state, step.get("until"), f["controller"])})
    return "next"


@core.op("swap_base_power")
def op_swap_base_power(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Two cards swap base power for a duration."""
    ids = core.pick(state, f, step["target"], "t")
    if ids is None:
        return "wait"
    pair = hits(state, ids)
    if len(pair) == 2:
        values = [core.base_power(state, *h) for h in pair]
        for h, value in zip(pair, reversed(values)):
            new_rows(state, f, "base_power", [h[2]["iid"]], step.get("until"), n=value)
    return "next"


@core.op("add_replacement")
def op_add_replacement(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Register a temporary replacement row; the replacement hook (rules_gap 5.7, R3) reads it."""
    sel = step["replaces"]["target"]  # 'any of your Characters' (all + a filter): the cards there now (card Q&A)
    fixed = {"targets": [[h[2]["iid"], h[2]["oid"]] for h in core.matches(state, f, sel)]} if sel.get("all") and (
        not set(sel) <= PLAYER_KEYS) else {}
    core.add_row(state, {"kind": "replacement", "replaces": step["replaces"], "steps": step["steps"],
                         "optional": step.get("optional", False), "source": list(f["src"]),
                         "controller": f["controller"], "ctx": frame_ctx(f),
                         "until": core.until_of(state, step.get("until"), f["controller"]), **fixed})
    return "next"


@core.op("next_play_cost")
def op_next_play_cost(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """'The next time you play X from your hand, the cost will be reduced by N': one play's price cut (play_cost)."""
    live_row(state, f, "next_play_cost", step["target"], step.get("until"), amount=core.num(state, f, step["amount"]))
    return "next"


def spend_price_cuts(state: dict, ev: list[dict], seat: int, info: dict) -> None:
    """A play from hand paying its cost uses the cuts that priced it; a play by an effect uses none (Rosinante Q&A)."""
    hit = core.locate(state, info["obj"]["iid"])
    if info["by_effect"] or not hit or hit[1] != "hand":
        return
    used = [r["id"] for r in core.rows(state, "next_play_cost") if r["controller"] == seat
            and core.row_covers(state, r, *hit, 0)]
    state["effects"] = [r for r in state["effects"] if r["id"] not in used]


core.add_hook("play", spend_price_cuts)


@core.op("remember")
def op_remember(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """The source card keeps the target cards under a name; its other abilities select them with 'kept'."""
    ids = core.pick(state, f, step["target"], "t")
    if ids is None:
        return "wait"
    src = core.alive(state, f["src"])
    if src:
        src[2].setdefault("kept", {})[step["as"]] = [[h[2]["iid"], h[2]["oid"]] for h in hits(state, ids)]
    return "next"


@core.op("attribute")
def op_attribute(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """The target gains an attribute for a duration (core f_attribute reads the rows)."""
    ids = core.pick(state, f, step["target"], "t")
    if ids is None:
        return "wait"
    new_rows(state, f, "attribute", ids, step.get("until"), attribute=step["attribute"])
    core.bind(f, step, ids, moved=False)
    return "next"


@core.op("redirect_attack")
def op_redirect_attack(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """The attack's target becomes the picked Leader or Character."""
    ids = core.pick(state, f, step["target"], "t", fit=lambda h: h[1] in ("leader", "characters"))
    if ids is None:
        return "wait"
    battle = state["battle"]
    if battle and ids:
        obj = core.find(state, ids[0])[2]
        battle.update(target=obj["iid"], tgt=[obj["iid"], obj["oid"]])
    core.bind(f, step, ids, moved=False)
    return "next"


###############
# Game-level ops
###############


@core.op("damage")
def op_damage(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Effect damage: damage processing (CR 4-6) as its own frame, then the rest of the effect."""
    hit = core.locate(state, f["src"][0])
    seat = side_seat(f, step["side"])
    src = hit[2] if hit else core.player(state, f["controller"])["leader"][0]
    f["stack"][-1]["i"] += 1
    core.push_frame(state, f["controller"], src, steps=[{"op": "_damage", "seat": seat, "n": step["n"],
                                                         "source": f["src"][0]}])
    return "child"


@core.op("win", "lose")
def op_win(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """An effect wins or loses the game (CR 1-2-5)."""
    seat = side_seat(f, step.get("side"))
    core.end_game(state, ev, seat if step["op"] == "win" else core.other(seat), "effect")
    return "stop"


@core.op("custom")
def op_custom(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """One of the irregular cards' engine hooks (effects.md 2.7), registered in core.CUSTOM."""
    if step["fn"] not in core.CUSTOM:
        raise NotImplementedError(f"custom hook {step['fn']} is not registered (effects.md 2.7, engine-2 E7)")
    return core.CUSTOM[step["fn"]](state, ev, f, step)


###############
# Control ops (effects.md 3.6)
###############


@core.op("if")
def op_if(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """'if' gates what follows it (CR 4-10-1, 8-3-3)."""
    if core.conds_ok(state, f, step["cond"]):
        core.child(f, core.here(f) + ["then"])
    elif step.get("else"):
        core.child(f, core.here(f) + ["else"])
    else:
        return "next"
    return "child"


@core.op("may")
def op_may(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """'You may': a yes/no (CR 8-1-2); 'did' records the answer for "If you do"; impossible ones are not asked."""
    able = core.can_pay(state, f, step["steps"])
    if not able and not core.sealed_ask(state, chooser_of(f, step), f, step["steps"]):
        f["did"] = False
        return "next"
    # sealed: when only hidden cards say that it is impossible, it is asked with "no" its only answer
    yes = core.asked(state, f, "may", {"seat": chooser_of(f, step), "kind": "yes_no", "purpose": "optional_effect",
                                       "source": f["src"][0], "ability": f["ab"],
                                       **({} if able else {"unusable": True})})
    if yes is None:
        return "wait"
    f["did"] = yes
    if not yes:
        return "next"
    core.child(f, core.here(f) + ["steps"])
    return "child"


@core.op("number")
def op_number(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Choose a number (a cost, a count or a power; CR 1-3-5), bound to the step's 'as' for {var} reads."""
    value = ask_number(state, f, "n", f["controller"], step["min"], step["max"], step["what"])
    if value is None:
        return "wait"
    f["vars"][step["as"]] = value
    return "next"


@core.op("mode")
def op_mode(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """'Choose one': pick options, each a step list run in order."""
    count, k = len(step["options"]), step["pick"]
    picks = list(range(count)) if count <= k else core.asked(state, f, "mode", {
        "seat": chooser_of(f, step), "kind": "mode", "purpose": "mode", "count": count, "pick": k,
        "options": list(range(count)), "source": f["src"][0], "ability": f["ab"]})
    if not isinstance(picks, list):
        return "wait"
    base, cur = core.here(f), f["stack"][-1]
    cur["i"] += 1
    for p in reversed(picks):
        f["stack"].append({"ab": cur.get("ab"), "at": base + ["options", p], "i": 0})
    return "child"


@core.op("delayed")
def op_delayed(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """'At the end of this turn / battle, ...': steps queued for that point with this effect's bindings."""
    me = f["controller"]
    seat = {"end_of_this_turn": state["active"], "end_of_this_battle": 0, "start_of_opponents_main": core.other(me),
            "end_of_opponents_turn": core.other(me)}[step["at"]]
    bound = [i for v in list(f["vars"].values()) + list(f["last"].values()) if isinstance(v, list) for i in v]
    oids = {str(h[2]["iid"]): h[2]["oid"] for h in hits(state, bound)}  # the cards as they are now (CR 3-1-6)
    core.add_row(state, {"kind": "delayed", "point": DELAYED[step["at"]], "seat": seat, "steps": step["steps"],
                         "source": list(f["src"]), "controller": me, "ab": f["ab"], "until": {"at": "delayed"},
                         "vars": json.loads(json.dumps(f["vars"])), "last": json.loads(json.dumps(f["last"])),
                         "oids": oids})
    return "next"


@core.op("activate_self")
def op_activate_self(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Activate this card's [Main], [Counter] or timed ability as its own effect unless its cost is unpayable."""
    which = step["which"]
    ab = next((a for kind in core.KINDS for a in core.abilities(f["num"], kind)
               if which in (a["kind"], a.get("timing"), a.get("timing_also"), a.get("also"))), None)
    hit = core.locate(state, f["src"][0])
    timings = tuple(t for t in ((ab or {}).get("timing"), (ab or {}).get("timing_also")) if t == which)
    # a negated [On Play] activated by a [Trigger] does nothing (Teach Leader Q&A)
    if ab is None or hit is None or core.negated(state, f["controller"], hit[1], hit[2], timings=timings):
        return "next"
    seat, ctx, cost = f["controller"], core.ctx_of(f["controller"], hit[2]), ab.get("cost", [])
    payable = core.can_pay(state, ctx, cost)
    if not payable and not core.sealed_ask(state, seat, ctx, cost):
        return "next"
    f["stack"][-1]["i"] += 1
    ask = ab["kind"] in ("auto", "trigger") and bool(ab.get("optional") or cost)  # as a queued auto
    # sealed: a cost that hidden cards may rule out is always asked about, else the other seat learns that they did
    extra = not ask and core.sealed(state, seat) and core.cost_reads_hidden(state, ctx, cost)
    g = core.push_frame(state, seat, hit[2], ab["id"], event=f["event"], ask=ask or extra)
    g.update({**({} if payable else {"unpayable": True}), **({"extra": True} if extra else {})})
    return "child"


###############
# Cost checks (CR 8-3-1-3): an ability starts only if every cost step can be paid in full
###############


def enough(state: dict, ctx: dict, step: dict, default: str, op: str) -> bool:
    """Enough distinct objects the op may act on for a targeted cost step: each all_of part its n (or each ref)."""
    sel = step.get("target") or {}
    src = core.locate(state, core.src_iid(ctx))
    cause = {"kind": "effect", "source": core.src_iid(ctx), "controller": ctx["controller"],
             "num": src[2]["num"] if src else None}
    taken = set()
    for part in sel.get("all_of") or [sel]:
        whole = {**{k: v for k, v in sel.items() if k == "zone"}, **part}
        found = [h[2]["iid"] for h in core.matches(state, ctx, whole, default)
                 if (ctx.get("guess") and core.unseen(ctx, h[1], h[2]) or FITS[op](state, cause, h))
                 and h[2]["iid"] not in taken]
        need = max(len(core.ref_ids(state, ctx, part["ref"])) if "ref" in part else part.get("n", 1), 1)
        if len(found) < need:
            return False
        taken.update(found[:need])  # ponytail: greedy in part order as pick asks; exact while all_of is [ref, n]
    return True


def cost_check(op: str, default: str) -> None:
    """Register a targeted cost check over the op's own FITS (a card it may not act on cannot pay, CR 1-3-3)."""
    core.PAYABLE[op] = lambda state, ctx, step, spare: enough(state, ctx, step, default, op)


for COST_OP in ("rest", "set_active", "trash", "bounce", "to_deck", "to_hand", "ko", "power", "to_life"):
    cost_check(COST_OP, "field")
cost_check("play", "hand")


def count_check(op: str, zone: str, need: Callable) -> None:
    """Register a cost check that counts a zone of the stepping seat against the step's need."""
    core.PAYABLE[op] = lambda state, ctx, step, spare: core.zone_count(
        state, side_seat(ctx, step.get("side")), zone) >= need(step)


count_check("life_trash", "life", lambda step: step.get("n", 1))
count_check("mill", "deck", lambda step: step["n"] if isinstance(step["n"], int) else 1)
count_check("don_minus", "don_field", lambda step: step["n"])


@core.op("_noop")
def op_noop(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Placeholder step used by the self-check."""
    return "next"


def discard_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """Enough matching hand cards to trash."""
    seat = side_seat(ctx, step["side"])
    sel = {**step.get("target", {}), "side": "you" if seat == ctx["controller"] else "opponent", "zone": "hand"}
    return len(core.matches(state, ctx, sel, "hand")) >= core.num(state, ctx, step.get("n", 1))


def rest_don_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """Enough active DON!! after the DON!! already committed (an Event's own cost)."""
    return core.zone_count(state, ctx["controller"], "don_active") - spare >= step["n"]


def reveal_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """Enough matching hand cards to reveal (the target's n)."""
    sel = {"zone": "hand", **step.get("target", {})}
    return step["zone"] != "hand" or len(core.matches(state, ctx, sel, "hand")) >= core.num(state, ctx, sel.get("n", 1))


def life_face_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """'Turn N cards from the top': the top N exist and none is in that face state yet (review-engine-1 #6)."""
    top, n = life_top(state, ctx, step), step["target"].get("n")
    if step.get("pos") == "choose":
        return bool(top)                        # an end card not in that face yet
    return n is None or (len(top) >= n and all(h[2]["face_up"] is not step["face_up"] for h in top))


def life_to_hand_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """Enough Life cards, and nothing stops the player adding their own Life cards to the hand by an effect."""
    seat = side_seat(ctx, step.get("side"))
    barred = seat == ctx["controller"] and core.player_restricted(state, seat, "life_to_hand_by_own_effect")
    return not barred and core.zone_count(state, seat, "life") >= step.get("n", 1)


def don_return_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """Enough field DON!! (active ones when it says so), or enough given ones that go to the cost area rested."""
    zone = "don_given" if step.get("rested_to_cost_area") else "don_active" if step.get("active") else "don_field"
    return core.zone_count(state, side_seat(ctx, step.get("side")), zone) >= step.get("n", 1)


def don_give_payable(state: dict, ctx: dict, step: dict, spare: int) -> bool:
    """DON!! to give (all n of them unless 'up to', CR 8-3-1-3) and a Leader or Character of their owner."""
    p = core.player(state, side_seat(ctx, step.get("source_side")))
    need = 1 if step.get("up_to") else core.num(state, ctx, step["n"])
    # active DON!! the price rests first (an Event's own cost) cannot also be given (CR 8-3-1-3)
    held = spare if step.get("rested") is False and not step.get("given") and p["seat"] == ctx["controller"] else 0
    return len(give_pool(p, step, 0)) - held >= need and any(h[0] == p["seat"] and h[1] in ("leader", "characters")
                                                             for h in core.matches(state, ctx, step["to"]))


core.PAYABLE.update(discard=discard_payable, rest_don=rest_don_payable, reveal=reveal_payable,
                    life_face=life_face_payable, don_give=don_give_payable, don_return=don_return_payable,
                    life_to_hand=life_to_hand_payable,
                    shuffle=lambda state, ctx, step, spare: True)  # can_pay also reads effect steps: no check = payable


###############
# Self-check: slice abilities run as frames on a scratch state, decisions answered by hand
###############

def settle(state: dict, ev: list[dict], answers: list[dict]) -> None:
    """Run frames, answering each decision with the next given answer (else the first listed one)."""
    core.run_frames(state, ev)
    while state["choice"]:
        reply = answers.pop(0) if answers else core.choice_actions(state)[0]
        assert core.valid_answer(state, reply), f"invalid answer {reply} to {state['choice']}"
        core.answer(state, reply)
        core.run_frames(state, ev)


if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
    (DECK_1, LEADER_1), (DECK_2, LEADER_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    SC = core.new_state(DECK_1, DECK_2, LEADER_1, LEADER_2, 11)
    SC.update(phase="main", turn=4, active=2, first=1, turns={"1": 2, "2": 2})
    P1, P2 = core.player(SC, 1), core.player(SC, 2)
    for _ in range(5):
        core.add_don(SC, [], 2, 1, False)
    core.add_don(SC, [], 1, 2, True)
    # sealed: a 'you may' that only the hand can rule out is still asked, with "no" its only answer; one that public
    # facts rule out is not (no card of today has the first kind)
    for MAY_COST, MAY_ASKED in (({"names": ["Nobody"]}, True), ({"n": 99}, False)):
        MAY_SC = {**SC, "sealed": [1, 2], "frames": [], "choice": None}
        MAY_STEP = {"op": "may", "steps": [{"op": "trash", "target": {"n": 1, "zone": "hand", **MAY_COST}}]}
        MAY_F = core.push_frame(MAY_SC, 1, {**P1["leader"][0]}, steps=[MAY_STEP])
        P1["hand"].append(P1["deck"].pop(0))
        MAY_GOT = op_may(MAY_SC, [], MAY_F, MAY_STEP)
        P1["deck"].insert(0, P1["hand"].pop())
        assert (MAY_GOT, bool((MAY_SC["choice"] or {}).get("unusable"))) == (("wait", True) if MAY_ASKED else ("next", False))
    # a sealed hand is picked from blind in an order that does not say which card came last
    BLIND_HAND = [c["iid"] for c in P1["deck"][:6]]
    SEALED_SC = {**SC, "sealed": [1, 2]}
    BLIND = [core.dealt_blind(SEALED_SC, x) for x in (BLIND_HAND, BLIND_HAND[::-1], BLIND_HAND[3:] + BLIND_HAND[:3])]
    assert BLIND[0] == BLIND[1] == BLIND[2] and sorted(BLIND[0]) == sorted(BLIND_HAND), BLIND
    assert shown_hand(SC, {**P1, "hand": P1["deck"][:6]}) == BLIND_HAND, "an unsealed hand as it lies"
    assert shown_hand(SEALED_SC, {**P1, "hand": P1["deck"][:6]}) == BLIND[0] != BLIND_HAND
    PREY = core.grab(SC, 1, "ST01-006")
    PREY["rested"] = True
    KILLER = core.grab(SC, 2, "ST02-005")
    EV = []
    core.push_frame(SC, 2, KILLER, "ST02-005#1")
    settle(SC, EV, [{"kind": "choose", "targets": [PREY["iid"]]}])
    assert any(e["type"] == "ko" and e["iid"] == PREY["iid"] for e in EV) and P1["trash"][-1]["iid"] == PREY["iid"]
    BONNEY = core.grab(SC, 2, "ST02-007")
    TOP5 = [c["iid"] for c in P2["deck"][:5]]
    WANTED = next(c["iid"] for c in P2["deck"][:5] if "Supernovas" in core.info(c["num"])["types"])
    HAND = len(P2["hand"])
    core.push_frame(SC, 2, BONNEY, "ST02-007#1")
    settle(SC, EV, [{"kind": "choose", "targets": [WANTED]}])
    assert BONNEY["rested"] and len(P2["hand"]) == HAND + 1 and P2["hand"][-1]["iid"] == WANTED
    assert [c["iid"] for c in P2["deck"][-4:]] == [i for i in TOP5 if i != WANTED], "the rest at the bottom, in order"
    assert sum(d["rested"] for d in P2["cost_area"]) == 1, "Bonney's (1) rests one DON!!"
    KID = P2["leader"][0]
    KID["rested"] = True
    HAND = len(P2["hand"])
    core.push_frame(SC, 2, KID, "ST02-001#1")
    settle(SC, EV, [])
    assert not KID["rested"] and len(P2["hand"]) == HAND - 1 and sum(d["rested"] for d in P2["cost_area"]) == 4
    assert KID["opt"]["ST02-001#1"] == SC["turn"] and not core.can_pay(SC, core.ctx_of(2, KID), core.ABILITY[
        "ST02-001#1"]["cost"]), "Kid: (3) rested 3 DON!!, 1 left active"
    GIVEN = core.player(SC, 2)["characters"][0]
    core.attach(SC, 2, GIVEN, 1)
    DONS_BEFORE = len(P2["don_deck"])
    core.push_frame(SC, 2, KID, steps=[{"op": "_noop"}], cost=[{"op": "don_minus", "n": 2}])
    settle(SC, EV, [])
    assert SC["choice"] is None and len(P2["don_deck"]) == DONS_BEFORE + 2, "DON!! -2 returned two DON!!"
    SC["active"] = 1
    SCALPEL_DONS = sum(d["rested"] for d in P1["cost_area"])
    core.push_frame(SC, 1, P1["leader"][0], "ST02-015#2")
    settle(SC, EV, [])
    assert SCALPEL_DONS == 2 and sum(d["rested"] for d in P1["cost_area"]) == 0, "up to 2 DON!! set active (first answer)"
    BROOK = core.grab(SC, 1, "ST01-011")
    for DON_ in P1["cost_area"]:
        DON_["rested"] = True
    core.push_frame(SC, 1, BROOK, "ST01-011#1")
    settle(SC, EV, [{"kind": "choose", "targets": [P1["leader"][0]["iid"]]}, {"kind": "number", "value": 2}])
    assert len(P1["leader"][0]["attached_don"]) == 2, "Brook gives up to 2 rested DON!! to the Leader"
    LEAD = P1["leader"][0]
    MAY = [{"op": "may", "steps": [{"op": "draw", "n": 1}]}, {"op": "if", "cond": [{"op": "did"}],
                                                                "then": [{"op": "draw", "n": 1}]}]
    HAND = len(P1["hand"])
    core.push_frame(SC, 1, LEAD, steps=MAY)
    settle(SC, EV, [{"kind": "answer", "yes": True}])
    core.push_frame(SC, 1, LEAD, steps=MAY)
    settle(SC, EV, [{"kind": "answer", "yes": False}])
    assert len(P1["hand"]) == HAND + 2, "may: yes draws, then 'If you do' draws; no does neither"
    TRASH = len(P1["trash"])
    core.push_frame(SC, 1, LEAD, steps=[{"op": "mode", "pick": 1, "options": [[{"op": "draw", "n": 1}],
                                                                              [{"op": "mill", "side": "you", "n": 1}]]}])
    settle(SC, EV, [{"kind": "mode", "picks": [1]}])
    assert len(P1["trash"]) == TRASH + 1 and len(P1["hand"]) == HAND + 2, "mode: the second option ran"
    TOP3 = [c["iid"] for c in P1["deck"][:3]]
    core.push_frame(SC, 1, LEAD, steps=[{"op": "look", "zone": "deck_top", "side": "you", "n": 3},
                                        {"op": "to_deck", "pos": "choose", "target": {"ref": "rest"}}])
    settle(SC, EV, [{"kind": "top_bottom", "top": [TOP3[2]], "bottom": TOP3[:2]}])
    assert P1["deck"][0]["iid"] == TOP3[2] and [c["iid"] for c in P1["deck"][-2:]] == TOP3[:2], "top or bottom split"
    core.push_frame(SC, 1, LEAD, steps=[{"op": "draw", "n": 2, "up_to": True}])
    settle(SC, EV, [{"kind": "number", "value": 1}])
    assert len(P1["hand"]) == HAND + 3, "draw up to 2: the number decision picked 1 (CR 4-5-4)"
    TOP2 = [c["iid"] for c in P1["deck"][:2]]
    core.push_frame(SC, 1, LEAD, steps=[{"op": "look", "zone": "deck_top", "side": "you", "n": 2},
                                        {"op": "to_deck", "pos": "top_or_bottom", "target": {"ref": "rest"}}])
    core.run_frames(SC, EV)
    assert not core.valid_answer(SC, {"kind": "top_bottom", "top": TOP2[:1], "bottom": TOP2[1:]}), "one end for all"
    settle(SC, EV, [{"kind": "top_bottom", "top": [], "bottom": TOP2}])
    assert [c["iid"] for c in P1["deck"][-2:]] == TOP2, "top_or_bottom: both went to the bottom"
    CARD = P1["hand"][0]
    CUT = {"side": "you", "zone": "hand", "names": core.names_of(CARD["num"])}
    PRICE = core.play_cost(SC, 1, "hand", CARD)
    core.push_frame(SC, 1, LEAD, steps=[{"op": "next_play_cost", "target": CUT, "amount": -1, "until": "this_turn"}])
    settle(SC, EV, [])
    assert core.play_cost(SC, 1, "hand", CARD) == max(0, PRICE - 1) and core.cost_at(SC, 1, "hand", CARD) == max(
        0, PRICE), "a price cut, not a cost change"
    spend_price_cuts(SC, EV, 1, {"obj": CARD, "by_effect": False})
    assert core.play_cost(SC, 1, "hand", CARD) == PRICE and not core.rows(SC, "next_play_cost"), "one play uses it"
    TARGET = core.grab(SC, 2, "ST02-002")
    core.push_frame(SC, 1, BROOK, steps=[{"op": "remember", "target": {"ref": "it"}, "as": "given"}])
    SC["frames"][-1]["last"]["it"] = [TARGET["iid"]]
    settle(SC, EV, [])
    core.attach(SC, 2, TARGET, 2)
    GIVEN_TO = {"count": {"zone": "don_given", "side": "opponent", "of": {"kept": "given"}}}
    assert core.num(SC, core.ctx_of(1, BROOK), GIVEN_TO) == 2, "DON!! given to the card this card remembered"
    core.push_frame(SC, 1, BROOK, steps=[{"op": "attribute", "target": {"ref": "self"}, "attribute": "Wisdom"}])
    settle(SC, EV, [])
    assert core.obj_ok(SC, core.ctx_of(1, BROOK), {"attribute": ["Wisdom"]}, 1, "characters", BROOK)
    SC["active"] = 2
    GIVEN_N, RESTED_N = core.zone_count(SC, 2, "don_given"), core.zone_count(SC, 2, "don_rested")
    core.push_frame(SC, 2, KID, steps=[{"op": "_noop"}], cost=[{"op": "don_return", "side": "you", "n": 2,
                                                                "rested_to_cost_area": True}])
    settle(SC, EV, [])
    assert (core.zone_count(SC, 2, "don_given"), core.zone_count(SC, 2, "don_rested")) == (
        GIVEN_N - 2, RESTED_N + 2), "two given DON!! went to the cost area rested"
    for _ in range(2):
        core.move(SC, [], P2["deck"][0], "life", "setup")
    LIFE = P2["life"]
    LIFE[0]["face_up"], LIFE[-1]["face_up"] = True, False
    core.push_frame(SC, 2, KID, steps=[{"op": "life_face", "target": {"n": 1}, "face_up": True, "pos": "choose"}])
    settle(SC, EV, [])
    assert LIFE[-1]["face_up"], "top or bottom: only the bottom card could turn face-up, no prompt"
    for DON_ in P2["cost_area"]:
        DON_["rested"] = False
    ACTIVE_N = core.zone_count(SC, 2, "don_active")
    GIVE = [{"op": "don_give", "n": 1, "rested": False, "to": {"ref": "your_leader"}}]
    assert ACTIVE_N >= 1 and core.can_pay(SC, core.ctx_of(2, KID), GIVE, ACTIVE_N - 1) and not core.can_pay(
        SC, core.ctx_of(2, KID), GIVE, ACTIVE_N), "an Event's price leaves too few active DON!! to give (CR 8-3-1-3)"
    HAND = len(P2["hand"])
    core.push_frame(SC, 2, KID, steps=[{"op": "draw", "n": 1}],
                    cost=[{"op": "don_give", "n": ACTIVE_N + 1, "rested": False, "to": {"ref": "your_leader"}}])
    settle(SC, EV, [])
    assert len(P2["hand"]) == HAND, "a DON!! give cost paid short resolves nothing (CR 8-3-1-3-1)"
    core.check_invariants(SC)
    core.overlay(*CHECK_SAVED)
    COST_OPS = {s["op"] for rec in core.SPECS.values() for ab in rec.get("abilities", []) for s in ab.get("cost", [])}
    assert COST_OPS <= set(core.PAYABLE), f"spec cost ops with no payable check: {sorted(COST_OPS - set(core.PAYABLE))}"
    print(f"engine2.ops: self-check passed; {len([o for o in core.OPS if not o.startswith('_')])} ops, "
          f"{len(core.PAYABLE)} cost checks; Killer, Bonney, Kid, DON!! -2, Scalpel, Brook ran as frames; "
          f"yes_no, mode, top_bottom, number and choose decisions answered; one-end top_or_bottom, next_play_cost, "
          f"remember + of/kept, attribute, given DON!! to the cost area, a top-or-bottom Life face and a DON!! give "
          f"cost short of active DON!! checked")
