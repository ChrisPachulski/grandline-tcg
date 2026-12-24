"""Every shape a deck list comes in is read into the same cards, a name is never guessed, and each line left out is named."""

###############
# Imports and constants
###############

import json
import tempfile
import unittest
from contextlib import ExitStack
from typing import Any

if __package__:
    from . import gui, lists, play
else:
    import gui
    import lists
    import play


def card(name: str, category: str, *colors: str) -> dict[str, Any]:
    """A card's record as far as a list needs it."""
    return dict(name=name, category=category, colors=list(colors))


CARDS = {'OP01-001': card('Roronoa Zoro', 'leader', 'Red'), 'OP01-060': card('Donquixote Doflamingo', 'leader', 'Blue'),
         'OP03-040': card('Nami', 'leader', 'Blue'), 'OP01-016': card('Nami', 'character', 'Red'), 'ST01-007': card('Nami', 'character', 'Red'),
         'OP04-011': card('Nami', 'character', 'Blue'), 'OP01-025': card('Roronoa Zoro', 'character', 'Red'), 'P-001': card('Monkey.D.Luffy', 'character', 'Red'),
         'OP01-054': card('X.Drake', 'character', 'Green', 'Red'), 'OP01-026': card('Gum-Gum Fire-Fist Pistol Red Hawk', 'event', 'Red'),
         'ST13-006': card('Curly.Dadan', 'character', 'Black'), 'OP04-064': card('Mr.3(Galdino)', 'character', 'Red'), 'OP06-061': card('Germa 66', 'stage', 'Red'),
         'EB01-009': card('Bell-mère', 'character', 'Red')}
ZORO = '1xOP01-001\n'


def read(text: str, **picks: str) -> dict[str, Any]:
    """The list as the page gets it back."""
    return lists.read(CARDS, dict(list=text, picks={k.replace('_', ' '): v for k, v in picks.items()}))


def why(text: str) -> list[tuple[int, str]]:
    """The lines a list loses, with the reason."""
    return [(m['line'], m['why']) for m in read(text)['missed']]


###############
# Shapes
###############


def test_every_shape_of_a_numbered_line() -> None:
    """The count stands before or after, with or without an x, and the number in any letter case, with or without a name."""
    for line in ('4xOP01-016', '4 x OP01-016', '4x OP01-016', '4 OP01-016', '4OP01-016', 'OP01-016 x4', 'OP01-016x4', 'OP01-016 x 4', 'x4 OP01-016',
                 '4 OP01-016 Nami', '4 Nami (OP01-016)', '4x Nami [OP01-016]', 'Nami (OP01-016) x4', 'OP01-016 Nami x4', 'OP01-016,4', 'OP01-016\t4',
                 '4xop01-016', '4 Op01-016 nami', '4 × OP01–016', '- 4 OP01-016', '• 4x OP01-016', '(4) OP01-016', '4X OP01-016_p1', '  4   OP01-016  ',
                 '4 OP01-016 Nami OP01', '4 OP01-016 x4', '1. 4x OP01-016'):
        got = read(ZORO+line)
        assert (got['leader'], got['cards'], got['missed'], got['choices']) == ('OP01-001', [['OP01-016', 4]], [], []), (line, got)
    assert read(ZORO+'OP01-016\nOP01-016')['cards'] == [['OP01-016', 2]], 'a card on a line of its own is one copy'
    assert read(ZORO+'4xP-001')['cards'] == [['P-001', 4]]
    assert read(ZORO+'2 OP01-016\r\n\r\n2 op01-016\r\n')['cards'] == [['OP01-016', 4]]


