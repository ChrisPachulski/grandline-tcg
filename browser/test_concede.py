"""Checks that a solo match can be given up at any moment and stays over: the table, its save file, and a captain's store.
Run it bare, or through python3 -m unittest discover -s browser.
"""

###############
# Imports and constants
###############

import contextlib
import json
import secrets
import tempfile
import threading
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast
from unittest import mock

if __package__:
    from . import gui, host_store
else:
    import gui
    import host_store

LOSS = dict(winner=2, reason='concession', draw=False)
MATCHES: tuple[dict[str, Any], ...] = (
    dict(level='fast'), dict(level='full', first='ai'), dict(level='rookie', style='pressure'), dict(mode='guided'),
    dict(mode='extra_ranked'))


###############
# Helpers
###############


@contextlib.contextmanager
def engines() -> Iterator[tuple[Path, Callable[[], gui.Table]]]:
    """A temporary folder and a function that opens a table on one engine."""
    with contextlib.ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        process = stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))
        yield folder, lambda: gui.Table(process, restart=lambda: process)


def refused(send: Callable[[dict[str, Any]], object], command: dict[str, Any], reason: str = '') -> bool:
    """Whether the command raises ValueError mentioning the reason."""
    try:
        send(command)
    except ValueError as error:
        return reason in str(error)
    return False


def at(state: dict[str, Any]) -> dict[str, Any]:
    """The match and decision a page sends back with its next command."""
    return dict(token=state['token'], decision=state['ask']['decision'])


def board(state: dict[str, Any]) -> dict[str, Any]:
    """The view without the engine's game number, which each table counts for itself."""
    return {k: v for k, v in state['view'].items() if k != 'game'}


def begin(table: gui.Table, **settings: Any) -> dict[str, Any]:
    """A new match, played with the first listed choice until the computer is to decide."""
    state = table.update(dict(op='new', **at(table.update(dict(op='state'))), **{'seed': 11, **settings}))
    while state['ask']['kind'] != 'waiting':
        state = table.update(dict(op='move', **at(state), choice=state['ask']['choices'][0]['n']))
    return state


def solo(store: host_store.Store, device: str, op: str = 'state', **data: Any) -> dict[str, Any]:
    """One /table request for this device's captain."""
    return cast(dict, store.request('/table', dict(profileDevice=device, op=op, **data)))


def gains(reply: dict[str, Any]) -> list[Any]:
    """Everything of a captain's that a finished match can add to."""
    record = reply['profile']
    return [record['captain'].get(k) for k in ('xp', 'packs', 'berries', 'pearls', 'awards', 'claimed', 'paid', 'owned')] + [
        record.get('rank', 0), record.get('draftRank', 0)]


def claim(name: str) -> dict[str, Any]:
    """A request for an achievement's reward."""
    return dict(op='claim', claim=name, nonce=secrets.token_hex(16))


def slow(asked: threading.Event, answer: threading.Event, chosen: dict[str, Any]) -> Callable[..., dict[str, Any]]:
    """A computer that says when it is asked, and answers when it is told to."""
    def think(*_: Any) -> dict[str, Any]:
        """ai_worker.think's place."""
        asked.set()
        answer.wait(60)
        return chosen
    return think


def profile(store: host_store.Store, device: str, op: str = 'read', **data: Any) -> dict[str, Any]:
    """One /profile request."""
    return cast(dict, store.request('/profile', dict(op=op, device=device, **data)))


###############
# The table
###############


