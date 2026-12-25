"""Checks that an event match is settled once: whatever way a player leaves it, it is the match they come back to, and giving it up is a loss.
Run it through python3 -m unittest discover -s browser -p test_fair_runs.py.
"""

###############
# Imports and constants
###############

import contextlib
import secrets
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast
from unittest import mock

if __package__:
    from . import formats, gui, host_store, pools
    from .test_concede import at, board, engines, profile, refused, solo
else:
    import formats
    import gui
    import host_store
    import pools
    from test_concede import at, board, engines, profile, refused, solo

SET = 'OP-01'
RANKED = ('standard_ranked', 'extra_ranked')
LOST = dict(winner=2, reason='concession', draw=False)


###############
# Helpers
###############


def runs(table: gui.Table) -> dict[str, dict[str, Any]]:
    """A Draft and a Sealed run with their decks built, as a browser keeps them."""
    draft = dict(edition=SET, seed=14, picks=[0] * formats.DRAFT_PICKS, results={}, chosen=[], opponent=0)
    seen = cast(dict, formats.draft(table, draft))
    usable = {n: [c for c in seen['pool'] if c in seen['playable'][n]] for n in seen['leaders']}
    lead = max(usable, key=lambda n: len(usable[n]))
    leader, chosen = pools.captain(table, SET, pools.flat(pools.deal(table, SET, 14, 0)), [])
    return dict(draft=dict(draft, leader=lead, chosen=usable[lead][:formats.DRAFT_DECK]),
                pool=dict(edition=SET, rules=pools.EVENT['rules'], seed=14, opened=pools.EVENT['packs'], leader=leader, chosen=chosen,
                          level='fast', results={}))


@contextlib.contextmanager
def hosted() -> Iterator[tuple[Callable[[], host_store.Store], str, Path]]:
    """A way to open a captain's store, again after a restart, the device of the captain in it, and the folder. Both runs are ready."""
    with engines() as (folder, opened):
        device = secrets.token_hex(32)
        store = host_store.Store(folder / 'host', opened())
        ready = runs(store.table)
        profile(store, device, 'enable', library=dict(drafts={SET: ready['draft']}, pools={SET: ready['pool']}))
        store.close()
        yield lambda: host_store.Store(folder / 'host', opened()), device, folder


def kept(store: host_store.Store, device: str, mode: str) -> dict[str, Any]:
    """The captain's run of an event."""
    return profile(store, device)['profile'][formats.RUNS[mode]][SET]


def begin(store: host_store.Store, device: str, mode: str) -> dict[str, Any]:
    """What a page sends to play a run's next match."""
    run = kept(store, device, mode)
    crews = formats.CAPTAINS if mode == 'draft' else pools.EVENT['captains']
    return dict(op='new', mode=mode, first='roll', level='fast', **{mode: dict(run, opponent=len(run['results']) % crews)})


def under_way(send: Callable[..., dict[str, Any]], state: dict[str, Any]) -> dict[str, Any]:
    """The match some decisions on, at a question of the player's."""
    for n in range(5):
        if n:
            state = send(op='move', **at(state), choice=state['ask']['choices'][0]['n'])
        while state['ask']['kind'] == 'waiting':
            state = send(op='advance', **at(state))
    assert not state['view']['result']
    return state


def modern(table: gui.Table) -> dict[str, Any]:
    """Two decks that every constructed format allows."""
    deck = next(d for d in formats.library(table)['decks'] if d['standard'] and not d['problems'])
    return dict.fromkeys(('deck', 'opponent'), dict(leader=deck['leader'], cards=deck['cards']))


def started(store: host_store.Store, device: str, mode: str) -> dict[str, Any]:
    """A run's next match, some decisions in."""
    send = lambda **data: solo(store, device, **data)
    return under_way(send, send(**begin(store, device, mode), **at(send())))


def turned_away(store: host_store.Store, device: str, command: dict[str, Any], reason: str = gui.UNSETTLED) -> bool:
    """Whether the store refuses a captain's command for this reason."""
    return refused(lambda data: solo(store, device, **data), command, reason)


def same(one: dict[str, Any], other: dict[str, Any]) -> bool:
    """Two replies show the same match at the same question."""
    return (one['token'], board(one), one['ask']['choices']) == (other['token'], board(other), other['ask']['choices'])


###############
# The ways out of an event match, with a captain kept on the Mac
###############


def test_a_new_match_never_takes_its_place() -> None:
    """New match, the event's own page and the other event's are refused alike, and the match is still there."""
    for mode, other in (('draft', 'pool'), ('pool', 'draft')):
        with hosted() as (opens, device, _):
            store = opens()
            state = started(store, device, mode)
            seed = store.solos[cast(str, store.profiles.owner(device))].settings['seed']
            for command in (begin(store, device, mode), begin(store, device, other), dict(op='new', mode='bot'), dict(op='new', mode='guided')):
                assert turned_away(store, device, dict(command, **at(state))), command['mode']
            assert same(solo(store, device), state) and kept(store, device, mode)['results'] == {}
            assert store.solos[cast(str, store.profiles.owner(device))].settings['seed'] == seed
            store.close()


def test_leaving_the_table_or_closing_the_app_keeps_it() -> None:
    """The page leaves, the app closes and opens again: the same seed, position and question, and the run still open."""
    for mode in formats.RUNS:
        with hosted() as (opens, device, _):
            store = opens()
            state = started(store, device, mode)
            owner = cast(str, store.profiles.owner(device))
            settings = store.solos[owner].settings
            listed = profile(store, device)['solo']
            assert (listed['token'], listed['binding'], listed['settings']) == (state['token'], True, {'mode': mode, mode: {'edition': SET}})
            store.close()
            store = opens()
            assert store.solos[owner].settings == settings
            assert same(solo(store, device), state) and profile(store, device)['solo'] == listed
            assert turned_away(store, device, dict(begin(store, device, mode), **at(state)))
            assert kept(store, device, mode)['results'] == {}
            store.close()


