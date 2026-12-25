"""Sealed: the packs a run deals, the deck check, the computer captains' decks, and the run a captain on the Mac keeps."""

###############
# Imports and constants
###############

import contextlib
import hashlib
import json
import random
import secrets
import statistics
import tempfile
import time
import unittest
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import formats, gui, host_profiles, host_store, pools, replays
else:
    import formats
    import gui
    import host_profiles
    import host_store
    import pools
    import replays

EVENT = pools.EVENT
# One run under rules 1: the packs and all four captains. If it changes, runs under way change too: raise rules in events.json.
RULES_1 = dict(edition='OP-13', seed=424242, packs='97486a92d057d9de', captains='6c602a773ec42741')
RUNS = 50                                                     # runs whose four captains are read: 200 pools
GAMES = 20                                                    # self-play games of a captain's deck against a chance one
BARRED = 'OP12-001'                                           # its own rule leaves out every card that costs 5 or more


###############
# Helpers
###############


@contextlib.contextmanager
def stores() -> Iterator[Callable[[], host_store.Store]]:
    """A function that opens the captains' store of one temporary folder on one engine, again after a restart."""
    with contextlib.ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launch = lambda: stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))
        proc = launch()

        def opened() -> host_store.Store:
            store = host_store.Store(folder / 'host', gui.Table(proc, restart=launch), strict=True)
            stack.callback(store.close)
            return store

        yield opened


@contextlib.contextmanager
def tables() -> Iterator[gui.Table]:
    """A table on an engine of its own."""
    with tempfile.TemporaryFile() as log, gui.play.open_server(log) as proc:
        yield gui.Table(proc)


def digest(data: Any) -> str:
    """A short fingerprint of plain data."""
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def fresh(edition: str = 'OP-01', seed: int = 14, **more: Any) -> dict[str, Any]:
    """A run as a page begins it."""
    return dict(edition=edition, rules=EVENT['rules'], seed=seed, opened=0, leader=None, chosen=[], level='fast', results={}, **more)


def refused(action: Callable[[], Any], words: str) -> bool:
    """The action raises a ValueError with these words."""
    try:
        action()
    except ValueError as error:
        return words in str(error)
    return False


def profile(store: host_store.Store, device: str, op: str = 'read', **body: Any) -> dict[str, Any]:
    """One /profile request."""
    return cast(dict, store.request('/profile', dict(op=op, device=device, **body)))


def solo(store: host_store.Store, device: str, op: str = 'state', **data: Any) -> dict[str, Any]:
    """One /table request for this device's captain."""
    return cast(dict, store.request('/table', dict(profileDevice=device, op=op, **data)))


def ready(store: host_store.Store, device: str, **more: Any) -> dict[str, Any]:
    """A run with every pack open and the suggested deck, as the store keeps it."""
    run = solo(store, device, 'pool', pool=fresh(**more))['run']
    reply = solo(store, device, 'pool', pool=dict(run, opened=EVENT['packs']), build=True)
    return solo(store, device, 'pool', pool=dict(reply['run'], **reply['suggest']))['run']


def begin(store: host_store.Store, device: str, run: dict[str, Any], opponent: int = 0) -> dict[str, Any]:
    """The next match of a run."""
    now = solo(store, device)
    return solo(store, device, 'new', token=now['token'], decision=now['ask']['decision'], mode='pool', first='roll', level=run['level'],
                pool=dict(run, opponent=opponent))


def played(store: host_store.Store, device: str, state: dict[str, Any]) -> dict[str, Any]:
    """The match to its end: the computer's moves as they come, the player's first legal one."""
    while not state['view']['result']:
        move = {} if state['ask']['kind'] == 'waiting' else dict(choice=state['ask']['choices'][0]['n'])
        state = solo(store, device, 'move' if move else 'advance', token=state['token'], decision=state['ask']['decision'], **move)
    return state


###############
# Packs and legality
###############


def test_the_sets_and_their_packs() -> None:
    """Every set the draft has and more; each seat's packs follow the Store's slots, hold no Leader and never change."""
    with tables() as table:
        cards, sets = table.library, pools.editions(table)
        assert set(formats.events(table)) < set(sets) and {'OP-07', 'OP-17'} <= set(sets), sets
        assert json.loads(table.catalog)['formats']['pool'] == dict(EVENT, sets=sets)
        for edition in sets:
            pool = set(formats.split(cards, edition)[1])
            seats = [pools.deal(table, edition, 99, seat) for seat in range(EVENT['captains'] + 1)]
            assert seats[0] == pools.deal(table, edition, 99, 0)
            assert len({digest(packs) for packs in seats}) == len(seats), edition
            for packs in seats:
                assert [len(set(pack)) for pack in packs] == [formats.PACK_SIZE] * EVENT['packs']
                assert set(pools.flat(packs)) <= pool and not any(cards[n]['category'] == 'leader' for n in pools.flat(packs))


