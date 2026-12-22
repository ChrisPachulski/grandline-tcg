"""Behavioural tests from card text alone: claims_for(number) reads the printed text with its own small patterns
(it never looks at a record and shares no parsing code with the compilers beyond line splitting) and returns claims
such as "a Character of cost 3 can be K.O.'d, one of cost 4 cannot", "with one DON!! given this line does nothing",
"draws exactly 2". check_card(record, number) plays the record in the engine (cardplay.py) on boards built for each
claim and returns what disagreed with the text. export_tests turns passing claims into scenario tests in the
engine's own format (engine2/scenario.py), so a record can carry them as its "tests". Importing writes nothing.

Verdicts: "pass", "fail" (the record did something the text does not say, or did not do what it says) and
"unexercised" (the ability never ran on the generated boards, so the claim proves nothing).
"""

###############
# Imports and constants
###############

import json
import re
import sys
from pathlib import Path

EFFECTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EFFECTS_DIR))
import cardplay
import compiler
from cardplay import core, scenario

KEYWORDS = ("Rush: Character", "Rush", "Blocker", "Double Attack", "Banish", "Unblockable")
TIMING_TAGS = ("On Play", "When Attacking", "On K.O.", "On Block", "End of Your Turn", "End of Your Opponent's Turn",
               "On Your Opponent's Attack", "Activate: Main", "Main", "Counter", "Trigger")
FILTER = (r"(?: with (?:a |an )?(?P<base>base )?(?:(?P<stat>cost|power) of (?P<v>\d+)|(?P<v2>\d+) (?P<base2>base )?"
          r"(?P<stat2>power))(?P<cmp> or less| or more|))?")
TARGET = (r"(?P<q>up to (?P<n>\d+)|(?P<n2>\d+)|all)(?: of)? your opponent's (?P<st>rested |active )?Characters?" + FILTER)
REMOVAL = re.compile(r"(?<!or )(?P<verb>K\.O\.|[Rr]est|[Rr]eturn|[Pp]lace|[Tt]rash) " + TARGET +
                     r"(?P<tail> to the owner's hand| at the (?:top|bottom|top or bottom) of the owner's deck)?(?=[.,;]| and (?!an? |no |with |\\d)| in any)")
WEAKEN = re.compile(r"[Gg]ive " + TARGET + r" (?P<amt>-\d+) (?P<what>power|cost) during this turn")
SELF_POWER = re.compile(r"(?:\[DON!! x(?P<don>\d+)\] )?(?:\[(?P<turn>Your Turn|Opponent's Turn)\] )?This (?:Character|Leader) "
                        r"gains \+(?P<amt>\d+) power\.")
SELF_KEYWORD = re.compile(r"(?:\[DON!! x(?P<don>\d+)\] )?(?:\[(?P<turn>Your Turn|Opponent's Turn)\] )?This (?:Character|Leader) "
                          r"gains \[(?P<kw>Rush|Blocker|Double Attack|Banish|Unblockable)\]\.")
GRANT = re.compile(r"(?P<who>[Uu]p to \d+ of your [^.,;]*?|[Tt]his Character|[Tt]his Leader|[Yy]our Leader) gains? "
                   r"\+(?P<amt>\d+) power (?P<dur>during this turn|during this battle|until the (?:start|end) of "
                   r"(?:your|your opponent's) next turn)")
DESC = (r"up to (?P<n>\d+) (?P<types>(?:\{[^}]+\}(?: or )?)+ type )?(?P<noun>Character cards?|Event cards?|Stage cards?|cards?)"
        r"(?: with a cost of (?P<v>\d+)(?P<cmp> or less| or more|))?(?: other than \[(?P<not>[^\]]+)\])?")
PICKS = (("search", re.compile(r"[Ll]ook at (?P<top>\d+) cards? from the top of your deck; reveal " + DESC +
                               r" and add (?:it|them) to your hand"), "deck_top", "hand"),
         ("play", re.compile(r"[Pp]lay " + DESC + r" from your (?P<zone>hand|trash)(?P<rested> rested)?[.,]"), "", "characters"),
         ("recover", re.compile(r"[Aa]dd " + DESC + r" from your trash to your hand"), "trash_cards", "hand"))
COUNTS = ((re.compile(r"[Yy]our opponent trashes (\d+) cards? from their hand"), "opp_hand", -1, r"hand"),
          (re.compile(r"(?<!opponent )[Tt]rash (\d+) cards? from your hand"), "hand", -1, r"[Dd]raw|[Aa]dd|[Pp]lay|[Rr]eturn|Life"),
          (re.compile(r"[Aa]dd (\d+) DON!! cards? from your DON!! deck and rest (?:it|them)"), "don_rested", 1, r"DON!! -|rest \d+ of your DON"),
          (re.compile(r"[Aa]dd (\d+) DON!! cards? from your DON!! deck and set (?:it|them) as active"), "don_active", 1,
           r"DON!! -|rest \d+ of your DON"),
          (re.compile(r"[Tt]rash (\d+) cards? from the top of your deck"), "trash", 1, r"hand|[Pp]lay|K\.O\.|Life"),
          (re.compile(r"[Aa]dd (\d+) cards? from the top of your Life cards to your hand"), "life", -1, r"to the top of your Life"))
