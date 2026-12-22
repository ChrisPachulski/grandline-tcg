"""Engine v2 AI that plays from public information only, with a value model fitted on recorded games.

ai.py's levels redeal the opponent's hidden cards from the opponent's true deck list. Here the opponent's hand, deck
and face-down Life are never read: determinize() fills them from what the seat has seen of that deck (cards on the
table, in the trash, revealed) plus a prior over the cards decks of that Leader's colours run (ai_prior.json, built by
engine/ai_train.py from the format decks it may use). The seat's own deck and Life are redealt from its own list, which
a player knows. Level `public` is ai.py's search and evaluator on these samples (the fix alone); level `admiral`
scores positions with the value model in ai_value.json (a logistic model of "the seat that just ended its turn wins",
fitted on end-of-turn positions) and reads no card number.
"""

###############
# Imports and constants
###############

import collections
import itertools
import json
import math
import os
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import ai, core, game

HERE = Path(__file__).resolve().parent
PRIOR = json.loads((HERE / "ai_prior.json").read_text(encoding="utf-8"))   # {"leaders": {num: {num: n}}, "colors": ...}
VALUE = json.loads((HERE / "ai_value.json").read_text(encoding="utf-8"))   # {"names": [...], "weights": [...], ...}
COPIES = 4                                    # a deck holds at most 4 cards of one number
LEADER_WEIGHT = 8                             # a card seen in a deck of this very Leader counts this many times
WIN = 30.0                                    # the value model's log-odds are read within +/- WIN
SLOPE = 0.001                                 # value per log-odds unit on top of the winning chance
RAID_DON_PRICE = 300                          # what the probe's attacker asks of an attack per DON!! it takes
CLOCK_CAP = 6.0                               # turns: a longer clock reads as this
MEAN_COUNTER = 800                            # Counter value assumed for a hand card whose face the viewer cannot see
PUBLIC = {**ai.LIMITS, "value": "hand"}       # the fix alone: full's search and evaluator, public samples
ADMIRAL = {**ai.LIMITS, "value": "model"}
PUBLIC_FAST = {**ai.FAST, **ai.NO_RUSH, "value": "hand"}  # count-bound and quick: the games the value model is fitted on
ADMIRAL_FAST = {**PUBLIC_FAST, "value": "model"}
REPLY = {"reply_mix": 1.0, "reply_plans": 3, "reply_samples": 2}  # the reply probe at full search
REPLY_FAST = {"reply_mix": 1.0, "reply_plans": 2, "reply_samples": 1}
LEVELS = {"public": PUBLIC, "public_fast": PUBLIC_FAST, "admiral": ADMIRAL, "admiral_fast": ADMIRAL_FAST,
          "reply": {**PUBLIC, **REPLY}, "reply_fast": {**PUBLIC_FAST, **REPLY_FAST}}
POOLS: dict[str, tuple[list[str], list[int]]] = {}


###############
# Determinization from public information
###############


def prior_pool(leader: str) -> tuple[list[str], list[int]]:
    """Card numbers a deck of this Leader may hold, with cumulative weights for random.choices."""
    if leader not in POOLS:
        colors = core.info(leader)["colors"]
        table = collections.Counter()
        for color in colors:
            table.update(PRIOR["colors"].get(color, {}))
        for num, n in PRIOR["leaders"].get(leader, {}).items():
            table[num] += LEADER_WEIGHT * n
        if not table:  # no deck of these colours on record: every card of the Leader's colours, evenly
            table.update(num for num, rec in core.CARDS.items() if rec["category"] in ("character", "event", "stage")
                         and set(rec["colors"]) & set(colors))
        nums = sorted(n for n in table if n in core.CARDS)
        POOLS[leader] = (nums, list(itertools.accumulate(table[n] for n in nums)))
    return POOLS[leader]


