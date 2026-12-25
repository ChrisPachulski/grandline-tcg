"""A recorded match replays exactly as it was played, a changed or older record is refused, and a report hides what a seat may not see."""

###############
# Imports and constants
###############

import json
import os
import random
import secrets
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

if __package__:
    from . import desktop, formats, gui, play, replays
else:
    import desktop
    import formats
    import gui
    import play
    import replays

HOST = Path(__file__).resolve().with_name('host.py')
ENGINE = HOST.parent.parent/'engine'
CORPUS = 'data/corpus/cards.json'
OTHER = '0'*64                                                                                # the rules of a build that is not this one
SEED = 5


###############
# Matches
###############


def table(stack: ExitStack) -> gui.Table:
    """A table with an engine it can start again, as every server has one."""
    log = stack.enter_context(tempfile.TemporaryFile())
    launch = lambda: stack.enter_context(play.open_server(log))
    return gui.Table(launch(), restart=launch)


def updated(stack: ExitStack, number: str, **changes: Any) -> gui.Table:
    """A table of a later build: its engine is a copy of this one in which one card's record reads differently."""
    engine = Path(stack.enter_context(tempfile.TemporaryDirectory()))/'engine'
    shutil.copytree(ENGINE, engine, ignore=shutil.ignore_patterns('__pycache__'))
    cards = json.loads((engine/CORPUS).read_text())
    assert [card.update(changes) for card in cards if card['number'] == number] == [None], number
    (engine/CORPUS).write_text(json.dumps(cards))
    log = stack.enter_context(tempfile.TemporaryFile())

    def launch() -> subprocess.Popen:
        """That engine, for this table alone."""
        with patch.dict(os.environ, GRANDLINE_SERVE_CMD=shlex.join([sys.executable, '-B', str(engine/'serve.py')])):
            return stack.enter_context(play.open_server(log))

    return gui.Table(launch(), restart=launch)


def begin(own: gui.Table, **settings: Any) -> dict[str, Any]:
    """A new solo match with these settings."""
    now = own.update(dict(op='state'))
    return own.update(dict(dict(op='new', deck='ST-01', opponent='ST-02', first='you', level='fast', seed=SEED),
                           token=now['token'], decision=now['ask']['decision'], **settings))


def played(own: gui.Table, state: dict[str, Any], most: int = 1000) -> list[dict[str, Any]]:
    """Every reply of a match, the first included, with moves picked at random until it ends or most were made."""
    rng, replies = random.Random(SEED), [state]
    while not state['view']['result'] and len(replies) <= most:
        at = dict(token=state['token'], decision=state['ask']['decision'])
        moves = [c['n'] for c in state['ask'].get('choices', []) if c['do'] != 'end_turn'] or [0]
        state = own.update(dict(at, op='advance') if state['ask']['kind'] == 'waiting' else dict(at, op='move', choice=rng.choice(moves)))
        replies.append(state)
    return replies


def seen(view: dict[str, Any]) -> dict[str, Any]:
    """A view without the engine's own number for the game."""
    return {k: v for k, v in view.items() if k != 'game'}


def asks(own: gui.Table, guest: bool = False, mac: bool = False, **data: Any) -> dict[str, Any]:
    """A request as the page's server answers it, without the network."""
    handler: Any = SimpleNamespace(server=SimpleNamespace(table=own), guest=guest, in_window=lambda: mac)
    handler.keep_report = lambda name, report: gui.Handler.keep_report(handler, name, report)
    return gui.Handler.replay(handler, data)


def refusal(call: Any, *args: Any, **data: Any) -> str:
    """The words of a request that must be refused."""
    try:
        call(*args, **data)
    except ValueError as error:
        return str(error)
    raise AssertionError('accepted')


###############
# Replays
###############


def test_every_step_is_the_one_that_was_played() -> None:
    """Forward or back, a step is the view, the events and the log line of the reply the player got."""
    with ExitStack() as stack:
        own = table(stack)
        replies = played(own, begin(own, mode='bot', style='pressure'))
        token = replies[-1]['token']
        kept = asks(own, op='record', token=token)
        shown = asks(own, op='watch', record=kept['record'])
        frames = shown['frames']
        assert len(frames) == len(replies) > 40, (len(frames), len(replies))
        for at, (frame, reply) in enumerate(zip(frames, replies)):
            assert seen(frame['view']) == seen(reply['view']), at
            assert frame['events'] == reply['events'], at
            assert 'choices' not in frame['ask'] and frame['ask']['kind'] == reply['ask']['kind'], at
        assert [line for frame in frames for line in frame['log']] == own.history
        assert frames[-1]['view']['result'] == replies[-1]['view']['result']
        assert shown['settings'] == dict(mode='bot', level='fast', style='pressure'), 'no seed, no deck lists'
        assert all(len(f['rival']) == f['view']['opponent']['hand_count'] for f in frames)
        # The table's own match, asked for by its token, is the same one; and the live table is where it was.
        assert asks(own, op='watch', token=token) == shown
        assert seen(own.update(dict(op='state'))['view']) == seen(replies[-1]['view'])
        assert len(kept['record']) < 4096, len(kept['record'])