DRAW = re.compile(r"[Dd]raw (\d+) cards?")
LEADER_GATE = re.compile(r"If your Leader (?:has the \{(?P<type>[^}]+)\} type|is \[(?P<name>[^\]]+)\]), ")
REST_COST = re.compile(r"You may rest (\d+) of your DON!! cards: ")
DON_MINUS = re.compile(r"DON!! -(\d+)")

###############
# Reading the text
###############


def lines_of(num: str) -> list[dict]:
    """A card's printed ability lines: source (effect/trigger), line index, tags and the body after the tags."""
    card = core.CARDS[num]
    out = []
    for field in ("effect", "trigger"):
        for k, line in enumerate(compiler.split_lines(compiler.normalise(card.get(field)))):
            tags, rest = [], line
            while (m := re.match(r"\[([^\]]+)\](?:/\[([^\]]+)\])?\s*", rest)) and (
                    m[1] in KEYWORDS or m[1] in TIMING_TAGS or m[1] in ("Your Turn", "Opponent's Turn", "Once Per Turn")
                    or m[1].startswith("DON!! x")):
                tags.append(m[1])
                rest = rest[m.end():]
            if field == "trigger" and "Trigger" not in tags:
                tags.append("Trigger")
            out.append({"source": field, "line": k, "text": line, "tags": tags, "body": rest.strip()})
    return out


def scene_of(line: dict) -> str | None:
    """The stimulus that reaches a line, by its timing tag; None when the text names no tag the harness can cause."""
    for tag in line["tags"]:
        if tag in cardplay.TAG_SCENES and tag not in KEYWORDS:
            return cardplay.TAG_SCENES[tag][0]
    return None


def plain(line: dict) -> bool:
    """True when nothing in the line makes its sentences conditional: no 'if', no bullets, no 'for every'."""
    return not re.search(r"\b[Ii]f\b|•|for every|[Cc]hoose one|instead|[Ww]hen ", line["body"])


def don_gate(line: dict) -> int:
    """N of the line's [DON!! xN] tag, 0 without one."""
    return next((int(t[7:]) for t in line["tags"] if t.startswith("DON!! x")), 0)


def boundary(m: re.Match) -> tuple[str, int, str] | None:
    """(stat, value, cmp) of a matched target filter; None when the target has no cost or power filter."""
    stat = m["stat"] or m["stat2"]
    if not stat:
        return None
    return stat, int(m["v"] or m["v2"]), {" or less": "<=", " or more": ">=", "": "=="}[m["cmp"]]


def target_cards(m: re.Match) -> list[dict] | None:
    """Opposing Characters for a matched target phrase: inside the filter, just outside, and in the wrong state."""
    bound = boundary(m)
    state = (m["st"] or "").strip()
    verb = m.groupdict().get("verb") or "give"
    rested_in = state == "rested" or (state == "" and verb.lower() != "rest")
    if bound is None:
        inside, outside = cardplay.filler(3), None
    else:
        stat, value, cmp = bound
        step = 1 if stat == "cost" else 1000
        out_value = value + step if cmp in ("<=", "==") else value - step
        inside, outside = (cardplay.filler(v) if stat == "cost" else cardplay.filler(None, v) for v in (value, out_value))
        if core.CARDS[inside][stat] != value or core.CARDS[outside][stat] != out_value or out_value < 0:
            return None
    cards = [{"num": inside, "as": "t_in", "rested": rested_in}]
    if outside and not (bound and re.search(r"-\d+ " + bound[0], m.string)):  # weakened first, then inside the filter
        cards.append({"num": outside, "as": "t_out", "rested": rested_in})
    if state and not (state == "rested" and re.search(r"[Rr]est (?:up to|\d|all|your opponent)", m.string)):
        cards.append({"num": inside, "as": "t_wrong", "rested": not rested_in})
    return cards + [{"num": cardplay.filler(2), "as": "o2", "rested": True}]