def test_a_conceded_match_is_a_finished_loss_and_stays_one() -> None:
    """In every kind of match, while the computer is to decide: a loss at once, no more moves, and over after a restart."""
    with engines() as (folder, opened):
        table = opened()
        table.checkpoint = folder / 'solo.json'
        for settings in MATCHES:
            state = begin(table, **settings)
            assert refused(table.update, dict(op='concede', token='another match', decision=0), 'changed'), settings
            assert table.update(dict(op='state'))['view'] == state['view'], settings
            # The page can be a decision behind the computer, so a concession names the match alone.
            over = table.update(dict(op='concede', token=state['token'], decision=state['ask']['decision'] - 1))
            assert over['view']['result'] == LOSS and table.finished, settings
            # The reply itself says that nothing was earned; a match under way says nothing about it.
            assert over['earned'] == 0 and 'earned' not in state, settings
            assert (over['ask']['kind'], over['ask']['yours'], 'choices' in over['ask']) == ('game_over', False, False)
            # The computer's cards are no better known than before.
            assert over['view']['opponent'] == state['view']['opponent'] and over['view']['opponent']['hand'] is None
            for op in ('advance', 'move'):
                for known in (at(state), at(over)):
                    assert refused(table.update, dict(op=op, choice=0, **known)), (settings, op)
            assert table.update(dict(op='concede', token=state['token']))['view'] == over['view'], settings
            assert table.update(dict(op='state'))['view'] == over['view'], settings
            # The app starts again and reads its save.
            again = opened()
            again.checkpoint = table.checkpoint
            back = again.update(dict(op='state'))
            assert again.recovery == 'restored' and again.finished, settings
            assert (board(back), back['ask']['kind'], back['token']) == (board(over), 'game_over', state['token']), settings
            assert back['earned'] == 0, settings
            assert refused(again.update, dict(op='advance', **at(state)), 'changed'), settings
        assert begin(table)['view']['result'] is None and not table.finished


def test_the_players_own_decision_can_be_left_open() -> None:
    """Conceding on the opening hand ends the match, and the next one starts from there."""
    with engines() as (_, opened):
        table = opened()
        state = table.update(dict(op='state'))
        assert state['ask']['kind'] == 'mulligan'
        over = table.update(dict(op='concede', **at(state)))
        assert over['view']['result'] == LOSS and over['view']['you'] == state['view']['you']
        assert table.update(dict(op='new', **at(over)))['view']['result'] is None


def test_a_concession_does_not_wait_for_the_computer() -> None:
    """The match ends while the computer's move is still being chosen, and that move is then refused, Admiral included."""
    with engines() as (_, opened):
        table = opened()
        table.ai = table.admiral = gui.ai_worker.pool(mock.Mock(side_effect=OSError))
        for level in ('full', gui.play.ADMIRAL):
            state = begin(table, level=level)
            asked, answer = threading.Event(), threading.Event()
            chosen = dict(seat=2, decision=state['ask']['decision'], answer=dict(do='keep_hand'))
            advance = dict(op='advance', **at(state))

            with mock.patch.object(gui.ai_worker, 'think', slow(asked, answer, chosen)):
                thinking = threading.Thread(target=table.think, args=(advance,))
                thinking.start()
                assert asked.wait(60), level
                over = table.update(dict(op='concede', token=state['token']))
                assert thinking.is_alive(), level
                answer.set()
                thinking.join(60)
                assert table.think(advance) is None, level
            assert over['view']['result'] == LOSS, level
            assert refused(table.update, dict(advance, _ai=chosen), 'changed'), level
            assert table.update(dict(op='state'))['view'] == over['view'], level


def test_a_match_already_over_keeps_its_result() -> None:
    """A concession that arrives after the last move changes nothing."""
    with engines() as (_, opened):
        table = opened()
        state = table.update(dict(op='state'))
        call = table.call
        won = dict(winner=1, reason='life', draw=False)

        def ended(op: str, **args: Any) -> dict[str, Any]:
            """The engine's answers with the match won."""
            return dict(state['view'], result=won) if op == 'view' else call(op, **args)

        with mock.patch.object(table, 'call', ended):
            assert table.update(dict(op='concede', token=state['token']))['view']['result'] == won
        assert not table.conceded


###############
# A captain's store
###############