def test_the_deck_check() -> None:
    """Forty cards of any color and any number of copies, out of the packs; a Leader's own rule still holds."""
    with tables() as table:
        cards = table.library
        pool = pools.flat(pools.deal(table, 'OP-12', 5, 0))
        leaders = formats.split(cards, 'OP-12')[0]
        free = next(n for n in leaders if n != BARRED)
        deck = pool[:EVENT['deck']]
        assert any(not formats.shares(cards, n, free) for n in deck), 'the deck has colors the Leader has not'
        assert pools.verdict(table, free, deck)['legal']
        short = pools.verdict(table, free, deck[:-1])
        assert [(p['code'], p['message']) for p in short['problems']] == [('size', 'The deck has 39 cards. It needs exactly 40.')]
        assert [p['code'] for p in pools.verdict(table, None, deck)['problems']] == ['leader']
        dear = [n for n in deck if (cards[n]['cost'] or 0) >= 5]
        ruled = pools.verdict(table, BARRED, deck)['problems']
        assert dear and [p['code'] for p in ruled] == ['leader_rule'] and set(ruled[0]['cards']) == set(dear)
        assert pools.verdict(table, free, [deck[0]] * EVENT['deck'])['legal'], 'no limit of four copies'
        # The run itself refuses what the packs do not hold.
        run = dict(fresh('OP-12', 5), opened=EVENT['packs'], leader=free, chosen=deck)
        assert pools.state(table, run)['check']['legal']
        spare = next(n for n in formats.split(cards, 'OP-12')[1] if n not in pool)
        assert refused(lambda: pools.state(table, dict(run, chosen=[*deck[1:], spare])), 'not in the packs')
        assert refused(lambda: pools.state(table, dict(run, chosen=[deck[0]] * (pool.count(deck[0]) + 1))), 'not in the packs')
        assert refused(lambda: pools.state(table, dict(run, leader='OP01-001')), 'Leader of this set')
        assert refused(lambda: pools.state(table, dict(run, opened=2)), 'Open all your packs')
        for wrong in (dict(rules=None), dict(rules=EVENT['rules'] + 1), dict(rules=True), dict(seed='1'), dict(seed=-1), dict(opened=7),
                      dict(opened=True), dict(edition='EB-05'), dict(edition=None), dict(edition=[]), dict(level='rookie')):
            assert refused(lambda wrong=wrong: pools.state(table, dict(run, **wrong)), 'Invalid Sealed run'), wrong
        assert refused(lambda: pools.launch(table, dict(run, chosen=deck[1:], opponent=0)), 'exactly 40')
        assert refused(lambda: pools.launch(table, dict(run, opponent=EVENT['captains'])), 'captain')


def test_a_run_deals_the_same_for_ever() -> None:
    """A run kept under rules 1 has the packs and the captains it was begun with."""
    with tables() as table:
        edition, seed = cast(str, RULES_1['edition']), cast(int, RULES_1['seed'])
        seen = (digest(pools.deal(table, edition, seed, 0)), digest(pools.captains(table, edition, seed, EVENT['captains'])))
        assert EVENT['rules'] == 1 and seen == (RULES_1['packs'], RULES_1['captains']), seen


###############
# Computer captains
###############