def pick_cards(m: re.Match, num: str) -> list[dict] | None:
    """Cards for a matched 'up to N <description>': one inside it, and one outside per printed limit (cost, type, name)."""
    types = re.findall(r"\{([^}]+)\}", m["types"] or "")
    pools = {"Character": cardplay.CHARS, "Event": cardplay.EVENTS, "Stage": cardplay.STAGES}
    noun = m["noun"].split()[0]
    pool = pools.get(noun, cardplay.CHARS)
    skip = (m["not"] or "", core.CARDS[num]["name"])
    want: dict = {"exclude": skip} | ({"types": types[0]} if types else {})
    cost = int(m["v"]) if m["v"] else None
    if cost is not None:
        over = cost + 1 if m["cmp"] != " or more" else cost - 1
        inside = cardplay.find_card(pool, **want, cost=cost)
        outside = cardplay.find_card(pool, **want, cost=over) if over >= 0 else None
    else:
        inside, outside = cardplay.find_card(pool, **want), None
    if not inside:
        return None
    cards = [{"num": inside, "as": "p_in"}]
    if outside:
        cards.append({"num": outside, "as": "p_cost"})
    if types:
        plain_want = {"exclude": skip, "vanilla": True} | ({"cost": cost} if cost is not None else {})
        other = next((c["number"] for c in pool if cardplay.fits(c, plain_want) and not set(types) & set(c["types"])), None)
        if other:
            cards.append({"num": other, "as": "p_type"})
    if noun in pools and noun != "Character":
        wrong = cardplay.filler(cost) if cost is not None else cardplay.filler(2)
        if not types or set(types) & set(core.CARDS[wrong]["types"]):
            cards.append({"num": wrong, "as": "p_kind"})
    if m["not"]:
        named = cardplay.find_card(cardplay.CHARS + cardplay.EVENTS + cardplay.STAGES, name=m["not"])
        fits_rest = named and (not types or set(types) & set(core.CARDS[named]["types"])) and (
            cost is None or (core.CARDS[named]["cost"] or 0) <= cost) and (noun not in pools or core.CARDS[named]["category"] == noun.lower())
        if named and fits_rest:
            cards.append({"num": named, "as": "p_name"})
    return cards


def check_pick(record: dict, num: str, claim: dict) -> dict:
    """A card inside the description can be taken; one over the cost, of another type, kind or the excluded name cannot."""
    world = {claim["zone_key"]: claim["cards"], "don": claim["don"]}
    runs = {c["as"]: cardplay.run_scene(record, num, claim["scene"], "max", world, {"want": [c["as"]]}, follow=False)
            for c in claim["cards"]}
    inside = runs["p_in"]
    if inside["error"]:
        return result(claim, "fail", "crash", inside["error"], inside)
    if not inside["fired"]:
        return result(claim, "unexercised")

    def took(alias: str) -> bool:
        spot = place_of(runs[alias]["after"], alias)
        return bool(spot and spot[0] == "1" and spot[1] == claim["ends"])
    for alias, cause in (("p_cost", "cost_limit_ignored"), ("p_type", "type_ignored"), ("p_kind", "card_kind_ignored"),
                         ("p_name", "excluded_name_taken")):
        if alias in runs and took(alias):
            card = next(c for c in claim["cards"] if c["as"] == alias)
            return result(claim, "fail", cause, f"{alias} ({card['num']} {core.CARDS[card['num']]['name']}, cost "
                          f"{core.CARDS[card['num']]['cost']}, types {core.CARDS[card['num']]['types']}) was taken; {brief(runs[alias])}",
                          runs[alias])
    if not took("p_in"):
        if claim["plain"]:
            card = claim["cards"][0]["num"]
            return result(claim, "fail", "card_not_taken", f"a card inside the description ({card} {core.CARDS[card]['name']}) "
                          f"could not be taken; {brief(inside)}", inside)
        return result(claim, "unexercised")
    return result(claim, "pass", trace=inside)


