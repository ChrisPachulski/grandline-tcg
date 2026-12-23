"""Engine v2 game flow and the engine interface (contract.md "Rules engine interface", rules_gap 5.9): new_game,
pending, legal_actions, apply, and the driver that runs effect frames, the trigger queue, battle steps and turn
phases until a player must decide. State and events keep v1's shapes plus the v2 fields of rules_gap 5.2.
STEP_WATCHERS is an extension point: each is called with (state, events so far) before a turn phase step runs.
"""

###############
# Imports and constants
###############

import json
import os
import random
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core
from engine2 import ops as _ops  # noqa: F401 - registers step handlers

STEP_CAP = 20000       # driver steps per apply
FIRST_BATTLE_TURN = 2  # a seat's own turn count, CR 6-5-6-1
SELF_CHECK_TURNS = 80
LOOP_WATCH = 300       # driver steps in one apply before states are compared (R13)
LOOP_REPEATS = 3       # the same state this often with no decision between: a loop nobody can stop (CR 11-1-1-1)
# play-7: called before each turn phase step with (state, events so far); state["phase"] names the step about to run,
# so the steps before it are done (a client may show the Refresh, Draw and DON!! Phases as states of their own)
STEP_WATCHERS: list[Callable[[dict, list[dict]], None]] = []


###############
# Setup
###############


def load_cards() -> dict[str, dict]:
    """Card number -> card record plus effect_implemented (spec or vanilla); a fresh copy per call."""
    return {n: {**json.loads(json.dumps(c)), "effect_implemented": core.implemented(n)} for n, c in core.CARDS.items()}


def new_game(deck_a: list[str], deck_b: list[str], leader_a: str, leader_b: str, seed: int,
             first: int | None = 1, don: tuple | None = None, sealed: Sequence[int] = ()) -> dict:
    """Shuffled decks and DON!! decks; first=None asks a rolled seat (CR 5-2-1-4), else setup runs to the mulligan.
    sealed: the seats whose hidden cards never decide whether they are asked (core.sealed), from the first question on."""
    state = core.new_state(deck_a, deck_b, leader_a, leader_b, seed, dealt=False, don=don)
    if sealed:
        state["sealed"] = sorted(set(sealed))
    if first is None:
        state.update(phase="first_player", chooser=random.Random(f"{seed}:roll").choice((1, 2)))
        return state
    go_first(state, first, True)
    advance(state, [])
    return state


def go_first(state: dict, seat: int, first: bool) -> None:
    """The decided player goes first or second (CR 5-2-1-5); start-of-game effects come next."""
    starter = seat if first else core.other(seat)
    state.update(phase="start_game", first=starter, active=starter, mull_seat=starter, chooser=seat)


def step_start_game(state: dict, ev: list[dict]) -> None:
    """'At the start of the game' Leader effects, the chooser's first (CR 5-2-1-5-1), and the setup rule hooks."""
    state["phase"] = "deal"
    for seat in (core.other(state["chooser"]), state["chooser"]):  # the frame pushed last runs first
        lead = core.player(state, seat)["leader"][0]
        for rule in core.start_rules(lead["num"]):
            core.push_frame(state, seat, lead, steps=rule["steps"])
        core.hook(state, ev, "setup", seat, {})


def step_deal(state: dict, ev: list[dict]) -> None:
    """Opening hands (CR 5-2-1-6), then the first player's mulligan decision."""
    core.deal(state)
    state.update(phase="mulligan", mull_seat=state["first"])


def do_mulligan(state: dict, ev: list[dict], seat: int, redraw: bool) -> None:
    """Keep or redraw 5 once, first player first; then Life is dealt and turn 1 starts (CR 5-2-1-6, 5-2-1-7)."""
    p = core.player(state, seat)
    if redraw:
        for card in list(p["hand"]):
            core.move(state, ev, card, "deck", "mulligan")
        p["deck"] = core.shuffled(state, p["deck"])
        core.draw(state, ev, seat, core.HAND_SIZE, "deal")
    ev.append({"type": "mulligan", "seat": seat, "redraw": redraw})
    if seat == state["first"]:
        state["mull_seat"] = core.other(seat)
        return
    for q in state["players"]:
        for _ in range(core.info(q["leader"][0]["num"])["life"]):
            core.move(state, ev, q["deck"][0], "life", "life_setup", top=True)
    state.update(turn=0, active=state["first"], phase="refresh")


###############
# Turn phases (CR 6), one step per call so effects resolve between them
###############


