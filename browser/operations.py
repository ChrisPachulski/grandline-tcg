"""Read-only local diagnostics. No watcher, installer, or service restart is invoked."""
import argparse
import hashlib
import html
from html.parser import HTMLParser
import re
import time
import tempfile
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parent
if __package__:
    from . import roster_store
else:
    import roster_store

ENGINE=roster_store.ACTIVE/'engine'
ROSTER=ENGINE/'data/corpus/cards.json'


def roster(path):
    raw=path.read_bytes()
    rows=json.loads(raw)
    if not isinstance(rows,list) or not rows:
        raise ValueError('The candidate is not a nonempty card list.')
    cards={}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('number'),str) or not row.get('name'):
            raise ValueError('Invalid card record.')
        if row['number'] in cards:
            raise ValueError('Duplicate number '+row['number'])
        cards[row['number']]=row
    return cards, hashlib.sha256(raw).hexdigest()


def compare(path):
    current,base=roster(ROSTER)
    candidate,new=roster(path)
    added=sorted(candidate.keys()-current.keys())
    removed=sorted(current.keys()-candidate.keys())
    changed=sorted(n for n in current.keys() & candidate.keys() if current[n]!=candidate[n])
    return dict(installed=base,candidate=new,added=added,removed=removed,changed=changed,
                verdict='review required' if added or changed or removed else 'same records')


def printing_ids(page):
    # The source changed "results" to "Results". Still insist on a complete page.
    found=re.search(r'<div[^>]*class=["\']countCol["\'][^>]*>(.*?)</div>',page,re.I|re.S)
    value=re.fullmatch(r'\s*([0-9,]+)\s+results?\s*',re.sub(r'<[^>]+>', ' ',html.unescape(found[1])),re.I) if found else None
    ids=re.findall(r'<dl[^>]+class="modalCol"[^>]+id="([^"]+)"',page)
    if not value or int(value[1].replace(',',''))!=len(ids) or not ids or len(set(ids))!=len(ids):
        raise ValueError(f'Incomplete series, found {len(ids)} printing blocks. No changes applied.')
    return ids


class SeriesReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active=False
        self.options=[]
        self.entries={}

    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if tag=='select':
            self.active=values.get('name')=='series'
        elif self.active and tag=='option':
            if self.options:
                raise ValueError('Unclosed series option.')
            self.options=[values.get('value') or '']

    def handle_data(self,data):
        if self.options:
            self.options.append(data)

    def handle_endtag(self,tag):
        if tag=='select':
            self.active=False
        if tag=='option' and self.options:
            sid,*parts=self.options
            self.options=[]
            text=' '.join(re.sub('<[^>]+>',' ',''.join(parts)).split())
            if not sid and text.casefold()=='no filter':
                return
            code=re.search(r'\[([^\]]+)\]$',text)
            label=code[1] if code else text
            if (not label or not re.fullmatch('[0-9]+',sid)
                    or label in self.entries or sid in self.entries.values()):
                raise ValueError('Invalid or ambiguous series option.')
            self.entries[label]=sid


def series_index(page):
    reader=SeriesReader()
    reader.feed(page)
    reader.close()
    if not reader.entries or reader.options or reader.active:
        raise ValueError('Could not read complete series index.')
    return reader.entries


def check_index():
    """Preview additions and removals. Never overwrite a roster or restart a game."""
    records,digest=roster(ROSTER)
    baseline={s for card in records.values() for entry in card['printings'] for s in entry['series']}
    result: dict[str, Any]=dict(kind='series-index',corpus_sha256=digest,ok=False,
                checked=datetime.now(timezone.utc).isoformat())
    def fetch(suffix):
        req=urllib.request.Request('https://en.onepiece-cardgame.com/cardlist/'+suffix,
                                   headers={'User-Agent':'Grandline/0.3 local roster review'})
        with urllib.request.urlopen(req,timeout=15) as response:
            return response.read().decode('utf-8')
    try:
        page=fetch('')
        printing_ids(page)
        series=series_index(page)
        added=sorted(series.keys()-baseline)
        removed=sorted(baseline-series.keys())
        if len(removed)>5 or len(added)>12:
            raise ValueError('Series index changed substantially. Manual review required.')
        proposed={}
        for label in added:
            time.sleep(1.2)
            ids=printing_ids(fetch('?series='+series[label]))
            numbers=sorted({n.split('_')[0] for n in ids})
            proposed[label]=dict(printings=len(ids),new_numbers=[n for n in numbers if n not in records])
        result.update(ok=True,new_series=added,removed_series=removed,series=len(series),proposed=proposed)
    except (ValueError,OSError) as error:
        result['error']=str(error)
    return result


