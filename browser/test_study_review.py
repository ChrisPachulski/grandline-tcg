"""Analysis is an optional second opinion about an already verified match. No live hand or seat can be reviewed."""

from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import gui, play, test_admiral
    from .test_replays import asks, begin, played, refusal, seen, table
    from .test_study import answer, here, practice, visible
else:
    import gui
    import play
    import test_admiral
    from test_replays import asks, begin, played, refusal, seen, table
    from test_study import answer, here, practice, visible


def test_review_measures_the_decision_before_the_move() -> None:
    """A suggestion goes to the actual choice, including on the opponent's turn, and leaves a practice line intact."""
    test_admiral.built()
    with test_admiral.tables() as (_, make):
        own = make()
        original = played(own, begin(own))
        watched = asks(own, op='watch', study=True, token=own.token)
        session = watched['study']
        assert session.get('review'), 'a complete game and an Admiral are available'
        ticket = session['ticket']
        start = practice(own, ticket, 'start', step=0)
        report = asks(own, op='coach', ticket=ticket)
        assert report['marked'] and len(report['marked']) <= 3
        assert report['seat'] == 1 and report['winner'] == original[-1]['view']['result']['winner']
        assert report == asks(own, op='coach', ticket=ticket)
        assert seen(practice(own, ticket, 'state')['view']) == seen(start['view'])
        turns = {t['turn']: t for t in report['turns']}
        assert all(turn in turns for turn in report['marked'])
        for row in turns.values():
            worst = row['worst']
            if worst is None:
                continue
            i = worst['step']
            moment = original[i]
            assert row['turn'] == moment['view']['turn']
            assert moment['ask']['yours'] and watched['frames'][i+1].get('did')
            assert worst['played'] != worst['better'] and worst['lost'] > 0
            assert 0 <= worst['chance_played'] < worst['chance_best'] <= 1
        assert any(not r['own_turn'] and r['worst'] for r in turns.values())
        practice(own, ticket, 'release')
        assert refusal(asks, own, op='coach', ticket=ticket)


def test_review_optional_and_failure_keeps_the_replay() -> None:
    """No Rust, a concession, and a missing executable all leave the choice of practicing."""
    with ExitStack() as stack:
        own = table(stack)
        played(own, begin(own))
        shown = asks(own, op='watch', token=own.token, study=True)
        assert shown['study'].get('review') is False
        key = shown['study']['ticket']
        assert refusal(asks, own, op='coach', ticket=key)
        visible(practice(own, key, 'start', step=0))
        binary = play.admiral_server()
        if binary:
            assert gui.offer_admiral(own, stack, stack.enter_context(tempfile.TemporaryFile()))
            second = asks(own, op='watch', token=own.token, study=True)['study']
            assert second['review']
            with patch.dict('os.environ', GRANDLINE_ADMIRAL=str(Path(__file__).with_name('missing-engine'))):
                assert refusal(asks, own, op='coach', ticket=second['ticket'])
            visible(practice(own, second['ticket'], 'start', step=0))
        state = begin(own)
        assert refusal(asks, own, op='coach', token=state['token'])
        own.update(dict(op='concede', token=state['token']))
        short = asks(own, op='watch', token=state['token'], study=True)['study']
        assert not short['review']
        assert refusal(asks, own, op='coach', ticket=short['ticket'])
        visible(practice(own, short['ticket'], 'start', step=0))


def test_example_reproduces_the_attack_and_player_choice() -> None:
    """The example is a real recording. No new live match, and no access to a person's cards or history."""
    with ExitStack() as stack:
        own = table(stack)
        assert own.game is None
        sample = asks(own, op='example')
        assert own.game is None and sample['frames'][-1]['view']['result']
        step = sample['example']
        start = sample['frames'][step]['view']
        assert (start['turn'], start['you']['don_active'], start['opponent']['life_count']) == (9, 9, 5)
        attack = next(e for e in sample['frames'][step+1]['events'] if e['kind'] == 'attack_declared')
        ticket = sample['study']['ticket']
        for amount, left in ((0, 5), (3, 5), (5, 4)):
            state = practice(own, ticket, 'start', step=step)
            assert seen(state['view']) == seen(start)
            for _ in range(amount):
                gift = next(c for c in state['ask']['choices'] if c['do']=='give_don' and c['card']==attack['attacker'])
                state = answer(own, ticket, state, choice=gift['n'])
            strike = next(c for c in state['ask']['choices'] if c['do']=='attack' and c['card']==attack['attacker'] and c['target']==attack['target'])
            state = answer(own, ticket, state, choice=strike['n'])
            visible(state)
            assert state['view']['opponent']['life_count'] == left
            assert state['view']['you']['don_active'] == 9-amount
            if amount==3:
                assert any('blocks with' in s for s in state['history'][-3:])
        assert own.game is None
        assert refusal(asks, own, guest=True, op='example')


def test_assessing_an_attack_keeps_the_practice_and_live_game() -> None:
    with ExitStack() as stack:
        own = table(stack)
        original = begin(own, mode='extra_ranked')
        sample = asks(own, op='example')
        step, key = sample['example'], sample['study']['ticket']
        start = practice(own, key, 'start', step=step)
        assert refusal(asks, own, op='explore', ticket=key, step=0)
        trial = asks(own, op='explore', ticket=key, step=step)
        assert [r['don'] for r in trial['lines']] == list(range(10))
        assert [r['life'] for r in trial['lines']] == [5]*5+[4]*5
        assert [r['blocked'] for r in trial['lines']] == [False]*3+[True,True]+[False]*5
        assert trial['lines'][5]['power']==7000 and trial['lines'][5]['left']==4
        assert 'seed' not in json.dumps(trial) and 'rival' not in json.dumps(trial)
        assert here(practice(own, key, 'state')) == here(start)
        assert seen(own.update(dict(op='state'))['view']) == seen(original['view'])
        assert refusal(practice, own, key, 'start', step=step, boost=10)
        ready = practice(own, key, 'start', step=step, boost=5)
        assert ready['view']['you']['don_active'] == 4 and ready['practice']['count'] == 5
        undo = practice(own, key, 'undo', **here(ready))
        assert undo['view']['you']['don_active']==5 and undo['practice']['count']==4
        reset = practice(own, key, 'reset', **here(undo))
        assert seen(reset['view']) == seen(start['view'])
        assert own.token == original['token']


CASES = [test_review_measures_the_decision_before_the_move, test_review_optional_and_failure_keeps_the_replay,
         test_example_reproduces_the_attack_and_player_choice, test_assessing_an_attack_keeps_the_practice_and_live_game]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
