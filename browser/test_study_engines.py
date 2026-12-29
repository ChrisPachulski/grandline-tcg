"""The quick replay must agree with the reference on every frame, and an unavailable accelerator must not strand it."""

from contextlib import ExitStack
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import patch

if __package__:
    from . import play, study, test_admiral
    from .test_replays import asks, table
    from .test_study import here, practice
else:
    import play
    import study
    import test_admiral
    from test_replays import asks, table
    from test_study import here, practice


def test_independent_engine_and_fallback() -> None:
    test_admiral.built()
    with test_admiral.tables() as (_, make), ExitStack() as stack:
        reference = table(stack)
        fast = make()
        launch, fast.restart = fast.restart, None

        def compare(own: Any) -> tuple[list[dict], list[dict]]:
            sample = asks(own, op='example')
            start = sample['example']
            answer = asks(own, op='explore', ticket=sample['study']['ticket'], step=start)
            return sample['frames'], answer['lines']

        try:
            actual = compare(fast)
        except ValueError as error:
            raise AssertionError('a working Admiral engine must be able to replay and compare the sample on its own') from error
        fast.restart = launch
        assert len(actual[0]) == 92 and len(actual[1]) == 10
        assert compare(reference) == actual
        with patch.dict('os.environ', GRANDLINE_ADMIRAL=str(Path(__file__).with_name('absent-engine'))):
            assert compare(fast) == actual
        assert not reference.game and not fast.game


def test_practice_matches_the_reference_and_recovers_on_the_regular_engine() -> None:
    test_admiral.built()

    def shown(state: dict[str, Any]) -> dict[str, Any]:
        # Undo deliberately allocates a new game handle and a fresh command token.
        return {k: ({name: v for name, v in value.items() if name != 'game'} if k in ('ask', 'view') else value)
                for k, value in state.items() if k != 'token'}

    with test_admiral.tables() as (_, make), ExitStack() as stack:
        fast = make()
        reference = table(stack)
        original = fast.process
        for name in ('search', 'defend', 'counter', 'pressure', 'finish'):
            demo = asks(fast, op='example', exercise=name)
            key = demo['study']['ticket']
            copy = dict(demo)
            study.offer(reference, None, fast.studies['sessions'][key]['line'], copy)
            ref = copy['study']['ticket']
            start = practice(fast, key, 'start', step=demo['example'])
            canonical = practice(reference, ref, 'start', step=demo['example'])
            assert shown(start) == shown(canonical)
            desk = fast.studies['engine']
            assert desk is not None and desk.process.args[0] == str(play.admiral_server())
            assert start['view']['opponent']['hand'] is None and not fast.game and fast.process is original
            # The engine we terminate is a disposable, separate process started by this test.
            if name == 'finish':
                assert desk.process is not fast.process
                desk.process.kill()
                desk.process.wait(timeout=5)
                restored = practice(fast, key, 'state')
                assert restored == start and desk.restarts == 1
                assert desk.process.args == fast.process.args
                moved = practice(fast, key, 'move', choice=start['ask']['choices'][0]['n'], **here(start))
                assert moved['ask']['decision'] > start['ask']['decision']
                undo = practice(fast, key, 'undo', **here(moved))
                assert undo['token'] != start['token'] and undo['view']['game'] != start['view']['game']
                assert shown(undo) == shown(canonical)
            practice(fast, key, 'release')
            practice(reference, ref, 'release')
        assert not desk.games and not fast.games and not reference.games


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    return unittest.TestSuite(map(unittest.FunctionTestCase, [
        test_independent_engine_and_fallback, test_practice_matches_the_reference_and_recovers_on_the_regular_engine]))
