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
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STORE = Path.home()/'grandline-game/maintenance/rosters'
CORPUS = 'engine/data/corpus/cards.json'
RULES = 'browser/web/formats.json'
FILES = (CORPUS, RULES, 'engine/cards/effects/census.json', 'engine/cards/effects/compiled_specs.json',
         'engine/cards/effects/property_results.json', 'engine/engine2/check_cards.json', 'engine/playable.json')
PINNED_SEASON: str | None = None  # host_store sets it to the season a private host's store opened with


def current_season(rules: dict[str, Any], day: str | None = None) -> dict[str, Any]:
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


def baseline(store):
    """An installed app update may already include every card in a previous selection."""
    current=selection(store)['current']
    if current=='bundled':
        return current,ROOT
    if not isinstance(current,str) or not re.fullmatch('[0-9a-f]{64}',current):
        raise ValueError('Invalid current roster')
    try:
        check(store/current,current)
    except ValueError:
        before=json.loads((store/current/CORPUS).read_text())
        after={c['number']:c for c in json.loads((ROOT/CORPUS).read_text())}
        if not before or len(before)>=len(after) or any(after.get(c['number'])!=c for c in before):
            raise
        return 'bundled',ROOT
    return current,store/current


def stage(store, folder, expected, review, on):
    """Approve a complete local build for the first desktop launch on/after its date."""
    day=date.fromisoformat(on)
    check(folder,expected)
    receipt=json.loads(review.read_text())
    if (receipt.get('ok') is not True or receipt.get('version')!=expected
            or receipt.get('preview_error') or receipt.get('restrictions_changed') is not False
            or any(receipt.get(k)!=[] for k in ('removed_cards','removed_printings','removed_series','card_changes'))
            or sorted(receipt.get('collection',{}))!=sorted(receipt['held'])):
        raise ValueError('The verified result does not authorize an additive update')
    current,base=baseline(store)
    validate_delta(base,folder,receipt)
    if current==expected:
        raise ValueError('This version is already active')
    queue=store/'queue'
    queue.mkdir(parents=True,exist_ok=True)
    if (queue/'pending.json').exists():
        raise ValueError('A release is already scheduled')
    with tempfile.TemporaryDirectory(dir=queue) as tmp:
        source=Path(tmp)/'data'
        copy_data(folder,source)
        check(source,expected)
        write_json(source/'review.json',receipt)
        target=queue/expected
        if target.exists():
            check(target,expected)
            if digest(source/'review.json')!=digest(target/'review.json'):
                raise ValueError('Existing review differs')
        else:
            source.rename(target)
    release=dict(on=day.isoformat(),version=expected,base=current,review=digest(target/'review.json'))
    if (queue/'error.json').exists():
        os.replace(queue/'error.json',queue/'previous-error.json')
    write_json(queue/'pending.json',release)
    return release


def validate_delta(base,folder,receipt):
    if receipt['corpus_sha256']!=digest(base/CORPUS) or receipt['formats_sha256']!=digest(base/RULES):
        raise ValueError('This release was built against another roster')
    old={r['number']:r for r in json.loads((base/CORPUS).read_text())}
    new={r['number']:r for r in json.loads((folder/CORPUS).read_text())}
    if (any(new.get(n)!=v for n,v in old.items()) or sorted(new.keys()-old.keys())!=sorted(receipt['ready'])
            or new.keys() & set(receipt['held']) or not receipt['ready']):
        raise ValueError('Not a strictly additive release')
    policy=json.loads((base/RULES).read_text())
    for n in sorted(receipt['ready']):
        blocks=new[n]['blocks']
        if not blocks:
            raise ValueError('Unknown season eligibility')
        for season in policy['seasons']:
            if any(b=='X' or int(b)>=season['first_block'] for b in blocks):
                season['legal']+=1
            else:
                season['rotated'].append(n)
    if policy!=json.loads((folder/RULES).read_text()):
        raise ValueError('Unexpected format or deck changes')


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as tmp:
        json.dump(data,tmp,sort_keys=True)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,path)


def scheduled(store):
    pending=store/'queue/pending.json'
    if not pending.exists():
        return None
    info=json.loads(pending.read_text())
    if not isinstance(info,dict) or not re.fullmatch('[a-f0-9]{64}',info['version']):
        raise ValueError('Invalid release record')
    date.fromisoformat(info['on'])
    return info


def deploy_due(store, today=None):
    """Invoked only before desktop bootstrap. Replay-safe after an interrupted activation."""
    info=scheduled(store)
    if not info or date.fromisoformat(info['on'])>(today or date.today()):
        return None
    version=info['version']
    current,base=baseline(store)
    if current not in (version,info['base']):
        raise ValueError('Selection changed since approval')
    queue=store/'queue'
    source=queue/version
    review=source/'review.json'
    check(source,version)
    if digest(review)!=info['review']:
        raise ValueError('Review changed after scheduling')
    if current!=version:
        validate_delta(base,source,json.loads(review.read_text()))
        select(store,source,version,review)
    else:
        check(store/version,version)
    os.replace(queue/'pending.json',queue/'applied.json')
    return version


def deployment_status(store):
    try:
        item=scheduled(store)
        if not item:
            return 'No scheduled release'
        if (store/'queue/error.json').is_file():
            return 'Release blocked · review required'
        return 'Next launch from '+item['on']
    except (ValueError,TypeError,OSError,KeyError):
        return 'Invalid release schedule'


def resolve(store):
    """Use only bundled executable code. Recheck the exact bytes used by this process."""
    try:
        current,_base=baseline(store)
        if current=='bundled':
            version='bundled' if selection(store)['current']=='bundled' else 'bundled (previous cards included)'
            return ROOT,None,version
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
    parser.add_argument('action',choices=['activate','rollback','status','bundled','schedule','cancel','apply-due'])
    parser.add_argument('--on',default=date.today().isoformat())
    parser.add_argument('--preview',type=Path)
    parser.add_argument('--id')
    parser.add_argument('--review',type=Path,help='Verified result.json for collection-only cards')
    args=parser.parse_args()
    if args.action=='schedule':
        if not args.preview or not args.id or not args.review:
            parser.error('Provide --preview, --id and --review from the verified build')
        print(json.dumps(stage(STORE,args.preview,args.id,args.review,args.on)))
    elif args.action=='apply-due':
        print(deploy_due(STORE) or 'No release due')
    elif args.action=='cancel':
        if (STORE/'queue/pending.json').exists():
            os.replace(STORE/'queue/pending.json',STORE/'queue/cancelled.json')
    elif args.action=='activate':
        if not args.preview or not args.id:
            parser.error('Provide the verified --preview directory and its reviewed --id')
        print(select(STORE,args.preview,args.id,args.review))
    elif args.action=='bundled':
        print(use_bundled(STORE))
    elif args.action=='rollback':
        print(select(STORE))
    else:
        print(json.dumps(dict(selection(STORE),deployment=deployment_status(STORE))))
else:
    ACTIVE, _scratch, VERSION = resolve(STORE)


def desktop_release():
    global ACTIVE, _scratch, VERSION
    try:
        if deploy_due(STORE):
            ACTIVE, _scratch, VERSION = resolve(STORE)
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as error:
        # A missing file or bad hash must never prevent the previous roster from booting.
        try:
            write_json(STORE/'queue/error.json',dict(reason=str(error)))
        except OSError:
            pass
