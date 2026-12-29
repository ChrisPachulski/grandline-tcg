"""Isolated match practice under a server clock, with real tournament lists and replays."""
from contextlib import ExitStack
from pathlib import Path
import secrets
import tempfile
from typing import Any
import unittest
from unittest.mock import patch

if __package__:
    from . import formats, study
    from .test_replays import asks, begin, hosted, post, refusal, seen, table
    from .test_study import here, practice, visible
else:
    import formats
    import study
    from test_replays import asks, begin, hosted, post, refusal, seen, table
    from test_study import here, practice, visible


def settings() -> dict[str, Any]:
    return dict(op='cup', action='begin', deck='ST-01', opponents=[d['id'] for d in formats.PLACED[:3]],
                level='fast', minutes=25, assisted=False)


def test_three_rounds_replay_and_isolation() -> None:
    with ExitStack() as stack:
        own = table(stack)
        real = begin(own, mode='extra_ranked')
        cup = asks(own, **settings())
        key = cup['ticket']
        assert cup['round']==1 and cup['minutes']==25 and 1490 <= cup['remaining'] <= 1500
        assert len(set(cup['opponents']))==3
        for round_no in [1, 2, 3]:
            current = practice(own, key, 'state')
            visible(current)
            assert current['cup']['round']==round_no
            assert current['cup']['results']==cup['results']
            assert current['view']['opponent']['leader']['number']==formats.PLACED[round_no-1]['leader']
            for action in ('start', 'reset', 'undo', 'leave'):
                assert refusal(practice, own, key, action, step=0, **here(current))
            assert refusal(asks, own, op='cup', ticket=key, action='next', after=round_no)
            assert refusal(asks, own, op='cup', ticket=key, action='record', number=round_no)
            assert refusal(asks, own, op='hint', forecast=True, ticket=key, **here(current))
            if round_no==1:
                for _ in range(400):
                    visible(current)
                    if current['view']['result']:
                        break
                    if current['ask']['yours']:
                        choices=current['ask']['choices']
                        first=next((c for c in choices if c['do']!='end_turn'),choices[0])
                        current = practice(own,key,'move',choice=first['n'],**here(current))
                    else:
                        current = practice(own,key,'advance',**here(current))
                assert current['view']['result'] and current['view']['result']['reason']!='concession'
            else:
                current = practice(own,key,'concede',**here(current))
            assert len(current['cup']['results'])==round_no and current['earned']==0
            assert len(practice(own,key,'state')['cup']['results'])==round_no
            assert refusal(practice, own, key, 'concede', **here(current))
            line=asks(own,op='cup',ticket=key,action='record',number=round_no)['record']
            watched=asks(own,op='watch',record=line,study=True)
            assert watched['frames'][-1]['view']['result']==current['view']['result']
            assert seen(own.update({'op':'state'})['view'])==seen(real['view'])
            if round_no<3:
                cup=asks(own,op='cup',action='next',ticket=key,after=round_no)
                assert refusal(asks,own,op='cup',action='next',ticket=key,after=round_no)
                assert refusal(practice, own, key,'concede',**here(current))
            else:
                assert refusal(asks,own,op='cup',action='next',ticket=key,after=round_no)
        assert len(asks(own,op='cup',action='status',ticket=key)['results'])==3
        practice(own, key, 'release')
        assert refusal(asks,own,op='cup',action='status',ticket=key)
        assert len(own.studies['engine'].games)==0 and own.token==real['token']


def test_server_accounts_for_each_timeout_and_checks_the_deck() -> None:
    with ExitStack() as stack:
        own=table(stack)
        for data in [dict(deck={}),dict(minutes=True),dict(minutes=1000),dict(level='impossible'),dict(assisted=1),
                     dict(opponents=[]),dict(opponents=['bad']*3),dict(opponents=[formats.PLACED[0]['id']]*3)]:
            assert refusal(asks,own,**{**settings(),**data})
        with patch.object(own,'owned_verdict',return_value=dict(legal=False,problems=[dict(message='Collect that card.')])):
            assert 'Collect' in refusal(asks,own,**settings())
        with patch.object(study, 'cup_clock', return_value=100.):
            key=asks(own,**settings())['ticket']
            before=practice(own,key,'state')
        with patch.object(study, 'cup_clock', return_value=1601.):
            after=practice(own,key,'move',choice=0,**here(before))
            assert after['view']['result']['winner']==2
            assert after['cup']['results'][0]['reason']=='time'
            assert len(asks(own,op='cup',action='status',ticket=key)['results'])==1
            assert asks(own,op='cup',action='next',ticket=key,after=1)['remaining']==1500
        assert not own.game


def test_linked_captains_cannot_control_one_anothers_cups() -> None:
    with tempfile.TemporaryDirectory() as folder:
        proc,url=hosted(Path(folder))
        try:
            one,two=secrets.token_hex(32),secrets.token_hex(32)
            for device in (one,two):
                post(url,'/profile',op='enable',device=device,captain=dict(name='Sound',face='ST01-001'))
            def profile():
                return post(url,'/profile',op='read',device=one)['profile']
            saved=profile()
            key=post(url,'/replay',profileDevice=one,**settings())['ticket']
            assert refusal(post,url,'/replay',op='cup',action='status',ticket=key,profileDevice=two)
            assert refusal(post,url,'/replay',op='practice',action='state',ticket=key,profileDevice=two)
            a=post(url,'/replay',op='practice',action='state',ticket=key,profileDevice=one)
            b=post(url,'/replay',op='practice',action='concede',ticket=key,profileDevice=one,**here(a))
            assert b['view']['result'] and b['earned']==0 and profile()==saved
            assert refusal(post,url,'/replay',op='cup',action='record',ticket=key,number=1,profileDevice=two)
        finally:
            proc.terminate()
            proc.communicate(timeout=20)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    return unittest.TestSuite(map(unittest.FunctionTestCase, [test_three_rounds_replay_and_isolation,
        test_server_accounts_for_each_timeout_and_checks_the_deck, test_linked_captains_cannot_control_one_anothers_cups]))
