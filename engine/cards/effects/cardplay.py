"""Behaviour harness for effect records: plays one card's record in the engine on generated boards and returns what
happened, so two records of the same card can be compared (same boards, same answers, same outcome) and a record
can be compared with what its printed text says (cardtest.py). A scene is a scenario setup (engine2/scenario.py
format, every card aliased), a stimulus (play, attack, activate, be K.O.'d, take a Life card ...) and an answer
policy (max: say yes and take the most; min: decline; pick: a seeded choice). Scenery cards are made inert (their
own records are swapped for empty ones) so only the card under test acts. Importing writes nothing.
"""

###############
# Imports and constants
###############

import contextlib
import hashlib
import io
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

os.environ.setdefault("GRANDLINE_SKIP_CHECKS", "1")
EFFECTS_DIR = Path(__file__).resolve().parent
ENGINE_DIR = EFFECTS_DIR.parents[1]
sys.path.insert(0, str(ENGINE_DIR))
from engine2 import core, game

with contextlib.redirect_stdout(io.StringIO()):  # scenario.py prints its own self-check on import
    from engine2 import scenario

ANSWER_CAP = 60                                   # decisions answered per scene before it counts as stuck
FRAME_KINDS = ("auto", "activate", "main", "counter", "trigger")
POLICIES = ("max", "min", "pick1", "pick2")
TAG_SCENES = {"On Play": ("play",), "Main": ("play",), "Activate: Main": ("activate",),
              "When Attacking": ("attack_leader", "attack_char"), "On K.O.": ("opp_ko", "battle_ko"),
              "Counter": ("counter",), "Trigger": ("life",), "On Block": ("block",),
              "End of Your Turn": ("idle",), "End of Your Opponent's Turn": ("opp_idle",),
              "On Your Opponent's Attack": ("opp_attack",), "Blocker": ("block",)}
ALWAYS_SCENES = ("idle", "opp_idle")
WATCH_SCENES = ("attack_leader", "opp_ko", "opp_bounce", "opp_rest", "opp_attack", "battle_ko", "my_play",
                "my_other_ko", "don_return", "effect_draw", "life_hit", "opp_play")

###############
# Card pool: scenery by printed properties, never by card number
###############

CHARS = sorted((c for c in core.CARDS.values() if c["category"] == "character"),
               key=lambda c: (c["has_text"], c["number"]))
LEADERS = sorted((c for c in core.CARDS.values() if c["category"] == "leader"), key=lambda c: c["number"])
EVENTS = sorted((c for c in core.CARDS.values() if c["category"] == "event"), key=lambda c: c["number"])
STAGES = sorted((c for c in core.CARDS.values() if c["category"] == "stage"), key=lambda c: c["number"])


def fits(card: dict, want: dict) -> bool:
    """True when a card row has every wanted printed property."""
    for key, value in want.items():
        if key in ("cost", "power", "counter", "name"):
            if card[key] != value:
                return False
        elif key in ("types", "colors", "attributes"):
            if value not in card[key]:
                return False
        elif key == "not_types":
            if value in card["types"]:
                return False
        elif key == "not_colors":
            if value in card["colors"]:
                return False
        elif key == "vanilla" and card["has_text"] is value:
            return False
        elif key == "trigger" and bool(card.get("trigger")) is not value:
            return False
        elif key == "exclude" and (card["number"] in value or card["name"] in value):
            return False
    return True


def find_card(pool: list[dict] = CHARS, **want: object) -> str | None:
    """The first card of a pool with the wanted properties (vanilla cards come first), else None."""
    return next((c["number"] for c in pool if fits(c, want)), None)


def filler(cost: int | None = None, power: int | None = None, exclude: tuple = ()) -> str:
    """A vanilla Character, of a given cost or power when one is asked for (the nearest printed one otherwise)."""
    want: dict = {"vanilla": True, "exclude": exclude}
    if cost is not None:
        want["cost"] = cost
    if power is not None:
        want["power"] = power
    found = find_card(**want) or find_card(**{k: v for k, v in want.items() if k != "vanilla"})
    return found or find_card(vanilla=True, exclude=exclude) or CHARS[0]["number"]


