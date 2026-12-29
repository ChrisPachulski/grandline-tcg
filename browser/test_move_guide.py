"""The move guide has exactly the player's legal choices and can never spend one or see a new card."""

from contextlib import ExitStack
import json
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import patch

if __package__:
    from . import gui, test_admiral
    from .test_replays import asks, begin, refusal, seen, table
    from .test_study import here, practice
else:
    import gui
    import test_admiral
    from test_replays import asks, begin, refusal, seen, table
    from test_study import here, practice


def example() -> dict[str, Any]:
    return json.loads((Path(__file__).parent/'web'/'study-example.json').read_text(encoding='utf-8'))['record']['settings']


def nami(own: gui.Table, seed: int) -> dict[str, Any]:
    sample = example()
    state = begin(own, deck=sample['deck'], opponent=sample['opponent'], first='you', seed=seed)
    state = own.update(dict(op='move', choice=0, **here(state)))
    while state['ask']['kind'] == 'waiting':
        state = own.update(dict(op='advance', **here(state)))
    return state


def test_hint_is_a_real_legal_move_and_cannot_play_for_you() -> None:
    test_admiral.built()
    with test_admiral.tables() as (_, make):
        own = make()
        state = nami(own, 4)
        assert state['ask']['choices'][0]['number'] == 'OP01-016'
        before = seen(state['view'])
        suggestion = asks(own, op='hint', **here(state))
        assert set(suggestion) == {'choice', 'decision'} and suggestion['decision'] == state['ask']['decision']
        assert suggestion['choice'] in {c['n'] for c in state['ask']['choices']}
        assert asks(own, op='hint', **here(state)) == suggestion
        assert seen(own.update(dict(op='state'))['view']) == before
        assert refusal(asks, own, guest=True, op='hint', **here(state))
        assert refusal(asks, own, op='hint', ticket='unrelated', **here(state))
        # The player's real action need not match the suggestion. A worker must never answer the next question
        # from a mirror that has the suggested play in place of the actual one.
        selected = own.update(dict(op='move', choice=0, **here(state)))
        second = asks(own, op='hint', **here(selected))
        assert second['choice'] in {c['n'] for c in selected['ask']['choices']}
        assert refusal(asks, own, op='hint', **here(state))
        assert seen(own.update(dict(op='state'))['view']) == seen(selected['view'])
        over = own.update(dict(op='concede', token=state['token']))
        assert refusal(asks, own, op='hint', **here(over))
        report = asks(own, op='watch', study=True, token=state['token'])
        key = report['study']['ticket']
        copy = practice(own, key, 'start', step=state['ask']['decision'])
        assert asks(own, op='hint', ticket=key, **here(copy)) == suggestion
        assert seen(practice(own, key, 'state')['view']) == before


def test_hints_stay_out_of_counted_games() -> None:
    with ExitStack() as stack:
        own = table(stack)
        state = begin(own, mode='bot')
        assert asks(own, op='hint', **here(state)) == dict(choice=None, decision=state['ask']['decision'])
        for mode in ('guided', 'extra', 'extra_ranked'):
            state = begin(own, mode=mode)
            assert refusal(asks, own, op='hint', **here(state))


def test_search_keeps_only_the_actual_visible_look() -> None:
    with ExitStack() as stack:
        own = table(stack)
        state = nami(own, 4)
        search = own.update(dict(op='move', choice=0, **here(state)))
        looked = next(e for e in search['events'] if e['kind']=='cards_looked_at')
        assert search.get('looked') == looked['cards'] and len(looked['cards']) == 5
        assert len(search['ask']['options']) == 2
        assert own.update(dict(op='state'))['looked'] == looked['cards']
        # A later choice cannot inherit an earlier search. Going back has to reconstruct the right set.
        picked = own.update(dict(op='move', choice=0, **here(search)))
        assert 'looked' not in picked
        back = own.update(dict(op='takeback', **here(picked)))
        assert back['looked'] == looked['cards']
        other = nami(own, 25)
        assert other['ask']['choices'][0]['number'] == 'OP17-086'
        cost = own.update(dict(op='move', choice=0, **here(other)))
        assert cost['ask']['kind']=='yes_no' and 'looked' not in cost
        # Cards the other seat alone looked at, hidden choices, and a shuffle after the look all clear the context.
        select = gui.play.looked_at
        assert not select(search['ask'], [dict(looked, seat=2, cards=None)], 1)
        assert not select(search['ask'], [looked, dict(kind='deck_shuffled', seat=1)], 1)
        assert not select(dict(search['ask'], options=[dict(id=1, number=None)]), [looked], 1)


def test_each_room_seat_can_reopen_only_its_own_search() -> None:
    """Play the same search on both sides of a private match. The other seat never gets those faces or a hint."""
    sample = example()
    with ExitStack() as stack:
        own = table(stack)
        room = own.rooms.update

        def play(player: dict[str, Any], op: str, **args: Any) -> dict[str, Any]:
            return room(dict(op=op, code=player['code'], key=player['key'], **args))['state']

        for seat, first, seed, eligible in ((0, 'host', 4, 2), (1, 'guest', 6, 3)):
            decks = [sample['deck'], sample['opponent']]
            host = room(dict(op='create', first=first, deck=decks[seat]))
            guest = room(dict(op='join', code=host['code'], deck=decks[1-seat]))
            players = [host, guest]
            with patch.dict(gui.play.PEOPLE, seed=seed):
                state = play(host, 'start')
            for _ in range(2):
                assert state['ask']['kind'] in ('mulligan', 'waiting')
                state = play(players[state['ask']['deciding_seat']-1], 'move', choice=0, **here(state))
            state = play(players[seat], 'poll')
            choice = next(m for m in state['ask']['choices'] if m['do']=='play_card' and m['number']=='OP01-016')
            mine = play(players[seat], 'move', choice=choice['n'], **here(state))
            other = play(players[1-seat], 'poll')
            assert len(mine['ask']['options']) == eligible and len(mine['looked']) == 5
            assert all(c['number'] in mine['cards'] and c['number'] not in other['cards'] for c in mine['looked'])
            assert play(players[seat], 'poll')['looked'] == mine['looked']
            assert 'looked' not in other and other['view']['opponent']['hand'] is None
            assert refusal(asks, own, op='hint', **here(mine))
            room(dict(op='leave', code=host['code'], key=host['key']))


CASES = [test_hint_is_a_real_legal_move_and_cannot_play_for_you, test_hints_stay_out_of_counted_games,
         test_search_keeps_only_the_actual_visible_look, test_each_room_seat_can_reopen_only_its_own_search]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
