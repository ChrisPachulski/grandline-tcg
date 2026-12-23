"""The gate's own runner (./check): a step that hangs is stopped and named, a dead one is named, and none holds up the
rest. It runs under the system's own bash, which is version 3.2 on a Mac."""
import os
import signal
import subprocess
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHELL = '/bin/bash'


def drill(**extra: str) -> dict[str, str]:
    """The environment of a drill: the limit of a step, how many run at once."""
    return {**os.environ, 'GRANDLINE_CHECK_LIMIT': '3', **extra}


class CheckRunner(unittest.TestCase):
    def test_every_bad_step_is_named_and_none_blocks_the_rest(self) -> None:
        for jobs in ('1', '3'):
            with self.subTest(jobs=jobs):
                run = subprocess.run([SHELL, 'check', 'drill'], cwd=ROOT, env=drill(GRANDLINE_CHECK_JOBS=jobs),
                                     capture_output=True, text=True, timeout=120)
                self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
                named = run.stderr.split('FAILED STEPS (4):')[1].split('\n')
                self.assertEqual([line.strip() for line in named if line.strip()], [
                    'drill: hangs in place [TIMED OUT after 3s]',
                    'drill: hangs in the pool with a child of its own [TIMED OUT after 3s]',
                    'drill: fails [FAILED 1]',
                    'drill: its job is killed [no result]'])
                self.assertIn('drill: passes in the pool [ok', run.stdout)
                self.assertIn('drill output', run.stdout)
                self.assertNotIn('ALL CHECKS PASSED', run.stdout)

    def test_stopping_the_check_stops_what_it_started(self) -> None:
        run = subprocess.Popen([SHELL, 'check', 'drill'], cwd=ROOT, env=drill(GRANDLINE_CHECK_LIMIT='6'),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        assert run.stdout is not None
        seen = ''
        while 'with a child of its own' not in seen:
            line = run.stdout.readline()
            self.assertTrue(line, seen)
            seen += line
        time.sleep(1)
        started = [int(row.split()[0]) for row in self.children() if row.split()[1:] == ['sleep', '600']]
        self.assertTrue(started, 'the step in the pool started nothing')
        run.send_signal(signal.SIGTERM)
        run.stdout.close()
        run.wait(timeout=30)
        for _ in range(40):
            left = [row for row in self.children() if row.split()[0] in map(str, started)]
            if not left:
                break
            time.sleep(0.25)
        self.assertEqual(left, [], 'a step went on after the check was stopped')

    def test_a_killed_job_leaves_nothing_behind(self) -> None:
        def left() -> list[str]:
            """The processes of this drill still running: the check's own and the step's."""
            words = (f'{SHELL} check drill-killed', 'bash -c kill -KILL "$PPID"; sleep 600; :')
            return [row for row in self.children() if row.split(None, 1)[-1] in words]
        run = subprocess.run([SHELL, 'check', 'drill-killed'], cwd=ROOT, env={**os.environ, 'GRANDLINE_CHECK_LIMIT': '30'},
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                             timeout=20)
        self.assertEqual(run.returncode, 1)
        self.assertIn('[no result]', run.stderr)
        for _ in range(48):
            if not left():
                break
            time.sleep(0.25)
        self.assertEqual(left(), [], 'the step or its watcher went on after its job was killed')

    @staticmethod
    def children() -> list[str]:
        """'pid command' of every process."""
        return subprocess.run(['ps', '-axo', 'pid=,args='], capture_output=True, text=True, check=True).stdout.splitlines()


if __name__ == '__main__':
    unittest.main()