def test_a_match_given_up_ends_with_the_concession() -> None:
    """Conceding while the computer decides is the last step of the recording."""
    with ExitStack() as stack:
        own = table(stack)
        last = played(own, begin(own), 12)[-1]
        while last['ask']['kind'] != 'waiting':
            last = own.update(dict(op='move', token=last['token'], decision=last['ask']['decision'], choice=last['ask']['choices'][-1]['n']))
        over = own.update(dict(op='concede', token=last['token']))
        frames = asks(own, op='watch', token=over['token'])['frames']
        assert seen(frames[-1]['view']) == seen(over['view']) and over['view']['result']['reason'] == 'concession'
        assert frames[-2]['view']['result'] is None and frames[-1]['did'] == 'Concede'


def test_a_lesson_and_a_restored_match_replay() -> None:
    """The guided first game follows its marked moves, and a match brought back after an engine restart keeps its record."""
    with ExitStack() as stack:
        own = table(stack)
        state = begin(own, mode='guided')
        for _ in range(10):
            at = dict(token=state['token'], decision=state['ask']['decision'])
            state = own.update(dict(at, op='advance') if state['ask']['kind'] == 'waiting'
                               else dict(at, op='move', choice=state['ask']['choices'][0]['n']))
        own.process.kill()
        own.process.wait()
        over = own.update(dict(op='concede', token=state['token']))
        assert own.restarts == 1
        frames = asks(own, op='watch', token=over['token'])['frames']
        assert len(frames) == 12 and seen(frames[-1]['view']) == seen(over['view'])


def test_a_draft_match_replays() -> None:
    """A drafted deck is dealt again from the run's own picks, and the page is not sent the run."""
    with ExitStack() as stack:
        own = table(stack)
        run: dict[str, Any] = dict(edition=formats.FIRST_EVENTS[0], seed=111, picks=[0]*72)
        ready = formats.draft(own, run)
        leader = max(ready['leaders'], key=lambda n: len(ready['playable'][n]))
        chosen = [n for n in ready['pool'] if n in ready['playable'][leader]][:30]
        last = played(own, begin(own, mode='draft', draft=dict(run, leader=leader, chosen=chosen, opponent=0)), 25)[-1]
        over = own.update(dict(op='concede', token=last['token']))
        shown = asks(own, op='watch', token=over['token'])
        assert seen(shown['frames'][-1]['view']) == seen(over['view'])
        assert shown['settings'] == dict(mode='draft', level='fast')


def test_a_changed_or_older_record_is_refused() -> None:
    """A record of other rules that does not say how it ended is refused plainly; a changed decision, seed or end does not replay to the saved position."""
    with ExitStack() as stack:
        own = table(stack)
        over = played(own, begin(own))[-1]
        record = replays.unpack(asks(own, op='record', token=over['token'])['record'])
        def refused(**changes: Any) -> str:
            """What a record with these changes is told."""
            return refusal(asks, own, op='watch', record=replays.pack({**record, **changes}))
        assert refused(rules=OTHER, outcome=None) == refused(version=2) == replays.OLDER
        moves = record['moves']
        for changes in (dict(outcome=OTHER), dict(proof=OTHER), dict(moves=moves[:-1]), dict(moves=[[2, 0], *moves[1:]]), dict(moves=moves[:-1], conceded=True), dict(moves=[[1, 'x']]),
                        dict(settings={**record['settings'], 'seed': 6}), dict(settings={**record['settings'], 'mode': 'nonsense'})):
            assert refused(**changes) == replays.DAMAGED, changes
            # The words of the last decision (proof) may differ between builds. Everything else is held to the end as well.
            assert 'proof' in changes or refused(**changes, rules=OTHER) in (replays.OLDER, replays.DAMAGED), changes
        for line in ('', 'x', 7, replays.pack({}), replays.pack(dict(format='another')), asks(own, op='record', token=over['token'])['record'][:-8]):
            assert refusal(asks, own, op='watch', record=line) == 'This is not a recorded match.', line
        assert asks(own, op='watch', token=over['token'])['frames'], 'a refused record costs the table nothing'