def first_turn(state: dict, seat: int) -> bool:
    """True on the first player's first turn (no draw, 1 DON!!; CR 6-3-1, 6-4-1)."""
    return seat == state["first"] and state["turns"][str(seat)] == 1


def step_refresh(state: dict, ev: list[dict]) -> None:
    """Refresh Phase: 'until the start of your next turn' ends, start-of-turn effects fire (CR 6-2-1, 6-2-2)."""
    seat = state["active"]
    state["turn"] += 1
    state["turns"][str(seat)] += 1
    ev.append({"type": "turn", "turn": state["turn"], "active": seat})
    ev.append({"type": "phase", "phase": "refresh", "seat": seat})
    state["phase"] = "refresh_b"
    core.expire(state, "refresh", seat)
    core.emit(state, ev, {"type": "start_of_turn", "seat": seat})


def step_set_active(state: dict, ev: list[dict]) -> None:
    """Given DON!! return rested, then every rested card is set active (CR 6-2-3, 6-2-4)."""
    seat = state["active"]
    p = core.player(state, seat)
    for carrier in core.field(p):
        for don in list(carrier["attached_don"]):
            core.detach(state, ev, seat, carrier, don)
    for obj in core.field(p) + p["stage"] + p["cost_area"]:
        core.set_active(state, ev, obj, core.RULE)
    core.expire(state, "refreshed", seat)  # "will not become active in the next Refresh Phase" held through it
    state["phase"] = "draw"


def step_draw(state: dict, ev: list[dict]) -> None:
    """Draw Phase: 1 card, none on the first player's first turn (CR 6-3-1)."""
    seat = state["active"]
    ev.append({"type": "phase", "phase": "draw", "seat": seat})
    state["phase"] = "don"
    if not first_turn(state, seat):
        core.draw(state, ev, seat, 1, "draw")


def step_don(state: dict, ev: list[dict]) -> None:
    """DON!! Phase: 2 DON!! (1 on the first player's first turn), fewer if the DON!! deck is short (CR 6-4)."""
    seat = state["active"]
    ev.append({"type": "phase", "phase": "don", "seat": seat})
    state["phase"] = "main_start"
    placed = core.add_don(state, ev, seat, 1 if first_turn(state, seat) else 2, False, "don_phase")
    area = core.player(state, seat)["cost_area"]
    core.hook(state, ev, "don_phase", seat, {"placed": [d["iid"] for d in area[len(area) - placed:]]})


def step_main_start(state: dict, ev: list[dict]) -> None:
    """Main Phase begins: 'at the start of the Main Phase' effects (CR 6-5-1)."""
    seat = state["active"]
    ev.append({"type": "phase", "phase": "main", "seat": seat})
    state["phase"] = "main"
    core.emit(state, ev, {"type": "start_of_main", "seat": seat})
    core.fire_delayed(state, "start_of_main", seat)


def step_end(state: dict, ev: list[dict]) -> None:
    """End Phase: [End of Your Turn] effects first (CR 6-6-1-1-2)."""
    seat = state["active"]
    ev.append({"type": "phase", "phase": "end", "seat": seat})
    state["phase"] = "end_b"
    core.emit(state, ev, {"type": "end_phase", "seat": seat, "part": "your"})


def step_end_b(state: dict, ev: list[dict]) -> None:
    """Then [End of Your Opponent's Turn] effects (CR 6-6-1-1-2)."""
    state["phase"] = "end_c"
    core.emit(state, ev, {"type": "end_phase", "seat": state["active"], "part": "opponent"})


def step_end_c(state: dict, ev: list[dict]) -> None:
    """'At the end of this turn' effects, then 'until the end of the turn / End Phase' expire (CR 6-6-1-2)."""
    state["phase"] = "end_d"
    core.fire_delayed(state, "end_of_turn", state["active"])
    core.expire(state, "end", state["active"], "end_phase")


def step_end_d(state: dict, ev: list[dict]) -> None:
    """'During this turn' expires (CR 6-6-1-3), a deferred deck-out is judged, the next turn begins (CR 6-6-1-4)."""
    seat = state["active"]
    core.expire(state, "end", seat, "turn")
    losers = [int(s) for s, t in state["deck_out_end"].items() if t == state["turn"]]
    if losers:
        core.end_game(state, ev, 0 if len(losers) == 2 else core.other(losers[0]), "deck_out")
        return
    extra = state["extra_turns"][str(seat)]
    if extra:  # an extra turn after this one keeps the same turn player (effects.md 2.7 extra_turn)
        state["extra_turns"][str(seat)] = extra - 1
        state["phase"] = "refresh"
        return
    state.update(active=core.other(seat), phase="refresh")


