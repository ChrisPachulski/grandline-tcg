"""Mutation testing gate for core engine rules and serve.py seat masking and guards: copies engine/ into isolated temp
directories, first runs every check command on the unmutated copy (each must pass), then injects targeted high-severity
mutants into core.py, game.py and serve.py, runs the relevant check against each mutant in parallel, and asserts every
mutant is killed by a failing check (a run that dies on an import or syntax error does not count).
"""

###############
# Imports and constants
###############

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
DATA_DIRS = ("cards", "data")  # read-only data directories symlinked into mutant sandboxes
# engine2 modules are imported as the package, never run as files: a file run puts engine2/ first on sys.path, where
# engine2/types.py hides the standard library's types module. Importing with checks on runs each module's self-check.
CORE_CHECK = ("-c", "import engine2.core")
GAME_CHECK = ("-c", "import engine2.game")
LEAK_CHECK = ("check_leaks.py", "2", "3", "4", "engine")  # seeds 2 to 4: an unasked Counter Step, Life card and a kept id
BOARD_CHECK = ("check_leaks.py", "1", "1", "1", "boards")
BROKEN = re.compile(r"^(ImportError|ModuleNotFoundError|SyntaxError|IndentationError|TabError)\b", re.MULTILINE)
WHERE = re.compile(r'^\s*File "([^"]+)", line (\d+)', re.MULTILINE)

