"""Concurrent stress and safety-invariant test for serve.py's network table protocol (docs/formal/NetworkTable.tla):
proves single-guest exclusion under simultaneous sit races, zero data or notification leaks to unseated sockets,
mid-game guest disconnect and reconnect recovery, stale-decision rejection, and clean close_table teardown.
"""

###############
# Imports and constants
###############

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
SERVE = ENGINE_DIR / "serve.py"


###############
# Wire helpers
###############


def host_rpc(proc: subprocess.Popen, rid: int, req: dict, notes: list[dict]) -> dict:
    """Send one host request over stdin/stdout and buffer push notifications."""
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps({"id": rid, **req}) + "\n")
    proc.stdin.flush()
    for line in proc.stdout:
        msg = json.loads(line)
        if "notify" in msg:
            notes.append(msg)
            continue
        assert msg.get("id") == rid, f"host reply mismatch: {msg}"
        return msg
    raise RuntimeError("serve.py closed stdout")


def guest_rpc(conn: socket.socket, lines: object, rid: int, req: dict, notes: list[dict]) -> dict:
    """Send one guest request over TCP and buffer push notifications."""
    conn.sendall((json.dumps({"id": rid, **req}) + "\n").encode("utf-8"))
    for raw in lines:  # pyright: ignore[reportGeneralTypeIssues]
        msg = json.loads(raw)
        if "notify" in msg:
            notes.append(msg)
            continue
        assert msg.get("id") == rid, f"guest reply mismatch: {msg}"
        return msg
    raise RuntimeError("guest socket closed before reply")


###############
# Stress scenarios matching NetworkTable.tla invariants
###############