TURN_STEPS = {"start_game": step_start_game, "deal": step_deal, "refresh": step_refresh, "refresh_b": step_set_active,
              "draw": step_draw, "don": step_don, "main_start": step_main_start, "end": step_end, "end_b": step_end_b,
              "end_c": step_end_c, "end_d": step_end_d}


###############
# Battle (CR 7)
###############


def battle_moved(state: dict, battle: dict) -> bool:
    """True when the attacker or the target left its area (CR 7-1-1-4, 7-1-2-3, 7-1-3-1-3)."""
    return not all((hit := core.alive(state, ref)) and hit[1] in ("leader", "characters")
                   for ref in (battle["att"], battle["tgt"]))


def declare_attack(state: dict, ev: list[dict], seat: int, iid: int, target: int) -> None:
    """Rest the attacker, open the battle, fire attack-step effects (CR 7-1-1)."""
    att, tgt = core.find(state, iid)[2], core.find(state, target)[2]
    core.rest(state, ev, att)
    state["battle"] = {"seat": seat, "attacker": iid, "target": target, "att": [iid, att["oid"]],
                       "tgt": [target, tgt["oid"]], "step": "attack", "blocker": None, "reached": False}
    core.emit(state, ev, {"type": "attack", "seat": seat, "iid": iid, "attacker": iid, "target": target})
    ev.append({"type": "step", "step": "attack"})
    for steps in attack_costs(state, core.find(state, iid)):  # paid whenever it attacks, before its triggers
        core.push_frame(state, seat, att, steps=[], cost=steps)
    core.hook(state, ev, "attack", seat, {"attacker": iid, "target": target})


def attack_costs(state: dict, hit: tuple[int, str, dict]) -> list[list[dict]]:
    """Cost step lists an attacker pays to attack (attack_cost rows: effects.md 2.7 attack_tax)."""
    return [r["steps"] for r in core.rows(state, "attack_cost") if core.row_covers(state, r, *hit, 0)]


def legal_blockers(state: dict) -> list[dict]:
    """The defender's active [Blocker] Characters this attack allows (once per battle; CR 7-1-2-1, 10-1-7)."""
    battle = state["battle"]
    seat = core.other(battle["seat"])
    if battle["blocker"] is not None or "Unblockable" in core.keywords(state, battle["attacker"]):
        return []
    out = []
    for card in core.player(state, seat)["characters"]:
        hit = (seat, "characters", card)
        if card["rested"] or card["iid"] == battle["target"] or "Blocker" not in core.keywords_at(state, *hit):
            continue
        if not any(core.restricted(state, *hit, what) for what in ("blocker", "block", "rest")):
            out.append(card)                    # 'cannot be rested' bars [Blocker] too (Advanced Rules Q&A)
    return out


def block(state: dict, ev: list[dict], seat: int, iid: int) -> None:
    """Rest the [Blocker]; it becomes the target (CR 10-1-4); [On Block] fires (CR 7-1-2-2)."""
    battle, card = state["battle"], core.find(state, iid)[2]
    core.rest(state, ev, card)
    battle.update(target=iid, tgt=[iid, card["oid"]], blocker=iid, step="counter")
    core.emit(state, ev, {"type": "block", "seat": seat, "iid": iid, "blocker": iid, "attacker": battle["attacker"]})
    ev.append({"type": "step", "step": "counter"})


def pay_don(state: dict, ev: list[dict], seat: int, n: int) -> None:
    """Rest n active DON!! to pay a card's cost (CR 2-7-2; the payer picks, DON!! are fungible here)."""
    for don in [d for d in core.player(state, seat)["cost_area"] if not d["rested"]][:n]:
        core.rest(state, ev, don)


def cast_event(state: dict, ev: list[dict], seat: int, card: dict, window: str) -> None:
    """Pay an Event's cost, trash it, then its [Main] or [Counter] effect resolves (CR 2-7-3, 8-4-2)."""
    pay_don(state, ev, seat, core.cost_at(state, seat, "hand", card))
    new = core.move(state, ev, card, "trash", "event" if window == "main" else "counter_event")
    core.emit(state, ev, {"type": "event_cast", "seat": seat, "iid": new["iid"], "num": new["num"]})
    core.push_frame(state, seat, new, core.window_ability(new["num"], window)["id"])


