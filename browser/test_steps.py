"""The computer's turn one decision at a time: advance, refusals, saves taken mid-turn and schema 1 saves."""

###############
# Imports and constants
###############

import contextlib
import json
import subprocess
import tempfile
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import gui, host_store
else:
    import gui
    import host_store

# Written by the client at commit 37ffd75, which ran each computer turn to its end (schema 1), then compacted.
# Its random match tokens were fixed to one repeated letter, so a secret scanner does not read them as keys.
OLD_SAVES = {
    'ai_first_fast': r'''{"schema":1,"token":"aaaaaaaaaaaaaaaaaaaaaaaa","settings":{"deck":"ST-01","opponent":"ST-02","first":"ai","level":"fast","seed":21,"mode":"bot"},"moves":[0,0,0,0,0,0,0,0,0,0,0,0,1,1,0,0,0,0],"ai_turns":{"0":[{"seat":2,"decision":0,"answer":{"do":"keep_hand"}}],"1":[{"seat":2,"decision":2,"answer":{"do":"end_turn"}}],"6":[{"seat":2,"decision":8,"answer":{"do":"play_card","card":175,"number":"ST02-002","category":"character","cost":3}},{"seat":2,"decision":9,"answer":{"do":"attack","card":209,"target":198}}],"10":[{"seat":2,"decision":14,"answer":{"do":"end_turn"}}],"13":[{"seat":2,"decision":18,"answer":{"do":"no_counter"}}],"14":[{"seat":2,"decision":20,"answer":{"do":"no_counter"}}],"17":[{"seat":2,"decision":24,"answer":{"do":"play_card","card":205,"number":"ST02-010","category":"character","cost":5}},{"seat":2,"decision":25,"answer":{"do":"attack","card":209,"target":166}}],"18":[{"seat":2,"decision":27,"answer":{"do":"attack","card":175,"target":166}},{"seat":2,"decision":28,"answer":{"do":"end_turn"}}]},"fingerprint":"ee04cb8335a178c8b8003814e5d4fd6bc2e71b571b9125edc14c368bc20340a3"}''',
    'full_search': r'''{"schema":1,"token":"bbbbbbbbbbbbbbbbbbbbbbbb","settings":{"deck":"ST-02","opponent":"ST-01","first":"you","level":"full","seed":33,"mode":"bot"},"moves":[0,0,0,0,4,4,0,0,0,0,0,0,0,5,5,4,0,0],"ai_turns":{"1":[{"seat":2,"decision":1,"answer":{"do":"keep_hand"}}],"3":[{"seat":2,"decision":4,"answer":{"do":"play_card","card":185,"number":"ST01-006","category":"character","cost":1}},{"seat":2,"decision":5,"answer":{"do":"end_turn"}}],"5":[{"seat":2,"decision":8,"answer":{"do":"no_block"}},{"seat":2,"decision":9,"answer":{"do":"no_counter"}}],"6":[{"seat":2,"decision":11,"answer":{"do":"no_block"}},{"seat":2,"decision":12,"answer":{"do":"no_counter"}}],"8":[{"seat":2,"decision":15,"answer":{"do":"play_card","card":210,"number":"ST01-010","category":"character","cost":4}},{"seat":2,"decision":16,"answer":{"do":"attack","card":186,"target":211}}],"12":[{"seat":2,"decision":21,"answer":{"do":"end_turn"}}],"14":[{"seat":2,"decision":24,"answer":{"do":"no_block"}},{"seat":2,"decision":25,"answer":{"do":"counter","card":114,"number":"ST01-002","category":"character","counter":1000,"target":186}},{"seat":2,"decision":26,"answer":{"do":"no_counter"}}],"15":[{"seat":2,"decision":28,"answer":{"do":"no_block"}},{"seat":2,"decision":29,"answer":{"do":"no_counter"}}],"16":[{"seat":2,"decision":31,"answer":{"do":"no_block"}},{"seat":2,"decision":32,"answer":{"do":"no_counter"}}],"18":[{"seat":2,"decision":35,"answer":{"do":"play_card","card":153,"number":"ST01-015","category":"event","cost":4}},{"seat":2,"decision":36,"answer":{"do":"pick_cards","cards":[135]}},{"seat":2,"decision":37,"answer":{"do":"play_card","card":218,"number":"ST01-004","category":"character","cost":2}},{"seat":2,"decision":38,"answer":{"do":"attack","card":186,"target":171}},{"seat":2,"decision":39,"answer":{"do":"attack","card":210,"target":211}},{"seat":2,"decision":40,"answer":{"do":"end_turn"}}]},"fingerprint":"0b5d5cff13f73649b9e2b22a4b1ad97c71c2a1d534e913cca996a93e0d360f6e"}''',
    'guided': r'''{"schema":1,"token":"cccccccccccccccccccccccc","settings":{"deck":"ST-01","opponent":"ST-02","first":"you","level":"fast","seed":11,"mode":"guided"},"moves":[0,0,1,0,6,7,2,0,0,3,2,4],"ai_turns":{"1":[{"seat":2,"decision":1,"answer":{"do":"keep_hand"}}],"3":[{"seat":2,"decision":4,"answer":{"do":"end_turn"}}],"5":[{"seat":2,"decision":7,"answer":{"do":"no_counter"}}],"6":[{"seat":2,"decision":9,"answer":{"do":"play_card","card":109,"number":"ST02-006","category":"character","cost":4}},{"seat":2,"decision":10,"answer":{"do":"attack","card":175,"target":194}}],"10":[{"seat":2,"decision":15,"answer":{"do":"end_turn"}}],"12":[{"seat":2,"decision":18,"answer":{"do":"no_counter"}}]},"fingerprint":"49a1d4c3aa2a1d481930f209fdbc29d83c12f464ee03c1c65662c5724b99dc18"}''',
}