def guess_hidden(leader: str, seen: collections.Counter, n: int, rng: random.Random) -> list[str]:
    """n card numbers for a player's hidden cards: the unseen copies of the cards seen, then draws from the prior."""
    rest = [num for num, k in sorted(seen.items()) for _ in range(max(0, COPIES - k))]
    if len(rest) >= n:
        return rng.sample(rest, n)
    count = collections.Counter(seen)
    count.update(rest)
    nums, totals = prior_pool(leader)
    for _ in range(40):
        for num in rng.choices(nums, cum_weights=totals, k=2 * (n - len(rest)) + 8):
            if len(rest) < n and count[num] < COPIES:
                count[num] += 1
                rest.append(num)
        if len(rest) >= n:
            break
    rest += [nums[0]] * (n - len(rest))       # a pool too small to fill the slots under the copy limit
    rng.shuffle(rest)
    return rest


def determinize(state: dict, seat: int, k: int = 0) -> dict:
    """Sample k: a copy where seat's own hidden cards are redealt from its own list and the opponent's hidden cards
    are guessed from public cards and the prior. The opponent's hidden card numbers are overwritten unread."""
    out, keep = ai.copy_state(state), ai.kept_ids(state, seat)
    rng = random.Random(f"public:{state['turn']}:{state['batch']}:{seat}:{k}")
    for p in out["players"]:
        own = p["seat"] == seat
        zones = ("deck", "life") if own else ("deck", "life", "hand")
        slots = sorted((c for z in zones for c in p[z] if c["iid"] not in keep and not (z == "life" and c["face_up"])),
                       key=lambda c: c["iid"])
        if own:
            nums = sorted(c["num"] for c in slots)  # the multiset only: a player knows its own deck list
            rng.shuffle(nums)
        else:
            hidden = {c["iid"] for c in slots}
            seen = collections.Counter(c["num"] for z in ("deck", "life", "hand", "trash", "characters", "stage",
                                                           "resolving") for c in p[z] if c["iid"] not in hidden)
            nums = guess_hidden(p["leader"][0]["num"], seen, len(slots), rng)
        for card, num in zip(slots, nums):
            card["num"] = num
    out["seed"] = rng.randrange(2 ** 31)        # simulated shuffles never replay the real ones
    return out


###############
# Value model: features of a position as the seat ending its turn sees it
###############


def hand_counter(state: dict, seat: int, viewer: int) -> float:
    """The Counter total of seat's hand as viewer knows it: its own cards read, the opponent's at the mean."""
    hand = core.player(state, seat)["hand"]
    if seat != viewer:
        return MEAN_COUNTER * len(hand)
    return sum(core.info(c["num"])["counter"] or 0 for c in hand)


def side_features(state: dict, seat: int, rows: list[dict], foe_rows: list[dict], viewer: int) -> list[float]:
    """One side's terms; SIDE_NAMES names them."""
    p = core.player(state, seat)
    life, chars, cards = len(p["life"]), rows[1:], len(p["hand"])
    walls = sum("Blocker" in r["kws"] for r in chars)
    guard = hand_counter(state, seat, viewer)
    # clock: the opponent's turns to finish this side, were every attack to land but those a [Blocker] or 2000 of
    # Counter stops (hits needed over attackers per turn)
    clock = min(CLOCK_CAP, (life + 1 + walls + guard / 2000) / len(foe_rows))
    return [life, life == 0, life <= 1, life <= 2, cards, (guard - MEAN_COUNTER * cards) / 1000,
            len(chars), sum(r["power"] for r in chars) / 1000, sum(r["value"] for r in chars) / 1000,
            sum(r["obj"]["rested"] for r in chars), walls,
            sum(r["power"] >= foe_rows[0]["power"] for r in chars),
            core.zone_count(state, seat, "don_field"), clock]


SIDE_NAMES = ("life", "life0", "life_le1", "life_le2", "hand", "hand_counter", "chars", "char_power", "char_value",
              "rested", "blockers", "threats", "don", "clock")
FEATURES = ["bias", "edge", "turn"] + [f"{role}_{n}" for role in ("act", "idle") for n in SIDE_NAMES]


def blind_side_value(state: dict, seat: int, rows: list[dict], viewer: int) -> float:
    """ai.side_value with the hand's Counter total as viewer knows it (ai.py reads every hand card)."""
    as_read = sum(core.info(c["num"])["counter"] or 0 for c in core.player(state, seat)["hand"])
    return ai.side_value(state, seat, rows) + ai.AI_WEIGHTS["hand_counter"] * (hand_counter(state, seat, viewer) - as_read)