def inert(num: str) -> dict:
    """An empty record: the card keeps its printed row and does nothing."""
    return {"number": num, "name": core.CARDS[num]["name"], "text_hash": "inert", "status": "template",
            "abilities": []}


###############
# Boards
###############


def text_of(num: str) -> str:
    """A card's printed effect and trigger text."""
    card = core.CARDS[num]
    return (card.get("effect") or "") + "\n" + (card.get("trigger") or "")


def mentioned(text: str) -> tuple[list[str], list[str]]:
    """({Type} words, [Name] words) a text mentions, tags and keywords left out."""
    tags = {"On Play", "When Attacking", "On K.O.", "On Block", "End of Your Turn", "End of Your Opponent's Turn",
            "On Your Opponent's Attack", "Activate: Main", "Main", "Counter", "Trigger", "Your Turn",
            "Opponent's Turn", "Once Per Turn", "Rush", "Blocker", "Double Attack", "Banish", "Unblockable",
            "Rush: Character"}
    names = [n for n in dict.fromkeys(re.findall(r"\[([^\]]+)\]", text)) if n not in tags and not n.startswith("DON")]
    return list(dict.fromkeys(re.findall(r"\{([^}]+)\}", text))), names


def leader_for(num: str, text: str, world: dict) -> str:
    """Seat 1's Leader: the card itself, the world's choice, or one the text's Leader conditions name."""
    if core.CARDS[num]["category"] == "leader":
        return num
    if world.get("leader"):
        return world["leader"]
    m = re.search(r"[Ll]eader (?:has|is|'s type includes)[^.,:]*?(?:\{([^}]+)\}|\[([^\]]+)\]|\"([^\"]+)\")", text)
    found = None
    if m and m[1]:
        found = find_card(LEADERS, types=m[1])
    elif m and m[2]:
        found = find_card(LEADERS, name=m[2])
    elif m and m[3]:
        found = next((c["number"] for c in LEADERS if any(m[3] in t for t in c["types"])), None)
    colors = core.CARDS[num]["colors"]
    return found or (find_card(LEADERS, colors=colors[0]) if colors else None) or LEADERS[0]["number"]


def scenery_for(text: str, exclude: tuple) -> list[str]:
    """Cards the text's own words can pick: one Character per {Type} and per [Name] it mentions (at most 4)."""
    types, names = mentioned(text)
    out = []
    for t in types[:3]:
        out.append(find_card(types=t, exclude=exclude) or find_card(EVENTS + STAGES, types=t, exclude=exclude))
    for n in names[:2]:
        out.append(find_card(CHARS + EVENTS + STAGES, name=n))
    return [n for n in dict.fromkeys(out) if n][:4]


def own_char(extra: list[str]) -> str:
    """Seat 1's first Character: one the text can name (a mentioned type or name) when there is one."""
    return next((n for n in extra if core.CARDS[n]["category"] == "character"), filler(3))


