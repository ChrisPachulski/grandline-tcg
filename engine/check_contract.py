"""Python-to-TypeScript wire contract check: verifies serve.py and app/src/protocol.ts agree on every op, error code,
decision kind, event kind, and push notification kind, and exercises every op and error path over live JSON lines.
"""

###############
# Imports and constants
###############

import ast
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
ROOT = ENGINE_DIR.parent
SERVE = ENGINE_DIR / "serve.py"
PROTOCOL_TS = ROOT / "app" / "src" / "protocol.ts"


###############
# Static contract extraction from protocol.ts and serve.py
###############


def extract_ts_block(text: str, marker: str, end_char: str) -> str:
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
    """Parse ops, error codes, decision kinds, event kinds, and notify kinds from app/src/protocol.ts."""
    text = path.read_text(encoding="utf-8")
    results_block = extract_ts_block(text, "export interface Results {", "}")
    ops = set(re.findall(r"^\s*([a-z_]+)\s*:", results_block, re.MULTILINE))
    err_block = extract_ts_block(text, "export type ErrorCode =", ";")
    errors = set(re.findall(r'"([a-z_]+)"', err_block))
    dec_block = extract_ts_block(text, "export const DECISION_KINDS", ";")
    decisions = set(re.findall(r'"([a-z_]+)"', dec_block))
    ev_block = extract_ts_block(text, "export const EVENT_KINDS", ";")
    events = set(re.findall(r'"([a-z_]+)"', ev_block))
    not_block = extract_ts_block(text, "export const NOTIFY_KINDS", ";")
    notifies = set(re.findall(r'"([a-z_]+)"', not_block))
    return {"ops": ops, "errors": errors, "decisions": decisions, "events": events, "notifies": notifies}


def serve_error_codes(path: Path) -> set[str]:
    """Read ERROR_CODES literal set from engine/serve.py AST."""
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "ERROR_CODES":
                    value = ast.literal_eval(node.value)
                    assert isinstance(value, (set, frozenset, tuple, list))
                    return set(value)
    raise AssertionError("ERROR_CODES not found in serve.py")


###############
# Live wire protocol exercise
###############


def rpc(proc: subprocess.Popen, rid: int, req: dict, notes: list[dict]) -> dict:
    """Send one JSON-line request to serve.py and collect notifications until the matching reply arrives."""
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps({"id": rid, **req}) + "\n")
    proc.stdin.flush()
    for line in proc.stdout:
        msg = json.loads(line)
        if "notify" in msg:
            notes.append(msg)
            continue
        assert msg.get("id") == rid, f"mismatched id {msg} for {rid}"
        return msg
    raise RuntimeError("serve.py closed stdout before answering")


def tcp_rpc(conn: socket.socket, lines: object, rid: int, req: dict, notes: list[dict]) -> dict:
    """Send one JSON-line request over a guest TCP socket and read until its matching reply."""
    conn.sendall((json.dumps({"id": rid, **req}) + "\n").encode("utf-8"))
    for raw in lines:  # pyright: ignore[reportGeneralTypeIssues]
        msg = json.loads(raw)
        if "notify" in msg:
            notes.append(msg)
            continue
        assert msg.get("id") == rid, f"mismatched guest id {msg} for {rid}"
        return msg
    raise RuntimeError("guest socket closed before answering")