def features(state: dict, viewer: int) -> list[float]:
    """The position if the active seat's turn ended now, in FEATURES order, from what viewer knows: nothing here
    depends on the cards in the other seat's hand, only on how many there are."""
    w, act = ai.AI_WEIGHTS, state["active"] or 1
    idle = core.other(act)
    rows = {s: ai.board(state, s) for s in (act, idle)}
    lives = {s: len(core.player(state, s)["life"]) for s in (act, idle)}
    walls_act = sum("Blocker" in r["kws"] and not r["obj"]["rested"] for r in rows[act][1:])
    walls_idle = sum("Blocker" in r["kws"] for r in rows[idle][1:])
    soon = ai.threat(rows[idle], rows[act], walls_act) * (2 if lives[act] <= 2 else 1)
    later = ai.threat(rows[act], rows[idle], walls_idle) * (2 if lives[idle] <= 2 else 1)
    edge = (blind_side_value(state, act, rows[act], viewer) - blind_side_value(state, idle, rows[idle], viewer)
            + w["pressure"] * (w["later"] * later - soon))  # ai.evaluate's edge, from rows computed once
    return ([1.0, edge / 10000, state["turn"] / 10] + side_features(state, act, rows[act], rows[idle], viewer)
            + side_features(state, idle, rows[idle], rows[act], viewer))


def log_odds(state: dict, seat: int) -> float:
    """The value model's log-odds that seat wins, from what seat knows, were the active seat's turn to end now."""
    z = math.fsum(w * f for w, f in zip(VALUE["weights"], features(state, seat)))
    return z if seat == (state["active"] or 1) else -z


def win_chance(state: dict, seat: int) -> float:
    """The value model's chance that seat wins, from what seat knows, were the active seat's turn to end now."""
    if state["phase"] == "game_over":
        return 0.5 if state["draw"] else float(state["winner"] == seat)
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, log_odds(state, seat)))))


def score(state: dict, seat: int, lim: dict) -> float:
    """seat's value of a position under the level's evaluator: ai.py's, or the winning chance (0 to 1) plus a small
    slope on the log-odds so that won and lost positions still rank."""
    if lim["value"] == "hand":
        return ai.evaluate(state, seat, lim.get("style", ""))
    if state["phase"] == "game_over":
        return 0.5 if state["draw"] else (1.0 + SLOPE * WIN if state["winner"] == seat else -SLOPE * WIN)
    z = max(-WIN, min(WIN, log_odds(state, seat)))
    return 1 / (1 + math.exp(-z)) + SLOPE * z


def potential(state: dict, seat: int, lim: dict) -> float:
    """ai.potential in the evaluator's units (beam ranking only)."""
    return ai.potential(state, seat) * (1.0 if lim["value"] == "hand" else VALUE["potential"] / ai.AI_WEIGHTS["potential"])


###############
# ai.py's search, scored by score() on public samples
###############


def trial(sample: dict, seat: int, plan: list[dict], lim: dict) -> float:
    """seat's value after a copy of the sample plays the plan (while it stays legal) and a rollout."""
    st = ai.played(sample, seat, plan)
    ai.rollout(st, sample["turn"])
    return score(st, seat, lim)


def rank_plans(state: dict, seat: int, plans: list[list[dict]], lim: dict,
               deadline: float) -> list[tuple[float, list[dict]]]:
    """(mean value over samples, plan), best first; earlier plans win ties and run first, later ones may run out
    of time and are left out."""
    samples = [determinize(state, seat, k) for k in range(lim["sub_samples"])]
    out = []
    for i, plan in enumerate(plans):
        if i and time.perf_counter() > deadline:
            break
        out.append((statistics.fmean(trial(s, seat, plan, lim) for s in samples), plan))
    return sorted(out, key=lambda t: -t[0])


def share(deadline: float, left: int) -> float:
    """The end of an equal share of the time left before deadline, for the next of left tasks."""
    now = time.perf_counter()
    return now + max(0.0, deadline - now) / left