def report_path():
    return Path.home()/'grandline-game/maintenance/series.json'


def refresh_report():
    """Publish only the latest diagnostic, including failures. Leave installed cards alone."""
    result=check_index()
    publish(result,report_path())
    return result


def publish(result,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=dest.parent,delete=False) as f:
        json.dump(result,f,indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,dest)
    return result


def formats_digest():
    return roster_store.digest(roster_store.ACTIVE/roster_store.RULES)


def reviewed_additions(report, path):
    """Only show trial results for the same baseline and exact source candidate."""
    try:
        review=json.loads(path.with_name('review.json').read_text())
        if (not report.get('candidate') or report['candidate']!=review['candidate']
                or review['formats_sha256']!=report['formats_sha256']
                or review['corpus_sha256']!=report['corpus_sha256'] or review['ok'] is not True
                or report['restrictions_changed'] or review['restrictions_changed']
                or not isinstance(review['version'],str) or not re.fullmatch('[0-9a-f]{64}',review['version'])
                or sorted(review['held']+review['ready'])!=sorted(report['new_cards'])):
            return {}
        return dict(ready=review['ready'],held=review['held'],version=review['version'])
    except (OSError,ValueError,KeyError,TypeError):
        return {}


def source_report(digest, path=None):
    if path is None:
        full=report_path().with_name('full.json')
        path=Path(os.environ.get('GRANDLINE_UPDATE_REPORT',full if full.exists() else report_path()))
    try:
        report=json.loads(path.read_text())
        if not isinstance(report,dict):
            raise ValueError
        checked=report.get('checked')
        if report.get('ok') is not True:
            return dict(status='failed', checked=checked, reason='Last source check failed. Freshness unknown.')
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(checked.replace('Z','+00:00'))).total_seconds()
        if not 0<=age<=86400 or report.get('corpus_sha256')!=digest:
            return dict(status='stale',checked=checked,reason='Report is old or describes another roster.')
        if report.get('kind')=='series-index':
            added=report['new_series']
            removed=report['removed_series']
            if not isinstance(added,list) or not isinstance(removed,list):
                raise ValueError
            new=sum(len(info['new_numbers']) for info in report['proposed'].values())
            reason=('Review '+', '.join(added+removed)+f' · {new} new numbers.' if added or removed else 'No changed series names.')
            return dict(status='review' if added or removed else 'index only',checked=checked,
                        reason=reason+' Series index only. Errata and bans not checked.')
        if report.get('formats_sha256')!=formats_digest():
            return dict(status='stale',checked=checked,reason='The format rules have changed. Check restrictions again.')
        keys=('new_cards','removed_cards','card_changes','new_printings','removed_printings',
              'printing_changes','new_series','removed_series')
        if (report.get('kind')!='full' or any(not isinstance(report.get(k),list) for k in keys)
                or any(type(report.get(k)) is not int or report[k]<=0 for k in ('series','printings'))
                or any(not isinstance(report.get(k),dict) for k in ('errata','corrections'))
                or type(report.get('restrictions_changed')) is not bool):
            raise ValueError
        changed=any(report[k] for k in (*keys,'restrictions_changed','errata','corrections'))
        reason=(f"{report['series']} sets · {len(report['new_cards'])} new cards · "
                f"{len(report['errata'])} text or stat edits · {len(report['removed_cards'])} removed. "
                + ('Restrictions changed.' if report['restrictions_changed'] else 'Restrictions match.'))
        trial=reviewed_additions(report,path)
        if not trial and report['new_cards'] and set(report['new_cards'])==collection_only().keys():
            trial=dict(ready=[],held=report['new_cards'],version=roster_store.VERSION)
            reason=f"{report['series']} sets · {report['printings']} printings · {len(report['new_cards'])} collection only. "
            reason+=('Restrictions changed.' if report['restrictions_changed'] else 'Restrictions match.')
        if report['corrections']:
            reason+=f" Official corrections missing here: {len(report['corrections'])}."
        if trial and trial['ready']:
            reason+=f" Trial · {len(trial['ready'])} passed, {len(trial['held'])} held."
        elif changed:
            reason+=' Review required.'
        if report.get('preview_error'):
            reason+=' Preview blocked. See the operator report.'
        return dict(status='review' if changed or report.get('preview_error') else 'checked',
                    checked=checked,reason=reason,trial=trial,
                    **{k:report[k] for k in (*keys,'errata','corrections','restrictions_changed','series','printings')})
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        return dict(status='unknown',reason='No verified source report. Freshness unknown.')


