"""The level Admiral: its moves come from the Rust server, the match stays on the table's own engine, and a table whose
Rust server is missing, broken, stuck or dying offers no such level or says so, and plays everything else as before."""

###############
# Imports and constants
###############

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

if __package__:
    from . import ai_worker, gui, host_store, play, test_ai_worker, test_progress
else:
    import ai_worker
    import gui
    import host_store
    import play
    import test_ai_worker
    import test_progress

ADMIRAL = {**test_ai_worker.SETTINGS, 'level': play.ADMIRAL, 'seed': 33}
DECISIONS = 400                 # more than any match here needs


###############
# Tables with and without the Rust server
###############


@contextlib.contextmanager
def tables() -> Iterator[tuple[Path, Callable[..., gui.Table]]]:
    """A save path and a function that makes a table the way gui.py does, all cleaned up afterwards."""
    with contextlib.ExitStack() as stack:
        save = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'solo.json'
        log = stack.enter_context(tempfile.TemporaryFile())

        def launch() -> subprocess.Popen:
            return stack.enter_context(play.open_server(log))

        def make(checkpoint: Path | None = None, offered: bool = True) -> gui.Table:
            table = gui.Table(launch(), checkpoint, restart=launch)
            table.ai = ai_worker.pool(launch)
            assert gui.offer_admiral(table, stack, log) == offered
            return table

        yield save, make


def built() -> None:
    """Skip a case that needs the Rust server where none is built; ./check builds it first and forbids the skip."""
    if play.admiral_server() is None:
        if os.environ.get('GRANDLINE_NEED_ADMIRAL') == '1':
            raise AssertionError('the Rust server is not built')
        raise unittest.SkipTest('needs the Rust server: cargo build --release in engine-rs')


@contextlib.contextmanager
def stand_in(text: str) -> Iterator[Path]:
    """A script in the Rust server's place."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / 'grandline-engine'
        file.write_text(f'#!{sys.executable}\n{text}', encoding='utf-8')
        file.chmod(0o755)
        with patch.dict(os.environ, GRANDLINE_ADMIRAL=str(file)):
            yield file


def idle(kept: list[subprocess.Popen], text: str) -> subprocess.Popen:
    """An engine process that never answers, kept in a list for close."""
    kept.append(subprocess.Popen([sys.executable, '-c', text], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
    return kept[-1]


def close(kept: list[subprocess.Popen]) -> None:
    """Close what is left of idle's processes."""
    # Not communicate(): on Python 3.11 it flushes stdin first, and fails on one the worker has already closed.
    for process in kept:
        for pipe in (process.stdin, process.stdout):
            if pipe and not pipe.closed:
                with contextlib.suppress(BrokenPipeError):
                    pipe.close()
        process.wait(timeout=5)


def begin(table: gui.Table, **settings: Any) -> dict[str, Any]:
    """A new match with ADMIRAL and any other settings."""
    state = table.update(dict(op='state'))
    return table.update(dict(op='new', token=state['token'], decision=state['ask']['decision'], **{**ADMIRAL, **settings}))


def refused(table: gui.Table, data: dict[str, Any]) -> str:
    """The message a refused command gives."""
    try:
        table.update(data)
    except ValueError as error:
        return str(error)
    raise AssertionError('accepted')


def to_computer(table: gui.Table, state: dict[str, Any]) -> dict[str, Any]:
    """Play on until the computer has to choose."""
    for _ in range(DECISIONS):
        if state['ask']['kind'] == 'waiting':
            return state
        state, _ = test_ai_worker.play(table, state, 1)
    raise AssertionError('the computer never had a choice')


###############
# Cases
###############


def test_a_whole_match() -> None:
    """Every computer move of a match comes from the Rust server; the match saves, loads without that server, replays
    from its seed move for move, and a rematch starts."""
    built()
    with tables() as (save, make):
        table = make(save)
        assert json.loads(table.catalog)['admiral'] is True and json.loads(table.guest_catalog)['admiral'] is True
        ordinary = table.ai
        table.ai = None                                      # no other engine may answer for this level
        state, chosen = test_ai_worker.play(table, begin(table), DECISIONS)
        table.ai = ordinary
        moves = [m for turn in table.ai_turns.values() for m in turn]
        assert state['view']['result'] and chosen == len(moves) > 10, (chosen, len(moves))
        with patch.dict(os.environ, GRANDLINE_ADMIRAL=''):
            restored = make(save, offered=False).update(dict(op='state'))
        assert gui.Table.fingerprint(restored) == gui.Table.fingerprint(state)
        assert restored['settings']['level'] == play.ADMIRAL
        again, _ = test_ai_worker.play(table, begin(table, **{k: state['settings'][k] for k in ('seed', 'deck', 'opponent')}), DECISIONS)
        assert [m for turn in table.ai_turns.values() for m in turn] == moves
        rematch = table.update(dict(op='new', token=again['token'], decision=again['ask']['decision'],
                                    **{**again['settings'], 'seed': None}))
        assert rematch['settings']['level'] == play.ADMIRAL and rematch['token'] != again['token']


