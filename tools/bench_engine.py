"""Benchmark engine/serve.py over its JSON-lines protocol: full client moves (decision, act, view, events) in one
process, single AI decisions at "fast" and "full", scaling across 1-8 processes, and memory per process.
Run: python3 tools/bench_engine.py [--serve PATH] [--games 8] [--seconds-per-phase 6] [--procs 1,2,4,8]
Finishes in under 100 s with defaults. Prints tables, then one final RESULT_JSON line.
"""

###############
# Imports and constants
###############

import argparse
import contextlib
import itertools
import json
import os
import platform
import random
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from typing import IO, TypedDict

DEFAULT_SERVE = Path(__file__).resolve().parents[1] / "engine" / "serve.py"
DEFAULT_GAMES = 8
DEFAULT_SECONDS_PER_PHASE = 6.0
DEFAULT_SEED = 42
DECISION_CAP = 4000
BARRIER_TIMEOUT_SECONDS = 60.0
EXIT_TIMEOUT_SECONDS = 5.0
KILL_TIMEOUT_SECONDS = 3.0


class ServerHandle(TypedDict):
    """Running serve.py child process and its protocol bookkeeping."""

    proc: subprocess.Popen[str]
    ids: Iterator[int]
    stderr_tail: deque[str]
    stderr_thread: threading.Thread


class LatencyStats(TypedDict):
    """Summary percentiles in milliseconds."""

    p50: float | None
    p95: float | None
    max: float | None


class MoveLatencies(TypedDict):
    """Per-operation and total per-move latency percentiles in milliseconds."""

    act: LatencyStats
    view: LatencyStats
    events: LatencyStats
    total: LatencyStats


class GameSlot(TypedDict):
    """Active game tracking state inside one human-move worker."""

    game: str
    seat: int
    steps: int
    seen_seq: dict[int, int]


class HumanWorkerResult(TypedDict):
    """Raw measurements returned by one human-move worker process."""

    decks: list[str]
    moves: int
    games_finished: int
    start_ts: float
    end_ts: float
    act_ms: list[float]
    view_ms: list[float]
    events_ms: list[float]
    total_ms: list[float]
    rss_mb: float | None


class HumanPhaseSummary(TypedDict):
    """Serializable summary for Phase 1."""

    procs: int
    games: int
    moves: int
    games_finished: int
    measure_seconds: float
    phase_seconds: float
    moves_per_sec: float
    latency_ms: MoveLatencies
    rss_mb: float | None


class AiLevelSummary(TypedDict):
    """Serializable summary for one AI level in Phase 2."""

    level: str
    count: int
    games_finished: int
    measure_seconds: float
    phase_seconds: float
    latency_ms: LatencyStats
    rss_mb: float | None


class ScalingRow(TypedDict):
    """Serializable summary for one process count P in Phase 3."""

    procs: int
    games_per_proc: int
    total_moves: int
    games_finished: int
    measure_seconds: float
    phase_seconds: float
    total_moves_per_sec: float
    speedup: float
    latency_ms: MoveLatencies
    rss_mb_per_proc: list[float | None]
    rss_mb_total: float | None
    rss_mb_avg: float | None
    rss_mb_max: float | None


class Config(TypedDict):
    """Parsed benchmark CLI configuration."""

    serve_path: Path
    games: int
    seconds_per_phase: float
    seed: int
    procs: list[int]


###############
# Process and protocol helpers
###############


def drain_stderr(stream: IO[str], tail: deque[str]) -> None:
    """Drain a child's stderr into a bounded buffer so pipe writes never block."""
    with contextlib.suppress(OSError, ValueError):
        for line in stream:
            tail.append(line.rstrip("\n"))


