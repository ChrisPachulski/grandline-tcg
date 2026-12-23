"""Wire contract check: serve.py and browser/web/types.d.ts agree on every op, error code, decision kind and event
kind; the browser table (browser/web/table.js) has a heading for every decision kind it does not show elsewhere; and
every op and its error paths answer over live JSON lines, one reply line per request line.
"""

###############
# Imports and constants
###############

import ast
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
ROOT = ENGINE_DIR.parent
SERVE = ENGINE_DIR / "serve.py"
TYPES = ROOT / "browser" / "web" / "types.d.ts"
TABLE_JS = ROOT / "browser" / "web" / "table.js"
ENGINE_ONLY_KINDS = {"waiting", "game_over"}  # decision kinds serve.py makes itself, not through DECISION_OUT
# Decision kinds table.js shows without a prompts heading: first_player and mulligan on the opening screen,
# game_over as the result (view.result).
SHOWN_ELSEWHERE = {"first_player", "mulligan", "game_over"}


###############
# Static contract extraction from types.d.ts, serve.py and table.js
###############


def extract_block(text: str, marker: str, end_char: str) -> str:
    """Substring from marker to its matching end_char (brace-balanced when end_char is '}')."""
    start = text.index(marker)
    if end_char != "}":
        return text[start:text.index(end_char, start) + 1]
    depth = 0
    for idx in range(text.index("{", start), len(text)):
        depth += (text[idx] == "{") - (text[idx] == "}")
        if depth == 0:
            return text[start:idx + 1]
    raise ValueError(f"unclosed block for {marker}")


def ts_contract(path: Path) -> dict[str, set[str]]:
    """Ops (the keys of Results), error codes, decision kinds and event kinds from browser/web/types.d.ts."""
    text = path.read_text(encoding="utf-8")
    results_block = extract_block(text, "interface Results {", "}")
    unions = {name: set(re.findall(r'"([a-z_]+)"', extract_block(text, f"type {marker} =", ";")))
              for name, marker in (("errors", "ErrorCode"), ("decisions", "DecisionKind"), ("events", "EventKind"))}
    return {"ops": set(re.findall(r"^\s*([a-z_]+)\s*:", results_block, re.MULTILINE)), **unions}


def serve_literal(path: Path, name: str) -> object:
    """The literal value of a module-level assignment in serve.py, read from its AST."""
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in serve.py")


def prompt_kinds(path: Path) -> set[str]:
    """The keys of the prompts object in table.js: the heading the table shows for each decision kind."""
    block = extract_block(path.read_text(encoding="utf-8"), "const prompts = {", "}")
    return set(re.findall(r"([a-z_]+)\s*:", block))


###############
# Live wire protocol exercise
###############


def rpc(proc: subprocess.Popen, rid: int, req: dict) -> dict:
    """Send one JSON-line request to serve.py and read its one reply line, which must carry the request's id."""
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps({"id": rid, **req}) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("serve.py closed stdout before answering")
    msg = json.loads(line)
    assert msg.get("id") == rid, f"a line that is not the reply to {rid}: {msg}"
    return msg