def board(num: str, place: str, world: dict | None = None) -> dict:
    """A scenario setup with num at place (hand, field, life, trash) and both sides stocked; every card aliased."""
    world = world or {}
    text = text_of(num)
    cat = core.CARDS[num]["category"]
    lead = leader_for(num, text, world)
    extra = scenery_for(text, (num, core.CARDS[num]["name"]))
    don_room = core.leader_rules(lead)["don_deck_size"]
    given = world.get("don", 0)
    active = world.get("don_active", max(0, don_room - 2 - given))
    rested = world.get("don_rested", min(1, max(0, don_room - given - active)))
    card_ref = {"num": num, "as": "card"} | ({"don": given} if given and place == "field" and cat != "leader" else {})
    card_ref |= {"rested": True} if world.get("card_rested") else {}
    hand = [filler(1), filler(2), filler(4)][: world.get("hand", 3)] + extra[:2]
    hand += [filler(3)] * max(0, world.get("hand", 3) - 3)
    mine: dict = {"leader": {"num": lead, "as": "lead"} | ({"don": given} if cat == "leader" and given else {}),
                  "hand": hand, "life": [filler(2)] * world.get("life", 3),
                  "characters": world.get("my_chars", [{"num": own_char(extra), "as": "m1"},
                                                       {"num": filler(2), "as": "m2", "rested": True}]),
                  "deck": extra[:3] + [filler(1), filler(5), filler(2), filler(4), filler(3)] * 3,
                  "trash": extra[:2] + [filler(2)] * world.get("trash", 2),
                  "don": {"active": active, "rested": rested, "deck": max(0, don_room - active - rested - given)}}
    mine["hand"] = mine["hand"] + world.get("hand_cards", [])
    mine["trash"] = world.get("trash_cards", []) + mine["trash"]
    mine["deck"] = world.get("deck_top", []) + mine["deck"]
    if cat == "leader":
        place = "leader"
    zone = {"hand": "hand", "field": "stage" if cat == "stage" else "characters", "life": "life", "trash": "trash"}
    if place in zone:
        mine.setdefault(zone[place], [])
        if place == "life":
            mine["life"] = [card_ref] + mine["life"][1:]
        elif place == "field" and cat == "event":
            mine["hand"] = mine["hand"] + [card_ref]
        else:
            mine[zone[place]] = mine[zone[place]] + [card_ref]
    theirs = {"leader": {"num": world.get("opp_leader", LEADERS[1]["number"] if LEADERS[1]["number"] != lead
                                          else LEADERS[2]["number"]), "as": "olead"}
              | ({"don": world["opp_leader_don"]} if world.get("opp_leader_don") else {}),
              "hand": [filler(1), filler(2), filler(3)][: world.get("opp_hand", 3)],
              "life": [filler(2)] * world.get("opp_life", 3),
              "characters": world.get("opp_chars", [{"num": filler(4), "as": "o1"},
                                                    {"num": filler(2), "as": "o2", "rested": True}]),
              "deck": [filler(1), filler(5), filler(2), filler(4), filler(3)] * 3,
              "trash": [filler(2)] * world.get("opp_trash", 1),
              "don": {"active": world.get("opp_don_active", 3), "rested": world.get("opp_don_rested", 2),
                      "deck": 10 - world.get("opp_don_active", 3) - world.get("opp_don_rested", 2)
                      - world.get("opp_leader_don", 0)}}
    turn_owner = world.get("active", 1)
    return {"turn": world.get("turn", 5 if turn_owner == 1 else 6), "active": turn_owner, "phase": "main",
            "players": {"1": alias_all(mine, "a"), "2": alias_all(theirs, "b")}}


def alias_all(seat: dict, prefix: str) -> dict:
    """Give every listed card of a seat setup an alias (kept when it has one), so traces can name cards."""
    out = dict(seat)
    count = 0
    for zone in ("hand", "deck", "trash", "life", "characters", "stage"):
        cards = []
        for ref in seat.get(zone, []):
            ref = {"num": ref} if isinstance(ref, str) else dict(ref)
            if "as" not in ref:
                count += 1
                ref["as"] = f"{prefix}{zone[0]}{count}"
            cards.append(ref)
        if zone in seat:
            out[zone] = cards
    return out


def scenery_overlay(setup: dict, num: str) -> dict[str, dict | None]:
    """Empty records for every texted card of a setup but the card under test."""
    nums = set()
    for seat in setup["players"].values():
        nums.add(scenario.as_ref(seat["leader"])["num"])
        for zone in scenario.ZONE_LISTS:
            nums |= {scenario.as_ref(r)["num"] for r in seat.get(zone, [])}
    return {n: inert(n) for n in sorted(nums) if n != num and core.CARDS[n]["has_text"]}


###############
# Answer policies
###############


def stable_index(key: object, salt: str, size: int) -> int:
    """A repeatable pseudo-random index from the decision's content."""
    digest = hashlib.sha1((json.dumps(key, sort_keys=True, default=str) + salt).encode()).hexdigest()
    return int(digest[:8], 16) % size