def event_usable(state: dict, seat: int, card: dict, window: str) -> bool:
    """An Event whose ability fits the window, whose cost and ability costs are payable (CR 8-3-1-3)."""
    ab = core.window_ability(card["num"], window)
    hit = (seat, "hand", card)
    if ab is None or core.player_restricted(state, seat, "play", hit):
        return False
    price = core.cost_at(state, *hit)
    if price > core.zone_count(state, seat, "don_active"):
        return False
    hand = core.player(state, seat)["hand"]
    spot = next(i for i, c in enumerate(hand) if c is card)
    hand.pop(spot)  # cast_event trashes the Event before its costs: it cannot pay them itself
    try:
        payable = core.can_pay(state, core.ctx_of(seat, card), ab.get("cost", []), price)
    finally:
        hand.insert(spot, card)
    return payable and core.conds_ok(state, core.ctx_of(seat, card), ab.get("conditions", []))


def counter_actions(state: dict) -> list[dict]:
    """Counter Step: a Counter card for the Leader or any Character (CR 7-1-3-1-1), or a [Counter] Event."""
    battle = state["battle"]
    seat = core.other(battle["seat"])
    p = core.player(state, seat)
    targets = [c["iid"] for c in core.field(p)]
    acts = []
    for card in p["hand"]:
        if core.category(card) == "event":
            if event_usable(state, seat, card, "counter"):
                acts.append({"kind": "counter", "iid": card["iid"]})
        elif core.counter_at(state, seat, card) > 0:  # a Character, or a card an effect gives a Counter (CR 1-3-1)
            acts += [{"kind": "counter", "iid": card["iid"], "target": t} for t in targets]
    return acts


def use_counter(state: dict, ev: list[dict], seat: int, action: dict) -> None:
    """Trash a Counter card (+its Counter this battle to the chosen card) or activate a [Counter] Event."""
    card, battle = core.find(state, action["iid"])[2], state["battle"]
    battle["countered"] = True  # the step now ends on the defender's pass only: the boost shows before damage
    if core.category(card) == "event":
        cast_event(state, ev, seat, card, "counter")
        ev.append({"type": "counter", "seat": seat, "iid": card["iid"], "target": battle["target"], "amount": 0})
        return
    amount = core.counter_at(state, seat, card)
    new = core.move(state, ev, card, "trash", "counter")
    target = core.find(state, action["target"])[2]
    core.add_row(state, {"kind": "power", "amount": amount, "targets": [[target["iid"], target["oid"]]],
                         "source": [new["iid"], new["oid"]], "controller": seat, "ctx": core.ctx_of(seat, new),
                         "until": {"at": "battle"}})
    ev.append({"type": "counter", "seat": seat, "iid": card["iid"], "target": target["iid"], "amount": amount})


def begin_damage(state: dict, ev: list[dict]) -> None:
    """Damage Step: attacker power >= target power wins; a Leader takes damage, a Character is K.O.'d (CR 7-1-4)."""
    battle = state["battle"]
    battle.update(step="damage", reached=True)
    ev.append({"type": "step", "step": "damage"})
    a_seat, a_zone, att = core.find(state, battle["attacker"])
    d_seat, d_zone, tgt = core.find(state, battle["target"])
    a_power, t_power = core.power_at(state, a_seat, a_zone, att), core.power_at(state, d_seat, d_zone, tgt)
    win = a_power >= t_power
    ev.append({"type": "battle_result", "attacker": att["iid"], "target": tgt["iid"], "attacker_power": a_power,
               "target_power": t_power, "win": win})
    if win and d_zone == "leader":
        kws = core.keywords_at(state, a_seat, a_zone, att)
        core.push_frame(state, a_seat, att, steps=[{"op": "_damage", "seat": d_seat, "battle": True,
                                                    "n": 2 if "Double Attack" in kws else 1,
                                                    "banish": "Banish" in kws, "source": att["iid"]}])
    elif win:
        core.push_frame(state, a_seat, att, steps=[{"op": "_battle_ko", "iid": tgt["iid"], "source": att["iid"]}])