# Written by the client at commit b063e9f (0.4.1), whose engine had no words for this Leader's two options.
WORDLESS_SAVE = r'''{"schema":2,"token":"dddddddddddddddddddddddd","settings":{"deck":{"leader":"OP17-020","cards":[["EB01-018",4],["EB05-015",4],["OP06-031",4],["OP07-027",4],["OP08-027",4],["OP08-035",4],["OP09-038",4],["OP10-031",4],["OP11-032",4],["OP12-023",4],["OP12-035",4],["OP13-036",4],["OP15-030",2]]},"opponent":"ST-02","first":"you","level":"fast","seed":5,"mode":"bot"},"moves":[0,1],"ai_turns":{"1":[{"seat":2,"decision":1,"answer":{"do":"keep_hand"}}]},"fingerprint":"adcc711c6749469548edc196ce76df2661dbb1ae5df8478c3a748aa5cde01cf7"}'''


###############
# Table helpers
###############


def advance(table: gui.Table, state: dict) -> dict:
    """One computer decision."""
    return table.update(dict(op='advance', token=state['token'], decision=state['ask']['decision']))


def settle(table: gui.Table, state: dict) -> dict:
    """Advance the computer one decision at a time until the player decides."""
    while state['ask']['kind'] == 'waiting' and not state['view']['result']:
        state = advance(table, state)
    return state


def pick(ask: dict) -> int:
    """A player who plays and attacks when it can, so computer turns have something to answer."""
    for kind in ('play_card', 'attack', 'give_don', 'no_block', 'no_counter'):
        found = [c for c in ask['choices'] if c['do'] == kind]
        if found:
            return found[0]['n']
    return ask['choices'][0]['n']


def recorded(table: gui.Table) -> int:
    """How many computer decisions the table has on record."""
    return sum(len(turn) for turn in table.ai_turns.values())


def begin(table: gui.Table, **settings: object) -> dict:
    """Start a new match with these settings."""
    state = table.update(dict(op='state'))
    return table.update(dict(op='new', token=state['token'], decision=state['ask']['decision'], **settings))


def move(table: gui.Table, state: dict) -> dict:
    """The player's next decision."""
    return table.update(dict(op='move', token=state['token'], decision=state['ask']['decision'],
                             choice=pick(state['ask'])))


def refused(table: gui.Table, command: dict, reason: str = '') -> bool:
    """Whether the table refuses this command with a ValueError that mentions the reason."""
    try:
        table.update(command)
    except ValueError as error:
        return reason in str(error)
    return False