def test_the_captains_decks() -> None:
    """Two hundred captains in every set by turns: each deck is legal, out of its own packs, on a curve, and suits its Leader."""
    with tables() as table:
        cards, sets = table.library, pools.editions(table)
        started, decks = time.monotonic(), []
        for seed in range(RUNS):
            edition = sets[seed % len(sets)]
            crews = pools.captains(table, edition, seed, EVENT['captains'])
            assert len({lead for lead, _ in crews}) == min(EVENT['captains'], len(formats.split(cards, edition)[0])), edition
            for seat, (lead, deck) in enumerate(crews, 1):
                own = Counter(pools.flat(pools.deal(table, edition, seed, seat)))
                assert not Counter(deck) - own, 'every card is from the captain’s own packs'
                idle = lambda numbers, lead=lead: sum(pools.answers(cards[n], cards[lead]) is False for n in numbers) / len(numbers)
                decks.append(dict(legal=pools.verdict(table, lead, deck)['legal'], cost=statistics.mean(cards[n]['cost'] or 0 for n in deck),
                                  curve=[sum(formats.band(cards[n]) == part for n in deck) for part in range(4)],
                                  bodies=sum(cards[n]['category'] == 'character' for n in deck),
                                  counters=sum(bool(cards[n]['counter']) for n in deck),
                                  idle=idle(deck), idle_pool=idle(list(own.elements()))))
        mean = lambda key: statistics.mean(d[key] for d in decks)
        curve = [round(statistics.mean(d['curve'][part] for d in decks), 1) for part in range(4)]
        print(f"{sum(d['legal'] for d in decks)} of {len(decks)} decks legal; average cost {mean('cost'):.2f}; curve {curve}; "
              f"{mean('bodies'):.1f} Characters; {mean('counters'):.1f} cards with a Counter; Leader clause not met: "
              f"{mean('idle'):.1%} of a deck, {mean('idle_pool'):.1%} of the pool; {time.monotonic() - started:.1f}s")
        assert len(decks) == RUNS * EVENT['captains'] and all(d['legal'] for d in decks)
        assert 2.5 <= mean('cost') <= 4.5 and mean('bodies') >= 30 and mean('idle') < mean('idle_pool') / 2
        assert all(d['curve'][0] >= 6 for d in decks), 'every deck can play a card early'