# (name, relative_file, target_substring, mutant_substring, check_args (run with cwd at the sandbox engine/),
# skip_checks_env)
MUTANTS: tuple[tuple[str, str, str, str, tuple[str, ...], str], ...] = (
    ("core_don_power", "engine2/core.py",
     'total += 1000 * len(obj["attached_don"])',
     'total += 0 * len(obj["attached_don"])',
     CORE_CHECK, "0"),
    ("core_queue_priority", "engine2/core.py",
     'return min(oldest, key=lambda s: (oldest[s], s != state["active"]))',
     'return min(oldest, key=lambda s: (oldest[s], s == state["active"]))',
     CORE_CHECK, "0"),
    ("core_deck_out_disabled", "engine2/core.py",
     'lost.setdefault(seat, "deck_out")',
     "pass",
     CORE_CHECK, "0"),
    ("game_is_legal_bypass", "engine2/game.py",
     "return action in legal_actions(state, seat)",
     "return True",
     GAME_CHECK, "0"),
    ("serve_visible_leak", "serve.py",
     'return (zone in PUBLIC_ZONES or (zone == "hand" and seat == viewer)',
     'return (True or zone in PUBLIC_ZONES or (zone == "hand" and seat == viewer)',
     ("serve.py",), "0"),
    ("serve_moved_leak", "serve.py",
     'out = {"id": pid(g, viewer, e["iid"]), "number": e["num"]} if seen else None',
     'out = {"id": pid(g, viewer, e["iid"]), "number": e["num"]}',
     ("selfplay.py", "1", "fast", "starter"), "1"),
    ("serve_stale_decision_bypass", "serve.py",
     'if "decision" in req and req["decision"] != g["step"]:',
     "if False:",
     ("selfplay.py", "0", "fast", "fuzz"), "1"),
    # The leaks the paired-game check found, each put back: it must fail on every one.
    ("serve_seed_in_first_event", "serve.py",
     'began = {"kind": "game_started", "seats": seats,',
     'began = {"kind": "game_started", "seed": seed, "seats": seats,',
     LEAK_CHECK, "1"),
    ("game_counter_step_skipped", "engine2/game.py",
     'or (core.sealed(state, core.other(battle["seat"]))',
     "or (False",
     LEAK_CHECK, "1"),
    ("core_life_card_not_asked", "engine2/core.py",
     "elif usable or (sealed(state, seat) and (not",
     "elif usable or (False and (not",
     LEAK_CHECK, "1"),
    ("serve_card_keeps_id_out_of_sight", "serve.py",
     'if g["state"].get("sealed") and iid in g["ids"][viewer]:',
     'if False and iid in g["ids"][viewer]:',
     LEAK_CHECK, "1"),
    ("core_sixth_character_not_shown", "engine2/core.py",
     'if key not in f["answers"] and sealed(state, seat) and src in SECRET_ZONES:',
     "if False:",
     ("check_leaks.py", "930134", "1", "4", "engine"), "1"),
    ("serve_battle_names_a_card_out_of_sight", "serve.py",
     '"target": table_id(g, viewer, battle["target"]),',
     '"target": pid(g, viewer, battle["target"]),',
     ("check_leaks.py", "20450", "1", "4", "engine"), "1"),
    ("serve_unseen_option_under_card_id", "serve.py",
     "return blind_handles(g).get(iid) or pid(g, viewer, iid)",
     "return pid(g, viewer, iid)",
     ("check_leaks.py", "227", "1", "4", "engine"), "1"),
    ("serve_seed_in_view_in_hex", "serve.py",
     '"decision": g["step"], "turn": state["turn"],',
     '"decision": g["step"], "turn": state["turn"], "table": format(state["seed"], "x"),',
     ("check_leaks.py", "227", "1", "4", "engine"), "1"),
    ("ops_blind_pick_in_cost_order", "engine2/ops.py",
     'ids = shown_hand(state, p, f["controller"]) if zone == "hand" else',
     ('ids = sorted((c["iid"] for c in p[zone]), '
      'key=lambda i: (core.info(core.find(state, i)[2]["num"]).get("cost") or 0, i)) if zone == "hand" else'),
     ("check_leaks.py", "2656", "1", "4", "engine"), "1"),  # a seed whose decks pick from a hand blind
    ("core_blind_pick_in_arrival_order", "engine2/core.py",
     "    out = sorted(ids)\n",
     "    return list(ids)\n",
     ("check_leaks.py", "5", "1", "2", "asked"), "1"),
    ("vocab_hand_revealed_in_arrival_order", "engine2/ext_vocab.py",
     "    ids = ops.shown_hand(state, p)",
     '    ids = [c["iid"] for c in p["hand"]]',
     ("-c", "import engine2.ext_vocab"), "0"),
    ("core_guess_forgets_the_op_filter", "engine2/ops.py",
     '(ctx.get("guess") and core.unseen(ctx, h[1], h[2]) or FITS[op](state, cause, h))',
     "FITS[op](state, cause, h)",
     ("-P", "engine2/suite.py"), "1"),
    ("ops_own_effect_by_trigger_not_asked", "engine2/ops.py",
     "if not payable and not core.sealed_ask(state, seat, ctx, cost):",
     "if not payable:",
     ("check_leaks.py", "6", "1", "4", "asked"), "1"),
    ("ops_order_asked_only_when_cards_differ", "engine2/ops.py",
     "if alike and not (len(found) > 1 and core.sealed(state, asker) and any(core.unseen(f, h[1], h[2]) for h in found)):",
     "if alike:",
     LEAK_CHECK, "1"),
    ("ops_may_question_not_put", "engine2/ops.py",
     'if not able and not core.sealed_ask(state, chooser_of(f, step), f, step["steps"]):',
     "if not able:",
     ("-c", "import engine2.ops"), "0"),
    ("core_public_cost_still_asked", "engine2/core.py",
     'return "ask" if sealed(state, seat) and could_pay(state, ctx, cost) else ""',
     'return "ask" if sealed(state, seat) else ""',
     ("-c", "import engine2.ops"), "0"),
    ("serve_life_card_turned_down_is_forgotten", "serve.py",
     'card = shown(g, viewer, [e["iid"]])[0]  # turned',
     'card = (shown(g, viewer, [e["iid"]])[0] if e["face_up"] else {"id": pid(g, viewer, e["iid"])})  # turned',
     ("check_leaks.py", "6400176", "1", "1", "asked"), "1"),
    # A card both players know, moved where only its owner can follow: the old faults put back.
    ("serve_known_life_card_named_in_a_reorder", "serve.py",
     'if not mine and len(e["iids"]) > 1:',
     "if False:",
     ("serve.py",), "0"),
    ("serve_nothing_is_lost_track_of", "serve.py",
     'if g["state"].get("sealed") and not in_sight(g, viewer, iid):',
     "if False:",
     ("check_leaks.py", "2", "1", "4", "orders"), "1"),
    ("serve_known_hand_card_named_when_put_away", "serve.py",
     'and e["to"] not in PUBLIC_ZONES and e["iid"] not in g["fresh"]):',
     "and False):",
     ("check_leaks.py", "2", "1", "4", "orders"), "1"),
    ("serve_order_of_cards_placed_together_told", "serve.py",
     "outs = {seat: in_no_order(raw, outs[seat], seat) for seat in (1, 2)}",
     "pass",
     ("check_leaks.py", "3", "1", "4", "orders"), "1"),
    # A pair in which "play it" plays nothing in one game: no leak by itself, but a word about the card is one.
    ("serve_order_into_life_told", "serve.py",
     'if e["type"] != "zone_move" or e["to"] not in ("deck", "life"):',
     'if e["type"] != "zone_move" or e["to"] not in ("deck",):',
     ("serve.py",), "0"),
    ("serve_given_don_breaks_a_group", "serve.py",
     'while end < len(raw) and raw[end]["type"] == "don_detach":',
     'while False and end < len(raw) and raw[end]["type"] == "don_detach":',
     BOARD_CHECK, "1"),
    ("serve_rest_of_a_hand_stays_known", "serve.py",
     'lose_track(g, viewer, {e["iid"]} | lay_then(g, e["seat"], "hand"))',
     'lose_track(g, viewer, {e["iid"]})',
     BOARD_CHECK, "1"),
    ("serve_known_card_unnamed_when_drawn", "serve.py",
     'for e in reversed(g["later"]) if g["state"].get("sealed") else ():',
     "for e in ():",
     BOARD_CHECK, "1"),
    ("ops_question_between_cards_placed_in_order", "engine2/ops.py",
     'settle = placed and len(ids) > 1 and bool(state.get("sealed"))',
     "settle = False",
     BOARD_CHECK, "1"),
    ("serve_kind_of_a_picked_card_told", "serve.py",
     '"waiting_on": kind if pend["kind"] in OPEN_KINDS else "effect"}',
     ('"waiting_on": kind if pend["kind"] in OPEN_KINDS else "effect" + "s" * (pend["kind"] == "mode" and any('
      'core.category(core.find(state, i)[2]) == "event" for v in state["frames"][-1]["vars"].values() for i in v))}'),
     ("check_leaks.py", "1664", "1", "4", "engine"), "1"),
    ("rooms_rival_deck_list_sent", "../browser/rooms.py",
     "out['state'] = dict(token=room['token'],",
     "out['state'] = dict(rival=players[2-seat]['deck'],token=room['token'],",
     ("check_leaks.py", "1", "1", "2", "host"), "1"),
    ("rooms_rematch_token_holds_the_seed", "../browser/rooms.py",
     "room.update(game=next_game['game'],token=secrets.token_hex(12)",
     "room.update(game=next_game['game'],token=secrets.token_hex(8)+format(next_game['seed']%2**32,'08x')",
     ("check_leaks.py", "2", "1", "2", "host"), "1"),
    ("rooms_conceded_match_shows_rival_hand", "../browser/rooms.py",
     "view.update(result=ask['result'],decision=ask['decision'],phase='game_over',battle=None)",
     ("view.update(result=ask['result'],decision=ask['decision'],phase='game_over',battle=None,"
          "rest=[c['number'] for c in self.table.call('view',game=room['game'],seat=3-seat)['you']['hand']])"),
     ("check_leaks.py", "1", "1", "2", "host"), "1"),
    ("gui_restored_match_shows_seed", "../browser/gui.py",
     "        return dict(state,events=[])",
     "        return dict(state,settings=self.settings,events=[])",
     ("check_leaks.py", "1", "1", "2", "solo"), "1"),
    ("gui_conceded_match_shows_the_computers_hand", "../browser/gui.py",
     "        return conceded_view(view) if self.conceded else taught_view(view) if self.taught(view) else view\n",
     ("        return dict(conceded_view(view), rest=[c['number'] for c in "
      "self.call('view', game=self.game, seat=2)['you']['hand']]) if self.conceded else "
      "taught_view(view) if self.taught(view) else view\n"),
     ("check_leaks.py", "1", "1", "2", "solo"), "1"),
    ("gui_restored_concession_shows_the_computers_hand", "../browser/gui.py",
     "            state=self.step(dict(op='concede',token=self.token))\n",
     ("            state=self.step(dict(op='concede',token=self.token))\n"
      "            state['rest']=[c['number'] for c in self.call('view',game=self.game,seat=2)['you']['hand']]\n"),
     ("check_leaks.py", "1", "1", "2", "solo"), "1"),
    ("gui_take_back_shows_the_computers_hand", "../browser/gui.py",
     "**({'takebacks':self.takebacks} if self.takebacks else {}),",
     ("**({'takebacks':self.takebacks} if self.takebacks else {}), **({'rest': [c['number'] for c in "
      "self.call('view', game=self.game, seat=2)['you']['hand']]} if op == 'takeback' else {}),"),
     ("check_leaks.py", "1", "1", "2", "solo"), "1"),
)


