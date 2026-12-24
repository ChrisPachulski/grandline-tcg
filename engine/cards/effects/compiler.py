"""The template compiler (pure, importing it writes nothing): card text -> abilities -> header, cost, sentences ->
clauses matched against templates whose output is a schema.json v1 step, and build_census, the census of a card list
(counts, coverage, residue classes, irregulars, unknown header tags, "Then," folds). census.py runs it on the corpus
and writes census.json and compiled_specs.json; property_tests.py reads its templates. The self-check compiles the
frozen text of compiler_fixtures.json, which no corpus update changes (phase 18 rule 2).
"""

import collections
import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path

############### paths and constants

HERE = Path(__file__).resolve().parent
ONEPIECE = HERE.parent.parent
CORPUS = ONEPIECE / "data" / "corpus" / "cards.json"
FIXTURE_FILE = HERE / "compiler_fixtures.json"  # frozen card text for the self-check

KEYWORDS = ("Rush: Character", "Rush", "Blocker", "Double Attack", "Banish", "Unblockable")
TIMING_TAGS = {"On Play": "on_play", "When Attacking": "when_attacking", "On K.O.": "on_ko", "On Block": "on_block",
               "End of Your Turn": "end_of_your_turn", "End of Your Opponent's Turn": "end_of_opponents_turn",
               "On Your Opponent's Attack": "on_opponent_attack"}
KIND_TAGS = {"Activate: Main": "activate", "Main": "main", "Counter": "counter", "Trigger": "trigger"}
COLORS = ("red", "green", "blue", "purple", "black", "yellow")
REMINDER = re.compile(r"\s*\((?:After your|You may return|This card|You may rest|When this card)[^()]*\)")
CIRCLED = {**{chr(0x2460 + n): n + 1 for n in range(20)}, **{chr(0x2780 + n): n + 1 for n in range(10)}}
TOP_N = (5, 10, 15, 20, 25, 30, 40, 50, 60)

############### text normalisation


