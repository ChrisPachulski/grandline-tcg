"""Estimates are paired, legal, local, visible only to the player and inert on their live board."""

from contextlib import ExitStack
import json
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import patch

if __package__:
    from . import test_admiral
    from .test_move_guide import nami
    from .test_replays import asks, begin, refusal, seen, table
    from .test_study import here, practice
else:
    import test_admiral
    from test_move_guide import nami
    from test_replays import asks, begin, refusal, seen, table
    from test_study import here, practice


def checked(report: dict[str, Any], pos: dict[str, Any]) -> None:
    assert set(report) == {'decision', 'choice', 'forecast'}
    assert report['decision'] == pos['ask']['decision']
    data = report['forecast']
    assert set(data) == {'samples', 'rows', 'turns'}
    assert data['samples'] >= 24 and data['turns'] == 2
    choices = {c['n'] for c in pos['ask']['choices']}
    rows = data['rows']
    assert rows[0]['choice'] == report['choice']
    assert len({row['choice'] for row in rows}) == len(rows)
    for row in rows:
        assert set(row) == {'choice', 'chance', 'hand', 'board', 'life', 'rivalLife', 'rivalHand', 'rivalBoard', 'close', 'outcomes'}
        result = row['outcomes']
        assert set(result) == {'next', 'frequency', 'searches', 'blocks', 'counters', 'lifeHits', 'wins', 'losses'}
        assert result['next'] is None or result['next'] in choices
        assert all(type(x) is int and 0 <= x <= data['samples'] for name, x in result.items() if name != 'next')
        assert row['choice'] in choices and 0 <= row['chance'] <= 1
        assert 0 <= row['board'] <= 5 and 0 <= row['rivalBoard'] <= 5
        assert type(row['close']) is bool
    assert not any(x in json.dumps(data) for x in ('seed', 'deck', 'token', 'ticket', 'number', 'step', 'OP01'))


def test_live_options_are_real_and_make_no_move() -> None:
    test_admiral.built()
    with test_admiral.tables() as (save, make):
        own = make(save)
        pos = nami(own, 4)
        original = save.read_bytes()
        report = asks(own, op='hint', forecast=True, **here(pos))
        checked(report, pos)
        assert len(report['forecast']['rows']) >= 2
        assert pos['ask']['choices'][0]['number'] == 'OP01-016'
        play = next(r for r in report['forecast']['rows'] if r['choice'] == 0)
        assert 0 < play['outcomes']['searches'] <= report['forecast']['samples']
        assert report == asks(own, op='hint', forecast=True, **here(pos))
        assert save.read_bytes() == original
        assert seen(own.update(dict(op='state'))['view']) == seen(pos['view'])
        for key in ('', -1, 5000, False, 1.5):
            assert refusal(asks, own, op='hint', forecast=True, focus=key, **here(pos))
        pos2 = own.update(dict(op='move', choice=0, **here(pos)))
        assert refusal(asks, own, op='hint', forecast=True, **here(pos))
        checked(asks(own, op='hint', forecast=True, **here(pos2)), pos2)


def test_coach_can_compare_a_specific_move_without_touching_the_record() -> None:
    test_admiral.built()
    with test_admiral.tables() as (_, make):
        own = make()
        active = begin(own, mode='extra_ranked')
        sample = asks(own, op='example')
        ticket = sample['study']['ticket']
        pos = practice(own, ticket, 'start', step=sample['example'], boost=5)
        attack = next(c for c in pos['ask']['choices'] if c['do']=='attack' and c['target']==pos['view']['opponent']['leader']['id'])
        report = asks(own, op='hint', ticket=ticket, forecast=True, focus=attack['n'], **here(pos))
        checked(report, pos)
        assert attack['n'] in {r['choice'] for r in report['forecast']['rows']}
        assert here(practice(own, ticket, 'state')) == here(pos)
        assert refusal(asks, own, op='hint', forecast=True, **here(active))
        assert refusal(asks, own, op='hint', forecast=True, ticket='foreign', **here(pos))
        assert seen(own.update(dict(op='state'))['view'])==seen(active['view'])
        with patch.dict('os.environ',GRANDLINE_ADMIRAL=str(Path(__file__).with_name('no-engine'))):
            assert 'forecast' not in asks(own, op='hint', ticket=ticket, forecast=True, **here(pos))


def test_missing_admiral_or_an_ineligible_game_cannot_yield_estimates() -> None:
    with ExitStack() as stack:
        own = table(stack)
        bot = begin(own)
        assert asks(own, op='hint', forecast=True, **here(bot)) == dict(choice=None, decision=bot['ask']['decision'])
        for mode in ['guided', 'extra', 'extra_ranked']:
            pos = begin(own, mode=mode)
            assert refusal(asks, own, op='hint', forecast=True, **here(pos))


def test_twelve_exercises_and_their_forecasts_never_need_a_live_game() -> None:
    test_admiral.built()
    with test_admiral.tables() as (_, make):
        own = make()
        for name, turn, kind in [('search', 1, 'main'), ('pick', 1, 'pick_cards'), ('attack', 9, 'main'),
                                 ('pressure', 9, 'main'), ('defend', 10, 'block'), ('finish', 13, 'main'),
                                 ('order', 0, 'first_player'), ('mulligan', 0, 'mulligan'), ('curve', 2, 'main'),
                                 ('counter', 6, 'counter'), ('cost', 6, 'yes_no'), ('rescue', 6, 'pick_cards')]:
            sample = asks(own, op='example', exercise=name)
            key = sample['study']['ticket']
            current = practice(own, key, 'start', step=sample['example'])
            assert current['view']['turn'] == turn and current['ask']['kind'] == kind
            advice = asks(own, op='hint', ticket=key, forecast=True, **here(current))
            checked(advice, current)
            if name == 'pressure':
                assert any(r['outcomes']['next'] is not None for r in advice['forecast']['rows'])
            if name == 'finish':
                assert any(r['outcomes']['wins'] > 0 for r in advice['forecast']['rows'])
            if name == 'defend':
                assert any(r['outcomes']['blocks'] == 40 for r in advice['forecast']['rows'])
            assert current['view']['opponent']['hand'] is None
            assert practice(own, key, 'release')['closed']
            assert not own.game and not own.studies['engine'].games
        for invalid in (1, '../test', True, [], 'other'):
            assert refusal(asks, own, op='example', exercise=invalid)


CASES = [test_twelve_exercises_and_their_forecasts_never_need_a_live_game,
         test_live_options_are_real_and_make_no_move, test_coach_can_compare_a_specific_move_without_touching_the_record,
         test_missing_admiral_or_an_ineligible_game_cannot_yield_estimates]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
