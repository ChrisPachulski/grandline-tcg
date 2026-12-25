"""Verify format rules, lesson playback, draft ownership and operations."""
import contextlib
import hashlib
import json
import random
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
from typing import Any
from unittest import mock

if __package__:
    from . import gui, formats, host_profiles, play, operations
else:
    import gui, formats, host_profiles, play, operations


# Drafts played on the version before packs had rarity slots (commit b063e9f): each pick one base 12 digit, each pool
# card its number in the set, then digests of all 72 packs seen and of both decks. They must never be recorded again.
RECORDED=(
    dict(edition='OP-04',seed=20261216,leader='OP04-058',opponent=1,
         picks='173876312000849650533010277360003000150006341110052263133110890161511110',
         pool=('077 106 062 060 036 099 113 028 115 084 112 117 100 080 067 025 031 064 104 102 110 075 116 112 063 112 029 '
         '033 099 038 032 071 081 101 036 016 037 084 031 060 115 095 096 067 030 117 102 094 099 069 071 097 059 100 '
         '076 065 037 076 027 093 047 104 119 079 008 108 065 098 099 107 097 116'),
         packs='b08dd75568687d6c',decks='5c2fc8a8e37efac9'),
    dict(edition='OP-01',seed=987654321,leader='OP01-002',opponent=2,
         picks='266676010010259312141110607725022100967715203210b90772420210826302133010',
         pool=('115 029 065 067 046 085 092 014 054 055 026 040 085 086 049 075 054 006 086 092 082 055 008 013 020 026 121 '
         '090 065 024 049 095 027 089 042 047 014 075 098 013 056 030 009 027 035 059 014 120 026 033 065 058 011 006 '
         '037 036 090 089 016 088 045 007 114 021 077 012 037 040 008 035 007 116'),
         packs='89428596a1c017ad',decks='2af4c465722ce2b7'),
)
# One draft under rules 2. If it changes, saved drafts change too: raise formats.DRAFT_RULES and keep the old pod.
RULES_2=dict(edition='OP-13',seed=424242,picks=RECORDED[1]['picks'],pod='d62f0ae06f2ab9c9',
             pool=('059 111 087 034 096 115 013 078 039 021 031 104 106 086 091 095 093 078 033 057 115 069 058 034 036 069 081 '
         '096 034 116 103 036 038 039 104 097 081 102 052 094 085 060 059 112 117 027 106 078 118 051 008 077 027 060 '
         '058 112 035 116 026 104 052 010 062 059 106 112 105 104 023 078 024 113'))
# Pods of seeds 0-19 in each set drafted before bots could share a Leader (commit 77c6fe7): packs dealt, crews, Leaders.
PODS_BEFORE_SHARING={
    'OP-18':'7abfffd7f08cace1','OP-15':'b6c45ac9e1824309','OP-13':'23df41a548805f34','OP-12':'1ef2071715c7fe3a',
    'OP-11':'7187b72b5191c01b','OP-10':'06b4031d3f0af841','OP-09':'3e5d6f004c079772','OP-08':'31682698f38d79d3',
    'OP-06':'f44a77abb2ba31ba','OP-05':'7cc5955782ff6e75','OP-04':'830ca33fa8d2897a','OP-02':'efe1ac7b94ad60f9',
    'OP-01':'3cea002ac69a15db'}
SHARED=('OP-16','OP-14','OP-03')  # two two-color Leaders for three bots


def digest(value: Any) -> str:
    """A short fingerprint of plain data."""
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()[:16]


