"""Engine v2 AI (rules_gap 6, R10): a card-agnostic evaluator whose weights live in AI_WEIGHTS; at a main-phase
decision a time-boxed beam search over the AI's own turn on determinized samples (D8: hidden cards are redealt from
what the AI could know, never read); every other decision by 1-ply copy-apply-evaluate; an exact counter and block
solver over the minimal Counter-Character sets and every subset of [Counter] Events with their answers. Think time
follows D9 through LIMITS. It never reads a card number.
"""

###############
# Imports and constants
###############

import itertools
import json
import math
import os
import pickle
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core, game

AI_WEIGHTS = {"terminal": 1_000_000, "life_base": 3000, "life_step": 1500, "hand": 1300, "hand_counter": 1.0,
              "power": 500, "cost": 400, "Blocker": 800, "Double Attack": 1500, "Banish": 500, "Unblockable": 700,
              "Rush": 0, "Rush: Character": 0, "active_blocker": 400, "don": 400, "stage": 600, "pressure": 1200,
              "later": 0.5, "potential": 2000, "deck_low": 2000,
              "face_up_life": 200}            # rules_gap 6.3; tuned by self-play (research/build/ai-2.md)
LIMITS = {"width": 3, "depth": 12, "samples": 3, "children": 400, "plans": 4, "main_beam": 0.8, "main_total": 1.2,
          "sub_samples": 2, "options": 24, "counter_sets": 4, "sim_options": 6,
          "macros": 1, "sub_total": 0.15}     # D9: 1.5 s main, 0.2 s sub-decision, less one simulation
FAST = {**LIMITS, "width": 2, "depth": 4, "samples": 1, "children": 24, "plans": 2, "sub_samples": 1, "options": 6,
        "counter_sets": 2, "sim_options": 3}  # self-check games and callers that only need legal play
NO_RUSH = {"main_beam": 40.0, "main_total": 60.0, "sub_total": 30.0}  # the self-check's clocks: every search is
# bounded by its counts and ends as soon on a quiet machine, but a deadline a busy machine overruns cuts it to its
# first branch, a different answer: the check then failed at import and a server did not start (seen at load 15+)
# Rookie looks only at the immediate exchange. Other levels can plan through DON!! attachments.
ROOKIE = {**FAST, **NO_RUSH, "width": 1, "depth": 1, "children": 10, "plans": 1,
          "options": 3, "counter_sets": 1, "sim_options": 2, "macros": 0}
# Opponents for beginners play and attack like a Rookie and let more through. counters: in how many of twelve positions
# they look at their Counter cards at all. Always defending at low Life instead made matches half as long again.
DECKHAND = {**ROOKIE, "counters": 0, "blocks": 0}
SAILOR = {**ROOKIE, "counters": 5}
MATE = {**ROOKIE, "counters": 10}
# Veterans bridge power gaps. Captains also budget for enemy counters when planning a DON!! attack.
VETERAN = {**FAST, **NO_RUSH, "margin": 0}
STYLES = ("pressure", "control", "guard")
ROLLOUT_CAP = 120                             # answers per rollout
STOP_KINDS = ("game_over", "main", "mulligan", "first_player")
SELF_CHECK_SEED = 3


###############
# Simulation steps and determinization (D8: no peeking at hidden cards)
###############


def copy_state(state: dict) -> dict:
    """Deep copy by pickle round trip (2.4x faster than JSON on a turn-10 state)."""
    return pickle.loads(pickle.dumps(state, pickle.HIGHEST_PROTOCOL))


def sim_apply(state: dict, seat: int, action: dict) -> None:
    """game.apply for simulations: the same dispatch without its legality check and power-change events."""
    ev, kind = [], action["kind"]  # ponytail: mirrors game.apply (2x faster); the self-check game proves them equal
    if kind in ("go_first", "keep", "mulligan"):
        game.apply(state, seat, action)
        return
    state["batch"] += 1
    state["picked"] = []
    if state["choice"]:
        core.answer(state, action)
    elif kind == "play":
        card = core.find(state, action["iid"])[2]
        if core.category(card) == "event":
            game.cast_event(state, ev, seat, card, "main")
        else:
            core.push_frame(state, seat, card, steps=[{"op": "_play_hand", "iid": card["iid"],
                                                       "cost": core.play_cost(state, seat, "hand", card)}])
    elif kind == "give_don":
        don = next(d for d in core.player(state, seat)["cost_area"] if not d["rested"])
        core.give_don(state, ev, don, core.find(state, action["target"])[2])
    elif kind == "activate":
        core.push_frame(state, seat, core.find(state, action["iid"])[2], action["effect"])
    elif kind == "attack":
        game.declare_attack(state, ev, seat, action["iid"], action["target"])
    elif kind == "end_turn":
        state["phase"] = "end"
    elif kind == "block":
        game.block(state, ev, seat, action["iid"])
    elif kind == "no_block":
        state["battle"]["step"] = "counter"
    elif kind == "counter":
        game.use_counter(state, ev, seat, action)
    elif kind == "no_counter":
        state["battle"]["step"] = "counter_done"
    game.advance(state, ev)