def open_server(serve_path: Path) -> ServerHandle:
    """Start serve.py as a child process with GRANDLINE_SKIP_CHECKS=1."""
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1"}
    proc = subprocess.Popen(
        [sys.executable, str(serve_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        env=env,
    )
    assert proc.stderr is not None
    tail: deque[str] = deque(maxlen=40)
    thread = threading.Thread(target=drain_stderr, args=(proc.stderr, tail), daemon=True)
    thread.start()
    return {"proc": proc, "ids": itertools.count(1), "stderr_tail": tail, "stderr_thread": thread}


def close_server(handle: ServerHandle) -> int:
    """Close stdin to stop serve.py cleanly, terminating or killing if it hangs."""
    proc = handle["proc"]
    if proc.stdin is not None and not proc.stdin.closed:
        with contextlib.suppress(OSError, ValueError):
            proc.stdin.close()
    try:
        rc = proc.wait(timeout=EXIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            rc = proc.wait(timeout=KILL_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait(timeout=KILL_TIMEOUT_SECONDS)
    handle["stderr_thread"].join(timeout=1.0)
    for stream in (proc.stdout, proc.stderr):
        if stream is not None and not stream.closed:
            with contextlib.suppress(OSError, ValueError):
                stream.close()
    return rc


def call(handle: ServerHandle, op: str, **params: object) -> dict:
    """Send one JSON-lines request and read its matching reply."""
    proc = handle["proc"]
    assert proc.stdin is not None and proc.stdout is not None
    rid = next(handle["ids"])
    payload = json.dumps({"id": rid, "op": op, **params}, separators=(",", ":"))
    proc.stdin.write(payload + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        stderr_excerpt = "\n".join(handle["stderr_tail"])
        detail = f"\nstderr:\n{stderr_excerpt}" if stderr_excerpt else ""
        raise RuntimeError(f"serve.py closed stdout during op={op!r} (exit {proc.poll()}){detail}")
    rep = json.loads(line)
    if rep.get("id") != rid:
        raise RuntimeError(f"reply id {rep.get('id')!r} did not match request id {rid!r}")
    return rep


def result(rep: dict) -> dict:
    """Unwrap a successful protocol reply or raise on protocol error."""
    if not rep.get("ok"):
        err = rep.get("error") or {}
        raise RuntimeError(f"protocol error {err.get('code')}: {err.get('message')}")
    return rep["result"]


def read_rss_mb(pid: int) -> float | None:
    """Read resident set size for pid via `ps -o rss= -p <pid>`, in MB (MiB)."""
    proc = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=False)
    text = proc.stdout.strip()
    if proc.returncode != 0 or not text:
        return None
    try:
        kib = int(text.splitlines()[-1].strip())
    except ValueError:
        return None
    return round(kib / 1024.0, 2)


def get_loadavg() -> list[float] | None:
    """Return 1/5/15-minute load averages rounded to 2 decimals, or None if unavailable."""
    try:
        return [round(v, 2) for v in os.getloadavg()]
    except (AttributeError, OSError):
        return None


###############
# Statistics and deck helpers
###############


def percentile(values: list[float], pct: float) -> float | None:
    """Linearly interpolated percentile (0..100), or None when values is empty."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (pct / 100.0)
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    frac = pos - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def summarize_latencies(values: list[float]) -> LatencyStats:
    """Compute p50, p95, and max latency in milliseconds."""
    if not values:
        return {"p50": None, "p95": None, "max": None}
    p50 = percentile(values, 50.0)
    p95 = percentile(values, 95.0)
    return {
        "p50": round(p50, 3) if p50 is not None else None,
        "p95": round(p95, 3) if p95 is not None else None,
        "max": round(max(values), 3),
    }


def summarize_move_latencies(
    act_ms: list[float], view_ms: list[float], events_ms: list[float], total_ms: list[float]
) -> MoveLatencies:
    """Compute p50, p95, and max for act, view, events, and total per move."""
    return {
        "act": summarize_latencies(act_ms),
        "view": summarize_latencies(view_ms),
        "events": summarize_latencies(events_ms),
        "total": summarize_latencies(total_ms),
    }


def fetch_starter_decks(handle: ServerHandle) -> list[str]:
    """Ask serve.py for its starter deck ids via the decks op."""
    decks = result(call(handle, "decks"))["decks"]
    ids = [str(d["id"]) for d in decks]
    if not ids:
        raise RuntimeError("serve.py returned no decks from 'decks' op")
    return ids


def deck_pair(deck_ids: list[str], index: int) -> list[str]:
    """Pick two starter deck ids, alternating seat assignments across games."""
    if len(deck_ids) == 1:
        return [deck_ids[0], deck_ids[0]]
    first = deck_ids[index % len(deck_ids)]
    second = deck_ids[(index + 1) % len(deck_ids)]
    return [first, second]


def start_game(handle: ServerHandle, decks: list[str], seats: list[str], seed: int) -> tuple[str, int]:
    """Start one game with the given decks, seats, and deterministic seed; return (game_id, first_seat)."""
    rep = result(call(handle, "start", decks=decks, seats=seats, seed=seed, first=(seed % 2) + 1))
    first_seat = rep.get("first_seat")
    return str(rep["game"]), int(first_seat) if isinstance(first_seat, int) else 1


def replace_finished_game(
    handle: ServerHandle, slot: GameSlot, decks: list[str], game_counter: int, seeds: Iterator[int]
) -> int:
    """End the current game in slot, start a replacement game, and return the next game_counter."""
    result(call(handle, "end", game=slot["game"]))
    new_gid, new_seat = start_game(handle, deck_pair(decks, game_counter), ["human", "human"], next(seeds))
    slot["game"] = new_gid
    slot["seat"] = new_seat
    slot["steps"] = 0
    slot["seen_seq"] = {1: 0, 2: 0}
    return game_counter + 1


###############
# Phase 1: Human-move throughput (one process)
###############


def run_human_worker(
    serve_path: Path,
    deck_ids: list[str] | None,
    games: int,
    seconds: float,
    seed: int,
    barrier: threading.Barrier | None = None,
    stop_event: threading.Event | None = None,
) -> HumanWorkerResult:
    """Drive G concurrent human-vs-human games in one serve.py child until the time budget."""
    handle = open_server(serve_path)
    try:
        result(call(handle, "hello"))
        decks = deck_ids if deck_ids is not None else fetch_starter_decks(handle)
        rng = random.Random(seed)
        seeds = itertools.count(seed)
        game_counter = 0
        slots: list[GameSlot] = []
        for _ in range(games):
            gid, first_seat = start_game(handle, deck_pair(decks, game_counter), ["human", "human"], next(seeds))
            game_counter += 1
            slots.append({"game": gid, "seat": first_seat, "steps": 0, "seen_seq": {1: 0, 2: 0}})

        if barrier is not None:
            barrier.wait(timeout=BARRIER_TIMEOUT_SECONDS)

        start_ts = time.perf_counter()
        deadline = start_ts + seconds
        act_ms: list[float] = []
        view_ms: list[float] = []
        events_ms: list[float] = []
        total_ms: list[float] = []
        games_finished = 0
        slot_idx = 0

        while time.perf_counter() < deadline and not (stop_event is not None and stop_event.is_set()):
            slot = slots[slot_idx]
            slot_idx = (slot_idx + 1) % games
            gid = slot["game"]
            seat = slot["seat"]
            steps = slot["steps"]

            move_t0 = time.perf_counter()
            dec = result(call(handle, "decision", game=gid, seat=seat))
            if dec["kind"] == "game_over" or steps >= DECISION_CAP:
                if dec["kind"] == "game_over":
                    games_finished += 1
                game_counter = replace_finished_game(handle, slot, decks, game_counter, seeds)
                continue

            if not dec["yours"]:
                seat = int(dec["deciding_seat"])
                slot["seat"] = seat
                dec = result(call(handle, "decision", game=gid, seat=seat))
                if dec["kind"] == "game_over":
                    games_finished += 1
                    game_counter = replace_finished_game(handle, slot, decks, game_counter, seeds)
                    continue

            choices = dec.get("choices") or []
            if not choices:
                raise RuntimeError(f"decision {dec.get('decision')} kind={dec.get('kind')!r} offered no choices")
            choice_n = rng.choice(choices)["n"]

            t_act0 = time.perf_counter()
            result(call(handle, "act", game=gid, seat=seat, choice=choice_n, decision=dec["decision"]))
            act_dt = (time.perf_counter() - t_act0) * 1000.0

            t_view0 = time.perf_counter()
            result(call(handle, "view", game=gid, seat=seat))
            view_dt = (time.perf_counter() - t_view0) * 1000.0

            t_events0 = time.perf_counter()
            ev_rep = result(call(handle, "events", game=gid, seat=seat, since=slot["seen_seq"][seat]))
            events_dt = (time.perf_counter() - t_events0) * 1000.0
            slot["seen_seq"][seat] = int(ev_rep["seq"])

            total_dt = (time.perf_counter() - move_t0) * 1000.0
            act_ms.append(act_dt)
            view_ms.append(view_dt)
            events_ms.append(events_dt)
            total_ms.append(total_dt)
            slot["steps"] = steps + 1

        end_ts = time.perf_counter()
        rss_mb = read_rss_mb(handle["proc"].pid)
        return {
            "decks": decks,
            "moves": len(total_ms),
            "games_finished": games_finished,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "act_ms": act_ms,
            "view_ms": view_ms,
            "events_ms": events_ms,
            "total_ms": total_ms,
            "rss_mb": rss_mb,
        }
    finally:
        close_server(handle)


def run_phase_human_single(
    serve_path: Path, games: int, seconds: float, seed: int
) -> tuple[HumanPhaseSummary, list[str]]:
    """Run Phase 1 (one serve.py process, G human-vs-human games) and discover starter decks."""
    phase_t0 = time.perf_counter()
    raw = run_human_worker(serve_path, None, games, seconds, seed)
    phase_seconds = time.perf_counter() - phase_t0
    measure_seconds = max(raw["end_ts"] - raw["start_ts"], 1e-9)
    summary: HumanPhaseSummary = {
        "procs": 1,
        "games": games,
        "moves": raw["moves"],
        "games_finished": raw["games_finished"],
        "measure_seconds": round(measure_seconds, 3),
        "phase_seconds": round(phase_seconds, 3),
        "moves_per_sec": round(raw["moves"] / measure_seconds, 2),
        "latency_ms": summarize_move_latencies(raw["act_ms"], raw["view_ms"], raw["events_ms"], raw["total_ms"]),
        "rss_mb": raw["rss_mb"],
    }
    return summary, raw["decks"]


###############
# Phase 2: AI decision time (fast and full)
###############


def run_phase_ai_level(serve_path: Path, deck_ids: list[str], level: str, seconds: float, seed: int) -> AiLevelSummary:
    """Time single `ai` requests (repeat=false) at one AI level in AI-vs-AI games."""
    phase_t0 = time.perf_counter()
    handle = open_server(serve_path)
    try:
        result(call(handle, "hello"))
        seeds = itertools.count(seed)
        game_counter = 0
        gid, _ = start_game(handle, deck_pair(deck_ids, game_counter), ["ai", "ai"], next(seeds))
        game_counter += 1
        steps = 0
        games_finished = 0
        latencies_ms: list[float] = []

        start_ts = time.perf_counter()
        deadline = start_ts + seconds
        while time.perf_counter() < deadline:
            t0 = time.perf_counter()
            rep = result(call(handle, "ai", game=gid, repeat=False, level=level))
            dt_ms = (time.perf_counter() - t0) * 1000.0
            played = int(rep["played"])
            if played > 0:
                latencies_ms.append(dt_ms)
                steps += played
            if rep["game_over"] or steps >= DECISION_CAP:
                result(call(handle, "end", game=gid))
                if rep["game_over"]:
                    games_finished += 1
                gid, _ = start_game(handle, deck_pair(deck_ids, game_counter), ["ai", "ai"], next(seeds))
                game_counter += 1
                steps = 0

        end_ts = time.perf_counter()
        rss_mb = read_rss_mb(handle["proc"].pid)
    finally:
        close_server(handle)

    phase_seconds = time.perf_counter() - phase_t0
    measure_seconds = max(end_ts - start_ts, 1e-9)
    return {
        "level": level,
        "count": len(latencies_ms),
        "games_finished": games_finished,
        "measure_seconds": round(measure_seconds, 3),
        "phase_seconds": round(phase_seconds, 3),
        "latency_ms": summarize_latencies(latencies_ms),
        "rss_mb": rss_mb,
    }


###############
# Phase 3: Multi-process scaling
###############


def run_scaling_step(
    serve_path: Path, deck_ids: list[str], procs: int, games: int, seconds: float, base_seed: int
) -> ScalingRow:
    """Run Phase 1 concurrently across P serve.py processes, one driver thread per process."""
    phase_t0 = time.perf_counter()
    barrier = threading.Barrier(procs)
    stop_event = threading.Event()
    outputs: list[HumanWorkerResult | None] = [None] * procs
    errors: list[BaseException | None] = [None] * procs

    def target(idx: int) -> None:
        """Thread entrypoint for worker idx; aborts the barrier on failure."""
        try:
            outputs[idx] = run_human_worker(
                serve_path,
                deck_ids,
                games,
                seconds,
                base_seed + idx * 10000,
                barrier=barrier,
                stop_event=stop_event,
            )
        except Exception as err:  # noqa: BLE001 - any worker failure must abort the barrier; re-raised after join
            errors[idx] = err
            stop_event.set()
            barrier.abort()

    threads = [threading.Thread(target=target, args=(i,)) for i in range(procs)]
    for t in threads:
        t.start()
    try:
        for t in threads:
            t.join()
    except BaseException:
        stop_event.set()
        barrier.abort()
        for t in threads:
            t.join()
        raise

    primary_err = next((e for e in errors if e is not None and not isinstance(e, threading.BrokenBarrierError)), None)
    if primary_err is not None:
        raise primary_err
    fallback_err = next((e for e in errors if e is not None), None)
    if fallback_err is not None:
        raise fallback_err

    completed = [o for o in outputs if o is not None]
    assert len(completed) == procs
    phase_seconds = time.perf_counter() - phase_t0
    wall_start = min(o["start_ts"] for o in completed)
    wall_end = max(o["end_ts"] for o in completed)
    measure_seconds = max(wall_end - wall_start, 1e-9)
    total_moves = sum(o["moves"] for o in completed)
    games_finished = sum(o["games_finished"] for o in completed)
    all_act = [ms for o in completed for ms in o["act_ms"]]
    all_view = [ms for o in completed for ms in o["view_ms"]]
    all_events = [ms for o in completed for ms in o["events_ms"]]
    all_total = [ms for o in completed for ms in o["total_ms"]]
    rss_per_proc = [o["rss_mb"] for o in completed]
    valid_rss = [r for r in rss_per_proc if r is not None]

    return {
        "procs": procs,
        "games_per_proc": games,
        "total_moves": total_moves,
        "games_finished": games_finished,
        "measure_seconds": round(measure_seconds, 3),
        "phase_seconds": round(phase_seconds, 3),
        "total_moves_per_sec": round(total_moves / measure_seconds, 2),
        "speedup": 0.0,
        "latency_ms": summarize_move_latencies(all_act, all_view, all_events, all_total),
        "rss_mb_per_proc": rss_per_proc,
        "rss_mb_total": round(sum(valid_rss), 2) if valid_rss else None,
        "rss_mb_avg": round(sum(valid_rss) / len(valid_rss), 2) if valid_rss else None,
        "rss_mb_max": round(max(valid_rss), 2) if valid_rss else None,
    }


def run_phase_scaling(
    serve_path: Path,
    deck_ids: list[str],
    proc_counts: list[int],
    games: int,
    seconds: float,
    seed: int,
    fallback_p1_mps: float,
) -> tuple[list[ScalingRow], float]:
    """Run scaling across every process count P and compute speedups over P=1."""
    t0 = time.perf_counter()
    rows = [
        run_scaling_step(serve_path, deck_ids, p, games, seconds, seed + 100000 * (idx + 1))
        for idx, p in enumerate(proc_counts)
    ]
    p1_row = next((r for r in rows if r["procs"] == 1), None)
    base_mps = p1_row["total_moves_per_sec"] if p1_row is not None else fallback_p1_mps
    for row in rows:
        row["speedup"] = round(row["total_moves_per_sec"] / base_mps, 2) if base_mps > 0 else 0.0
    return rows, time.perf_counter() - t0


###############
# CLI, orchestration, and reporting
###############


def default_proc_counts() -> list[int]:
    """Default scaling levels: 1, 2, 4, and os.cpu_count() capped at 8."""
    cap = min(os.cpu_count() or 1, 8)
    return sorted({1, 2, 4, cap})


def parse_args(argv: list[str]) -> Config:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(description="Benchmark Grandline's engine/serve.py over JSON lines.")
    parser.add_argument(
        "--serve",
        type=Path,
        default=DEFAULT_SERVE,
        help=f"Path to serve.py (default: {DEFAULT_SERVE})",
    )
    parser.add_argument("--games", type=int, default=DEFAULT_GAMES, help="Concurrent games per process (default 8)")
    parser.add_argument(
        "--seconds-per-phase",
        type=float,
        default=DEFAULT_SECONDS_PER_PHASE,
        help=f"Time budget in seconds for each timed run (default {DEFAULT_SECONDS_PER_PHASE})",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Base deterministic RNG seed (default 42)")
    parser.add_argument(
        "--procs",
        type=str,
        default=None,
        help="Comma-separated process counts for scaling (default: 1,2,4,min(cpus,8))",
    )
    ns = parser.parse_args(argv)
    if ns.games < 1:
        parser.error("--games must be >= 1")
    if ns.seconds_per_phase <= 0:
        parser.error("--seconds-per-phase must be > 0")
    if not ns.serve.is_file():
        parser.error(f"--serve file does not exist: {ns.serve}")
    if ns.procs is None:
        procs = default_proc_counts()
    else:
        try:
            procs = sorted({int(part.strip()) for part in ns.procs.split(",") if part.strip()})
        except ValueError:
            parser.error("--procs must be a comma-separated list of integers")
        if not procs or any(p < 1 for p in procs):
            parser.error("--procs entries must all be >= 1")
    return {
        "serve_path": ns.serve.resolve(),
        "games": ns.games,
        "seconds_per_phase": ns.seconds_per_phase,
        "seed": ns.seed,
        "procs": procs,
    }


def fmt_num(value: float | None, width: int = 7, decimals: int = 2) -> str:
    """Format an optional float right-aligned, or 'n/a' when None."""
    if value is None:
        return f"{'n/a':>{width}}"
    return f"{value:>{width}.{decimals}f}"


def fmt_triplet(stats: LatencyStats) -> str:
    """Format p50 / p95 / max milliseconds in a fixed-width 25-char column."""
    return f"{fmt_num(stats['p50'], 6)} / {fmt_num(stats['p95'], 6)} / {fmt_num(stats['max'], 7)}"


def fmt_load(values: list[float] | None) -> str:
    """Format a 3-tuple loadavg list for display."""
    return ", ".join(f"{v:.2f}" for v in values) if values is not None else "n/a"


def run_benchmark(cfg: Config) -> dict:
    """Run all benchmark phases and return the complete structured report."""
    total_t0 = time.perf_counter()
    load_start = get_loadavg()

    human_single, deck_ids = run_phase_human_single(
        cfg["serve_path"], cfg["games"], cfg["seconds_per_phase"], cfg["seed"]
    )
    ai_fast = run_phase_ai_level(cfg["serve_path"], deck_ids, "fast", cfg["seconds_per_phase"], cfg["seed"] + 50000)
    ai_full = run_phase_ai_level(cfg["serve_path"], deck_ids, "full", cfg["seconds_per_phase"], cfg["seed"] + 60000)
    scaling_rows, scaling_seconds = run_phase_scaling(
        cfg["serve_path"],
        deck_ids,
        cfg["procs"],
        cfg["games"],
        cfg["seconds_per_phase"],
        cfg["seed"],
        human_single["moves_per_sec"],
    )

    total_seconds = time.perf_counter() - total_t0
    load_end = get_loadavg()

    return {
        "context": {
            "python_version": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "loadavg_start": load_start,
            "loadavg_end": load_end,
            "serve_path": str(cfg["serve_path"]),
            "decks": deck_ids,
            "games_per_proc": cfg["games"],
            "seconds_per_phase": cfg["seconds_per_phase"],
            "seed": cfg["seed"],
            "procs": cfg["procs"],
            "phase_seconds": {
                "human_single": human_single["phase_seconds"],
                "ai_fast": ai_fast["phase_seconds"],
                "ai_full": ai_full["phase_seconds"],
                "scaling": round(scaling_seconds, 3),
                "total": round(total_seconds, 3),
            },
        },
        "human_single": human_single,
        "ai": {"fast": ai_fast, "full": ai_full},
        "scaling": scaling_rows,
    }


def print_report(report: dict) -> None:
    """Print compact human-readable tables followed by one final RESULT_JSON line."""
    ctx = report["context"]
    h1 = report["human_single"]
    h1_lat = h1["latency_ms"]

    print("Grandline Engine Benchmark")
    print(
        f"Python {ctx['python_version']} | CPUs: {ctx['cpu_count']} | "
        f"Load start: {fmt_load(ctx['loadavg_start'])} | Load end: {fmt_load(ctx['loadavg_end'])}"
    )
    print(
        f"Serve: {ctx['serve_path']} | Decks: {', '.join(ctx['decks'])} | "
        f"Games/proc: {ctx['games_per_proc']} | Budget/run: {ctx['seconds_per_phase']}s"
    )
    print()

    print(f"Phase 1: Human-move throughput (1 proc, {h1['games']} games; full move = decision + act + view + events)")
    print("   Moves   Moves/s   Games   RSS MB   Phase s")
    print(
        f"{h1['moves']:>8} {h1['moves_per_sec']:>9.2f} {h1['games_finished']:>7} "
        f"{fmt_num(h1['rss_mb'], 8)} {h1['phase_seconds']:>9.2f}"
    )
    print("  Op         p50 ms   p95 ms   max ms")
    for op_name in ("act", "view", "events", "total"):
        st = h1_lat[op_name]
        print(f"  {op_name:<8} {fmt_num(st['p50'], 8)} {fmt_num(st['p95'], 8)} {fmt_num(st['max'], 8)}")
    print()

    print("Phase 2: AI decision time (AI vs AI, repeat=false)")
    print("  Level   Count   Games   p50 ms   p95 ms   max ms   RSS MB   Phase s")
    for level in ("fast", "full"):
        row = report["ai"][level]
        lat = row["latency_ms"]
        print(
            f"  {row['level']:<5} {row['count']:>7} {row['games_finished']:>7} "
            f"{fmt_num(lat['p50'], 8)} {fmt_num(lat['p95'], 8)} {fmt_num(lat['max'], 8)} "
            f"{fmt_num(row['rss_mb'], 8)} {row['phase_seconds']:>9.2f}"
        )
    print()

    print(f"Phase 3: Scaling (human-move throughput, {ctx['games_per_proc']} games/proc; full moves)")
    print("  Procs    Moves   Moves/s   Speedup   RSS avg   RSS max   Phase s")
    for row in report["scaling"]:
        print(
            f"{row['procs']:>7} {row['total_moves']:>8} {row['total_moves_per_sec']:>9.2f} "
            f"{row['speedup']:>8.2f}x {fmt_num(row['rss_mb_avg'], 9)} {fmt_num(row['rss_mb_max'], 9)} "
            f"{row['phase_seconds']:>9.2f}"
        )
    print("  Latency per P (ms):")
    print(
        f"  {'Procs':>5}  {'act (p50/p95/max)':>25}  {'view (p50/p95/max)':>25}  "
        f"{'events (p50/p95/max)':>25}  {'total (p50/p95/max)':>25}"
    )
    for row in report["scaling"]:
        lat = row["latency_ms"]
        print(
            f"{row['procs']:>7}  {fmt_triplet(lat['act'])}  {fmt_triplet(lat['view'])}  "
            f"{fmt_triplet(lat['events'])}  {fmt_triplet(lat['total'])}"
        )
    print("  Child RSS (MB):")
    for row in report["scaling"]:
        rss_vals = ", ".join(f"{r:.1f}" if r is not None else "n/a" for r in row["rss_mb_per_proc"])
        print(f"    P={row['procs']}: [{rss_vals}]")
    print()

    ps = ctx["phase_seconds"]
    print(
        f"Phase times (s): human={ps['human_single']:.2f}, ai_fast={ps['ai_fast']:.2f}, "
        f"ai_full={ps['ai_full']:.2f}, scaling={ps['scaling']:.2f}, total={ps['total']:.2f}"
    )
    print("RESULT_JSON: " + json.dumps(report, separators=(",", ":")))


###############
# Entrypoint
###############

CONFIG = parse_args(sys.argv[1:])
REPORT = run_benchmark(CONFIG)
print_report(REPORT)