def answer(state: dict, pend: dict, legal: list[dict], prefs: dict) -> dict:
    """The policy's answer to one pending decision (block and counter follow the scene's own wishes)."""
    mode = prefs.get("policy", "max")
    kind = pend["kind"]
    if kind == "block":
        want = [a for a in legal if a.get("iid") == prefs.get("block")]
        return want[0] if want else {"kind": "no_block"}
    if kind == "counter":
        want = [a for a in legal if a.get("iid") == prefs.get("counter") and prefs.get("counter")]
        prefs["counter"] = None
        return want[0] if want else {"kind": "no_counter"}
    if kind == "choose":
        want = set(prefs.get("want", []))
        wanted = [a for a in legal if want & set(a["targets"])] if pend.get("purpose") != "discard" else []
        if wanted and mode != "min":
            best = max(wanted, key=lambda a: (len(want & set(a["targets"])), len(a["targets"])))
            prefs["avoid"] = list(set(prefs.get("avoid", [])) | (want & set(best["targets"])))
            prefs["want"] = [i for i in prefs["want"] if i not in best["targets"]]  # a card is asked for once
            return best
        shun = set(prefs.get("avoid", [])) | want
        clean = [a for a in legal if not shun & set(a["targets"])] or legal
        if mode == "max":
            return clean[0]
        if mode == "min":
            return legal[-1]
        return clean[stable_index([pend.get("purpose"), pend.get("options")], mode, len(clean))]
    if mode == "max":
        return legal[0]
    if mode == "min":
        return legal[-1]
    return legal[stable_index([kind, pend.get("purpose"), pend.get("ability")], mode, len(legal))]


def settle(state: dict, ev: list[dict], prefs: dict, trace: dict) -> None:
    """Answer decisions until the turn player is back in the Main Phase with nothing open (or the game is over)."""
    game.advance(state, ev)
    for _ in range(ANSWER_CAP):
        pend = game.pending(state)
        if pend["kind"] in ("main", "game_over"):
            return
        legal = game.legal_actions(state, pend["seat"])
        if not legal:
            trace["error"] = f"no legal answer to {pend['kind']}"
            return
        action = answer(state, pend, legal, prefs)
        trace["decisions"].append({k: pend.get(k) for k in ("seat", "kind", "purpose", "source", "ability", "options",
                                                           "min", "max") if k in pend} | {"action": action})
        trace["actions"].append([pend["seat"], action])
        ev += game.apply(state, pend["seat"], action)
    trace["error"] = f"still deciding after {ANSWER_CAP} answers"


###############
# Stimuli
###############


def act(state: dict, ev: list[dict], seat: int, want: Callable[[dict], bool], log: list | None = None) -> bool:
    """Apply the first legal action of seat that want accepts; False when there is none."""
    if game.pending(state)["seat"] != seat:
        return False
    found = next((a for a in game.legal_actions(state, seat) if want(a)), None)
    if found is None:
        return False
    if log is not None:
        log.append([seat, found])
    ev += game.apply(state, seat, found)
    return True


def effect_by(state: dict, ev: list[dict], seat: int, steps: list[dict]) -> None:
    """An outside effect: seat's Leader runs a step list (the cause is that seat's effect)."""
    core.push_frame(state, seat, core.player(state, seat)["leader"][0], steps=steps)
    ev.append({"type": "outside_effect", "seat": seat})


def on_card(name: str) -> dict:
    """A selector for seat 2's effects that names seat 1's cards of one card name."""
    return {"side": "opponent", "all": True, "names": [name]}