def claims_for(num: str) -> list[dict]:
    """Every claim the text of a card makes that this reader understands."""
    out: list[dict] = []
    lines = lines_of(num)
    activates = sum("Activate: Main" in ln["tags"] for ln in lines)
    for ln in lines:
        scene = scene_of(ln)
        base = {"source": ln["source"], "line": ln["line"], "text": ln["text"], "scene": scene, "don": don_gate(ln)}
        for kw in [t for t in ln["tags"] if t in KEYWORDS]:
            if ln["tags"].index(kw) == 0 or all(t in KEYWORDS for t in ln["tags"][: ln["tags"].index(kw)]):
                out.append(base | {"family": "keyword", "keyword": kw, "says": f"has [{kw}] in play"})
        m = SELF_POWER.fullmatch(ln["text"])
        if m and sum("power" in other["text"] for other in lines) == 1:
            out.append(base | {"family": "self_power", "amount": int(m["amt"]), "turn": m["turn"],
                               "don": int(m["don"] or 0), "says": f"its power is base +{m['amt']} only when the tags allow"})
        m = SELF_KEYWORD.fullmatch(ln["text"])
        if m:
            out.append(base | {"family": "self_keyword", "keyword": m["kw"], "turn": m["turn"], "don": int(m["don"] or 0),
                               "says": f"has [{m['kw']}] only when the tags allow"})
        if base["don"] and core.CARDS[num]["category"] in ("character", "leader") and ln["source"] == "effect":
            out.append(base | {"family": "don_gate", "says": f"does nothing with {base['don'] - 1} DON!! given"})
        turn = next((t for t in ln["tags"] if t in ("Your Turn", "Opponent's Turn")), None)
        if turn and scene is None and not re.search(r"[Ww]hen |would ", ln["body"]):
            out.append(base | {"family": "turn_gate", "turn": turn, "says": f"does nothing outside [{turn}]"})
        m = LEADER_GATE.match(ln["body"])
        if m and core.CARDS[num]["category"] != "leader" and ln["source"] == "effect" and "Counter" not in ln["tags"]:
            out.append(base | {"family": "leader_gate", "type": m["type"], "name": m["name"],
                               "says": "does nothing under a Leader the condition excludes"})
        if "Once Per Turn" in ln["tags"] and "Activate: Main" in ln["tags"] and activates == 1:
            out.append(base | {"family": "once_per_turn", "says": "cannot be activated twice in a turn"})
        if scene is None:
            continue
        for m in REMOVAL.finditer(ln["body"]):
            cards = target_cards(m)
            verb = m["verb"].lower()
            tail = m["tail"] or ""
            if cards is None or (verb in ("return", "place") and not tail) or (verb == "trash" and tail):
                continue
            where = {"k.o.": "trash", "rest": "rested", "trash": "trash"}.get(verb) or ("hand" if "hand" in tail else "deck")
            out.append(base | {"family": "target", "sentence": m[0], "cards": cards, "where": where,
                               "up_to": m["q"].startswith("up to"), "n": int(m["n"] or m["n2"] or 0),
                               "all": m["q"] == "all", "plain": plain(ln),
                               "says": f"'{m[0]}' reaches exactly the Characters its words allow"})
        for m in WEAKEN.finditer(ln["body"]):
            cards = target_cards(m)
            if cards is None:
                continue
            if m["what"] == "cost" and boundary(m) is None:        # a cost cannot go below 0: start above the cut
                roomy = cardplay.filler(cost=min(9, 1 - int(m["amt"])))
                cards[0] = cards[0] | {"num": roomy}
                if core.CARDS[roomy]["cost"] + int(m["amt"]) < 0:
                    continue
            out.append(base | {"family": "target", "sentence": m[0], "cards": cards, "where": m["what"],
                               "amount": int(m["amt"]), "up_to": m["q"].startswith("up to"),
                               "n": int(m["n"] or m["n2"] or 0), "all": m["q"] == "all", "plain": plain(ln),
                               "says": f"'{m[0]}' changes {m['what']} by {m['amt']} this turn only"})
        for family, rx, zone_key, ends in PICKS:
            for m in rx.finditer(ln["body"]):
                cards = pick_cards(m, num)
                key = zone_key or {"hand": "hand_cards", "trash": "trash_cards"}[m["zone"]]
                if cards:
                    out.append(base | {"family": "pick", "sentence": m[0], "cards": cards, "zone_key": key, "ends": ends,
                                       "plain": plain(ln), "kind": family,
                                       "says": f"'{m[0]}' takes exactly the cards its words allow"})
        for rx, what, sign, spoil in COUNTS:
            found = rx.findall(ln["body"])
            if len(found) == 1 and plain(ln) and not re.search(spoil, rx.sub("", ln["body"])) and "until" not in ln["body"]:
                out.append(base | {"family": "count", "what": what, "delta": sign * int(found[0]),
                                   "says": f"'{rx.search(ln['body'])[0]}' moves exactly {found[0]}"})
        draws = DRAW.findall(ln["body"])
        if len(draws) == 1 and plain(ln) and "so that" not in ln["body"]:
            out.append(base | {"family": "draw", "n": int(draws[0]), "says": f"draws exactly {draws[0]}"})
        for m in GRANT.finditer(ln["body"]):
            if plain(ln) and "DON!! card" not in ln["body"]:
                out.append(base | {"family": "grant", "amount": int(m["amt"]), "duration": m["dur"], "who": m["who"],
                                   "says": f"+{m['amt']} power {m['dur']}"})
        m = REST_COST.match(ln["body"])
        if m and "DON!!" not in ln["body"][m.end():] and scene in ("activate", "attack_leader"):
            out.append(base | {"family": "rest_cost", "n": int(m[1]), "says": f"rests {m[1]} DON!! to pay"})
        m = DON_MINUS.match(ln["body"])
        if m and "DON!!" not in ln["body"][m.end():]:
            out.append(base | {"family": "don_minus", "n": int(m[1]), "says": f"returns {m[1]} DON!! to the DON!! deck"})
        if ln["source"] == "trigger" and ln["body"] in ("Play this card.",):
            out.append(base | {"family": "trigger_play", "says": "its [Trigger] puts it into play"})
        chosen = [c for c in out if c["text"] == ln["text"] and c["family"] in ("target", "pick")]
        if len(chosen) > 1:                                         # two choices in one line: one may undo the other
            for c in chosen:
                c["plain"] = False
    return out


###############
# Reading a trace
###############


def place_of(dig: dict, alias: str) -> tuple[str, str, str] | None:
    """(seat, zone, marks) of an aliased card in a digest."""
    for seat in ("1", "2"):
        for zone in ("hand", "trash", "deck", "life", "characters", "stage", "leader"):
            for entry in dig[seat][zone]:
                if re.fullmatch(re.escape(alias) + r"[*^]*(?:\+\d+)?", entry):
                    return seat, zone, entry[len(alias):]
    return None


def derived(dig: dict, alias: str) -> list | None:
    """[power, cost, keywords] of an aliased card on the field in a digest."""
    return dig["1"]["derived"].get(alias) or dig["2"]["derived"].get(alias)