def kept_ids(state: dict, seat: int) -> set[int]:
    """Hidden cards whose identity seat knows: revealed by any effect, or looked at by seat's own effects (D8)."""
    out = set()
    for f in state["frames"]:
        out |= set(f["last"].get("revealed", []))
        if f["controller"] == seat:
            out |= set(f["looked"])  # the other seat's looks, picks and refs stay secret: iids stay, identities redeal
    return out


def determinize(state: dict, seat: int, k: int = 0) -> dict:
    """Sample k: a copy where the identities of the cards seat cannot see are redealt among their hidden places."""
    out, keep = copy_state(state), kept_ids(state, seat)
    rng = random.Random(f"{state['seed']}:ai:{state['turn']}:{state['batch']}:{seat}:{k}")
    for p in out["players"]:
        zones = ("deck", "life") if p["seat"] == seat else ("deck", "life", "hand")
        slots = sorted((c for z in zones for c in p[z] if c["iid"] not in keep and not (z == "life" and c["face_up"])),
                       key=lambda c: c["iid"])
        nums = sorted(c["num"] for c in slots)  # the multiset only: the real arrangement never reaches the sample
        rng.shuffle(nums)
        for card, num in zip(slots, nums):
            card["num"] = num
    out["seed"] = rng.randrange(2 ** 31)        # simulated shuffles do not replay the real ones
    return out


###############
# Evaluator (rules_gap 6.3)
###############


def expires_now(state: dict, row: dict) -> bool:
    """True for a row that ends with this battle or at the end of this turn (CR 6-6-1-2, 6-6-1-3, 7-1-5-3)."""
    u, tp = row["until"], state["active"]
    return u["at"] == "battle" or (u["at"] == "end" and u.get("seat") == tp and u["n"] <= state["turns"][str(tp)])


def lasting_power(state: dict, seat: int, zone: str, obj: dict) -> int:
    """Power that outlasts this turn: current power less given DON!! and this turn's or this battle's changes."""
    power = core.power_at(state, seat, zone, obj)
    if state["active"] == seat:
        power -= 1000 * len(obj["attached_don"])
    return power - sum(r["amount"] for r in core.rows(state, "power")
                       if expires_now(state, r) and core.row_covers(state, r, seat, zone, obj, 0))


def row_of(state: dict, seat: int, zone: str, obj: dict) -> dict:
    """A Leader or Character as the evaluator reads it: lasting power, keywords, worth as a Character."""
    w, kws = AI_WEIGHTS, core.keywords_at(state, seat, zone, obj)
    power = lasting_power(state, seat, zone, obj)
    cost = core.info(obj["num"])["cost"] or 0 if zone == "characters" else 0  # printed: one query less per card
    value = w["power"] * power / 1000 + w["cost"] * cost + sum(w.get(k, 0) for k in kws)
    value += w["active_blocker"] if "Blocker" in kws and not obj["rested"] else 0
    return {"obj": obj, "power": power, "kws": kws, "value": value}


def board(state: dict, seat: int) -> list[dict]:
    """seat's Leader then its Characters as evaluator rows."""
    p = core.player(state, seat)
    return [row_of(state, seat, "leader", p["leader"][0])] + [row_of(state, seat, "characters", c)
                                                               for c in p["characters"]]


def life_value(n: int) -> float:
    """Worth of n Life cards, each worth more as Life falls."""
    w = AI_WEIGHTS
    return sum(w["life_base"] + w["life_step"] * max(0, 5 - k) for k in range(1, n + 1))


def side_value(state: dict, seat: int, rows: list[dict]) -> float:
    """Life, hand, Characters, DON!!, Stage; face-up Life and a short deck cost."""
    w, p = AI_WEIGHTS, core.player(state, seat)
    value = life_value(len(p["life"])) + sum(r["value"] for r in rows[1:])
    value += sum(w["hand"] + w["hand_counter"] * (core.info(c["num"])["counter"] or 0) for c in p["hand"])
    value += w["don"] * core.zone_count(state, seat, "don_field") + w["stage"] * len(p["stage"])
    return value - w["face_up_life"] * sum(c["face_up"] for c in p["life"]) - w["deck_low"] * max(0, 5 - len(p["deck"]))


def threat(attack: list[dict], guard: list[dict], walls: int) -> int:
    """Attackers at or above the defending Leader's power, less the [Blocker]s that can stop them."""
    return max(0, sum(r["power"] >= guard[0]["power"] for r in attack) - walls)


