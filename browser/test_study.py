"""A finished match may be practiced from any of the player's decisions. Its live table must never be reused."""

from contextlib import ExitStack
from pathlib import Path
import secrets
import tempfile
from typing import Any
import unittest

if __package__:
    from . import gui, replays
    from .test_replays import asks, begin, hosted, played, post, refusal, seen, table
else:
    import gui
    import replays
    from test_replays import asks, begin, hosted, played, post, refusal, seen, table


def offer(own: gui.Table, **settings: Any) -> tuple[str, list[dict[str, Any]]]:
    replies = played(own, begin(own, **settings))
    assert replies[-1]['view']['result']
    watched = asks(own, op='watch', token=replies[-1]['token'], study=True)
    assert watched.get('study', {}).get('ticket'), 'a completed solo record needs an isolated practice session'
    return watched['study']['ticket'], replies


def here(state: dict[str, Any]) -> dict[str, Any]:
    return dict(token=state['token'], decision=state['ask']['decision'])


def practice(own: gui.Table, ticket: str, action: str, **data: Any) -> dict[str, Any]:
    return asks(own, op='practice', ticket=ticket, action=action, **data)


def answer(own: gui.Table, ticket: str, state: dict[str, Any], **move: Any) -> dict[str, Any]:
    state = practice(own, ticket, 'move', **here(state), **move)
    for _ in range(120):
        if state['ask']['kind'] != 'waiting':
            return state
        state = practice(own, ticket, 'advance', **here(state))
    raise AssertionError('the computer never handed the turn back')


def visible(state: dict[str, Any]) -> None:
    """No hidden hand or shuffle, not even in the last reply. No rewards, ranks, record or active-event state."""
    assert state['view']['opponent']['hand'] is None
    assert 'rival' not in state and not state.get('binding') and state['earned'] == 0
    assert set(state['settings']) <= {'mode', 'style', 'level'}
    assert not {'seed', 'deck', 'opponent', 'record'} & state['practice'].keys()


def test_try_another_move_then_go_back() -> None:
    """Changing the opening hand or undoing a later move cannot replace the original result or the next live game."""
    with ExitStack() as stack:
        own = table(stack)
        ticket, original = offer(own, mode='bot', style='pressure')
        saved = asks(own, op='record', token=original[-1]['token'])
        active = begin(own, seed=17)
        games = set(own.games)
        before = practice(own, ticket, 'start', step=0)
        assert before['token'] != active['token'] and seen(before['view']) == seen(original[0]['view'])
        assert before['ask']['choices'] == original[0]['ask']['choices']
        assert before['practice']['step'] == 0 and before['practice']['moves'] == []
        visible(before)
        assert refusal(practice, own, ticket, 'undo', **here(before))
        pick = int(original[1]['view']['you']['hand'] == original[0]['view']['you']['hand'])
        next_state = answer(own, ticket, before, choice=pick)
        visible(next_state)
        assert next_state['view']['you']['hand'] != original[1]['view']['you']['hand']
        assert len(next_state['practice']['moves']) == 1
        assert refusal(practice, own, ticket, 'move', **here(before), choice=0)
        restored = practice(own, ticket, 'undo', **here(next_state))
        assert restored['token'] != before['token']
        assert seen(restored['view']) == seen(before['view']) and restored['history'] == before['history']
        assert not restored['practice']['moves']
        assert refusal(practice, own, ticket, 'move', **here(before), choice=0)
        at = next(i for i, s in enumerate(original) if s['view']['turn'] >= 4 and s['ask']['kind'] == 'main')
        later = practice(own, ticket, 'start', step=at)
        assert seen(later['view']) == seen(original[at]['view'])
        assert later['ask']['choices'] == original[at]['ask']['choices']
        assert later['history'] == original[at]['history']
        assert refusal(practice, own, ticket, 'undo', **here(later))
        moved = answer(own, ticket, later, choice=0)
        reset = practice(own, ticket, 'reset', **here(moved))
        assert seen(reset['view']) == seen(later['view']) and reset['practice']['moves'] == []
        assert set(own.games) == games and own.token == active['token']
        assert seen(own.update(dict(op='state'))['view']) == seen(active['view'])
        assert asks(own, op='watch', record=saved['record'])['frames'][-1]['view']['result'] == original[-1]['view']['result']
        practice(own, ticket, 'release')
        assert refusal(practice, own, ticket, 'start', step=at)


