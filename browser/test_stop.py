"""One stop signal always stops a serving host, cleanly and within a second or two, whatever its threads are doing."""

###############
# Imports and constants
###############

import concurrent.futures
import http.client
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, cast

BROWSER=Path(__file__).resolve().parent
ROUNDS=8  # hosts stopped under load per run; the long load test lives outside the suite


###############
# The signal handler and the serving loop, in this process
###############

def test_the_handler_only_records_and_the_loop_stops_cleanly() -> None:
    """The installed handler raises nothing; the next pass of the loop leaves serve_forever and the store is closed."""
    sys.path.insert(0,str(BROWSER))
    import host
    closed: list[bool] = []
    store=type('Store',(),dict(failed=True,close=lambda self:closed.append(True)))()
    server=host.PrivateServer(('127.0.0.1',0),BaseHTTPRequestHandler)
    server.table=cast(Any,type('Table',(),dict(host=store))())
    server.backup_interval=0
    saved={s:signal.getsignal(s) for s in (signal.SIGINT,signal.SIGTERM)}
    try:
        host.stop_on_signal(server)
        for s in (signal.SIGINT,signal.SIGTERM):
            handler=signal.getsignal(s)
            assert callable(handler) and handler(s,None) is None, 'the handler records the stop and raises nothing'
        assert server.stopping
        done=threading.Event()
        threading.Timer(5,lambda:done.is_set() or server.shutdown()).start()
        started=time.monotonic()
        host.serve_until_stopped(server,store)
        done.set()
        assert closed==[True], 'the store is closed once'
        assert time.monotonic()-started<1, 'the next pass of the loop ends it'
    finally:
        for s,handler in saved.items():
            signal.signal(s,handler)
        server.server_close()


###############
# A host process told once to stop while requests are in flight
###############

def busy(url: str, until: threading.Event) -> int:
    """Ask the host for pages until told to stop or until it no longer answers; how many it answered."""
    answered=0
    while not until.is_set():
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+'/',timeout=5) as reply:
                reply.read()
                answered+=1
        except urllib.error.HTTPError as error:
            error.close()
            return answered
        except (OSError,urllib.error.URLError,http.client.HTTPException):
            return answered
    return answered


def test_one_sigterm_stops_a_busy_host() -> None:
    """Several times over: a host serving many requests at once gets one SIGTERM and exits 0 within a few seconds."""
    for at in range(ROUNDS):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            proc=subprocess.Popen([sys.executable,'-Bu',str(BROWSER/'host.py'),'run','--state',str(home/'state'),'--port','0'],
                                  env=dict(os.environ,HOME=str(home)),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            line=proc.stdout.readline() if proc.stdout else ''
            assert line, 'the host started'
            url=line.split()[-1].rstrip('/')
            until=threading.Event()
            with concurrent.futures.ThreadPoolExecutor(12) as pool:
                jobs=[pool.submit(busy,url,until) for _ in range(12)]
                time.sleep(.3+at*.05)
                proc.send_signal(signal.SIGTERM)
                try:
                    code=proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise AssertionError(f'round {at+1}: the host ignored its SIGTERM') from None
                finally:
                    until.set()
                    if proc.stdout:
                        proc.stdout.close()
                answered=sum(j.result() for j in jobs)
            assert code==0, f'round {at+1}: exit {code}'
            assert answered>0, 'requests were in flight'


def test_one_ctrl_c_stops_a_busy_table_server() -> None:
    """The plain table server (gui.py) leaves on one Ctrl+C while requests are in flight."""
    for at in range(3):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            proc=subprocess.Popen([sys.executable,'-Bu',str(BROWSER/'gui.py'),'--port','0'],env=dict(os.environ,HOME=str(home)),
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            line=proc.stdout.readline() if proc.stdout else ''
            assert line, 'the table server started'
            url=line.split()[1].rstrip('/')
            until=threading.Event()
            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                jobs=[pool.submit(busy,url,until) for _ in range(8)]
                time.sleep(.3)
                proc.send_signal(signal.SIGINT)
                try:
                    code=proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise AssertionError(f'round {at+1}: the table server ignored its Ctrl+C') from None
                finally:
                    until.set()
                    if proc.stdout:
                        proc.stdout.close()
                assert sum(j.result() for j in jobs)>0, 'requests were in flight'
            assert code==0, f'round {at+1}: exit {code}'


def test_one_sigterm_stops_the_supervisor_and_its_host() -> None:
    """The foreground supervisor passes one SIGTERM to its host and both are gone within a few seconds."""
    import socket
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0))
        port=probe.getsockname()[1]
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc=subprocess.Popen([sys.executable,'-Bu',str(BROWSER/'host.py'),'supervise','--state',str(home/'state'),'--port',str(port)],
                              env=dict(os.environ,HOME=str(home)),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        line=proc.stdout.readline() if proc.stdout else ''
        assert line, 'the supervised host started'
        proc.send_signal(signal.SIGTERM)
        try:
            code=proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise AssertionError('the supervisor ignored its SIGTERM') from None
        finally:
            if proc.stdout:
                proc.stdout.close()
        assert code==0, f'exit {code}'
        left=subprocess.run(['pgrep','-f',f'--state {home/"state"}'],capture_output=True,text=True).stdout.split()
        assert not left, f'a host was left running: {left}'


# A supervisor started on a host that ignores SIGTERM, as one stuck in a C call or an old build would: argv[1] is the
# folder host.py is imported from, and the host prints its pid once its SIGTERM is ignored.
DEAF='''import argparse,sys
sys.path.insert(0,sys.argv[1])
import host
host.host_command=lambda args:[sys.executable,'-c','import os,signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);print(os.getpid(),flush=True);time.sleep(120)']
host.supervise(argparse.Namespace(port=1))
'''


def deaf_host_stop(folder: Path, browser: Path, wait: float) -> tuple[float | None, int]:
    """Seconds a supervisor took to return after one SIGTERM while its host ignores it (None past wait), and the host pid."""
    (folder/'deaf.py').write_text(DEAF)
    proc=subprocess.Popen([sys.executable,'-B',str(folder/'deaf.py'),str(browser)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    try:
        pid=int(proc.stdout.readline()) if proc.stdout else 0
        asked=time.monotonic()
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=wait)
            return time.monotonic()-asked,pid
        except subprocess.TimeoutExpired:
            return None,pid
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if proc.stdout:
            proc.stdout.close()


def gone(pid: int) -> bool:
    """True once no process has this pid."""
    try:
        os.kill(pid,0)
    except ProcessLookupError:
        return True
    return False


def test_a_host_that_ignores_its_stop_is_killed_after_eight_seconds() -> None:
    """One SIGTERM: the supervisor kills a host still running 8 s later and returns, the host gone with it."""
    with tempfile.TemporaryDirectory() as folder:
        took,pid=deaf_host_stop(Path(folder),BROWSER,15)
        try:
            assert took is not None, 'the supervisor waited on its host past 15 s'
            assert 7.5<=took<=10, f'returned after {took:.1f} s, expected about 8'
            assert gone(pid), f'host {pid} was left running'
        finally:
            if not gone(pid):
                os.kill(pid,signal.SIGKILL)


CASES: tuple[Any, ...] = (test_the_handler_only_records_and_the_loop_stops_cleanly,test_one_sigterm_stops_a_busy_host,
                          test_one_ctrl_c_stops_a_busy_table_server,test_one_sigterm_stops_the_supervisor_and_its_host,
                          test_a_host_that_ignores_its_stop_is_killed_after_eight_seconds)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase,CASES))