def run_stress() -> dict[str, int]:
    """Run simultaneous sit races, unseated intrusion checks, disconnect/reconnect, and close teardown."""
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1"}
    proc = subprocess.Popen([sys.executable, str(SERVE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, bufsize=1, env=env)
    host_notes: list[dict] = []
    try:
        opened = host_rpc(proc, 1, {"op": "open_table", "name": "Host", "deck": "ST-01", "port": 0, "local": True},
                          host_notes)
        assert opened["ok"], opened
        port = opened["result"]["port"]

        # 1. Simultaneous sit race between 4 competing sockets: AtMostOneSeatedGuest
        race_results: list[tuple[int, dict, socket.socket, object, list[dict]]] = []
        race_lock = threading.Lock()
        barrier = threading.Barrier(4)

        def racer(idx: int) -> None:
            """Connect and race to call sit at the exact same instant."""
            sock = socket.create_connection(("127.0.0.1", port), timeout=5)
            lines = sock.makefile("r", encoding="utf-8")
            notes: list[dict] = []
            barrier.wait()
            rep = guest_rpc(sock, lines, 100 + idx, {"op": "sit", "name": f"Racer{idx}", "deck": "ST-02"}, notes)
            with race_lock:
                race_results.append((idx, rep, sock, lines, notes))

        threads = [threading.Thread(target=racer, args=(i,)) for i in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=10)

        winners = [r for r in race_results if r[1]["ok"]]
        losers = [r for r in race_results if not r[1]["ok"]]
        assert len(winners) == 1 and len(losers) == 3, f"sit race violated single-guest exclusion: {[(r[0], r[1]) for r in race_results]}"
        assert all(r[1]["error"]["code"] == "not_allowed" for r in losers), losers
        _, _, guest_sock, guest_lines, guest_notes = winners[0]
        _, _, intruder_sock, intruder_lines, intruder_notes = losers[0]
        for _, _, sock, _, _ in losers[1:]:
            sock.close()

        # 2. Start table and verify unseated socket is rejected on every seat op and hears zero game notifications
        started = host_rpc(proc, 2, {"op": "start_table", "seed": 23, "first": 1}, host_notes)
        assert started["ok"], started
        gid = started["result"]["game"]

        for idx, op_req in enumerate((
            {"op": "view", "game": gid, "seat": 2},
            {"op": "decision", "game": gid, "seat": 2},
            {"op": "act", "game": gid, "seat": 2, "answer": {"do": "keep_hand"}},
            {"op": "events", "game": gid, "seat": 2, "since": 0},
            {"op": "truth", "game": gid},
            {"op": "start", "decks": ["ST-01", "ST-02"]},
        ), start=200):
            rep = guest_rpc(intruder_sock, intruder_lines, idx, op_req, intruder_notes)
            assert not rep["ok"] and rep["error"]["code"] == "not_allowed", (op_req, rep)
        assert not any(n.get("notify") in ("started", "changed") for n in intruder_notes), (
            f"unseated intruder received game notification: {intruder_notes}")
        intruder_sock.close()

        # 3. Host plays seat 1 mulligan; seated guest attempts stale/wrong-seat actions then plays seat 2
        assert host_rpc(proc, 3, {"op": "act", "game": gid, "seat": 1, "answer": {"do": "keep_hand"}}, host_notes)["ok"]
        bad_seat = guest_rpc(guest_sock, guest_lines, 301, {"op": "act", "game": gid, "seat": 1,
                                                            "answer": {"do": "keep_hand"}}, guest_notes)
        assert not bad_seat["ok"] and bad_seat["error"]["code"] == "not_allowed", bad_seat
        stale = guest_rpc(guest_sock, guest_lines, 302, {"op": "act", "game": gid, "seat": 2, "decision": 0,
                                                         "answer": {"do": "keep_hand"}}, guest_notes)
        assert not stale["ok"] and stale["error"]["code"] == "stale_decision", stale

        # 4. Abrupt guest TCP disconnect mid-game, then reconnect and resume the exact same game
        guest_sock.shutdown(socket.SHUT_RDWR)
        guest_lines.close()  # pyright: ignore[reportAttributeAccessIssue]
        guest_sock.close()
        time.sleep(0.1)
        tab_mid = host_rpc(proc, 4, {"op": "table"}, host_notes)
        assert tab_mid["ok"] and tab_mid["result"]["guest"]["connected"] is False, tab_mid
        assert tab_mid["result"]["game"] == gid, tab_mid

        with socket.create_connection(("127.0.0.1", port), timeout=5) as resumed:
            rlines = resumed.makefile("r", encoding="utf-8")
            rnotes: list[dict] = []
            resat = guest_rpc(resumed, rlines, 401, {"op": "sit", "name": "GuestBack"}, rnotes)
            assert resat["ok"] and resat["result"]["game"] == gid and resat["result"]["seat"] == 2, resat
            kept = guest_rpc(resumed, rlines, 402, {"op": "act", "game": gid, "seat": 2,
                                                    "answer": {"do": "keep_hand"}}, rnotes)
            assert kept["ok"], kept
            dec = host_rpc(proc, 5, {"op": "decision", "game": gid, "seat": 1}, host_notes)
            assert dec["ok"] and dec["result"]["kind"] == "main", dec

            # 5. Close table cleanly tears down active game and closes guest socket
            closed = host_rpc(proc, 6, {"op": "close_table"}, host_notes)
            assert closed["ok"] and closed["result"] == {"open": False}, closed
            final_note = json.loads(rlines.readline())
            assert final_note == {"notify": "table", "table": {"open": False}}, final_note
            assert rlines.readline() == "", "guest socket stayed open after close_table"

        assert host_rpc(proc, 7, {"op": "view", "game": gid, "seat": 1}, host_notes)["error"]["code"] == "no_game"
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait(timeout=5)
    return {"racers": 4, "intrusion_checks": 6}


###############
# Run stress verification
###############

SUMMARY = run_stress()
print(f"check_network_table: passed; {SUMMARY['racers']}-way sit race, {SUMMARY['intrusion_checks']} unseated "
      f"intrusion checks, mid-game disconnect/reconnect recovery, and close_table teardown verified")