def evaluate(state: dict, seat: int, style: str = "") -> float:
    """seat's view: terminal +/- AI_WEIGHTS terminal, else own terms minus the opponent's, plus the threats."""
    w = AI_WEIGHTS
    if state["phase"] == "game_over":
        return 0 if state["draw"] else (w["terminal"] if state["winner"] == seat else -w["terminal"])
    act = state["active"] or 1
    idle = core.other(act)
    rows = {s: board(state, s) for s in (act, idle)}
    lives = {s: len(core.player(state, s)["life"]) for s in (act, idle)}
    walls_act = sum("Blocker" in r["kws"] and not r["obj"]["rested"] for r in rows[act][1:])
    walls_idle = sum("Blocker" in r["kws"] for r in rows[idle][1:])
    soon = threat(rows[idle], rows[act], walls_act) * (2 if lives[act] <= 2 else 1)     # the idle seat attacks next
    later = threat(rows[act], rows[idle], walls_idle) * (2 if lives[idle] <= 2 else 1)  # then the active seat again
    edge = (side_value(state, act, rows[act]) - side_value(state, idle, rows[idle])
            + w["pressure"] * (w["later"] * later - soon))
    value = edge if seat == act else -edge
    # Evaluate from this captain's perspective, including when deciding a block or counter.
    # Only public board state and the captain's own hand count are used for the preferences.
    if style:
        rival = core.other(seat)
        if style == "pressure":
            value -= 4100 * lives[rival]
            value += 900 * sum(r["power"] >= rows[rival][0]["power"] for r in rows[seat][1:])
        elif style == "control":
            value -= 1.35 * sum(r["value"] for r in rows[rival][1:])
            value += 600 * len(rows[seat])
        elif style == "guard":
            value += 2600 * lives[seat] + 500 * len(core.player(state, seat)["hand"])
            value += 2100 * sum("Blocker" in r["kws"] and not r["obj"]["rested"] for r in rows[seat][1:])
    return value


def potential(state: dict, seat: int) -> float:
    """Attacks seat can still make this turn at or above the opposing Leader's power (beam ranking only)."""
    opp = core.other(seat)
    goal = core.power_at(state, opp, "leader", core.player(state, opp)["leader"][0])
    return AI_WEIGHTS["potential"] * sum(ok and core.power_at(state, *hit) >= goal
                                         for hit, ok in game.attackers(state, seat))


###############
# Analytic defence: the rollout policy and the opponent model inside simulations
###############


def keep_worth(card: dict) -> int:
    """Printed worth of a hand card, for which Counter card to give up first (cheapest first)."""
    rec = core.info(card["num"])
    return 400 * (rec["cost"] or 0) + (rec["power"] or 0) // 2


def battle_facts(state: dict) -> tuple[int, int, tuple, set]:
    """(attacker power, target power, target hit, attacker keywords) of the current battle."""
    battle = state["battle"]
    a_hit, t_hit = core.find(state, battle["attacker"]), core.find(state, battle["target"])
    return core.power_at(state, *a_hit), core.power_at(state, *t_hit), t_hit, core.keywords_at(state, *a_hit)


def hit_loss(state: dict, seat: int, hit: tuple, hits: int, banish: bool) -> float:
    """What seat loses if the attack on hit succeeds: Life cards (defeat at 0 Life, CR 7-1-4-1-1) or the Character."""
    if hit[1] != "leader":
        return row_of(state, seat, hit[1], hit[2])["value"]
    life = len(core.player(state, seat)["life"])
    if life == 0:
        return AI_WEIGHTS["terminal"]
    n = min(hits, life)
    return life_value(life) - life_value(life - n) - (0 if banish else n * AI_WEIGHTS["hand"])


def counter_cards(state: dict, seat: int) -> list[tuple[int, dict]]:
    """(Counter value, card) of seat's Counter Characters for the attacked card, least worth keeping first."""
    target = state["battle"]["target"]
    ids = {a["iid"] for a in game.counter_actions(state) if a.get("target") == target}
    cards = [(core.counter_at(state, seat, c), c) for c in core.player(state, seat)["hand"] if c["iid"] in ids]
    return sorted(cards, key=lambda vc: (vc[0], keep_worth(vc[1])))


def counter_sets(cards: list[tuple[int, dict]], need: int, cap: int) -> list[list[dict]]:
    """Minimal sets of Counter cards reaching need, one per value mix, fewest cards and least Counter first."""
    groups = {}
    for value, card in cards:
        groups.setdefault(value, []).append(card)
    values, found = sorted(groups), []
    for counts in itertools.product(*(range(len(groups[v]) + 1) for v in values)):
        total = sum(c * v for c, v in zip(counts, values))
        used = [v for c, v in zip(counts, values) if c]
        if used and total >= need > total - min(used):  # dropping its smallest card falls short: minimal
            found.append((sum(counts), total, [card for c, v in zip(counts, values) for card in groups[v][:c]]))
    return [cards for _, _, cards in sorted(found, key=lambda t: t[:2])[:cap]]


