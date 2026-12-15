"""Read-only local diagnostics. No watcher, installer, or service restart is invoked."""
import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent
ENGINE=ROOT.parent/'engine'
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


def source_report(digest, path=None):
    if path is None:
        path=Path(os.environ.get('GRANDLINE_UPDATE_REPORT',Path.home()/'grandline-game/maintenance/update_check.json'))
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
        keys=('new_cards','removed_cards','errata','card_changes','new_printings','removed_printings','printing_changes','new_series','removed_series')
        if any(not isinstance(report.get(k),list) for k in keys):
            raise ValueError
        changes=sum(len(report[k]) for k in keys)
        return dict(status='review' if changes else 'checked',checked=checked,changes=changes,
                    reason=f'{changes} reported differences. Check restrictions separately.')
    except (OSError, ValueError, AttributeError, TypeError):
        return dict(status='unknown',reason='No verified source report. Freshness unknown.')


def inventory(art):
    cards,digest=roster(ROSTER)
    confirmed=json.loads((ENGINE/'playable.json').read_text())['cards']
    missing=sorted(n for n in cards if not confirmed.get(n,{}).get('engine_ok'))
    files={f.stem for f in art.glob('*.jpg')}
    rules=json.loads((ROOT/'web/formats.json').read_text())
    return dict(cards=len(cards),digest=digest,held=len(missing),art=len(files & cards.keys()),
                season=rules['seasons'][0]['id'],restrictions=rules['asOf'],source=source_report(digest))


def health(table,art):
    status=inventory(art)
    with table.lock:
        try:
            hello=table.call('hello')
            status.update(engine='ready' if hello.get('cards')==status['cards'] else 'mismatch',
                          protocol=hello.get('protocol'))
        except (OSError,RuntimeError,ValueError):
            status['engine']='unavailable'
        status.update(rooms=len(table.rooms.rooms),solo=table.game is not None)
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
    parser.add_argument('command',choices=[*TOOLS,'mcp'])
    parser.add_argument('--candidate',type=Path)
    parser.add_argument('--port',type=int,default=48787)
    args=parser.parse_args()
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