def defend(state: dict, seat: int, lim: dict, deadline: float, floor: str) -> float:
    """seat's exact best value for the rest of its Counter Step (past the deadline: first branch only)."""
    for _ in range(ai.ROLLOUT_CAP):  # the opponent's answers inside the Counter Step are fast
        pend = game.pending(state)
        if pend["kind"] in ai.STOP_KINDS or not ai.countering(state, seat):
            ai.rollout(state, state["turn"])
            return score(state, seat, lim)
        if pend["seat"] == seat:
            break
        ai.sim_apply(state, pend["seat"], ai.fast_answer(state, pend))
    else:
        return score(state, seat, lim)
    branches = (ai.counter_branches(state, seat, lim, floor) if pend["kind"] == "counter"
                else [([a], floor) for a in game.legal_actions(state, seat)[:lim["sim_options"]]])
    best = -math.inf
    for i, (plan, low) in enumerate(branches):
        if i and time.perf_counter() > deadline:
            break
        best = max(best, defend(ai.played(state, seat, plan), seat, lim, deadline, low))
    return best


def rank_defence(state: dict, seat: int, branches: list[tuple[list[dict], str]], lim: dict,
                 deadline: float) -> list[tuple[float, list[dict]]]:
    """The exact defence: (mean defend value over samples, branch plan), best first; earlier branches win ties."""
    samples = [determinize(state, seat, k) for k in range(lim["sub_samples"])]
    out = []
    for i, (plan, low) in enumerate(branches):
        if i and time.perf_counter() > deadline:
            break
        end = share(deadline, len(branches) - i)
        out.append((statistics.fmean(defend(ai.played(s, seat, plan), seat, lim, share(end, len(samples) - k), low)
                                     for k, s in enumerate(samples)), plan))
    return sorted(out, key=lambda t: -t[0])


def greedy(state: dict, seat: int, lim: dict) -> dict:
    """seat's answer inside a simulation: the best of the first few answers, evaluated right after each."""
    acts = game.legal_actions(state, seat)[:lim["sim_options"]]
    if len(acts) == 1:
        return acts[0]
    scored = []
    for i, act in enumerate(acts):
        st = ai.copy_state(state)
        ai.sim_apply(st, seat, act)
        scored.append((score(st, seat, lim), -i, act))
    return max(scored, key=lambda t: t[:2])[2]


def settle(state: dict, seat: int, lim: dict) -> None:
    """After a main action in the beam: seat answers its own decisions greedily, the opponent fast."""
    turn = state["turn"]
    for _ in range(ai.ROLLOUT_CAP):
        pend = game.pending(state)
        if pend["kind"] in ai.STOP_KINDS or state["turn"] != turn:
            return
        own = pend["seat"] == seat and pend["kind"] not in ("block", "counter")
        ai.sim_apply(state, pend["seat"], greedy(state, seat, lim) if own else ai.fast_answer(state, pend))


def follow(sample: dict, seat: int, path: list[dict], lim: dict) -> dict:
    """A copy of the sample after seat plays a plan's main actions while they stay legal."""
    st = ai.copy_state(sample)
    for act in path:
        if not ai.my_main(st, seat) or not game.is_legal(st, seat, act):
            break
        ai.sim_apply(st, seat, act)
        settle(st, seat, lim)
    return st


def replay(sample: dict, seat: int, path: list[dict], lim: dict) -> float:
    """seat's value after a copy of the sample plays a plan's main actions while they stay legal."""
    return score(follow(sample, seat, path, lim), seat, lim)


###############
# The reply probe: what the opponent's attacks next turn do to the position a plan leaves
###############


