"""Checks the take-backs of the hidden-information check: when they are made, that the game goes on from the very position, and that a leak
in the reply to one is found. engine/check_leaks.py itself plays the whole of it; this imports its parts and plays no game of its layers.
"""

###############
# Imports and constants
###############

import contextlib
import functools
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

CHECK = Path(__file__).resolve().parents[1] / 'engine' / 'check_leaks.py'
SEEDS = (1, 3)                                                # odd ones: their solo games are Bot Matches
STEPS = 110                                                   # answers and take-backs of a first game, enough for all three of BACKS


###############
# Helpers
###############


@functools.cache
def parts() -> Any:
    """The check's functions. Asked for no game at all it stops before it plays one, with everything defined."""
    spec = importlib.util.spec_from_file_location('check_leaks', CHECK)
    assert spec and spec.loader
    check: Any = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, 'argv', [str(CHECK), '1', '0']), mock.patch.object(sys, 'path', [*sys.path]), contextlib.suppress(SystemExit):
        spec.loader.exec_module(check)
    cards = check.result(check.wire(check.serve.new_server(), 'card_list'))['cards']
    check.NUMBERS = sorted(c['number'] for c in cards if c['category'] != 'leader')
    check.STEP_CAP = STEPS
    return check


@functools.cache
def first(seed: int) -> dict[str, Any]:
    """The first game of a pair, cut short."""
    check = parts()
    rec = check.first_game(seed, check.host_decks(seed + 500_000), check.solo_start)
    probe = check.serve.new_server()
    game = probe['games'][check.result(check.wire(probe, 'start', **check.start_args(rec['decks'], seed)))['game']]
    return rec | dict(nums={c['iid']: c['num'] for p in game['state']['players'] for zone in check.core.ZONES for c in p[zone]})


def second(seed: int, variant: int = 0) -> dict[str, Any]:
    """The second game of the pair: another shuffle, and what the player has not seen somewhere else; variant 2 also replaces some of it."""
    check = parts()
    return check.counterpart(first(seed), 1, len(first(seed)['answers']), variant, check.NUMBERS, check.solo_start)


###############
# When
###############


def test_one_then_some_then_all_the_way() -> None:
    """At seeded questions: one move, later three in a row, later every one up to the first question, and then no more."""
    check = parts()
    plans = {str(check.back_plan(seed)) for seed in range(20)}
    assert len(plans) > 5 and check.back_plan(3) == check.back_plan(3)
    for seed in range(20):
        plan, given, runs, row = check.back_plan(seed), 0, [], 0
        for _ in range(200):
            if check.back_due(plan, given > 0):
                given, row = given - 1, row + 1
                continue
            runs, row = [*runs, row] if row else runs, 0
            at_first = given == 0
            given += 1
            if len(runs) == 3:
                assert at_first, 'the last run ends on the first question'
                break
        assert runs[:2] == [1, 3] and runs[2] > 3 and not plan, (seed, runs)


###############
# The position
###############


def test_a_game_is_put_back_under_its_name() -> None:
    """Everything the engine has of a game comes back but its name, in the state object that is being watched."""
    check = parts()
    server = check.serve.new_server()
    gid = check.result(check.wire(server, 'start', seats=['human', 'ai'], sealed=[2], seed=5))['game']
    game = server['games'][gid]
    state, saved = game['state'], check.taken(game)
    before = json.dumps(state)
    for _ in range(4):
        seat = check.game.pending(state)['seat']
        check.result(check.wire(server, 'act', game=gid, seat=seat, choice=0))
    assert json.dumps(state) != before and game['step'] == 4
    game['id'] = 'another'
    check.put_back(game, saved)
    assert game['state'] is state and json.dumps(state) == before and (game['id'], game['step']) == ('another', 0)
    assert check.taken(game) == saved or check.pickle.loads(check.taken(game)) == check.pickle.loads(saved)


def test_the_pair_agrees_on_every_take_back() -> None:
    """Take-backs of each kind are made in both games, and every line the player gets is the same."""
    for seed in SEEDS:
        rec = first(seed)
        made = [n for n, (_, action, *_) in enumerate(rec['answers']) if action is parts().TAKE_BACK]
        replies = [json.loads(rec['acts'][1][n]) for n in made]
        assert len(made) > 4 and [r['takebacks'] for r in replies] == list(range(1, len(made) + 1)), made
        assert any(not r['takeback'] for r in replies), 'back to the first question'
        assert rec['id_faults'] == [] and rec['seed_told'] == []
        for variant in (0, 2):
            out = second(seed, variant)
            assert (out['backs'], out['stopped'], out['differences']) == (len(made), None, []), (seed, variant, out['stopped'], out['differences'][:3])
            assert out['moved'] > 20 and out['reached'] == len(rec['answers']) and (out['replaced'] > 0) == (variant == 2)


def test_a_hand_shown_by_a_take_back_is_found() -> None:
    """The mutation control in small: the reply to a take-back, and nothing else, also names the computer's hand."""
    check = parts()
    table: Any = type(check.bot_table())
    step = table.step

    def leaks(self: Any, data: dict[str, Any], recorded: Any = None) -> dict[str, Any]:
        """Table.step with the leak."""
        out = step(self, data, recorded)
        hand = [c['number'] for c in self.call('view', game=self.game, seat=2)['you']['hand']] if data.get('op') == 'takeback' else None
        return out if hand is None else dict(out, rest=hand)

    first.cache_clear()
    with mock.patch.object(table, 'step', leaks):
        found = second(SEEDS[0])['differences']
    first.cache_clear()
    # The page keeps the reply, so the next line compared (solo:state) shows it once more.
    assert 'solo:taken_back' in found[0] and all('.rest' in d for d in found), found[:3]


def test_the_report_counts_them() -> None:
    """One line more than before, and only where a Bot Match was played."""
    check = parts()
    for outs, wanted in ((dict(backs=3), 1), ({}, 0)):
        kept = dict(lines=1, kinds=check.Counter(), events=check.Counter(), codes=check.Counter(), gave_up=check.Counter(), stopped=None, reached=1,
                    cut=1, differences=[], moved=0, replaced=0, reshuffled=0, copies=0, orders=0, redrawn=0, held=0, seed=1, viewer=1, variant=0)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            assert check.report([kept | outs], 'solo', 0.0) == 0
        assert said.getvalue().count('  moves taken back in Bot Matches, each reply compared: 3 in 1 pairs\n') == wanted


###############
# Run
###############

CASES = (test_one_then_some_then_all_the_way, test_a_game_is_put_back_under_its_name, test_the_pair_agrees_on_every_take_back,
         test_a_hand_shown_by_a_take_back_is_found, test_the_report_counts_them)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