def test_the_leader_line() -> None:
    """With or without a count, under a heading or with one in front, by number or by name, and only one of them."""
    for line in ('OP01-001', '1 OP01-001', '1xop01-001', 'OP01-001 x1', 'Leader: OP01-001', 'Leader: 1x OP01-001 Roronoa Zoro', 'Leader\nOP01-001', 'Leader (1)\n1 Roronoa Zoro',
                 'Leader: Roronoa Zoro', '1 Donquixote Doflamingo (OP01-001)'):
        got = read(line+'\n4 P-001')
        assert (got['leader'], got['cards'], got['missed'], got['choices']) == ('OP01-001', [['P-001', 4]], [], []), (line, got)
    assert read('1 Donquixote Doflamingo\n4 Nami')['cards'] == [['OP04-011', 4]], 'a Leader given by name sets the colors'
    assert why('4 OP01-001\n4 P-001') == why('4 Donquixote Doflamingo\n4 P-001') == [(1, 'A deck has 1 Leader, not 4.')]
    assert why(ZORO+'1 OP01-060') == why(ZORO+'1 Donquixote Doflamingo') == [(2, 'This is a second Leader. Keep one.')]
    got = read('4 P-001')
    assert (got['leader'], got['cards'], got['missed']) == (None, [['P-001', 4]], []), 'the rest of a list without a Leader is read'


def test_comments_headings_and_blank_lines() -> None:
    """They are neither cards nor problems."""
    text = '# My deck, 4 Nami\n// from chat\n\n== Leader ==\n1 OP01-001\n\nCharacters (8)\n4 OP01-016\n;note\n## Event:\n4 OP01-026\n-----\nStage (0)\nMain Deck\nTotal: 50 cards\nDeck list'
    got = read(text)
    assert (got['leader'], got['cards'], got['missed'], got['size']) == ('OP01-001', [['OP01-016', 4], ['OP01-026', 4]], [], 8), got


###############
# Names
###############


def test_a_name_that_means_one_card() -> None:
    """Punctuation, accents and case do not matter, and a name with a digit or an x keeps it."""
    for line, number, copies in (('4 Monkey.D.Luffy', 'P-001', 4), ('4x monkey d luffy', 'P-001', 4), ('Monkey D. Luffy x3', 'P-001', 3), ('MONKEY.D.LUFFY', 'P-001', 1),
                                 ('4 X.Drake', 'OP01-054', 4), ('4xX.Drake', 'OP01-054', 4), ('4 x x drake', 'OP01-054', 4), ('X.Drake 2', 'OP01-054', 2),
                                 ('4 Mr.3(Galdino)', 'OP04-064', 4), ('4 Mr.3', 'OP04-064', 4), ('Germa 66', 'OP06-061', 1), ('2 Germa 66', 'OP06-061', 2), ('Germa 66 x2', 'OP06-061', 2),
                                 ('4 Bell-mere', 'EB01-009', 4), ('4 Monkey.D.Luffy (Alternate Art)', 'P-001', 4), ('4 Roronoa Zoro', 'OP01-025', 4), ('1 Roronoa Zoro', 'OP01-025', 1)):
        got = read(ZORO+line)
        assert (got['cards'], got['missed'], got['choices']) == ([[number, copies]], [], []), (line, got)
    assert read('1 OP01-060\n4 Nami')['cards'] == [['OP04-011', 4]], 'the Leader decides which Nami'
    assert read('4 Nami\n1 OP01-060')['cards'] == [['OP04-011', 4]], 'wherever its line stands'
    assert why(ZORO+'4 Curly.Dadan') == [(2, 'No card of this name has a color of your Leader.')]


def test_a_name_that_fits_several_cards_is_asked_about() -> None:
    """Nothing is guessed: the cards that fit come back beside the line, the rest is read, and only one of those can be picked."""
    got = read(ZORO+'4 Nami\n4 P-001')
    assert got['cards'] == [['P-001', 4]] and got['missed'] == []
    assert got['choices'] == [dict(line=2, text='4 Nami', copies=4, options=['OP01-016', 'ST01-007'], number=None)]
    picked = read(ZORO+'4 Nami\n4 P-001', **{'4_Nami': 'ST01-007'})
    assert picked['cards'] == [['ST01-007', 4], ['P-001', 4]]
    assert picked['choices'] == [dict(got['choices'][0], number='ST01-007')], 'it can be picked again'
    assert read(ZORO+'4 Nami', **{'4_Nami': 'OP04-011'})['cards'] == [], 'a card that does not fit is no answer'
    # Without a Leader a single copy may be the Leader or not. The pick settles the colors of every other line.
    text = '1 Nami\n4 Donquixote Doflamingo\n4 nami'
    assert [c['options'] for c in read(text)['choices']] == [['OP03-040', 'OP01-016', 'ST01-007', 'OP04-011'], ['OP01-016', 'ST01-007', 'OP04-011']]
    led = read(text, **{'1_Nami': 'OP03-040'})
    assert (led['leader'], led['cards'], [c['number'] for c in led['choices']]) == ('OP03-040', [['OP04-011', 4]], ['OP03-040']), led


