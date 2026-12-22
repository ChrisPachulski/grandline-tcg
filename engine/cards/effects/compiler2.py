"""The wider compiler: card text -> effect record with no hand work, in three layers that each say plainly when they
stop. Layer 1 is today's pattern compiler (compiler.py), untouched, so every card it already compiles gets the same
record. Layer 2 rewrites wording the patterns miss into wording they know (paraphrase rules), adds filters,
conditions and clause templates, and reads three line shapes the patterns cannot (a condition before a cost, "cannot
attack unless", an event told with "if" or a trailing "when"). Layer 3 is the boundary for a language model reader:
propose() is called for what layers 1 and 2 leave, is off unless a reader is registered, and nothing in this file
calls a model. compile_card returns (record or None, report); a None record comes with the failed lines and the
residue bucket, which names cards that need new engine vocabulary. Importing writes nothing.
"""

###############
# Imports and constants
###############

import contextlib
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

EFFECTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EFFECTS_DIR))
import compiler

READERS: list[Callable[[dict, list[str]], dict | None]] = []   # layer 3: model readers, none registered by default

###############
# Layer 2a: paraphrase rules (wording the templates miss -> wording they know)
###############

REWRITES = [
    (r"\bYou can (trash|rest|return|place|add|turn|give) ", r"You may \1 "),
    (r"\b([Dd])raw a card\b", r"\1raw 1 card"),
    (r"\bcard\(s\)", "cards"),
    (r" and then ", ", then "),
    (r"\b([Ll])ook at up to (\d+) cards? from the top of your deck;", r"\1ook at \2 cards from the top of your deck;"),
    (r"reveal up to a total of (\d+) ", r"reveal up to \1 "),
    (r"\bNone of your (.+?) can be ", r"All of your \1 cannot be "),
    (r"\bnone of your (.+?) can be ", r"all of your \1 cannot be "),
    (r"you cannot play any Character cards on your field", "you cannot play Character cards"),
    (r"\b([Rr])eveal up to (\d+) (\[[^\]]+\]) from your deck and add it to your hand", r"\1eveal_add up to \2 \3 from your deck"),
    (r"\bcards? with the ((?:<[A-Za-z]+>(?: or )?)+) attribute\b", r"\1 attribute card"),
    (r"\b(Character|Event|Stage) cards? with a cost of (\d+ or (?:less|more)) and the ((?:<[A-Za-z]+>(?: or )?)+) attribute",
     r"\3 attribute \1 card with a cost of \2"),
    (r"your number of Life cards", "the number of your Life cards"),
    (r"\bdo not have\b", "don't have"),
]
REWRITE_RES = [(re.compile(p), r) for p, r in REWRITES]


def rewrite(text: str) -> str:
    """Apply every paraphrase rule to a normalised text."""
    for rx, repl in REWRITE_RES:
        text = rx.sub(repl, text)
    return text


###############
# Layer 2b: more filters, counts, conditions and clause templates (in force only inside widened())
###############

BOTH_LIFE = {"sum": [{"count": {"side": "you", "zone": "life"}}, {"count": {"side": "opponent", "zone": "life"}}]}
MORE_COUNTS = [(r"the total of your and your opponent's Life cards", BOTH_LIFE)]
MORE_FILTERS = [
    (r"(?:with |and )?the ((?:<[A-Za-z]+>(?: or )?)+) attribute", lambda m: {"attribute": re.findall(r"<([A-Za-z]+)>", m[1])}),
    (r"without the ((?:<[A-Za-z]+>(?: or )?)+) attribute", lambda m: {"not_attribute": re.findall(r"<([A-Za-z]+)>", m[1])}),
]
NAMES3 = r"((?:\[[^\]]+\](?:, or |, | or )?)+)"


def no_cards(m: re.Match) -> dict | None:
    """'you have no X' -> a count of zero."""
    found = compiler.exists("you", m[1], "1", "more")
    return found and found | {"cmp": "==", "n": 0}


