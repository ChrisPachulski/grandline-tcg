"""Local concurrent-match rehearsal. Starts its own disposable service on loopback."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request


def run(size):
    with tempfile.TemporaryDirectory() as home:
        command=[sys.executable,'-Bu',str(Path(__file__).with_name('host.py').resolve()),
                 'run','--state',home,'--port','0']
        def launch():
            proc=subprocess.Popen(command,stdout=subprocess.PIPE,text=True,env=dict(os.environ,HOME=home))
            line=proc.stdout.readline()
            if not line:
                proc.wait()
                raise RuntimeError('Private service did not start')
            return proc,line.split()[-1].rstrip('/')

        def stop():
            proc.kill()
            proc.wait(timeout=10)
            proc.stdout.close()

        def request(op=None,**kw):
            data=json.dumps(dict(op=op,**kw)).encode() if op else None
            req=urllib.request.Request(url+('/room' if op else '/health'),data=data,
                             headers={'Origin':url,'Content-Type':'application/json'})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=25) as result:
                return json.load(result)

        def create(i):
            a=request('create',first='host',deck='ST-01')
            b=request('join',code=a['code'],deck='ST-02')
            players=[dict(code=a['code'],key=p['key']) for p in (a,b)]
            request('start',**players[0])
            return players

        def views(players):
            return [request('poll',**p)['state'] for p in players]

        def play(players,limit):
            delays=[]
            for _ in range(limit):
                pair=views(players)
                if any(s['view']['opponent']['hand'] is not None for s in pair):
                    raise RuntimeError('Unexpected opponent hand')
                if pair[0]['view']['result']:
                    if pair[1]['view']['result']!=pair[0]['view']['result']:
                        raise RuntimeError('Result disagreement')
                    for p in players:
                        request('leave',**p)
                    return delays
                i=0 if pair[0]['ask']['yours'] else 1
                actor=pair[i]
                before=time.perf_counter()
                request('move',**players[i],choice=actor['ask']['choices'][0]['n'],
                        decision=actor['ask']['decision'],token=actor['token'])
                delays.append((time.perf_counter()-before)*1000)
            if limit>10:
                raise RuntimeError('Match did not finish within limit')
            return delays

        proc,url=launch()
        try:
            with ThreadPoolExecutor(max_workers=size) as pool:
                seats=list(pool.map(create,range(size)))
                first=list(pool.map(lambda players:play(players,8),seats))
                prior=list(pool.map(views,seats))
                stop()
                started=time.perf_counter()
                proc,url=launch()
                restored=list(pool.map(views,seats))
                elapsed=time.perf_counter()-started
                for left,right in zip(prior,restored):
                    for old,new in zip(left,right):
                        if any(old[k]!=new[k] for k in ('view','ask','cards','token','history')):
                            raise RuntimeError('Replayed decision mismatch')
                rest=list(pool.map(lambda players:play(players,600),seats))
                delays=sorted(d for batch in first+rest for d in batch)
                status=request()
                if status['rooms'] or status['host']['settled']!=size or status['host']['restored']!=size:
                    raise RuntimeError('Missing recovery, settlement or room cleanup')
                return dict(matches=size,decisions=len(delays),recoveredViews=2*size,
                            restartAndReadSeconds=round(elapsed,2),medianMoveMs=round(statistics.median(delays),1),
                            p95MoveMs=round(delays[int(len(delays)*.95)],1),settled=status['host']['settled'])
        finally:
            if proc.poll() is None:
                stop()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--matches',type=int,default=4,choices=range(1,33),metavar='1..32')
    print(json.dumps(run(parser.parse_args().matches)))