def recorded(entry: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """The saved draft of a recording."""
    return dict(edition=entry['edition'],seed=entry['seed'],picks=[int(c,12) for c in entry['picks']],**extra)


def numbers(entry: dict[str, Any]) -> list[str]:
    """The recorded pool as card numbers."""
    return [entry['edition'].replace('-','')+'-'+n for n in entry['pool'].split()]


def settle(table,state):
    """Advance the computer one decision at a time until the player decides."""
    while state['ask']['kind']=='waiting' and not state['view']['result']:
        state=table.update(dict(op='advance',token=state['token'],decision=state['ask']['decision']))
    return state


class Formats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        log=cls.enterClassContext(tempfile.TemporaryFile())
        proc=cls.enterClassContext(play.open_server(log))
        cls.table=gui.Table(proc)
        cls.table.update({'op':'state'})

    def start(self,**params):
        s=self.table.update({'op':'state'})
        if s.get('binding'):  # a match that counts is given up before the next one
            s=self.table.update(dict(op='concede',token=s['token']))
        return self.table.update(dict(op='new',token=s['token'],decision=s['ask']['decision'],**params))

    def test_rotation_bans_and_reprints(self):
        self.assertTrue(formats.verdict(self.table,'ST-01','extra')['legal'])
        self.assertFalse(formats.verdict(self.table,'ST-01','standard')['legal'])
        self.assertNotIn('ST01-011',formats.ROTATED)
        self.assertIn('OP03-040',formats.BANNED)
        self.assertFalse(self.table.library['OP02-024']['banned'])
        for mode in ('standard','standard_ranked'):
            with self.assertRaises(ValueError):self.start(mode=mode)
        preset={d['id']:d for d in formats.RULES['decks']}
        self.start(mode='standard',deck=preset['ST-21'],opponent=preset['ST-22'])
        pair=formats.verdict(self.table,{'leader':'OP11-040','cards':[['OP11-067',2]]})
        self.assertIn('pair',[p['code'] for p in pair['problems']])
        for number in ('OP13-001','OP01-002'):
            pair=formats.verdict(self.table,{'leader':'EB05-001','cards':[[number,1]]})
            self.assertIn('pair',[p['code'] for p in pair['problems']])

    def test_lesson(self):
        s=self.start(mode='guided')
        for i in range(58):
            self.assertEqual(s['ask']['lesson'],i+1)
            self.assertEqual(len(s['ask']['choices']),1)
            s=settle(self.table,self.table.update(dict(op='move',token=s['token'],decision=s['ask']['decision'],
                                                       choice=s['ask']['choices'][0]['n'])))
        self.assertEqual(s['view']['result']['winner'],1)

    def test_pod_and_draft_limits(self):
        for edition in formats.FIRST_EVENTS:
            data: dict[str, Any]=dict(edition=edition,seed=111,picks=[])
            for i in range(72):
                state=formats.draft(self.table,data)
                self.assertEqual(len(state['pack']),12-i%12)
                self.assertEqual(len(state['pool']),i)
                data['picks'].append(0)
            state=formats.draft(self.table,data)
            available=lambda lead,state=state:[n for n in state['pool'] if set(self.table.library[n]['colors'])&set(self.table.library[lead]['colors'])]
            leader=max(state['leaders'],key=lambda n:len(available(n)))
            data.update(leader=leader,chosen=available(leader)[:30],opponent=0)
            start=self.start(mode='draft',draft=data)
            self.assertEqual(start['view']['you']['deck_count'],25)
            with self.assertRaises(ValueError):self.start(mode='draft',draft=dict(data,chosen=data['chosen'][:1]*30))
            self.assertEqual(sum(Counter(state['pool']).values()),72)

    def test_drafts_saved_before_rules_replay_the_same(self):
        for entry in RECORDED:
            run=recorded(entry)
            packs=[formats.draft(self.table,dict(run,picks=run['picks'][:i]))['pack'] for i in range(72)]
            self.assertEqual(digest(packs),entry['packs'])
            state=formats.draft(self.table,run)
            self.assertEqual(state['pool'],numbers(entry))
            chosen=[n for n in state['pool'] if n in state['playable'][entry['leader']]][:30]
            decks=formats.draft(self.table,dict(run,leader=entry['leader'],chosen=chosen,opponent=entry['opponent']),launch=True)
            self.assertEqual(digest(decks),entry['decks'])

    def test_rules_2_drafts_replay_the_same(self):
        run=recorded(RULES_2,rules=2)
        self.assertEqual(formats.DRAFT_RULES,2)
        self.assertEqual(formats.draft(self.table,run)['pool'],numbers(RULES_2))
        _,crews,captains=formats.pod(self.table,run['edition'],run['seed'],run['picks'])
        self.assertEqual(digest([crews,captains]),RULES_2['pod'])

    def test_sharing_leaves_the_other_sets_alone(self):
        real=formats.draft_pack
        for edition,before in PODS_BEFORE_SHARING.items():
            seen: list[Any]=[]
            for seed in range(20):
                dealt: list[list[str]]=[]
                def deal(*args: Any, dealt: list[list[str]] = dealt) -> list[str]:
                    """The real pack, noted before anyone picks from it."""
                    dealt.append(real(*args))
                    return list(dealt[-1])
                rng=random.Random(seed)
                picks=[rng.randrange(12-i%12) for i in range(72)]
                with mock.patch.object(formats,'draft_pack',deal):
                    _,crews,captains=formats.pod(self.table,edition,seed,picks)
                self.assertEqual((len(dealt),len(set(captains))),(24,3))
                seen.append([dealt,crews,captains])
            self.assertEqual(digest(seen),before,edition)

    def test_bots_share_a_leader_only_when_none_is_free(self):
        cards=self.table.library
        for edition in SHARED:
            pairs=formats.two_color(cards,formats.split(cards,edition)[0])
            self.assertEqual(len(pairs),2)
            for seed in range(20):
                rng=random.Random(seed)
                picks=[rng.randrange(12-i%12) for i in range(72)]
                _,crews,captains=formats.pod(self.table,edition,seed,picks)
                self.assertEqual(set(captains[:2]),set(pairs))
                self.assertIn(captains[2],pairs)
                twin=captains.index(captains[2])
                decks=[formats.crew_deck(self.table,edition,seed,crews[i+1],captains[i]) for i in (twin,2)]
                self.assertNotEqual(Counter(decks[0]),Counter(decks[1]))
                for i,deck in zip((twin,2),decks):
                    legal=set(formats.playable(self.table,captains[i],crews[i+1]))
                    own=Counter(n for n in crews[i+1] if n in legal)
                    # A deck leaves its own picks only when the bot drafted too few it may play.
                    self.assertEqual(sum((Counter(deck)-own).values()),max(0,30-own.total()))

    def test_draft_records_are_checked(self):
        run=dict(edition='OP-13',seed=1,picks=[],rules=2)
        self.assertEqual(len(formats.draft(self.table,run)['pack']),12)
        for wrong in (dict(rules=None),dict(rules=1),dict(rules=3),dict(rules=True),dict(rules='2'),dict(edition='OP-07'),
                      dict(edition='EB-01'),dict(edition=None),dict(edition=[]),dict(seed='1'),dict(picks=[12]),dict(picks=[0]*73)):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                formats.draft(self.table,dict(run,**wrong))

    def test_sets_that_can_be_drafted(self):
        sets=formats.events(self.table)
        cards=self.table.library
        self.assertTrue(set(formats.FIRST_EVENTS)<=set(sets))
        self.assertEqual(set(sets),{*PODS_BEFORE_SHARING,*SHARED})
        self.assertEqual(json.loads(self.table.catalog)['formats']['events'],sets)
        for edition in self.table.shop['packs']:
            leaders,pool=formats.split(cards,edition)
            wide=[n for n in leaders if len(cards[n]['colors'])==2
                  and len([k for k in pool if set(cards[k]['colors'])&set(cards[n]['colors'])])>=30]
            self.assertEqual(edition in sets,len(wide)>=2,edition)

    def test_packs_follow_the_store_slots(self):
        cards=self.table.library
        rule=formats.STORE['pack']
        slots=[s['odds'] for s in rule['slots'] for _ in range(s['count'])]
        self.assertEqual(len(slots),formats.PACK_SIZE)
        def lands(rarity: str, has: set[str]) -> str:
            """The rarity a slot gives in a set: the drawn one, or the next lower the packs hold."""
            return rarity if rarity in has else lands(rule['lower'][rarity],has)
        for edition in formats.events(self.table):
            pool=formats.split(cards,edition)[1]
            has={cards[n]['rarity'] for n in pool}
            last: Counter[str]=Counter()
            for seed in range(400):
                pack=formats.draft_pack(random.Random(seed),cards,pool)
                self.assertEqual(pack,formats.draft_pack(random.Random(seed),cards,pool))
                self.assertEqual(len(set(pack)),12)
                for n,odds in zip(pack,slots):
                    self.assertIn(n,pool)
                    self.assertIn(cards[n]['rarity'],{lands(r,has) for r in odds})
                last[cards[pack[-1]]['rarity']]+=1
            for rarity,share in rule['slots'][-1]['odds'].items():
                self.assertAlmostEqual(last[rarity]/400,share,delta=.1,msg=edition)

    def test_every_set_drafts_to_two_legal_decks(self):
        cards=self.table.library
        for edition in formats.events(self.table):
            run: dict[str, Any]=dict(edition=edition,seed=20261221,picks=[],rules=2)
            for i in range(72):
                state=formats.draft(self.table,run)
                self.assertEqual((len(state['pack']),len(state['pool'])),(12-i%12,i))
                run['picks'].append(state['suggest'])
            state=formats.draft(self.table,run)
            able=lambda lead,state=state:[n for n in state['pool'] if n in state['playable'][lead]]
            leader=max(state['leaders'],key=lambda n:len(able(n)))
            leaders,packed=formats.split(cards,edition)
            pool=set(packed)
            self.assertEqual(state['leaders'],leaders)
            _,crews,captains=formats.pod(self.table,edition,run['seed'],run['picks'])
            self.assertEqual((len(captains),len(set(captains))),(3,2 if edition in SHARED else 3))
            for crew in crews:
                self.assertEqual(len(crew),72)
                self.assertTrue(set(crew)<=pool)
            for opponent in range(3):
                run.update(leader=leader,chosen=able(leader)[:30],opponent=opponent)
                for deck in formats.draft(self.table,run,launch=True):
                    # A draft deck has 30 cards and any number of copies; every other deck rule of the engine holds.
                    found=self.table.call('check_deck',deck=deck)
                    self.assertEqual(found['size'],30)
                    self.assertEqual([p for p in found['problems'] if p['code'] not in ('size','copies','banned')],[],edition)

    def test_bots_take_a_playable_card_whenever_there_is_one(self):
        cards=self.table.library
        checked=0
        for edition in formats.events(self.table):
            leaders,pool=formats.split(cards,edition)
            for lead in formats.two_color(cards,leaders):
                legal=set(formats.playable(self.table,lead,pool))
                for seed in range(20):
                    rng=random.Random(seed)
                    pack=formats.draft_pack(rng,cards,pool)[:rng.randint(1,12)]
                    taken=pack[formats.choose(cards,pack,rng.sample(pool,20),legal)]
                    self.assertTrue(taken in legal or not legal&set(pack))
                    checked+=1
        self.assertGreater(checked,900)

    def test_nobody_is_given_a_leader_with_nothing_to_play(self):
        cards=self.table.library
        run: dict[str, Any]=dict(edition='OP-13',seed=424242,picks=recorded(RULES_2)['picks'],rules=2)
        leaders,pool=formats.split(cards,'OP-13')
        real,barred=formats.playable,formats.pod(self.table,'OP-13',run['seed'],run['picks'])[2]
        self.assertGreater(len(formats.two_color(cards,leaders)),len(barred))
        def none_for(lead: str) -> Any:
            """The deck rules with one Leader refused every card, whatever their colors."""
            return mock.patch.object(formats,'playable',lambda table,n,numbers:[] if n==lead else real(table,n,numbers))
        for lead in barred:
            with none_for(lead):
                self.assertNotIn(lead,formats.decks_open(self.table,leaders,pool))
                _,crews,captains=formats.pod(self.table,'OP-13',run['seed'],run['picks'])
                self.assertNotIn(lead,captains)
                self.assertEqual(len(set(captains)),3)
                for crew,captain in zip(crews[1:],captains):
                    self.assertEqual(len(formats.crew_deck(self.table,'OP-13',run['seed'],crew,captain)),30)
        # Counted by what the Leader may play: a set left with one usable Leader is not offered.
        for usable in (1,2):
            with mock.patch.object(formats,'playable',lambda table,n,numbers,usable=usable:real(table,n,numbers) if n in barred[:usable] else []):
                self.assertEqual(formats.draftable(self.table,'OP-13'),usable==2)

    def test_leader_deck_rules_hold_in_draft(self):
        """A Leader whose own rule bars cards is offered none of them."""
        cards=self.table.library
        pool=formats.split(cards,'OP-12')[1]
        barred=[n for n in pool if formats.shares(cards,n,'OP12-001') and (cards[n]['cost'] or 0)>=5]
        self.assertTrue(barred)
        self.assertFalse(set(barred)&set(formats.playable(self.table,'OP12-001',pool)))

    def test_a_draft_without_a_full_deck_can_be_replaced(self):
        cards=self.table.library
        run: dict[str, Any]=dict(edition='OP-13',seed=3,picks=[],rules=2,results={},chosen=[],version=1)
        held: Counter[str]=Counter()
        for _ in range(72):
            pack=formats.draft(self.table,run)['pack']
            taken=min(range(len(pack)),key=lambda i:held[cards[pack[i]]['colors'][0]])
            held[cards[pack[taken]]['colors'][0]]+=1
            run['picks'].append(taken)
        self.assertFalse(formats.buildable(formats.draft(self.table,run)))
        record: dict[str, Any]=dict(drafts={'OP-13':run})
        book: Any=SimpleNamespace(host=SimpleNamespace(table=self.table),db=contextlib.nullcontext(),
                                  read=lambda owner:record,save=lambda owner,entry:None)
        profiles: Any=host_profiles.Profiles
        fresh=dict(edition='OP-13',seed=4,picks=[],rules=2,version=1)
        self.assertEqual(profiles.draft(book,'a',dict(draft=fresh))['run']['seed'],4)
        # One that can still be played, and one still being picked, may not be replaced.
        good=dict(run,picks=[])
        for _ in range(72):
            good['picks'].append(formats.draft(self.table,good)['suggest'])
        self.assertTrue(formats.buildable(formats.draft(self.table,good)))
        for picks in (good['picks'],[0]):
            record['drafts']['OP-13']=dict(run,picks=picks)
            with self.assertRaises(ValueError):
                profiles.draft(book,'a',dict(draft=fresh))

    def test_profiles_keep_both_kinds_of_draft(self):
        record: dict[str, Any]={}
        book: Any=SimpleNamespace(host=SimpleNamespace(table=self.table),db=contextlib.nullcontext(),
                                  read=lambda owner:record,save=lambda owner,entry:None)
        profiles: Any=host_profiles.Profiles
        first,second=recorded(RECORDED[0],results={},chosen=[]),recorded(RULES_2,rules=2,results={},chosen=[])
        kept=profiles.drafts(book,{first['edition']:first,second['edition']:second})
        self.assertNotIn('rules',kept[first['edition']])
        self.assertEqual(kept[second['edition']]['rules'],2)
        record.update(drafts=kept)
        for run in list(kept.values()):
            again=profiles.draft(book,'a',dict(draft=run))
            self.assertEqual(again['run'],run)
            self.assertEqual(len(again['pool']),72)
        # The rules a draft began under cannot be swapped under its picks.
        begun=profiles.draft(book,'a',dict(draft=dict(edition='OP-01',seed=5,picks=[])))['run']
        with self.assertRaises(ValueError):
            profiles.draft(book,'a',dict(draft=dict(begun,rules=2)))

    def test_failed_source_check_is_not_current(self):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/'report.json'
            self.assertEqual(operations.source_report('a',file)['status'],'unknown')
            file.write_text(json.dumps(dict(ok=False,summary='nothing to bring in')))
            self.assertEqual(operations.source_report('a',file)['status'],'failed')
            file.write_text(json.dumps(dict(ok=True,checked=datetime.now(timezone.utc).isoformat(),corpus_sha256='b')))
            self.assertEqual(operations.source_report('a',file)['status'],'stale')
            self.assertEqual(operations.compare(operations.ROSTER)['verdict'],'same records')

    def test_mcp_stdio(self):
        requests=[dict(jsonrpc='2.0',id=i,method=method,params={'name':'roster_status','arguments':{}})
                  for i,method in enumerate(['initialize','tools/list','tools/call','bad'])]
        output=subprocess.check_output([sys.executable,'-B',operations.__file__,'mcp'],
            input=''.join(json.dumps(d)+'\n' for d in requests),text=True)
        init,listing,result,error=map(json.loads,output.splitlines())
        self.assertEqual(init['result']['serverInfo']['name'],'grandline-maintenance')
        self.assertEqual(len(listing['result']['tools']),3)
        self.assertEqual(json.loads(result['result']['content'][0]['text'])['cards'],len(self.table.library))
        self.assertEqual(error['error']['code'],-32601)

    def test_result_count_changes_are_checked(self):
        for suffix in ('Results','results','Result'):
            page=f'<div class="countCol"> 1 {suffix} </div><dl class="modalCol" id="ST37-001"></dl>'
            self.assertEqual(operations.printing_ids(page),['ST37-001'])
            with self.assertRaises(ValueError):
                operations.printing_ids(page.replace(' 1 ',' 2 '))
        with self.assertRaises(ValueError): operations.printing_ids('<div>not a card list</div>')
