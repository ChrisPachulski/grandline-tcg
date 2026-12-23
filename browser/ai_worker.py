"""Computer decisions chosen outside the table lock. Each worker is an engine process that mirrors solo games;
a table snapshots its game under its lock, a worker answers `ai` with capture, and the table applies that one move.
"""

###############
# Imports and constants
###############

import contextlib
import itertools
import subprocess
import threading
import zlib
from collections.abc import Callable, Iterator
from typing import Any, TypedDict

if __package__:
    from . import play
else:
    import play

ADMIRAL_LIMIT = 30.0     # seconds the learned player may take for one decision; the slowest measured took about one
SIZE = 2                 # worker processes a server starts; about 140 MB each
MIRROR_CAP = 64          # mirrored games a worker keeps before it drops the least recently used


class Worker(TypedDict):
    """One engine process with its own lock and the solo games it mirrors, by the table's game key."""

    launch: Callable[[], subprocess.Popen]
    process: subprocess.Popen | None
    ids: Iterator[int]
    lock: threading.Lock
    mirrors: dict[str, dict[str, Any]]


class Snapshot(TypedDict):
    """What a worker needs to choose a solo game's next computer move, copied under the table lock."""

    key: str
    setup: dict[str, Any]
    moves: list[tuple[str, dict[str, Any], bytes]]
    decision: int
    level: str


###############
# Workers
###############


def pool(launch: Callable[[], subprocess.Popen], size: int = SIZE) -> list[Worker]:
    """Workers that start their engine on first use, so a server that never advances a computer pays nothing."""
    return [Worker(launch=launch, process=None, ids=itertools.count(), lock=threading.Lock(), mirrors={})
            for _ in range(size)]


def pick(workers: list[Worker], key: str) -> Worker:
    """The same game always goes to the same worker, which keeps its mirror warm."""
    return workers[zlib.crc32(key.encode()) % len(workers)]


def ready(worker: Worker) -> subprocess.Popen:
    """The worker's live engine, started or restarted when needed; a restart forgets every mirror."""
    process = worker['process']
    if process is None or process.poll() is not None:
        stop(worker)
        process = worker['launch']()
        worker.update(process=process, ids=itertools.count(), mirrors={})
    return process


def stop(worker: Worker) -> None:
    """Forget a worker's engine after a failure; the next use starts a fresh one."""
    process = worker['process']
    worker.update(process=None, mirrors={})
    if process is not None and process.poll() is None:
        process.kill()
        process.wait(timeout=5)
    if process is not None and process.stdin:
        with contextlib.suppress(OSError):  # a request it never read is still in the pipe
            process.stdin.close()


def close(workers: list[Worker]) -> None:
    """End every worker's engine by closing its input."""
    for worker in workers:
        with worker['lock']:
            process = worker['process']
            worker.update(process=None, mirrors={})
            if process is not None and process.poll() is None and process.stdin:
                process.stdin.close()
                process.wait(timeout=5)


###############
# Mirrors
###############


def request(worker: Worker, op: str, **args: Any) -> dict[str, Any]:
    """One engine request on the worker's process."""
    return play.call(ready(worker), worker['ids'], op, **args)


def replay(worker: Worker, game: str, moves: list[tuple[str, dict[str, Any], bytes]]) -> None:
    """Apply accepted table moves to a mirror, as Table.replay_games does after a restart."""
    for op, args, _ in moves:
        if op == 'ai' and 'trace' in args:
            for step in args['trace']:
                request(worker, 'act', game=game, **step)
        else:
            request(worker, op, game=game, **args)


def rebuild(worker: Worker, snap: Snapshot) -> dict[str, Any]:
    """A fresh mirror of the snapshot's game, replayed from its setup."""
    old = worker['mirrors'].pop(snap['key'], None)
    if old is not None:
        request(worker, 'end', game=old['game'])
    game = request(worker, 'start', **snap['setup'])['game']
    replay(worker, game, snap['moves'])
    mirror = dict(game=game, applied=len(snap['moves']))
    worker['mirrors'][snap['key']] = mirror
    return mirror


def evict(worker: Worker) -> None:
    """Drop the least recently used mirrors past the cap."""
    while len(worker['mirrors']) > MIRROR_CAP:
        oldest = next(iter(worker['mirrors']))
        request(worker, 'end', game=worker['mirrors'].pop(oldest)['game'])


def synced(worker: Worker, snap: Snapshot) -> dict[str, Any]:
    """The game's mirror brought up to the snapshot, rebuilt once if it does not reach the same decision."""
    mirror = worker['mirrors'].pop(snap['key'], None)
    if mirror is None or mirror['applied'] > len(snap['moves']):
        if mirror is not None:
            worker['mirrors'][snap['key']] = mirror
        mirror = rebuild(worker, snap)
    else:
        worker['mirrors'][snap['key']] = mirror  # reinserted last: most recently used
        replay(worker, mirror['game'], snap['moves'][mirror['applied']:])
        mirror['applied'] = len(snap['moves'])
    if request(worker, 'decision', game=mirror['game'], seat=1)['decision'] != snap['decision']:
        mirror = rebuild(worker, snap)
        if request(worker, 'decision', game=mirror['game'], seat=1)['decision'] != snap['decision']:
            raise RuntimeError('mirror does not reach the table decision')
    evict(worker)
    return mirror


###############
# Thinking
###############


@contextlib.contextmanager
def watched(worker: Worker, limit: float | None) -> Iterator[None]:
    """Ends the worker's engine if the block is still running after limit seconds, so a stuck one cannot hold a table."""
    def expire() -> None:
        """The reader blocked on the engine's output then sees it close."""
        process = worker['process']
        if process is not None:
            process.kill()
    timer = threading.Timer(limit, expire) if limit else None
    if timer:
        timer.daemon = True
        timer.start()
    try:
        yield
    finally:
        if timer:
            timer.cancel()


def think(workers: list[Worker], snap: Snapshot, limit: float | None = None) -> dict[str, Any] | None:
    """The computer's next move as a recorded answer, or None so the table thinks for itself under its lock. An engine
    that has not answered within limit seconds is ended, which counts as no answer."""
    worker = pick(workers, snap['key'])
    with worker['lock'], watched(worker, limit):
        try:
            ready(worker)  # one that died since is started again here, without the mirrors it had
            mirror = synced(worker, snap)
            trace = request(worker, 'ai', game=mirror['game'], repeat=False, level=snap['level'], capture=True)['trace']
            chosen = trace[0] if len(trace) == 1 else None
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError):  # also an answer of another shape
            stop(worker)
            return None
        mirror['applied'] = len(snap['moves']) + 1  # the table records this move as one more accepted act
        return chosen


def forget(workers: list[Worker], key: str) -> None:
    """Drop a mirror whose answer the table refused, so the next question is asked of a fresh one."""
    pick(workers, key)['mirrors'].pop(key, None)