def test_a_match_saved_half_way() -> None:
    """A match left on the computer's turn goes on from its save, with the Rust server started afresh."""
    built()
    with tables() as (save, make):
        table = make(save)
        state = to_computer(table, test_ai_worker.play(table, begin(table), 14)[0])
        again = make(save)
        restored = again.update(dict(op='state'))
        assert again.recovery == 'restored' and gui.Table.fingerprint(restored) == gui.Table.fingerprint(state)
        first, move = test_ai_worker.advance(table, state)
        second, other = test_ai_worker.advance(again, restored)
        assert move is not None and move == other
        assert gui.Table.fingerprint(first) == gui.Table.fingerprint(second)


def test_no_server_no_level() -> None:
    """Without the Rust server the catalog says nothing, the level is refused in plain words and other levels play."""
    with patch.dict(os.environ, GRANDLINE_ADMIRAL=''), tables() as (_, make):
        table = make(offered=False)
        assert 'admiral' not in json.loads(table.catalog)
        state = table.update(dict(op='state'))
        said = refused(table, dict(op='new', token=state['token'], decision=state['ask']['decision'], **ADMIRAL))
        assert 'not available' in said, said
        _, chosen = test_ai_worker.play(table, test_ai_worker.begin(table), 20)
        assert chosen > 3


def test_a_broken_server_is_not_offered() -> None:
    """A file that cannot run, one that fails, one that answers something else, one without the level, one that hangs."""
    hello = 'import json; print(json.dumps({"id": 1, "ok": True, "result": {"ai_levels": %s}}))'
    texts = ('raise SystemExit(3)', 'print("hello")', 'print("[]")', hello % '["fast", "full"]', 'import time; time.sleep(60)')
    with patch.object(play, 'ADMIRAL_START', 1.0):
        for text in texts:
            with stand_in(text) as file:
                assert play.admiral_server() == file and not play.knows_admiral(file), text
        with stand_in('') as file:
            file.chmod(0o600)
            assert not play.knows_admiral(file)
    with stand_in(hello % '["admiral", "fast"]') as file:
        assert play.knows_admiral(file)


def test_no_rival_plays_it() -> None:
    """The level has no rival styles."""
    built()
    with tables() as (_, make):
        table = make()
        state = table.update(dict(op='state'))
        said = refused(table, dict(op='new', token=state['token'], decision=state['ask']['decision'], **ADMIRAL, style='guard'))
        assert 'Rivals' in said, said


def test_a_dying_server() -> None:
    """A Rust server killed in a match is started again. One that no longer starts leaves the match as it was, says so
    and holds nothing else up; the match goes on once the server is back."""
    built()
    with tables() as (_, make):
        table = make()
        assert table.admiral is not None
        state = to_computer(table, test_ai_worker.play(table, begin(table), 14)[0])
        worker = ai_worker.pick(table.admiral, str(table.game))
        process = worker['process']
        assert process is not None
        process.kill()
        process.wait(timeout=5)
        state, move = test_ai_worker.advance(table, state)
        assert move is not None
        state = to_computer(table, state)

        good, process = worker['launch'], worker['process']
        assert process is not None
        process.kill()
        process.wait(timeout=5)
        gone: list[subprocess.Popen] = []
        worker['launch'] = lambda: idle(gone, '')
        data = dict(op='advance', token=state['token'], decision=state['ask']['decision'])
        assert table.think(data) is None
        said = refused(table, data)
        assert 'Your match is safe' in said, said
        assert gui.Table.fingerprint(table.update(dict(op='state'))) == gui.Table.fingerprint(state)
        assert table.call('hello')['ai_levels'] and 'waiting' in table.rooms.update(dict(op='available'))
        worker['launch'] = good
        state, move = test_ai_worker.advance(table, state)
        assert move is not None
        close(gone)


def test_a_stuck_server() -> None:
    """A Rust server that stops answering is ended after the limit, and the player is told."""
    built()
    with tables() as (_, make), patch.object(ai_worker, 'ADMIRAL_LIMIT', 0.5):
        table = make()
        assert table.admiral is not None
        state = to_computer(table, begin(table))
        stuck: list[subprocess.Popen] = []

        for worker in table.admiral:
            worker['launch'] = lambda: idle(stuck, 'import time; time.sleep(60)')
            ai_worker.stop(worker)
        assert 'did not answer' in refused(table, dict(op='advance', token=state['token'], decision=state['ask']['decision'],
                                                       _ai=table.think(dict(op='advance', token=state['token'], decision=state['ask']['decision']))))
        assert len(stuck) == 2 and all(process.poll() is not None for process in stuck)
        close(stuck)