###############
# Isolated runs
###############


def make_sandbox(root: Path) -> Path:
    """Copy Python engine sources into root and symlink heavy read-only data directories."""
    eng = root / "engine"
    eng.mkdir(parents=True, exist_ok=True)
    (root / "browser").mkdir()
    for item in (ENGINE_DIR.parent / "browser").iterdir():  # the host's modules can be mutated; the rest is read only
        if item.suffix == ".py":
            shutil.copy2(item, root / "browser" / item.name)
        elif item.name != "__pycache__":
            (root / "browser" / item.name).symlink_to(item)
    for item in ENGINE_DIR.iterdir():
        if item.name == "__pycache__":
            continue
        dst = eng / item.name
        if item.name in DATA_DIRS:
            dst.symlink_to(item)
        elif item.is_dir():
            shutil.copytree(item, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(item, dst)
    return eng


def run_check(eng: Path, args: tuple[str, ...], skip_env: str) -> tuple[int, str]:
    """Run one check command in a sandbox's engine/ folder: (exit code, stdout and stderr)."""
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": skip_env, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run([sys.executable, *args], cwd=eng, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          env=env, timeout=120)
    return proc.returncode, proc.stdout + proc.stderr


def last_line(output: str) -> str:
    """The last non-blank line of a run's output (the exception, or the check's summary)."""
    lines = [line for line in output.splitlines() if line.strip()]
    return lines[-1].strip() if lines else ""


def failed_at(output: str) -> str:
    """file:line of the innermost frame of the run's last traceback ('' when there is none)."""
    frames = WHERE.findall(output)
    return f"{Path(frames[-1][0]).name}:{frames[-1][1]}" if frames else ""


def run_control(check: tuple[tuple[str, ...], str]) -> tuple[str, bool, float, str]:
    """Run one check command on an unmutated sandbox: it must pass."""
    args, skip_env = check
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="grandline-mut-control-") as tmp:
        code, output = run_check(make_sandbox(Path(tmp)), args, skip_env)
    return " ".join(args) + f" (GRANDLINE_SKIP_CHECKS={skip_env})", code == 0, time.perf_counter() - started, last_line(output)