def reached(trace: dict, alias: str, claim: dict) -> bool:
    """True when the claim's verb happened to the aliased card in a trace."""
    before, after = place_of(trace["before"], alias), place_of(trace["after"], alias)
    if after is None or before is None:
        return False
    where = claim["where"]
    if where == "rested":
        return "*" in after[2] and "*" not in before[2] and after[1] == "characters"
    if where in ("power", "cost"):
        was, now = derived(trace["before"], alias), derived(trace["after"], alias)
        k = 0 if where == "power" else 1
        return bool(was and now and now[k] != was[k])
    return after[1] == where and before[1] != where


def seen_state(trace: dict) -> str:
    """The board a trace ended on (not whether an effect started: one that starts and does nothing changes nothing)."""
    after = dict(trace.get("after") or {})
    after["legal"] = [a for a in after.get("legal", []) if list(a[:2]) != ["play", "card"]]  # an Event stays castable
    return json.dumps([after, trace.get("error"), trace.get("again")], sort_keys=True, default=str)


def ablated(record: dict, claim: dict) -> dict:
    """The record with the abilities of the claim's printed line hollowed: same tags and conditions, nothing done."""
    out = []
    for a in record["abilities"]:
        if (a.get("source"), a.get("line")) == (claim["source"], claim["line"]) and a["kind"] != "keyword":
            a = {k: v for k, v in a.items() if k not in ("cost", "optional")}
            a |= {k: [] for k in ("steps", "modifiers") if k in a}
        out.append(a)
    return record | {"abilities": out}


def brief(trace: dict) -> str:
    """One line on a trace for a report."""
    picks = [d["action"] for d in trace["decisions"]]
    return f"scene {trace['scene']}, policy {trace['policy']}, fired {trace['fired']}, answers {json.dumps(picks)[:200]}"


###############
# Checking one claim
###############


def result(claim: dict, verdict: str, cause: str = "", found: str = "", trace: dict | None = None) -> dict:
    """A claim's verdict row."""
    row = {"family": claim["family"], "line": claim["text"], "says": claim["says"], "verdict": verdict}
    if cause:
        row |= {"cause": cause, "found": found}
    if trace is not None:
        row["trace"] = trace
    return row


def check_target(record: dict, num: str, claim: dict) -> dict:
    """Inside the filter a Character can be reached, outside it or in the wrong state it cannot; quantity as printed."""
    world = {"opp_chars": claim["cards"], "don": claim["don"]}
    runs = {}
    for card in claim["cards"][:-1]:
        runs[card["as"]] = cardplay.run_scene(record, num, claim["scene"], "max", world, {"want": [card["as"]]},
                                            follow=claim["where"] in ("power", "cost"))
    inside = runs["t_in"]
    if inside["error"]:
        return result(claim, "fail", "crash", inside["error"], inside)
    if not inside["fired"]:
        return result(claim, "unexercised")
    for alias, cause in (("t_out", "filter_too_loose"), ("t_wrong", "state_ignored")):
        if alias in runs and reached(runs[alias], alias, claim):
            return result(claim, "fail", cause, f"{alias} ({json.dumps(next(c for c in claim['cards'] if c['as'] == alias))}) "
                          f"was reached; {brief(runs[alias])}", runs[alias])
    if not reached(inside, "t_in", claim):
        if claim["plain"]:
            return result(claim, "fail", "target_not_reached", f"a Character inside the filter was not affected; {brief(inside)}",
                          inside)
        return result(claim, "unexercised")
    if claim["where"] in ("power", "cost"):
        k = 0 if claim["where"] == "power" else 1
        was, now = derived(inside["before"], "t_in"), derived(inside["after"], "t_in")
        later = derived(inside.get("next_turn", {"1": {"derived": {}}, "2": {"derived": {}}}), "t_in")
        if was and now and now[k] - was[k] != claim["amount"]:
            return result(claim, "fail", "wrong_amount", f"{claim['where']} went {was[k]} -> {now[k]}", inside)
        if was and later and later[k] != was[k]:
            return result(claim, "fail", "wrong_duration", f"{claim['where']} still {later[k]} next turn (was {was[k]})", inside)
    asked = [d for d in inside["decisions"] if d["kind"] == "choose" and inside["names"]["t_in"][0] in (d.get("options") or [])
             and d["seat"] == 1]
    if asked and not claim["all"] and claim["plain"]:
        d = asked[0]
        want_min = 0 if claim["up_to"] else min(claim["n"], len(d["options"]))
        if d["max"] != min(claim["n"], len(d["options"])) or d["min"] != want_min:
            return result(claim, "fail", "wrong_quantity", f"the choice allowed {d['min']}..{d['max']} of {len(d['options'])} "
                          f"offered; the text says {'up to ' if claim['up_to'] else ''}{claim['n']}", inside)
    return result(claim, "pass", trace=inside)


def idle_digest(record: dict, num: str, scene: str, don: int) -> dict:
    """The digest of the card sitting in play on its own or the opponent's turn with don DON!! given."""
    return cardplay.run_scene(record, num, scene, "max", {"don": don}, follow=False)