MORE_CONDS = [
    (r"your Leader is " + NAMES3, lambda m: {"op": "leader", "names": compiler.split_names(m[1])}),
    (r"your Leader's colors include (" + "|".join(compiler.COLORS) + r")",
     lambda m: {"op": "leader", "colors": [m[1].capitalize()]}),
    (r"your Leader has the ((?:\{[^}]+\}(?: or )?)+) type or the <([A-Za-z]+)> attribute",
     lambda m: {"op": "any", "of": [{"op": "leader", "types": compiler.split_types(m[1])},
                                    {"op": "leader", "attribute": [m[2]]}]}),
    (r"you have no (?!other )(.+)", no_cards),
    (r"you have (\d+) or (less|more) active DON!! cards", lambda m: compiler.count("you", "don_active", m[1], m[2])),
    (r"all of your DON!! cards are rested", lambda m: compiler.count("you", "don_active", "0", "")),
]


def either_place(m: re.Match) -> dict | None:
    """'return X to the owner's hand or the bottom of their deck' -> the controller picks one of the two."""
    sel = compiler.parse_sel(m["sel"])
    return sel and {"op": "mode", "pick": 1, "options": [[{"op": "bounce", "target": sel}],
                                                         [{"op": "to_deck", "target": sel, "pos": "bottom"}]]}


def reveal_add(m: re.Match) -> list[dict] | None:
    """'reveal up to N [X] from your deck and add it to your hand' -> a revealed pick from the deck."""
    sel = compiler.parse_sel(m["sel"])
    return [{"op": "to_hand", "target": sel, "from": "deck", "reveal": True}] if sel else None


MORE_TEMPLATES = [
    ("mode", r"return " + compiler.S + r" to the owner's hand or (?:place it at )?the bottom of (?:their|the owner's) deck",
     either_place),
    ("to_hand", r"reveal_add " + compiler.S + r" from your deck", reveal_add),
    ("set_cost", r"set the cost of " + compiler.S + r" to (?P<n>\d+)" + compiler.DUR, compiler.t("set_cost")),
]


@contextlib.contextmanager
def widened() -> Iterator[None]:
    """Run with the wider vocabulary; compiler.py's own lists are restored on exit, so layer 1 never changes."""
    saved = (list(compiler.FILTER_RES), list(compiler.COND_RES), list(compiler.TEMPLATE_RES), list(compiler.COUNT_EXPR))
    compiler.FILTER_RES[:0] = [(re.compile(p), f) for p, f in MORE_FILTERS]
    compiler.COND_RES[:0] = [(re.compile(p), f) for p, f in MORE_CONDS]
    compiler.TEMPLATE_RES += [(name, re.compile(rx, re.I if rx[:1].isalpha() else 0), fn) for name, rx, fn in MORE_TEMPLATES]
    compiler.COUNT_EXPR += MORE_COUNTS
    try:
        yield
    finally:
        compiler.FILTER_RES[:], compiler.COND_RES[:], compiler.TEMPLATE_RES[:], compiler.COUNT_EXPR[:] = saved


###############
# Layer 2c: line shapes
###############

TAGS = r"(?P<tags>(?:\[[^\]]+\](?:/\[[^\]]+\])?\s*)*)"


def capital(text: str) -> str:
    """Sentence case."""
    return text[:1].upper() + text[1:]


def with_conditions(abilities: list[dict], conds: list[dict]) -> list[dict]:
    """Add conditions to every non-keyword ability of a parsed line."""
    return [a if a["kind"] == "keyword" else a | {"conditions": a.get("conditions", []) + conds} for a in abilities]


def condition_before_cost(card: dict, line: str, field: str) -> tuple[list[dict], list[str], bool] | None:
    """'[On Play] If your Leader is [X], you may <cost>: <effect>' -> the cost and effect under that condition."""
    m = re.match(r"^" + TAGS + r"If (?P<cond>[^:]+?), (?P<rest>you may [^:]+: .*)$", line, re.S)
    conds = compiler.parse_cond(m["cond"]) if m else None
    if not m or not conds:
        return None
    abilities, hits, ok = compiler.parse_line(card, m["tags"] + capital(m["rest"]), field)
    return (with_conditions(abilities, conds), hits + ["if"], True) if ok else None