###############
# What is left out
###############


def test_every_line_left_out_is_named() -> None:
    """A mixed list: what can be read is, and each other line comes back with its number, its words and the reason."""
    text = '\n'.join(('Leader: Roronoa Zoro', '4xop01-016', 'hello there', 'OP01-025 x2 Zoro', '4 Nami', '4 ZZ99-999', '', '0 P-001', '4 OP01-016 or OP01-025',
                      '4 P-001 x3', '3 X.Drake', 'P-001 maybe 4', '4 <b>Luffy</b>', '12345678 P-001'))
    got = read(text)
    assert (got['leader'], got['cards'], got['size']) == ('OP01-001', [['OP01-016', 4], ['OP01-025', 2], ['OP01-054', 3]], 9), got
    assert [(m['line'], m['text']) for m in got['missed']] == [(3, 'hello there'), (6, '4 ZZ99-999'), (8, '0 P-001'), (9, '4 OP01-016 or OP01-025'), (10, '4 P-001 x3'),
                                                               (12, 'P-001 maybe 4'), (13, '4 <b>Luffy</b>'), (14, '12345678 P-001')]
    unclear = 'It is not clear how many copies this line means.'
    assert [m['why'] for m in got['missed']] == ['This is not a card number or the whole name of a card.', 'ZZ99-999 is not a known card number.', 'The count is 0.',
                                                 'This line has more than one card number.', unclear, unclear, 'This is not a card number or the whole name of a card.', 'No deck holds that many copies.']
    assert [c['line'] for c in got['choices']] == [5]


def test_what_is_no_list_is_refused() -> None:
    """Only text of a sensible length is read."""
    for data in ({}, dict(list=7), dict(list='x', picks=[1]), dict(list='x'*(lists.MOST_TEXT+1))):
        try:
            lists.read(CARDS, data)
        except ValueError:
            continue
        raise AssertionError(data)
    assert read('')['cards'] == [] and read(' \n ')['missed'] == []


def test_the_real_catalog() -> None:
    """Every starter deck, written by number and then by name, comes back as it was or asks about the name."""
    with ExitStack() as stack:
        own = gui.Table(stack.enter_context(play.open_server(stack.enter_context(tempfile.TemporaryFile()))))
        for deck in own.starters:
            rows = [[deck['leader'], 1], *deck['cards']]
            got = lists.read(own.library, dict(list='\n'.join(f'{q}x{n}' for n, q in rows)))
            assert (got['leader'], got['cards'], got['missed']) == (deck['leader'], deck['cards'], []), deck['id']
            named = lists.read(own.library, dict(list='\n'.join(['1 '+deck['leader'], *(f"{q} {own.library[n]['name']}" for n, q in deck['cards'])])))
            assert named['missed'] == [] and json.dumps(named), (deck['id'], named['missed'])
            sure = dict(named['cards'])
            asked = {n for c in named['choices'] for n in c['options']}
            assert all(n in asked or sure[n] >= q for n, q in deck['cards']), deck['id']


CASES = [test_every_shape_of_a_numbered_line, test_the_leader_line, test_comments_headings_and_blank_lines, test_a_name_that_means_one_card,
         test_a_name_that_fits_several_cards_is_asked_about, test_every_line_left_out_is_named, test_what_is_no_list_is_refused, test_the_real_catalog]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """Run the cases above as unittest function cases."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
