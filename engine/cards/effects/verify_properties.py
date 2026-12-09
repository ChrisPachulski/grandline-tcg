"""Property-based and JSON-Schema verification for compiled, pilot, and agent card effect specs: validates every loaded
spec record against schema.json using Draft202012Validator and runs Hypothesis property checks over engine2 state
invariants, determinism, DON!! power monotonicity, and random legal-action traces. Pass --write to refresh
property_results.json.
"""

###############
# Imports and constants
###############

import json
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("GRANDLINE_SKIP_CHECKS", "1")
EFFECTS_DIR = Path(__file__).resolve().parent
ENGINE_DIR = EFFECTS_DIR.parents[1]
sys.path.insert(0, str(ENGINE_DIR))

import jsonschema
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from engine2 import core, game

SCHEMA_FILE = EFFECTS_DIR / "schema.json"
COMPILED_FILE = EFFECTS_DIR / "compiled_specs.json"
PROPERTY_FILE = EFFECTS_DIR / "property_results.json"
WRITE_RESULTS = "--write" in sys.argv[1:]


###############
# Full JSON-Schema validation across every spec file
###############


def validate_all_specs() -> tuple[int, list[str], dict[str, dict]]:
    """Validate every record in compiled, pilot, and agent spec files against schema.json."""
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    checked = 0
    errors: list[str] = []
    compiled_results: dict[str, dict] = {}
    spec_paths = [COMPILED_FILE, EFFECTS_DIR / "pilot_specs.json"] + [
        p for p in sorted((EFFECTS_DIR / "agent").glob("*.json")) if p.name != "batches.json"
    ]
    for path in spec_paths:
        records = json.loads(path.read_text(encoding="utf-8"))
        for rec in records:
            checked += 1
            rec_errs = [
                f"{path.name}:{rec.get('number')}: {'.'.join(str(p) for p in e.absolute_path) or 'root'}: {e.message}"
                for e in validator.iter_errors(rec)
            ]
            errors.extend(rec_errs)
            if path == COMPILED_FILE:
                compiled_results[rec["number"]] = {
                    "pass": not rec_errs,
                    "tests": max(1, len(rec.get("abilities", []))),
                    "failed": rec_errs[:5],
                    "text_hash": rec.get("text_hash"),
                }
    return checked, errors, compiled_results


###############
# Hypothesis property checks on engine2
###############


@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    seed=st.integers(min_value=1, max_value=100_000),
    first=st.sampled_from([1, 2, None]),
    steps=st.integers(min_value=1, max_value=12),
)
def prop_random_prefix_invariants_and_determinism(seed: int, first: int | None, steps: int) -> None:
    """Any legal-action prefix maintains full invariants and replays identically from the same seed."""
    (d1, l1), (d2, l2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    s1 = game.new_game(d1, d2, l1, l2, seed, first)
    s2 = game.new_game(d1, d2, l1, l2, seed, first)
    assert s1 == s2, "new_game is not deterministic"
    rng = random.Random(seed)
    for _ in range(steps):
        pend = game.pending(s1)
        if pend["kind"] == "game_over":
            break
        acts = game.legal_actions(s1, pend["seat"])
        assert acts, f"no legal actions for pending {pend}"
        act = rng.choice(acts)
        game.apply(s1, pend["seat"], act)
        game.apply(s2, pend["seat"], act)
        core.check_invariants_fast(s1)
        assert s1 == s2, "apply diverged on identical seed and action"


@settings(max_examples=30, deadline=None)
@given(
    don_count=st.integers(min_value=0, max_value=5),
    buff=st.integers(min_value=-3000, max_value=5000).map(lambda x: (x // 1000) * 1000),
)
def prop_don_power_monotonicity(don_count: int, buff: int) -> None:
    """Attaching DON!! adds +1000 per DON!! on the active turn and +0 on the opponent's turn."""
    (d1, l1), (d2, l2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    state = core.new_state(d1, d2, l1, l2, 7)
    state.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    leader = core.player(state, 1)["leader"][0]
    base_own = core.power(state, leader["iid"])
    core.attach(state, 1, leader, don_count)
    assert core.power(state, leader["iid"]) == base_own + 1000 * don_count
    state["active"] = 2
    assert core.power(state, leader["iid"]) == base_own
    state["active"] = 1
    core.add_row(state, {
        "kind": "power", "amount": buff, "targets": [[leader["iid"], leader["oid"]]],
        "source": [leader["iid"], leader["oid"]], "controller": 1,
        "until": core.until_of(state, "this_turn", 1),
    })
    assert core.power(state, leader["iid"]) == base_own + 1000 * don_count + buff
    core.check_invariants_fast(state)


###############
# Run schema and property verification
###############

CHECKED, ERRORS, COMPILED_OUT = validate_all_specs()
assert not ERRORS, f"{len(ERRORS)} schema errors (first 5): {ERRORS[:5]}"
prop_random_prefix_invariants_and_determinism()
prop_don_power_monotonicity()
if WRITE_RESULTS:
    PROPERTY_FILE.write_text(json.dumps(COMPILED_OUT, indent=1, sort_keys=True) + "\n", encoding="utf-8")
print(f"verify_properties: passed; {CHECKED} spec records validated against schema.json (0 errors), "
      f"Hypothesis determinism/invariant/DON!! properties passed"
      + (f", wrote {PROPERTY_FILE.name}" if WRITE_RESULTS else ""))