def stimulate(state: dict, ev: list[dict], names: dict, scene: str, prefs: dict, trace: dict) -> bool:
    """Run one stimulus; False when it could not start (the action was not legal on this board)."""
    card = names["card"][0]
    log = trace["actions"]
    name = core.CARDS[core.find(state, card)[2]["num"]]["name"]
    olead, lead = names["olead"][0], names["lead"][0]
    hand_zone = core.find(state, card)[1]
    if scene == "play":
        if not act(state, ev, 1, lambda a: a["kind"] == "play" and a["iid"] == card, log):
            return False
    elif scene == "activate":
        if not act(state, ev, 1, lambda a: a["kind"] == "activate" and a["iid"] == card, log):
            return False
        settle(state, ev, prefs, trace)
        trace["again"] = any(a["kind"] == "activate" and a["iid"] == card for a in game.legal_actions(state, 1))
    elif scene in ("attack_leader", "attack_char"):
        target = olead if scene == "attack_leader" else names.get("o2", [0])[0]
        if not act(state, ev, 1, lambda a: a["kind"] == "attack" and a["iid"] == card and a["target"] == target, log):
            return False
    elif scene in ("opp_ko", "opp_bounce", "opp_rest", "opp_trash"):
        op = {"opp_ko": "ko", "opp_bounce": "bounce", "opp_rest": "rest", "opp_trash": "trash"}[scene]
        effect_by(state, ev, 2, [{"op": op, "target": on_card(name)}])
    elif scene in ("battle_ko", "opp_attack", "block", "life_hit"):
        target = card if scene == "battle_ko" else lead
        if scene == "block":
            prefs["block"] = card
        if not act(state, ev, 2, lambda a: a["kind"] == "attack" and a["iid"] == olead and a["target"] == target, log):
            return False
    elif scene == "life":
        if not act(state, ev, 2, lambda a: a["kind"] == "attack" and a["iid"] == olead and a["target"] == lead, log):
            return False
    elif scene == "counter":
        prefs["counter"] = card
        if hand_zone != "hand" or not act(state, ev, 2, lambda a: a["kind"] == "attack" and a["iid"] == olead
                                          and a["target"] == lead, log):
            return False
    elif scene == "my_play":
        mine = [c["iid"] for c in core.player(state, 1)["hand"] if c["iid"] != card]
        if not act(state, ev, 1, lambda a: a["kind"] == "play" and a["iid"] in mine, log):
            return False
    elif scene == "opp_play":
        if not act(state, ev, 2, lambda a: a["kind"] == "play", log):
            return False
    elif scene == "my_other_ko":
        effect_by(state, ev, 2, [{"op": "ko", "target": {"side": "opponent", "all": True, "cat": ["character"],
                                                         "rested": True}}])
    elif scene == "don_return":
        effect_by(state, ev, 1, [{"op": "don_return", "side": "you", "n": 1}])
    elif scene == "effect_draw":
        effect_by(state, ev, 1, [{"op": "draw", "n": 1}, {"op": "discard", "side": "you", "n": 1}])
    elif scene not in ("idle", "opp_idle"):
        return False
    settle(state, ev, prefs, trace)
    return True


def scene_world(scene: str, world: dict) -> tuple[str, dict]:
    """(where the card starts, the world) a scene needs: whose turn, rested or not, the attacker's DON!!."""
    place = {"play": "hand", "counter": "hand", "life": "life"}.get(scene, "field")
    extra: dict = {}
    if scene in ("opp_idle", "battle_ko", "opp_attack", "block", "life", "counter", "life_hit", "opp_play"):
        extra["active"] = 2
        extra["opp_leader_don"] = 5 if scene == "battle_ko" else 2
    if scene == "battle_ko":
        extra["card_rested"] = True
    return place, extra | world


###############
# Digest and traces
###############


def digest(state: dict, names: dict) -> dict:
    """What a player could observe: every zone, every card's state, derived power, cost and keywords, legal moves."""
    alias = {i: n for n, ids in names.items() for i in ids if not re.fullmatch(r"[A-Z]+\d*-\d+.*|DON", n)}
    out: dict = {"phase": state["phase"], "winner": state["winner"], "active": state["active"]}
    for p in state["players"]:
        seat: dict = {}
        for zone in ("hand", "trash", "deck", "life", "characters", "stage", "leader"):
            cards = [alias.get(c["iid"], c["num"]) + ("*" if c.get("rested") else "") + ("^" if c.get("face_up") else "")
                     + (f"+{len(c['attached_don'])}" if c.get("attached_don") else "") for c in p[zone]]
            seat[zone] = sorted(cards) if zone in ("hand", "trash", "characters") else cards
        seat["don"] = [sum(not d["rested"] for d in p["cost_area"]), sum(d["rested"] for d in p["cost_area"]),
                       len(p["don_deck"])]
        derived = {}
        for zone in ("leader", "characters", "stage"):
            for c in p[zone]:
                hit = (p["seat"], zone, c)
                row = [core.power_at(state, *hit) if zone != "stage" else 0, core.cost_at(state, *hit),
                       sorted(core.keywords_at(state, *hit))]
                derived[alias.get(c["iid"], c["num"])] = row
        seat["derived"] = derived
        seat["hand_costs"] = sorted((alias.get(c["iid"], c["num"]), core.play_cost(state, p["seat"], "hand", c),
                                     core.counter_at(state, p["seat"], c)) for c in p["hand"])
        out[str(p["seat"])] = seat
    pend = game.pending(state)
    if pend["kind"] == "main":
        out["legal"] = sorted({(a["kind"], alias.get(a.get("iid", 0), ""), alias.get(a.get("target", 0), ""))
                               for a in game.legal_actions(state, pend["seat"])})
    return out