def test_a_match_outlives_an_update_that_leaves_it_alone() -> None:
    """After an update a recording is shown when it comes out as it did, and refused when a card in it plays differently."""
    with ExitStack() as stack:
        own = table(stack)
        replies = played(own, begin(own))
        line = asks(own, op='record', token=replies[-1]['token'])['record']
        reported = asks(own, op='report', token=replies[-1]['token'], text='x', view=replies[-1]['view'])['report']['match']
        shown = asks(own, op='watch', record=line)
        used = play.numbers_in([r['view'] for r in replies])
        fielded = next(c['number'] for r in replies for c in r['view']['you']['character_area'])
        aside = next(n for n, card in own.library.items() if n not in used and card['category'] == 'character')
        with patch.object(replays, 'rules', lambda: OTHER):
            # A new season bans a card of the deck. The match was played while it was allowed.
            with patch.object(formats, 'BANNED', {*formats.BANNED, fielded}):
                assert not own.owned_verdict('ST-01', 'bot', None)['legal']
                assert asks(own, op='watch', record=line) == shown
            later = updated(stack, aside, power=own.library[aside]['power']+1000)
            assert later.library[aside]['power'] != own.library[aside]['power']
            for made in (line, reported):
                assert [seen(f['view']) for f in asks(later, op='watch', record=made)['frames']] == [seen(r['view']) for r in replies]
            changed = updated(stack, fielded, power=own.library[fielded]['power']+1000)
            assert refusal(asks, changed, op='watch', record=line) == replays.OLDER
            assert refusal(asks, changed, op='watch', record=replays.pack({k: v for k, v in replays.unpack(line).items() if k != 'outcome'})) == replays.OLDER
        assert asks(own, op='watch', record=line) == shown


###############
# Reports
###############


def test_a_page_never_gets_the_record_of_a_match_still_going_on() -> None:
    """The record holds the seed and the computer's deck, so a page is refused it, and a downloaded report leaves it out."""
    with ExitStack() as stack:
        own = table(stack)
        state = played(own, begin(own), 14)[-1]
        token, view, secret = state['token'], state['view'], own.settings['seed']
        for op in ('record', 'watch'):
            assert refusal(asks, own, op=op, token=token) == 'The match is still going on.'
        shown: dict[str, Any] = dict(op='report', token=token, text=' Karoo did not draw. ', log=state['history'], view=view,
                     window=dict(width=1512, height=982, scale=2, view='night', secret='x'))
        page = asks(own, **shown)
        report = page['report']
        assert (page['whole'], report['match'], report['text']) == (False, None, 'Karoo did not draw.')
        assert report['window'] == dict(width=1512, height=982, scale=2, view='night')
        hidden = {c['number'] for c in own.call('view', game=own.game, seat=2)['you']['hand']} - play.numbers_in(view)
        assert hidden and not any(n in json.dumps(report) for n in hidden), hidden
        assert str(secret) not in {str(v) for v in report.values()} and token not in json.dumps(report)
        # The Mac writes its own file, so that one replays the exact position; the computer's hand is not beside it.
        line = asks(own, mac=True, **shown)['report']['match']
        frames = asks(own, op='watch', record=line)['frames']
        assert seen(frames[-1]['view']) == seen(view) and not any('rival' in f for f in frames)
        # A match between two people is no solo match: whatever its page sends, no record is found for it.
        assert asks(own, guest=True, mac=True, **shown)['report']['match'] is None
        assert asks(own, mac=True, **{**shown, 'token': secrets.token_hex(12)})['report']['match'] is None
        assert refusal(asks, own, guest=True, op='watch', token=token) == 'Solo play is available in the host app.'
        assert refusal(asks, own, op='report', token=token, text='  ') == 'Write what went wrong first.'


def test_the_mac_writes_a_report_that_opens_again() -> None:
    """The file the Mac window saves holds the match, keeps an earlier file, and only a file of that folder is shown in Finder."""
    with ExitStack() as stack:
        own = table(stack)
        over = played(own, begin(own))[-1]
        report = asks(own, op='report', token=over['token'], text='x', log=over['history'], view=over['view'], step=3)['report']
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))/'reports'
        with patch.object(desktop, 'REPORTS', folder):
            saved = desktop.DesktopHandler.keep_report(SimpleNamespace(), 'one.json', report)  # type: ignore[arg-type]
            assert (saved['whole'], saved['saved']) == (True, str(folder/'one.json'))
            opened = json.loads((folder/'one.json').read_text())
            assert opened == report and opened['step'] == 3
            assert seen(asks(own, op='watch', record=opened['match'])['frames'][-1]['view']) == seen(over['view'])
            try:
                desktop.DesktopHandler.keep_report(SimpleNamespace(), 'one.json', report)  # type: ignore[arg-type]
                raise AssertionError('written over')
            except FileExistsError:
                pass
            for name, shows in (('one.json', 1), ('../one.json', 0), ('two.json', 0), (None, 0)):
                body, sent = json.dumps(dict(name=name)).encode(), []
                handler: Any = SimpleNamespace(headers={'Content-Length': str(len(body))}, rfile=SimpleNamespace(read=lambda n, b=body: b),
                                               send=lambda reply, status=200, to=sent: to.append(status))
                with patch.object(desktop.subprocess, 'run') as run:
                    desktop.DesktopHandler.reveal(handler)
                assert (run.call_count, sent) == (shows, [200 if shows else 400]), name