@contextlib.contextmanager
def tables() -> Iterator[tuple[Path, Callable[[], gui.Table]]]:
    """A temporary save file and a function that opens a table on it, each on its own engine."""
    with contextlib.ExitStack() as stack:
        save = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'solo.json'

        def launch() -> subprocess.Popen:
            return stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))

        yield save, lambda: gui.Table(launch(), save, restart=launch)


###############
# Cases
###############


def test_rival_resume_and_limits() -> None:
    """Rival identity survives a mid-turn save. The lesson and ranked queues retain their original policies."""
    with tables() as (_, opened):
        table=opened()
        for style in ('pressure','guard','control'):
            for level in ('rookie','fast','full'):
                state=begin(table,mode='bot',style=style,level=level,seed=11,first='ai')
                assert table.ai_level()==level+':'+style
                assert state['settings']['style']==style
                assert table.ai_snapshot(dict(op='advance',token=state['token'],decision=state['ask']['decision'])) is None
                assert advance(table,state)['ask']['decision']>state['ask']['decision']
        state=begin(table,mode='bot',style='control',level='fast',seed=21,first='ai')
        state=advance(table,state)
        other=opened()
        assert other.fingerprint(other.update(dict(op='state')))==table.fingerprint(state)
        assert other.recovery=='restored' and other.ai_level()=='fast:control'
        for extra in (dict(mode='bot',style='unknown'),dict(mode='bot',style=[]),
                      dict(mode='extra_ranked',style='pressure'),dict(mode='extra',level='rookie')):
            assert refused(table,dict(op='new',token=state['token'],decision=state['ask']['decision'],**extra))
        begin(table,mode='guided',style='pressure',level='full')
        assert table.ai_level()=='lesson'
        begin(table,mode='bot',level='fast')
        assert table.ai_level()=='fast'


def test_each_advance_makes_one_decision() -> None:
    """Every advance adds exactly one decision to the game, the record and the save."""
    with tables() as (save, opened):
        table = opened()
        state = begin(table, first='ai', seed=21, level='fast')
        assert (state['ask']['kind'], state['view']['decision'], recorded(table)) == ('waiting', 0, 0), state['ask']
        steps = 0
        while state['view']['turn'] < 5 and not state['view']['result']:
            if state['ask']['kind'] != 'waiting':
                state = move(table, state)
                continue
            before, count = state['view']['decision'], recorded(table)
            state = advance(table, state)
            steps += 1
            assert (state['view']['decision'], recorded(table)) == (before + 1, count + 1), steps
            assert json.loads(save.read_text())['schema'] == 2
        assert steps > 5, steps


def test_stale_or_player_advance_is_refused() -> None:
    """A stale advance, or one on the player's turn, changes neither the table nor its save."""
    with tables() as (save, opened):
        table = opened()
        state = begin(table, first='ai', seed=21, level='fast')
        valid: dict[str, Any] = dict(op='advance', token=state['token'], decision=state['ask']['decision'])
        saved = save.read_bytes()
        for stale in (dict(decision=valid['decision'] + 1), dict(token='0' * 24), dict(decision=None)):
            assert refused(table, {**valid, **stale}, 'another tab'), stale
        assert table.fingerprint(table.update(dict(op='state'))) == table.fingerprint(state)
        assert (recorded(table), save.read_bytes()) == (0, saved)
        state = advance(table, state)
        assert refused(table, valid, 'another tab'), 'the same advance twice'
        state = settle(table, state)
        assert state['ask']['kind'] != 'waiting'
        count, saved = recorded(table), save.read_bytes()
        assert refused(table, dict(valid, decision=state['ask']['decision']), 'your turn')
        assert table.fingerprint(table.update(dict(op='state'))) == table.fingerprint(state)
        assert (recorded(table), save.read_bytes()) == (count, saved)


