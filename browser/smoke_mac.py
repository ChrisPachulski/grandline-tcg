"""Run the portable service from a signed private bundle with a disposable home and no scans."""
import argparse
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path

if __package__:
    from . import check_bundle
else:
    import check_bundle


def run(app):
    app=app.resolve()
    metadata=check_bundle.check(app,portable=True)
    resources=app/'Contents/Resources'
    with tempfile.TemporaryDirectory() as home:
        env={'HOME':home,'PATH':'/usr/bin:/bin','GRANDLINE_CARDS':str(Path(home)/'empty')}
        cmd=[resources/'runtime/bin/python3.11','-Bu',resources/'browser/desktop.py']
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,cwd=home,env=env) as child:
            try:
                url='http://127.0.0.1:'+str(int(child.stdout.readline()))
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))

                def request(path,body=None):
                    data=json.dumps(body).encode() if body else None
                    req=urllib.request.Request(url+path,data=data,headers={'Origin':url,'Content-Type':'application/json'})
                    with opener.open(req,timeout=15) as response:
                        return json.load(response)

                status=request('/health')
                if status['engine']!='ready' or status['art']!=0:
                    raise RuntimeError('Engine or art isolation check failed')
                catalog=request('/catalog')
                if not catalog['desktop'] or len(catalog['cards'])!=status['cards']:
                    raise RuntimeError('Roster mismatch')
                with opener.open(url+'/art/ST37-001',timeout=5) as response:
                    if b'<svg' not in response.read():
                        raise RuntimeError('Missing source-only art')
                if not catalog.get('admiral'):
                    raise RuntimeError('The level Admiral is not offered')
                decks={d['id']:{'leader':d['leader'],'cards':d['cards']} for d in catalog['formats']['decks']}
                state=request('/table',dict(op='state'))
                for level in ('fast','admiral'):
                    state=request('/table',dict(op='new',token=state['token'],decision=state['ask']['decision'],level=level,
                                deck=decks['deck_GL37'],opponent=decks['deck_GL38'],mode='standard',seed=17))
                    for step in range(1200):
                        if state['view']['result']:
                            metadata[level]=dict(steps=step,result=state['view']['result'])
                            break
                        if state['ask']['kind']=='waiting':
                            state=request('/table',dict(op='advance',token=state['token'],decision=state['ask']['decision']))
                            continue
                        options=state['ask']['choices']
                        choice=next((x for x in options if x['do'] in ('attack','play')),options[0])
                        state=request('/table',dict(op='move',token=state['token'],
                                      decision=state['ask']['decision'],choice=choice['n']))
                    else:
                        raise RuntimeError(f'Match did not finish at level {level}')
                metadata.update(cards=status['cards'])
            finally:
                child.stdin.close()
                if child.wait(timeout=10)!=0:
                    raise RuntimeError('Desktop service failed to stop')
    check_bundle.check(app,portable=True)
    return metadata


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    print(json.dumps(run(parser.parse_args().bundle)))
