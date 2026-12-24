"""Build a reviewable roster in isolation. Never modify a running table."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__:
    from . import operations, roster_source
else:
    import operations, roster_source

ROOT = Path(__file__).resolve().parent.parent
CORPUS = 'data/corpus/cards.json'
EFFECTS = 'cards/effects/'


def save(path, value):
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')


def merge(old, incoming):
    """Preserve local art provenance and pricing fields across source refreshes."""
    result = []
    for card in incoming:
        previous = old.get(card['number'], {})
        prints = {p['id']: p for p in previous.get('printings', [])}
        result.append({**previous, **card, 'printings': [
            {**prints.get(p['id'], {}), **p} for p in card['printings']]})
    return result


def compile_cards(engine):
    sys.path.insert(0, str(ROOT/'engine'/EFFECTS))
    try:
        import compiler
        census, specs = compiler.build_census(compiler.load_cards(engine/CORPUS))
    finally:
        sys.path.pop(0)
    save(engine/EFFECTS/'census.json', census)
    save(engine/EFFECTS/'compiled_specs.json', specs)


def verify(engine):
    for program in [(EFFECTS+'verify_properties.py', '--write'), ('engine2/suite.py',)]:
        subprocess.run([sys.executable, '-B', '-P', *program], cwd=engine, check=True,
                       env={k:v for k,v in os.environ.items() if k not in
                            ('GRANDLINE_SKIP_CHECKS','PYTHONOPTIMIZE','PYTHONPATH')})
    props = json.loads((engine/EFFECTS/'property_results.json').read_text())
    for spec in json.loads((engine/EFFECTS/'compiled_specs.json').read_text()):
        row = props.get(spec['number'], {})
        if row.get('pass') is not True or row.get('text_hash') != spec['text_hash']:
            raise ValueError('Missing or stale property proof for '+spec['number'])
    cards = json.loads((engine/'playable.json').read_text())['cards']
    roster, _ = operations.roster(engine/CORPUS)
    if roster.keys() != cards.keys():
        raise ValueError('Incomplete playable report')
    return {n:c['why'] for n,c in cards.items() if not c['engine_ok']}


def differences(old, fresh, rules, bans):
    def prints(rows):
        return {p['id']: p for c in rows.values() for p in c['printings']}
    def series(rows):
        return {s for p in rows.values() for s in p['series']}
    def pairs(values):
        return {tuple(sorted(p)) for p in values}
    before, after = prints(old), prints(fresh)
    common = old.keys() & fresh.keys()
    changed = [n for n in common if old[n] != fresh[n]]
    edits = {n:[k for k in roster_source.CARD_FIELDS if old[n][k] != fresh[n][k]] for n in changed}
    return dict(new_cards=sorted(fresh.keys()-old.keys()), removed_cards=sorted(old.keys()-fresh.keys()),
                errata={n:fields for n,fields in edits.items() if fields}, card_changes=sorted(changed),
                new_printings=sorted(after.keys()-before.keys()), removed_printings=sorted(before.keys()-after.keys()),
                printing_changes=sorted(k for k in before.keys() & after.keys() if before[k]!=after[k]),
                new_series=sorted(series(after)-series(before)), removed_series=sorted(series(before)-series(after)),
                series=len(series(after)), printings=len(after), restrictions=bans,
                restrictions_changed=bool(bans['restricted'] or bans['effective'] != rules['asOf']
                    or {n for n,_ in bans['banned']} != set(rules['banned'])
                    or pairs(bans['banned_pairs']) != pairs(rules['pairs'])))


def scan(folder, offline=None):
    folder.mkdir(parents=True, exist_ok=False)
    if not offline:
        (folder/'official').mkdir()
    incoming, conflicts, bans, corrections = roster_source.collect(offline or folder/'official', offline=bool(offline))
    old, digest = operations.roster(operations.ROSTER)
    save(folder/'candidate.json', merge(old, incoming))
    fresh, candidate = operations.roster(folder/'candidate.json')
    rules = json.loads((operations.roster_store.ACTIVE/operations.roster_store.RULES).read_text())
    save(folder/'conflicts.json', conflicts)
    return dict(kind='full', checked=datetime.now(timezone.utc).isoformat(), ok=True,
                corpus_sha256=digest, formats_sha256=operations.formats_digest(), candidate=candidate, conflicts=len(conflicts),
                corrections=roster_source.outstanding(corrections, {**fresh, **old}),
                **differences(old, fresh, rules, bans))


def build(folder, report):
    """Never expose an incomplete build. Keep unsupported additions in the review file."""
    old, digest = operations.roster(operations.ROSTER)
    fresh, candidate = operations.roster(folder/'candidate.json')
    rules = json.loads((operations.roster_store.ACTIVE/operations.roster_store.RULES).read_text())
    if (digest != report['corpus_sha256'] or candidate != report['candidate']
            or operations.formats_digest()!=report.get('formats_sha256')):
        raise ValueError('Inputs changed since scan')
    if any(report[k] for k in ('removed_cards','removed_printings','removed_series','card_changes','restrictions_changed',
                                 'corrections')):
        raise ValueError('Review changes to existing records, corrections or restrictions before building')
    with tempfile.TemporaryDirectory(dir=folder) as work:
        engine = Path(work)/'engine'
        shutil.copytree(operations.ENGINE, engine, ignore=shutil.ignore_patterns('__pycache__','.hypothesis'))
        def check(rows):
            save(engine/CORPUS, list(rows.values()))
            compile_cards(engine)
            return verify(engine)
        held = check({**old, **fresh})
        save(folder/'held.json', held)
        if old.keys() & held.keys():
            raise ValueError('Previously playable cards held back')
        ready = sorted(fresh.keys()-old.keys()-held.keys())
        for n in ready:
            blocks = fresh[n]['blocks']
            if not blocks or any(b!='X' and not b.isdigit() for b in blocks):
                raise ValueError('Review block eligibility for '+n)
            for season in rules['seasons']:
                if any(b=='X' or int(b)>=season['first_block'] for b in blocks):
                    season['legal'] += 1
                else:
                    season['rotated'].append(n)
        approved = {**old, **{n:fresh[n] for n in ready}}
        if held:
            # Rebuild from the original frozen checks, never reuse proof from the larger trial.
            shutil.copyfile(operations.ENGINE/'engine2/check_cards.json', engine/'engine2/check_cards.json')
            if check(approved):
                raise ValueError('Filtered roster failed verification')
        preview = Path(work)/'preview'
        for rel in (CORPUS, EFFECTS+'census.json', EFFECTS+'compiled_specs.json',
                    EFFECTS+'property_results.json', 'engine2/check_cards.json', 'playable.json'):
            dest = preview/'engine'/rel
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(engine/rel, dest)
        (preview/'browser/web').mkdir(parents=True)
        save(preview/'browser/web/formats.json', rules)
        version=operations.roster_store.identity(preview)
        operations.roster_store.check(preview,version)
        preview.rename(folder/'preview')
        return dict(ready=ready, held=sorted(held), version=version,
                    collection=collection(fresh,held))


def collection(fresh,held):
    """Read-only collection rows never go to the engine, packs or deck picker."""
    fields=(*roster_source.CARD_FIELDS,'number','set','rarity')
    return {n:{**{k:fresh[n][k] for k in fields},'category':fresh[n]['category'].lower(),'held':True}
            for n in sorted(held)}


def refresh(folder: Path, offline: Path | None = None, validate: bool = False, publish: bool = False) -> dict[str, Any]:
    if offline and publish:
        raise ValueError('Cached pages cannot certify live freshness')
    report: dict[str, Any] = dict(kind='full', checked=datetime.now(timezone.utc).isoformat(), ok=False)
    try:
        report = scan(folder, offline)
        save(folder/'scan.json', report)
        if validate:
            report.update(build(folder, report))
        save(folder/'result.json', report)
        if validate and publish:
            operations.publish(report, operations.report_path().with_name('review.json'))
        return report
    except Exception as exc:
        if report['ok']:
            report.update(preview_error=str(exc))
            save(folder/'result.json',report)
        else:
            report.update(error=str(exc))
        raise
    finally:
        if publish:
            operations.publish(report, operations.report_path().with_name('full.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,help='New directory for this run')
    parser.add_argument('--offline',type=Path,help='Replay saved official HTML')
    parser.add_argument('--verify',action='store_true',help='Run development property and engine suites')
    parser.add_argument('--schedule-id',help='Stage only this exact preapproved version after verification')
    parser.add_argument('--on',help='Earliest local activation date (YYYY-MM-DD)')
    parser.add_argument('--save-report',action='store_true',help='Show this live scan in Maintenance')
    args=parser.parse_args()
    if args.offline and args.save_report:
        parser.error('Cached pages cannot certify live freshness')
    if args.schedule_id and (not args.on or not args.verify):
        parser.error('Automated scheduling requires --verify and --on')
    result=refresh(args.folder,args.offline,args.verify,args.save_report)
    if args.schedule_id:
        store=operations.roster_store
        result['schedule']=store.stage(store.STORE,args.folder/'preview',args.schedule_id,args.folder/'result.json',args.on)
    print(json.dumps(result,indent=2))
