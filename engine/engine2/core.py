"""Engine v2 core: card and effect-spec data, the JSON state, the query layer, selectors and conditions, continuous
effects, primitives, the trigger queue, resumable effect frames, decisions and rule processing for the One Piece Card
Game (specs/rules_gap.md 5.2-5.9, specs/effects.md 4.2-4.3). Card behaviour is data: no card number is in this file.
The registries below are the extension points; ops.py, game.py and any engine2/ext_*.py module fill them.
"""

###############
# Imports and constants
###############

import importlib.util
import json
import os
import random
import sys
from collections.abc import Callable, Sequence
from itertools import combinations, islice, permutations
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: engine/ holds engine2
from engine2.types import Hit

ROOT = Path(__file__).resolve().parents[1]                                     # engine/ (holds data/, cards/)
CARD_FILE = ROOT / "data" / "corpus" / "cards.json"                            # every card number (corpus B7)
DECK_FILE = ROOT / "data" / "decks.json"
# each card as the self-checks and scenario tests last passed on it, written by suite.py (core.SELF_CHECK, D38)
CHECK_FILE = Path(__file__).resolve().parent / "check_cards.json"
SPEC_DIR = ROOT / "cards" / "effects"  # schema v1, the compiler's output
AGENT_DIR = SPEC_DIR / "agent"         # one file per batch (contract 4.9)
SPEC_MODULE = "op_effect_specs"        # cards/effects/specs.py, by path
STAT_KINDS = {"power": ("leader", "character"), "cost": ("character", "event", "stage")}
DON = "DON"                                                                    # card number of every DON!!
DON_CARD = {"number": DON, "name": "DON!!", "category": "DON", "colors": [], "cost": None, "life": None,
            "power": None, "counter": None, "attributes": [], "types": [], "effect": None, "trigger": None,
            "keywords": []}                                                    # not a corpus number (corpus 2)
RECORD_KEYS = ("number", "name", "category", "colors", "cost", "life", "power", "counter", "types", "effect",
               "trigger", "keywords", "rarity", "set", "block")                # rules data kept from a corpus row
HAND_SIZE = 5
DON_DECK_SIZE = 10
MAX_CHARACTERS = 5
PERM_DEPTH = 3                                                                 # permanent effects nest this deep
CHOICE_CAP = 256                                                               # answers listed per decision
KINDS = ("keyword", "auto", "activate", "main", "counter", "trigger", "permanent", "replacement", "rule")
ZONES = ("deck", "hand", "trash", "leader", "characters", "stage", "don_deck", "cost_area", "life", "resolving")
CARD_ZONES = ("deck", "hand", "trash", "characters", "stage", "life", "resolving")
FIELD_ZONES = ("leader", "characters", "stage")
KO_ZONES = ("characters", "stage")
AWAY_ZONES = ("hand", "trash", "life")
SECRET_ZONES = ("deck", "hand", "life", "looked")
UNCONDITIONED = ("up_to", "n", "all", "up_to_total", "any_number", "side", "zone")
ANY_SIDE_ZONES = ("field", "characters", "leader", "stage", "don", "don_field", "don_rested", "don_active", "don_given")
ZONE_MAP = {"characters": ("characters",), "leader": ("leader",), "stage": ("stage",), "hand": ("hand",),
            "trash": ("trash",), "deck": ("deck",), "deck_top": ("deck",), "life": ("life",),
            "don": ("cost_area", "attached"), "don_field": ("cost_area", "attached"), "don_rested": ("cost_area",),
            "don_active": ("cost_area",), "don_given": ("attached",), "don_deck": ("don_deck",),
            "any": ZONES + ("attached",)}
CAT_ZONES = {"leader": ("leader",), "character": ("characters",), "stage": ("stage",), "don": ("cost_area",),
             "event": ()}
COUNT_ZONES = {"deck": ("deck",), "hand": ("hand",), "trash": ("trash",), "life": ("life",),
               "life+hand": ("life", "hand"), "don_field": ("cost_area", "attached"), "don_given": ("attached",),
               "characters": ("characters",), "field": FIELD_ZONES}
NO_TRIGGER_PHASES = ("setup", "first_player", "start_game", "deal", "mulligan", "game_over")
PROCESS_ZONES = {"ko": KO_ZONES, "remove": ("characters", "stage"), "life_to_hand": ("life",),
                 "rest": FIELD_ZONES + ("cost_area",), "damage": ("leader",)}  # where a replaceable process acts
REPLACES = {"ko": ("ko", "remove"), "remove": ("remove",), "life_to_hand": ("life_to_hand",), "rest": ("rest",),
            "damage": ("damage",)}                                             # a K.O. is a removal too (CR 4-11-2)
BARS = {"ko": ("ko", "remove"), "remove": ("remove",), "rest": ("rest",)}      # restrictions that stop a process
RULE = {"kind": "rule"}                                                        # cause of rule processing
NOT_FILTERS = frozenset({"ref", "side", "zone", "up_to", "n", "all", "any_of", "all_of", "up_to_total", "any_number",
                         "distinct_names", "total"})
DON_FILTERS = frozenset({"rested", "exclude", "other_than_self", "in"})        # filters a plain 'cards' DON!! can meet
PART_KEYS = ("zone", "side")                                                   # what a union part inherits
EVENT_BY = {"effect": "effect", "an effect": "effect", "opponent_effect": "opponent_effect",
            "your opponent's effect": "opponent_effect", "your_effect": "your_effect", "your effect": "your_effect",
            "you": "your_effect", "character_effect": "character_effect",
            "opponent_character_effect": "opponent_character_effect",
            "opponent_effect_or_ko": "opponent_effect_or_ko"}                  # spellings in records -> one meaning
LIMIT_BY = ("battle", "effect", "opponent_effect", "your_effect", "opponent_character_effect", "refresh",
            "ko_or_opponent_effect")                                           # 'refresh': the Refresh Phase rule only

OPS: dict[str, Callable] = {}         # step op -> handler(state, ev, frame, step) -> next|child|frame|wait|stop
PAYABLE: dict[str, Callable] = {}     # cost op -> can_pay(state, ctx, step, spare) -> bool
CONDITIONS: dict[str, Callable] = {}  # condition op -> test(state, ctx, cond, depth) -> bool
FILTERS: dict[str, Callable] = {}     # selector key -> test(state, ctx, want, seat, zone, obj, depth) -> bool
TIMINGS: dict[str, tuple] = {}        # timing -> (event types, matcher(state, ability, seat, obj, event) -> bool)
CUSTOM: dict[str, Callable] = {}      # custom step fn -> handler with the OPS signature (effects.md 2.7)
HOOKS: dict[str, list] = {}           # point -> [fn(state, ev, seat, info)]: setup, don_phase, play, attack, event, ...
REPLACE: dict[str, list] = {}         # process -> [fn(state, ev, obj, cause) -> bool replaced] (rules_gap 5.7)


###############
# Registration
###############


def op(*names: str) -> Callable:
    """Decorator: register a step handler under op names."""
    def put(fn: Callable) -> Callable:
        """Store fn under every name."""
        OPS.update(dict.fromkeys(names, fn))
        return fn
    return put


def cond(*names: str) -> Callable:
    """Decorator: register a condition test."""
    def put(fn: Callable) -> Callable:
        """Store fn under every name."""
        CONDITIONS.update(dict.fromkeys(names, fn))
        return fn
    return put


def filt(*names: str) -> Callable:
    """Decorator: register a selector filter."""
    def put(fn: Callable) -> Callable:
        """Store fn under every name."""
        FILTERS.update(dict.fromkeys(names, fn))
        return fn
    return put


def add_hook(point: str, fn: Callable) -> None:
    """Register a rule hook once per function name (a module imported twice still registers once)."""
    HOOKS[point] = [g for g in HOOKS.get(point, []) if g.__name__ != fn.__name__] + [fn]


def timing(name: str, *types: str) -> Callable:
    """Decorator: register an auto-effect timing matched on events of the given types."""
    def put(fn: Callable) -> Callable:
        """Store (types, fn) under the timing."""
        TIMINGS[name] = (types, fn)
        return fn
    return put


###############
# Card data and effect specs
###############


def stat(raw: dict, key: str) -> int | None:
    """A printed power or cost; null or '-' reads 0 where the card type has one (0-power Characters, Event cost '-')."""
    value = raw.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return 0 if raw["category"].lower() in STAT_KINDS[key] else None


def card_record(raw: dict) -> dict:
    """A cards.json row in the engine's shape (corpus 8 adapter): lower-case category, attributes and attribute."""
    attributes = raw.get("attributes") or ([raw["attribute"]] if raw.get("attribute") else [])
    return {**{k: raw.get(k) for k in RECORD_KEYS}, "power": stat(raw, "power"), "cost": stat(raw, "cost"),
            "category": raw["category"].lower(), "attributes": attributes,
            "attribute": "/".join(attributes) or None, "colors": raw.get("colors") or [],
            "types": raw.get("types") or [], "keywords": raw.get("keywords") or [],
            "has_text": bool(raw.get("effect") or raw.get("trigger"))}


def spec_loader() -> ModuleType:
    """cards/effects/specs.py (the one spec loader, D38), loaded by path once per process; sys.path stays as it is."""
    if SPEC_MODULE not in sys.modules:
        found = importlib.util.spec_from_file_location(SPEC_MODULE, SPEC_DIR / "specs.py")
        assert found is not None and found.loader is not None
        module = importlib.util.module_from_spec(found)
        sys.modules[SPEC_MODULE] = module
        found.loader.exec_module(module)
    return sys.modules[SPEC_MODULE]


def frozen_cards(path: Path = CHECK_FILE) -> dict[str, dict]:
    """number -> {card, spec, text_hash}: each card as the checks last passed on it ({} before suite.py)."""
    return json.loads(path.read_text(encoding="utf-8"))["cards"] if path.is_file() else {}


def row_moved(live: dict, frozen: dict) -> bool:
    """True when a field both rows have differs (a field the engine's rows gained since is no move)."""
    return any(live[k] != v for k, v in frozen.items() if k in live)


def fixture_changes(frozen: dict[str, dict], cards: dict[str, dict], specs: dict[str, dict],
                    hashes: dict[str, str]) -> tuple[dict[str, dict | None], dict[str, dict]]:
    """(records, rows) of the cards that moved since frozen: the record where the text changed, a moved row's fields."""
    records = {n: f["spec"] for n, f in frozen.items() if hashes.get(n) != f["text_hash"] and specs.get(n) != f["spec"]}
    return records, {n: {**cards[n], **{k: v for k, v in f["card"].items() if k in cards[n]}}
                     for n, f in frozen.items() if n in cards and row_moved(cards[n], f["card"])}


def rule_list(ability: dict) -> list[dict]:
    """A rule ability's rule records as a list."""
    rule = ability.get("rule", [])
    return rule if isinstance(rule, list) else [rule]


def walk_steps(steps: list[dict]) -> list[dict]:
    """Every step of a step list, nested ones included."""
    out = []
    for step in steps:
        out.append(step)
        for key in ("then", "else", "steps"):
            out += walk_steps(step.get(key, []))
        for option in step.get("options", []):
            out += walk_steps(option)
    return out


def index_spec(spec: dict) -> dict[str, list]:
    """One card's abilities grouped by kind, plus its printed keywords."""
    out = {kind: [a for a in spec["abilities"] if a["kind"] == kind] for kind in KINDS}
    out["keywords"] = [a["keyword"] for a in out["keyword"]]
    return out


def ability_zone(ability: dict) -> str:
    """Where an ability works (CR 2-8-2): field unless the record says otherwise; Events from hand, rules anywhere."""
    defaults = {"main": "hand", "counter": "hand", "trigger": "life", "rule": "any"}
    return ability.get("zone") or defaults.get(ability["kind"], "field")


CARDS = {c["number"]: card_record(c) for c in json.loads(CARD_FILE.read_text(encoding="utf-8")) + [DON_CARD]}
DECKS = json.loads(DECK_FILE.read_text(encoding="utf-8"))
SPEC_FILES = spec_loader().spec_files()              # compiled, pilot, agent/*.json: a later record wins
SPECS, STALE_SPECS = spec_loader().load(SPEC_FILES)  # a record off the census hash is held back (D38)
INDEX = {number: index_spec(spec) for number, spec in SPECS.items()}
ABILITY = {a["id"]: a for spec in SPECS.values() for a in spec["abilities"]}
MOD_OPS = {a["id"]: frozenset(s["op"] for s in walk_steps(a.get("modifiers", []))) for a in ABILITY.values()}
ALIASES = {n: [x for a in ix["rule"] for r in rule_list(a) if r["op"] == "alias" for x in r["names"]]
           for n, ix in INDEX.items()}
PERM_NUMS = {n for n, ix in INDEX.items() if ix["permanent"]}
PERM_AWAY = {n for n, ix in INDEX.items() if any(ability_zone(a) != "field" for a in ix["permanent"])}
AUTO_AWAY = {n for n, ix in INDEX.items() if any(ability_zone(a) != "field" for a in ix["auto"])}
REPL_NUMS = {n for n, ix in INDEX.items() if ix["replacement"]}
REPL_AWAY = {n for n, ix in INDEX.items() if any(ability_zone(a) != "field" for a in ix["replacement"])}
# the cards as the self-checks and scenario tests were written against them (check_cards.json, frozen by suite.py when
# a card is first seen), where an errata or a corpus change moved one since: every self-check runs under
# overlay(*SELF_CHECK) and scenario tests under it for every card but their own, so an errata holds the card back
# instead of failing an import or another card's test (D38); both empty while nothing moved
FROZEN = frozen_cards()
SELF_CHECK = fixture_changes(FROZEN, CARDS, SPECS, spec_loader().census_hashes())
COUNT_TIMINGS = ("life_count_reached", "deck_reduced_to")  # their event n is the count reached, not a minimum


###############
# Card lookups
###############


def overlay(records: dict[str, dict | None],
            rows: dict[str, dict] | None = None) -> tuple[dict[str, dict | None], dict[str, dict]]:
    """Swap card records (None: no spec) and corpus rows into the engine for a check; returns what restores them."""
    before, before_rows = {num: SPECS.get(num) for num in records}, {num: CARDS[num] for num in rows or {}}
    CARDS.update(rows or {})
    for num, spec in records.items():
        for ab in (SPECS.pop(num, None) or {"abilities": []})["abilities"]:
            ABILITY.pop(ab["id"], None)
            MOD_OPS.pop(ab["id"], None)
        INDEX.pop(num, None)
        ALIASES.pop(num, None)
        for group in (PERM_NUMS, PERM_AWAY, AUTO_AWAY, REPL_NUMS, REPL_AWAY):
            group.discard(num)
        if spec is None:
            continue
        ix = index_spec(spec)
        SPECS[num], INDEX[num] = spec, ix
        for ab in spec["abilities"]:
            ABILITY[ab["id"]] = ab
            MOD_OPS[ab["id"]] = frozenset(s["op"] for s in walk_steps(ab.get("modifiers", [])))
        ALIASES[num] = [x for a in ix["rule"] for r in rule_list(a) if r["op"] == "alias" for x in r["names"]]
        for group, kind in ((PERM_NUMS, "permanent"), (REPL_NUMS, "replacement")):
            group.update([num] if ix[kind] else [])
        for group, kind in ((PERM_AWAY, "permanent"), (AUTO_AWAY, "auto"), (REPL_AWAY, "replacement")):
            group.update([num] if any(ability_zone(a) != "field" for a in ix[kind]) else [])
    return before, before_rows