def quick_counter(state: dict, seat: int) -> dict:
    """The cheapest Counter set that saves the attacked card, when it costs less than the hit."""
    a_power, t_power, t_hit, kws = battle_facts(state)
    sets = counter_sets(counter_cards(state, seat), a_power - t_power + 1, 1) if a_power >= t_power else []
    if not sets:
        return {"kind": "no_counter"}
    price = sum(AI_WEIGHTS["hand"] + AI_WEIGHTS["hand_counter"] * core.counter_at(state, seat, c) for c in sets[0])
    if price >= hit_loss(state, seat, t_hit, 2 if "Double Attack" in kws else 1, "Banish" in kws):
        return {"kind": "no_counter"}
    return {"kind": "counter", "iid": sets[0][0]["iid"], "target": state["battle"]["target"]}


def quick_block(state: dict, seat: int) -> dict:
    """Block with the [Blocker] that loses least, when the attack would succeed and losing it costs less."""
    blockers = game.legal_blockers(state)
    a_power, t_power, t_hit, kws = battle_facts(state)
    if not blockers or a_power < t_power:
        return {"kind": "no_block"}
    price, iid = min((row_of(state, seat, "characters", b)["value"]
                      if a_power >= core.power_at(state, seat, "characters", b) else 0, b["iid"]) for b in blockers)
    if price >= hit_loss(state, seat, t_hit, 2 if "Double Attack" in kws else 1, "Banish" in kws):
        return {"kind": "no_block"}
    return {"kind": "block", "iid": iid}


def fast_answer(state: dict, pend: dict) -> dict:
    """The rollout policy: analytic block and counter, the first listed answer otherwise."""
    if pend["kind"] == "block":
        return quick_block(state, pend["seat"])
    if pend["kind"] == "counter":
        return quick_counter(state, pend["seat"])
    return game.legal_actions(state, pend["seat"])[0]


def rollout(state: dict, turn: int) -> None:
    """Fast answers until a main-phase decision, the next turn or the end of the game."""
    for _ in range(ROLLOUT_CAP):
        pend = game.pending(state)
        if pend["kind"] in STOP_KINDS or state["turn"] != turn:
            return
        sim_apply(state, pend["seat"], fast_answer(state, pend))


###############
# 1-ply decisions and the exact counter and block solver
###############


def played(sample: dict, seat: int, plan: list[dict]) -> dict:
    """A copy of the sample after seat plays the plan while it stays legal."""
    st = copy_state(sample)
    for act in plan:
        if not game.is_legal(st, seat, act):
            break
        sim_apply(st, seat, act)
    return st


def trial(sample: dict, seat: int, plan: list[dict], lim: dict) -> float:
    """seat's value after a copy of the sample plays the plan (while it stays legal) and a rollout."""
    st = played(sample, seat, plan)
    rollout(st, sample["turn"])
    return evaluate(st, seat, lim.get("style", ""))


def best_plan(state: dict, seat: int, plans: list[list[dict]], lim: dict, deadline: float) -> list[dict]:
    """The plan with the best mean value over determinized samples; earlier plans win ties and run first."""
    samples = [determinize(state, seat, k) for k in range(lim["sub_samples"])]
    best = (-math.inf, 0, plans[0])
    for i, plan in enumerate(plans):
        if i and time.perf_counter() > deadline:
            break
        best = max(best, (statistics.fmean(trial(s, seat, plan, lim) for s in samples), -i, plan), key=lambda t: t[:2])
    return best[2]


def share(deadline: float, left: int) -> float:
    """The end of an equal share of the time left before deadline, for the next of left tasks."""
    now = time.perf_counter()
    return now + max(0.0, deadline - now) / left


def countering(state: dict, seat: int) -> bool:
    """True while seat defends in a battle's Counter Step (CR 7-1-3), its own Counter Events' answers included."""
    battle = state["battle"]
    return bool(battle) and battle["step"] == "counter" and core.other(battle["seat"]) == seat


def counter_branches(state: dict, seat: int, lim: dict, floor: str) -> list[tuple[list[dict], str]]:
    """Counter Step branches as (plan, floor): no counter, each minimal Counter-Character set, each usable Event."""
    a_power, t_power, _, _ = battle_facts(state)
    target = state["battle"]["target"]
    sets = (counter_sets(counter_cards(state, seat), a_power - t_power + 1, lim["counter_sets"])
            if a_power >= t_power else [])
    out = [([{"kind": "no_counter"}], floor)]
    out += [([{"kind": "counter", "iid": c["iid"], "target": target} for c in cards] + [{"kind": "no_counter"}],
             floor) for cards in sets]
    # [Counter] Events numbered floor or above, in card-number order: subsets, not orders
    events = {}
    for act in game.counter_actions(state):
        num = core.find(state, act["iid"])[2]["num"]
        if "target" not in act and num >= floor:
            events.setdefault(num, act)
    return out + [([act], num) for num, act in sorted(events.items())]


