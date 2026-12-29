"""A player who searches their own deck knows its cards by the same ids whoever was asked first: a computer's pick chosen by another
engine is legal at the table, and a match replayed without its questions goes the same way."""
import itertools
import json
import random
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import play
else:
    import play

ROOT = Path(__file__).resolve().parent
SEARCHER = 'ST03-007'   # Sentomaru: plays a Pacifista from the deck


class SearchIds(unittest.TestCase):
    def test_a_search_needs_no_question_to_be_answered(self: 'SearchIds') -> None:
        decks = {d['id']: d for d in json.loads((ROOT/'web/formats.json').read_text())['decks']}
        deck = dict(leader=decks['ST-03']['leader'], cards=decks['ST-03']['cards'])
        ids, picks = itertools.count(), {1: 0, 2: 0}
        with tempfile.TemporaryFile() as log, play.open_server(log) as asked, play.open_server(log) as silent:
            def call(server: object, op: str, **args: object) -> dict:
                """One request to either engine."""
                return play.call(server, ids, op, **args)  # type: ignore[arg-type]
            for seed in range(1, 200):
                dice = random.Random(seed)
                setup = dict(decks=[deck, deck], seats=['human', 'ai'], seed=seed, first=1, sealed=[2])
                one, two = (call(server, 'start', **setup)['game'] for server in (asked, silent))
                for _ in range(400):
                    ask = call(asked, 'decision', game=one, seat=1)
                    if ask['kind'] == 'game_over':
                        break
                    seat = ask['deciding_seat']
                    if seat == 2:
                        step = call(asked, 'ai', game=one, repeat=False, level='rookie', capture=True)['trace'][0]
                        there = call(silent, 'act', game=two, **step)
                        picks[2] += step['answer'].get('do') == 'pick_cards' and bool(step['answer']['cards']) and max(step['answer']['cards']) > 99
                    else:
                        moves = ask['choices']
                        wanted = [c for c in moves if c.get('number') == SEARCHER or c['do'] == 'pick_cards' and c['cards']]
                        gifts = [c for c in moves if c['do'] == 'give_don']
                        chosen = dice.choice(wanted or gifts or moves)
                        picks[1] += chosen['do'] == 'pick_cards' and any(o.get('searched') for o in ask.get('options', []))
                        act = dict(seat=1, decision=ask['decision'], choice=chosen['n'])
                        here = call(asked, 'act', game=one, **act)
                        there = call(silent, 'act', game=two, **act)
                        self.assertEqual(here['events'], there['events'], f'seed {seed}')
                    self.assertEqual(call(asked, 'view', game=one, seat=1)|{'game': ''}, call(silent, 'view', game=two, seat=1)|{'game': ''}, f'seed {seed}')
                for server, game in ((asked, one), (silent, two)):
                    call(server, 'end', game=game)
                if min(picks.values()) >= 4:
                    return
        self.fail(f'too few searches to judge: {picks}')


if __name__ == '__main__':
    unittest.main()
