"""AI workers: moves chosen outside the table lock match the engine's own, survive a lost mirror or process, and save."""

###############
# Imports and constants
###############

import contextlib
import subprocess
import tempfile
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

if __package__:
    from . import ai_worker, gui, host_store, test_progress
else:
    import ai_worker
    import gui
    import host_store
    import test_progress

SETTINGS = dict(deck='ST-01', opponent='ST-02', first='ai', level='fast', seed=21, mode='bot')
DECISIONS = 40                  # player and computer decisions per comparison game


###############
# Table helpers
###############


@contextlib.contextmanager
def tables() -> Iterator[tuple[Path, Callable[[], subprocess.Popen]]]:
    """A temporary save path and a function that starts an engine, both cleaned up afterwards."""
    with contextlib.ExitStack() as stack:
        save = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'solo.json'

        def launch() -> subprocess.Popen:
            return stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))

        yield save, launch


def table(launch: Callable[[], subprocess.Popen], save: Path | None = None, workers: int = 0) -> gui.Table:
    """A restartable table, with AI workers when asked."""
    made = gui.Table(launch(), save, restart=launch)
    made.ai = ai_worker.pool(launch, workers) if workers else None
    return made


def begin(t: gui.Table) -> dict[str, Any]:
    """A new match with SETTINGS."""
    state = t.update(dict(op='state'))
    return t.update(dict(op='new', token=state['token'], decision=state['ask']['decision'], **SETTINGS))


def pick(ask: dict[str, Any]) -> int:
    """A player who plays and attacks when it can, so computer turns have something to answer."""
    for kind in ('play_card', 'attack', 'give_don', 'no_block', 'no_counter'):
        found = [c for c in ask['choices'] if c['do'] == kind]
        if found:
            return found[0]['n']
    return ask['choices'][0]['n']


def advance(t: gui.Table, state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """One computer decision the way the HTTP handler makes it: a worker chooses, then the table applies."""
    data: dict[str, Any] = dict(op='advance', token=state['token'], decision=state['ask']['decision'])
    move = t.think(data)
    if move:
        data['_ai'] = move
    return t.update(data), move


def play(t: gui.Table, state: dict[str, Any], decisions: int) -> tuple[dict[str, Any], int]:
    """Play on for some decisions; also how many computer moves a worker chose."""
    chosen = 0
    for _ in range(decisions):
        if state['view']['result']:
            break
        if state['ask']['kind'] == 'waiting':
            state, move = advance(t, state)
            chosen += move is not None
        else:
            state = t.update(dict(op='move', token=state['token'], decision=state['ask']['decision'],
                                  choice=pick(state['ask'])))
    return state, chosen


###############
# Cases
###############


def test_worker_moves_match_engine_moves() -> None:
    """At the repeatable level a worker makes exactly the moves the table's own engine makes."""
    with tables() as (_, launch):
        with_workers, alone = table(launch, workers=2), table(launch)
        ours, chosen = play(with_workers, begin(with_workers), DECISIONS)
        theirs, none = play(alone, begin(alone), DECISIONS)
        assert chosen > 5 and none == 0, (chosen, none)
        assert with_workers.ai_turns == alone.ai_turns
        assert gui.Table.fingerprint(ours) == gui.Table.fingerprint(theirs)


def test_lock_is_free_while_thinking() -> None:
    """The table lock is released before the worker thinks, so rooms and other captains are not held up."""
    with tables() as (_, launch):
        t = table(launch, workers=1)
        state = begin(t)
        seen: list[bool] = []
        original = ai_worker.think

        def watched(workers: list[ai_worker.Worker], snap: ai_worker.Snapshot) -> dict[str, Any] | None:
            seen.append(t.lock.locked())
            return original(workers, snap)

        ai_worker.think = watched
        try:
            _, move = advance(t, state)
        finally:
            ai_worker.think = original
        assert seen == [False] and move is not None, (seen, move)


def test_mirror_rebuilds_after_divergence() -> None:
    """A mirror that points at the wrong game is rebuilt from the table's record before the worker answers."""
    with tables() as (_, launch):
        t, reference = table(launch, workers=1), table(launch)
        state, _ = play(t, begin(t), 10)
        expected, _ = play(reference, begin(reference), 10)
        worker = t.ai[0] if t.ai else None
        assert worker is not None and worker['mirrors']
        mirror = next(iter(worker['mirrors'].values()))
        mirror['game'] = ai_worker.request(worker, 'start', **dict(next(iter(t.games.values()))['setup'], seed=99))['game']
        state, chosen = play(t, state, 12)
        expected, _ = play(reference, expected, 12)
        assert chosen > 0 and t.ai_turns == reference.ai_turns


def test_worker_restarts_after_crash() -> None:
    """A worker whose engine died starts a new one and still chooses."""
    with tables() as (_, launch):
        t = table(launch, workers=1)
        state, _ = play(t, begin(t), 6)
        worker = t.ai[0] if t.ai else None
        assert worker is not None and worker['process'] is not None
        worker['process'].kill()
        worker['process'].wait(timeout=5)
        state, chosen = play(t, state, 10)
        assert chosen > 0


def test_save_restores_after_worker_moves() -> None:
    """A solo save made from worker moves loads in a new table and reaches the same board."""
    with tables() as (save, launch):
        t = table(launch, save, workers=1)
        state, chosen = play(t, begin(t), 20)
        assert chosen > 0 and save.exists()
        again = table(launch, save)
        restored = again.update(dict(op='state'))
        assert again.recovery == 'restored'
        assert gui.Table.fingerprint(restored) == gui.Table.fingerprint(state)


def test_captain_solo_on_the_host_uses_workers() -> None:
    """A linked captain's solo game on the private host gets worker moves, the same ones its own engine would make."""
    with tables() as (save, launch):
        store = host_store.Store(save.parent / 'host', table(launch, workers=2))
        try:
            device, _ = test_progress.enable(store)
            state = test_progress.solo(store, device)
            state = test_progress.solo(store, device, 'new', token=state['token'], decision=state['ask']['decision'],
                                       **SETTINGS)
            chosen = 0
            for _ in range(DECISIONS):
                if state['view']['result']:
                    break
                data: dict[str, Any] = dict(token=state['token'], decision=state['ask']['decision'])
                if state['ask']['kind'] == 'waiting':
                    move = store.table.think(dict(data, op='advance', profileDevice=device), store)
                    chosen += move is not None
                    state = test_progress.solo(store, device, 'advance', **dict(data, _ai=move) if move else data)
                else:
                    state = test_progress.solo(store, device, 'move', choice=pick(state['ask']), **data)
            reference = table(launch)
            play(reference, begin(reference), DECISIONS)
            assert chosen > 5, chosen
            assert store.solos[store.profiles.owner(device)].ai_turns == reference.ai_turns
        finally:
            store.close()


CASES = [test_worker_moves_match_engine_moves, test_lock_is_free_while_thinking, test_mirror_rebuilds_after_divergence,
         test_worker_restarts_after_crash, test_save_restores_after_worker_moves, test_captain_solo_on_the_host_uses_workers]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """Run the cases above as unittest function cases."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