def test_save_in_the_middle_of_a_computer_turn() -> None:
    """A save taken while the computer is deciding reopens there and finishes the turn the same way."""
    with tables() as (save, opened):
        table = opened()
        state = begin(table, first='ai', seed=21, level='fast')
        for _ in range(600):
            if state['ask']['kind'] != 'waiting':
                state = move(table, state)
                continue
            state = advance(table, state)
            if state['ask']['kind'] == 'waiting' and state['view']['active_seat'] == 2 and state['view']['turn'] >= 3:
                break
        assert (state['ask']['kind'], state['view']['active_seat']) == ('waiting', 2), 'the computer is deciding'
        middle, snapshot = state, save.read_bytes()
        finished = settle(table, state)
        table.process.stdin.close()
        table.process.wait(timeout=5)
        save.write_bytes(snapshot)
        reopened = opened()
        restored = reopened.update(dict(op='state'))
        assert reopened.recovery == 'restored' and 'saveWarning' not in restored, reopened.recovery
        assert reopened.fingerprint(restored) == table.fingerprint(middle)
        assert restored['history'] == middle['history']
        resumed = settle(reopened, restored)
        assert reopened.fingerprint(resumed) == table.fingerprint(finished)
        assert resumed['history'] == finished['history']
        assert reopened.ai_turns == table.ai_turns


def test_schema_one_saves_load_and_continue() -> None:
    """Saves written by the previous client reopen exactly, play on and are saved in the new form."""
    for name, text in OLD_SAVES.items():
        with tables() as (save, opened):
            old = json.loads(text)
            assert old['schema'] == 1, name
            save.write_text(text)
            table = opened()
            state = table.update(dict(op='state'))
            assert table.recovery == 'restored' and 'saveWarning' not in state, (name, table.recovery)
            assert table.fingerprint(state) == old['fingerprint'], name
            # The log is written again as the save replays, and is no part of its fingerprint.
            assert not [line for line in state['history'] if line.startswith('AI ')], state['history']
            assert (table.moves, table.ai_turns) == (old['moves'], old['ai_turns']), name
            for _ in range(3):
                state = settle(table, move(table, state))
            upgraded = json.loads(save.read_text())
            assert (upgraded['schema'], upgraded['token']) == (2, old['token']), name
            assert upgraded['moves'][:len(old['moves'])] == old['moves'], name
            again = opened()
            assert again.fingerprint(again.update(dict(op='state'))) == table.fingerprint(state), name
            assert again.recovery == 'restored', name


def test_wordless_choice_saves_load_and_continue() -> None:
    """A 0.4.1 save paused on a 'choose one' without words reopens there and plays on; no other mismatch is accepted."""
    old = json.loads(WORDLESS_SAVE)
    with tables() as (save, opened):
        save.write_text(WORDLESS_SAVE)
        table = opened()
        state = table.update(dict(op='state'))
        assert table.recovery == 'restored' and 'saveWarning' not in state, table.recovery
        assert (state['ask']['kind'], state['ask']['ability']) == ('pick_modes', 'OP17-020#1'), state['ask']
        assert [c['label'] for c in state['ask']['choices']] == state['ask']['mode_texts'], state['ask']
        assert table.fingerprint(state) != old['fingerprint'], 'the save holds the older form'
        state = settle(table, move(table, state))
        again = opened()
        assert again.fingerprint(again.update(dict(op='state'))) == table.fingerprint(state)
        assert again.recovery == 'restored'
        # Damage is still damage, on that decision or a move before it.
        for damage in (dict(fingerprint='bad'), dict(moves=old['moves'][:-1]), dict(settings=dict(old['settings'], seed=6))):
            save.write_text(json.dumps({**old, **damage}))
            assert opened().update(dict(op='state'))['saveWarning'] == 'incompatible', damage