def check_live_contract(ts: dict[str, set[str]]) -> dict[str, int]:
    """Exercise every op against a live serve.py process and validate shapes."""
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1"}
    # GRANDLINE_SERVE_CMD exercises another server of the protocol (the Rust engine's) against the same shapes
    cmd = shlex.split(os.environ.get("GRANDLINE_SERVE_CMD", "")) or [sys.executable, str(SERVE)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1, env=env)
    seen_ops: set[str] = set()
    seen_decisions: set[str] = set()
    seen_events: set[str] = set()

    def ask(rid: int, op: str, **params: object) -> dict:
        """Send one op and record it as exercised."""
        seen_ops.add(op)
        return rpc(proc, rid, {"op": op, **params})

    try:
        r_hello = ask(1, "hello")
        assert r_hello["ok"] and {"protocol", "engine", "cards", "decks", "ai_levels", "seat_kinds"} <= set(r_hello["result"])
        r_decks = ask(2, "decks")
        assert r_decks["ok"] and isinstance(r_decks["result"]["decks"], list)
        r_cards = ask(3, "cards", deck="ST-01")
        assert r_cards["ok"] and len(r_cards["result"]["cards"]) == 17
        r_list = ask(4, "card_list")
        assert r_list["ok"] and len(r_list["result"]["cards"]) == r_hello["result"]["cards"]
        r_check = ask(5, "check_deck", deck="ST-01")
        assert r_check["ok"] and r_check["result"]["legal"] is True

        r_start = ask(6, "start", decks=["ST-01", "ST-02"], seats=["human", "ai"], seed=5, first=1, allow_truth=True)
        assert r_start["ok"]
        gid = r_start["result"]["game"]
        r_view = ask(7, "view", game=gid, seat=1)
        assert r_view["ok"] and r_view["result"]["seat"] == 1
        r_dec = ask(8, "decision", game=gid, seat=1)
        assert r_dec["ok"]
        seen_decisions.add(r_dec["result"]["kind"])
        r_try = ask(9, "try", game=gid, seat=1, choice=0)
        assert r_try["ok"] and r_try["result"]["accepted"] is True
        r_act = ask(10, "act", game=gid, seat=1, choice=0)
        assert r_act["ok"]
        r_ai = ask(11, "ai", game=gid, level="fast")
        assert r_ai["ok"]
        r_waiting = ask(12, "decision", game=gid, seat=2)
        assert r_waiting["ok"]
        seen_decisions.add(r_waiting["result"]["kind"])
        r_ev = ask(13, "events", game=gid, seat=1, since=0)
        assert r_ev["ok"]
        seen_events.update(e["kind"] for e in r_ev["result"]["events"])
        r_truth = ask(14, "truth", game=gid)
        assert r_truth["ok"] and len(r_truth["result"]["seats"]) == 2
        # the learned player and its review live on the Rust server; a server without them says so and lists no such level
        learned = "admiral" in r_hello["result"]["ai_levels"]
        r_early = ask(15, "review", game=gid, seat=1)
        assert not r_early["ok"] and r_early["error"]["code"] == ("bad_request" if learned else "rust_server_only"), r_early
        r_end = ask(17, "end", game=gid)
        assert r_end["ok"] and r_end["result"]["ended"] == gid
        r_both = rpc(proc, 18, {"op": "start", "decks": ["ST-01", "ST-02"], "seats": ["ai", "ai"], "seed": 5, "first": 1})
        assert r_both["ok"] and rpc(proc, 19, {"op": "ai", "game": r_both["result"]["game"], "repeat": True,
                                               "level": "fast"})["result"]["game_over"]
        r_review = ask(20, "review", game=r_both["result"]["game"], seat=1, quick=True)
        r_more = rpc(proc, 21, {"op": "start", "decks": ["ST-01", "ST-02"], "seats": ["ai", "ai"], "seed": 5, "first": 1})
        r_learned = ask(22, "ai", game=r_more["result"]["game"], level="admiral")
        if learned:
            assert r_learned["ok"] and r_learned["result"]["played"] == 1, r_learned
            assert r_review["ok"] and {"seat", "won", "turns", "marked", "total_lost", "chance"} <= set(r_review["result"])
            assert all(0 <= t["lost"] <= 1.0001 * t["decisions"] for t in r_review["result"]["turns"]), r_review
        else:
            assert not r_review["ok"] and r_review["error"]["code"] == "rust_server_only", r_review
            assert not r_learned["ok"] and r_learned["error"]["code"] == "rust_server_only", r_learned
        r_gone = rpc(proc, 16, {"op": "open_table", "port": 0})
        assert not r_gone["ok"] and r_gone["error"]["code"] == "unknown_op", r_gone
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=5)

    assert seen_ops == ts["ops"], f"op mismatch: exercised={sorted(seen_ops - ts['ops'])}, unexercised={sorted(ts['ops'] - seen_ops)}"
    assert seen_decisions <= ts["decisions"], f"unknown decision kinds: {seen_decisions - ts['decisions']}"
    assert seen_events <= ts["events"], f"unknown event kinds: {seen_events - ts['events']}"
    return {"ops": len(seen_ops), "events": len(seen_events)}


###############
# Run contract verification
###############

TS = ts_contract(TYPES)
ERROR_CODES = serve_literal(SERVE, "ERROR_CODES")
DECISION_OUT = serve_literal(SERVE, "DECISION_OUT")
assert isinstance(ERROR_CODES, tuple) and isinstance(DECISION_OUT, dict), (ERROR_CODES, DECISION_OUT)
PY_ERRORS = set(ERROR_CODES)
assert PY_ERRORS == TS["errors"], f"error code drift: py-only={sorted(PY_ERRORS - TS['errors'])}, ts-only={sorted(TS['errors'] - PY_ERRORS)}"
PY_DECISIONS = set(DECISION_OUT.values()) | ENGINE_ONLY_KINDS
assert PY_DECISIONS == TS["decisions"], f"decision kind drift: py-only={sorted(PY_DECISIONS - TS['decisions'])}, ts-only={sorted(TS['decisions'] - PY_DECISIONS)}"
PROMPTS = prompt_kinds(TABLE_JS)
assert PROMPTS <= TS["decisions"], f"table.js prompts names kinds the protocol does not: {sorted(PROMPTS - TS['decisions'])}"
assert TS["decisions"] - SHOWN_ELSEWHERE <= PROMPTS, f"table.js prompts has no heading for {sorted(TS['decisions'] - SHOWN_ELSEWHERE - PROMPTS)}"
COUNTS = check_live_contract(TS)
print(f"check_contract: passed; {COUNTS['ops']} ops, {len(PY_ERRORS)} error codes, {len(PY_DECISIONS)} decision kinds "
      f"({len(PROMPTS)} with a table.js heading), {COUNTS['events']} live event kinds verified against browser/web/types.d.ts")