def fired(ev: list[dict], num: str) -> bool:
    """True when an effect of the card started."""
    return any(e["type"] == "effect" and e.get("num") == num and e.get("what") == "start" for e in ev)


def run_scene(record: dict | None, num: str, scene: str, policy: str = "max", world: dict | None = None,
              prefs: dict | None = None, follow: bool = True) -> dict:
    """Play one scene with a record (None: the card has no record) and return its trace.

    trace: ok (the stimulus started), fired, events, decisions, after (digest once the stimulus settled),
    next_turn and turn_after (digests after each of the next two end_turns, when follow), names, error.
    """
    place, full = scene_world(scene, world or {})
    setup = board(num, place, full)
    trace: dict = {"scene": scene, "policy": policy, "ok": False, "fired": False, "decisions": [], "error": None,
                   "setup": setup, "actions": [], "framed": False}
    saved = core.overlay(scenery_overlay(setup, num) | {num: record})
    try:
        state, names, ev = scenario.scenario_state(setup)
        names = dict(names)
        names.setdefault("card", names["lead"])
        run_prefs = {"policy": policy} | {k: [names[a][0] for a in v if a in names] for k, v in (prefs or {}).items()}
        trace["names"] = names
        trace["before"] = digest(state, names)
        trace["ok"] = stimulate(state, ev, names, scene, run_prefs, trace)
        trace["after"] = digest(state, names)
        if follow and trace["ok"] and not trace["error"]:
            for key in ("next_turn", "turn_after"):
                pend = game.pending(state)
                if pend["kind"] != "main":
                    break
                trace["actions"].append([pend["seat"], {"kind": "end_turn"}])
                ev += game.apply(state, pend["seat"], {"kind": "end_turn"})
                settle(state, ev, run_prefs, trace)
                trace[key] = digest(state, names)
        trace["events"] = ev
        trace["fired"] = fired(ev, num)
        trace["state"] = state
    except (KeyError, ValueError, TypeError, IndexError, AssertionError, RuntimeError, AttributeError,
            StopIteration) as err:                                  # a crash is this scene's result, with its place
        tb = err.__traceback__
        while tb and tb.tb_next:
            tb = tb.tb_next
        trace["error"] = f"raised {err!r} at {Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}" if tb else repr(err)
    finally:
        core.overlay(*saved)
    return trace


def observable(trace: dict) -> str:
    """The comparable part of a trace as canonical JSON."""
    keep = {k: trace.get(k) for k in ("ok", "fired", "after", "next_turn", "turn_after", "error", "again")}
    return json.dumps(keep, sort_keys=True, default=str)


###############
# Scenes for a card, and the comparison of two records
###############


def header_tags(text: str) -> set[str]:
    """Every bracket tag a text carries."""
    return set(re.findall(r"\[([^\]]+)\]", text))