def attack_unless(card: dict, line: str, field: str) -> tuple[list[dict], list[str], bool] | None:
    """'This Character cannot attack unless <condition>.' -> a standing restriction while the condition fails."""
    m = re.match(r"^" + TAGS + r"This (?:Character|Leader) cannot attack unless (?P<cond>.+)\.$", line)
    conds = compiler.parse_cond(m["cond"]) if m else None
    if not m or not conds:
        return None
    abilities, hits, ok = compiler.parse_line(card, m["tags"] + "This Character cannot attack.", field)
    if not ok:
        return None
    unless = {"op": "not", "cond": conds[0]} if len(conds) == 1 else {"op": "any", "of": [{"op": "not", "cond": c} for c in conds]}
    return with_conditions(abilities, [unless]), hits + ["restrict"], True


def event_as_if(card: dict, line: str, field: str) -> tuple[list[dict], list[str], bool] | None:
    """'If <event>, <effect>' or '<effect> when <event>.' where the words name an event -> the 'When' wording."""
    m = re.match(r"^" + TAGS + r"If (?P<ev>[^,]+), (?P<rest>.*)$", line, re.S)
    if m and compiler.parse_when(m["ev"]) and not compiler.parse_cond(m["ev"]):
        got = compiler.parse_line(card, f"{m['tags']}When {m['ev']}, {m['rest']}", field)
        return got if got[2] else None
    m = re.match(r"^" + TAGS + r"(?P<rest>[^.]+?) when (?P<ev>[^.,]+)\.$", line)
    if m and compiler.parse_when(m["ev"]):
        got = compiler.parse_line(card, f"{m['tags']}When {m['ev']}, {compiler.lower_first(m['rest'])}.", field)
        return got if got[2] else None
    return None


LINE_SHAPES = (condition_before_cost, attack_unless, event_as_if)


def parse_line_wide(card: dict, line: str, field: str) -> tuple[list[dict], list[str], bool]:
    """One printed line through the patterns, then through each line shape."""
    got = compiler.parse_line(card, line, field)
    if got[2]:
        return got
    for shape in LINE_SHAPES:
        found = shape(card, line, field)
        if found:
            return found
    return got


def abilities_wide(card: dict) -> tuple[list[dict], list[str], list[str]]:
    """compiler.card_abilities with the paraphrase rules and line shapes (call inside widened())."""
    out, hits, failed = [], [], []
    for field in ("effect", "trigger"):
        printed = compiler.split_lines(card[field + "_n"])
        for k, line in enumerate(compiler.split_lines(rewrite(card[field + "_n"]))):
            abilities, line_hits, ok = parse_line_wide(card, line, field)
            for ab in abilities:
                ab["source"] = field
                ab["line"] = k
            out += abilities
            hits += line_hits
            if not ok:
                failed.append(printed[k] if k < len(printed) else line)
    for n, ab in enumerate(out, 1):
        ab["id"] = f"{card['number']}#{n}"
    return [compiler.finish(ab) for ab in out], hits, failed


###############
# The compiler
###############


def record_of(card: dict, abilities: list[dict]) -> dict:
    """A schema record for a card (status template: made by rule, no hand work)."""
    return {"number": card["number"], "name": card["name"], "text_hash": compiler.text_hash(card),
            "status": "template", "abilities": abilities}


def propose(card: dict, failed: list[str]) -> dict | None:
    """Layer 3: ask each registered reader for a record of a card layers 1 and 2 could not read (none by default)."""
    for reader in READERS:
        found = reader(card, failed)
        if found:
            return found
    return None


def compile_card(card: dict) -> tuple[dict | None, dict]:
    """(record or None, report) for one corpus card with normalised text (compiler.with_text).

    report: layer ("vanilla", "patterns", "wide", "reader", or "none"), and for "none" the failed lines, the residue
    class and bucket (a "vocab" or "custom" class means the engine lacks the words, not the compiler).
    """
    if not card["effect_n"] and not card["trigger_n"]:
        return None, {"layer": "vanilla"}
    abilities, _, failed = compiler.card_abilities(card)
    if not failed:
        return record_of(card, abilities), {"layer": "patterns"}
    with widened():
        abilities, _, failed = abilities_wide(card)
    if not failed:
        return record_of(card, abilities), {"layer": "wide"}
    found = propose(card, failed)
    if found:
        return found, {"layer": "reader"}
    cls, bucket = compiler.classify_residue(failed)
    return None, {"layer": "none", "failed_lines": failed, "class": cls, "bucket": bucket}