def normalise(text: str | None) -> str:
    """Site text -> one spelling: ASCII minus and quotes, <> attributes, circled DON!! costs spelled out."""
    text = (text or "").replace("−", "-").replace("＜", "<").replace("＞", ">")
    text = text.replace("’", "'").replace("“", '"').replace("”", '"').replace(" ", " ")
    text = text.replace("\u2013", "-").replace("\uff0d", "-")
    text = REMINDER.sub("", text)
    text = re.sub(r"\.(?=\[(?:On |When |Activate|Main|Counter|Your Turn|Opponent|Once|DON!! x|End of))", ".\n", text)
    for ch, n in CIRCLED.items():
        text = text.replace(ch, f"You may rest {n} of your DON!! cards:")
    text = re.sub(r"(You may rest \d+ of your DON!! cards:)\s*:", r"\1", text)
    text = re.sub(r"(You may rest \d+ of your DON!! cards):\s+You may ", r"\1 and ", text)
    text = re.sub(r"(?m)^- ", "• ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def with_text(cards: list[dict]) -> list[dict]:
    """Card rows with normalised effect/trigger text added as effect_n / trigger_n."""
    return [card | {"effect_n": normalise(card["effect"]), "trigger_n": normalise(card["trigger"])} for card in cards]


def load_cards(path: Path = CORPUS) -> list[dict]:
    """Corpus cards (data/corpus/cards.json by default) with their normalised text."""
    return with_text(json.loads(path.read_text(encoding="utf-8")))


def text_hash(card: dict) -> str:
    """Short hash of the normalised text: a spec is stale when the printed text changes (errata)."""
    return hashlib.sha1((card["effect_n"] + "\n" + card["trigger_n"]).encode()).hexdigest()[:12]


############### numbers, selectors and durations

NAME = r"\[[^\]]+\]"
TYPE = r"\{[^}]+\}"
CMP_WORD = {"or less": "<=", "or more": ">=", "": "=="}


def cmp_of(word: str | None) -> str:
    """'or less' -> '<='."""
    return CMP_WORD[(word or "").strip()]


def split_names(text: str) -> list[str]:
    """'[A] or [B]' -> ['A', 'B']."""
    return re.findall(r"\[([^\]]+)\]", text)


def split_types(text: str) -> list[str]:
    """'{A} or {B}' -> ['A', 'B']."""
    return re.findall(r"\{([^}]+)\}", text)


COUNT_EXPR = [
    (r"the number of your opponent's Life cards", {"count": {"side": "opponent", "zone": "life"}}),
    (r"the number of your Life cards", {"count": {"side": "you", "zone": "life"}}),
    (r"the number of DON!! cards on your field", {"count": {"side": "you", "zone": "don_field"}}),
    (r"the number of DON!! cards on your opponent's field", {"count": {"side": "opponent", "zone": "don_field"}}),
    (r"the number of cards in your hand", {"count": {"side": "you", "zone": "hand"}}),
    (r"the number of cards in your opponent's hand", {"count": {"side": "opponent", "zone": "hand"}}),
    (r"the number of DON!! cards given to it", {"count": {"zone": "don_given", "of": "it"}}),
]


def parse_amount(text: str) -> int | dict | None:
    """'3' -> 3; 'the number of your opponent's Life cards' -> a count expression."""
    if re.fullmatch(r"\d+", text):
        return int(text)
    for pattern, expr in COUNT_EXPR:
        if re.fullmatch(pattern, text):
            return expr
    return None


FILTERS = [
    (r"(?:with )?a cost of (\d+) or (less|more)", lambda m: {"cost": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"(?:with )?a cost of (\d+) to (\d+)", lambda m: {"cost": ["between", int(m[1]), int(m[2])]}),
    (r"(?:with )?a cost of (\d+)", lambda m: {"cost": ["==", int(m[1])]}),
    (r"with a cost equal to or less than (.+)", lambda m: {"cost": ["<=", parse_amount(m[1])]}),
    (r"with a cost equal to (.+)", lambda m: {"cost": ["==", parse_amount(m[1])]}),
    (r"(?:with )?a base cost of (\d+) or (less|more)", lambda m: {"base_cost": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"(?:with )?a base cost of (\d+)", lambda m: {"base_cost": ["==", int(m[1])]}),
    (r"(?:with )?(\d+) base power or (less|more)", lambda m: {"base_power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"(?:with )?a base power of (\d+) or (less|more)",
     lambda m: {"base_power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"(?:with )?(\d+) base power", lambda m: {"base_power": ["==", int(m[1])]}),
    (r"(?:with |that has )?(\d+) power or (less|more)", lambda m: {"power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"with (\d+) power", lambda m: {"power": ["==", int(m[1])]}),
    (r"(?:with )?the ((?:\{[^}]+\}(?: or )?)+) type", lambda m: {"types": split_types(m[1])}),
    (r"(?:from|in) (?P<w>your|your opponent's|their) (?P<z>trash|hand|deck|Life area|Life cards)",
     lambda m: {"zone": {"Life area": "life", "Life cards": "life"}.get(m["z"], m["z"])}
     | ({"side": "opponent"} if m["w"] != "your" else {})),
    (r"on your field", lambda m: {"zone": "field", "side": "you"}),
    (r"(?:that is |that are )?given to (?:your Leader or Characters|your Characters)", lambda m: {"given": True}),
    (r"with a \[Trigger\]", lambda m: {"has_trigger": True}),
    (r"without a \[Trigger\]", lambda m: {"has_trigger": False}),
    (r"without a Counter", lambda m: {"has_counter": False}),
    (r"with a Counter", lambda m: {"has_counter": True}),
    (r"with a (\d+) Counter", lambda m: {"counter": ["==", int(m[1])]}),
    (r"with \[(Blocker|Rush|Double Attack|Banish)\]", lambda m: {"keyword": m[1]}),
    (r"(?:with )?a type including \"([^\"]+)\"", lambda m: {"type_contains": [m[1]]}),
    (r"other than this (?:Character|card|Leader)", lambda m: {"other_than_self": True}),
    (r"other than ((?:\[[^\]]+\](?: or )?)+)", lambda m: {"not_names": split_names(m[1])}),
    (r"(?:that has|with) (\d+) or more DON!! cards given", lambda m: {"don_given": [">=", int(m[1])]}),
    (r"(?:with |and )?no base effect", lambda m: {"vanilla": True}),
    (r"(?:that has |with )(\d+) or (more|less) power", lambda m: {"power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"with an? DON!! cards? given", lambda m: {"don_given": [">=", 1]}),
    (r"(?:with )?a power of (\d+) or (less|more)", lambda m: {"power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"(?:with )?(\d+) to (\d+) power", lambda m: {"power": ["between", int(m[1]), int(m[2])]}),
    (r"other than your ((?:\[[^\]]+\](?: or )?)+)", lambda m: {"not_names": split_names(m[1])}),
]
FILTER_RES = [(re.compile(p), f) for p, f in FILTERS]

NOUNS = [
    (r"Leader or Character cards?", ["leader", "character"]),
    (r"Leader and Character cards?", ["leader", "character"]),
    (r"Leaders and Characters", ["leader", "character"]),
    (r"Leader or Stage cards?", ["leader", "stage"]),
    (r"Character or Event cards?", ["character", "event"]),
    (r"Event or Stage cards?", ["event", "stage"]),
    (r"Characters? or Events?", ["character", "event"]),
    (r"Leaders? or Characters?", ["leader", "character"]),
    (r"Character or Stage cards?", ["character", "stage"]),     # before the shorter noun: "or Stage card with ..."
    (r"Characters? or Stages?", ["character", "stage"]),
    (r"Character cards?", ["character"]),
    (r"Characters?", ["character"]),
    (r"Leaders?", ["leader"]),
    (r"Stage cards?", ["stage"]),
    (r"Stages?", ["stage"]),
    (r"Event cards?", ["event"]),
    (r"Events?", ["event"]),
    (r"DON!! cards?", ["don"]),
    (r"cards?", []),
]
QUANTITY = ("up_to", "n", "all", "up_to_total", "any_number")
NOUN_RE = "|".join(f"(?:{p})" for p, _ in NOUNS)

REFS = {"it": "it", "them": "it", "that card": "it", "that Character": "it", "the chosen card": "it",
        "the chosen Character": "it", "the revealed card": "revealed", "that Leader": "it", "those cards": "it",
        "the rest": "rest", "the remaining cards": "rest", "these cards": "it", "the card": "it",
        "this card": "self", "this Character": "self", "this Leader": "self", "this Stage": "self",
        "this Event": "self", "your Leader": "your_leader", "your opponent's Leader": "opp_leader",
        "this Character and your Leader": "self_and_leader", "your opponent's Leader and all of their Characters":
        "opp_all", "your Leader and all of your Characters": "you_all", "the selected Character": "it",
        "the selected card": "it", "the selected Characters": "it", "the returned Character": "it",
        "the trashed card": "it", "the played Character": "it", "that Character card": "it", "those Characters": "it", "that Leader or Character": "it"}

PRE = re.compile(
    r"^(?P<qty>up to a total of (?P<tot>\d+)|up to (?P<upto>\d+)|all|any number|(?P<n>\d+)|a total of (?P<tot2>\d+)"
    r"|an?)?\s*(?:of\s+)?"
    r"(?P<side>your opponent's |your |their |the |its owner's |)(?P<n2>\d+ |)"
    r"(?P<state>rested |active |)"
    r"(?P<color>(?:(?:" + "|".join(COLORS) + r")(?:,? or (?:" + "|".join(COLORS) + r"))?|multicolored) |)"
    r"(?P<named>(?:\[[^\]]+\](?:,? or |, )?)+\s?|)"
    r"(?P<types>(?:\{[^}]+\}(?:,? or |, )?)+ type ?|)"
    r"(?P<state2>rested |active |)"
    r"(?P<attr>(?:<[A-Za-z]+>(?: or )?)+ attribute ?|)"
    r"(?P<noun>" + NOUN_RE + r"|)"
    r"(?P<rest>.*)$")


def parse_filters(text: str) -> dict | None:
    """' with a cost of 3 or less and a [Trigger]' -> merged filter dict; None if anything is left over."""
    out: dict = {}
    text = text.strip()
    while text:
        text = re.sub(r"^(?:and |, |that is |that are )", "", text).strip()
        text = re.sub(r"^(a|and a) \[Trigger\]", "with a [Trigger]", text)
        for rx, fn in FILTER_RES:
            m = rx.match(text)
            if m:
                part = fn(m)
                if any(v is None or (isinstance(v, list) and None in v) for v in part.values()):
                    return None
                out.update(part)
                text = text[m.end():].strip()
                break
        else:
            return None
    return out


def parse_sel(text: str) -> dict | None:
    """Target phrase -> selector dict (side, cat, filters, quantity) or None if not a known shape."""
    text = text.strip().rstrip(",")
    if text in REFS:
        return {"ref": REFS[text]}
    m = re.fullmatch(r"(your|its owner's|their) Leader or (up to |)(\d+) of (?:your|their) (.+)", text)
    if m:
        sub = parse_sel(f"{m[2]}{m[3]} of your {m[4]}")                     # "1 of your Characters": exactly 1
        if sub and sub.get("cat") == ["character"] and set(sub) <= {"up_to", "n", "side", "cat"}:
            return sub | {"cat": ["leader", "character"]} | ({"side": "owner"} if m[1] != "your" else {})
        if sub and sub.get("cat") == ["character"] and m[1] == "your":      # filters of the Characters alone
            qty = {k: sub.pop(k) for k in ("up_to", "n") if k in sub}
            return {"any_of": [{"ref": "your_leader"}, sub]} | qty
    m = re.fullmatch(r"(up to |)(\d+) of your Leader or (.+)", text)
    if m and not m[3].startswith("Character"):
        sub = parse_sel(f"{m[1]}{m[2]} of your {m[3]}")
        if sub:
            return sub | {"or_leader": True}
    m = re.fullmatch(r"((?:\[[^\]]+\](?: or )?)+)", text)
    if m:
        return {"names": split_names(m[1]), "up_to": 1}
    sel = parse_one(text)
    if sel is not None:
        return sel
    return adjective_union(text) or parse_union(text) or parse_all_of(text)


def adjective_union(text: str) -> dict | None:
    """'up to 1 {A} type or <B> attribute Character card with ...' -> any_of: either adjective on the one shared noun."""
    m = re.fullmatch(r"(?P<pre>.*?)(?P<t>(?:\{[^}]+\}(?: or )?)+) type or (?P<a>(?:<[A-Za-z]+>(?: or )?)+) attribute "
                     r"(?P<post>.+)", text)
    if not m:
        return None
    left, right = parse_one(f"{m['pre']}{m['t']} type {m['post']}"), parse_one(f"{m['pre']}{m['a']} attribute {m['post']}")
    if not (left and right):
        return None
    qty = {k: left[k] for k in ("up_to", "n", "all", "up_to_total", "any_number") if k in left}
    return {"any_of": [{k: v for k, v in part.items() if k not in qty} for part in (left, right)]} | qty


def parse_all_of(text: str) -> dict | None:
    """'this card and 1 card from your hand' -> all_of selector (each part chosen in turn)."""
    for m in re.finditer(r" and ", text):
        if not re.match(r"(?:up to |all |\d+ |your |this |the |that |a |an )", text[m.end():]):
            continue                                                # "Leaders and Characters" is one noun
        left, right = parse_one(text[: m.start()]), parse_sel(text[m.end():])
        if left and right:
            return {"all_of": [left, right]}
    return None


def parse_union(text: str) -> dict | None:
    """'up to 1 of your opponent's DON!! cards or Characters with a cost of 3 or less' -> any_of selector."""
    for m in re.finditer(r",? or ", text):
        left = parse_one(text[: m.start()])
        if not left:
            continue
        right_text = text[m.end():]
        right = parse_one(right_text)
        if right is not None and not {"ref", "side", *QUANTITY} & set(right):  # one phrase: words at its ends bind both
            if "rested" in left:                                      # "rested Character or DON!! cards"
                right.setdefault("rested", left["rested"])
            if "not_names" in right:                                  # "{A} type card or card with ... other than [B]"
                left.setdefault("not_names", right["not_names"])
        if right is not None and "side" in left and "side" not in right and "ref" not in right:
            right["side"] = left["side"]                                  # "your DON!! cards or Characters"
        if right is not None:
            qty = {k: left.pop(k) for k in ("up_to", "n", "all", "up_to_total") if k in left}
            for k in ("up_to", "n", "all", "up_to_total"):
                if k in right and not qty:                          # one quantity: "up to 1 [A] or 1 red Event"
                    qty[k] = right[k]
                right.pop(k, None)
            return {"any_of": [left, right]} | qty
    return None


def parse_one(text: str) -> dict | None:
    """Single (non-union) selector phrase."""
    if text in REFS:
        return {"ref": REFS[text]}
    m = re.fullmatch(r"(?:your|its owner's|their) (\d+) (active |rested |)Leader", text)
    if m:
        return {"ref": "your_leader" if text.startswith("your") else "owner_leader"} | (
            {"rested": m[2] == "rested "} if m[2] else {})
    m = re.fullmatch(r"(?:up to )?(\d+) of (?:your|their|its owner's) Leader", text)
    if m:
        return {"ref": "your_leader" if text.split(" of ")[1].startswith("your") else "owner_leader"}
    m = PRE.match(text)
    if not m:
        return None
    if not (m["noun"] or m["named"] or m["types"]):
        return None
    sel: dict = {}
    if m["upto"]:
        sel["up_to"] = int(m["upto"])
    elif m["n"] or m["n2"]:
        sel["n"] = int(m["n"] or m["n2"])
    elif m["tot"]:
        sel["up_to_total"] = int(m["tot"])
    elif m["tot2"]:
        sel["n"] = int(m["tot2"])  # "a total of 3": exactly 3 (EB05-007's cost)
    elif m["qty"] == "all":
        sel["all"] = True
    elif m["qty"] == "any number":
        sel["any_number"] = True
    elif m["qty"] in ("a", "an"):
        sel["n"] = 1
    side = {"your opponent's ": "opponent", "your ": "you", "their ": "opponent", "its owner's ": "owner"}.get(
        m["side"])
    if side:
        sel["side"] = side
    if m["state"] or m["state2"]:
        sel["rested"] = (m["state"] or m["state2"]) == "rested "
    if m["color"].strip() == "multicolored":
        sel["multicolor"] = True
    elif m["color"]:
        sel["colors"] = [c.capitalize() for c in re.findall("|".join(COLORS), m["color"])]
    if m["named"]:
        names = split_names(m["named"])
        if any(n in TIMING_TAGS or n in KIND_TAGS for n in names if n != "Trigger"):
            return None                                             # "[On Play] effects" names abilities, not cards
        kws = [n for n in names if n in KEYWORDS or n == "Trigger"]
        if kws:                                                     # "[Blocker] Characters" is a keyword filter
            sel["keyword" if kws[0] != "Trigger" else "has_trigger"] = kws[0] if kws[0] != "Trigger" else True
            names = [n for n in names if n not in kws]
        if names:
            sel["names"] = names
    if m["types"]:
        sel["types"] = split_types(m["types"])
    if m["attr"]:
        sel["attribute"] = re.findall(r"<([A-Za-z]+)>", m["attr"])
    noun = m["noun"]
    cats = next((cats for p, cats in NOUNS if re.fullmatch(p, noun)), []) if noun else []
    if cats:
        sel["cat"] = cats
    filters = parse_filters(m["rest"])
    if filters is None:
        return None
    if m["named"] and re.search(r"or\s*$", m["named"]) and (m["types"] or m["attr"] or cats):
        return name_union(sel | filters)                            # "[A] or {B} type card": either one, not both
    return sel | filters


def name_union(sel: dict) -> dict:
    """'[A] or {B} type card' -> any_of: a card named A, or a card of the type, attribute or category (one quantity)."""
    qty = {k: sel[k] for k in ("up_to", "n", "all", "up_to_total", "any_number") if k in sel}
    rest = {k: v for k, v in sel.items() if k not in qty}
    named = {k: v for k, v in rest.items() if k not in ("types", "attribute", "cat")}
    return {"any_of": [named, {k: v for k, v in rest.items() if k != "names"}]} | qty


LASTING = ("power", "cost", "base_power", "counter", "keyword", "negate", "restrict", "permit")  # steps with a duration
DURATIONS = [
    (r"during this turn", "this_turn"),
    (r"during this battle", "this_battle"),
    (r"until the start of your next turn", "start_of_your_next_turn"),
    (r"until the end of your opponent's next turn", "end_of_opponents_next_turn"),
    (r"until the end of your opponent's next End Phase", "end_of_opponents_next_end_phase"),
    (r"until the start of your opponent's next turn", "start_of_opponents_next_turn"),
    (r"until the end of your next turn", "end_of_your_next_turn"),
    (r"until the end of this turn", "this_turn"),
]
DUR = r"(?P<dur> during this turn| during this battle| until the (?:start|end) of (?:your|your opponent's) next " \
      r"(?:turn|End Phase)| until the end of this turn)?"


def parse_dur(text: str | None) -> str | None:
    """' during this turn' -> 'this_turn'; None when the clause has no duration."""
    if not text:
        return None
    return next(v for p, v in DURATIONS if re.fullmatch(p, text.strip()))


############### conditions

def strip_qty(sel: dict | None) -> dict | None:
    """Selector used as a filter: quantity keys dropped."""
    return None if sel is None else {k: v for k, v in sel.items() if k not in ("n", "up_to", "all")}


def count(side: str, zone: str, n: str, word: str) -> dict:
    """Condition on the size of a zone."""
    return {"op": "count", "side": side, "zone": zone, "cmp": cmp_of(("or " + word) if word else ""), "n": int(n)}


def exists(side: str, phrase: str, n: str, word: str) -> dict | None:
    """'you have 2 or more {X} type Characters' -> count of matching cards on the field (or a named zone)."""
    zone = "field"
    for suffix, z in ((" in your trash", "trash"), (" in your hand", "hand"), (" on your field", "field"),
                      (" in their trash", "trash"), (" in their hand", "hand")):
        if phrase.endswith(suffix):
            phrase, zone = phrase[: -len(suffix)], z
    if side == "you_trash":
        side, zone = "you", "trash"
    sel = parse_sel(phrase if re.match(r"\d", phrase) else "1 " + phrase)
    if not sel or "all_of" in sel:                                  # "6 cards in your hand and a Character": two
        return None                                                 # conditions, split by parse_cond
    sel = {k: v for k, v in sel.items() if k not in ("n", "up_to")}
    return {"op": "exists", "side": side, "zone": zone, "filter": sel, "cmp": cmp_of("or " + word), "n": int(n)}


def matches(ref: str, phrase: str) -> dict | None:
    """'the revealed card is a {X} type Character card' -> filter test on a bound card."""
    phrase = re.sub(r"^(?:a|an) ", "", phrase)
    sel = parse_sel("1 " + phrase) or parse_sel("1 card " + phrase)
    if not sel:
        m = re.fullmatch(r"the chosen cost", phrase)
        return {"op": "matches", "ref": ref, "filter": {"cost": ["==", {"var": "chosen"}]}} if m else None
    sel.pop("n", None)
    return {"op": "matches", "ref": ref, "filter": sel}


COND_TEMPLATES = [
    (r"your Leader is ((?:\[[^\]]+\](?: or )?)+)", lambda m: {"op": "leader", "names": split_names(m[1])}),
    (r"your Leader is multicolored", lambda m: {"op": "leader", "multicolor": True}),
    (r"your Leader is (" + "|".join(COLORS) + r")", lambda m: {"op": "leader", "colors": [m[1].capitalize()]}),
    (r"your Leader has the ((?:\{[^}]+\}(?: or )?)+) type", lambda m: {"op": "leader", "types": split_types(m[1])}),
    (r"your Leader has a type including \"([^\"]+)\"", lambda m: {"op": "leader", "type_contains": [m[1]]}),
    (r"your Leader has the <([A-Za-z]+)> attribute", lambda m: {"op": "leader", "attribute": [m[1]]}),
    (r"your Leader is active", lambda m: {"op": "leader", "rested": False}),
    (r"your Leader is rested", lambda m: {"op": "leader", "rested": True}),
    (r"you have (\d+) or (less|more) Life cards?", lambda m: count("you", "life", m[1], m[2])),
    (r"your opponent has (\d+) or (less|more) Life cards?", lambda m: count("opponent", "life", m[1], m[2])),
    (r"you have (\d+) Life cards?", lambda m: count("you", "life", m[1], "")),
    (r"your opponent has (\d+) Life cards?", lambda m: count("opponent", "life", m[1], "")),
    (r"you have (\d+) or (less|more) cards in your hand", lambda m: count("you", "hand", m[1], m[2])),
    (r"your opponent has (\d+) or (less|more) cards in their hand", lambda m: count("opponent", "hand", m[1], m[2])),
    (r"you have (\d+) or (less|more) cards in your trash", lambda m: count("you", "trash", m[1], m[2])),
    (r"there are (\d+) or (less|more) cards in your trash", lambda m: count("you", "trash", m[1], m[2])),
    (r"your opponent has (\d+) or (less|more) cards in their trash", lambda m: count("opponent", "trash", m[1], m[2])),
    (r"you have (\d+) or (less|more) cards in your deck", lambda m: count("you", "deck", m[1], m[2])),
    (r"your deck has (\d+) or (less|more) cards", lambda m: count("you", "deck", m[1], m[2])),
    (r"you have (\d+) or (less|more) DON!! cards on your field", lambda m: count("you", "don_field", m[1], m[2])),
    (r"there are (\d+) or (less|more) DON!! cards on your field", lambda m: count("you", "don_field", m[1], m[2])),
    (r"your opponent has (\d+) or (less|more) DON!! cards on their field",
     lambda m: count("opponent", "don_field", m[1], m[2])),
    (r"you have (\d+) or (less|more) rested DON!! cards", lambda m: count("you", "don_rested", m[1], m[2])),
    (r"you have (\d+) or (less|more) active DON!! cards", lambda m: count("you", "don_active", m[1], m[2])),
    (r"you and your opponent have a total of (\d+) or (less|more) Life cards",
     lambda m: count("both", "life", m[1], m[2])),
    (r"the number of DON!! cards on your field is equal to or less than the number on your opponent's field",
     lambda m: {"op": "compare", "left": {"count": {"side": "you", "zone": "don_field"}}, "cmp": "<=",
                "right": {"count": {"side": "opponent", "zone": "don_field"}}}),
    (r"your opponent has more DON!! cards on their field than you",
     lambda m: {"op": "compare", "left": {"count": {"side": "opponent", "zone": "don_field"}}, "cmp": ">",
                "right": {"count": {"side": "you", "zone": "don_field"}}}),
    (r"you have less Life cards than your opponent",
     lambda m: {"op": "compare", "left": {"count": {"side": "you", "zone": "life"}}, "cmp": "<",
                "right": {"count": {"side": "opponent", "zone": "life"}}}),
    (r"it is your second turn or later", lambda m: {"op": "turn_at_least", "n": 2}),
    (r"your Leader has (\d+) power or (less|more)",
     lambda m: {"op": "leader", "power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"your opponent's Leader has (\d+) power or (less|more)",
     lambda m: {"op": "leader", "side": "opponent", "power": [cmp_of("or " + m[2]), int(m[1])]}),
    (r"the number of your Life cards is equal to or less than the number of your opponent's Life cards",
     lambda m: {"op": "compare", "left": {"count": {"side": "you", "zone": "life"}}, "cmp": "<=",
                "right": {"count": {"side": "opponent", "zone": "life"}}}),
    (r"either you or your opponent has (\d+) DON!! cards on the field",
     lambda m: {"op": "any", "of": [count("you", "don_field", m[1], ""), count("opponent", "don_field", m[1], "")]}),
    (r"your opponent has any DON!! cards given", lambda m: count("opponent", "don_given", "1", "more")),
    (r"this Character is rested", lambda m: {"op": "self", "rested": True}),
    (r"this Character is active", lambda m: {"op": "self", "rested": False}),
    (r"this Character was played on this turn", lambda m: {"op": "self", "played_this_turn": True}),
    (r"this Character has (\d+) power or more", lambda m: {"op": "self", "power": [">=", int(m[1])]}),
    (r"this Character has (\d+) or more DON!! cards given", lambda m: {"op": "self", "don_given": [">=", int(m[1])]}),
    (r"you do", lambda m: {"op": "did"}),
    (r"(?:you|they) do not|they don't|you don't", lambda m: {"op": "did", "value": False}),
    (r"you don't have (.+)", lambda m: (lambda e: e and e | {"cmp": "==", "n": 0})(exists("you", m[1], "1", "more"))),
    (r"your Leader's type includes \"([^\"]+)\"", lambda m: {"op": "leader", "type_contains": [m[1]]}),
    (r"you have a total of (\d+) or (less|more) given DON!! cards",
     lambda m: count("you", "don_given", m[1], m[2])),
    (r"you have any DON!! cards given", lambda m: count("you", "don_given", "1", "more")),
    (r"this Character has (\d+) or more DON!! cards given to it",
     lambda m: {"op": "self", "don_given": [">=", int(m[1])]}),
    (r"there are (\d+) or (less|more) cards in your opponent's trash",
     lambda m: count("opponent", "trash", m[1], m[2])),
    (r"you have (\d+) or (less|more) cards in your Life area", lambda m: count("you", "life", m[1], m[2])),
    (r"your opponent has (\d+) or (less|more) cards in their Life area",
     lambda m: count("opponent", "life", m[1], m[2])),
    (r"you have a total of (\d+) or (less|more) cards in your Life area and hand",
     lambda m: count("you", "life+hand", m[1], m[2])),
    (r"this Leader is active", lambda m: {"op": "self", "rested": False}),
    (r"this Leader is rested", lambda m: {"op": "self", "rested": True}),
    (r"this (?:Character|Leader) is battling (?:your opponent's )?(.+)",
     lambda m: (lambda s: s and {"op": "battling", "filter": s})(strip_qty(parse_sel("1 " + m[1])))),
    (r"your opponent's Leader is (.+)", lambda m: {"op": "leader", "side": "opponent", "names": split_names(m[1])}
     if split_names(m[1]) else None),
    (r"you have no other ((?:\[[^\]]+\](?: or )?)+) Characters?",
     lambda m: {"op": "exists", "side": "you", "filter": {"names": split_names(m[1]), "other_than_self": True,
                                                         "cat": ["character"]}, "cmp": "==", "n": 0}),
    (r"you have (\d+) or (less|more) (.+)", lambda m: exists("you", m[3], m[1], m[2])),
    (r"your opponent has (\d+) or (less|more) (.+)", lambda m: exists("opponent", m[3], m[1], m[2])),
    (r"you have (?:an?|any) (.+)", lambda m: exists("you", "1 " + m[1], "1", "more")),
    (r"your opponent has (?:an?|any) (.+)", lambda m: exists("opponent", "1 " + m[1], "1", "more")),
    (r"you have ((?:\[[^\]]+\](?: or )?)+)", lambda m: exists("you", m[1], "1", "more")),
    (r"you have (\d+) DON!! cards on your field", lambda m: count("you", "don_field", m[1], "")),
    (r"you have (.+) on your field", lambda m: exists("you", m[1], "1", "more")),
    (r"you have (\d+) (.+)", lambda m: (lambda e: e and e | {"cmp": "=="})(exists("you", m[2], m[1], "more"))),
    (r"your opponent has (\d+) (.+)",
     lambda m: (lambda e: e and e | {"cmp": "=="})(exists("opponent", m[2], m[1], "more"))),
    (r"you have (\d+) cards in your hand", lambda m: count("you", "hand", m[1], "")),
    (r"you have a face-up Life card", lambda m: {"op": "exists", "side": "you", "zone": "life",
                                                 "filter": {"face_up": True}, "cmp": ">=", "n": 1}),
    (r"you have less Characters than your opponent",
     lambda m: {"op": "compare", "left": {"count": {"side": "you", "zone": "characters"}}, "cmp": "<",
                "right": {"count": {"side": "opponent", "zone": "characters"}}}),
    (r"there are (\d+) or (less|more) (.+)", lambda m: exists("any", m[3], m[1], m[2])),
    (r"there is an? (.+)", lambda m: exists("any", "1 " + m[1], "1", "more")),
    (r"the (?:revealed|chosen) card (?:is|has) (?:an? )?(.+)", lambda m: matches("revealed", m[1])),
    (r"that card (?:is|has) (?:an? )?(.+)", lambda m: matches("it", m[1])),
    (r"(?:that|the revealed|the trashed) card's type includes \"([^\"]+)\"",
     lambda m: {"op": "matches", "ref": "it", "filter": {"type_contains": [m[1]]}}),
    (r"the trashed card (?:is|has) (?:an? )?(.+)", lambda m: matches("it", m[1])),
    (r"the chosen Character (?:is|has) (?:an? )?(.+)", lambda m: matches("it", m[1])),
    (r"the only Characters on your field are ((?:\{[^}]+\}(?: or )?)+) type Characters",
     lambda m: {"op": "only", "side": "you", "filter": {"types": split_types(m[1])}}),
    (r"you have (\d+) or more Events in your trash", lambda m: exists("you_trash", "1 Event", m[1], "more")),
]


COND_RES = [(re.compile(p), f) for p, f in COND_TEMPLATES]


def parse_cond(text: str) -> list[dict] | None:
    """'your Leader has the {X} type and you have 2 or less Life cards' -> condition list (AND)."""
    text = text.strip()
    for rx, fn in COND_RES:
        m = rx.fullmatch(text)
        if m:
            c = fn(m)
            if c is not None:
                return [c]
    subject = re.match(r"(you have|your opponent has) ", text)
    for m in re.finditer(r" and ", text):
        left, right = parse_cond(text[: m.start()]), parse_cond(text[m.end():])
        if left and not right and subject:
            right = parse_cond(subject[1] + " " + text[m.end():])  # "you have X and a Character ..."
        if left and right:
            return left + right
    for m in re.finditer(r",? or ", text):
        left, right = parse_cond(text[: m.start()]), parse_cond(text[m.end():])
        if not right and left and left[0]["op"] == "leader":
            right = parse_cond("your Leader " + text[m.end():])            # "has the {X} type or is [Y]"
        if left and right:
            return [{"op": "any", "of": left + right}]
    return None


############### clause templates

S, S2 = r"(?P<sel>.+?)", r"(?P<sel2>.+?)"
N = r"(?P<n>\d+)"
AMT = r"(?P<amt>[+-]\d+)"
PER = r" for (?:every|each of) (?P<per>.+)"
KW = r"\[(?P<kw>Rush: Character|Rush|Blocker|Double Attack|Banish|Unblockable)\]"
DECK_OWNER = r"(?:the owner's|your|their|your opponent's) deck"
LIFE = r"(?:your|their|your opponent's|the owner's) Life cards"


def side_of(word: str | None) -> str:
    """'your opponent's' / 'their' -> 'opponent'; else 'you'."""
    return "opponent" if word and ("opponent" in word or word.startswith("their")) else "you"


def t(op: str, **fixed: object) -> Callable[[re.Match], dict | None]:
    """Template action: build a step from the match groups (sel -> target, dur -> until, n/amt -> ints)."""
    def build(m: re.Match) -> dict | None:
        step = {"op": op} | fixed
        g = m.groupdict()
        for key in ("sel", "sel2"):
            if g.get(key) is not None:
                sel = parse_sel(g[key])
                if sel is None:
                    return None
                step["target" if key == "sel" else "to"] = sel
        if g.get("n") is not None:
            step["n"] = int(g["n"])
        if g.get("amt") is not None:
            step["amount"] = int(g["amt"])
        if g.get("kw"):
            step["keyword"] = g["kw"]
        if g.get("dur"):
            step["until"] = parse_dur(g["dur"])
        if g.get("whose"):
            step["side"] = side_of(g["whose"])
        if g.get("face"):
            step["face_up"] = "face-up" in g["face"]
        if g.get("zone"):
            step["from"] = g["zone"]
        if g.get("rested"):
            step["rested"] = True
        if g.get("upto"):
            step["up_to"] = True
        return step
    return build


def don_give(m: re.Match) -> dict | None:
    """Give N (rested) DON!! cards to the target."""
    sel = parse_sel(m["sel"])
    if not sel:
        return None
    step = {"op": "don_give", "n": int(m["n"]), "to": sel}
    if "up to" in m[0]:
        step["up_to"] = True
    if m["st"].strip():
        step["rested"] = m["st"].strip() == "rested"
    if sel.get("side") == "owner":                                  # either player's DON!!, to that player's cards
        return {"op": "mode", "pick": 1, "options": [
            [step | {"to": sel | {"side": "you"}}],
            [step | {"to": sel | {"side": "opponent"}, "source_side": "opponent"}]]}
    return step


def opp_clause(text: str) -> list[dict] | None:
    """'trash 1 card from their hand' said of the opponent -> steps on the opponent's side."""
    text = text.replace("their hand", "your hand").replace("the top of their Life cards", "the top of your Life cards")
    text = text.replace("their DON!! deck", "your DON!! deck").replace("their active DON!!", "your active DON!!")
    got = match_clause(text)
    if not got:
        return None
    return [st | {"side": "opponent", "chooser": "opponent"} for st in got[1]]


def per_count(m: re.Match, op: str) -> dict | None:
    """'+1000 power for every 2 Events in your trash' -> amount expression {mul, per, count}."""
    sel = parse_sel(m["sel"])
    per = m["per"].strip().rstrip(".")
    if per in ("card trashed", "card you trashed", "card returned", "DON!! card returned"):
        count_expr: dict | None = {"var": "paid"}
        k = 1
    else:
        got = parse_sel(per if re.match(r"\d", per) else "1 " + per)
        k = got.pop("n", 1) if got else 1
        count_expr = strip_qty(got)
    if not sel or count_expr is None:
        return None
    return {"op": op, "target": sel, "amount": {"mul": int(m["amt"]), "per": k, "count": count_expr},
            "until": parse_dur(m["dur"])}


def search(m: re.Match) -> list[dict] | None:
    """Look at top N; reveal up to K matching cards and add them to hand."""
    sel = parse_sel(f"up to {m['k']} {m['sel']}")
    if not sel:
        return None
    sel = sel | {"zone": "looked"}
    return [{"op": "look", "zone": "deck_top", "side": "you", "n": int(m["n"])},
            {"op": "to_hand", "target": sel, "reveal": True}]


def life_sel(text: str) -> dict | None:
    """'1 of your Life cards' / 'up to 1 card from the top of your Life cards' -> Life selector."""
    m = re.fullmatch(r"(?:(up to) )?(\d+|all) (?:of )?(?:cards? from the top of )?(your|your opponent's) Life cards?",
                     text)
    if not m:
        return None
    sel: dict[str, object] = {"side": side_of(m[3]), "zone": "life"}
    if m[2] == "all":
        sel["all"] = True
    else:
        sel["up_to" if m[1] else "n"] = int(m[2])
    return sel


TEMPLATES = [
    # draw, discard, mill
    ("draw", r"draw " + N + r" cards?", t("draw")),
    ("draw", r"draw up to " + N + r" cards?", t("draw", up_to=True)),
    ("discard", r"trash " + N + r" cards? from your hand", t("discard", side="you")),
    ("discard", r"your opponent trashes " + N + r" cards? from their hand", t("discard", side="opponent")),
    ("discard", r"trash " + N + r" cards? from your opponent's hand", t("discard", side="opponent", chooser="you")),
    ("mill", r"trash " + N + r" cards? from the top of (?P<whose>your|your opponent's) deck", t("mill")),
    ("mill", r"trash up to " + N + r" cards? from the top of (?P<whose>your|your opponent's) deck",
     t("mill", up_to=True)),
    ("discard", r"trash up to " + N + r" cards? from your hand", t("discard", side="you", up_to=True)),
    ("to_deck", r"place " + N + r" cards? from your hand at the (?P<pos>top or bottom|bottom|top) of your deck"
                r"(?: in any order)?",
     lambda m: {"op": "to_deck", "target": {"side": "you", "zone": "hand", "n": int(m["n"])},
                "pos": {"top or bottom": "choose"}.get(m["pos"], m["pos"]), "order": True}),
    ("to_deck", r"(?P<who>your opponent places|place) " + N + r" cards? from (?:their|your) (?P<z>trash|hand) at the "
                r"bottom of (?:their|your) deck(?: in any order)?",
     lambda m: {"op": "to_deck", "target": {"side": "opponent" if m["who"] != "place" else "you", "zone": m["z"],
                                            "n": int(m["n"])}, "pos": "bottom", "order": True}
     | ({"chooser": "opponent"} if m["who"] != "place" else {})),
    # removal
    ("ko", r"K\.O\. " + S, t("ko")),
    ("bounce", r"return " + S + r" to (?:the owner's|your|their|its owner's) hand", t("bounce")),
    ("to_deck", r"place " + S + r" at the bottom of " + DECK_OWNER + r"(?P<ord> in any order)?",
     t("to_deck", pos="bottom")),
    ("to_deck", r"place " + S + r" at the top of " + DECK_OWNER, t("to_deck", pos="top")),
    ("to_deck", r"place " + S + r" at the top or bottom of " + DECK_OWNER + r"(?: in any order)?",
     t("to_deck", pos="choose")),
    ("to_deck", r"place the rest at the bottom of your deck in any order",
     t("to_deck", target={"ref": "rest"}, pos="bottom", order=True)),
    ("to_deck", r"place (?:the rest|them) at the top or bottom of the deck in any order",
     t("to_deck", target={"ref": "rest"}, pos="choose", order=True)),
    ("to_deck", r"place (?:the rest|them|it) at the top of (?:your|the) deck in any order",
     t("to_deck", target={"ref": "rest"}, pos="top", order=True)),
    ("trash", r"trash the rest", t("trash", target={"ref": "rest"})),
    ("life_trash", r"trash up to " + N + r" of your opponent's Life cards", t("life_trash", side="opponent",
                                                                             pos="choose", up_to=True)),
    ("life_trash", r"trash up to " + N + r" of your opponent's cards from the top of their Life cards",
     t("life_trash", side="opponent", pos="top", up_to=True)),
    ("life_to_hand", r"your opponent adds " + N + r" cards? from (?:the top of their Life cards|their Life area) to "
                     r"their hand", t("life_to_hand", side="opponent", pos="top", chooser="opponent")),
    ("may", r"your opponent may (?P<act>.+)",
     lambda m: (lambda st: st and {"op": "may", "chooser": "opponent", "steps": st})(opp_clause(m["act"]))),
    ("mode", r"K\.O\. or rest " + S,
     lambda m: (lambda s: s and {"op": "mode", "pick": 1, "options": [[{"op": "ko", "target": s}],
                                                                      [{"op": "rest", "target": s}]]})(parse_sel(m["sel"]))),
    ("to_hand", r"(?:you may )?add this Character card (?:from your trash )?to your hand",
     t("to_hand", target={"ref": "self"}, **{"from": "trash"})),
    ("discard", r"trash cards from your hand until you have " + N + r" cards? in your hand",
     lambda m: {"op": "discard", "side": "you", "until_count": int(m["n"])}),
    ("draw", r"draw cards? so that you have " + N + r" cards? in your hand",
     lambda m: {"op": "draw", "side": "you", "until_count": int(m["n"])}),
    ("look", r"(?:then, )?look at all (?:of )?your Life cards and place them back in your Life area in any order",
     lambda m: [{"op": "look", "zone": "life", "side": "you", "all": True},
                {"op": "to_life", "target": {"ref": "it"}, "pos": "top", "order": True}]),
    ("to_deck", r"return " + N + r" cards? from your trash to the bottom of your deck(?: in any order)?",
     lambda m: {"op": "to_deck", "target": {"side": "you", "zone": "trash", "n": int(m["n"])}, "pos": "bottom",
                "order": True}),
    ("to_deck", r"return " + N + r" cards? from your trash to your deck and shuffle it",
     lambda m: [{"op": "to_deck", "target": {"side": "you", "zone": "trash", "n": int(m["n"])}, "pos": "any"},
                {"op": "shuffle", "side": "you"}]),
    ("don_give", r"give " + N + r" of your (?P<st>active |rested )DON!! cards to " + S, lambda m: don_give(m)),
    ("power", S + r" gains? an additional " + AMT + r" power" + DUR, t("power")),
    ("search", r"look at " + N + r" cards? from the top of your deck; reveal up to (?P<k>\d+) " + S +
     r", add (?:it|them) to your hand and place the rest at the bottom of your deck in any order",
     lambda m: (lambda st: st and st + [{"op": "to_deck", "target": {"ref": "rest"}, "pos": "bottom",
                                         "order": True}])(search(m))),
    ("trash", r"trash this (?:Character|Stage|card)", t("trash", target={"ref": "self"})),
    ("trash", r"trash " + S, t("trash")),
    # rest / active
    ("rest", r"rest " + S, t("rest")),
    ("set_active", r"set " + S + r" as active", t("set_active")),
    ("restrict", S + r" will not become active in your opponent's next Refresh Phase",
     t("restrict", what="become_active", by="refresh", until="opponents_next_refresh")),
    ("restrict", S + r" will not become active in your next Refresh Phase",
     t("restrict", what="become_active", by="refresh", until="your_next_refresh")),
    # power, cost, keywords
    ("power", S + r" gains? " + AMT + r" power" + DUR, t("power")),
    ("power", r"give " + S + r" " + AMT + r" power" + DUR, t("power")),
    ("cost", S + r" gains? " + AMT + r" cost" + DUR, t("cost")),
    ("cost", r"give " + S + r" " + AMT + r" cost" + DUR, t("cost")),
    ("keyword", S + r" gains? " + KW + DUR, t("keyword")),
    ("keyword", S + r" gains? " + KW + r" and " + AMT + r" power" + DUR,
     lambda m: (lambda s: s and [{"op": "keyword", "target": s, "keyword": m["kw"], "until": parse_dur(m["dur"])},
                                 {"op": "power", "target": s, "amount": int(m["amt"]), "until": parse_dur(m["dur"])}])(
         parse_sel(m["sel"]))),
    ("base_power", S + r"(?:'s)? base power becomes " + N + DUR, t("base_power")),
    ("base_power", r"the base power of " + S + r" becomes " + N + DUR, t("base_power")),
    ("base_power", r"set the power of " + S + r" to 0" + DUR, t("set_power_zero")),
    ("counter_mod", S + r" gains? " + AMT + r" Counter" + DUR, t("counter")),
    # restrictions and permissions
    ("restrict", S + r" cannot attack" + DUR, t("restrict", what="attack")),
    ("restrict", S + r" cannot be K\.O\.'d in battle" + DUR, t("restrict", what="ko", by="battle")),
    ("restrict", S + r" cannot be K\.O\.'d by your opponent's effects" + DUR,
     t("restrict", what="ko", by="opponent_effect")),
    ("restrict", S + r" cannot be K\.O\.'d by effects" + DUR, t("restrict", what="ko", by="effect")),  # any effect
    ("restrict", S + r" cannot be K\.O\.'d" + DUR, t("restrict", what="ko")),
    ("restrict", S + r" cannot be rested" + DUR, t("restrict", what="rest")),
    ("restrict", S + r" cannot be rested by your opponent's effects" + DUR,
     t("restrict", what="rest", by="opponent_effect")),
    ("restrict", S + r" cannot be removed from the field by your opponent's effects" + DUR,
     t("restrict", what="remove", by="opponent_effect")),
    ("restrict", S + r" cannot activate \[Blocker\]" + DUR, t("restrict", what="blocker")),
    ("restrict", r"your opponent cannot activate \[Blocker\]" + DUR,
     t("restrict", target={"side": "opponent", "all": True}, what="blocker")),
    ("restrict", r"your opponent cannot activate (?:a )?\[Blocker\] (?:during this battle|this battle)",
     t("restrict", target={"side": "opponent", "all": True}, what="blocker", until="this_battle")),
    ("restrict", S + r" cannot block" + DUR, t("restrict", what="block")),
    ("permit", S + r" can attack Characters on the turn in which (?:it is|they are) played" + DUR,
     t("permit", what="attack_characters_when_played")),
    ("permit", S + r" can (?:also )?attack active Characters" + DUR, t("permit", what="attack_active")),
    # DON!!
    ("don_add", r"add up to " + N + r" DON!! cards? from your DON!! deck and (?P<st>rest (?:it|them)|set (?:it|them) "
                r"as active)", lambda m: {"op": "don_add", "n": int(m["n"]), "up_to": True,
                                          "rested": m["st"].startswith("rest")}),
    ("don_add", r"add " + N + r" DON!! cards? from your DON!! deck and (?P<st>rest (?:it|them)|set (?:it|them) "
                r"as active)", lambda m: {"op": "don_add", "n": int(m["n"]), "rested": m["st"].startswith("rest")}),
    ("don_give", r"give (?:up to )?" + N + r" (?P<st>rested |active |)DON!! cards? to " + S,
     lambda m: don_give(m)),
    ("don_give", r"give " + S + r" up to " + N + r" (?P<st>rested |active |)DON!! cards?", lambda m: don_give(m)),
    ("don_return", r"your opponent returns " + N + r" DON!! cards? from their field to their DON!! deck",
     t("don_return", side="opponent")),
    ("don_return", r"return " + N + r" of your DON!! cards? to your DON!! deck", t("don_return", side="you")),
    ("don_return", r"return " + N + r" of your active DON!! cards? to your DON!! deck",
     t("don_return", side="you", active=True)),
    # search, look, reveal
    ("look", r"look at " + N + r" cards? from the top of (?P<whose>your|your opponent's) deck",
     t("look", zone="deck_top")),
    ("search", r"look at " + N + r" cards? from the top of your deck; reveal up to (?P<k>\d+) " + S +
     r" and add (?:it|them) to your hand", lambda m: search(m)),
    ("search", r"look at " + N + r" cards? from the top of your deck and place them at the top or bottom of the "
               r"deck in any order",
     lambda m: [{"op": "look", "zone": "deck_top", "side": "you", "n": int(m["n"])},
                {"op": "to_deck", "target": {"ref": "rest"}, "pos": "choose", "order": True}]),
    ("reveal", r"reveal " + N + r" cards? from the top of (?P<whose>your|your opponent's) deck",
     t("reveal", zone="deck_top")),
    ("reveal", r"reveal " + S + r" from your hand", t("reveal", zone="hand")),
    ("shuffle", r"shuffle your deck", t("shuffle", side="you")),
    # play, add to hand
    ("play", r"play this card", t("play", target={"ref": "self"})),
    ("play", r"play " + S + r" from your (?P<zone>hand|trash|deck)(?P<rested> rested)?", t("play")),
    ("play", r"play " + S + r"(?P<rested> rested)?",
     lambda m: (lambda fn: (lambda st: st and (st if "ref" in st["target"] else st | {"from": "implicit"}))(fn(m)))(t("play"))),
    ("to_hand", r"add " + S + r" from your (?P<zone>trash|deck|hand) to your hand", t("to_hand")),
    ("to_hand", r"add (?:it|them|that card) to your hand", t("to_hand", target={"ref": "it"})),
    ("to_hand", r"add " + S + r" to your hand", t("to_hand")),
    # Life
    ("to_life", r"add (?P<upto>up to )?" + N + r" cards? from the top of your deck to the top of your Life cards"
                r"(?P<face> face-up)?", t("to_life", source="deck_top", pos="top")),
    ("to_life", r"add " + S + r" from your hand to the top of your Life cards(?P<face> face-up| face-down)?",
     lambda m: from_hand(t("to_life", source="hand", pos="top")(m))),
    ("to_life", r"add " + S + r" to the top or bottom of (?P<whose>your|your opponent's|the owner's) Life cards"
                r"(?P<face> face-up| face-down)?", t("to_life", pos="choose")),
    ("to_life", r"place " + S + r" at the top or bottom of (?P<whose>your|their|your opponent's|the owner's) "
                r"Life cards(?P<face> face-up| face-down)?", t("to_life", pos="choose")),
    ("to_life", r"add " + S + r" to the top of (?P<whose>your|your opponent's|the owner's) Life cards"
                r"(?P<face> face-up| face-down)?", t("to_life", pos="top")),
    ("life_to_hand", r"add (?P<upto>up to )?" + N + r" cards? from the top of (?P<whose>your|your opponent's) Life "
                     r"cards to (?:your|the owner's|their) hand", t("life_to_hand", pos="top")),
    ("life_to_hand", r"add (?P<upto>up to )?" + N + r" cards? from the top or bottom of (?P<whose>your|your "
                     r"opponent's) Life cards to (?:your|the owner's|their) hand", t("life_to_hand", pos="choose")),
    ("life_trash", r"trash (?P<upto>up to )?" + N + r" cards? from the top of (?P<whose>your|your opponent's) Life "
                   r"cards", t("life_trash", pos="top")),
    ("life_trash", r"trash (?P<upto>up to )?" + N + r" cards? from the top or bottom of (?P<whose>your|your "
                   r"opponent's) Life cards", t("life_trash", pos="choose")),
    ("don_return", r"return (?P<n>\d+) or more DON!! cards from your field to your DON!! deck",
     t("don_return", side="you", or_more=True)),
    ("don_give", r"give " + N + r" of your opponent's rested DON!! cards to " + S,
     lambda m: (lambda s: s and {"op": "don_give", "n": int(m["n"]), "to": s, "rested": True,
                                 "source_side": "opponent"})(parse_sel(m["sel"]))),
    ("search", r"look at " + N + r" cards? from the top of your deck; play up to (?P<k>\d+) " + S +
     r"(?P<rested> rested)?",
     lambda m: (lambda s: s and [{"op": "look", "zone": "deck_top", "side": "you", "n": int(m["n"])},
                                 {"op": "play", "target": s | {"zone": "looked"}, "from": "looked"}
                                 | ({"rested": True} if m["rested"] else {})])(parse_sel(f"up to {m['k']} {m['sel']}"))),
    ("search", r"look at " + N + r" cards? from the top of your deck; reveal (?:a total of )?up to (?P<k>\d+) " + S +
     r" and add (?:it|them) to your hand", lambda m: search(m)),
    ("life_face", r"turn " + S + r" face-(?P<fu>up|down)",
     lambda m: (lambda s: s and {"op": "life_face", "target": s, "face_up": m["fu"] == "up"})(life_sel(m["sel"]))),
    ("life_face", r"turn all of your Life cards face-(?P<fu>up|down)",
     lambda m: {"op": "life_face", "target": {"side": "you", "zone": "life", "all": True},
                "face_up": m["fu"] == "up"}),
    ("look", r"look at all of your opponent's Life cards", t("look", zone="life", side="opponent", all=True)),
    ("look", r"look at up to " + N + r" cards? from the top of (?P<whose>your|your opponent's|your or your "
             r"opponent's) Life cards", t("look", zone="life_top")),
    # game
    ("damage", r"deal " + N + r" damage to your opponent", t("damage", side="opponent")),
    ("damage", r"you take " + N + r" damage", t("damage", side="you")),
    ("win", r"you win the game", t("win")),
    ("activate_main", r"activate this card's \[(?P<which>[^\]]+)\] effect",
     lambda m: {"op": "activate_self", "which": KIND_TAGS.get(m["which"], TIMING_TAGS.get(m["which"]))}),
    ("play", r"play this (?:Character )?card from your trash(?P<rested> rested)?",
     t("play", target={"ref": "self"}, **{"from": "trash"})),
    ("play", r"play " + S + r" from your hand or trash(?P<rested> rested)?", lambda m: play_parts(t("play", **{"from": "hand_or_trash"})(m))),
    ("play", r"activate " + S + r" from your hand", t("play_event", **{"from": "hand"})),
    ("don_give", r"give up to " + N + r" of your opponent's rested DON!! cards to " + S,
     lambda m: (lambda s: s and {"op": "don_give", "n": int(m["n"]), "to": s, "up_to": True, "rested": True,
                                 "source_side": "opponent"})(parse_sel(m["sel"]))),
    ("don_give", r"give up to " + N + r" of your currently given DON!! cards to " + S,
     lambda m: (lambda s: s and {"op": "don_give", "n": int(m["n"]), "to": s, "up_to": True, "given": True})(
         parse_sel(m["sel"]))),
    ("don_add", r"add up to " + N + r" DON!! cards? as (?P<st>rested|active) from your DON!! deck",
     lambda m: {"op": "don_add", "n": int(m["n"]), "up_to": True, "rested": m["st"] == "rested"}),
    ("don_return", r"return " + N + r" DON!! cards? from your field to your DON!! deck", t("don_return", side="you")),
    ("look", r"look at up to " + N + r" cards? from the top of (?P<whose>your|your opponent's|your or your "
             r"opponent's) Life cards,? and place (?:it|them) at the top or bottom of the Life cards",
     lambda m: [{"op": "look", "zone": "life_top", "side": "either" if " or " in m["whose"] else side_of(m["whose"]),
                 "n": int(m["n"]), "up_to": True},
                {"op": "to_life", "target": {"ref": "it"}, "pos": "choose", "order": True}]),
    ("look", (r"look at all of (?P<whose>your|your opponent's) Life cards and place them back in (?:your|their) Life "
              r"area in any order"),
     lambda m: [{"op": "look", "zone": "life", "side": side_of(m["whose"]), "all": True},
                {"op": "to_life", "target": {"ref": "it"}, "pos": "top", "order": True}]),
    ("reveal", r"reveal " + N + r" cards? from the top of (?P<whose>your|your opponent's) Life cards",
     t("reveal", zone="life_top")),
    ("choose", r"(?:select|choose) " + S, t("choose")),
    ("redirect", r"change the attack target to " + S, t("redirect_attack")),
    ("restrict_player", r"you cannot play " + S + DUR, t("restrict_player", what="play")),
    ("restrict_player", r"you cannot add Life cards to your hand using your own effects" + DUR,
     t("restrict_player", what="life_to_hand_by_own_effect")),
    ("restrict_player", r"you cannot set DON!! cards as active using Character effects" + DUR,
     t("restrict_player", what="set_don_active_by_character_effect")),
    ("restrict_player", r"your opponent cannot play " + S + DUR, t("restrict_player", what="play", side="opponent")),
    ("restrict", r"your opponent cannot activate (?:a |an )?\[Blocker\] " + S + DUR,
     lambda m: (lambda s: s and {"op": "restrict", "what": "blocker", "target": s | {"side": "opponent", "all": True},
                                 "until": parse_dur(m["dur"]) or "this_battle"})(strip_qty(parse_sel("1 " + m["sel"])))),
    ("restrict", r"your opponent cannot activate \[Blocker\] (?:if|when|whenever) " + S + r" attacks" + DUR,
     lambda m: (lambda s: s and {"op": "restrict", "what": "blocker", "target": {"side": "opponent", "all": True},
                                 "while_attacking": s, "until": parse_dur(m["dur"]) or "this_turn"})(parse_sel(m["sel"]))),
    ("restrict", r"if " + S + r" attacks during this turn, your opponent cannot activate \[Blocker\]",
     lambda m: (lambda s: s and {"op": "restrict", "what": "blocker", "target": {"side": "opponent", "all": True},
                                 "while_attacking": s, "until": "this_turn"})(parse_sel(m["sel"]))),
    ("restrict", S + r" cannot be K\.O\.'d in battle by " + S2 + DUR,
     lambda m: (lambda s, b: s and b and {"op": "restrict", "what": "ko", "by": "battle", "target": s,
                                          "by_filter": b, "until": parse_dur(m["dur"])})(
         parse_sel(m["sel"]), strip_qty(parse_sel("1 " + m["sel2"])))),
    ("restrict", S + r" cannot be K\.O\.'d by effects of " + S2 + DUR,
     lambda m: (lambda s, b: s and b and {"op": "restrict", "what": "ko", "by": "effect", "target": s,
                                          "by_filter": b, "until": parse_dur(m["dur"])})(
         parse_sel(m["sel"]), strip_qty(parse_sel("1 " + m["sel2"])))),
    ("permit", S + r" can also attack your opponent's active Characters" + DUR, t("permit", what="attack_active")),
    ("power", S + r" gains? " + AMT + r" power" + DUR + PER, lambda m: per_count(m, "power")),
    ("power", r"give " + S + r" " + AMT + r" power" + DUR + PER, lambda m: per_count(m, "power")),
    ("cost", S + r" gains? " + AMT + r" cost" + DUR + PER, lambda m: per_count(m, "cost")),
    # "gains +1000 power and +2 cost for every 5 cards": "for every" scales both amounts
    ("power", S + r" gains? " + AMT + r" power and (?P<amt2>[+-]\d+) cost" + DUR + PER,
     lambda m: (lambda p: p and [p, p | {"op": "cost", "amount": p["amount"] | {"mul": int(m["amt2"])}}])(
         per_count(m, "power"))),
    ("cost", r"give this card in your hand " + AMT + r" cost" + DUR,
     lambda m: {"op": "cost", "target": {"ref": "self"}, "amount": int(m["amt"]), "zone": "hand"}),
    ("keyword", S + r" gains? " + KW + r" and " + AMT + r" cost" + DUR,
     lambda m: (lambda s: s and [{"op": "keyword", "target": s, "keyword": m["kw"]},
                                 {"op": "cost", "target": s, "amount": int(m["amt"])}])(parse_sel(m["sel"]))),
    ("keyword", S + r" cannot be removed from the field by your opponent's effects and gains " + KW,
     lambda m: (lambda s: s and [{"op": "restrict", "target": s, "what": "remove", "by": "opponent_effect"},
                                 {"op": "keyword", "target": s, "keyword": m["kw"]}])(parse_sel(m["sel"]))),
    ("power", S + r" cannot be removed from the field by your opponent's effects and gains " + AMT + r" power",
     lambda m: (lambda s: s and [{"op": "restrict", "target": s, "what": "remove", "by": "opponent_effect"},
                                 {"op": "power", "target": s, "amount": int(m["amt"])}])(parse_sel(m["sel"]))),
    ("trash", r"trash cards from the top of your Life cards until you have " + N + r" Life cards?",
     lambda m: {"op": "life_trash", "side": "you", "until_count": int(m["n"]), "pos": "top"}),
    ("bounce", r"your opponent returns " + N + r" of their (?P<st>active |rested |)Characters to the owner's hand",
     lambda m: {"op": "bounce", "chooser": "opponent", "target": {"side": "opponent", "cat": ["character"],
                                                                  "n": int(m["n"])}
                | ({"rested": m["st"] == "rested "} if m["st"] else {})}),
    ("bounce", r"your opponent chooses " + N + r" of their (?P<sel>Characters?.*?) and returns? to the owner's hand",
     lambda m: (lambda s: s and {"op": "bounce", "chooser": "opponent", "target": s})(
         parse_sel(f"{m['n']} of your opponent's {m['sel']}"))),
    ("to_deck", r"return " + S + r" to the bottom of the owner's deck", t("to_deck", pos="bottom")),
    ("negate", S + r"(?:'s)? effects? (?:is|are) negated" + DUR, t("negate")),
    ("negate", r"negate the effects? of " + S + DUR, t("negate")),
    ("number", r"choose a cost", lambda m: {"op": "number", "as": "chosen", "what": "cost", "min": 0, "max": 10}),
]


TEMPLATE_RES = [(name, re.compile(rx, re.I if rx[:1].isalpha() else 0), fn) for name, rx, fn in TEMPLATES]


def lower_first(text: str) -> str:
    """Sentence-case to clause-case: 'K.O.' and names keep their capitals."""
    if text[:4] in ("K.O.",) or text[:1] in "[{<" or text.startswith(("DON!!", "Leader", "Character")):
        return text
    return text[:1].lower() + text[1:]


def match_clause(text: str) -> tuple[str, list[dict]] | None:
    """One action clause -> (template name, steps), trying templates in order."""
    text = text.strip().rstrip(".")
    for name, rx, fn in TEMPLATE_RES:
        m = rx.fullmatch(text)
        if m:
            out = fn(m)
            if out:
                return name, out if isinstance(out, list) else [out]
    return None


SPLITS = (", and then ", ", then ", ", and ", " and ", ", ")


def parse_clauses(text: str, hits: list[str], depth: int = 0) -> list[dict] | None:
    """Clause list (compound 'X and Y' / 'X, then Y' split recursively) -> steps; None if any part is unknown."""
    text = text.strip().rstrip(".").strip()
    if text.lower().startswith("you may "):
        inner = parse_clauses(text[8:], hits, depth + 1)
        return [{"op": "may", "steps": inner}] if inner else None
    got = match_clause(lower_first(text))
    if got:
        hits.append(got[0])
        return got[1]
    if re.match(r"(?i)if ", text):
        return parse_sentence(text, hits)
    m = re.fullmatch(r"(.+?),? at the end of this turn", text)
    if m:
        inner = parse_clauses(m[1], hits, depth + 1)
        if inner:
            hits.append("delayed")
            return [{"op": "delayed", "at": "end_of_this_turn", "steps": inner}]
    m = re.fullmatch(r"(.+?) if (.+)", text)
    if m and parse_cond(m[2]):
        inner = parse_clauses(m[1], hits, depth + 1)
        if inner:
            hits.append("if")
            return [{"op": "if", "cond": parse_cond(m[2]), "then": inner}]
    if depth > 3:
        return None
    for sep in SPLITS:
        for m in re.finditer(re.escape(sep), text):
            mark = len(hits)
            left = parse_clauses(text[: m.start()], hits, depth + 1)
            right = parse_clauses(text[m.end():], hits, depth + 1) if left else None
            if left and not right and sep.strip(", ") == "and":
                verb = re.match(r"^(K\.O\.|[A-Za-z]+)\s", text)                      # "K.O. A and B" -> "K.O. B"
                if verb and re.match(r"(?i)(up to|all|\d)", text[m.end():]):
                    right = parse_clauses(verb[1] + " " + text[m.end():], hits, depth + 1)
            if left and not right and sep.strip(", ") == "and":
                subj = re.match(r"^(.+?) (?:gains?|cannot|can|will not) ", text)  # "X gains A and cannot B"
                rt = text[m.end():]
                if subj:
                    rt = rt if re.match(r"(cannot|can|gains?|will) ", rt) else "gains " + rt
                    right = parse_clauses(subj[1] + " " + rt, hits, depth + 1)
            if left and right:
                return (share_duration(left, right) if "then" not in sep else left) + right
            del hits[mark:]
    return None


def share_duration(left: list[dict], right: list[dict]) -> list[dict]:
    """'X cannot be K.O.'d and gains +2000 power until T': T covers both. An unwritten duration is this turn's end."""
    until = right[0].get("until") if right[0]["op"] in LASTING else None
    if left[-1]["op"] in LASTING and "until" not in left[-1] and until not in (None, "this_turn"):
        return left[:-1] + [left[-1] | {"until": until}]
    return left


def parse_sentence(text: str, hits: list[str]) -> list[dict] | None:
    """'Then, if X, Y.' -> steps: 'Then' is a sequence mark (CR 4-10), 'If' gates what follows."""
    text = text.strip()
    then = False
    m = re.match(r"^(?:Then|then), ", text)
    if m:
        then, text = True, text[m.end():]
    m = re.match(r"^(?:If|if) ", text)
    if m:
        body = text[m.end():]
        for c in re.finditer(r", ", body):
            cond = parse_cond(body[: c.start()])
            if cond is None:
                continue
            mark = len(hits)
            rest = parse_sentence(body[c.end():], hits)
            if rest:
                hits.append("if")
                return [{"op": "if", "cond": cond, "then": rest} | ({"seq": "then"} if then else {})]
            del hits[mark:]
        got = match_clause(text)                                    # templates that open with "if" themselves
        if not got:
            return None
        hits.append(got[0])
        return [got[1][0] | ({"seq": "then"} if then else {})] + got[1][1:]
    steps = parse_clauses(text, hits)
    if steps and then:
        steps[0] = steps[0] | {"seq": "then"}
    return steps


def sentences(body: str) -> list[str]:
    """Split a body at sentence ends (K.O. and dotted names never end a sentence)."""
    return [s for s in re.split(r"(?<=[.])\s+(?=[A-Z])(?<!K\.O\. )", body) if s.strip()]


def parse_body(body: str, hits: list[str]) -> list[dict] | None:
    """Body text -> steps; 'Choose one:' bullets become a mode step."""
    m = re.match(r"^(?P<pre>.*?)(?P<who>[Yy]our opponent chooses one|[Cc]hoose one):\n(?P<opts>(?:• .*(?:\n|$))+)"
                 r"(?P<post>.*)$", body, re.S)
    if m:
        options = []
        for opt in re.findall(r"• (.*)", m["opts"]):
            opt_steps = parse_body(opt.strip(), hits)
            if opt_steps is None:
                return None
            options.append(opt_steps)
        hits.append("mode")
        mode = {"op": "mode", "options": options, "pick": 1}
        if m["who"].lower().startswith("your opponent"):
            mode["chooser"] = "opponent"
        pre = m["pre"].strip()
        out: list[dict] = []
        if pre:
            pm = re.fullmatch(r"(?:If|if) (.+), ", pre + " ")
            if pm and parse_cond(pm[1]):
                out = [{"op": "if", "cond": parse_cond(pm[1]), "then": [mode]}]
            else:
                head = parse_body(pre.rstrip(", ").removesuffix(", then").removesuffix(" then"), hits)
                if head is None:
                    return None
                out = head + [mode]
        else:
            out = [mode]
        post = m["post"].strip()
        if post:
            tail = parse_body(post, hits)
            if tail is None:
                return None
            out += tail
        return out
    steps: list[dict] = []
    open_if: dict | None = None
    for s in sentences(body.replace("\n", " ")):
        got = parse_sentence(s, hits)
        if got is None:
            return None
        if open_if is not None and got[0].get("seq") == "then":
            open_if["then"] += got                                  # CR 4-10-2: a failed "if" stops the "Then,"
            continue
        steps += got
        open_if = got[0] if len(got) == 1 and got[0]["op"] == "if" and not got[0].get("seq") else None
    return contextualise(if_you_do_play(steps))


def from_hand(step: dict | None) -> dict | None:
    """The picked cards are the player's own hand cards: the engine reads a target that names no zone as the field."""
    if step and isinstance(step.get("target"), dict):
        step["target"] |= {"side": "you", "zone": "hand"}
    return step


def play_parts(step: dict | None) -> dict | None:
    """"Play up to 1 X and up to 1 Y from your hand or trash": each part keeps its own quantity over both zones."""
    if not step or "all_of" not in step["target"]:
        return step
    parts = []
    for part in step["target"]["all_of"]:
        rest = {k: v for k, v in part.items() if k not in QUANTITY}
        parts.append({k: v for k, v in part.items() if k in QUANTITY}
                     | {"any_of": [rest | {"zone": "hand"}, rest | {"zone": "trash"}]})
    return {k: v for k, v in step.items() if k != "from"} | {"target": {"all_of": parts}}


def if_you_do_play(steps: list[dict]) -> list[dict]:
    """"Play up to 1 X. If you do, ...": true when a card was played. 'did' answers a yes/no, and a pick asks none."""
    for st, nxt in zip(steps, steps[1:]):
        if (st["op"] == "play" and "up_to" in st.get("target", {}) and nxt["op"] == "if"
                and nxt["cond"] == [{"op": "did"}]):
            st["as"] = "played"
            nxt["cond"] = [{"op": "compare", "left": {"var": "played"}, "cmp": ">=", "right": 1}]
    return steps


def contextualise(steps: list[dict], looked: bool = False) -> list[dict]:
    """After a look/reveal, a zone-less pick ('add up to 1 {X} type card to your hand') picks from those cards."""
    for st in steps:
        if st["op"] in ("look", "reveal") and st.get("zone") in ("deck_top", "life_top"):
            looked = True
        if st.get("from") == "implicit":                            # "play up to 1 X" names no zone
            st["from"] = "looked" if looked else "hand"
        elif looked and st["op"] in ("to_hand", "play", "trash", "to_deck", "to_life") and isinstance(
                st.get("target"), dict) and not ({"ref", "zone", "all_of"} & set(st["target"])) \
                and not st.get("from"):
            st["target"]["zone"] = "looked"
        for key in ("then", "steps"):
            if key in st:
                contextualise(st[key], looked)
        for opt in st.get("options", []):
            contextualise(opt, looked)
    return steps


def folded(steps: list[dict]) -> bool:
    """True when a 'Then,' sentence sits inside the preceding sentence's 'if' (the CR 4-10-2 fold of parse_body)."""
    return any(st["op"] == "if" and any(x.get("seq") == "then" for x in st["then"][1:])
               or folded(st.get("then", []) + st.get("else", []) + st.get("steps", []))
               or any(folded(opt) for opt in st.get("options", [])) for st in steps)


############### abilities

HEAD_TAG = re.compile(r"^\[(?P<tag>[^\]]+)\](?:/\[(?P<alt>[^\]]+)\])?\s*")
TURN_TAGS = ("Your Turn", "Opponent's Turn", "Once Per Turn")


def known_tag(tag: str) -> bool:
    """True for a header tag the compiler peels: a keyword, timing, kind, turn tag or [DON!! xN]."""
    return bool(tag in KEYWORDS or tag in TIMING_TAGS or tag in KIND_TAGS or tag in TURN_TAGS
                or re.fullmatch(r"DON!! x\d+", tag))


def unknown_tag(line: str) -> str | None:
    """The first line-start bracket word after the known header tags that the compiler does not know, else None."""
    rest = line
    while (m := HEAD_TAG.match(rest)) and known_tag(m["tag"]):
        rest = rest[m.end():]
    m = HEAD_TAG.match(rest)
    return m["tag"] if m else None


WHEN_EVENTS = [
    (r"this card deals damage", {"on": "deals_damage"}),
    (r"a DON!! card on your field is returned to your DON!! deck", {"on": "don_returned", "side": "you"}),
    (r"a DON!! card on your field is returned to your DON!! deck by your effect",
     {"on": "don_returned", "side": "you", "by": "you"}),
    (r"(\d+) or more DON!! cards on your field are returned to your DON!! deck",
     {"on": "don_returned", "side": "you", "n": "{1}"}),
    (r"this Character becomes rested", {"on": "rested", "target": "self"}),
    (r"this Character is K\.O\.'d by your opponent's effect", {"on": "ko", "target": "self", "by": "opponent_effect"}),
    (r"this Character is K\.O\.'d", {"on": "ko", "target": "self"}),
    (r"your opponent's Character is K\.O\.'d", {"on": "ko", "side": "opponent"}),
    (r"a Character is K\.O\.'d", {"on": "ko", "side": "any"}),
    (r"you activate an Event", {"on": "event_activated", "side": "you"}),
    (r"your opponent activates an Event", {"on": "event_activated", "side": "opponent"}),
    (r"your opponent activates \[Blocker\]", {"on": "blocker_activated", "side": "opponent"}),
    (r"this (?:Character|Leader)'s attack deals damage to your opponent's Life", {"on": "attack_damages_life"}),
    (r"a card is trashed from your hand by an effect", {"on": "hand_trashed", "side": "you", "by": "effect"}),
    (r"your opponent plays a Character", {"on": "played", "side": "opponent", "filter": {"cat": ["character"]}}),
    (r"this Leader attacks or is attacked", {"on": "attacks_or_attacked"}),
    (r"this Character battles and K\.O\.'s your opponent's Character", {"on": "battle_ko"}),
    (r"your deck is reduced to (\d+)", {"on": "deck_reduced_to", "n": "{1}"}),
]


WHEN_GENERIC = [
    (r"your opponent activates (?:a |an )?\[Blocker\]", {"on": "blocker_activated", "side": "opponent"}),
    (r"your opponent activates (?:a |an )?\[Blocker\] or an Event", {"on": "blocker_or_event", "side": "opponent"}),
    (r"your opponent activates an Event or (?:a )?\[Blocker\]", {"on": "blocker_or_event", "side": "opponent"}),
    (r"a \[Trigger\] activates", {"on": "trigger_activated", "side": "any"}),
    (r"you take damage", {"on": "damage_taken", "side": "you"}),
    (r"a card is removed from your Life cards", {"on": "life_removed", "side": "you"}),
    (r"a card is removed from your opponent's Life cards", {"on": "life_removed", "side": "opponent"}),
    (r"a card is removed from your or your opponent's Life cards", {"on": "life_removed", "side": "any"}),
    (r"a card is added to your hand from your Life", {"on": "life_to_hand", "side": "you"}),
    (r"you play (?:a |an )?(?P<who>.+)", {"on": "played", "side": "you"}),
    (r"your opponent plays (?:a |an )?(?P<who>.+)", {"on": "played", "side": "opponent"}),
    (r"your opponent attacks", {"on": "attack_declared", "side": "opponent"}),
    (r"your opponent's Character attacks", {"on": "attack_declared", "side": "opponent", "attacker": "character"}),
    (r"this Character is K\.O\.'d by an effect", {"on": "ko", "target": "self", "by": "effect"}),
    (r"this Character is K\.O\.'d in battle", {"on": "ko", "target": "self", "by": "battle"}),
    (r"this Character becomes rested by your opponent's effect", {"on": "rested", "target": "self",
                                                                  "by": "opponent_effect"}),
    (r"this Character becomes rested by your opponent's Character's effect", {"on": "rested", "target": "self",
                                                                              "by": "opponent_character_effect"}),
    (r"this Character is rested by your opponent's effect", {"on": "rested", "target": "self", "by": "opponent_effect"}),
    ((r"(?:your |one of your )(?P<who>.+?) is removed from the field by (?P<by>your opponent's effect|an effect|your "
      r"effect)"), {"on": "removed", "side": "you"}),
    (r"a Character is removed from the field by (?P<by>your effect|your opponent's effect)",
     {"on": "removed", "side": "any", "filter": {"cat": ["character"]}}),
    (r"(?:your |one of your )(?P<who>.+?) is K\.O\.'d", {"on": "ko", "side": "you"}),
    (r"a Character is rested by your effect", {"on": "rested", "side": "any", "by": "your_effect"}),
    (r"you draw a card outside of your Draw Phase", {"on": "drawn_outside_draw", "side": "you"}),
    (r"this (?:Character|Leader) attacks", {"on": "when_attacking"}),
    (r"your Leader attacks", {"on": "leader_attacks", "side": "you"}),
]


def parse_when(text: str) -> dict | None:
    """'When X,' event phrase -> event dict."""
    for p, ev in WHEN_EVENTS:
        m = re.fullmatch(p, text)
        if m:
            return {k: (int(m[1]) if v == "{1}" else v) for k, v in ev.items()}
    for p, ev in WHEN_GENERIC:
        m = re.fullmatch(p, text)
        if m:
            sel = strip_qty(parse_sel("1 " + m["who"])) if m.groupdict().get("who") else {}
            if sel is not None and ev["on"] == "played" and "zone" in sel:  # "play ... from your hand": where from
                sel, ev = {k: v for k, v in sel.items() if k != "zone"}, ev | {"by": "from_" + sel["zone"]}
            if sel is not None:
                return ev | ({"filter": sel} if sel else {}) | ({"by": m["by"]} if m.groupdict().get("by") else {})
    m = re.fullmatch(r"this Character battles (.+)", text)
    if m and parse_sel("1 " + m[1]):
        sel = parse_sel("1 " + m[1])
        sel.pop("n", None)
        return {"on": "battles", "filter": sel}
    return None


def split_lines(text: str) -> list[str]:
    """Printed lines -> ability lines: bullets and 'Then,' lines belong to the line above."""
    lines: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if lines and line.startswith(("•", "Then,")):
            lines[-1] += "\n" + line
        else:
            lines.append(line)
    return lines


def split_cost(body: str) -> tuple[str | None, str]:
    """'You may trash 1 card from your hand: Draw 2 cards.' -> (cost text, effect text)."""
    m = re.match(r"^(?P<cost>(?:DON!! -\d+|You may [^:]+?|[^:]*?DON!! -\d+[^:]*?))\s*:\s+(?P<rest>.*)$", body, re.S)
    if m and not m["cost"].lower().endswith(("choose one", "chooses one")) and "\n" not in m["cost"]:
        return m["cost"], m["rest"]
    return None, body


def parse_cost(text: str, hits: list[str]) -> list[dict] | None:
    """Activation cost text -> cost steps; DON!! -N is a step of its own (CR 8-3-1-6)."""
    steps: list[dict] = []
    text = text.strip()
    m = re.match(r"^DON!! -(\d+),?\s*", text)
    if m:
        steps.append({"op": "don_minus", "n": int(m[1])})
        hits.append("don_minus")
        text = text[m.end():]
        if not text:
            return steps
    text = re.sub(r"(?i)^you may ", "", text)  # after "DON!! -N, " it is lower case (OP18-070, OP18-075): still the cost
    m = re.fullmatch(r"rest (\d+) of your DON!! cards(?: and (.+))?", text)
    if m:
        steps.append({"op": "rest_don", "n": int(m[1])})
        hits.append("rest_don")
        if not m[2]:
            return steps
        text = m[2] if re.match(r"(?i)(rest|trash|place|return|give|add|turn|reveal) ", m[2]) else "rest " + m[2]
    more = parse_clauses(text, hits)
    return steps + more if more else None


def parse_line(card: dict, line: str, field: str) -> tuple[list[dict], list[str], bool]:
    """One printed ability line -> (ability records, template hits, compiled?)."""
    hits: list[str] = []
    abilities: list[dict] = []
    tags: list[str] = []
    rest = line
    while True:
        m = HEAD_TAG.match(rest)
        if not m:
            break
        tag = m["tag"]
        if not known_tag(tag):
            break
        tags.append(tag + (f"/{m['alt']}" if m["alt"] else ""))
        rest = rest[m.end():]
    rest = rest.strip()
    while tags and tags[0] in KEYWORDS:
        abilities.append({"kind": "keyword", "keyword": tags.pop(0)})
        hits.append("keyword:" + abilities[-1]["keyword"])
    if not tags and not rest:
        return abilities, hits, True
    ab: dict = {"kind": "permanent"}
    conds: list[dict] = []
    for tag in tags:
        base = tag.split("/")[0]
        alt = tag.split("/")[1] if "/" in tag else None
        if base in TIMING_TAGS:
            ab["kind"], ab["on"] = "auto", TIMING_TAGS[base]
            if alt in TIMING_TAGS:
                ab["on_also"] = TIMING_TAGS[alt]
        elif base in KIND_TAGS:
            ab["kind"] = KIND_TAGS[base]
            if "/" in tag:
                ab["also"] = tag.split("/")[1].lower()
        elif base == "Once Per Turn":
            ab["once_per_turn"] = True
        elif base == "Your Turn":
            conds.append({"op": "your_turn"})
        elif base == "Opponent's Turn":
            conds.append({"op": "opponent_turn"})
        elif base.startswith("DON!! x"):
            conds.append({"op": "don_attached", "n": int(base[7:])})
        elif base in KEYWORDS:
            ab.setdefault("keywords_inline", []).append(base)
    if field == "trigger":
        ab["kind"] = "trigger"
    for kw in ab.pop("keywords_inline", []):
        abilities.append({"kind": "keyword", "keyword": kw})
    if re.match(r"^(Under the rules of this game|Also treat this card's name)", rest) or "according to the rules" in rest:
        ab["kind"] = "rule"
        ab["text"] = rest
        rule = parse_rule(rest)
        if conds:
            ab["conditions"] = conds
        if rule:
            hits.append("rule:" + rule["op"])
            ab["rule"] = rule
            return abilities + [ab], hits, True
        return abilities + [ab], hits + ["rule:custom"], False
    m = re.match(r"^This effect can be activated (?:when (.+?)|(at the start of your turn))\. (.*)$", rest, re.S)
    if m and ab["kind"] == "permanent":
        ev = parse_when(m[1]) if m[1] else {"on": "start_of_your_turn"}
        if not ev:
            return abilities + [ab | {"text": rest}], hits, False
        ab["kind"], ab["on"] = "auto", ev.pop("on")
        if ev:
            ab["event"] = ev
        rest = m[3]
    m = re.match(r"^(You may [^:]+): (?:When|when) ([^,]+), (.*)$", rest, re.S)
    if m and ab["kind"] == "permanent" and parse_when(m[2]):
        ev = parse_when(m[2])
        ab["kind"], ab["on"] = "auto", ev.pop("on")
        if ev:
            ab["event"] = ev
        rest = m[1] + ": " + m[3]
    m = re.match(r"^If this (?:Character|Leader) battles ([^,]+), (.*)$", rest, re.S)
    if m and ab["kind"] == "permanent" and parse_when("this Character battles " + m[1]):
        ev = parse_when("this Character battles " + m[1])
        ab["kind"], ab["on"] = "auto", ev.pop("on")
        ab["event"] = ev
        rest = m[2]
    m = re.match(r"^(?:When|when) ([^,]+), (.*)$", rest, re.S)
    if m and ab["kind"] == "permanent":
        ev = parse_when(m[1])
        if not ev:
            return abilities + [ab | {"text": rest}], hits, False
        ab["kind"], ab["on"] = "auto", ev.pop("on")
        if ev:
            ab["event"] = ev
        rest = m[2]
    m = re.match(r"^(?:If|if) (.+?) would (be K\.O\.'d|be removed from the field|leave the field)(.*?), (.*) instead\.?$",
                 rest, re.S)
    if m and ab["kind"] == "permanent":
        sel = parse_sel(m[1]) or parse_sel("1 " + m[1])
        inner = parse_body(re.sub(r"^you may ", "", m[4]), hits) if sel else None
        ab["kind"] = "replacement"
        by = {"by your opponent's effect": "opponent_effect", "by your opponent's effects": "opponent_effect",
              "by an effect": "effect", "in battle": "battle", "by your opponent's Character's effect":
              "opponent_character_effect", "": None}.get(m[3].strip(), "?")
        if by == "?":                                               # "K.O.'d or removed ..." and other compounds
            return abilities + [ab | {"kind": "replacement", "text": rest}], hits, False
        ab["replaces"] = {"event": "ko" if "K.O." in m[2] else "remove", "target": sel} | ({"by": by} if by else {})
        ab["optional"] = m[4].startswith("you may ")
        if conds:
            ab["conditions"] = conds
        if inner:
            ab["steps"] = inner
            hits.append("replacement")
            return abilities + [ab], hits, True
        return abilities + [ab | {"text": rest}], hits, False
    cost_text, body = split_cost(rest)
    if cost_text:
        cost = parse_cost(cost_text, hits)
        if cost is None:
            return abilities + [ab | {"text": rest}], hits, False
        ab["cost"] = cost
    if ab["kind"] == "permanent":
        m = re.match(r"^(?:If|if) (.+?), (.*)$", body, re.S)
        while m and (parsed := parse_cond(m[1])):
            conds += parsed
            body = m[2]
            m = re.match(r"^(?:If|if) (.+?), (.*)$", body, re.S)
        mods = parse_body(body, hits)
        if conds:
            ab["conditions"] = conds
        if mods is None:
            return abilities + [ab | {"text": body}], hits, False
        ab["modifiers"] = mods
        return abilities + [ab], hits, True
    if body.lower().startswith("you may ") and ":" not in body:
        ab["optional"] = True
        body = body[8:]
    steps = parse_body(body, hits)
    if conds:
        ab["conditions"] = conds
    if steps is None:
        return abilities + [ab | {"text": body}], hits, False
    done = next((k for k, st in enumerate(steps) if st["op"] == "if" and st["cond"] == [{"op": "did"}]), 0)
    if done and ab.get("optional") and not ab.get("once_per_turn"):
        # a 'may' step asks only when X can be done in full, so "If you do" fails otherwise; [Once Per Turn] stays
        # with the ability's own question, whose "no" does not spend it
        del ab["optional"]
        steps = [{"op": "may", "steps": steps[:done]}] + steps[done:]
    ab["steps"] = name_moved(steps)
    return abilities + [ab], hits, True


def name_moved(steps: list[dict]) -> list[dict]:
    """'Trash any number of cards. +1000 power for every card trashed': the count reads that step's cards (as)."""
    out = []
    for st in steps:
        amt = st.get("amount")
        mover = next((k for k in range(len(out) - 1, -1, -1) if out[k]["op"] in ("trash", "discard")), None)
        if isinstance(amt, dict) and amt.get("count") == {"var": "paid"} and mover is not None:
            out[mover] = out[mover] | {"as": "trashed"}                # 'paid' binds a cost's cards (CR 8-3), not a step's
            st = st | {"amount": amt | {"count": {"var": "trashed"}}}
        out.append(st)
    return out


def parse_rule(text: str) -> dict | None:
    """Rule text that a known record shape carries; anything else is custom code."""
    m = re.fullmatch(r"Also treat this card's name as ((?:\[[^\]]+\](?: and | or |, )?)+) according to the rules\.", text)
    if m:
        return {"op": "alias", "names": split_names(m[1])}
    m = re.fullmatch(r"Under the rules of this game, also treat this card's name as ((?:\[[^\]]+\](?: and | or |, )?)+)\.",
                     text)
    if m:
        return {"op": "alias", "names": split_names(m[1])}
    m = re.fullmatch(r"Under the rules of this game, your DON!! deck consists of (\d+) cards\.", text)
    if m:
        return {"op": "don_deck_size", "n": int(m[1])}
    m = re.fullmatch(r"Under the rules of this game, you may have any number of this card in your deck\.", text)
    if m:
        return {"op": "deck_any_number"}
    m = re.fullmatch(r"All of your ((?:\{[^}]+\}(?: or )?)+) type Character cards without a Counter have a \+(\d+) "
                     r"Counter, according to the rules\.", text)
    if m:
        return {"op": "counter_grant", "types": split_types(m[1]), "amount": int(m[2])}
    return None


############### census

def card_abilities(card: dict) -> tuple[list[dict], list[str], list[str]]:
    """All ability records of a card, the template hits, and the lines that did not compile."""
    out, hits, failed = [], [], []
    for field in ("effect", "trigger"):
        for k, line in enumerate(split_lines(card[field + "_n"])):
            abilities, line_hits, ok = parse_line(card, line, field)
            for ab in abilities:
                ab["source"] = field
                ab["line"] = k
            out += abilities
            hits += line_hits
            if not ok:
                failed.append(line)
    for n, ab in enumerate(out, 1):
        ab["id"] = f"{card['number']}#{n}"
    return [finish(ab) for ab in out], hits, failed


def drop_none(obj: object) -> object:
    """Recursively drop None-valued keys (an absent key means the default)."""
    if isinstance(obj, dict):
        return {k: drop_none(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [drop_none(v) for v in obj]
    return obj


def finish(ab: dict) -> dict:
    """Record shape of the schema: 'on' -> 'timing' (rules_gap 5.5 names), hand-zone modifiers lift to the ability."""
    cleaned = drop_none(ab)
    assert isinstance(cleaned, dict)
    ab = cleaned
    if "on" in ab:
        ab["timing"] = ab.pop("on")
    if "on_also" in ab:
        ab["timing_also"] = ab.pop("on_also")
    mods = ab.get("modifiers", [])
    if mods and all(m.get("zone") == "hand" and m.get("target") == {"ref": "self"} for m in mods):
        ab["zone"] = "hand"
        for m in mods:
            del m["zone"]
    order = ("id", "source", "line", "kind", "keyword", "zone", "timing", "timing_also", "event", "conditions",
             "once_per_turn", "optional", "also", "cost", "replaces", "steps", "modifiers", "rule", "text")
    return {k: ab[k] for k in order if k in ab} | {k: v for k, v in ab.items() if k not in order}


def residue_clauses(line: str) -> list[str]:
    """Unknown clauses of a failed line, normalised for counting (numbers -> #, names -> [N], types -> {T})."""
    body = HEAD_TAG.sub("", line)
    while HEAD_TAG.match(body):
        body = HEAD_TAG.sub("", body, count=1)
    _, body = split_cost(body)
    out = []
    for s in sentences(body.replace("\n• ", " • ").replace("\n", " ")):
        hits: list[str] = []
        if parse_sentence(s, hits) is None:
            shape = re.sub(r"\d+", "#", re.sub(NAME, "[N]", re.sub(TYPE, "{T}", s)))
            out.append(shape)
    return out or ["(line shape: " + re.sub(r"\d+", "#", body[:80]) + ")"]


# residue classes: custom = per-card code behind a "custom" step (the schema cannot say it);
# vocab = a generic op, event, condition or selector field the schema must add (engine work, then agents);
# agent = expressible with today's vocabulary, only the wording escaped the templates. First match wins.
RESIDUE_BUCKETS = [
    ("custom", "deck_out_rule", r"you do not lose when your deck has 0|win the game instead of losing"),
    ("custom", "start_of_game", r"(?i)at the start of the game"),
    ("custom", "extra_turn", r"(?i)extra turn"),
    ("custom", "don_phase_rule", r"placed during your DON!! Phase"),
    ("vocab", "life_replacement_rule", r"instead of being added to your hand, according to the rules"),
    ("custom", "play_rested_rule", r"Your Character cards are played rested"),
    ("custom", "attack_tax", r"can attack unless your opponent trashes"),
    ("vocab", "split_distribution", (r"give 1 Character .* and the other|Play 1 (?:card|of the revealed cards) and "
                                     r"play the other")),
    ("vocab", "swap_base_power", r"(?i)swap the base power"),
    ("vocab", "power_copy", r"(?i)base power becomes the same as|power becomes the same as"),
    ("vocab", "deck_rule", r"Under the rules of this game, you (?:cannot|can only) include"),
    ("vocab", "added_replacement", (r"(?i)if any of your Characters would be K\.O\.'d in battle during this turn|"
                                    r"instead of (?:drawing|a Character)|you may select .* instead")),
    ("vocab", "turn_history", (r"(?i)during this turn, |has been K\.O\.'d during this turn|If you have activated|"
                               r"haven't drawn|During the turn in which|the next time you play")),
    ("vocab", "hidden_hand_pick", (r"(?i)Choose \d+ cards? from your opponent's hand|reveals their hand|"
                                   r"your opponent reveals")),
    ("vocab", "distinct_names", r"(?i)different card names?|different color than|same card name as"),
    ("vocab", "total_value", r"(?i)total (?:power|cost) of|total cost of your"),
    ("vocab", "moved_count", (r"(?i)equal to the number you|the same number of cards|draw cards equal to|"
                              r"for every (?:card|DON!! card|returned|Character K\.O\.'d)|this way|per \d+ cost")),
    ("vocab", "forced_target", r"cannot attack any card other than"),
    ("vocab", "each_target", r"(?i)\beach\b"),
    ("vocab", "name_contains", r"card name includes"),
    ("vocab", "rest_replacement", r"would be rested by"),
    ("vocab", "play_restriction_hand", r"in your hand cannot be played by effects"),
    ("vocab", "battle_end_event", r"(?i)at the end of (?:a|this) battle"),
    ("vocab", "event_vocabulary", (r"(?i)^(?:\[[^\]]+\] )*(?:When |This effect can be activated when)|, when |"
                                   r"when your number of Life cards")),
    ("vocab", "self_negate", r"this effect is negated|have their effects negated"),
    ("vocab", "timing_negate", r"\[On Play\] effects are negated"),
]


def classify_residue(lines: list[str]) -> tuple[str, str]:
    """Failed lines of one card -> (class, bucket); 'agent', 'wording' when no bucket matches."""
    text = "\n".join(lines)
    for cls, bucket, rx in RESIDUE_BUCKETS:
        if re.search(rx, text, re.M):
            return cls, bucket
    return "agent", "wording"


TEXT_GAP = re.compile(r"(?<!>) attribute\b")                       # "<Slash> attribute" lost its word


def build_census(cards: list[dict]) -> tuple[dict, list[dict]]:
    """Every card through the compiler: counts, coverage by top-N primitives, residue, irregulars, specs."""
    per_card, specs = [], []
    hit_cards: dict[str, set] = collections.defaultdict(set)
    hit_total: collections.Counter = collections.Counter()
    kinds, timings, conds, costs, durations, sel_keys = (collections.Counter() for _ in range(6))
    residue: collections.Counter = collections.Counter()
    residue_cards: dict[str, list] = collections.defaultdict(list)
    unknown: dict[str, list] = collections.defaultdict(list)
    for card in cards:
        abilities, hits, failed = card_abilities(card)
        for tag in sorted({t for f in ("effect_n", "trigger_n") for line in split_lines(card[f])
                           if (t := unknown_tag(line))}):
            unknown[tag].append(card["number"])
        status = "vanilla" if not card["effect_n"] and not card["trigger_n"] else "template" if not failed else "residue"
        for h in set(hits):
            hit_cards[h].add(card["number"])
        hit_total.update(hits)
        for ab in abilities:
            kinds[ab["kind"]] += 1
            for key in ("timing", "timing_also"):
                if ab.get(key):
                    timings[ab[key]] += 1
            for c in ab.get("conditions", []):
                conds[c["op"]] += 1
            for c in ab.get("cost", []):
                costs[c["op"]] += 1
            walk(ab.get("steps", []) + ab.get("modifiers", []), durations, sel_keys, conds)
        for line in failed:
            for shape in residue_clauses(line):
                residue[shape] += 1
                if len(residue_cards[shape]) < 5:
                    residue_cards[shape].append(card["number"])
        cls, bucket = classify_residue(failed) if failed else ("", "")
        gap = bool(TEXT_GAP.search(card["effect_n"] + "\n" + card["trigger_n"]))
        fold = any(folded(ab.get("steps", []) + ab.get("modifiers", [])) for ab in abilities)
        per_card.append({"number": card["number"], "text_hash": text_hash(card), "category": card["category"],
                         "colors": card["colors"],
                         "status": status, "abilities": len(abilities), "templates": sorted(set(hits)),
                         "failed_lines": failed, "residue_class": cls, "residue_bucket": bucket,
                         "text_gap": gap, "then_fold": fold})
        if status == "template":
            specs.append({"number": card["number"], "name": card["name"], "text_hash": text_hash(card),
                          "status": "template", "abilities": abilities})
    return summarise(per_card, hit_cards, hit_total, kinds, timings, conds, costs, durations, sel_keys, residue,
                     residue_cards, dict(sorted(unknown.items()))), specs


def walk(steps: list[dict], durations: collections.Counter, sel_keys: collections.Counter,
         conds: collections.Counter) -> None:
    """Count durations, selector fields and nested conditions inside a step list."""
    for st in steps:
        if st.get("until"):
            durations[st["until"]] += 1
        for key in ("target", "to"):
            if isinstance(st.get(key), dict):
                for k in st[key]:
                    sel_keys[k] += 1
        for c in st.get("cond", []):
            conds[c["op"]] += 1
        walk(st.get("then", []) + st.get("steps", []), durations, sel_keys, conds)
        for opt in st.get("options", []):
            walk(opt, durations, sel_keys, conds)


def primitive_of(hit: str) -> str:
    """Template hit -> primitive family (keyword:Rush -> keyword, rule:alias -> rule)."""
    return hit.split(":")[0]


def summarise(per_card: list[dict], hit_cards: dict, hit_total: collections.Counter, kinds: collections.Counter,
              timings: collections.Counter, conds: collections.Counter, costs: collections.Counter,
              durations: collections.Counter, sel_keys: collections.Counter, residue: collections.Counter,
              residue_cards: dict, unknown_tags: dict) -> dict:
    """Assemble census.json; unknown_tags: line-start bracket words no list knows (a new keyword or timing tag?)."""
    status = collections.Counter(c["status"] for c in per_card)
    prim_cards: dict[str, set] = collections.defaultdict(set)
    for hit, nums in hit_cards.items():
        prim_cards[primitive_of(hit)] |= nums
    ranked = sorted(prim_cards, key=lambda p: (-len(prim_cards[p]), p))
    coverage = []
    compiled = [c for c in per_card if c["status"] == "template"]
    for n in TOP_N + (len(ranked),):
        allowed = set(ranked[:n])
        covered = sum(1 for c in compiled if {primitive_of(h) for h in c["templates"]} <= allowed)
        vanilla = status["vanilla"]
        coverage.append({"top_n": n, "cards_covered": covered + vanilla, "share": round((covered + vanilla) /
                                                                                        len(per_card), 4)})
    residue_rows = [c for c in per_card if c["status"] == "residue"]
    buckets = collections.Counter((c["residue_class"], c["residue_bucket"]) for c in residue_rows)
    by_color: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    by_cat: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for c in per_card:
        for col in c["colors"]:
            by_color[col][c["status"]] += 1
        by_cat[c["category"]][c["status"]] += 1
    return {
        "cards": len(per_card),
        "status": dict(status),
        "status_by_color": {k: dict(v) for k, v in sorted(by_color.items())},
        "status_by_category": {k: dict(v) for k, v in sorted(by_cat.items())},
        "abilities_by_kind": dict(kinds.most_common()),
        "auto_timing": dict(timings.most_common()),
        "conditions": dict(conds.most_common()),
        "costs": dict(costs.most_common()),
        "durations": dict(durations.most_common()),
        "selector_fields": dict(sel_keys.most_common()),
        "primitives_by_cards": [{"primitive": p, "cards": len(prim_cards[p])} for p in ranked],
        "templates_by_uses": dict(hit_total.most_common()),
        "coverage_top_n": coverage,
        "residue_clause_shapes": len(residue),
        "residue_top": [{"shape": s, "count": n, "examples": residue_cards[s]} for s, n in residue.most_common(150)],
        "residue_by_class": dict(collections.Counter(c["residue_class"] for c in residue_rows).most_common()),
        "residue_buckets": [{"class": k[0], "bucket": k[1], "cards": n,
                             "numbers": [c["number"] for c in residue_rows
                                         if (c["residue_class"], c["residue_bucket"]) == k]}
                            for k, n in buckets.most_common()],
        "irregular_cards": [{"number": c["number"], "bucket": c["residue_bucket"], "lines": c["failed_lines"]}
                            for c in residue_rows if c["residue_class"] == "custom"],
        "text_gap_cards": [c["number"] for c in per_card if c["text_gap"]],
        "then_fold_cards": [c["number"] for c in compiled if c["then_fold"]],
        "unknown_tags": unknown_tags,
        "per_card": per_card,
    }


############### self-check: the frozen fixture text through the compiler and the census (no corpus read)

CARDS = with_text(json.loads(FIXTURE_FILE.read_text(encoding="utf-8"))["cards"])
CENSUS, SPECS = build_census(CARDS)
BY_NUM = {c["number"]: c for c in CARDS}
SLICE = {n: card_abilities(BY_NUM[n]) for n in ("ST01-011", "ST02-005", "ST01-015", "ST02-007", "OP01-016",
                                                  "ST01-012", "OP05-032", "OP15-058")}
assert SLICE["ST01-011"][0][0]["timing"] == "on_play" and SLICE["ST01-011"][0][0]["steps"][0]["op"] == "don_give"
DRAKE, JAMBE = card_abilities(BY_NUM["ST02-014"])[0][0], card_abilities(BY_NUM["ST01-016"])[0][1]
assert DRAKE["modifiers"][0]["target"]["cat"] == ["leader", "character"] and "all_of" not in DRAKE["modifiers"][0]["target"]
assert JAMBE["steps"][0]["target"]["keyword"] == "Blocker" and "names" not in JAMBE["steps"][0]["target"]
assert {c["number"] for c in CENSUS["irregular_cards"]} == {"OP03-040", "OP15-022", "P-117", "OP13-079", "OP05-119",
                                                          "OP13-003", "OP09-022", "OP08-043"}
assert SLICE["ST02-005"][0][0]["steps"][0] == {"op": "ko", "target": {"up_to": 1, "side": "opponent", "rested": True,
                                                                       "cat": ["character"], "cost": ["<=", 3]}}
assert SLICE["ST01-015"][0][0]["kind"] == "main" and SLICE["ST01-015"][0][1]["kind"] == "trigger"
assert [s["op"] for s in SLICE["ST01-012"][0][1]["steps"]] == ["restrict"] and not SLICE["ST01-012"][2]
assert SLICE["OP01-016"][0][0]["steps"][1]["target"]["not_names"] == ["Nami"]
assert SLICE["OP05-032"][0][1]["kind"] == "replacement" and SLICE["OP05-032"][0][1]["once_per_turn"]
assert SLICE["OP15-058"][0][0]["rule"] == {"op": "don_deck_size", "n": 6}
assert CENSUS["cards"] == len(CARDS) == sum(CENSUS["status"].values())
assert [c["number"] for c in CENSUS["per_card"] if c["status"] == "vanilla"] == ["ZZ00-001"], CENSUS["status"]
assert CENSUS["unknown_tags"] == {"Sea Current": ["ZZ00-002"]}, "a new header tag is reported, never peeled"
assert "ZZ00-002" not in {s["number"] for s in SPECS}, "a line with a new tag stays residue"
assert not CENSUS["text_gap_cards"], CENSUS["text_gap_cards"]
# normalise() pinned: a change here makes every pilot and agent record stale at once (specs.py holds them back)
assert [text_hash(BY_NUM[n]) for n in ("ST01-011", "ST02-007", "EB01-002", "OP05-032")] == [
    "f759c93900b7", "8cfe185592b3", "7372b5e0af3b", "97d9b9ab8c57"], "normalise() or text_hash() changed"
assert "<Slash> attribute" in BY_NUM["OP03-032"]["effect_n"] and "\n[On Your" in BY_NUM["EB01-002"]["effect_n"]
BONNEY = card_abilities(BY_NUM["EB03-017"])[0][0]["steps"]
assert [s["op"] for s in BONNEY] == ["if"] and [s["op"] for s in BONNEY[0]["then"]] == ["set_active", "restrict"]
assert {"EB03-017", "OP06-116", "OP14-078", "OP14-112", "OP13-102"} <= set(CENSUS["then_fold_cards"])
assert all(s["text_hash"] and s["abilities"] for s in SPECS)
SPEC_BY = {s["number"]: s for s in SPECS}
assert SPEC_BY["OP01-091"]["abilities"][0]["conditions"][1] == {"op": "count", "side": "you", "zone": "don_field",
                                                               "cmp": "==", "n": 10}, "10 DON!! is a count of 10"
assert SPEC_BY["OP02-102"]["abilities"][0]["modifiers"][0]["by"] == "effect", "'by effects' is any effect"
SANJI_OR = SPEC_BY["OP03-112"]["abilities"][0]["steps"][1]["target"]
assert [sorted(p) for p in SANJI_OR["any_of"]] == [["names", "not_names"], ["not_names", "types"]], SANJI_OR
assert SANJI_OR["zone"] == "looked" and SANJI_OR["up_to"] == 1, "a union picked among the looked-at cards"
assert "OP09-081" not in SPEC_BY, "'[On Play] effects' is not a card name"
STEP0 = {n: SPEC_BY[n]["abilities"][k]["steps"][0] for n, k in (("OP15-026", 1), ("EB01-050", 0), ("ST12-003", 0),
                                                                 ("OP03-001", 0), ("OP14-060", 0), ("ST01-011", 0))}
assert STEP0["OP15-026"]["up_to"] and STEP0["EB01-050"]["then"][0]["up_to"], "a printed 'up to' is kept (w06)"
assert SPEC_BY["OP15-106"]["abilities"][0]["steps"][1]["target"] == {
    "up_to": 1, "colors": ["Yellow"], "cat": ["character", "stage"], "cost": ["<=", 2]}, "one noun, two categories"
assert "n" not in SPEC_BY["OP12-006"]["abilities"][0]["steps"][1]["target"], "a union holds one quantity"
assert all(p["cost"] == ["<=", 4] for p in STEP0["ST12-003"]["then"][0]["target"]["any_of"]), "shared noun filters"
assert SPEC_BY["P-007"]["abilities"][0]["modifiers"][0]["by_filter"] == {"attribute": ["Strike"],
                                                                         "cat": ["leader", "character"]}
assert [c["op"] for c in SPEC_BY["ST14-006"]["abilities"][1]["steps"][0]["cond"]] == ["count", "exists"]
assert [m["amount"]["mul"] for m in SPEC_BY["EB04-048"]["abilities"][0]["modifiers"]] == [1000, 2], "both scale"
assert STEP0["OP03-001"]["as"] == "trashed" and SPEC_BY["OP03-001"]["abilities"][0]["steps"][1]["amount"]["count"] == {
    "var": "trashed"}, "'for every card trashed' counts the step's cards; 'paid' is a cost's"
assert SPEC_BY["OP02-026"]["abilities"][0]["event"]["by"] == "from_hand", "'play ... from your hand' is where from"
assert STEP0["OP14-060"]["target"]["any_of"][0] == {"ref": "your_leader"}, "the type filters the Characters only"
assert STEP0["ST01-011"]["to"]["n"] == 1 and "up_to" not in STEP0["ST01-011"]["to"], "'1 of your Characters': exactly 1"
MONET = SPEC_BY["EB05-007"]["abilities"][0]["cost"][0]["target"]
assert MONET["n"] == 3 and "up_to_total" not in MONET and len(MONET["any_of"]) == 2, "'a total of 3' is exactly 3"
print(f"compiler: self-check ok on {CENSUS['cards']} frozen fixture cards (status {CENSUS['status']}, "
      f"irregular {len(CENSUS['irregular_cards'])}, then-folds {len(CENSUS['then_fold_cards'])}, unknown tags "
      f"{CENSUS['unknown_tags']}); text_hash pinned on 4 cards")