def check_self(record: dict, num: str, claim: dict) -> dict:
    """A printed self power bonus or keyword holds exactly when its [DON!! xN] and turn tags allow."""
    printed = core.CARDS[num]["power"] or 0
    seen = False
    for scene, mine in (("idle", True), ("opp_idle", False)):
        for don in sorted({claim["don"], max(0, claim["don"] - 1)}):
            trace = idle_digest(record, num, scene, don)
            if trace["error"] or "after" not in trace:
                return result(claim, "fail", "crash", str(trace["error"]), trace)
            row = derived(trace["after"], "card") or derived(trace["after"], "lead")
            if row is None:
                return result(claim, "unexercised")
            on = don >= claim["don"] and (claim["turn"] is None or (claim["turn"] == "Your Turn") is mine)
            seen = seen or on
            if claim["family"] == "self_power":
                want = printed + (1000 * don if mine else 0) + (claim["amount"] if on else 0)
                if row[0] != want:
                    return result(claim, "fail", "wrong_power", f"{scene} with {don} DON!!: power {row[0]}, the text gives {want}",
                                  trace)
            elif (claim["keyword"] in row[2]) is not on and claim["keyword"] not in core.CARDS[num]["keywords"]:
                return result(claim, "fail", "wrong_keyword", f"{scene} with {don} DON!!: keywords {row[2]}", trace)
    return result(claim, "pass" if seen else "unexercised")


def check_keyword(record: dict, num: str, claim: dict) -> dict:
    """A printed keyword tag is a keyword of the card in play."""
    cat = core.CARDS[num]["category"]
    if cat in ("event", "stage"):
        return result(claim, "unexercised")
    trace = idle_digest(record, num, "idle", claim["don"])
    row = derived(trace.get("after", {"1": {"derived": {}}, "2": {"derived": {}}}), "card")
    if row is None:
        return result(claim, "unexercised")
    if claim["keyword"] not in row[2]:
        return result(claim, "fail", "keyword_missing", f"keywords in play {row[2]}", trace)
    return result(claim, "pass", trace=trace)


def check_gate(record: dict, num: str, claim: dict) -> dict:
    """With the gate closed the line makes no difference: the record behaves like the record without that line."""
    without = ablated(record, claim)
    if claim["family"] == "don_gate":
        closed, opened = [{"don": claim["don"] - 1}], [{"don": claim["don"]}]
        scenes = cardplay.scenes_for(num)
    elif claim["family"] == "turn_gate":
        closed = opened = [{"don": claim["don"]}]
        scenes = ["opp_idle"] if claim["turn"] == "Your Turn" else ["idle"]
    else:
        want = {"types": claim["type"]} if claim["type"] else {"name": claim["name"]}
        other = next((c["number"] for c in cardplay.LEADERS if not cardplay.fits(c, want)), None)
        match = cardplay.find_card(cardplay.LEADERS, **want)
        if not other or not match:
            return result(claim, "unexercised")
        closed, opened = [{"leader": other, "don": claim["don"]}], [{"leader": match, "don": claim["don"]}]
        scenes = cardplay.scenes_for(num)
    for world in closed:
        for scene in scenes:
            full, less = (cardplay.run_scene(r, num, scene, "max", world, follow=False) for r in (record, without))
            if seen_state(full) != seen_state(less):
                return result(claim, "fail", "gate_open", f"{claim['says']}, but with the gate closed ({world}) scene {scene} "
                              f"differs from the card without this line", full)
    open_scenes = ["idle"] if claim["family"] == "turn_gate" and claim["turn"] == "Your Turn" else (
        ["opp_idle"] if claim["family"] == "turn_gate" else scenes)
    for world in opened:
        for scene in open_scenes:
            full, less = (cardplay.run_scene(r, num, scene, "max", world, follow=False) for r in (record, without))
            if seen_state(full) != seen_state(less):
                return result(claim, "pass")
    return result(claim, "unexercised")