def info(num: str) -> dict:
    """Card record of a card number (KeyError when the card data lacks it)."""
    return CARDS[num]


def abilities(num: str, kind: str) -> list[dict]:
    """A card's ability records of one kind (none for a card without a spec)."""
    return INDEX[num][kind] if num in INDEX else []


def printed_keywords(num: str) -> list[str]:
    """Keyword abilities of a card's spec, or the card data's keywords when it has no spec."""
    return INDEX[num]["keywords"] if num in INDEX else info(num)["keywords"]


def names_of(num: str) -> list[str]:
    """The card's name plus names its text gives it (CR 2-1-3)."""
    return [info(num)["name"]] + ALIASES.get(num, [])


def implemented(num: str) -> bool:
    """True when the card has an effect spec or no text at all (vanilla); DON!!'s text is a rule (CR 6-5-5-2)."""
    return num == DON or num in INDEX or not info(num)["has_text"]


def window_ability(num: str, window: str) -> dict | None:
    """An Event's ability usable in the main or counter window ([Main]/[Counter] pairs via 'also')."""
    return next((a for a in abilities(num, "main") + abilities(num, "counter")
                 if a["kind"] == window or a.get("also") == window), None)


def zone_ok(ability: dict, zone: str) -> bool:
    """True when an ability works with its source in zone."""
    want = ability_zone(ability)
    return want == "any" or want == zone or (want == "field" and zone in FIELD_ZONES)


###############
# State helpers
###############


def other(seat: int) -> int:
    """The opposing seat."""
    return 3 - seat


def player(state: dict, seat: int) -> dict:
    """Player record of seat 1 or 2."""
    return state["players"][seat - 1]


def field(p: dict) -> list[dict]:
    """Leader then Characters: the cards that attack, are attacked and carry DON!!."""
    return p["leader"] + p["characters"]


def tp_first(state: dict) -> list[int]:
    """Both seats, the turn player first (CR 1-3-4)."""
    tp = state["active"] or 1
    return [tp, other(tp)]


def locate(state: dict, iid: int) -> tuple[int, str, dict] | None:
    """(seat, zone, object) of an iid, zone 'attached' for a given DON!!; None when unknown."""
    for p in state["players"]:
        for zone in ZONES:
            for obj in p[zone]:
                if obj["iid"] == iid:
                    return p["seat"], zone, obj
        for carrier in field(p):
            for don in carrier["attached_don"]:
                if don["iid"] == iid:
                    return p["seat"], "attached", don
    return None


def find(state: dict, iid: int) -> tuple[int, str, dict]:
    """locate() that raises KeyError for an unknown iid."""
    hit = locate(state, iid)
    if hit is None:
        raise KeyError(iid)
    return hit


def alive(state: dict, ref: list[int]) -> tuple[int, str, dict] | None:
    """The object of an (iid, oid) pair while it is still that version (CR 3-1-6), else None."""
    hit = locate(state, ref[0])
    return hit if hit and hit[2]["oid"] == ref[1] else None


def on_field(state: dict, iid: int) -> bool:
    """True when iid is a Leader or Character in play."""
    hit = locate(state, iid)
    return hit is not None and hit[1] in ("leader", "characters")


def is_leader(card: dict) -> bool:
    """True for a Leader card."""
    return info(card["num"])["category"] == "leader"


def category(obj: dict) -> str:
    """leader, character, event, stage or don."""
    return info(obj["num"])["category"]


def carrier_of(p: dict, iid: int) -> dict:
    """The Leader or Character a DON!! is given to."""
    return next(c for c in field(p) if any(d["iid"] == iid for d in c["attached_don"]))


def shuffled(state: dict, cards: list[dict]) -> list[dict]:
    """Seeded shuffle; the per-game counter keeps the state replayable."""
    out = list(cards)
    random.Random(f"{state['seed']}:{state['shuffles']}").shuffle(out)
    state["shuffles"] += 1
    return out


def dealt_blind(state: dict, ids: list[int]) -> list[int]:
    """Cards of a sealed hand in an order that says nothing about them: a seeded order of the set of cards, whatever
    order they came to the hand in (the card that arrived last is not the last one offered)."""
    out = sorted(ids)
    random.Random(f"{state['seed']}:blind:{state['batch']}").shuffle(out)
    return out


def ctx_of(seat: int, obj: dict, event: dict | None = None) -> dict:
    """Evaluation context of a card's ability (the fields a frame has)."""
    return {"controller": seat, "src": [obj["iid"], obj["oid"]], "vars": {}, "last": {}, "looked": [],
            "event": event, "did": None}


def new_card(iid: int, num: str) -> dict:
    """A card instance: oid bumps on every move, opt maps [Once Per Turn] ability ids to the turn used."""
    return {"iid": iid, "num": num, "oid": 0, "rested": False, "attached_don": [], "played": 0, "opt": {},
            "face_up": False}


def new_don(iid: int) -> dict:
    """A DON!! card instance."""
    return {"iid": iid, "num": DON, "oid": 0, "rested": False}


def leader_rules(num: str) -> dict:
    """rules[seat] from a Leader's rule records: DON!! deck size, deck-out mode, custom rule hooks (CR 8-1-3-3-3)."""
    out = {"don_deck_size": DON_DECK_SIZE, "deck_out": "lose", "custom": []}
    for rule in (r for a in abilities(num, "rule") for r in rule_list(a)):
        if rule["op"] == "don_deck_size":
            out["don_deck_size"] = rule["n"]
        elif rule["op"] == "deck_out":
            out["deck_out"] = rule["mode"]
        elif rule["op"] == "custom":
            out["custom"].append(rule["fn"])
    return out


def rule_ability(num: str, fn: str) -> dict | None:
    """The rule ability of a card that names a custom rule hook (effects.md 2.7), for its conditions."""
    return next((a for a in abilities(num, "rule") for r in rule_list(a) if r.get("fn") == fn), None)


def start_rules(num: str) -> list[dict]:
    """A Leader's "At the start of the game" rule records (CR 5-2-1-5-1)."""
    return [r for a in abilities(num, "rule") for r in rule_list(a) if r["op"] == "start_of_game"]


def deal(state: dict) -> None:
    """Opening hands: 5 cards from the top of each deck (CR 5-2-1-6); a list split, no events."""
    for p in state["players"]:
        p["hand"], p["deck"] = p["hand"] + p["deck"][:HAND_SIZE], p["deck"][HAND_SIZE:]


def new_state(deck_a: list[str], deck_b: list[str], leader_a: str, leader_b: str, seed: int, dealt: bool = True,
              don: tuple | None = None) -> dict:
    """State v2 (rules_gap 5.2): shuffled decks, hands unless dealt=False, DON!! decks from rules or don (4.3)."""
    for deck, leader in ((deck_a, leader_a), (deck_b, leader_b)):
        if info(leader)["category"] != "leader" or any(info(n)["category"] in ("leader", "don") for n in deck):
            raise ValueError(f"bad deck for leader {leader}")
    state = {"seed": seed, "shuffles": 0, "turn": 0, "first": 0, "active": 0, "phase": "setup", "winner": 0,
             "draw": False, "reason": "", "turns": {"1": 0, "2": 0}, "rules": {}, "effects": [], "next_eid": 1,
             "queue": {"1": [], "2": []}, "next_qid": 1, "batch": 0, "frames": [], "choice": None, "battle": None,
             "process": 0, "loop": {}, "lost": {}, "deck_out_end": {}, "mull_seat": 0, "chooser": 0,
             "extra_turns": {"1": 0, "2": 0}, "picked": [], "players": []}
    iid = 1
    for seat, deck, leader in ((1, deck_a, leader_a), (2, deck_b, leader_b)):
        rules = leader_rules(leader)
        if don is not None:  # a scenario may start a seat with no DON!! at all
            rules["don_deck_size"] = don[seat - 1]
        p = {"seat": seat, "cards": len(deck)} | {zone: [] for zone in ZONES}
        p["leader"] = [new_card(iid, leader)]
        p["deck"] = [new_card(iid + 1 + i, num) for i, num in enumerate(deck)]
        p["don_deck"] = [new_don(iid + 1 + len(deck) + i) for i in range(rules["don_deck_size"])]
        iid += 1 + len(deck) + rules["don_deck_size"]
        state["rules"][str(seat)] = rules
        state["players"].append(p)
        p["deck"] = shuffled(state, p["deck"])
    state["next_iid"] = iid
    if dealt:
        deal(state)
    return state


###############
# Continuous effects and durations
###############


def until_of(state: dict, duration: str | None, controller: int) -> dict:
    """Expiry point of a continuous effect created now (CR 6-2-1, 6-6-1-2, 6-6-1-3, 7-1-5-3); default this turn."""
    turns, opp, tp = state["turns"], other(controller), state["active"]
    me_next, opp_next = turns[str(controller)] + 1, turns[str(opp)] + 1
    table = {"this_battle": {"at": "battle"}, "while_source_on_field": {"at": "source"},
             "start_of_your_next_turn": {"at": "refresh", "seat": controller, "n": me_next},
             "your_next_refresh": {"at": "refreshed", "seat": controller, "n": me_next},
             "start_of_opponents_next_turn": {"at": "refresh", "seat": opp, "n": opp_next},
             "opponents_next_refresh": {"at": "refreshed", "seat": opp, "n": opp_next},
             "end_of_your_next_turn": {"at": "end", "stage": "turn", "seat": controller, "n": me_next},
             "end_of_opponents_next_turn": {"at": "end", "stage": "turn", "seat": opp, "n": opp_next},
             "end_of_opponents_next_end_phase": {"at": "end", "stage": "end_phase", "seat": opp, "n": opp_next}}
    return table.get(duration or "", {"at": "end", "stage": "turn", "seat": tp, "n": turns[str(tp)]})


def add_row(state: dict, row: dict) -> dict:
    """Append a continuous-effect row with the next id (rules_gap 5.6)."""
    row = {"id": state["next_eid"], **row}
    state["next_eid"] += 1
    state["effects"].append(row)
    return row


def source_on_field(state: dict, ref: list[int]) -> bool:
    """True while the (iid, oid) source is on the field."""
    hit = alive(state, ref)
    return hit is not None and hit[1] in FIELD_ZONES


def rows(state: dict, kind: str) -> list[dict]:
    """Live rows of one kind; a while_source row lapses with its source."""
    return [r for r in state["effects"] if r["kind"] == kind
            and (r["until"]["at"] != "source" or source_on_field(state, r["source"]))]