def defend(state: dict, seat: int, lim: dict, deadline: float, floor: str) -> float:
    """seat's exact best value for the rest of its Counter Step (past the deadline: first branch only)."""
    for _ in range(ROLLOUT_CAP):  # the opponent's answers inside the Counter Step are fast
        pend = game.pending(state)
        if pend["kind"] in STOP_KINDS or not countering(state, seat):
            rollout(state, state["turn"])
            return evaluate(state, seat, lim.get("style", ""))
        if pend["seat"] == seat:
            break
        sim_apply(state, pend["seat"], fast_answer(state, pend))
    else:
        return evaluate(state, seat, lim.get("style", ""))
    # every counter branch, then every answer inside the Events it casts, recursively
    branches = (counter_branches(state, seat, lim, floor) if pend["kind"] == "counter"
                else [([a], floor) for a in game.legal_actions(state, seat)[:lim["sim_options"]]])
    best = -math.inf
    for i, (plan, low) in enumerate(branches):
        if i and time.perf_counter() > deadline:
            break
        best = max(best, defend(played(state, seat, plan), seat, lim, deadline, low))
    return best


def defence_choice(state: dict, seat: int, branches: list[tuple[list[dict], str]], lim: dict,
                   deadline: float) -> list[dict]:
    """The exact defence: the branch whose defend value has the best mean over determinized samples."""
    samples = [determinize(state, seat, k) for k in range(lim["sub_samples"])]
    best = (-math.inf, 0, branches[0][0])
    # each branch gets an equal share of the time left; the first is always scored
    for i, (plan, low) in enumerate(branches):
        if i and time.perf_counter() > deadline:
            break
        end = share(deadline, len(branches) - i)
        values = [defend(played(s, seat, plan), seat, lim, share(end, len(samples) - k), low)
                  for k, s in enumerate(samples)]
        best = max(best, (statistics.fmean(values), -i, plan), key=lambda t: t[:2])
    return best[2]


###############
# Beam search over the AI's own turn (rules_gap 6.1, 6.4)
###############


def my_main(state: dict, seat: int) -> bool:
    """True while seat decides in its own Main Phase."""
    pend = game.pending(state)
    return pend["kind"] == "main" and pend["seat"] == seat


def greedy(state: dict, seat: int, lim: dict) -> dict:
    """seat's answer inside a simulation: the best of the first few answers, evaluated right after each."""
    acts = game.legal_actions(state, seat)[:lim["sim_options"]]
    if len(acts) == 1:
        return acts[0]
    scored = []
    for i, act in enumerate(acts):
        st = copy_state(state)
        sim_apply(st, seat, act)
        scored.append((evaluate(st, seat, lim.get("style", "")), -i, act))
    return max(scored, key=lambda t: t[:2])[2]


def settle(state: dict, seat: int, lim: dict) -> None:
    """After a main action in the beam: seat answers its own decisions greedily, the opponent fast."""
    turn = state["turn"]
    for _ in range(ROLLOUT_CAP):
        pend = game.pending(state)
        if pend["kind"] in STOP_KINDS or state["turn"] != turn:
            return
        own = pend["seat"] == seat and pend["kind"] not in ("block", "counter")
        sim_apply(state, pend["seat"], greedy(state, seat, lim) if own else fast_answer(state, pend))


def position_key(state: dict) -> str:
    """A canonical position: which DON!! went where and hand order are ignored, so transposed plans meet."""
    sides = []
    for p in state["players"]:
        cards = {z: sorted((c["iid"], c["rested"], len(c["attached_don"]), c["face_up"], sorted(c["opt"]))
                           for c in p[z]) for z in ("leader", "characters", "stage", "hand", "trash")}
        sides.append([cards, [(c["iid"], c["face_up"]) for c in p["life"]], [c["iid"] for c in p["deck"]],
                      sum(d["rested"] for d in p["cost_area"]), len(p["cost_area"]), len(p["don_deck"])])
    rows = sorted(json.dumps({k: v for k, v in r.items() if k not in ("id", "ctx")}, sort_keys=True)
                  for r in state["effects"])
    return json.dumps([sides, rows, state["turn"], state["phase"], state["winner"]])


def replay(sample: dict, seat: int, path: list[dict], lim: dict) -> float:
    """seat's value after a copy of the sample plays a plan's main actions while they stay legal."""
    st = copy_state(sample)
    for act in path:
        if not my_main(st, seat) or not game.is_legal(st, seat, act):
            break
        sim_apply(st, seat, act)
        settle(st, seat, lim)
    return evaluate(st, seat, lim.get("style", ""))