def test_a_captains_conceded_match_comes_back_finished() -> None:
    """It is in the history once and pays nothing, and after a restart it is over and not offered again."""
    with engines() as (folder, opened):
        device = secrets.token_hex(32)
        store = host_store.Store(folder / 'host', opened())
        before = profile(store, device, 'enable', library={})['profile']
        state = solo(store, device)
        state = solo(store, device, 'new', **at(state), seed=4)
        state = solo(store, device, 'move', **at(state), choice=0)
        over = solo(store, device, 'concede', token=state['token'])
        solo(store, device, 'concede', token=state['token'])
        after = profile(store, device)
        assert gains(after) == gains(dict(profile=before))
        assert refused(lambda command: profile(store, device, **command), claim('First voyage'), 'unavailable')
        assert [(r['token'], r['result'], r['mode']) for r in after['profile']['results']] == [(state['token'], LOSS, 'bot')]
        assert [(r['first'], r['level'], 'style' in r) for r in after['profile']['results']] == [(True, 'fast', False)]
        assert after['solo'] is None and store.status()['solos'] == 0
        store.close()

        store = host_store.Store(folder / 'host', opened())
        back = solo(store, device)
        assert (back['token'], back['view'], back['ask']) == (state['token'], over['view'], over['ask'])
        assert profile(store, device)['solo'] is None
        assert refused(lambda command: solo(store, device, **command), dict(op='move', choice=0, **at(state)), 'changed')
        fresh = solo(store, device, 'new', **at(back), seed=5)
        assert fresh['view']['result'] is None
        # A match that was not conceded is saved as it always was: this build and the one before write the same record.
        with store.db:
            store.checkpoint()
        assert 'conceded' not in json.loads(store.db.execute('SELECT body FROM solo_rows').fetchone()[0])
        store.close()

        store = host_store.Store(folder / 'host', opened())
        assert solo(store, device)['view'] == fresh['view'] and profile(store, device)['solo']['token'] == fresh['token']
        store.close()


def test_a_conceded_draft_match_is_a_loss_of_the_run() -> None:
    """A draft match can be given up like any other, and its run then counts one loss."""
    with engines() as (folder, opened):
        store = host_store.Store(folder / 'host', opened())
        run = dict(edition='OP-01', seed=14, picks=[0] * 72, results={}, chosen=[], opponent=0)
        pool = cast(dict, gui.formats.draft(store.table, run))
        usable = {n: [c for c in pool['pool'] if c in pool['playable'][n]] for n in pool['leaders']}
        leader = max(usable, key=lambda n: len(usable[n]))
        device = secrets.token_hex(32)
        profile(store, device, 'enable', library=dict(drafts={'OP-01': dict(run, leader=leader, chosen=usable[leader][:30])}))
        kept = profile(store, device)['profile']['drafts']['OP-01']
        state = solo(store, device, 'new', **at(solo(store, device)), mode='draft', first='roll', level='fast',
                     draft=dict(kept, opponent=0))
        before = profile(store, device)
        solo(store, device, 'concede', token=state['token'])
        after = profile(store, device)
        assert after['profile']['drafts']['OP-01']['results'] == {state['token']: False}
        assert gains(after) == gains(before)
        assert refused(lambda command: profile(store, device, **command), claim('Draft crew'), 'unavailable')
        store.close()


def test_a_match_played_to_a_loss_still_pays() -> None:
    """Losing on the board pays what it did before, and counts toward an achievement."""
    with engines() as (folder, opened):
        store = host_store.Store(folder / 'host', opened())
        device = secrets.token_hex(32)
        before = profile(store, device, 'enable', library={})['profile']['captain']
        state = solo(store, device, 'new', **at(solo(store, device)), seed=4, level='rookie')
        while not state['view']['result']:
            if state['ask']['kind'] == 'waiting':
                state = solo(store, device, 'advance', **at(state))
                continue
            # The player passes every turn and defends nothing.
            passing = ('end_turn', 'no_block', 'no_counter', 'skip_trigger')
            choices = state['ask']['choices']
            chosen = next((c for c in choices if c['do'] in passing), choices[0])
            state = solo(store, device, 'move', **at(state), choice=chosen['n'])
        assert (state['view']['result']['winner'], state['view']['result']['reason']) == (2, 'life')
        after = profile(store, device)['profile']
        assert after['captain']['xp'] == before['xp'] + 100
        assert after['captain']['berries'] == before['berries'] + 100
        assert after['captain']['awards'] == {state['token']: 100}
        assert 'brought' not in after['results'][-1]
        assert (after['results'][-1]['first'], after['results'][-1]['level']) == (True, 'rookie')
        assert profile(store, device, **claim('First voyage'))['paid'] == 100
        store.close()


###############
# Run
###############

CASES = (test_a_conceded_match_is_a_finished_loss_and_stays_one, test_the_players_own_decision_can_be_left_open,
         test_a_concession_does_not_wait_for_the_computer, test_a_match_already_over_keeps_its_result,
         test_a_captains_conceded_match_comes_back_finished, test_a_conceded_draft_match_is_a_loss_of_the_run,
         test_a_match_played_to_a_loss_still_pays)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
