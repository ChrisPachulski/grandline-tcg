"""Versioned data-only rosters. Selection is sampled once per process, never per turn."""
import argparse
from datetime import date
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path.home()/'grandline-game/maintenance/rosters'
CORPUS = 'engine/data/corpus/cards.json'
RULES = 'browser/web/formats.json'
FILES = (CORPUS, RULES, 'engine/cards/effects/census.json', 'engine/cards/effects/compiled_specs.json',
         'engine/cards/effects/property_results.json', 'engine/engine2/check_cards.json', 'engine/playable.json')


def current_season(rules, day=None):
    day=day or date.today().isoformat()
    published=sorted((s for s in rules['seasons'] if s['published']),key=lambda s:s['from'])
    for season in published:
        if season['from']<=day<=season['to']:
            return season
    fallback=published[-1] if day>published[-1]['to'] else published[0]
    return dict(fallback,id=fallback['id']+' (outside season)',published=False)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(folder):
    # Bind the data to this engine revision, including hand-written effect records.
    inputs = sorted(p for p in (ROOT/'engine').rglob('*') if p.suffix in ('.py','.json'))
    hashes = {str(p.relative_to(ROOT)):digest(p) for p in inputs}
    hashes[RULES] = digest(ROOT/RULES)
    hashes.update({'preview/'+rel:digest(folder/rel) for rel in FILES})
    return hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()


def check(folder, expected):
    if not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):
        raise ValueError('Invalid roster ID')
    if identity(folder)!=expected:
        raise ValueError('Roster damaged or built for another engine')
    rows=json.loads((folder/CORPUS).read_text())
    numbers={c['number'] for c in rows}
    playable=json.loads((folder/'engine/playable.json').read_text())['cards']
    if (len(numbers)!=len(rows) or numbers!=playable.keys() or
            not all(v.get('engine_ok') is True for v in playable.values())):
        raise ValueError('Roster includes unverified cards')


def copy_data(source, target):
    for rel in FILES:
        (target/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/rel,target/rel)


def selection(store):
    try:
        return json.loads((store/'selection.json').read_text())
    except FileNotFoundError:
        return dict(current='bundled',previous=None)


def save_selection(store, current, previous):
    store.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=store,delete=False) as tmp:
        json.dump(dict(current=current,previous=previous),tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,store/'selection.json')
    return current


def use_bundled(store):
    try:
        previous=selection(store)['current']
    except (ValueError,KeyError,TypeError):
        previous=None
    if previous=='bundled':
        return previous
    return save_selection(store,'bundled',previous)


def select(store, folder=None, expected=None, review=None):
    store.mkdir(parents=True,exist_ok=True)
    current=selection(store)['current']
    if folder is None:
        expected=selection(store)['previous']
        if expected is None:
            raise ValueError('No previous roster')
    else:
        check(folder,expected)
        if current!='bundled':
            try:
                check(store/current,current)
            except (ValueError,OSError,TypeError,KeyError):
                # A different engine may already be running the bundled fallback.
                current='bundled'
        base=ROOT if current=='bundled' else store/current
        old={c['number']:c for c in json.loads((base/CORPUS).read_text())}
        new={c['number']:c for c in json.loads((folder/CORPUS).read_text())}
        if any(new.get(n)!=card for n,card in old.items()):
            raise ValueError('Automatic selection only supports additive updates')
        if review:
            receipt=json.loads(review.read_text())
            if (receipt['version']!=expected or receipt.get('ok') is not True
                    or sorted(receipt['collection'])!=sorted(receipt['held'])
                    or new.keys() & receipt['collection'].keys()):
                raise ValueError('Review file does not match this preview')
        if not (store/expected).exists():
            with tempfile.TemporaryDirectory(dir=store) as scratch:
                stage=Path(scratch)/'data'
                copy_data(folder,stage)
                check(stage,expected)
                stage.rename(store/expected)
        if review:
            with tempfile.NamedTemporaryFile(mode='w',dir=store,delete=False) as tmp:
                json.dump(receipt,tmp)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name,store/expected/'review.json')
    if expected!='bundled':
        check(store/expected,expected)
    if current!=expected:
        return save_selection(store,expected,current)
    return expected


def resolve(store):
    """Use only bundled executable code. Recheck the exact bytes used by this process."""
    try:
        current=selection(store)['current']
        if current=='bundled':
            return ROOT,None,'bundled'
        if not isinstance(current,str) or not re.fullmatch('[0-9a-f]{64}',current):
            raise ValueError('Invalid roster selection')
        scratch=tempfile.TemporaryDirectory(prefix='grandline-')
        try:
            dest=Path(scratch.name)
            shutil.copytree(ROOT/'engine',dest/'engine',ignore=shutil.ignore_patterns('__pycache__'))
            copy_data(store/current,dest)
            check(dest,current)
            return dest,scratch,current
        except Exception:
            scratch.cleanup()
            raise
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return ROOT,None,'bundled (selected roster unavailable)'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['activate','rollback','status','bundled'])
    parser.add_argument('--preview',type=Path)
    parser.add_argument('--id')
    parser.add_argument('--review',type=Path,help='Verified result.json for collection-only cards')
    args=parser.parse_args()
    if args.action=='activate':
        if not args.preview or not args.id:
            parser.error('Provide the verified --preview directory and its reviewed --id')
        print(select(STORE,args.preview,args.id,args.review))
    elif args.action=='bundled':
        print(use_bundled(STORE))
    elif args.action=='rollback':
        print(select(STORE))
    else:
        print(json.dumps(selection(STORE)))
else:
    ACTIVE, _scratch, VERSION = resolve(STORE)