def check_counted(record: dict, num: str, claim: dict) -> dict:
    """Counts the text fixes: cards drawn, DON!! rested as a cost, DON!! returned, the trigger's play, once per turn."""
    trace = cardplay.run_scene(record, num, claim["scene"] or "idle", "max", {"don": claim["don"]}, follow=False)
    if trace["error"]:
        return result(claim, "fail", "crash", trace["error"], trace)
    ev = trace["events"]
    starts = sum(1 for e in ev if e["type"] == "effect" and e.get("what") == "start")
    if not trace["fired"] or (starts != 1 and claim["family"] in ("don_minus", "rest_cost", "draw")):
        return result(claim, "unexercised")
    before, after = trace["before"], trace["after"]
    family = claim["family"]
    if family == "draw":
        drawn = sum(1 for e in ev if e["type"] == "zone_move" and e["seat"] == 1 and e["from"] == "deck" and e["to"] == "hand"
                    and e["reason"] == "draw_effect")
        if drawn != claim["n"]:
            return result(claim, "fail", "wrong_draw_count", f"drew {drawn}; {brief(trace)}", trace)
    elif family == "rest_cost":
        delta = after["1"]["don"][1] - before["1"]["don"][1]
        if delta != claim["n"]:
            return result(claim, "fail", "wrong_cost", f"rested DON!! changed by {delta}; {brief(trace)}", trace)
    elif family == "don_minus":
        delta = after["1"]["don"][2] - before["1"]["don"][2]
        if delta != claim["n"]:
            return result(claim, "fail", "wrong_cost", f"DON!! deck changed by {delta}; {brief(trace)}", trace)
    elif family == "trigger_play":
        spot = place_of(after, "card")
        if not spot or spot[1] not in ("characters", "stage"):
            return result(claim, "fail", "trigger_did_not_play", f"the card is in {spot}", trace)
    elif family == "once_per_turn" and trace.get("again"):
        return result(claim, "fail", "once_per_turn_ignored", "the ability could be activated again in the same turn", trace)
    return result(claim, "pass", trace=trace)


def tally(dig: dict, what: str) -> int:
    """A count of a digest: hand, opp_hand, trash, life, don_active, don_rested."""
    if what.startswith("don_"):
        return dig["1"]["don"][0 if what == "don_active" else 1]
    seat, zone = ("2", "hand") if what == "opp_hand" else ("1", what)
    return len(dig[seat][zone])


def check_count(record: dict, num: str, claim: dict) -> dict:
    """A printed count: the zone ends exactly that many cards off where the card without a record leaves it."""
    world = {"don": claim["don"]}
    trace = cardplay.run_scene(record, num, claim["scene"], "max", world, follow=False)
    plain_run = cardplay.run_scene(ablated(record, claim), num, claim["scene"], "max", world, follow=False)
    if trace["error"]:
        return result(claim, "fail", "crash", trace["error"], trace)
    starts = sum(1 for e in trace["events"] if e["type"] == "effect" and e.get("what") == "start")
    hit = any(e["type"] in ("damage", "life_lost") for e in trace["events"]) and claim["what"] in ("hand", "life")
    if not trace["fired"] or starts != 1 or "after" not in plain_run or hit:
        return result(claim, "unexercised")
    what = claim["what"]
    if what.startswith("don_"):
        if core.CARDS[num]["category"] == "event":
            return result(claim, "unexercised")
        delta = tally(trace["after"], what) - tally(plain_run["after"], what)
    else:                                                           # the card's own move (played, cast, K.O.'d) is not counted
        was, now = place_of(trace["before"], "card"), place_of(trace["after"], "card")
        zone = "hand" if what == "opp_hand" else what
        own = 0 if what == "opp_hand" or not was or not now else int(now[1] == zone) - int(was[1] == zone)
        delta = tally(trace["after"], what) - tally(trace["before"], what) - own
    if delta != claim["delta"]:
        return result(claim, "fail", "wrong_count", f"{claim['what']} changed by {delta:+d} beyond the card's own move; "
                      f"the text says {claim['delta']:+d}; {brief(trace)}", trace)
    return result(claim, "pass", trace=trace)


def check_grant(record: dict, num: str, claim: dict) -> dict:
    """A printed +N power: some card of the controller gains exactly N, for exactly as long as the text says."""
    trace = cardplay.run_scene(record, num, claim["scene"], "max", {"don": claim["don"]})
    if trace["error"]:
        return result(claim, "fail", "crash", trace["error"], trace)
    if not trace["fired"] or claim["scene"] in ("counter", "life", "block"):
        return result(claim, "unexercised")
    plain_run = cardplay.run_scene(cardplay.inert(num), num, claim["scene"], "max", {"don": claim["don"]})
    gained = {a: row[0] - plain_run["after"]["1"]["derived"][a][0] for a, row in trace["after"]["1"]["derived"].items()
              if a in plain_run["after"]["1"]["derived"]}
    if claim["amount"] not in gained.values():
        if "this battle" in claim["duration"] or re.search(r"[\[{<]|other|with ", claim["who"]):
            return result(claim, "unexercised")
        return result(claim, "fail", "wrong_amount", f"power gained over the card without a record: {gained}", trace)
    who = next(a for a, v in gained.items() if v == claim["amount"])
    stays = "next turn" in claim["duration"]
    later, later_plain = trace.get("next_turn"), plain_run.get("next_turn")
    if later and later_plain and who in later["1"]["derived"] and who in later_plain["1"]["derived"]:
        kept = later["1"]["derived"][who][0] - later_plain["1"]["derived"][who][0]
        if (kept == claim["amount"]) is not stays:
            return result(claim, "fail", "wrong_duration", f"{who} holds +{kept} on the opponent's turn; the text says "
                          f"{claim['duration']}", trace)
    return result(claim, "pass", trace=trace)


CHECKS = {"target": check_target, "self_power": check_self, "self_keyword": check_self, "keyword": check_keyword,
          "don_gate": check_gate, "turn_gate": check_gate, "leader_gate": check_gate, "draw": check_counted,
          "rest_cost": check_counted, "don_minus": check_counted, "trigger_play": check_counted,
          "once_per_turn": check_counted, "grant": check_grant, "pick": check_pick, "count": check_count}