def run_mutant(spec: tuple[str, str, str, str, tuple[str, ...], str]) -> tuple[str, str, float, str]:
    """Apply one mutant in a temp sandbox and return its outcome: KILLED, BROKEN (import or syntax error) or SURVIVED."""
    name, rel_file, target, replacement, args, skip_env = spec
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=f"grandline-mut-{name}-") as tmp:
        eng = make_sandbox(Path(tmp))
        fpath = eng / rel_file
        src = fpath.read_text(encoding="utf-8")
        assert src.count(target) == 1, f"{name}: expected 1 match for target in {rel_file}, got {src.count(target)}"
        fpath.write_text(src.replace(target, replacement, 1), encoding="utf-8")
        code, output = run_check(eng, args, skip_env)
    status = "SURVIVED" if code == 0 else "BROKEN" if BROKEN.search(output) else "KILLED"
    return name, status, time.perf_counter() - started, f"{failed_at(output)} {last_line(output)}".strip()


###############
# Controls, then all mutants in parallel
###############

STARTED = time.perf_counter()
CHECKS = list(dict.fromkeys((spec[4], spec[5]) for spec in MUTANTS))
with ThreadPoolExecutor(max_workers=4) as POOL:
    CONTROLS = list(POOL.map(run_control, CHECKS))
for COMMAND, PASSED, DT, DETAIL in CONTROLS:
    print(f"  [{'PASS' if PASSED else 'FAIL'}] control {COMMAND:<52} ({DT:.2f}s) {DETAIL[:90]}")
assert all(c[1] for c in CONTROLS), f"check commands fail on unmutated code: {[c[0] for c in CONTROLS if not c[1]]}"

with ThreadPoolExecutor(max_workers=4) as POOL:
    OUTCOMES = list(POOL.map(run_mutant, MUTANTS))
for NAME, STATUS, DT, DETAIL in OUTCOMES:
    print(f"  [{STATUS}] {NAME:<28} ({DT:.2f}s) {DETAIL[:110]}")

NOT_KILLED = [o[0] for o in OUTCOMES if o[1] != "KILLED"]
assert not NOT_KILLED, f"{len(NOT_KILLED)} mutant(s) not killed by a failing check: {NOT_KILLED}"
print(f"check_mutations: passed; {len(CONTROLS)}/{len(CONTROLS)} controls passed unmutated, "
      f"{len(OUTCOMES)}/{len(OUTCOMES)} mutants killed (100%) in {time.perf_counter() - STARTED:.1f}s")