def test_open_games_replay_with_the_older_form() -> None:
    """A host replays solo games and games between two people against what each seat last saw, with the same exception."""
    deck = json.loads(WORDLESS_SAVE)['settings']['deck']
    with tables() as (_, opened):
        table = opened()
        for seats in (['human', 'ai'], ['human', 'human']):
            game = table.call('start', decks=[deck, 'ST-02'], check_decks=False, seed=5, seats=seats, first=1)['game']
            table.call('act', game=game, seat=1, decision=0, choice=0)
            if seats[1] == 'ai':
                table.call('ai', game=game, repeat=False, level='fast', capture=True)
            else:
                table.call('act', game=game, seat=2, decision=1, choice=0)
            effect = next(c for c in table.call('decision', game=game, seat=1)['choices'] if c['do'] == 'activate_effect')
            table.call('act', game=game, seat=1, decision=2, choice=effect['n'])
            shown = table.call('decision', game=game, seat=1)
            assert shown['kind'] == 'pick_modes' and shown['mode_texts'], shown
            seen = table.games[game]['observed']
            seen['decision', 1] = table.action_proof({**shown, 'mode_texts': None})
            table.replay_games(table.process)
            assert table.call('decision', game=game, seat=1)['mode_texts'] == shown['mode_texts']
            seen['decision', 1] = table.action_proof({**shown, 'mode_texts': None, 'pick': 2})
            refused_by = ''
            try:
                table.replay_games(table.process)
            except RuntimeError as error:
                refused_by = str(error)
            assert 'last visible state' in refused_by, seats
            table.call('end', game=game)


def test_host_reopens_a_wordless_choice() -> None:
    """A linked captain's solo game, kept by the host with the older form as its proof, is there after a restart."""
    deck = json.loads(WORDLESS_SAVE)['settings']['deck']
    with tables() as (save, opened):
        device = 'e' * 64
        store = host_store.Store(save.parent / 'host', opened())

        def play(host: host_store.Store, op: str = 'state', **data: Any) -> dict[str, Any]:
            return cast(dict[str, Any], host.request('/table', dict(profileDevice=device, op=op, **data)))

        store.request('/profile', dict(op='enable', device=device, library={}))
        state = play(store)
        state = play(store, 'new', token=state['token'], decision=state['ask']['decision'], deck=deck, opponent='ST-02',
                     first='you', seed=5, level='fast')
        while state['ask']['kind'] != 'pick_modes':
            wanted = [c['n'] for c in state['ask'].get('choices', []) if c['do'] in ('keep_hand', 'activate_effect')]
            state = play(store, 'move' if wanted else 'advance', token=state['token'], decision=state['ask']['decision'],
                         **(dict(choice=wanted[0]) if wanted else {}))
        (game,) = store.table.games.values()
        shown = store.table.call('decision', game=next(iter(store.table.games)), seat=1)
        game['observed']['decision', 1] = store.table.action_proof({**shown, 'mode_texts': None})
        with store.db:
            store.checkpoint()
        store.close()
        again = host_store.Store(save.parent / 'host', opened())
        try:
            assert again.restored == 1 and again.unfinished is None
            assert gui.Table.fingerprint(play(again)) == gui.Table.fingerprint(state)
        finally:
            again.close()


def test_older_form_covers_only_the_abilities_listed() -> None:
    """Fourteen abilities had no words. The older form leaves every other decision, and the one it copies, alone."""
    assert len(gui.UNWORDED_MODES) == 14
    choices = [dict(n=0, do='pick_modes', modes=[0], label='Rest it.'), dict(n=1, do='pick_modes', modes=[1], label='K.O. it.')]
    ask = dict(kind='pick_modes', ability='OP17-020#1', choices=choices, mode_texts=['Rest it.', 'K.O. it.'])
    older = gui.older_form(ask)
    assert older and older['mode_texts'] is None and [c['label'] for c in older['choices']] == ['Modes [0]', 'Modes [1]']
    assert ask['mode_texts'] == ['Rest it.', 'K.O. it.'] and choices[0]['label'] == 'Rest it.', 'the decision itself is kept'
    assert gui.older_form({**ask, 'ability': 'OP06-093#1'}) is None, 'its bullets were already returned'
    assert gui.older_form({**ask, 'kind': 'yes_no'}) is None


###############
# Discovery (python3 -m unittest discover -s browser)
###############

CASES = (test_rival_resume_and_limits, test_each_advance_makes_one_decision, test_stale_or_player_advance_is_refused,
         test_save_in_the_middle_of_a_computer_turn, test_schema_one_saves_load_and_continue,
         test_wordless_choice_saves_load_and_continue, test_open_games_replay_with_the_older_form,
         test_host_reopens_a_wordless_choice, test_older_form_covers_only_the_abilities_listed)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