def don_attacks(state: dict, seat: int, margin: int = 2) -> list[dict]:
    """Attacks as one step with k DON!! given to the attacker first: enough to reach the target's power, one and two
    Counter steps above it (single give_don steps add nothing to the evaluator until the attack, so the beam drops
    them)."""
    active = core.zone_count(state, seat, "don_active")
    out = []
    for act in game.attack_actions(state, seat) if active else []:
        gap = core.power_at(state, *core.find(state, act["target"])) - core.power_at(state, *core.find(state, act["iid"]))
        need = max(0, -(-gap // 1000))
        out += [{"kind": "macro", "steps": [{"kind": "give_don", "target": act["iid"]}] * k + [act]}
                for k in range(need, need + margin + 1) if 0 < k <= active]
    return out


def beam_actions(state: dict, seat: int, lim: dict) -> list[dict]:
    """The beam's moves: attacks first (a children cap cuts the tail), DON!!-backed attacks when lim asks, the rest."""
    acts = game.legal_actions(state, seat)
    if not lim.get("macros"):
        return acts
    attacks = [a for a in acts if a["kind"] == "attack"]
    return attacks + don_attacks(state, seat, lim.get("margin", 2)) + [a for a in acts if a["kind"] != "attack"]


def beam(base: dict, seat: int, lim: dict, until: float) -> list[tuple[float, int, list[dict]]]:
    """Every distinct plan the beam reached on one sample as (value if the turn ended there, -length, actions)."""
    done = [(evaluate(base, seat, lim.get("style", "")), 0, [])]
    frontier, seen, tried = [(0.0, [], base)], {position_key(base)}, 0
    for _ in range(lim["depth"]):
        kids = []
        for _, path, st in frontier:
            for act in beam_actions(st, seat, lim):
                if tried >= lim["children"] or time.perf_counter() > until:
                    break
                if act["kind"] == "end_turn":
                    continue
                child, steps = copy_state(st), act.get("steps", [act])
                for step in steps:
                    if not my_main(child, seat) or not game.is_legal(child, seat, step):
                        break
                    sim_apply(child, seat, step)
                    settle(child, seat, lim)
                tried += 1
                key = position_key(child)
                if key in seen:
                    continue
                seen.add(key)
                value = evaluate(child, seat, lim.get("style", ""))
                done.append((value, -len(path) - len(steps), path + steps))
                if my_main(child, seat):
                    kids.append((value + potential(child, seat), path + steps, child))
        frontier = sorted(kids, key=lambda t: -t[0])[:lim["width"]]
        if not frontier:
            break
    return done


def plan_turn(state: dict, seat: int, lim: dict, start: float) -> dict:
    """Beam over the turn on sample 0; the best plan per first action re-scored on every sample (D8, D9)."""
    samples = [determinize(state, seat, k) for k in range(lim["samples"])]
    firsts = {}
    for value, neg_len, path in beam(samples[0], seat, lim, start + lim["main_beam"]):
        key = json.dumps(path[:1], sort_keys=True)
        if key not in firsts or (value, neg_len) > firsts[key][:2]:
            firsts[key] = (value, neg_len, path)
    cands = sorted(firsts.values(), key=lambda t: t[:2], reverse=True)[:lim["plans"]]
    scored = []
    for value, neg_len, path in cands if len(samples) > 1 and len(cands) > 1 else []:
        values = [value]
        for sample in samples[1:]:
            if time.perf_counter() > start + lim["main_total"]:
                break
            values.append(replay(sample, seat, path, lim))
        if len(values) < len(samples):
            break  # out of time: only fully re-scored plans compete
        scored.append((statistics.fmean(values), neg_len, path))
    path = max(scored or cands, key=lambda t: t[:2])[2]
    return path[0] if path else {"kind": "end_turn"}


###############
# The engine interface's ai_choose
###############


def mulligan_choice(state: dict, seat: int) -> dict:
    """Keep a hand with two or more Characters of cost 3 or less."""
    cheap = sum(core.category(c) == "character" and core.cost_at(state, seat, "hand", c) <= 3
                for c in core.player(state, seat)["hand"])
    return {"kind": "keep" if cheap >= 2 else "mulligan"}


def ai_choose(state: dict, seat: int, limits: dict | None = None) -> dict:
    """One legal action for seat within the think time of limits (LIMITS by default, D9)."""
    start, lim = time.perf_counter(), limits or LIMITS
    acts = game.legal_actions(state, seat)
    if not acts:
        raise ValueError(f"seat {seat} has no decision: {game.pending(state)}")
    kind = game.pending(state)["kind"]
    if kind == "mulligan":
        return mulligan_choice(state, seat)
    if kind == "first_player":
        return {"kind": "go_first", "first": True}
    if len(acts) == 1:
        return acts[0]
    if kind == "block" and not lim.get("blocks", 1):
        return {"kind": "no_block"}
    if kind == "counter" and "counters" in lim:
        own = core.player(state, seat)
        if (7 * state["turn"] + 3 * len(own["hand"]) + len(own["life"])) % 12 >= lim["counters"]:
            return {"kind": "no_counter"}
    if state.get("sealed"):  # the AI thinks in a game that skips the questions with one answer: sealing costs no search
        state = {k: v for k, v in state.items() if k != "sealed"}
    if kind == "main":
        return plan_turn(state, seat, lim, start)
    deadline = start + lim["sub_total"]
    if kind == "block":  # exact block: each option, then its exact counter defence
        options = [{"kind": "no_block"}] + [{"kind": "block", "iid": c["iid"]} for c in game.legal_blockers(state)]
        return defence_choice(state, seat, [([o], "") for o in options], lim, deadline)[0]
    answers = [([a], "") for a in acts[:lim["options"]]]
    if countering(state, seat):  # the counter itself, or an answer inside seat's own Counter Event
        branches = counter_branches(state, seat, lim, "") if kind == "counter" else answers
        return defence_choice(state, seat, branches, lim, deadline)[0]
    return best_plan(state, seat, [plan for plan, _ in answers], lim, deadline)[0]


###############
# Self-check: evaluator symmetry, D8 sampling, counter and block solver, a timed main decision, one AI game
###############

def match(deck: str, hand_2: list[str], chars_2: list[str], life_2: int, don_1: int = 1, don_2: int = 0) -> dict:
    """ST-01 with don_1 DON!! attacks deck's Leader on turn 3; seat 2 has hand_2, chars_2, life_2 Life, don_2 DON!!."""
    (deck_1, leader_1), (deck_2, leader_2) = core.deck_list("ST-01"), core.deck_list(deck)
    state = game.new_game(deck_1, deck_2, leader_1, leader_2, 11, 1)
    for seat in (1, 2):
        game.apply(state, seat, {"kind": "keep"})
    state.update(turn=3, turns={"1": 2, "2": 1})
    p2 = core.player(state, 2)
    for card in p2["hand"] + p2["life"][life_2:]:
        core.move(state, [], card, "deck", "test")
    for num in hand_2:
        core.grab(state, 2, num, "hand")
    for num in chars_2:
        core.grab(state, 2, num)
    core.add_don(state, [], 2, don_2, False)
    lead_1 = core.player(state, 1)["leader"][0]
    core.attach(state, 1, lead_1, don_1)
    game.advance(state, [])
    core.check_invariants(state)
    game.apply(state, 1, {"kind": "attack", "iid": lead_1["iid"], "target": p2["leader"][0]["iid"]})
    return state


def ai_game(seed: int, limits: dict) -> tuple[dict, dict, set[str]]:
    """An AI-vs-AI ST-01 vs ST-02 game under invariants: (end state, a turn-5 main state, decision kinds seen)."""
    (deck_1, leader_1), (deck_2, leader_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    state = game.new_game(deck_1, deck_2, leader_1, leader_2, seed, None)
    mid, kinds = None, set()
    while state["phase"] != "game_over":
        pend = game.pending(state)
        kinds.add(pend["kind"])
        if mid is None and pend["kind"] == "main" and state["turn"] == 5:
            mid = copy_state(state)
        act = ai_choose(state, pend["seat"], limits)
        assert game.is_legal(state, pend["seat"], act), f"AI chose an illegal action {act}"
        probe = copy_state(state)
        sim_apply(probe, pend["seat"], act)
        game.apply(state, pend["seat"], act)
        assert probe == state, f"sim_apply and game.apply differ after {act}"
        core.check_invariants(state)
        assert state["turn"] <= game.SELF_CHECK_TURNS, f"seed {seed} passed the turn cap"
    assert mid is not None, f"seed {seed} never reached turn 5 main phase"
    return state, mid, kinds


if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
    (DECK_1, LEADER_1), (DECK_2, LEADER_2) = core.deck_list("ST-01"), core.deck_list("ST-01")
    MIRROR = game.new_game(DECK_1, DECK_2, LEADER_1, LEADER_2, 1)
    assert evaluate(MIRROR, 1) == -evaluate(MIRROR, 2), "the evaluator is antisymmetric"
    SAMPLE = determinize(MIRROR, 1)
    assert core.player(SAMPLE, 1)["hand"] == core.player(MIRROR, 1)["hand"], "the AI keeps its own hand"
    assert [c["iid"] for c in core.player(SAMPLE, 2)["hand"]] == [c["iid"] for c in core.player(MIRROR, 2)["hand"]]
    assert sorted(c["num"] for z in ("hand", "deck", "life") for c in core.player(SAMPLE, 2)[z]) == sorted(
        c["num"] for z in ("hand", "deck", "life") for c in core.player(MIRROR, 2)[z]), "the hidden multiset is kept"
    assert core.player(SAMPLE, 2)["hand"] != core.player(MIRROR, 2)["hand"], "the opponent's hand is resampled"
    core.check_invariants(SAMPLE)
    CALM, CALM_FAST = {**LIMITS, **NO_RUSH}, {**FAST, **NO_RUSH}
    END, MID, KINDS = ai_game(SELF_CHECK_SEED, CALM_FAST)
    assert {"mulligan", "first_player", "main", "counter"} <= KINDS, f"decision kinds seen {KINDS}"
    SHUFFLED = copy_state(MID)
    HIDDEN = [c for z in ("hand", "deck", "life") for c in core.player(SHUFFLED, core.other(MID["active"]))[z]
              if not c["face_up"]]
    for CARD, NUM in zip(HIDDEN, reversed([c["num"] for c in HIDDEN])):
        CARD["num"] = NUM
    assert SHUFFLED != MID and determinize(SHUFFLED, MID["active"], 1) == determinize(MID, MID["active"], 1), "D8"
    assert ai_choose(SHUFFLED, MID["active"], CALM_FAST) == ai_choose(MID, MID["active"], CALM_FAST), "D8: one decision"
    BEFORE, STARTED, CPU_STARTED = copy_state(MID), time.perf_counter(), time.process_time()
    MAIN_ACT = ai_choose(MID, MID["active"])
    MAIN_SECONDS, MAIN_CPU = time.perf_counter() - STARTED, time.process_time() - CPU_STARTED
    # D9's think time is held by ai_choose's own deadlines; the check is on the work done (CPU seconds): the wall clock
    # of an import on a busy machine says nothing about the code
    assert game.is_legal(MID, MID["active"], MAIN_ACT) and MAIN_CPU < 2.0, f"{MAIN_ACT} in {MAIN_CPU:.2f} CPU s"
    assert MID == BEFORE, "the AI reads the state it is given and never writes it"
    CUT, CUT_SEAT = copy_state(MID), MID["active"]  # a 'the next time you play' price cut (game.apply: core.play_cost)
    CHEAP = min((c for c in core.player(CUT, CUT_SEAT)["hand"]
                 if core.category(c) == "character" and (core.info(c["num"])["cost"] or 0) >= 1),
                key=lambda c: core.info(c["num"])["cost"])
    core.add_don(CUT, [], CUT_SEAT, core.cost_at(CUT, CUT_SEAT, "hand", CHEAP), False)
    core.push_frame(CUT, CUT_SEAT, core.player(CUT, CUT_SEAT)["leader"][0], steps=[
        {"op": "next_play_cost", "target": {"side": "you", "zone": "hand", "names": core.names_of(CHEAP["num"])},
         "amount": -1, "until": "this_turn"}])
    game.advance(CUT, [])
    assert core.play_cost(CUT, CUT_SEAT, "hand", CHEAP) < core.cost_at(CUT, CUT_SEAT, "hand", CHEAP) <= core.zone_count(
        CUT, CUT_SEAT, "don_active"), "the cut lowers the price and the full cost is payable"
    CUT_SIM = copy_state(CUT)
    sim_apply(CUT_SIM, CUT_SEAT, {"kind": "play", "iid": CHEAP["iid"], "from_zone": "hand"})
    game.apply(CUT, CUT_SEAT, {"kind": "play", "iid": CHEAP["iid"], "from_zone": "hand"})
    assert CUT_SIM == CUT, "sim_apply pays the cut price, as game.apply does"
    PEEK, OPP = copy_state(MID), core.other(MID["active"])
    SECRET = next(c for c in core.player(PEEK, OPP)["life"] if not c["face_up"])
    LOOK = core.push_frame(PEEK, OPP, core.player(PEEK, OPP)["leader"][0], steps=[])  # the opponent's private look
    LOOK.update(looked=[SECRET["iid"]], vars={"pick": [SECRET["iid"]]}, last={"it": [SECRET["iid"]], "revealed": []})
    SWAP = copy_state(PEEK)
    TWIN = next(c for z in ("life", "deck") for c in core.player(SWAP, OPP)[z]
                if not c["face_up"] and c["num"] != SECRET["num"])
    SWAP_SECRET = core.find(SWAP, SECRET["iid"])[2]
    SWAP_SECRET["num"], TWIN["num"] = TWIN["num"], SWAP_SECRET["num"]
    assert determinize(SWAP, MID["active"]) == determinize(PEEK, MID["active"]), "D8: the opponent's look stays secret"
    COUNTER = match("ST-02", ["ST02-008", "ST02-002", "ST02-012"], [], 0)
    assert game.pending(COUNTER)["kind"] == "counter"
    COUNTER_ACT = ai_choose(COUNTER, 2, CALM)
    assert core.find(COUNTER, COUNTER_ACT.get("iid", 0))[2]["num"] == "ST02-008", f"one 2000 Counter saves: {COUNTER_ACT}"
    EVENTS = match("ST-01", ["ST01-014", "ST01-014"], [], 0, 4, 2)  # 9000 against 5000: one +3000 Guard Point falls short
    while game.pending(EVENTS)["seat"] == 2:
        game.apply(EVENTS, 2, ai_choose(EVENTS, 2, CALM))
    assert EVENTS["phase"] != "game_over" and not core.player(EVENTS, 2)["hand"], "two Counter Events save the Leader"
    BLOCK = match("ST-02", [], ["ST02-004"], 0)
    assert game.pending(BLOCK)["kind"] == "block" and ai_choose(BLOCK, 2, CALM)["kind"] == "block", "a block saves"
    core.overlay(*CHECK_SAVED)
    print(f"engine2.ai: self-check passed; AI game {(END['winner'], END['reason'], END['turn'])}, kinds {sorted(KINDS)}; "
          f"turn-5 main decision {MAIN_ACT['kind']} in {MAIN_SECONDS:.2f} s; counter (two Events too) and block solver "
          f"save the Leader; the opponent's private look stays secret; a price cut is simulated as played")