def test_a_wrong_answer_is_not_shown() -> None:
    """An answer the table's engine refuses, or of another shape, leaves the match as it was and says nothing of what it
    held: the engine's own refusal prints the answer, which can name a card of the computer's hand."""
    built()
    with tables() as (_, make):
        table = make()
        assert table.admiral is not None
        state = to_computer(table, begin(table))
        now = state['ask']['decision']
        secret = dict(do='play_card', card=99999, number='OP01-001')
        wrong: list[Any] = [dict(seat=2, decision=now, answer=secret), dict(seat=2, decision=now + 7, answer=secret),
                            dict(seat=1, decision=now, answer=secret), dict(seat=2, decision=now, answer=[1]), 5, [], 'x', {}]
        for answer in wrong:
            said = refused(table, dict(op='advance', token=state['token'], decision=now, _ai=answer))
            assert said == gui.NO_ANSWER, (answer, said)
            assert gui.Table.fingerprint(table.update(dict(op='state'))) == gui.Table.fingerprint(state)
        worker = ai_worker.pick(table.admiral, str(table.game))
        asked = ai_worker.request
        for reply in (None, 5, [], {}, dict(trace=None), dict(trace=3), dict(trace=[])):
            def odd(who: ai_worker.Worker, op: str, reply: Any = reply, **args: Any) -> Any:
                return reply if op == 'ai' else asked(who, op, **args)
            with patch.object(ai_worker, 'request', odd):
                assert table.think(dict(op='advance', token=state['token'], decision=now)) is None, reply
        state, move = test_ai_worker.advance(table, state)
        assert move is not None and worker['process'] is not None


def test_quitting_does_not_wait_for_a_stuck_server() -> None:
    """The app ends at once while the Rust server hangs over a decision, and leaves none behind. The request still open
    gets a plain sentence."""
    hangs = ('import json, sys, time\nline = json.loads(sys.stdin.readline())\n'
             'if line["op"] != "hello": time.sleep(60)\n'
             'print(json.dumps({"id": line["id"], "ok": True, "result": {"ai_levels": ["admiral"]}}), flush=True)')
    with stand_in(hangs):
        with tables() as (_, make):
            table = make()
            assert table.admiral is not None
            state = to_computer(table, begin(table))
            data = dict(op='advance', token=state['token'], decision=state['ask']['decision'])
            said: list[str] = []
            thinking = threading.Thread(target=lambda: said.append(refused(table, dict(data, _ai=table.think(data)))))
            thinking.start()
            worker = ai_worker.pick(table.admiral, str(table.game))
            for _ in range(100):
                if worker['process'] is not None:
                    break
                time.sleep(0.05)
            process = worker['process']
            assert process is not None
            time.sleep(0.3)
            assert thinking.is_alive() and process.poll() is None
            closing = time.monotonic()
        assert time.monotonic() - closing < 5 and process.poll() is not None
        thinking.join(timeout=5)
        assert not thinking.is_alive() and worker['process'] is None
        closed = str(play.Closing())
        # The table's engine may or may not have been closed yet when the level gave up.
        assert said in ([closed], [gui.NO_ANSWER]), said
        assert refused(table, data) == closed and closed == 'Grandline is closing. Open it again to go on.'


def test_a_captain_on_a_host() -> None:
    """A linked captain's solo match on a private host plays the level, is kept by the host and goes on after a restart."""
    built()
    with tables() as (save, make):
        store = host_store.Store(save.parent / 'host', make())
        try:
            device, _ = test_progress.enable(store)
            state = test_progress.solo(store, device)
            state = test_progress.solo(store, device, 'new', token=state['token'], decision=state['ask']['decision'], **ADMIRAL)

            def one(state: dict[str, Any]) -> tuple[dict[str, Any], int]:
                """One decision of either seat, and whether the Rust server chose it."""
                data: dict[str, Any] = dict(token=state['token'], decision=state['ask']['decision'])
                if state['ask']['kind'] != 'waiting':
                    return test_progress.solo(store, device, 'move', choice=test_ai_worker.pick(state['ask']), **data), 0
                move = store.table.think(dict(data, op='advance', profileDevice=device), store)
                assert move is not None
                return test_progress.solo(store, device, 'advance', **data, _ai=move), 1

            chosen = 0
            for _ in range(30):
                state, by_admiral = one(state)
                chosen += by_admiral
            assert chosen > 5, chosen
            store.close()
            store = host_store.Store(save.parent / 'host', make())
            back = test_progress.solo(store, device)
            assert back['settings']['level'] == play.ADMIRAL and back['view'] == state['view']
            for _ in range(DECISIONS):
                if state['view']['result']:
                    break
                state, _ = one(state)
            assert state['view']['result']
        finally:
            store.close()


CASES = [test_a_whole_match, test_a_match_saved_half_way, test_no_server_no_level, test_a_broken_server_is_not_offered,
         test_no_rival_plays_it, test_a_dying_server, test_a_stuck_server, test_a_wrong_answer_is_not_shown,
         test_quitting_does_not_wait_for_a_stuck_server, test_a_captain_on_a_host]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """Run the cases above as unittest function cases."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