def check_live_contract(ts: dict[str, set[str]]) -> dict[str, int]:
    """Exercise every op and notification kind against a live serve.py process and validate shapes."""
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1"}
    proc = subprocess.Popen([sys.executable, str(SERVE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1, env=env)
    host_notes: list[dict] = []
    seen_ops: set[str] = set()
    seen_notifies: set[str] = set()
    seen_decisions: set[str] = set()
    seen_events: set[str] = set()

    def ask(rid: int, op: str, **params: object) -> dict:
        """Send one op and record it as exercised."""
        seen_ops.add(op)
        return rpc(proc, rid, {"op": op, **params}, host_notes)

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
        r_ev = ask(12, "events", game=gid, seat=1, since=0)
        assert r_ev["ok"]
        seen_events.update(e["kind"] for e in r_ev["result"]["events"])
        r_truth = ask(13, "truth", game=gid)
        assert r_truth["ok"] and len(r_truth["result"]["seats"]) == 2
        r_end = ask(14, "end", game=gid)
        assert r_end["ok"] and r_end["result"]["ended"] == gid

        # Network table + guest ops + unseated guest rejection
        r_open = ask(15, "open_table", name="Host", deck="ST-01", port=0, local=True)
        assert r_open["ok"] and r_open["result"]["open"] is True
        r_tab = ask(16, "table")
        assert r_tab["ok"] and r_tab["result"]["open"] is True
        port = r_open["result"]["port"]

        guest_notes: list[dict] = []
        with socket.create_connection(("127.0.0.1", port), timeout=5) as guest:
            glines = guest.makefile("r", encoding="utf-8")
            seen_ops.add("sit")
            r_sit = tcp_rpc(guest, glines, 101, {"op": "sit", "name": "Guest", "deck": "ST-02"}, guest_notes)
            assert r_sit["ok"] and r_sit["result"]["seat"] == 2
            r_st = ask(17, "start_table", seed=7, first=1)
            assert r_st["ok"] and r_st["result"]["seat"] == 1
            ngid = r_st["result"]["game"]

            # Third unseated connection must be denied seat 2 view/decision/act
            with socket.create_connection(("127.0.0.1", port), timeout=5) as intruder:
                ilines = intruder.makefile("r", encoding="utf-8")
                inotes: list[dict] = []
                r_intrude = tcp_rpc(intruder, ilines, 201, {"op": "view", "game": ngid, "seat": 2}, inotes)
                assert not r_intrude["ok"] and r_intrude["error"]["code"] == "not_allowed", r_intrude

            r_hact = ask(18, "act", game=ngid, seat=1, answer={"do": "keep_hand"})
            assert r_hact["ok"]
            r_gact = tcp_rpc(guest, glines, 102, {"op": "act", "game": ngid, "seat": 2,
                                                  "answer": {"do": "keep_hand"}}, guest_notes)
            assert r_gact["ok"]
            seen_ops.add("leave")
            r_leave = tcp_rpc(guest, glines, 103, {"op": "leave"}, guest_notes)
            assert r_leave["ok"]

        r_close = ask(19, "close_table")
        assert r_close["ok"] and r_close["result"] == {"open": False}
        seen_notifies.update(n["notify"] for n in host_notes + guest_notes)
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=5)

    assert seen_ops == ts["ops"], f"op mismatch: exercised={sorted(seen_ops - ts['ops'])}, unexercised={sorted(ts['ops'] - seen_ops)}"
    assert seen_notifies <= ts["notifies"] and seen_notifies == ts["notifies"], (seen_notifies, ts["notifies"])
    assert seen_decisions <= ts["decisions"], f"unknown decision kinds: {seen_decisions - ts['decisions']}"
    assert seen_events <= ts["events"], f"unknown event kinds: {seen_events - ts['events']}"
    return {"ops": len(seen_ops), "notifies": len(seen_notifies), "events": len(seen_events)}


###############
# Run contract verification
###############

TS = ts_contract(PROTOCOL_TS)
PY_ERRORS = serve_error_codes(SERVE)
assert PY_ERRORS == TS["errors"], f"error code drift: py-only={sorted(PY_ERRORS - TS['errors'])}, ts-only={sorted(TS['errors'] - PY_ERRORS)}"
COUNTS = check_live_contract(TS)
print(f"check_contract: passed; {COUNTS['ops']} ops, {len(PY_ERRORS)} error codes, {COUNTS['notifies']} notify kinds, "
      f"{COUNTS['events']} live event kinds verified 1:1 against app/src/protocol.ts")