def raid_attack(state: dict, foe: int) -> list[dict]:
    """foe's next attack by rule: the attack the defender loses most to (ai.hit_loss) for the DON!! it takes to
    reach the target's power, with one DON!! above that when one is spare. Empty when nothing is worth an attack."""
    me, don = core.other(foe), core.zone_count(state, foe, "don_active")
    best = (0.0, 0, None)
    for i, act in enumerate(game.attack_actions(state, foe)):
        a_hit, t_hit = core.find(state, act["iid"]), core.find(state, act["target"])
        need = max(0, -(-(core.power_at(state, *t_hit) - core.power_at(state, *a_hit)) // 1000))
        if need > don:
            continue
        kws = core.keywords_at(state, *a_hit)
        gain = (ai.hit_loss(state, me, t_hit, 2 if "Double Attack" in kws else 1, "Banish" in kws)
                - RAID_DON_PRICE * need)
        if gain > best[0]:
            best = (gain, -i, [{"kind": "give_don", "target": act["iid"]}] * min(don, need + 1) + [act])
    return best[2] or []


def raided(st: dict, seat: int) -> dict:
    """st after seat ends its turn there and the opponent attacks by rule for a turn (seat defends with ai.py's
    quick block and counter). The opponent's plays are left out: the probe asks what the position is exposed to."""
    foe = core.other(seat)
    ai.rollout(st, st["turn"])
    if st["phase"] == "game_over" or not ai.my_main(st, seat):
        return st
    ai.sim_apply(st, seat, {"kind": "end_turn"})
    turn = st["turn"]
    for _ in range(ai.ROLLOUT_CAP):
        pend = game.pending(st)
        if pend["kind"] in ("game_over", "mulligan", "first_player") or st["turn"] != turn or st["active"] != foe:
            break
        if pend["kind"] != "main" or pend["seat"] != foe:
            ai.sim_apply(st, pend["seat"], ai.fast_answer(st, pend))
            continue
        steps = raid_attack(st, foe)
        if not steps:
            break
        for step in steps:
            if not ai.my_main(st, foe) or not game.is_legal(st, foe, step):
                break
            ai.sim_apply(st, foe, step)
    return st


def reply_value(samples: list[dict], seat: int, path: list[dict], lim: dict) -> float:
    """seat's mean value over the probe's samples after the plan and the opponent's attacks by rule."""
    return statistics.fmean(score(raided(follow(s, seat, path, lim), seat), seat, lim)
                            for s in samples[:lim["reply_samples"]])


def beam(base: dict, seat: int, lim: dict, until: float) -> list[tuple[float, int, list[dict]]]:
    """Every distinct plan the beam reached on one sample as (value if the turn ended there, -length, actions)."""
    done = [(score(base, seat, lim), 0, [])]
    frontier, seen, tried = [(0.0, [], base)], {ai.position_key(base)}, 0
    for _ in range(lim["depth"]):
        kids = []
        for _, path, st in frontier:
            for act in ai.beam_actions(st, seat, lim):
                if tried >= lim["children"] or time.perf_counter() > until:
                    break
                if act["kind"] == "end_turn":
                    continue
                child, steps = ai.copy_state(st), act.get("steps", [act])
                for step in steps:
                    if not ai.my_main(child, seat) or not game.is_legal(child, seat, step):
                        break
                    ai.sim_apply(child, seat, step)
                    settle(child, seat, lim)
                tried += 1
                key = ai.position_key(child)
                if key in seen:
                    continue
                seen.add(key)
                value = score(child, seat, lim)
                done.append((value, -len(path) - len(steps), path + steps))
                if ai.my_main(child, seat):
                    kids.append((value + potential(child, seat, lim), path + steps, child))
        frontier = sorted(kids, key=lambda t: -t[0])[:lim["width"]]
        if not frontier:
            break
    return done


def rank_turn(state: dict, seat: int, lim: dict, start: float) -> list[tuple[float, list[dict]]]:
    """Beam over the turn on sample 0; the best plan per first action re-scored on every sample. (mean value, plan),
    best first; the empty plan ends the turn. A level with a reply probe then re-ranks its best reply_plans plans by
    reply_mix of the value after the opponent's attacks next turn and the rest of the value at the end of the turn."""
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
    order = sorted(scored or cands, key=lambda t: t[:2], reverse=True)
    mix = lim.get("reply_mix", 0.0)
    if mix and len(order) > 1:
        probed = []
        for value, neg_len, path in order[:lim["reply_plans"]]:
            if probed and time.perf_counter() > start + lim["main_total"]:
                break
            probed.append(((1 - mix) * value + mix * reply_value(samples, seat, path, lim), neg_len, path))
        order = sorted(probed, key=lambda t: t[:2], reverse=True)
    return [(value, plan) for value, _, plan in order]


def ranked(state: dict, seat: int, lim: dict) -> list[tuple[float, list[dict]]]:
    """seat's options at a decision with more than one answer as (value, plan), best first, within the level's
    think time. A plan is the actions seat means to take, the first of them now; the empty plan ends the turn.
    A level's own evaluator weights (lim weights) stand in for ai.AI_WEIGHTS while it thinks and are put back."""
    start, kind, saved = time.perf_counter(), game.pending(state)["kind"], dict(ai.AI_WEIGHTS)
    ai.AI_WEIGHTS.update(lim.get("weights", {}))
    try:
        if kind == "main":
            return rank_turn(state, seat, lim, start)
        deadline = start + lim["sub_total"]
        if kind == "block":  # exact block: each option, then its exact counter defence
            options = [{"kind": "no_block"}] + [{"kind": "block", "iid": c["iid"]} for c in game.legal_blockers(state)]
            return rank_defence(state, seat, [([o], "") for o in options], lim, deadline)
        answers = [([a], "") for a in game.legal_actions(state, seat)[:lim["options"]]]
        if ai.countering(state, seat):  # the counter itself, or an answer inside seat's own Counter Event
            branches = ai.counter_branches(state, seat, lim, "") if kind == "counter" else answers
            return rank_defence(state, seat, branches, lim, deadline)
        return rank_plans(state, seat, [plan for plan, _ in answers], lim, deadline)
    finally:
        ai.AI_WEIGHTS.update(saved)


def choose(state: dict, seat: int, level: str | dict = "admiral") -> dict:
    """One legal action for seat within the level's think time, from what seat can see."""
    lim = LEVELS[level] if isinstance(level, str) else level
    acts = game.legal_actions(state, seat)
    if not acts:
        raise ValueError(f"seat {seat} has no decision: {game.pending(state)}")
    kind = game.pending(state)["kind"]
    if kind == "mulligan":
        return ai.mulligan_choice(state, seat)
    if kind == "first_player":
        return {"kind": "go_first", "first": True}
    if len(acts) == 1:
        return acts[0]
    plan = ranked(state, seat, lim)[0][1]
    return plan[0] if plan else {"kind": "end_turn"}


###############
# Self-check: the value file fits the features, samples and answers ignore the opponent's hidden cards
###############

if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    assert len(VALUE["weights"]) == len(FEATURES) and VALUE["names"] == FEATURES, "ai_value.json fits FEATURES"
    CHECK = game.new_game(*core.deck_list("ST-01")[:1], core.deck_list("ST-02")[0], core.deck_list("ST-01")[1],
                          core.deck_list("ST-02")[1], 5, 1)
    QUICK = {**ADMIRAL, **ai.FAST, **ai.NO_RUSH}
    for _ in range(400):  # into the second player's first Main Phase
        if CHECK["turn"] >= 2 and game.pending(CHECK)["kind"] == "main":
            break
        game.apply(CHECK, game.pending(CHECK)["seat"], choose(CHECK, game.pending(CHECK)["seat"], QUICK))
    SEAT = game.pending(CHECK)["seat"]
    BLIND = ai.copy_state(CHECK)
    FOE, OWN = core.player(BLIND, core.other(SEAT)), core.player(BLIND, SEAT)
    for CARD in FOE["hand"] + FOE["deck"] + FOE["life"]:
        CARD["num"] = OWN["leader"][0]["num"] if not CARD["face_up"] else CARD["num"]  # any other card at all
    BLIND["seed"] += 1
    assert determinize(CHECK, SEAT) == determinize(BLIND, SEAT), "a sample never depends on the opponent's hidden cards"
    assert determinize(CHECK, SEAT, 1) != determinize(CHECK, SEAT, 0), "samples differ"
    HIDDEN = [c["num"] for z in ("hand", "deck", "life") for c in core.player(determinize(CHECK, SEAT), FOE["seat"])[z]]
    assert max(collections.Counter(HIDDEN).values()) <= COPIES, "a guessed deck keeps the copy limit"
    ACT = choose(CHECK, SEAT, QUICK)
    assert game.is_legal(CHECK, SEAT, ACT) and choose(BLIND, SEAT, QUICK) == ACT, "the answer is blind too"
    assert 0.0 < win_chance(CHECK, SEAT) < 1.0
    print(f"engine2.ai_public: self-check passed; turn-2 answer {ACT['kind']} is the same with every hidden card of "
          f"the opponent replaced; {len(FEATURES)} value features, prior from {PRIOR.get('decks', 0)} decks")