def collection_only():
    if not re.fullmatch('[0-9a-f]{64}',roster_store.VERSION):
        return {}
    try:
        review=json.loads((roster_store.STORE/roster_store.VERSION/'review.json').read_text())
        cards=review['collection']
        if (review['version']!=roster_store.VERSION or review['ok'] is not True
                or sorted(cards)!=sorted(review['held'])
                or any(n!=c['number'] or c['held'] is not True or not re.fullmatch(r'[A-Z0-9]+-\d{3}',n)
                       for n,c in cards.items())):
            return {}
        return cards
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return {}


def inventory(art):
    cards,digest=roster(ROSTER)
    confirmed=json.loads((ENGINE/'playable.json').read_text())['cards']
    missing=sorted(n for n in cards if not confirmed.get(n,{}).get('engine_ok'))
    files={f.stem for f in art.glob('*.jpg')}
    rules=json.loads((roster_store.ACTIVE/roster_store.RULES).read_text())
    return dict(version=roster_store.VERSION,deployment=roster_store.deployment_status(roster_store.STORE),cards=len(cards),digest=digest,held=len(set(missing) | collection_only().keys()),art=len(files & cards.keys()),
                season=roster_store.current_season(rules)['id'],restrictions=rules['asOf'],source=source_report(digest))


def health(table,art):
    status=inventory(art)
    with table.lock:
        try:
            hello=table.call('hello')
            status.update(engine='ready' if hello.get('cards')==status['cards'] else 'mismatch',
                          protocol=hello.get('protocol'))
        except (OSError,RuntimeError,ValueError):
            status['engine']='unavailable'
        if table.host:
            status['host']=table.host.status()
            status['season']=table.host.season
        status.update(restarts=table.restarts,rooms=table.rooms.active_count(),solo=bool(table.game and not table.finished),
                      checkpoint=table.recovery or ('enabled' if table.checkpoint else 'session only'))
    return status


def report(command,args):
    if command=='roster_status':
        return inventory(Path(os.environ.get('GRANDLINE_CARDS', ROOT.parent/'assets/cards')))
    if command=='roster_compare':
        if not args.candidate:
            raise ValueError('No candidate file configured at launch.')
        return compare(args.candidate)
    if command=='server_status':
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            f'http://127.0.0.1:{args.port}/health',timeout=4) as res:
            return json.load(res)
    raise ValueError('Unknown diagnostic.')


TOOLS={'roster_status':'Inspect installed card coverage, restriction snapshot and source freshness.',
       'roster_compare':'Compare the configured candidate with the installed roster. No writes.',
       'server_status':'Check the local Grandline engine and room counts. No player data.'}


def rpc(request,args):
    if not isinstance(request,dict):
        return {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid request'}}
    if 'id' not in request:
        return None
    reply={'jsonrpc':'2.0','id':request['id']}
    method=request.get('method')
    if method=='initialize':
        result={'protocolVersion':'2025-06-18','capabilities':{'tools':{}},
                'serverInfo':{'name':'grandline-maintenance','version':'1.0.0'}}
    elif method=='ping':
        result={}
    elif method=='tools/list':
        result={'tools':[dict(name=k,description=v,inputSchema={'type':'object','properties':{},'additionalProperties':False},
                              annotations={'readOnlyHint':True}) for k,v in TOOLS.items()]}
    elif method=='tools/call':
        params=request.get('params',{})
        if not isinstance(params,dict) or not isinstance(params.get('name'),str) or params['name'] not in TOOLS or params.get('arguments',{})!={}:
            return dict(reply,error={'code':-32602,'message':'Invalid tool or arguments'})
        try:
            result={'content':[{'type':'text','text':json.dumps(report(params['name'],args))}]}
        except (ValueError,OSError,KeyError) as error:
            result={'isError':True,'content':[{'type':'text','text':str(error)}]}
    else:
        return dict(reply,error={'code':-32601,'message':'Method not found'})
    return dict(reply,result=result)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=[*TOOLS,'mcp','check_index'])
    parser.add_argument('--save-report',action='store_true',help='Store the latest series check for Settings')
    parser.add_argument('--candidate',type=Path)
    parser.add_argument('--port',type=int,default=48787)
    args=parser.parse_args()
    if args.command=='check_index':
        result=refresh_report() if args.save_report else check_index()
        print(json.dumps(result,indent=2))
        if not result['ok']:
            raise SystemExit(1)
        return
    if args.command!='mcp':
        print(json.dumps(report(args.command,args),indent=2))
        return
    for line in sys.stdin:
        try:
            reply=rpc(json.loads(line),args)
        except ValueError:
            reply={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Invalid JSON'}}
        if reply is not None:
            print(json.dumps(reply),flush=True)


if __name__=='__main__':
    run()