###############
# A private host
###############


def hosted(home: Path) -> tuple[subprocess.Popen, str]:
    """A private host on a free port with its state under home."""
    proc = subprocess.Popen([sys.executable, '-Bu', str(HOST), 'run', '--state', str(home/'state'), '--port', '0'],
                            env=dict(os.environ, HOME=str(home)), stdout=subprocess.PIPE, text=True)
    assert proc.stdout
    return proc, proc.stdout.readline().split()[-1].rstrip('/')


def post(url: str, path: str, **body: Any) -> dict[str, Any]:
    """One request as the page makes it. A refusal is raised with its words."""
    request = urllib.request.Request(url+path, data=json.dumps(body).encode(), headers={'Origin': url, 'Content-Type': 'application/json'})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=30) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        with error:
            raise ValueError(json.load(error)['error']) from None


def test_a_host_keeps_each_captains_matches() -> None:
    """A finished match of a linked captain is kept through a restart, is nobody else's, and leaves the captain's record as it was."""
    with ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        proc, url = hosted(home)
        try:
            one, two = secrets.token_hex(32), secrets.token_hex(32)
            for device in (one, two):
                post(url, '/profile', op='enable', device=device, captain=dict(name='Reef', face='ST01-001'))
            state = post(url, '/table', op='state', profileDevice=one)
            state = post(url, '/table', op='new', profileDevice=one, token=state['token'], decision=state['ask']['decision'],
                         deck='ST-01', opponent='ST-02', first='you', seed=SEED, level='fast')
            token = state['token']
            assert post(url, '/replay', op='list', profileDevice=one)['kept'] == {}
            over = post(url, '/table', op='concede', profileDevice=one, token=token)
            assert post(url, '/replay', op='list', profileDevice=one)['kept'] == {token: True}
            result = post(url, '/profile', op='read', device=one)['profile']['results'][-1]
            assert result['token'] == token and not {'replay', 'record'} & result.keys()
        finally:
            proc.terminate()
            proc.communicate(timeout=20)
        # As if an update came between: the match is still offered and shown. One that does not say how it ended is not.
        db = sqlite3.connect(home/'state'/'grandline.sqlite3')
        [(captain, body)] = db.execute('SELECT captain,body FROM replays').fetchall()
        record = dict(replays.unpack(body), rules=OTHER)
        bare = {k: v for k, v in record.items() if k != 'outcome'}
        with db:
            db.execute('UPDATE replays SET rules=?,body=?', (OTHER, replays.pack(record)))
            db.execute('INSERT INTO replays VALUES(?,?,?,?,?)', (captain, 'bare', OTHER, replays.pack(bare), 0))
        db.close()
        proc, url = hosted(home)
        try:
            assert post(url, '/replay', op='list', profileDevice=one)['kept'] == {token: True, 'bare': False}
            assert refusal(post, url, '/replay', op='watch', profileDevice=one, token='bare') == replays.OLDER
            frames = post(url, '/replay', op='watch', profileDevice=one, token=token)['frames']
            assert seen(frames[-1]['view']) == seen(over['view'])
            assert post(url, '/replay', op='list', profileDevice=two)['kept'] == {}
            assert refusal(post, url, '/replay', op='watch', profileDevice=two, token=token) == 'This match was not recorded.'
            assert refusal(post, url, '/replay', op='watch', token=token) == 'Solo play is available in the host app.'
            owner = post(url, '/profile', op='read', device=one)['owner']
            post(url, '/profile', op='delete', device=one, confirm=owner)
            post(url, '/profile', op='enable', device=secrets.token_hex(32), captain=dict(name='Sun', face='ST01-001'))
        finally:
            proc.terminate()
            proc.communicate(timeout=20)
        db = sqlite3.connect(home/'state'/'grandline.sqlite3')
        assert db.execute('SELECT * FROM replays').fetchall() == [], 'a deleted captain leaves no recording'
        db.close()


CASES = [test_every_step_is_the_one_that_was_played, test_a_match_given_up_ends_with_the_concession,
         test_a_lesson_and_a_restored_match_replay, test_a_draft_match_replays, test_a_changed_or_older_record_is_refused,
         test_a_match_outlives_an_update_that_leaves_it_alone,
         test_a_page_never_gets_the_record_of_a_match_still_going_on, test_the_mac_writes_a_report_that_opens_again,
         test_a_host_keeps_each_captains_matches]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """Run the cases above as unittest function cases."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