def check_card(record: dict, num: str) -> list[dict]:
    """Every claim of a card's text checked against a record: verdict rows (see the module docstring)."""
    return [CHECKS[c["family"]](record, num, c) for c in claims_for(num)]


###############
# Scenario tests from passing claims (engine2/scenario.py format)
###############


def alias_of(names: dict, iid: int) -> str | None:
    """The alias a trace gave an iid ("DON" for DON!! cards the setup never names)."""
    return next((n for n, ids in names.items() if iid in ids and not re.fullmatch(r"[A-Z0-9]+-\d+.*", n)), None)


def as_act(seat: int, action: dict, names: dict) -> dict | None:
    """An engine action as a scenario act; None when the act format cannot say it."""
    kind = action["kind"]
    card = alias_of(names, action["iid"]) if "iid" in action else None
    if kind in ("play", "block"):
        return {"seat": seat, "do": kind, "card": card} if card else None
    if kind == "attack":
        target = alias_of(names, action["target"])
        return {"seat": seat, "do": "attack", "card": card, "target": target} if card and target else None
    if kind == "activate":
        return {"seat": seat, "do": "activate", "card": card, "ability": int(action["effect"].split("#")[1])} if card else None
    if kind == "counter":
        return {"seat": seat, "do": "counter", "card": card} if card else None
    if kind == "choose":
        picks = [alias_of(names, i) or core.DON for i in action["targets"]]
        return {"seat": seat, "do": "choose", "pick": picks}
    if kind == "answer":
        return {"seat": seat, "do": "answer", "yes": action["yes"]}
    if kind == "trigger":
        return {"seat": seat, "do": "trigger", "yes": action["use"]}
    if kind in ("no_block", "no_counter", "end_turn"):
        return {"seat": seat, "do": kind}
    if kind == "order":
        ids = [alias_of(names, i) for i in action["ids"]]
        return {"seat": seat, "do": "order", "ids": ids} if all(ids) else None
    if kind == "top_bottom":
        top, bottom = ([alias_of(names, i) for i in action[k]] for k in ("top", "bottom"))
        return {"seat": seat, "do": "top_bottom", "top": top, "bottom": bottom} if all(top + bottom) else None
    if kind == "mode":
        return {"seat": seat, "do": "mode", "value": action["picks"][0]} if len(action["picks"]) == 1 else None
    if kind == "number":
        return {"seat": seat, "do": "number", "value": action["value"]}
    return None


def expectations(row: dict, trace: dict) -> list[dict]:
    """What a passing claim's trace pins: where the named cards ended, DON!! counts, the card's power."""
    after = trace["after"]
    out = []
    for alias in ("t_in", "t_out", "t_wrong", "card", "p_in"):
        spot = place_of(after, alias)
        if spot and spot[1] != "leader" and alias in trace["names"]:
            out.append({"in": f"{spot[0]}.{spot[1]}", "has": [alias]})
            if spot[1] in ("characters",):
                out.append({"rested": alias, "eq": "*" in spot[2]})
    out.append({"in": "1.hand", "count": len(after["1"]["hand"])})
    out.append({"don": "1.rested", "eq": after["1"]["don"][1]})
    out.append({"don": "1.deck", "eq": after["1"]["don"][2]})
    return out


def export_tests(record: dict, num: str, rows: list[dict]) -> list[dict]:
    """Scenario tests (setup, act, expect) from the passing claims, kept only when the engine's own runner passes them.

    The scenario runner plays scenery cards with their real records, the harness with inert ones, so a test whose
    board depends on that difference is dropped here rather than shipped red.
    """
    tests, seen = [], set()
    for row in rows:
        trace = row.get("trace")
        if row["verdict"] != "pass" or not trace or trace.get("scene") in ("opp_ko", "opp_bounce", "opp_rest"):
            continue
        stop = next((k for k, (_, a) in enumerate(trace["actions"]) if a["kind"] == "end_turn"), len(trace["actions"]))
        acts = [as_act(seat, a, trace["names"]) for seat, a in trace["actions"][:stop]]
        if not acts or any(a is None for a in acts):
            continue
        name = re.sub(r"[^a-z0-9]+", "_", f"{row['family']}_{trace['scene']}_{len(tests) + 1}".lower())
        test = {"name": name, "setup": trace["setup"], "act": acts, "expect": expectations(row, trace)}
        key = json.dumps([test["setup"], test["act"]], sort_keys=True)
        if key in seen:
            continue
        saved = core.overlay({num: record})
        try:
            failed = scenario.run_scenario(test)
        finally:
            core.overlay(*saved)
        if not failed:
            seen.add(key)
            tests.append(test)
    return tests


def summary(rows: list[dict]) -> dict:
    """Counts of a card's verdict rows."""
    return {v: sum(r["verdict"] == v for r in rows) for v in ("pass", "fail", "unexercised")}