@core.op("_battle_ko")
def op_battle_ko(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """The battle K.O. (CR 7-1-4-1-2) as a step, so a replacement may ask before it happens (rules_gap 5.7)."""
    hit = core.locate(state, step["iid"])
    cause = {"kind": "battle", "source": step["source"], "controller": f["controller"]}
    if hit is None or hit[1] != "characters":
        return "next"
    got = core.replace_step(state, ev, f, "ko", hit, cause, "rep")
    if got == "go":
        core.ko(state, ev, hit[2], cause)
    return "wait" if got == "wait" else "next"


def end_of_battle(state: dict, ev: list[dict]) -> None:
    """End of the battle: 'if this ... battles' and 'at the end of the battle' effects fire (CR 7-1-5-2)."""
    battle = state["battle"]
    if battle["reached"]:
        for one, two in ((battle["attacker"], battle["target"]), (battle["target"], battle["attacker"])):
            hit = core.locate(state, two)
            core.emit(state, ev, {"type": "battles", "battler": one, "iid": two, "seat": hit[0] if hit else 0})
    core.emit(state, ev, {"type": "battle_end", "attacker": battle["attacker"], "target": battle["target"]})
    core.fire_delayed(state, "battle")
    battle["step"] = "expire"


def battle_step(state: dict, ev: list[dict]) -> bool:
    """Advance the battle one step; False while the defender must decide (block or counter)."""
    battle = state["battle"]
    step = battle["step"]
    if step in ("attack", "block", "counter", "counter_done") and battle_moved(state, battle):
        battle["step"] = "end"
    elif step == "attack":
        battle["step"] = "block"
        ev.append({"type": "step", "step": "block"})
    elif step == "block":
        if legal_blockers(state):
            return False
        battle["step"] = "counter"
        ev.append({"type": "step", "step": "counter"})
    elif step == "counter":
        # after a Counter the defender passes (CR 7-1-3-1); in a sealed game a defender holding cards is always asked
        if (counter_actions(state) or battle.get("countered")
                or (core.sealed(state, core.other(battle["seat"]))
                    and core.player(state, core.other(battle["seat"]))["hand"])):
            return False
        begin_damage(state, ev)
    elif step == "counter_done":
        begin_damage(state, ev)
    elif step == "damage":
        battle["step"] = "end"
    elif step == "end":
        end_of_battle(state, ev)
    else:
        core.expire(state, "battle")  # 'during this battle' ends, CR 7-1-5-3/4
        state["battle"] = None
    return True


###############
# Main Phase actions (CR 6-5)
###############


@core.op("_play_hand")
def op_play_hand(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Main-phase play of a Character or Stage: pay, the fifth-Character trash if needed, play (CR 2-7-2, 3-7-6-1)."""
    seat, _, card = core.find(state, step["iid"])
    if not f["answers"].get("_paid"):
        pay_don(state, ev, seat, step["cost"])
        f["answers"]["_paid"] = True
    return core.play_card(state, ev, f, card, False, False, "sixth")


def attackers(state: dict, seat: int) -> list[tuple[tuple[int, str, dict], bool]]:
    """(hit, may attack the Leader) for each card that can attack now (CR 3-7-4, 6-5-6-1, 10-1-1, 10-1-6)."""
    if state["turns"][str(seat)] < FIRST_BATTLE_TURN:
        return []
    p, out = core.player(state, seat), []
    for zone, obj in [("leader", c) for c in p["leader"]] + [("characters", c) for c in p["characters"]]:
        hit = (seat, zone, obj)
        barred = core.restricted(state, *hit, "attack") or core.restricted(state, *hit, "rest")  # (Q&A as blocks)
        if obj["rested"] or barred or not all(
                core.can_pay(state, core.ctx_of(seat, obj), steps) for steps in attack_costs(state, hit)):
            continue
        if zone == "leader" or obj["played"] != state["turn"]:
            out.append((hit, True))
            continue
        kws = core.keywords_at(state, *hit)
        if "Rush" in kws or core.permitted(state, *hit, "attack_when_played"):
            out.append((hit, True))
        elif "Rush: Character" in kws or core.permitted(state, *hit, "attack_characters_when_played"):
            out.append((hit, False))
    return out


def attack_actions(state: dict, seat: int) -> list[dict]:
    """Attacker + target pairs: the Leader or a rested Character, active ones where permitted (CR 7-1)."""
    opp = core.player(state, core.other(seat))
    acts = []
    for hit, leader_ok in attackers(state, seat):
        targets = []
        if leader_ok and not core.restricted(state, *hit, "attack_leader") and not core.player_restricted(
                state, seat, "attack_leader"):
            targets.append(opp["leader"][0]["iid"])
        active_ok = core.permitted(state, *hit, "attack_active")
        targets += [c["iid"] for c in opp["characters"] if c["rested"] or active_ok]
        info = {"hit": hit, "targets": targets}
        core.hook(state, [], "attack_targets", seat, info)  # extensions may narrow them (forced targets)
        acts += [{"kind": "attack", "iid": hit[2]["iid"], "target": t} for t in info["targets"]]
    return acts


def activations(state: dict, seat: int) -> list[dict]:
    """[Activate: Main] abilities whose zone, [Once Per Turn], conditions and costs allow them (CR 10-2-2)."""
    p, acts = core.player(state, seat), []
    for zone in core.FIELD_ZONES + core.AWAY_ZONES:
        for obj in p[zone]:
            for ab in core.abilities(obj["num"], "activate"):
                ctx = core.ctx_of(seat, obj)
                if (core.zone_ok(ab, zone) and obj["opt"].get(ab["id"]) != state["turn"]
                        and not core.negated(state, seat, zone, obj) and core.conds_ok(
                            state, ctx, ab.get("conditions", [])) and core.can_pay(state, ctx, ab.get("cost", []))):
                    acts.append({"kind": "activate", "iid": obj["iid"], "effect": ab["id"]})
    return acts


def main_actions(state: dict, seat: int) -> list[dict]:
    """Play (Characters, Stages, [Main] Events), give one DON!! per carrier, activate, attack, end the turn."""
    p, acts = core.player(state, seat), []
    active = core.zone_count(state, seat, "don_active")
    for card in p["hand"]:
        hit = (seat, "hand", card)
        kind = core.category(card)
        if kind == "event":
            ok = event_usable(state, seat, card, "main")
        else:
            ok = core.play_cost(state, *hit) <= active and not core.player_restricted(state, seat, "play", hit)
        if ok and kind in ("character", "stage", "event"):
            acts.append({"kind": "play", "iid": card["iid"], "from_zone": "hand"})
    if active:
        acts += [{"kind": "give_don", "target": c["iid"]} for c in core.field(p)]
    return acts + activations(state, seat) + attack_actions(state, seat) + [{"kind": "end_turn"}]


###############
# Engine interface
###############


def pending(state: dict) -> dict:
    """Who decides next and what: first_player, mulligan, main, block, counter, a frame decision, game_over."""
    if state["phase"] == "game_over":
        return {"seat": 0, "kind": "game_over", "winner": state["winner"], "reason": state["reason"],
                "draw": state["draw"]}
    if state["choice"]:
        return dict(state["choice"])
    if state["phase"] == "first_player":
        return {"seat": state["chooser"], "kind": "first_player"}
    if state["phase"] == "mulligan":
        return {"seat": state["mull_seat"], "kind": "mulligan"}
    battle = state["battle"]
    if battle and battle["step"] in ("block", "counter"):
        return {"seat": core.other(battle["seat"]), "kind": battle["step"], "attacker": battle["attacker"],
                "target": battle["target"]}
    return {"seat": state["active"], "kind": "main"}


def legal_actions(state: dict, seat: int) -> list[dict]:
    """Every action seat may take now (a frame decision lists at most core.CHOICE_CAP); empty if not deciding."""
    pend = pending(state)
    if pend["seat"] != seat:
        return []
    kind = pend["kind"]
    if state["choice"]:
        return core.choice_actions(state)
    if kind == "first_player":
        return [{"kind": "go_first", "first": True}, {"kind": "go_first", "first": False}]
    if kind == "mulligan":
        return [{"kind": "keep"}, {"kind": "mulligan"}]
    if kind == "block":
        return [{"kind": "block", "iid": c["iid"]} for c in legal_blockers(state)] + [{"kind": "no_block"}]
    if kind == "counter":
        return counter_actions(state) + [{"kind": "no_counter"}]
    return main_actions(state, seat)


def is_legal(state: dict, seat: int, action: dict) -> bool:
    """True when seat is deciding and the action is one of its options (any valid answer for a frame decision)."""
    if pending(state)["seat"] != seat:
        return False
    if state["choice"]:
        return core.valid_answer(state, action)
    if action.get("kind") == "give_don" and "don" in action:  # fungible DON!!: the client names the one it clicked
        active = [d["iid"] for d in core.player(state, seat)["cost_area"] if not d["rested"]]
        return action["don"] in active and {"kind": "give_don", "target": action.get("target")} in legal_actions(
            state, seat)
    return action in legal_actions(state, seat)


def loop_key(state: dict) -> str:
    """What a loop repeats (CR 11-1-1): every card's place and state, effect kinds, queued and running effects."""
    zones = [[(o["iid"], o.get("rested"), len(o.get("attached_don", []))) for o in p[z]] for p in state["players"]
             for z in core.ZONES]
    kinds = sorted({(r["kind"], r.get("what", ""), r.get("keyword", ""), r["source"][0]) for r in state["effects"]})
    queue = [(e["ab"], e["src"][0]) for s in ("1", "2") for e in state["queue"][s]]
    frames = [(f["ab"], f["src"][0], f["phase"], f["stack"]) for f in state["frames"]]
    battle = state["battle"] and (state["battle"]["attacker"], state["battle"]["target"], state["battle"]["step"])
    return json.dumps([zones, kinds, queue, frames, battle, state["phase"], state["turn"]])


def advance(state: dict, ev: list[dict]) -> None:
    """Run frames, then queued effects, then battle steps, then turn phases until a decision or game over."""
    seen = {}
    for step in range(STEP_CAP):
        if state["phase"] == "game_over" or state["choice"]:
            return
        if step >= LOOP_WATCH:                       # ponytail: long runs only; loops with a choice unjudged
            key = loop_key(state)
            seen[key] = seen.get(key, 0) + 1
            if seen[key] >= LOOP_REPEATS:
                core.end_game(state, ev, 0, "loop")  # neither player can stop it: a draw (CR 11-1-1-1)
                return
        if state["frames"]:
            core.run_frames(state, ev)
        elif state["queue"]["1"] or state["queue"]["2"]:
            core.start_next(state, ev)
        elif state["battle"]:
            if not battle_step(state, ev):
                return
        elif state["phase"] in TURN_STEPS:
            for watch in STEP_WATCHERS:
                watch(state, ev)
            TURN_STEPS[state["phase"]](state, ev)
        else:
            return
    raise RuntimeError(f"advance did not settle in {STEP_CAP} steps")


def powers(state: dict) -> dict[int, int]:
    """iid -> current power of every Leader and Character in play."""
    return {c["iid"]: core.power_at(state, p["seat"], zone, c) for p in state["players"]
            for zone in ("leader", "characters") for c in p[zone]}


def sealed_only(state: dict) -> int:
    """How far the batch counter is set back when the pending question is one only a sealed seat gets: by its answer
    (1) and by the second run of the step that asked (1). The counter then runs as in a game that never asked, so
    the simultaneous-effect order and the AI's sampling do not depend on sealing."""
    c, battle = state["choice"], state["battle"]
    if c:
        return (1 if c["key"] == "use" else 2) if c.get("unusable") or c.get("forced") or c.get("extra") else 0
    return int(bool(battle and battle["step"] == "counter" and not battle.get("countered") and not counter_actions(state)))


def apply(state: dict, seat: int, action: dict) -> list[dict]:
    """Apply one legal action (ValueError otherwise), run everything automatic, return the events."""
    if not is_legal(state, seat, action):
        raise ValueError(f"illegal action for seat {seat}: {action}")
    before, ev, kind = powers(state), [], action["kind"]
    state["batch"] += 1 - sealed_only(state)
    state["picked"] = []
    if state["choice"]:
        core.answer(state, action)
    elif kind == "go_first":
        go_first(state, seat, action["first"])
    elif kind in ("keep", "mulligan"):
        do_mulligan(state, ev, seat, kind == "mulligan")
    elif kind == "play":
        card = core.find(state, action["iid"])[2]
        if core.category(card) == "event":
            cast_event(state, ev, seat, card, "main")
        else:
            core.push_frame(state, seat, card, steps=[{"op": "_play_hand", "iid": card["iid"],
                                                       "cost": core.play_cost(state, seat, "hand", card)}])
    elif kind == "give_don":
        don = next(d for d in core.player(state, seat)["cost_area"] if not d["rested"]
                   and d["iid"] == action.get("don", d["iid"]))
        core.give_don(state, ev, don, core.find(state, action["target"])[2])
    elif kind == "activate":
        core.push_frame(state, seat, core.find(state, action["iid"])[2], action["effect"])
    elif kind == "attack":
        declare_attack(state, ev, seat, action["iid"], action["target"])
    elif kind == "end_turn":
        state["phase"] = "end"
    elif kind == "block":
        block(state, ev, seat, action["iid"])
    elif kind == "no_block":
        state["battle"]["step"] = "counter"
        ev.append({"type": "step", "step": "counter"})
    elif kind == "counter":
        use_counter(state, ev, seat, action)
    elif kind == "no_counter":
        state["battle"]["step"] = "counter_done"  # moved check first (CR 7-1-3-1-3)
    advance(state, ev)
    after = powers(state)
    return ev + [{"type": "power_change", "iid": i, "power": v} for i, v in after.items() if before.get(i) != v]


###############
# Self-check: two first-legal-action games under invariants, illegal actions, the fifth-Character trash
###############

def first_policy_game(seed: int) -> dict:
    """A game where every seat takes its first legal action, checked after every action."""
    (deck_1, leader_1), (deck_2, leader_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    state = new_game(deck_1, deck_2, leader_1, leader_2, seed, None)
    while state["phase"] != "game_over":
        pend = pending(state)
        apply(state, pend["seat"], legal_actions(state, pend["seat"])[0])
        core.check_invariants(state)
        assert state["turn"] <= SELF_CHECK_TURNS, f"seed {seed} passed {SELF_CHECK_TURNS} turns"
    return state


if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
    GAMES = [first_policy_game(seed) for seed in (1, 2)]
    assert all(g["winner"] in (1, 2) or g["draw"] for g in GAMES)
    (CHECK_DECK_1, CHECK_LEADER_1), (CHECK_DECK_2, CHECK_LEADER_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    REFUSED = new_game(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEADER_1, CHECK_LEADER_2, 3)
    for BAD in ({"kind": "end_turn"}, {"kind": "keep", "extra": 1}):
        try:
            apply(REFUSED, 1, BAD)
            raise AssertionError(f"accepted {BAD}")
        except ValueError:
            pass
    FULL = new_game(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEADER_1, CHECK_LEADER_2, 5)
    apply(FULL, 1, {"kind": "keep"})
    apply(FULL, 2, {"kind": "keep"})
    for NUM in ("ST01-003", "ST01-008", "ST01-009", "ST01-010", "ST01-006"):
        core.grab(FULL, 1, NUM)
    core.add_don(FULL, [], 1, 1, False)
    CHEAP = next(c for c in core.player(FULL, 1)["hand"] + core.player(FULL, 1)["deck"]
                 if core.category(c) == "character" and (core.info(c["num"])["cost"] or 0) <= 2)
    if CHEAP not in core.player(FULL, 1)["hand"]:
        CHEAP = core.move(FULL, [], CHEAP, "hand", "test")
    assert {"kind": "play", "iid": CHEAP["iid"], "from_zone": "hand"} in legal_actions(FULL, 1), "play at 5 offered"
    apply(FULL, 1, {"kind": "play", "iid": CHEAP["iid"], "from_zone": "hand"})
    SIXTH = pending(FULL)
    assert SIXTH["kind"] == "choose" and SIXTH["purpose"] == "trash_for_sixth" and len(SIXTH["options"]) == 5
    VICTIM = SIXTH["options"][0]
    SIXTH_EV = apply(FULL, 1, {"kind": "choose", "targets": [VICTIM]})
    assert core.find(FULL, VICTIM)[1] == "trash" and not any(e["type"] == "ko" for e in SIXTH_EV), "rule trash, no K.O."
    assert core.find(FULL, CHEAP["iid"])[1] == "characters" and len(core.player(FULL, 1)["characters"]) == 5
    core.add_don(FULL, [], 1, 2, False)
    PICKED_DON = [d for d in core.player(FULL, 1)["cost_area"] if not d["rested"]][-1]
    LEAD_1 = core.player(FULL, 1)["leader"][0]
    assert not is_legal(FULL, 1, {"kind": "give_don", "target": LEAD_1["iid"], "don": -1})
    apply(FULL, 1, {"kind": "give_don", "target": LEAD_1["iid"], "don": PICKED_DON["iid"]})
    assert [d["iid"] for d in LEAD_1["attached_don"]] == [PICKED_DON["iid"]], "the named DON!! is the one given"
    core.check_invariants(FULL)
    # play-7: a watcher sees each turn phase step about to run, in CR 6 order, with the events so far
    WATCHED: list[tuple[str, int]] = []
    STEP_WATCHERS.append(lambda state, ev: WATCHED.append((state["phase"], len(ev))))
    try:
        WATCH_EV = apply(FULL, 1, {"kind": "end_turn"})
    finally:
        STEP_WATCHERS.pop()
    assert [p for p, _ in WATCHED][:9] == ["end", "end_b", "end_c", "end_d", "refresh", "refresh_b", "draw", "don",
                                           "main_start"], WATCHED
    assert [n for _, n in WATCHED] == sorted(n for _, n in WATCHED) and WATCHED[-1][1] <= len(WATCH_EV), WATCHED
    assert not STEP_WATCHERS, "the self-check leaves no watcher behind"
    core.overlay(*CHECK_SAVED)
    print(f"engine2.game: self-check passed; first-legal games {[(g['winner'], g['reason'], g['turn']) for g in GAMES]}, "
          f"illegal actions refused, fifth-Character trash (CR 3-7-6-1) is a rule trash, give_don names its DON!!; "
          f"turn step watchers see {[p for p, _ in WATCHED]}")