def test_conceding_it_is_one_loss_and_frees_the_table() -> None:
    """The run counts the match once, also when it is conceded twice, and only then plays the next one."""
    for mode in formats.RUNS:
        with hosted() as (opens, device, _):
            store = opens()
            state = started(store, device, mode)
            over = solo(store, device, 'concede', token=state['token'])
            solo(store, device, 'concede', token=state['token'])
            assert over['view']['result'] == LOST and 'binding' not in over
            assert kept(store, device, mode)['results'] == {state['token']: False} and profile(store, device)['solo'] is None
            after = solo(store, device, **begin(store, device, mode), **at(over))
            assert after['token'] != state['token'] and after['binding']
            store.close()


def test_discarding_it_from_another_device_is_a_concession() -> None:
    """Captain sync can throw a solo match away. One of a run is given up by that, and a stale page's request does nothing."""
    for mode in formats.RUNS:
        with hosted() as (opens, device, _):
            store = opens()
            state = started(store, device, mode)
            assert turned_away(store, device, dict(op='discard', token='another match'), 'changed')
            solo(store, device, 'discard', token=state['token'])
            assert kept(store, device, mode)['results'] == {state['token']: False}
            assert solo(store, device)['view']['result'] == LOST
            # Any other solo match is thrown away as before, and so is one that is over.
            bot = solo(store, device, 'new', **at(solo(store, device)), mode='bot')
            assert solo(store, device, 'discard', token=bot['token']) == {'discarded': True}
            assert kept(store, device, mode)['results'] == {state['token']: False}
            store.close()


###############
# The same ways out where the table keeps the match itself
###############


def test_a_table_of_its_own_holds_to_it_too() -> None:
    """Without a captain on the Mac: the save file brings the match back, and no new one takes its place before it is conceded."""
    with engines() as (folder, opened):
        table = opened()
        table.checkpoint = folder / 'solo.json'
        for mode, run in runs(table).items():
            command = dict(op='new', mode=mode, first='roll', level='fast', **{mode: dict(run, opponent=0)})
            send = lambda table=table, **data: table.update(data)
            state = under_way(send, send(**command, **at(send(op='state'))))
            assert state['binding'] is True
            again = opened()
            again.checkpoint = table.checkpoint
            back = again.update(dict(op='state'))
            assert again.recovery == 'restored' and same(back, state) and again.settings == table.settings
            for one in (table, again):
                assert refused(one.update, dict(command, **at(state)), gui.UNSETTLED) and refused(one.update, dict(op='new', **at(state)), gui.UNSETTLED)
            over = send(op='concede', token=state['token'])
            assert over['view']['result'] == LOST and 'binding' not in over
        assert 'binding' not in table.update(dict(op='new', **at(over)))


###############
# Which matches
###############


def test_ranked_matches_are_settled_the_same_way() -> None:
    """A ranked match against the computer is never left for a fresh one either; giving it up costs the rank its step."""
    with hosted() as (opens, device, _):
        store = opens()
        for lost, mode in enumerate(RANKED, 1):
            with store.db:                                        # a rank that has a step to lose
                owner = cast(str, store.profiles.owner(device))
                store.profiles.save(owner, dict(store.profiles.read(owner), rank=5))
            state = solo(store, device, 'new', **at(solo(store, device)), mode=mode, **modern(store.table))
            assert state['binding'] and turned_away(store, device, dict(op='new', mode='bot', **at(state)))
            solo(store, device, 'concede', token=state['token'])
            after = profile(store, device)['profile']
            assert after['rank'] == 4 and len(after['results']) == lost
        store.close()


def test_every_other_match_gives_way_as_before() -> None:
    """Bot Match, the lesson and the unranked formats are replaced by the next match, and nothing says they bind."""
    with engines() as (_, opened):
        table = opened()
        for mode in formats.MODES:
            with mock.patch.dict(table.settings if table.game else (table.update(dict(op='state')) and table.settings), mode=mode):
                assert table.binding() is (mode in formats.RUNS or mode in RANKED), mode
        for mode in ('bot', 'guided', 'standard', 'extra', 'bot'):
            state = table.update(dict(op='new', **at(table.update(dict(op='state'))), mode=mode, **modern(table)))
            assert state['settings']['mode'] == mode and 'binding' not in state


def test_a_match_no_engine_here_can_go_on_with_binds_nobody() -> None:
    """The level Admiral can be gone after an update. Its match cannot be finished, so another may take its place."""
    with engines() as (_, opened):
        table = opened()
        table.update(dict(op='state'))
        with mock.patch.dict(table.settings, mode='pool', level=gui.play.ADMIRAL):
            assert table.admiral is None and not table.binding()
            with mock.patch.object(table, 'admiral', []):
                assert table.binding()


###############
# Run
###############

CASES = (test_a_new_match_never_takes_its_place, test_leaving_the_table_or_closing_the_app_keeps_it,
         test_conceding_it_is_one_loss_and_frees_the_table, test_discarding_it_from_another_device_is_a_concession,
         test_a_table_of_its_own_holds_to_it_too, test_ranked_matches_are_settled_the_same_way,
         test_every_other_match_gives_way_as_before, test_a_match_no_engine_here_can_go_on_with_binds_nobody)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