def test_no_practice_for_live_games_lessons_or_damaged_records() -> None:
    with ExitStack() as stack:
        own = table(stack)
        live = begin(own)
        assert refusal(asks, own, op='watch', token=live['token'], study=True)
        record = replays.record_of(own)
        assert record
        line = replays.pack(record)
        assert 'study' not in asks(own, op='watch', record=line, study=True)
        over = own.update(dict(op='concede', token=live['token']))
        bare = asks(own, op='record', token=over['token'])['record']
        assert refusal(asks, own, op='watch', study=True, record=replays.pack(dict(replays.unpack(bare), proof='bad')))
        guided = begin(own, mode='guided')
        own.update(dict(op='concede', token=guided['token']))
        assert 'study' not in asks(own, op='watch', token=guided['token'], study=True)
        assert refusal(asks, own, guest=True, op='practice', action='start', step=0, ticket='abcd')
        assert refusal(asks, own, op='practice', action='start', step=0, record=bare)


def test_independent_replays_refuse_stale_and_computer_answers() -> None:
    with ExitStack() as stack:
        own = table(stack)
        ticket, original = offer(own)
        token = original[-1]['token']
        second = asks(own, op='watch', token=token, study=True)['study']['ticket']
        assert ticket != second
        computer = next(i for i, state in enumerate(original) if state['ask']['kind'] == 'waiting')
        for step in (False, None, -1, '0', len(original)-1, len(original), computer):
            assert refusal(practice, own, ticket, 'start', step=step)
        a = practice(own, ticket, 'start', step=0)
        b = practice(own, second, 'start', step=0)
        assert refusal(practice, own, second, 'move', **here(a), choice=0)
        for action in ('advance', 'concede', 'new', 'check', 'claim'):
            assert refusal(practice, own, ticket, action, **here(a))
        assert refusal(practice, own, ticket, 'move', choice=10000, **here(a))
        end = answer(own, ticket, a, choice=0)
        assert seen(practice(own, second, 'state')['view']) == seen(b['view'])
        assert refusal(practice, own, ticket, 'start', step=computer)
        assert seen(practice(own, ticket, 'state')['view']) == seen(end['view'])
        assert refusal(practice, own, ticket, 'move', **here(b), choice=0)
        assert own.token == token and own.finished
        practice(own, ticket, 'leave', **here(end))
        assert refusal(practice, own, ticket, 'state')
        assert practice(own, ticket, 'start', step=0)['ask']['kind'] == 'mulligan'


def test_private_host_keeps_practice_out_of_both_profiles() -> None:
    with tempfile.TemporaryDirectory() as folder:
        proc, url = hosted(Path(folder))
        try:
            one, two = secrets.token_hex(32), secrets.token_hex(32)
            for key in (one, two):
                post(url, '/profile', op='enable', device=key, captain=dict(name='Reef', face='ST01-001'))
            def send(path: str, **data: Any) -> dict[str, Any]:
                return post(url, '/'+path, profileDevice=one, **data)
            live = send('table', op='state')
            over = send('table', op='concede', token=live['token'])
            watched = send('replay', op='watch', token=over['token'], study=True)
            assert 'study' in watched, 'a captain can practice a conceded match they own'
            ticket = watched['study']['ticket']
            assert refusal(post, url, '/replay', op='practice', profileDevice=two, ticket=ticket, action='start', step=0)
            ongoing = send('table', op='new', **here(over), deck='ST-01', opponent='ST-02', first='you', seed=15, level='fast')
            me = post(url, '/profile', op='read', device=one)['profile']
            state = send('replay', op='practice', ticket=ticket, action='start', step=0)
            for _ in range(220):
                visible(state)
                if state['view']['result']:
                    break
                args = dict(action='advance') if state['ask']['kind'] == 'waiting' else dict(action='move', choice=state['ask']['choices'][0]['n'])
                state = send('replay', op='practice', ticket=ticket, **here(state), **args)
            assert state['view']['result']
            assert send('replay', op='list')['kept'] == {over['token']: True}
            assert post(url, '/profile', op='read', device=one)['profile'] == me
            assert send('table', op='state')['token'] == ongoing['token']
            assert send('replay', op='practice', ticket=ticket, action='undo', **here(state))['view']['result'] is None
        finally:
            proc.terminate()
            proc.communicate(timeout=20)


CASES = [test_try_another_move_then_go_back, test_no_practice_for_live_games_lessons_or_damaged_records,
         test_independent_replays_refuse_stale_and_computer_answers, test_private_host_keeps_practice_out_of_both_profiles]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