def scenes_for(num: str) -> list[str]:
    """The scenes that can reach this card's abilities: by its tags, plus the watcher scenes for 'when' wording."""
    text = text_of(num)
    tags = header_tags(text)
    out: list[str] = list(ALWAYS_SCENES)
    cat = core.CARDS[num]["category"]
    for tag, scenes in TAG_SCENES.items():
        if tag in tags:
            out += scenes
    if cat in ("character", "stage", "event") and "play" not in out:
        out.append("play")
    if core.CARDS[num].get("trigger") and "life" not in out:
        out.append("life")
    if re.search(r"[Ww]hen |would |If this|battles|is K\.O|DON!! x|\[Your Turn\]|\[Opponent's Turn\]|cannot|attack", text):
        out += WATCH_SCENES
    if cat == "leader":
        out = [s for s in out if s not in ("play", "opp_ko", "opp_bounce", "battle_ko", "block", "life")]
    if cat in ("event", "stage"):
        out = [s for s in out if s not in ("attack_leader", "attack_char", "battle_ko", "block")]
    return list(dict.fromkeys(out))


def worlds_for(num: str) -> list[dict]:
    """Boards the text's own thresholds point at: DON!! given, Life, hand, trash and DON!! counts on both sides."""
    text = text_of(num)
    out: list[dict] = [{}]
    for n in sorted({int(x) for x in re.findall(r"DON!! x(\d+)", text)}):
        out += [{"don": n}, {"don": n - 1}] if n > 1 else [{"don": n}]
    for n in sorted({int(x) for x in re.findall(r"(\d+) or (?:less|more) Life", text)}):
        out += [{"life": n, "opp_life": n}, {"life": n + 1, "opp_life": n + 1}] + (
            [{"life": n - 1, "opp_life": n - 1}] if n > 1 else [])
    for n in sorted({int(x) for x in re.findall(r"(\d+) or (?:less|more) cards in (?:your|their) hand", text)}):
        out += [{"hand": n, "opp_hand": n}, {"hand": n + 1, "opp_hand": n + 1}, {"hand": max(0, n - 1), "opp_hand": max(0, n - 1)}]
    for n in sorted({int(x) for x in re.findall(r"(\d+) or (?:less|more) cards in (?:your|their) trash", text)}):
        out += [{"trash": n, "opp_trash": n}, {"trash": max(0, n - 1), "opp_trash": max(0, n - 1)}]
    for n in sorted({int(x) for x in re.findall(r"(\d+) or (?:less|more) DON!! cards", text)}):
        low = max(0, n - 1)
        out += [{"don_active": min(n, 10), "don_rested": 0, "opp_don_active": min(n, 10), "opp_don_rested": 0},
                {"don_active": low, "don_rested": 0, "opp_don_active": low, "opp_don_rested": 0}]
    if re.search(r"[Ll]eader", text) and core.CARDS[num]["category"] != "leader":
        out.append({"leader": next(c["number"] for c in LEADERS if c["number"] != leader_for(num, text, {})
                                   and not set(c["types"]) & set(mentioned(text)[0]))})
    seen, unique = set(), []
    for w in out:
        key = json.dumps(w, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(w)
    return unique[:8]


def behaviour(record: dict | None, num: str, policies: tuple = POLICIES) -> dict[str, str]:
    """scene/world/policy -> observable outcome of a record over every generated board of its card."""
    out = {}
    for w, world in enumerate(worlds_for(num)):
        for scene in scenes_for(num):
            for policy in policies:
                trace = run_scene(record, num, scene, policy, world)
                out[f"{scene}|w{w}|{policy}"] = observable(trace)
    return out


def compare(a: dict | None, b: dict | None, num: str, policies: tuple = POLICIES) -> dict:
    """Two records of one card over the same generated boards: states (count), differing (keys), exercised.

    exercised: the boards on which either record differs from the card having no record at all; a card whose
    records agree only where neither does anything was not tested.
    """
    one, two, none = behaviour(a, num, policies), behaviour(b, num, policies), behaviour(inert(num), num, policies)
    differing = sorted(k for k in one if one[k] != two[k])
    exercised = sorted(k for k in one if one[k] != none[k] or two[k] != none[k])
    return {"number": num, "states": len(one), "differing": differing, "exercised": len(exercised),
            "errors": sorted(k for k in one if '"error": null' not in one[k] or '"error": null' not in two[k])}