def test_a_captains_deck_is_better_than_chance() -> None:
    """The same computer plays both seats: a captain's deck wins more than forty cards drawn blindly from the same packs with the same Leader."""
    with tables() as table:
        sets, won, turns = pools.editions(table), 0, []
        started = time.monotonic()
        for seed in range(GAMES):
            edition, seat = sets[seed % len(sets)], 1 + seed % 2
            pool = pools.flat(pools.deal(table, edition, seed, 1))
            leader, deck = pools.captain(table, edition, pool, [])
            blind = random.Random(seed).sample([n for n in pool if n in set(pools.playable(table, leader, pool))], EVENT['deck'])
            decks = [pools.spec(leader, deck), pools.spec(leader, blind)]
            game = table.call('start', decks=decks if seat == 1 else decks[::-1], check_decks=False, seed=seed, seats=['ai', 'ai'], first=1 + seed // 2 % 2)['game']
            table.call('ai', game=game, repeat=True, level='fast')
            view = table.call('view', game=game, seat=1)
            won += view['result']['winner'] == seat
            turns.append(view['turn'])
            table.call('end', game=game)
        print(f"{won} of {GAMES} games won against a chance deck; {statistics.mean(turns):.1f} turns; {time.monotonic() - started:.1f}s")
        assert won > GAMES / 2


###############
# A run on the Mac
###############


def test_a_run_is_kept_and_recorded() -> None:
    """The packs, the deck and an open match outlive a restart; the result goes to the run, the history and the shared rank."""
    with stores() as opened:
        store, device = opened(), secrets.token_hex(32)
        profile(store, device, 'enable', library={})
        run = solo(store, device, 'pool', pool=fresh())['run']
        run = solo(store, device, 'pool', pool=dict(run, opened=2))['run']
        assert refused(lambda: solo(store, device, 'pool', pool=dict(run, opened=1)), 'stays open')
        assert refused(lambda: solo(store, device, 'pool', pool=dict(run, seed=15, opened=0)), 'Finish the Sealed run')
        assert refused(lambda: solo(store, device, 'pool', pool=dict(run, version=run['version'] - 1, opened=3)), 'another device')
        reply = solo(store, device, 'pool', pool=dict(run, opened=EVENT['packs']), build=True)
        assert reply['met'] == [] and pools.verdict(store.table, reply['suggest']['leader'], reply['suggest']['chosen'])['legal']
        run = solo(store, device, 'pool', pool=dict(reply['run'], **reply['suggest'], level='full'))['run']
        store.close()
        store = opened()
        assert profile(store, device)['profile']['pools']['OP-01'] == run
        assert refused(lambda: begin(store, device, run, 1), 'active Sealed run')
        # The level of the test's own match is the quick one.
        run = solo(store, device, 'pool', pool=dict(run, level='fast'))['run']
        state = begin(store, device, run)
        captain, deck = pools.captains(store.table, 'OP-01', run['seed'], 1)[0]
        assert state['settings']['mode'] == 'pool' and 'opponent' not in state['settings']
        assert state['view']['opponent']['leader']['number'] == captain and state['view']['you']['leader']['number'] == run['leader']
        assert state['view']['you']['deck_count'] + len(state['view']['you']['hand']) + state['view']['you']['life_count'] == EVENT['deck']
        store.close()
        store = opened()
        back = solo(store, device)
        assert (back['token'], back['view']) == (state['token'], state['view'])
        before = profile(store, device)['profile']
        over = played(store, device, back)
        won = over['view']['result']['winner'] == 1
        after = profile(store, device)['profile']
        assert after['pools']['OP-01']['results'] == {state['token']: won} and after['pools']['OP-01']['chosen'] == run['chosen']
        row = after['results'][-1]
        assert (row['mode'], row['token'], row['after']) == ('pool', state['token'], after['draftRank']) and after['rank'] == before['rank']
        assert after['draftRank'] == int(won) and after['captain']['owned'] == before['captain']['owned']
        paid = host_profiles.STORE['match']
        assert after['captain']['paid'][state['token']] == paid['completed'] + (paid['win'] if won else 0)
        assert sum(q for _, q in over['settings']['opponent']['cards']) == EVENT['deck'] and Counter(dict(over['settings']['opponent']['cards'])) == Counter(deck)
        owner = profile(store, device)['owner']
        assert replays.watch(store.table, store.recording(owner, state['token']) or '')['settings'] == dict(mode='pool', level='fast')
        assert solo(store, device, 'pool', pool=after['pools']['OP-01'])['met'] == [captain]
        assert profile(store, device, 'claim', claim='Draft crew', nonce=secrets.token_hex(16))['paid'] == host_profiles.STORE['bounty']['once']


def test_a_run_ends_and_another_begins() -> None:
    """A conceded match is a loss of the run. The second loss ends it: no further match, and a new run may take its place."""
    with stores() as opened:
        store, device = opened(), secrets.token_hex(32)
        profile(store, device, 'enable', library={})
        run = ready(store, device)
        for lost in range(EVENT['losses']):
            assert not pools.finished(run)
            state = begin(store, device, run, lost)
            solo(store, device, 'concede', token=state['token'])
            run = profile(store, device)['profile']['pools']['OP-01']
            assert list(run['results'].values()) == [False] * (lost + 1)
        assert pools.finished(run)
        assert refused(lambda: begin(store, device, run, EVENT['losses']), 'Finish the Sealed run')
        assert len(profile(store, device)['profile']['results']) == EVENT['losses']
        again = solo(store, device, 'pool', pool=fresh(seed=15, version=run['version']))['run']
        assert (again['seed'], again['results'], again['opened'], again['chosen']) == (15, {}, 0, [])


def test_a_browser_run_moves_to_the_mac() -> None:
    """A run kept in a browser comes along with its library; one that names cards it was never dealt does not."""
    with stores() as opened:
        store = opened()
        table = store.table
        leader, chosen = pools.captain(table, 'OP-01', pools.flat(pools.deal(table, 'OP-01', 14, 0)), [])
        run = dict(fresh(), opened=EVENT['packs'], leader=leader, chosen=chosen, results={'a1': True, 'a2': None})
        reply = profile(store, secrets.token_hex(32), 'enable', library=dict(pools={'OP-01': run, 'OP-02': None}))
        assert reply['profile']['pools'] == {'OP-01': dict(run, version=1)}
        for wrong in (dict(run, chosen=['ST01-002'] * 40), dict(run, results={'a1': 1}), dict(run, edition='OP-02'), []):
            assert refused(lambda wrong=wrong: profile(store, secrets.token_hex(32), 'enable', library=dict(pools={'OP-01': wrong})), 'Sealed runs')
        assert 'pools' not in profile(store, secrets.token_hex(32), 'enable', library={})['profile']


CASES = [test_the_sets_and_their_packs, test_the_deck_check, test_a_run_deals_the_same_for_ever, test_the_captains_decks,
         test_a_captains_deck_is_better_than_chance,
         test_a_run_is_kept_and_recorded, test_a_run_ends_and_another_begins, test_a_browser_run_moves_to_the_mac]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """Run the cases above as unittest function cases."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