def row_covers(state: dict, row: dict, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """True when a row applies to obj: a fixed (iid, oid) target or a live filter."""
    if "targets" in row:
        return [obj["iid"], obj["oid"]] in row["targets"]
    return covers(state, row["ctx"], row["filter"], seat, zone, obj, depth)


def expire(state: dict, at: str, seat: int = 0, stage: str = "") -> None:
    """Drop rows whose duration ends here, and fixed-target rows whose targets all left their area (CR 3-1-6)."""
    keep = []
    for row in state["effects"]:
        u = row["until"]
        due = u["at"] == at and (at == "battle" or (u["seat"] == seat and u["n"] <= state["turns"][str(seat)]
                                                     and u.get("stage", stage) == stage))
        gone = "targets" in row and not any(alive(state, t) for t in row["targets"])
        dead = u["at"] == "source" and not source_on_field(state, row["source"])
        if not (due or gone or dead):
            keep.append(row)
    state["effects"] = keep


def fire_delayed(state: dict, point: str, seat: int = 0) -> None:
    """Queue the delayed effects due at point as new effects of their controllers (effects.md 3.6 delayed)."""
    due = [r for r in state["effects"] if r["kind"] == "delayed" and r["point"] == point
           and (not seat or r["seat"] == seat)]
    state["effects"] = [r for r in state["effects"] if r not in due]
    for row in due:
        oids = row.get("oids", {})

        def same(v: object, oids: dict = oids) -> object:
            """A bound card list without the cards that became new objects since (CR 3-1-6), else the value."""
            return [i for i in v if str(i) not in oids or alive(state, [i, oids[str(i)]])] if isinstance(v, list) else v
        state["queue"][str(row["controller"])].append(
            {"qid": next_qid(state), "batch": state["batch"], "seat": row["controller"], "src": row["source"],
             "ab": row.get("ab"), "steps": row["steps"], "event": None,
             "vars": {k: same(v) for k, v in row["vars"].items()},
             "last": {k: same(v) for k, v in row["last"].items()}})


###############
# Query layer: power, cost, keywords, restrictions (rules_gap 5.6)
###############


def perm_sources(state: dict) -> list[tuple[int, str, dict]]:
    """Cards whose permanent effects may apply, turn player's first (CR 8-1-3-3-5)."""
    out = []
    for seat in tp_first(state):
        p = player(state, seat)
        for zone in FIELD_ZONES:
            out += [(seat, zone, o) for o in p[zone] if o["num"] in PERM_NUMS]
        for zone in AWAY_ZONES:
            out += [(seat, zone, o) for o in p[zone] if o["num"] in PERM_AWAY]
    return out


def live_mods(state: dict, ctx: dict, steps: list[dict], ops: frozenset, depth: int) -> list[dict]:
    """A permanent's modifiers of the given ops, an 'if' read as a live condition."""
    out = []
    for m in steps:
        if m["op"] == "if":
            branch = m["then"] if conds_ok(state, ctx, m["cond"], depth) else m.get("else", [])
            out += live_mods(state, ctx, branch, ops, depth)
        elif m["op"] in ops:
            out.append(m)
    return out


def mods(state: dict, ops: frozenset, seat: int, zone: str, obj: dict, depth: int) -> list[tuple[dict, dict]]:
    """(modifier, context) of every valid permanent effect of the given ops that covers obj (CR 8-1-3-3)."""
    if depth >= PERM_DEPTH:  # ponytail: nesting cap, not a fixed point
        return []
    out = []
    for s_seat, s_zone, src in perm_sources(state):
        for ab in abilities(src["num"], "permanent"):
            if not (MOD_OPS[ab["id"]] & ops) or not zone_ok(ab, s_zone):
                continue
            ctx = ctx_of(s_seat, src)
            if not conds_ok(state, ctx, ab.get("conditions", []), depth + 1):
                continue
            if negated(state, s_seat, s_zone, src, depth + 1):
                continue
            out += [(m, ctx) for m in live_mods(state, ctx, ab["modifiers"], ops, depth + 1)
                    if covers(state, ctx, m["target"], seat, zone, obj, max(depth + 1, select_depth(m)))]
    return out


def select_depth(m: dict) -> int:
    """Depth a modifier's selector is read at: a base power setter selects on printed values (CR 4-9-2)."""
    return PERM_DEPTH - 1 if m["op"] == "base_power" else 0  # ponytail: no permanent effect in its filters


def negated(state: dict, seat: int, zone: str, obj: dict, depth: int = 0, timings: tuple = ()) -> bool:
    """True when the card's effects are negated (CR 8-2); a negation naming a timing hits only those effects."""
    def hits(neg: dict) -> bool:
        """The negation is not limited to a timing, or the effect's timing is the one it names."""
        return not neg.get("timing") or neg["timing"] in timings
    return (any(hits(r) and row_covers(state, r, seat, zone, obj, depth) for r in rows(state, "negate"))
            or any(hits(m) for m, _ in mods(state, frozenset({"negate"}), seat, zone, obj, depth)))


def base_power(state: dict, seat: int, zone: str, obj: dict, depth: int = 0) -> int:
    """Printed power, or the highest 'base power becomes X' (CR 4-9-2-1)."""
    sets = [r["n"] for r in rows(state, "base_power") if row_covers(state, r, seat, zone, obj, depth)]
    sets += [num(state, ctx, m["n"], depth + 1) for m, ctx in mods(state, frozenset({"base_power"}), seat, zone, obj,
                                                                       depth)]
    return max(sets) if sets else info(obj["num"])["power"] or 0


def power_at(state: dict, seat: int, zone: str, obj: dict, depth: int = 0) -> int:
    """Current power: base + changes + 1000 per given DON!! on its owner's turn (CR 6-5-5-2); may be negative."""
    total = base_power(state, seat, zone, obj, depth)
    total += sum(r["amount"] for r in rows(state, "power") if row_covers(state, r, seat, zone, obj, depth))
    total += sum(num(state, ctx, m["amount"], depth + 1)
                 for m, ctx in mods(state, frozenset({"power"}), seat, zone, obj, depth))
    if zone in ("leader", "characters") and state["active"] == seat:
        total += 1000 * len(obj["attached_don"])
    return total


def power(state: dict, iid: int, depth: int = 0) -> int:
    """Current power of a card by iid."""
    return power_at(state, *find(state, iid), depth)


def cost_at(state: dict, seat: int, zone: str, obj: dict, depth: int = 0) -> int:
    """Current cost: base (printed or highest set, CR 4-9-2-2) + changes, read as 0 when negative (CR 1-3-6-2)."""
    sets = [r["n"] for r in rows(state, "base_cost") if row_covers(state, r, seat, zone, obj, depth)]
    sets += [num(state, ctx, m["n"], depth + 1)
             for m, ctx in mods(state, frozenset({"base_cost", "set_cost"}), seat, zone, obj, depth)]
    total = max(sets) if sets else info(obj["num"])["cost"] or 0
    total += sum(r["amount"] for r in rows(state, "cost") if row_covers(state, r, seat, zone, obj, depth))
    total += sum(num(state, ctx, m["amount"], depth + 1)
                 for m, ctx in mods(state, frozenset({"cost"}), seat, zone, obj, depth))
    return max(0, total)


def play_cost(state: dict, seat: int, zone: str, obj: dict) -> int:
    """DON!! to pay to play a card from hand: its cost less 'the next time you play' cuts, never below 0."""
    cuts = sum(r["amount"] for r in rows(state, "next_play_cost") if r["controller"] == seat
               and row_covers(state, r, seat, zone, obj, 0))  # a cut of the play's price, not of the card's cost
    return max(0, cost_at(state, seat, zone, obj) + cuts)


def counter_at(state: dict, seat: int, obj: dict, depth: int = 0) -> int:
    """Counter value: printed, a 'counter' effect, or a rule's grant to Characters without one; the highest (2-10-4)."""
    rec = info(obj["num"])
    hit = locate(state, obj["iid"])
    zone = hit[1] if hit else "hand"
    # only Characters have one by the rules (CR 2-10-2), but a 'counter' effect gives one to any card it covers:
    # card text over the rules (CR 1-3-1), as "All Stage cards in your hand have a +3000 Counter"
    best = max([rec["counter"] or 0]
               + [r["amount"] for r in rows(state, "counter") if row_covers(state, r, seat, zone, obj, depth)]
               + [num(state, ctx, m["amount"], depth + 1)
                  for m, ctx in mods(state, frozenset({"counter"}), seat, zone, obj, depth)])
    if rec["counter"] or rec["category"] != "character":
        return best
    for rule in (r for a in abilities(player(state, seat)["leader"][0]["num"], "rule") for r in rule_list(a)):
        if rule["op"] == "counter_grant" and set(rule["types"]) & set(rec["types"]):
            best = max(best, rule["amount"])
    return best


def keywords_at(state: dict, seat: int, zone: str, obj: dict, depth: int = 0) -> set[str]:
    """Current keywords: printed unless negated, plus granted ones (derived, never stored; CR 3-1-6)."""
    out = set() if negated(state, seat, zone, obj, depth) else set(printed_keywords(obj["num"]))
    out |= {r["keyword"] for r in rows(state, "keyword") if row_covers(state, r, seat, zone, obj, depth)}
    out |= {m["keyword"] for m, _ in mods(state, frozenset({"keyword"}), seat, zone, obj, depth)}
    return out


def keywords(state: dict, iid: int) -> set[str]:
    """Current keywords of a card by iid."""
    return keywords_at(state, *find(state, iid))


def by_character(cause: dict) -> bool:
    """A Character card's effect caused it; a [Trigger] is not a Character's effect (OP12 Koala Q&A)."""
    return cause.get("kind") == "effect" and info(cause.get("num") or DON)["category"] == "character" and not cause.get(
        "trigger")


def cause_ok(spec: dict, seat: int, cause: dict | None, process: str = "") -> bool:
    """A restriction or replacement 'by' against the action's cause, read from seat (CR 10-2-1-3); unknown raises."""
    by = spec.get("by")
    if not by:
        return True
    if by not in LIMIT_BY:
        raise ValueError(f"unknown restriction/replacement 'by' {by!r} (core.LIMIT_BY)")
    kind, controller = (cause or {}).get("kind"), (cause or {}).get("controller")
    mine, effect = controller == seat, kind == "effect"
    table = {"battle": kind == "battle", "effect": effect, "opponent_effect": effect and not mine,
             "your_effect": effect and mine,
             "opponent_character_effect": bool(cause) and by_character(cause) and not mine,
             "refresh": kind == "rule", "ko_or_opponent_effect": process == "ko" or (effect and not mine)}
    return table[by]


def limit_ok(state: dict, spec: dict, ctx: dict, seat: int, zone: str, obj: dict, cause: dict | None,
             depth: int) -> bool:
    """A restriction or permission's scope: cause, cause filter, while-attacking and exceptions."""
    if not cause_ok(spec, seat, cause):
        return False
    if spec.get("by_filter") and not cause_card_ok(state, ctx, spec["by_filter"], cause, depth):
        return False
    battle = state["battle"]
    if "attackers" in spec and not (battle and battle["attacker"] in spec["attackers"]):
        return False
    if spec.get("while_attacking") and "attackers" not in spec:
        hit = locate(state, battle["attacker"]) if battle else None
        if not hit or not covers(state, ctx, spec["while_attacking"], *hit, depth):
            return False
    return not (spec.get("except") and covers(state, ctx, spec["except"], seat, zone, obj, depth))


def restricted(state: dict, seat: int, zone: str, obj: dict, what: str, cause: dict | None = None,
               depth: int = 0) -> bool:
    """True when a restriction forbids what for obj (prohibition beats instruction, CR 1-3-3)."""
    if any(r["what"] == what and row_covers(state, r, seat, zone, obj, depth)
           and limit_ok(state, r, r["ctx"], seat, zone, obj, cause, depth) for r in rows(state, "restrict")):
        return True
    return any(m["what"] == what and limit_ok(state, m, ctx, seat, zone, obj, cause, depth)
               for m, ctx in mods(state, frozenset({"restrict"}), seat, zone, obj, depth))


def barred(state: dict, process: str, hit: Hit, cause: dict | None) -> bool:
    """True when a restriction stops process on hit; 'cannot be removed' stops a K.O. too (CR 4-11-2)."""
    return any(restricted(state, *hit, what, cause) for what in BARS.get(process, ()))


def permitted(state: dict, seat: int, zone: str, obj: dict, what: str, depth: int = 0) -> bool:
    """True when a permission allows what for obj (attack active Characters, attack the turn played)."""
    if any(r["what"] == what and row_covers(state, r, seat, zone, obj, depth) for r in rows(state, "permit")):
        return True
    return any(m["what"] == what for m, _ in mods(state, frozenset({"permit"}), seat, zone, obj, depth))


def player_restricted(state: dict, seat: int, what: str, hit: Hit | None = None, depth: int = 0) -> bool:
    """True when a player restriction forbids seat's action (with an optional card filter, its zone included)."""
    for r in rows(state, "restrict_player"):
        sel = r.get("filter")
        if r["what"] == what and r["seat"] == seat and (not sel or hit is not None and (
                "zone" not in sel or hit[1] in area_names(sel["zone"], sel))
                and obj_ok(state, r["ctx"], sel, *hit, depth)):
            return True
    return False


###############
# Selectors (effects.md 3.3, 4.3)
###############


def compare(value: int, cmp: str, target: int, high: int = 0) -> bool:
    """value cmp target; 'between' is target <= value <= high."""
    return {"<=": value <= target, ">=": value >= target, "==": value == target, "<": value < target,
            ">": value > target, "between": target <= value <= high}[cmp]


def in_range(state: dict, ctx: dict, rng: list, value: int, depth: int) -> bool:
    """A selector range [cmp, num_expr, high] against a value."""
    return compare(value, rng[0], num(state, ctx, rng[1], depth), rng[2] if len(rng) > 2 else 0)


def side_seats(state: dict, ctx: dict, side: str | None, zone: str) -> list[int]:
    """Seats a selector side names; no side means both on the field, the controller elsewhere."""
    me = ctx["controller"]
    if side == "you":
        return [me]
    if side == "opponent":
        return [other(me)]
    if side or zone in ANY_SIDE_ZONES:
        return tp_first(state)
    return [me]


def area_names(zone: str, sel: dict) -> tuple[str, ...]:
    """Engine zones of a selector; plain 'cards' on the field include the cost area's DON!! (CR 3-1-2)."""
    if zone != "field":
        return ZONE_MAP[zone]
    if sel.get("cat"):
        return tuple(z for c in sel["cat"] for z in CAT_ZONES[c])
    return FIELD_ZONES + (("cost_area",) if set(sel) - NOT_FILTERS <= DON_FILTERS else ())


def zone_objects(p: dict, name: str) -> list[dict]:
    """Objects of an engine zone, 'attached' collecting given DON!!."""
    return [d for c in field(p) for d in c["attached_don"]] if name == "attached" else p[name]


def implied_ok(zone: str, obj: dict) -> bool:
    """The rested state the selector zones don_rested / don_active imply."""
    return {"don_rested": obj.get("rested") is True, "don_active": obj.get("rested") is False}.get(zone, True)


def obj_ok(state: dict, ctx: dict, sel: dict, seat: int, zone: str, obj: dict, depth: int = 0) -> bool:
    """True when obj passes every filter of a selector (quantity and placement keys skipped)."""
    return all(FILTERS[key](state, ctx, want, seat, zone, obj, depth)
               for key, want in sel.items() if key not in NOT_FILTERS)


def src_iid(ctx: dict) -> int:
    """The context's source card, 0 when a delayed effect's source left its area since (CR 3-1-6: a new card)."""
    return ctx["src"][0] if ctx.get("src") and not ctx.get("gone") else 0


def battle_ids(state: dict) -> tuple[int, int]:
    """(attacker, target) of the battle while each is still the card that battles (CR 3-1-6), else 0."""
    battle = state["battle"]
    if not battle:
        return 0, 0
    att = battle["att"][0] if alive(state, battle["att"]) else 0
    tgt = battle["tgt"][0] if alive(state, battle["tgt"]) else 0
    return att, tgt


def ref_ids(state: dict, ctx: dict, ref: str) -> list[int]:
    """iids a selector ref names (effects.md 3.3 ref list)."""
    me, event = ctx["controller"], ctx.get("event") or {}
    lead = player(state, me)["leader"][0]["iid"]
    opp_lead = player(state, other(me))["leader"][0]["iid"]
    src = src_iid(ctx)
    last = ctx.get("last", {})
    att, tgt = battle_ids(state)
    battled = (tgt if src == att else att) if src and src in (att, tgt) else 0
    table = {"self": [src], "it": last.get("it", []), "rest": list(ctx.get("looked", [])),
             "revealed": last.get("revealed", []), "paid": last.get("paid", []), "your_leader": [lead],
             "opp_leader": [opp_lead], "self_and_leader": [src, lead],
             "you_all": [c["iid"] for c in field(player(state, me))],
             "opp_all": [c["iid"] for c in field(player(state, other(me)))],
             "battled": [battled], "attacker": [att], "attack_target": [tgt],
             "played": [event["iid"]] if "iid" in event else [],
             "chosen": ctx.get("vars", {}).get("chosen", []), "owner_leader": [lead]}
    return [i for i in table[ref] if i]


def unseen(ctx: dict, zone: str, obj: dict) -> bool:
    """A card whose face is hidden from the other seat: in a hand, a deck or face-down Life, and not revealed by the
    effect under way."""
    return (zone in SECRET_ZONES and not obj.get("face_up")
            and obj["iid"] not in (ctx.get("last") or {}).get("revealed", []))


def fits_guess(state: dict, ctx: dict, sel: dict, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """obj_ok under a guess (could_pay): any unseen card may be one that fits."""
    return unseen(ctx, zone, obj) or obj_ok(state, ctx, sel, seat, zone, obj, depth)


def reads_hidden(state: dict, ctx: dict, sel: dict, default: str, masked: bool = False) -> bool:
    """True when what a selector finds depends on the face of an unseen card, so how many it finds must not show.
    masked: a filter outside the selector (an op's own, an enclosing union's) reads the card too."""
    if "ref" in sel:
        return False
    parts = sel.get("any_of") or sel.get("all_of")
    masked = masked or any(k not in UNCONDITIONED and k not in ("any_of", "all_of") for k in sel)
    if parts:
        return any(reads_hidden(state, ctx, inherit(sel, p), default, masked) for p in parts)
    zone = sel.get("zone") or default
    if not masked or zone not in SECRET_ZONES:
        return False
    plain = {k: v for k, v in sel.items() if k in PART_KEYS}
    return any(unseen(ctx, h[1], h[2]) for h in candidates(state, ctx, plain, zone, 0))


def candidates(state: dict, ctx: dict, sel: dict, default: str, depth: int) -> list[tuple[int, str, dict]]:
    """(seat, zone, object) of every object in the selector's zones that passes its filters."""
    zone = sel.get("zone") or default
    passes = fits_guess if ctx.get("guess") else obj_ok
    if zone in ("looked", "revealed"):
        ids = ctx.get("looked", []) if zone == "looked" else ctx.get("last", {}).get("revealed", [])
        hits = [locate(state, i) for i in ids]
        return [h for h in hits if h and passes(state, ctx, sel, *h, depth)]
    out = []
    for seat in side_seats(state, ctx, sel.get("side"), zone):
        p = player(state, seat)
        for name in area_names(zone, sel):
            out += [(seat, name, o) for o in zone_objects(p, name)
                    if implied_ok(zone, o) and passes(state, ctx, sel, seat, name, o, depth)]
    return out


def inherit(sel: dict, part: dict) -> dict:
    """A union part with the outer selector's zone and side unless it names its own (effects.md 3.3)."""
    return {**{k: v for k, v in sel.items() if k in PART_KEYS}, **part}


def matches(state: dict, ctx: dict, sel: dict, default: str = "field", depth: int = 0) -> list[tuple[int, str, dict]]:
    """Every object a selector names, quantities ignored (refs, a ref's side, any_of unions, all_of parts)."""
    if "ref" in sel:
        hits = [locate(state, i) for i in ref_ids(state, ctx, sel["ref"])]
        seats = side_seats(state, ctx, sel["side"], "field") if "side" in sel else (1, 2)
        return [h for h in hits if h and h[0] in seats and obj_ok(state, ctx, sel, *h, depth)]
    parts = sel.get("any_of") or sel.get("all_of")
    if parts:
        out, seen, passes = [], set(), fits_guess if ctx.get("guess") else obj_ok
        for part in parts:
            for hit in matches(state, ctx, inherit(sel, part), default, depth):
                if hit[2]["iid"] not in seen and passes(state, ctx, sel, *hit, depth):
                    seen.add(hit[2]["iid"])
                    out.append(hit)
        return out
    return candidates(state, ctx, sel, default, depth)


def covers(state: dict, ctx: dict, sel: dict, seat: int, zone: str, obj: dict, depth: int = 0) -> bool:
    """True when a selector (read as a live filter) includes obj."""
    if "ref" in sel:
        sided = "side" not in sel or seat in side_seats(state, ctx, sel["side"], "field")
        return sided and obj["iid"] in ref_ids(state, ctx, sel["ref"]) and obj_ok(state, ctx, sel, seat, zone, obj,
                                                                                    depth)
    parts = sel.get("any_of") or sel.get("all_of")
    if parts:
        return any(covers(state, ctx, inherit(sel, p), seat, zone, obj, depth) for p in parts) and obj_ok(
            state, ctx, sel, seat, zone, obj, depth)
    where = sel.get("zone") or "field"
    if where in ("looked", "revealed"):
        ids = ctx.get("looked", []) if where == "looked" else ctx.get("last", {}).get("revealed", [])
        return obj["iid"] in ids and obj_ok(state, ctx, sel, seat, zone, obj, depth)
    return (seat in side_seats(state, ctx, sel.get("side"), where) and zone in area_names(where, sel)
            and implied_ok(where, obj) and obj_ok(state, ctx, sel, seat, zone, obj, depth))


def quantity(sel: dict, count: int, secret: bool) -> tuple[int, int] | None:
    """(min, max) picks of a selector over count candidates; None = every match, no pick (CR 8-4-4-1, 8-4-4-2)."""
    if "up_to" in sel or "up_to_total" in sel:
        return 0, min(sel.get("up_to", sel.get("up_to_total", 0)), count)
    if sel.get("any_number"):
        return 0, count
    if "n" in sel:
        return (0 if secret else min(sel["n"], count)), min(sel["n"], count)
    return None


def set_rule(state: dict, ctx: dict, sel: dict) -> dict | None:
    """What a picked set must satisfy as a whole: distinct card names, a total power or cost (effects.md 4.3)."""
    total = sel.get("total")
    if not (sel.get("distinct_names") or total):
        return None
    return {"distinct": bool(sel.get("distinct_names")),
            "total": {**total, "value": num(state, ctx, total["value"])} if total else None}


def set_ok(state: dict, rule: dict | None, ids: list[int]) -> bool:
    """True when the picked cards meet the set rule (no two share a card name; their total compares)."""
    if not rule:
        return True
    hits = [find(state, i) for i in ids]
    if rule["distinct"] and len({info(h[2]["num"])["name"] for h in hits}) < len(hits):
        return False
    total = rule["total"]
    reader = cost_at if total and total["of"] == "cost" else power_at
    return not total or compare(sum(reader(state, *h) for h in hits), total["cmp"], total["value"])


def distinct_count(hits: list[tuple[int, str, dict]], sel: dict) -> int:
    """How many cards a selector counts: different card names only when it says distinct_names."""
    return len({info(h[2]["num"])["name"] for h in hits}) if sel.get("distinct_names") else len(hits)


@filt("cat")
def f_cat(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Card category."""
    return category(obj) in want


@filt("names")
def f_names(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """[Name] including names from text (CR 2-1-3)."""
    return bool(set(names_of(obj["num"])) & set(want))


@filt("not_names")
def f_not_names(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Not any of the names."""
    return not set(names_of(obj["num"])) & set(want)


@filt("name_contains")
def f_name_contains(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Partial "name" (CR 2-1-2-1)."""
    return any(w in n for n in names_of(obj["num"]) for w in want)


@filt("types")
def f_types(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """{Type}, any of (CR 2-4-3)."""
    return bool(set(info(obj["num"])["types"]) & set(want))


@filt("type_contains")
def f_type_contains(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """A type including the text (CR 2-4-3-1)."""
    return any(w in t for t in info(obj["num"])["types"] for w in want)


@filt("not_type_contains")
def f_not_type_contains(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """No type including any of the texts ('that do not have a type including "Roger Pirates"')."""
    return not f_type_contains(state, ctx, want, seat, zone, obj, depth)


@filt("attribute")
def f_attribute(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """<Attribute>, any of (CR 2-5), printed or gained by an effect."""
    had = set(info(obj["num"])["attributes"]) | {r["attribute"] for r in rows(state, "attribute")
                                                   if row_covers(state, r, seat, zone, obj, depth + 1)}
    return bool(had & set(want))


@filt("not_attribute")
def f_not_attribute(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """None of the attributes ('without the <Special> attribute')."""
    return not f_attribute(state, ctx, want, seat, zone, obj, depth)


@filt("colors")
def f_colors(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Color, any of; a multicolor card is each of its colors (CR 2-3-5)."""
    return bool(set(info(obj["num"])["colors"]) & set(want))


@filt("multicolor")
def f_multicolor(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Two or more colors (CR 2-3-6)."""
    return (len(info(obj["num"])["colors"]) > 1) == want


@filt("rested")
def f_rested(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Rested or active."""
    return obj.get("rested") is want


@filt("face_up")
def f_face_up(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """A face-up Life card (CR 3-10-2-1)."""
    return obj.get("face_up", False) is want


@filt("has_trigger")
def f_has_trigger(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Has a [Trigger]."""
    return bool(abilities(obj["num"], "trigger") or info(obj["num"]).get("trigger")) is want


@filt("has_counter")
def f_has_counter(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Has a Counter value."""
    return (counter_at(state, seat, obj, depth + 1) > 0) is want


@filt("vanilla")
def f_vanilla(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """No base effect (CR 2-8-5)."""
    return (not info(obj["num"])["has_text"]) is want


@filt("given")
def f_given(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """A given DON!!, or a card with DON!! given."""
    return (zone == "attached" or bool(obj.get("attached_don"))) is want


@filt("other_than_self")
def f_other(state: dict, ctx: dict, want: bool, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Not the effect's own card."""
    return (obj["iid"] != src_iid(ctx)) is want


@filt("keyword")
def f_keyword(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Has the keyword now."""
    return want in keywords_at(state, seat, zone, obj, depth + 1)


@filt("cost")
def f_cost(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Current cost in range."""
    return in_range(state, ctx, want, cost_at(state, seat, zone, obj, depth + 1), depth)


@filt("base_cost")
def f_base_cost(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Printed cost in range (CR 4-9)."""
    return in_range(state, ctx, want, info(obj["num"])["cost"] or 0, depth)


@filt("power")
def f_power(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Current power in range."""
    return in_range(state, ctx, want, power_at(state, seat, zone, obj, depth + 1), depth)


@filt("base_power")
def f_base_power(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Base power in range (CR 4-9)."""
    return in_range(state, ctx, want, base_power(state, seat, zone, obj, depth + 1), depth)


@filt("counter")
def f_counter(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Counter value in range."""
    return in_range(state, ctx, want, counter_at(state, seat, obj, depth + 1), depth)


@filt("don_given")
def f_don_given(state: dict, ctx: dict, want: list, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Given DON!! count in range."""
    return in_range(state, ctx, want, len(obj.get("attached_don", [])), depth)


@filt("in")
def f_in(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Among the cards bound to a name."""
    return obj["iid"] in ctx.get("vars", {}).get(want, [])


@filt("exclude")
def f_exclude(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Not among the cards bound to a name."""
    return obj["iid"] not in ctx.get("vars", {}).get(want, [])


@filt("without_effect")
def f_without_effect(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Has no printed auto effect of that timing; a negated one still counts as had (CR 8-2, Teach Leader Q&A)."""
    return not any(want in (a["timing"], a.get("timing_also")) for a in abilities(obj["num"], "auto"))


@filt("kept")
def f_kept(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """A card the source's effect remembered under the name, still the same object (CR 3-1-6)."""
    src = src_obj(state, ctx)
    return bool(src) and [obj["iid"], obj["oid"]] in src.get("kept", {}).get(want, [])


@filt("of")
def f_of(state: dict, ctx: dict, want: str | dict, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """A given DON!! on a card a ref ('it', 'self') or a selector names."""
    if zone != "attached":
        return False
    carrier = locate(state, carrier_of(player(state, seat), obj["iid"])["iid"])
    return carrier is not None and covers(state, ctx, {"ref": want} if isinstance(want, str) else want, *carrier, depth)


###############
# Conditions and numbers (effects.md 3.5)
###############


def conds_ok(state: dict, ctx: dict, conds: list[dict], depth: int = 0) -> bool:
    """An AND list of conditions (CR 8-3-2-1)."""
    return all(CONDITIONS[c["op"]](state, ctx, c, depth) for c in conds)


def num(state: dict, ctx: dict, expr: int | dict, depth: int = 0) -> int:
    """Value of a num_expr: an int, a count, a bound variable, a ratio, a power or a sum."""
    if isinstance(expr, int):
        return expr
    if "var" in expr:
        value = ctx.get("vars", {}).get(expr["var"], 0)
        return len(value) if isinstance(value, list) else value
    if "mul" in expr:
        return expr["mul"] * (num(state, ctx, expr["count"] if "var" in expr["count"] else {"count": expr["count"]},
                                  depth) // expr["per"])
    if "count" in expr:
        return distinct_count(matches(state, ctx, expr["count"], "field", depth), expr["count"])
    if "power_of" in expr:
        hits = matches(state, ctx, expr["power_of"], "field", depth)
        reader = base_power if expr.get("base") else power_at
        return reader(state, *hits[0], depth + 1) if hits else 0
    return sum(num(state, ctx, e, depth) for e in expr["sum"])


def src_obj(state: dict, ctx: dict) -> dict | None:
    """The context's source object wherever it is now."""
    hit = locate(state, src_iid(ctx))
    return hit[2] if hit else None


def zone_count(state: dict, seat: int, zone: str) -> int:
    """Cards (or DON!!) a count condition reads in one seat's zone."""
    p = player(state, seat)
    if zone in ("don_rested", "don_active"):
        return sum(d["rested"] is (zone == "don_rested") for d in p["cost_area"])
    return sum(len(zone_objects(p, z)) for z in COUNT_ZONES[zone])


@cond("leader")
def c_leader(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """The (opponent's) Leader matches."""
    seat = other(ctx["controller"]) if c.get("side") == "opponent" else ctx["controller"]
    lead = player(state, seat)["leader"][0]
    return obj_ok(state, ctx, {k: v for k, v in c.items() if k not in ("op", "side")}, seat, "leader", lead, depth)


@cond("count")
def c_count(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """Cards in a zone, compared."""
    total = sum(zone_count(state, s, c["zone"]) for s in side_seats(state, ctx, c["side"], "hand"))
    return compare(total, c["cmp"], c["n"])


@cond("exists")
def c_exists(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """Matching cards counted (distinct names if asked), compared; a total must hold for them all (CR 3-1-2-1)."""
    sel = {**c["filter"], "side": c["side"], "zone": c.get("zone") or c["filter"].get("zone") or "field"}
    hits = matches(state, ctx, sel, "field", depth)
    total = set_rule(state, ctx, {"total": sel["total"]}) if "total" in sel else None
    return compare(distinct_count(hits, sel), c["cmp"], c["n"]) and set_ok(state, total, [h[2]["iid"] for h in hits])


@cond("compare")
def c_compare(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """Two numbers compared."""
    return compare(num(state, ctx, c["left"], depth), c["cmp"], num(state, ctx, c["right"], depth))


@cond("don_attached")
def c_don_attached(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """[DON!! xN]: N or more DON!! given to this card (CR 10-2-9)."""
    obj = src_obj(state, ctx)
    return obj is not None and len(obj.get("attached_don", [])) >= c["n"]


@cond("turn_at_least")
def c_turn_at_least(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """The controller's own turn count (rules_gap 3.7, 6-5-6-1)."""
    return state["turns"][str(ctx["controller"])] >= c["n"]


@cond("your_turn")
def c_your_turn(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """[Your Turn] (CR 10-2-11)."""
    return state["active"] == ctx["controller"]


@cond("opponent_turn")
def c_opponent_turn(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """[Opponent's Turn] (CR 10-2-12)."""
    return state["active"] == other(ctx["controller"])


@cond("self")
def c_self(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """This card is rested / was played this turn / has power or DON!! in range."""
    hit = locate(state, src_iid(ctx))
    if hit is None:
        return False
    seat, zone, obj = hit
    checks = [c.get("rested") is None or obj.get("rested") is c["rested"],
              c.get("played_this_turn") is None or (obj.get("played") == state["turn"]) is c["played_this_turn"],
              "power" not in c or in_range(state, ctx, c["power"], power_at(state, seat, zone, obj, depth + 1), depth),
              "don_given" not in c or in_range(state, ctx, c["don_given"], len(obj.get("attached_don", [])), depth)]
    return all(checks)


@cond("did")
def c_did(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """"If you do" / "If they do not": the previous optional action happened."""
    return bool(ctx.get("did")) is c.get("value", True)


@cond("matches")
def c_matches(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """The referenced cards (revealed, it, paid, self) match a filter."""
    hits = [locate(state, i) for i in ref_ids(state, ctx, c["ref"])]
    return bool(hits) and all(h and obj_ok(state, ctx, c["filter"], *h, depth) for h in hits)


@cond("only")
def c_only(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """Every Character of the side matches the filter (and there is one)."""
    hits = matches(state, ctx, {"side": c["side"], "cat": ["character"]}, "field", depth)
    return bool(hits) and all(obj_ok(state, ctx, c["filter"], *h, depth) for h in hits)


@cond("battling")
def c_battling(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """This card is battling a card that matches the filter."""
    ids = ref_ids(state, ctx, "battled")
    hit = locate(state, ids[0]) if ids else None
    return hit is not None and obj_ok(state, ctx, c["filter"], *hit, depth)


@cond("any")
def c_any(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """Any of the conditions."""
    return any(conds_ok(state, ctx, [x], depth) for x in c["of"])


@cond("not")
def c_not(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """The condition does not hold."""
    return not conds_ok(state, ctx, [c["cond"]], depth)


###############
# Events and the trigger queue (rules_gap 5.4, CR 8-6)
###############


def next_qid(state: dict) -> int:
    """Next queue entry id."""
    state["next_qid"] += 1
    return state["next_qid"] - 1


def cause_card_ok(state: dict, ctx: dict, sel: dict, cause: dict | None, depth: int = 0) -> bool:
    """The card whose effect (or battle) is the cause matches sel, its side read from ctx (printed facts if gone)."""
    if not cause or cause.get("kind") not in ("effect", "battle"):
        return False
    hit = locate(state, cause.get("source", 0)) or (cause.get("controller", 0), "gone", {
        "iid": cause.get("source", 0), "oid": -1, "num": cause.get("num") or DON})
    sided = "side" not in sel or hit[0] in side_seats(state, ctx, sel["side"], "field")  # "your opponent's Characters"
    return sided and obj_ok(state, ctx, sel, *hit, depth)


def event_ok(state: dict, ab: dict, seat: int, obj: dict, e: dict, flt: dict | None = None) -> bool:
    """An auto ability's event filter (side, self, filter, by, by_filter, attacker, n; any_of) against an event."""
    flt = ab.get("event", {}) if flt is None else flt
    # one ability, several event shapes (OR), one [Once Per Turn]; a part reads the outer keys it does not set
    if "any_of" in flt:
        rest = {k: v for k, v in flt.items() if k != "any_of"}
        return any(event_ok(state, ab, seat, obj, e, {**rest, **part}) for part in flt["any_of"])
    if flt.get("by_filter") and not cause_card_ok(state, ctx_of(seat, obj), flt["by_filter"], e.get("cause")):
        return False
    if flt.get("target") == "self" and e.get("iid") != obj["iid"]:
        return False
    if "attacker" in flt and not ("attacker" in e and locate(state, e["attacker"])
                                  and category(locate(state, e["attacker"])[2]) == flt["attacker"]):
        return False
    side = flt.get("side")
    if (side == "you" and e.get("seat") != seat) or (side == "opponent" and e.get("seat") == seat):
        return False
    if "filter" in flt and "iid" in e:  # an event about no card (damage, DON!! returned) has nothing to filter
        hit = locate(state, e["iid"])
        inner = flt["filter"].get("side")
        if hit is None or not obj_ok(state, ctx_of(seat, obj), flt["filter"], *hit):
            return False
        if (inner == "you" and hit[0] != seat) or (inner == "opponent" and hit[0] == seat):
            return False
    if flt.get("by") and not event_by(flt["by"], seat, e):
        return False
    return ab.get("timing") in COUNT_TIMINGS or e.get("count", 1) >= flt.get("n", 1)


def event_by(by: str, seat: int, e: dict) -> bool:
    """An event filter's 'by': whose effect, a Character's effect, a K.O., or the area the card came from."""
    if by.startswith("from_"):  # "played from your trash"
        return e.get("from") == by[len("from_"):]
    if by not in EVENT_BY:
        raise ValueError(f"unknown event 'by' {by!r} (core.EVENT_BY)")
    cause = e.get("cause") or {}
    effect, mine = cause.get("kind") == "effect", cause.get("controller") == seat
    table = {"effect": effect, "opponent_effect": effect and not mine, "your_effect": effect and mine,
             "character_effect": by_character(cause), "opponent_character_effect": by_character(cause) and not mine,
             "opponent_effect_or_ko": (effect and not mine) or e.get("reason") == "ko"}
    return table[EVENT_BY[by]]


def queue_triggers(state: dict, e: dict) -> None:
    """Queue every auto effect whose timing this event fulfils (source in its zone, conditions now, CR 8-3-2-3)."""
    wanted = {t for t, (types, _) in TIMINGS.items() if e["type"] in types}
    if not wanted:
        return
    for seat in tp_first(state):
        p = player(state, seat)
        for zone in FIELD_ZONES + AWAY_ZONES:
            for obj in p[zone]:
                if zone in AWAY_ZONES and obj["num"] not in AUTO_AWAY:
                    continue
                for ab in abilities(obj["num"], "auto"):
                    hit = {ab["timing"], ab.get("timing_also")} & wanted
                    if hit and zone_ok(ab, zone) and auto_fires(state, ab, seat, zone, obj, e, hit):
                        moving = e["type"] == "ko" and e.get("iid") == obj["iid"]  # [On K.O.] resolves in trash
                        state["queue"][str(seat)].append(
                            {"qid": next_qid(state), "batch": state["batch"], "seat": seat,
                             "src": [obj["iid"], obj["oid"] + moving], "ab": ab["id"], "event": dict(e),
                             "timings": fired_timings(state, ab, seat, obj, e, hit)})


def fired_timings(state: dict, ab: dict, seat: int, obj: dict, e: dict, hit: set) -> list[str]:
    """The ability's timings this event fulfils (an [On Play]/[When Attacking] ability fires as one of them)."""
    return sorted(t for t in hit if TIMINGS[t][1](state, ab, seat, obj, e))


def auto_fires(state: dict, ab: dict, seat: int, zone: str, obj: dict, e: dict, hit: set) -> bool:
    """Timing matcher, event filter, [Once Per Turn], negation and conditions for one auto ability."""
    if e["type"] == "zone_move" and e["iid"] == obj["iid"] and e["to"] in SECRET_ZONES:
        return False  # a card moved into a secret area activates nothing of its own (CR 8-4-5)
    fired = fired_timings(state, ab, seat, obj, e, hit)
    if not fired or not event_ok(state, ab, seat, obj, e):
        return False
    if ab.get("once_per_turn") and obj["opt"].get(ab["id"]) == state["turn"]:
        return False
    return not negated(state, seat, zone, obj, timings=tuple(fired)) and conds_ok(
        state, ctx_of(seat, obj, e), ab.get("conditions", []))


def emit(state: dict, ev: list[dict], e: dict) -> None:
    """Record an event for apply's caller, queue the auto effects it fulfils, tell the 'event' hooks (a turn log)."""
    ev.append(e)
    if state["phase"] not in NO_TRIGGER_PHASES:
        queue_triggers(state, e)
        hook(state, ev, "event", 0, e)


def queue_seat(state: dict) -> int:
    """Whose queued effect resolves next: the older batch first, ties to the turn player (CR 8-6-1, 8-6-1-1)."""
    oldest = {s: min(e["batch"] for e in state["queue"][str(s)]) for s in (1, 2) if state["queue"][str(s)]}
    return min(oldest, key=lambda s: (oldest[s], s != state["active"]))


def same_effect(a: dict, b: dict) -> bool:
    """Queued effects that are identical resolve in queue order without asking."""
    return a["ab"] == b["ab"] and a.get("steps") == b.get("steps")


def start_next(state: dict, ev: list[dict]) -> None:
    """Activate the next queued effect, asking its controller to order differing simultaneous ones (CR 6-6-1-1-3)."""
    seat = queue_seat(state)
    entries = state["queue"][str(seat)]
    batch = min(e["batch"] for e in entries)
    group = [e for e in entries if e["batch"] == batch]
    if len(group) > 1 and not group[0].get("ordered") and any(not same_effect(group[0], e) for e in group):
        state["choice"] = {"seat": seat, "kind": "order", "purpose": "effects", "ids": [e["qid"] for e in group],
                           "frame": -1, "key": "order"}
        return
    entries.remove(group[0])
    activate_entry(state, ev, group[0])


def activate_entry(state: dict, ev: list[dict], entry: dict) -> None:
    """Start a queued effect unless its source moved (CR 8-1-3-1-3), is negated (8-2-1-1) or cannot pay its cost."""
    if entry.get("steps") is not None:
        hit = alive(state, entry["src"])
        src = hit[2] if hit else {"iid": entry["src"][0], "oid": entry["src"][1],
                                  "num": find(state, entry["src"][0])[2]["num"]}
        f = push_frame(state, entry["seat"], src, steps=entry["steps"])
        f.update(vars=entry["vars"], last=entry["last"], gone=hit is None)  # its source left: no 'self' (CR 3-1-6)
        return
    hit = alive(state, entry["src"])
    if hit is None:
        return
    seat, zone, obj = hit
    ab = ABILITY[entry["ab"]]
    if (ab.get("once_per_turn") and obj["opt"].get(ab["id"]) == state["turn"]) or negated(
            state, seat, zone, obj, timings=tuple(entry.get("timings", ()))):
        return
    ctx = ctx_of(seat, obj, entry["event"])
    payable = can_pay(state, ctx, ab.get("cost", []))
    if not payable and not sealed_ask(state, seat, ctx, ab["cost"]):
        return
    f = push_frame(state, seat, obj, ab["id"], event=entry["event"], ask=bool(ab.get("optional") or ab.get("cost")))
    if not payable:
        f["unpayable"] = True  # sealed: the question is still put, with "no" its only answer


def reorder(state: dict, ids: list[int]) -> None:
    """Apply an order answer: the group resolves in the given order."""
    seat = next(s for s in (1, 2) if any(e["qid"] == ids[0] for e in state["queue"][str(s)]))
    entries = state["queue"][str(seat)]
    group = [next(e for e in entries if e["qid"] == q) | {"ordered": True} for q in ids]
    state["queue"][str(seat)] = group + [e for e in entries if e["qid"] not in ids]


@timing("on_play", "play")
def t_on_play(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[On Play]: this card was played."""
    return e["iid"] == obj["iid"]


@timing("played", "play")
def t_played(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """"When you play / your opponent plays a card": event filter only."""
    return True


@timing("when_attacking", "attack")
def t_when_attacking(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[When Attacking]: this card attacked (CR 10-2-5)."""
    return e["attacker"] == obj["iid"]


@timing("on_opponent_attack", "attack")
def t_on_opponent_attack(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[On Your Opponent's Attack] (CR 10-2-16)."""
    return e["seat"] != seat


@timing("attack_declared", "attack")
def t_attack_declared(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """An attack by the event filter's side."""
    return True


@timing("attacks_or_attacked", "attack")
def t_attacks_or_attacked(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """This card attacks or is attacked."""
    return obj["iid"] in (e["attacker"], e["target"])


@timing("on_block", "block")
def t_on_block(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[On Block]: this card's [Blocker] was activated (CR 10-2-15)."""
    return e["iid"] == obj["iid"]


@timing("blocker_activated", "block")
def t_blocker_activated(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A [Blocker] of the filter's side was activated."""
    return True


@timing("blocker_or_event", "block", "event_cast")
def t_blocker_or_event(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A [Blocker] or an Event of the filter's side was activated."""
    return True


@timing("on_ko", "ko")
def t_on_ko(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[On K.O.]: fires on the field, resolves from the trash (CR 10-2-17)."""
    return e["iid"] == obj["iid"]


@timing("ko", "ko")
def t_ko(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """"When ... is K.O.'d": a Character unless the filter names a category; event filter (target, side, by)."""
    return CARDS[e["num"]]["category"] == "character" or "cat" in ab.get("event", {}).get("filter", {})


@timing("battle_ko", "ko")
def t_battle_ko(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """This card K.O.'d a Character in battle."""
    return (e.get("cause") or {}).get("kind") == "battle" and e.get("by") == obj["iid"]


@timing("battles", "battles")
def t_battles(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """"If this card battles ...": at the end of the battle (CR 7-1-5-2); the filter reads the other card."""
    return e["battler"] == obj["iid"]


@timing("end_of_your_turn", "end_phase")
def t_end_of_your_turn(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[End of Your Turn] (CR 6-6-1-1)."""
    return e["part"] == "your" and e["seat"] == seat


@timing("end_of_opponents_turn", "end_phase")
def t_end_of_opponents_turn(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """[End of Your Opponent's Turn], after every [End of Your Turn] (CR 6-6-1-1-2)."""
    return e["part"] == "opponent" and e["seat"] != seat


@timing("start_of_your_turn", "start_of_turn")
def t_start_of_your_turn(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """"At the start of your turn" (CR 6-2-2)."""
    return e["seat"] == seat


@timing("start_of_main", "start_of_main")
def t_start_of_main(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """"At the start of the Main Phase" (CR 6-5-1)."""
    return True


@timing("rested", "rest")
def t_rested(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A card became rested (event filter: target self, by)."""
    return True


@timing("don_returned", "don_return")
def t_don_returned(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """DON!! returned to a DON!! deck (event filter side, by, n)."""
    return True


@timing("event_activated", "event_cast")
def t_event_activated(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """An Event was activated (card activation, CR 8-5-2)."""
    return True


@timing("trigger_activated", "trigger_used")
def t_trigger_activated(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A [Trigger] was activated."""
    return True


@timing("life_removed", "life_lost")
def t_life_removed(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A Life card left a Life area."""
    return True


@timing("life_to_hand", "life_lost")
def t_life_to_hand(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A Life card was added to a hand."""
    return e.get("to") == "hand"


@timing("attack_damages_life", "damage")
def t_attack_damages_life(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """This card's attack dealt damage."""
    return e.get("attacker") == obj["iid"] and (e.get("cause") or {}).get("kind") == "battle"


@timing("hand_trashed", "zone_move")
def t_hand_trashed(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A card was trashed from a hand."""
    return e["from"] == "hand" and e["to"] == "trash"


@timing("removed", "zone_move")
def t_removed(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A card left the Character or Stage area (CR 4-11); a rule's trash is no removal (Buggy Leader Q&A)."""
    return e["from"] in ("characters", "stage") and e["to"] not in FIELD_ZONES and e.get("cause") != RULE


@timing("drawn_outside_draw", "zone_move")
def t_drawn_outside_draw(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A card was drawn by an effect, not in the Draw Phase."""
    return e["to"] == "hand" and e["reason"] == "draw_effect"


@timing("returned_to_hand", "zone_move")
def t_returned_to_hand(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A Character or Stage was returned to its owner's hand."""
    return e["from"] in ("characters", "stage") and e["to"] == "hand"


@timing("deck_reduced_to", "zone_move")
def t_deck_reduced_to(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A deck left with the event filter's n cards (default 0) by this move."""
    return e["from"] == "deck" and len(player(state, e["seat"])["deck"]) == ab.get("event", {}).get("n", 0)


@timing("life_count_reached", "life_lost")
def t_life_count_reached(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A Life area left with the event filter's n cards (default 0)."""
    return e["life"] == ab.get("event", {}).get("n", 0)


@timing("damage_taken", "damage")
def t_damage_taken(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """You took damage (CR 4-6)."""
    return e["seat"] == seat


@timing("deals_damage", "damage")
def t_deals_damage(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """You dealt damage to your opponent (battle or effect)."""
    return e["seat"] != seat and (e.get("cause") or {}).get("controller") == seat


@timing("leader_attacks", "attack")
def t_leader_attacks(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """Your Leader attacked."""
    return e["attacker"] == player(state, seat)["leader"][0]["iid"]


@timing("given_don", "don_attach")
def t_given_don(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """A Leader or Character was given a DON!! (the event filter names which)."""
    return True


@timing("battle_end", "battle_end")
def t_battle_end(state: dict, ab: dict, seat: int, obj: dict, e: dict) -> bool:
    """At the end of a battle this card battled in (CR 7-1-5-2)."""
    return obj["iid"] in (e["attacker"], e["target"])


###############
# Primitives: the only state mutators (rules_gap 5.3)
###############


def hook(state: dict, ev: list[dict], point: str, seat: int, info_: dict) -> None:
    """Run the rule hooks registered for a point (custom rules, effects.md 2.7)."""
    for fn in HOOKS.get(point, []):
        fn(state, ev, seat, info_)


def replaced(state: dict, ev: list[dict], process: str, obj: dict, cause: dict | None) -> bool:
    """True when a registered (extension) replacement took over the process synchronously (rules_gap 5.7)."""
    return any(fn(state, ev, obj, cause) for fn in REPLACE.get(process, []))


def prevented(state: dict, process: str, hit: Hit, cause: dict | None) -> bool:
    """True when the process cannot happen to hit at all, so nothing can replace it (CR 1-3-3)."""
    _seat, zone, obj = hit
    if zone not in PROCESS_ZONES[process]:
        return True
    if process == "remove" and not (cause and cause["kind"] in ("effect", "battle")):
        return True
    if process == "rest" and (obj["rested"] or not (cause and cause["kind"] == "effect")):
        return True
    return barred(state, process, hit, cause)


def replacements(state: dict, process: str, hit: tuple, cause: dict | None) -> list[dict]:
    """Replacements that could replace process on hit, CR 8-1-3-4-2 order; impossible ones left out (8-1-3-4-5)."""
    if prevented(state, process, hit, cause):
        return []
    seat, zone, obj = hit
    events, order, out = REPLACES[process], tp_first(state), []
    for s_seat in order:
        p = player(state, s_seat)
        for z in FIELD_ZONES + AWAY_ZONES:
            for src in (o for o in p[z] if o["num"] in (REPL_AWAY if z in AWAY_ZONES else REPL_NUMS)):
                for ab in abilities(src["num"], "replacement"):
                    rep, ctx = ab["replaces"], {**ctx_of(s_seat, src), "last": {"it": [obj["iid"]]}}
                    if (rep["event"] in events and zone_ok(ab, z) and src["opt"].get(ab["id"]) != state["turn"]
                            and not negated(state, s_seat, z, src) and cause_ok(rep, s_seat, cause, process)
                            and covers(state, ctx, rep["target"], seat, zone, obj)
                            and conds_ok(state, ctx, ab.get("conditions", []))
                            and (able := can_pay(state, ctx, ab["steps"])
                                 or bool(ab.get("optional")) and sealed_ask(state, s_seat, ctx, ab["steps"]))):
                        out.append({"key": f"{ab['id']}@{src['iid']}", "seat": s_seat, "src": [src["iid"], src["oid"]],
                                    "ab": ab["id"], "optional": bool(ab.get("optional")), "own": src is obj,
                                    **({} if able is True else {"unusable": True})})
    for r in rows(state, "replacement"):
        rep, ctx = r["replaces"], {**r["ctx"], "last": {"it": [obj["iid"]]}}
        if (rep["event"] in events and cause_ok(rep, r["controller"], cause, process)
                and row_covers(state, {**r, "ctx": ctx, "filter": rep["target"]}, seat, zone, obj, 0)
                and (able := can_pay(state, ctx, r["steps"])
                     or bool(r["optional"]) and sealed_ask(state, r["controller"], ctx, r["steps"]))):
            out.append({"key": f"row{r['id']}", "seat": r["controller"], "src": r["source"], "row": r["id"],
                        "ab": None, "optional": r["optional"], "own": False,
                        **({} if able is True else {"unusable": True})})
    return sorted(out, key=lambda c: (not c["own"], order.index(c["seat"])))


def sealed(state: dict, seat: int) -> bool:
    """True when seat's hidden cards are sealed: they never decide whether seat is asked a question (state["sealed"]
    lists the sealed seats; serve.py seals both seats of a game between two people, and a host can seal one)."""
    return seat in (state.get("sealed") or ())


def could_pay(state: dict, ctx: dict, cost: list[dict]) -> bool:
    """can_pay as far as anyone can tell: every card the other seat cannot see may be one that fits. False means that
    public facts alone rule the cost out (too few cards in the hand, a Life card already face-up)."""
    return can_pay(state, {**ctx, "guess": True}, cost)


def cost_reads_hidden(state: dict, ctx: dict, cost: list[dict]) -> bool:
    """True when whether a cost can be paid depends on the face of a card the other seat cannot see."""
    return any(reads_hidden(state, ctx, s["target"], "hand" if s["op"] in ("play", "discard", "reveal") else "field",
                            s["op"] == "play") for s in cost if isinstance(s.get("target"), dict))


def sealed_ask(state: dict, seat: int, ctx: dict, cost: list[dict]) -> str:
    """'ask' when a sealed seat is still asked about something it cannot carry out (with "no" the only answer): only
    cards the other seat cannot see say that it cannot, so not asking would tell it so. Else ''."""
    return "ask" if sealed(state, seat) and could_pay(state, ctx, cost) else ""


def apply_replacement(state: dict, ev: list[dict], c: dict, process: str, obj: dict,
                      also: Sequence[int] = ()) -> None:
    """Run a replacement instead of the process, as its owner's effect (CR 8-1-3-4-7); 'it' = every card it covers."""
    hit = locate(state, c["src"][0])
    src = hit[2] if hit else player(state, c["seat"])["leader"][0]
    if c["ab"]:
        g = push_frame(state, c["seat"], src, c["ab"])
    else:
        row = next(r for r in state["effects"] if r["id"] == c["row"])
        g = push_frame(state, c["seat"], src, steps=row["steps"])
        g["vars"] = json.loads(json.dumps(row["ctx"].get("vars", {})))
    g["last"]["it"] = [obj["iid"], *also]
    g["replacing"] = True
    emit(state, ev, {"type": "replacement", "seat": c["seat"], "iid": obj["iid"], "process": process,
                     "source": c["src"][0], "ability": c["ab"], "also": list(also)})


def replace_step(state: dict, ev: list[dict], f: dict, process: str, hit: tuple, cause: dict | None,
                 key: str, others: Sequence[tuple] = ()) -> str:
    """Before a process: 'go', 'wait' (an optional replacement asks yes/no) or 'replaced' (its frame was pushed)."""
    # one replacement of a process acting on several cards at once covers each of them it could replace (Nami,
    # Sabo Leader Q&As); others = the process's cards still to come
    for c in replacements(state, process, hit, cause):
        if c["optional"]:
            yes = asked(state, f, f"{key}:{c['key']}", {"seat": c["seat"], "kind": "yes_no", "purpose": "replacement",
                                                        "source": c["src"][0], "ability": c["ab"],
                                                        "target": hit[2]["iid"], "process": process,
                                                        **({"unusable": True} if c.get("unusable") else {})})
            if yes is None:
                return "wait"
            if not yes:
                continue  # declined: the next replacement may apply (CR 8-1-3-4-1, 8-1-3-4-2)
        also = [h[2]["iid"] for h in others
                if any(x["key"] == c["key"] for x in replacements(state, process, h, cause))]
        apply_replacement(state, ev, c, process, hit[2], also)
        return "replaced"
    return "go"


def detach(state: dict, ev: list[dict], seat: int, carrier: dict, don: dict) -> None:
    """A given DON!! returns to its cost area rested (CR 6-2-3, 6-5-5-4) as a new object (CR 3-1-6-1)."""
    carrier["attached_don"] = [d for d in carrier["attached_don"] if d["iid"] != don["iid"]]
    player(state, seat)["cost_area"].append({**don, "oid": don["oid"] + 1, "rested": True})
    emit(state, ev, {"type": "don_detach", "seat": seat, "don": don["iid"], "carrier": carrier["iid"]})


def move(state: dict, ev: list[dict], obj: dict, dst: str, reason: str, top: bool = False, rested: bool = False,
         face_up: bool = False, cause: dict | None = None) -> dict:
    """Move a card or DON!! to its owner's dst as a new object (CR 3-1-6); a deck at 0 is judged at once."""
    seat, src, _ = find(state, obj["iid"])
    assert src != "leader", "a Leader never leaves the Leader area (CR 3-6-3)"
    p = player(state, seat)
    holder = carrier_of(p, obj["iid"])["attached_don"] if src == "attached" else p[src]
    holder.pop(next(i for i, o in enumerate(holder) if o["iid"] == obj["iid"]))
    for don in list(obj.get("attached_don", [])):
        detach(state, ev, seat, obj, don)
    new = {**obj, "oid": obj["oid"] + 1, "rested": rested}
    if new["num"] != DON:
        new.update(attached_don=[], played=0, opt={}, face_up=face_up)
        new.pop("kept", None)                   # cards an effect remembered belong to the old object
    if top:
        p[dst].insert(0, new)
    else:
        p[dst].append(new)
    emit(state, ev, {"type": "zone_move", "seat": seat, "iid": new["iid"], "num": new["num"], "from": src, "to": dst,
                     "reason": reason, "cause": cause})
    if src == "life" != dst:                    # Life lost however it moved; Life to Life loses none (Viola Q&A)
        emit(state, ev, {"type": "life_lost", "seat": seat, "iid": new["iid"], "life": len(p["life"]), "to": dst})
    if src == "deck":
        rule_check(state, ev)
    return new


def draw(state: dict, ev: list[dict], seat: int, n: int = 1, reason: str = "draw", cause: dict | None = None) -> int:
    """Draw up to n cards one at a time (CR 4-5-3, 3-2-3); returns how many were drawn."""
    drawn = 0
    while drawn < n and player(state, seat)["deck"] and state["phase"] != "game_over":
        move(state, ev, player(state, seat)["deck"][0], "hand", reason, cause=cause)
        drawn += 1
    return drawn


def rest(state: dict, ev: list[dict], obj: dict, cause: dict | None = None) -> bool:
    """Rest an active card or cost-area DON!!; effects may be prevented (CR 1-3-2-1, 1-3-3)."""
    seat, zone, _ = find(state, obj["iid"])
    if obj["rested"] or (cause and cause["kind"] == "effect" and restricted(state, seat, zone, obj, "rest", cause)):
        return False
    obj["rested"] = True
    emit(state, ev, {"type": "rest", "seat": seat, "iid": obj["iid"], "cause": cause})
    return True


def set_active(state: dict, ev: list[dict], obj: dict, cause: dict | None = None) -> bool:
    """Set a rested card or cost-area DON!! active unless something says it does not become active."""
    seat, zone, _ = find(state, obj["iid"])
    if not obj["rested"] or restricted(state, seat, zone, obj, "become_active", cause):
        return False
    obj["rested"] = False
    emit(state, ev, {"type": "activate", "seat": seat, "iid": obj["iid"], "cause": cause})
    return True


def give_don(state: dict, ev: list[dict], don: dict, carrier: dict) -> None:
    """Give a cost-area (or already given) DON!! to a Leader or Character (CR 6-5-5-1)."""
    seat, zone, _ = find(state, don["iid"])
    p = player(state, seat)
    holder = carrier_of(p, don["iid"])["attached_don"] if zone == "attached" else p["cost_area"]
    holder.pop(next(i for i, d in enumerate(holder) if d["iid"] == don["iid"]))
    carrier["attached_don"].append({**don, "oid": don["oid"] + 1})
    emit(state, ev, {"type": "don_attach", "seat": seat, "don": don["iid"], "target": carrier["iid"],
                     "iid": carrier["iid"]})


def add_don(state: dict, ev: list[dict], seat: int, n: int, rested: bool, reason: str = "don_add") -> int:
    """Place up to n DON!! from the DON!! deck in the cost area (CR 6-4-2, 6-4-3); returns how many."""
    placed = 0
    while placed < n and player(state, seat)["don_deck"]:
        move(state, ev, player(state, seat)["don_deck"][0], "cost_area", reason, rested=rested)
        placed += 1
    return placed


def return_dons(state: dict, ev: list[dict], seat: int, dons: list[dict], cause: dict | None) -> None:
    """DON!! -X / return DON!!: field DON!! back to the DON!! deck (CR 8-3-1-6, 10-2-10)."""
    for don in dons:
        move(state, ev, don, "don_deck", "don_return", cause=cause)
    if dons:
        emit(state, ev, {"type": "don_return", "seat": seat, "dons": [d["iid"] for d in dons], "count": len(dons),
                         "cause": cause})


def ko(state: dict, ev: list[dict], obj: dict, cause: dict) -> bool:
    """K.O. a Character (or a Stage a card names, CR 1-3-1) to its owner's trash (CR 10-2-1); prevention first."""
    seat, zone, _ = find(state, obj["iid"])
    if zone not in KO_ZONES or barred(state, "ko", (seat, zone, obj), cause) or replaced(state, ev, "ko", obj, cause):
        return False
    emit(state, ev, {"type": "ko", "seat": seat, "iid": obj["iid"], "oid": obj["oid"], "num": obj["num"],
                     "by": cause.get("source", 0), "cause": cause})
    move(state, ev, obj, "trash", "ko", cause=cause)
    return True


def remove(state: dict, ev: list[dict], obj: dict, dst: str, reason: str, cause: dict | None, top: bool = False,
           face_up: bool = False) -> dict | None:
    """Move a card off its area by an effect (trash, bounce, deck, Life): 'cannot be removed' and replacements apply."""
    seat, zone, _ = find(state, obj["iid"])
    if zone == "leader":
        return None
    if zone in FIELD_ZONES and cause and cause["kind"] == "effect" and (
            restricted(state, seat, zone, obj, "remove", cause) or replaced(state, ev, "remove", obj, cause)):
        return None
    return move(state, ev, obj, dst, reason, top=top, face_up=face_up, cause=cause)


def take_life(state: dict, ev: list[dict], seat: int, obj: dict, dst: str, reason: str) -> dict:
    """A Life card leaves the Life area (move emits the life_lost event)."""
    return move(state, ev, obj, dst, reason)


def play_card(state: dict, ev: list[dict], f: dict, obj: dict, rested: bool, by_effect: bool, key: str) -> str:
    """Play a Character or Stage: the fifth-Character trash (CR 3-7-6-1), Stage replacement, [On Play] queued."""
    seat, src, _ = find(state, obj["iid"])
    p = player(state, seat)
    kind = category(obj)
    if kind == "character" and len(p["characters"]) >= MAX_CHARACTERS:
        if key not in f["answers"] and sealed(state, seat) and src in SECRET_ZONES:
            # sealed: the card being played is shown before the question, as a card is declared before it is played;
            # the other seat then knows what is entering while its owner chooses which Character to trash
            ev.append({"type": "reveal", "seat": seat, "iids": [obj["iid"]]})
        picked = asked(state, f, key, {"seat": seat, "kind": "choose", "purpose": "trash_for_sixth",
                                       "source": obj["iid"], "ability": f["ab"], "min": 1, "max": 1,
                                       "options": [c["iid"] for c in p["characters"]], "zone": "characters"})
        if picked is None:
            return "wait"
        move(state, ev, find(state, picked[0])[2], "trash", "rule_trash", cause=RULE)
    if kind == "stage" and p["stage"]:
        move(state, ev, p["stage"][0], "trash", "replaced", cause=RULE)
    info_ = {"obj": obj, "rested": rested, "by_effect": by_effect}
    hook(state, ev, "play", seat, info_)
    new = move(state, ev, obj, "stage" if kind == "stage" else "characters", "play", rested=info_["rested"])
    new["played"] = state["turn"]
    emit(state, ev, {"type": "play", "seat": seat, "iid": new["iid"], "num": new["num"], "from": src,
                     "by_effect": by_effect, "cause": cause_of(f) if by_effect else None})
    return "next"


###############
# Rule processing (rules_gap 5.8, CR 9)
###############


def end_game(state: dict, ev: list[dict], winner: int, reason: str) -> None:
    """End the game: winner 0 is a draw (CR 9-2-1)."""
    state.update(winner=winner, draw=winner == 0, reason=reason, phase="game_over", battle=None, choice=None,
                 frames=[], queue={"1": [], "2": []})
    ev.append({"type": "game_over", "winner": winner, "loser": other(winner) if winner else 0, "reason": reason,
               "draw": winner == 0})


def lose(state: dict, ev: list[dict], seat: int, reason: str) -> None:
    """seat loses at once (concession, an effect, CR 1-2-3, 1-2-5)."""
    end_game(state, ev, other(seat), reason)


def rule_check(state: dict, ev: list[dict]) -> None:
    """Defeat judgment: 0 cards in deck (unless the seat's rules say otherwise), damage at 0 Life; both = draw."""
    if state["phase"] in NO_TRIGGER_PHASES:
        return
    lost, won = dict(state["lost"]), []
    for p in state["players"]:
        seat = str(p["seat"])
        mode = state["rules"][seat]["deck_out"]
        if p["deck"]:
            continue
        if mode == "lose":
            lost.setdefault(seat, "deck_out")
        elif mode == "win":
            won.append(p["seat"])
        else:
            state["deck_out_end"].setdefault(seat, state["turn"])
    if won:
        end_game(state, ev, won[0] if len(won) == 1 else 0, "deck_out_win")
    elif len(lost) == 2:
        end_game(state, ev, 0, "draw")
    elif lost:
        seat, reason = next(iter(lost.items()))
        end_game(state, ev, other(int(seat)), reason)


###############
# Effect frames, costs and decisions (rules_gap 5.5, 5.9; effects.md 4.2)
###############


def push_frame(state: dict, seat: int, src: dict, ab_id: str | None = None, steps: list | None = None,
               cost: list | None = None, event: dict | None = None, ask: bool = False) -> dict:
    """Start an effect: a record's ability (ab_id) or an engine-internal step list, run by run_frames."""
    f = {"src": [src["iid"], src["oid"]], "num": src["num"], "ab": ab_id, "controller": seat, "phase": "start",
         "inline": None if steps is None else {"cost": cost or [], "steps": steps}, "stack": [], "vars": {},
         "last": {"it": [], "revealed": [], "paid": []}, "looked": [], "answers": {}, "did": None, "acted": 0,
         "event": event, "ask": ask, "failed": False}
    state["frames"].append(f)
    return f


def root(f: dict, cur: dict) -> dict:
    """The record a cursor walks: the cursor's or the frame's ability, or the frame's inline steps."""
    ab = cur.get("ab") or f["ab"]
    return ABILITY[ab] if ab else f["inline"]


def steps_at(f: dict, cur: dict) -> list[dict]:
    """The step list a cursor points into."""
    node: object = root(f, cur)
    for key in cur["at"]:
        node = node[key]  # pyright: ignore[reportIndexIssue]
    assert isinstance(node, list)
    return node


def child(f: dict, steps_path: list, ab: str | None = None) -> None:
    """Advance the current cursor and run a nested step list next (if, may, mode, activate_self)."""
    cur = f["stack"][-1]
    cur["i"] += 1
    f["stack"].append({"ab": ab if ab else cur.get("ab"), "at": steps_path, "i": 0})


def here(f: dict) -> list:
    """Path of the step the current cursor points at."""
    cur = f["stack"][-1]
    return cur["at"] + [cur["i"]]


def end_frame(state: dict, ev: list[dict], f: dict) -> None:
    """Finish a frame; a [Trigger] card still in no area goes to the trash (CR 10-1-5-3)."""
    state["frames"] = [g for g in state["frames"] if g is not f]
    hit = locate(state, f["src"][0])
    if hit and hit[1] == "resolving":
        move(state, ev, hit[2], "trash", "trigger")
    if f["ab"]:
        ev.append({"type": "effect", "iid": f["src"][0], "num": f["num"], "ability": f["ab"], "what": "end",
                   "target": None})


def next_part(state: dict, ev: list[dict], f: dict) -> None:
    """Frame phases: optional yes/no, [Once Per Turn] spent, cost steps, then the effect steps (CR 8-4-1)."""
    rec = root(f, {})
    if f["phase"] == "start":
        if f["ask"]:
            purpose = "optional_cost" if rec.get("cost") else "optional_effect"
            yes = asked(state, f, "use", {"seat": f["controller"], "kind": "yes_no", "purpose": purpose,
                                          "source": f["src"][0], "ability": f["ab"],
                                          **({"unusable": True} if f.get("unpayable") else {}),
                                          **({"extra": True} if f.get("extra") else {})})
            if yes is None:
                return
            if not yes:
                end_frame(state, ev, f)
                return
            f["did"] = True
        f["answers"] = {}
        hit = locate(state, f["src"][0])
        if f["ab"] and rec.get("once_per_turn") and hit:
            hit[2]["opt"][f["ab"]] = state["turn"]  # spent at activation (CR 10-2-13-5)
        if f["ab"]:
            ev.append({"type": "effect", "iid": f["src"][0], "num": f["num"], "ability": f["ab"], "what": "start",
                       "target": None})
        if f["ab"] and hit and hit[1] == "hand":    # an effect of a card in hand reveals it (CR 8-4-1-2)
            emit(state, ev, {"type": "reveal", "seat": hit[0], "iids": [hit[2]["iid"]]})
        f["phase"] = "cost"
        if rec.get("cost"):
            f["stack"] = [{"at": ["cost"], "i": 0}]
        return
    # a cost paid short resolves nothing (CR 8-3-1-3-1)
    if f["phase"] == "cost" and not f["failed"] and not f.get("short"):
        f["phase"] = "steps"
        f["stack"] = [{"at": ["steps"], "i": 0}]
        return
    end_frame(state, ev, f)


def run_frames(state: dict, ev: list[dict]) -> None:
    """Run the top frame step by step until a decision, the end of the game or no frame is left."""
    while state["frames"] and not state["choice"] and state["phase"] != "game_over":
        f = state["frames"][-1]
        if not f["stack"]:
            next_part(state, ev, f)
            continue
        cur = f["stack"][-1]
        steps = steps_at(f, cur)
        if cur["i"] >= len(steps):
            f["stack"].pop()
            continue
        if cur["i"] == 0 and "bind" in cur:  # a for_each pass: its card bound to 'as' and 'it'
            f["vars"].update(cur["bind"]["vars"])
            f["last"] = {**f["last"], "it": cur["bind"]["it"]}
        state["batch"] += 1
        step = steps[cur["i"]]
        result = OPS[step["op"]](state, ev, f, step)
        if result == "next":
            cur["i"] += 1
        if result in ("next", "child"):
            f["answers"] = {}
        elif result == "stop":
            f["failed"] = f["failed"] or f["phase"] == "cost"
            f["stack"] = []


def asked(state: dict, f: dict, key: str, choice: dict) -> object:
    """The stored answer to key, or None after opening the decision; the step re-runs once it is answered."""
    if key in f["answers"]:
        return f["answers"][key]
    state["choice"] = {**choice, "frame": len(state["frames"]) - 1, "key": key}
    return None


def pick(state: dict, f: dict, sel: dict, key: str, default: str = "field", purpose: str = "target",
         chooser: int = 0, fit: Callable | None = None, masked: bool = False) -> list[int] | None:
    """iids a step acts on: refs and unquantified selectors at once, a quantity as a choose decision (CR 8-4-4).
    masked: fit reads the face of a card (its category, a rule on it), not only where it is."""
    if key in f["answers"]:
        return f["answers"][key]
    asker = chooser or f["controller"]
    if "all_of" in sel:
        out = []
        whole = masked or any(k not in UNCONDITIONED and k != "all_of" for k in sel)
        for k, part in enumerate(sel["all_of"]):
            # each part inherits the whole's zone and side, and the whole's filters bind it
            got = pick(state, f, inherit(sel, part), f"{key}.{k}", default, purpose, chooser,
                       lambda h, taken=tuple(out): h[2]["iid"] not in taken and (not fit or fit(h))
                       and obj_ok(state, f, sel, *h), whole)
            if got is None:
                return None
            out += got
        return out
    found = [h for h in matches(state, f, sel, default) if not fit or fit(h)]
    ids = [h[2]["iid"] for h in found]
    if "ref" not in sel and any(h[1] == "hand" and h[0] != asker and sealed(state, h[0]) for h in found):
        ids = dealt_blind(state, ids)           # picked blind from a sealed hand
    secret = "ref" not in sel and (sel.get("zone") or default) in SECRET_ZONES and any(
        k not in UNCONDITIONED for k in sel)    # only a pick with conditions may come up empty (CR 8-4-4-2)
    span = quantity(sel, len(ids), secret)
    low, high = span if span and "ref" not in sel else (len(ids), len(ids))
    if f.get("replacing") and "n" in sel:
        low = high                              # a replacement is carried out in full or not at all (CR 8-1-3-4-5)
    if f["phase"] == "cost":
        low = high                              # a cost is paid in full (CR 8-3-1-3)
        want = len(ref_ids(state, f, sel["ref"])) if "ref" in sel else sel.get("n", 0)
        # fewer cards than the cost names: paid short (CR 8-3-1-3-1)
        f["short"] = f.get("short") or high < want
    rule = set_rule(state, f, sel)
    forced = (high == 0 or low >= len(ids) or (low == high and fungible(state, ids))) and set_ok(state, rule, ids[:high])
    # sealed: when only cards the other seat cannot see made the pick forced, it is asked all the same. Not a pick that
    # is forced whatever they are: every match, or none at all ("trash until you have 5", with 5 in hand)
    limit = sel.get("up_to", sel.get("up_to_total", sel.get("n", 1)))
    open_forced = (forced and sealed(state, asker) and "ref" not in sel and bool(span or rule) and limit != 0
                   and reads_hidden(state, f, sel, default, masked))
    if forced and not open_forced:
        f["answers"][key] = ids[:high]          # forced: kept so a re-run sees the same set
        if span and "ref" not in sel and ids[:high]:
            state["picked"].append(ids[:high])  # a choice nobody had to make (D7), seen by the scenario runner
        return ids[:high]
    if open_forced:
        low = high = len(ids[:high])
    elif rule and not span:
        low = 0                                 # "K.O. ... with a total cost of 4 or less": any fitting set
    got = asked(state, f, key, {"seat": asker, "kind": "choose", "purpose": purpose,
                                "source": f["src"][0], "ability": f["ab"], "options": ids, "min": low,
                                "max": high, "zone": sel.get("zone") or default, **({"rule": rule} if rule else {}),
                                **({"forced": True} if open_forced else {})})
    return got if isinstance(got, list) else None


def fungible(state: dict, ids: list[int]) -> bool:
    """Every option is a DON!! of one owner in one place and state: which ones cannot matter (D7)."""
    def place(iid: int) -> tuple:
        """Where a DON!! is: owner, area, rested, and the card holding it."""
        seat, zone, obj = find(state, iid)
        holder = carrier_of(player(state, seat), iid)["iid"] if zone == "attached" else 0
        return seat, zone, obj["rested"], holder
    return bool(ids) and all(find(state, i)[2]["num"] == DON for i in ids) and len({place(i) for i in ids}) == 1


def bind(f: dict, step: dict, ids: list[int], moved: bool = True) -> None:
    """Bind a step's cards: it, its 'as' name, paid during costs; moved cards leave the looked set."""
    f["last"] = {**f["last"], "it": list(ids)}
    if step.get("as"):
        f["vars"][step["as"]] = list(ids)
    if f["phase"] == "cost":
        f["last"]["paid"] = f["last"]["paid"] + list(ids)
    f["acted"] += len(ids)
    if moved:
        f["looked"] = [i for i in f["looked"] if i not in ids]


def cause_of(f: dict) -> dict:
    """Cause record of an effect's actions (CR 10-2-1-3: battle vs effect), with the source's card number."""
    trigger = bool(f["ab"]) and ABILITY[f["ab"]]["kind"] == "trigger"  # a [Trigger] is no Character's effect
    return {"kind": "effect", "source": f["src"][0], "controller": f["controller"], "num": f["num"],
            **({"trigger": True} if trigger else {})}


def can_pay(state: dict, ctx: dict, cost: list[dict], spare: int = 0) -> bool:
    """Every cost step payable in full (CR 8-3-1-3); spare = active DON!! already committed elsewhere."""
    return all(PAYABLE[s["op"]](state, ctx, s, spare) if s["op"] in PAYABLE else True for s in cost)


def answer(state: dict, action: dict) -> None:
    """Store a decision's answer in its frame (or reorder the queue); the waiting step re-runs."""
    c = state["choice"]
    state["choice"] = None
    value = {"choose": lambda: action["targets"], "order": lambda: action["ids"],
             "top_bottom": lambda: {"top": action["top"], "bottom": action["bottom"]},
             "answer": lambda: action["yes"], "number": lambda: action["value"], "mode": lambda: action["picks"],
             "trigger": lambda: action["use"]}[action["kind"]]()
    if c["frame"] == -1:
        reorder(state, value)
        return
    state["frames"][c["frame"]]["answers"][c["key"]] = value


ANSWER_KIND = {"choose": "choose", "order": "order", "top_bottom": "top_bottom", "yes_no": "answer",
               "number": "number", "mode": "mode", "trigger": "trigger"}


def valid_answer(state: dict, action: dict) -> bool:
    """True when an action answers the open decision within its bounds (lists are not enumerated)."""
    c = state["choice"]
    kind = c["kind"]
    if action.get("kind") != ANSWER_KIND[kind]:
        return False
    if kind == "choose":
        t = action.get("targets")
        return (isinstance(t, list) and len(set(t)) == len(t) and set(t) <= set(c["options"])
                and c["min"] <= len(t) <= c["max"] and set_ok(state, c.get("rule"), t))
    if kind == "order":
        return sorted(action.get("ids", [])) == sorted(c["ids"])
    if kind == "top_bottom":
        one_end = not (c.get("whole") and action.get("top") and action.get("bottom"))
        return one_end and sorted(action.get("top", []) + action.get("bottom", [])) == sorted(c["ids"])
    if kind == "number":
        return isinstance(action.get("value"), int) and c["min"] <= action["value"] <= c["max"]
    if kind == "mode":
        p = action.get("picks", [])
        return len(set(p)) == len(p) == c["pick"] and set(p) <= set(range(c["count"]))
    if kind in ("trigger", "yes_no") and c.get("unusable"):
        return action.get("yes" if kind == "yes_no" else "use") is False
    return isinstance(action.get("yes" if kind == "yes_no" else "use"), bool)


def choice_actions(state: dict) -> list[dict]:
    """Answers to the open decision, at most CHOICE_CAP of them (apply accepts any valid answer)."""
    c = state["choice"]
    kind = c["kind"]
    if kind == "choose":
        sizes = range(c["max"], c["min"] - 1, -1)
        combos = (list(x) for k in sizes for x in combinations(c["options"], k)
                  if set_ok(state, c.get("rule"), list(x)))
        return [{"kind": "choose", "targets": t} for t in islice(combos, CHOICE_CAP)]
    if kind == "order":
        return [{"kind": "order", "ids": list(p)} for p in islice(permutations(c["ids"]), 24)]
    if kind == "top_bottom":
        ids = c["ids"]
        splits = ([ids, []] if c.get("whole") else (list(x) for k in range(len(ids), -1, -1)
                                                    for x in combinations(ids, k)))
        return [{"kind": "top_bottom", "top": t, "bottom": [i for i in ids if i not in t]}
                for t in islice(splits, CHOICE_CAP)]
    if kind == "number":
        return [{"kind": "number", "value": v} for v in range(c["max"], c["min"] - 1, -1)]
    if kind == "mode":
        return [{"kind": "mode", "picks": list(p)} for p in combinations(range(c["count"]), c["pick"])]
    if kind == "yes_no":
        return [{"kind": "answer", "yes": True}][:not c.get("unusable")] + [{"kind": "answer", "yes": False}]
    return [{"kind": "trigger", "use": True}][:not c.get("unusable")] + [{"kind": "trigger", "use": False}]


@op("_damage")
def run_damage(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Damage (CR 4-6, 7-1-4-1-1): 0 Life loses; each point takes top Life, [Trigger] may suspend, [Banish] trashes."""
    seat, a = step["seat"], f["answers"]
    p = player(state, seat)
    if "_done" not in a:
        a["_done"] = 0
        if not p["life"]:
            state["lost"][str(seat)] = "life"
            rule_check(state, ev)
            return "stop"
    cause = {"kind": "battle" if step.get("battle") else "effect", "source": step.get("source", 0),
             "controller": f["controller"], "num": f["num"]}
    while a["_done"] < step["n"] and p["life"]:
        k, top = a["_done"], p["life"][0]
        if not a.get(f"hit{k}"):
            got = replace_step(state, ev, f, "damage", (seat, "leader", p["leader"][0]), cause, f"dmg{k}")
            if got != "go":
                a["_done"] = k + (got == "replaced")
                return "wait" if got == "wait" else "frame"
            a[f"hit{k}"] = True
            emit(state, ev, {"type": "damage", "seat": seat, "attacker": step.get("source", 0), "cause": cause})
        trig = abilities(top["num"], "trigger")
        usable = trig and not step.get("banish") and (
            not trig[0].get("cost") or can_pay(state, ctx_of(seat, top), trig[0]["cost"]))
        if not step.get("banish"):
            got = replace_step(state, ev, f, "life_to_hand", (seat, "life", top), cause, f"rep{k}")
            if got == "wait":
                return "wait"
            if got == "replaced":  # the Life card goes elsewhere: no [Trigger] (CR 4-6-3-1)
                a["_done"] = k + 1
                return "frame"
        if step.get("banish"):
            take_life(state, ev, seat, top, "trash", "banish")
        # sealed: the owner is asked about every Life card, usable or not; about a face-up one only when cards the other
        # seat cannot see are what make its [Trigger] unusable
        elif usable or (sealed(state, seat) and (not top.get("face_up") or bool(
                trig and could_pay(state, ctx_of(seat, top), trig[0].get("cost", []))))):
            use = asked(state, f, f"trigger{k}", {"seat": seat, "kind": "trigger", "iid": top["iid"],
                                                  "num": top["num"], "source": top["iid"],
                                                  "ability": trig[0]["id"] if usable else None,
                                                  **({} if usable else {"unusable": True})})
            if use is None:
                return "wait"
            if use and usable:
                a["_done"] = k + 1
                card = take_life(state, ev, seat, top, "resolving", "trigger")
                emit(state, ev, {"type": "trigger_used", "seat": seat, "iid": card["iid"], "num": card["num"]})
                push_frame(state, seat, card, trig[0]["id"])
                return "frame"
            take_life(state, ev, seat, top, "hand", "life")
        else:
            take_life(state, ev, seat, top, "hand", "life")
        a["_done"] = k + 1
    return "next"


###############
# Invariants and test helpers
###############


def check_invariants_fast(state: dict) -> None:
    """Card and DON!! conservation, area limits, unique contiguous iids, game-over and choice coherence (no JSON dump)."""
    iids = []
    for p in state["players"]:
        seat = str(p["seat"])
        dons = p["don_deck"] + p["cost_area"] + zone_objects(p, "attached")
        assert len(dons) == state["rules"][seat]["don_deck_size"] and all(d["num"] == DON for d in dons), seat
        assert sum(len(p[z]) for z in CARD_ZONES) == p["cards"], f"card count seat {seat}"
        assert all(c["num"] != DON for z in CARD_ZONES for c in p[z]), f"DON!! in a card zone, seat {seat}"
        assert all(not c["attached_don"] for z in CARD_ZONES if z != "characters" for c in p[z])
        assert len(p["leader"]) == 1 and len(p["characters"]) <= MAX_CHARACTERS and len(p["stage"]) <= 1
        iids += [o["iid"] for z in ZONES for o in p[z]] + [d["iid"] for d in zone_objects(p, "attached")]
    assert sorted(iids) == list(range(1, state["next_iid"])), "iids not unique and contiguous"
    assert (state["phase"] == "game_over") == (bool(state["winner"]) or state["draw"]), "game-over flags"
    assert state["choice"] is None or state["choice"]["frame"] < len(state["frames"]), "choice without its frame"


def check_invariants(state: dict) -> None:
    """Card and DON!! conservation, area limits, unique contiguous iids, JSON round trip (rules_gap 5.2)."""
    check_invariants_fast(state)
    assert json.loads(json.dumps(state)) == state, "state is not JSON round-trippable"


def deck_list(deck_id: str) -> tuple[list[str], str]:
    """decks.json entry -> (card numbers, Leader number)."""
    deck = DECKS[deck_id]
    return [number for number, count in deck["cards"] for _ in range(count)], deck["leader"]


def grab(state: dict, seat: int, num: str, zone: str = "characters") -> dict:
    """Test helper: move a copy of num from the seat's deck, hand, trash or Life straight into zone."""
    p = player(state, seat)
    card = next(c for z in ("deck", "hand", "trash", "life") for c in p[z] if c["num"] == num)
    return move(state, [], card, zone, "test")


def attach(state: dict, seat: int, card: dict, n: int) -> None:
    """Test helper: give n DON!! straight from the DON!! deck."""
    for _ in range(n):
        card["attached_don"].append(player(state, seat)["don_deck"].pop())


###############
# Self-check: data, queries, permanents, rows, rule processing, queue order (no op handlers needed)
###############

if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK_SAVED = overlay(*SELF_CHECK)  # cards as the checks were written against them (D38), restored at the end
    SNAPSHOT = [json.dumps(x, sort_keys=True, default=sorted) for x in (CARDS, SPECS, INDEX, ALIASES, PERM_NUMS,
                                                                         PERM_AWAY, AUTO_AWAY, REPL_NUMS, REPL_AWAY)]
    DRAKE_GONE = overlay({"ST02-014": None}, {"ST02-014": {**CARDS["ST02-014"], "power": 1}})  # out and back: as it was
    assert "ST02-014" not in SPECS and "ST02-014" not in PERM_NUMS and "ST02-014#1" not in ABILITY
    assert info("ST02-014")["power"] == 1
    overlay(*DRAKE_GONE)
    assert "ST02-014" in SPECS and "ST02-014" in PERM_NUMS and "ST02-014#1" in MOD_OPS
    assert SNAPSHOT == [json.dumps(x, sort_keys=True, default=sorted) for x in (CARDS, SPECS, INDEX, ALIASES, PERM_NUMS,
                                                                                PERM_AWAY, AUTO_AWAY, REPL_NUMS, REPL_AWAY)]
    FIX_FROZEN = {"A": {"text_hash": "h", "spec": None, "card": {"power": 1}},  # fixture_changes on made-up cards
                  "B": {"text_hash": "h", "spec": {"v": 1}, "card": {"power": 1}}}
    assert fixture_changes(FIX_FROZEN, {"A": {"power": 1, "new_field": 0}, "B": {"power": 2}},
                           {"A": {"v": 2}, "B": {"v": 2}}, {"A": "new", "B": "h"}) == ({"A": None}, {"B": {"power": 1}}), (
        "a text change brings the frozen record back (even no spec); a compiler change on the same text, or a field the "
        "rows gained, does not")
    (CHECK_DECK_1, CHECK_LEADER_1), (CHECK_DECK_2, CHECK_LEADER_2) = deck_list("ST-01"), deck_list("ST-02")
    CHECK = new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEADER_1, CHECK_LEADER_2, 7)
    CHECK.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    check_invariants(CHECK)
    ZORO = grab(CHECK, 1, "ST01-013")
    attach(CHECK, 1, ZORO, 1)
    ZORO_POWERS = [power(CHECK, ZORO["iid"])]
    CHECK["active"] = 2
    ZORO_POWERS.append(power(CHECK, ZORO["iid"]))
    CHECK["active"] = 1
    assert ZORO_POWERS == [7000, 6000], f"Zoro [DON!! x1] +1000 on both turns: {ZORO_POWERS}"
    SANJI = grab(CHECK, 1, "ST01-004")
    RUSH = ["Rush" in keywords(CHECK, SANJI["iid"])]
    attach(CHECK, 1, SANJI, 2)
    RUSH.append("Rush" in keywords(CHECK, SANJI["iid"]))
    assert RUSH == [False, True], f"Sanji [DON!! x2] gains [Rush]: {RUSH}"
    CHECK["active"] = 2
    UROUGE, HEAT, DRAKE = (grab(CHECK, 2, n) for n in ("ST02-003", "ST02-011", "ST02-014"))
    attach(CHECK, 2, UROUGE, 1)
    attach(CHECK, 2, DRAKE, 1)
    DRAKE["rested"] = True
    AURAS = tuple(power(CHECK, c["iid"]) for c in (UROUGE, DRAKE, HEAT))
    assert AURAS == (7000, 7000, 4000), f"Urouge/Drake/Heat {AURAS}"
    CHECK["active"] = 1
    OLD = dict(ZORO)
    ROW = add_row(CHECK, {"kind": "power", "amount": 2000, "targets": [[ZORO["iid"], ZORO["oid"]]], "source": [1, 0],
                          "controller": 1, "until": until_of(CHECK, "this_turn", 1)})
    assert power(CHECK, ZORO["iid"]) == 9000
    expire(CHECK, "end", 1, "end_phase")
    assert power(CHECK, ZORO["iid"]) == 9000, "a 'during this turn' row outlives the end-phase stage (CR 6-6-1-3)"
    expire(CHECK, "end", 1, "turn")
    assert power(CHECK, ZORO["iid"]) == 7000 and not CHECK["effects"]
    MOVED = move(CHECK, [], ZORO, "hand", "test")
    assert MOVED["oid"] == OLD["oid"] + 1 and not MOVED["attached_don"] and len(player(CHECK, 1)["cost_area"]) == 1
    CHECK["queue"] = {"1": [{"qid": 1, "batch": 5, "ab": "a"}], "2": [{"qid": 2, "batch": 5, "ab": "b"}]}
    assert queue_seat(CHECK) == 1, "simultaneous: the turn player resolves first (CR 8-6-1)"
    CHECK["queue"]["1"] = [{"qid": 3, "batch": 6, "ab": "c"}]
    assert queue_seat(CHECK) == 2, "a newer turn-player effect waits for the pending non-turn one (CR 8-6-1)"
    CHECK["queue"] = {"1": [], "2": []}
    assert leader_rules("OP15-058")["don_deck_size"] == 6 and leader_rules("OP03-040")["deck_out"] == "win"
    assert leader_rules("OP15-022")["deck_out"] == "lose_at_end_of_turn" and leader_rules("ST01-001")["deck_out"] == "lose"
    TO_LIFE = player(CHECK, 1)["deck"][0]
    move(CHECK, [], TO_LIFE, "life", "test", top=True, face_up=True)
    assert len(player(CHECK, 1)["life"]) == 1
    check_invariants(CHECK)                                      # Life above the printed value is no fault
    DECKOUT = json.loads(json.dumps(CHECK))
    DECKOUT_EV = []
    for CARD in list(player(DECKOUT, 2)["deck"]):
        move(DECKOUT, DECKOUT_EV, CARD, "trash", "test")
    assert DECKOUT["winner"] == 1 and DECKOUT["reason"] == "deck_out" and len(player(DECKOUT, 2)["deck"]) == 0
    assert DECKOUT_EV[-1]["type"] == "game_over", "0 cards in deck loses at once (CR 9-2-1-2)"
    DRAWN = {**json.loads(json.dumps(CHECK)), "phase": "setup"}  # setup: no rule processing yet
    for CARD in list(player(DRAWN, 2)["deck"]):
        move(DRAWN, [], CARD, "trash", "test")
    DRAWN.update(phase="main", lost={"1": "life"})
    rule_check(DRAWN, [])
    assert DRAWN["draw"] and DRAWN["winner"] == 0 and DRAWN["phase"] == "game_over", "both defeated: a draw (9-2-1)"
    check_invariants(DRAWN)
    overlay(*CHECK_SAVED)
    assert SPEC_FILES[0].name == "compiled_specs.json"
    assert not {s["number"] for s in STALE_SPECS if s["won_by"]} - set(SPECS), "a fresh record wins over a stale one"
    assert not {s["number"] for s in STALE_SPECS if not s["won_by"]} & set(SPECS), "a card with only stale records plays"
    print(f"engine2.core: self-check passed; {len(CARDS)} cards, {len(SPECS)} specs, {len(ABILITY)} abilities, "
          f"{len(TIMINGS)} timings, {len(CONDITIONS)} conditions, {len(FILTERS)} filters; stale records held back "
          f"{len(STALE_SPECS)}; self-checks ran on {len(SELF_CHECK[0])} frozen records and {len(SELF_CHECK[1])} frozen "
          f"rows of {len(FROZEN)} frozen cards")
