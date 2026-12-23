"""Terminal regressions through the actual client and engine."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import gui, play
else:
    import gui
    import play


def session(commands, *args, seed=7):
    return subprocess.run([sys.executable, str(Path(__file__).with_name("play.py")), str(seed), *args],
                          input=commands, capture_output=True, text=True, timeout=90)


class TerminalTests(unittest.TestCase):
    def test_a_closed_engine_is_told_plainly(self) -> None:
        """A request that meets the closed pipes of an app that is quitting gets a sentence, not Python's own words; and a
        save being replayed at that moment is not called damaged."""
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as log:
            save = Path(folder) / "solo.json"
            with play.open_server(log) as proc:
                table = gui.Table(proc, save)
                state = table.update({"op": "state"})
                table.update({"op": "new", "token": state["token"], "decision": state["ask"]["decision"], "seed": 5})
                kept, later = save.read_bytes(), gui.Table(proc, save)
            log.close()
            for ask in (lambda: play.call(proc, iter([1]), "hello"), lambda: later.update({"op": "state"}),
                        lambda: play.open_server(log)):
                with self.assertRaises(ValueError) as told:
                    ask()
                self.assertEqual(str(told.exception), "Grandline is closing. Open it again to go on.")
            self.assertEqual([p.read_bytes() for p in Path(folder).iterdir()], [kept])

    def test_lookup_by_table_id_and_recover_from_bad_input(self):
        run = session("t #194\nt 194\nt #999\n²\n" + "9" * 5000 + "\n0\nv\nq\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertRegex(run.stdout, r"Hand: #194 Sanji .*4000")
        self.assertGreaterEqual(run.stdout.count("ST01-004"), 2)
        self.assertIn("no such card", run.stdout)
        self.assertEqual(run.stderr, "")
        self.assertIn("Play #192 Nami", run.stdout)
        self.assertEqual(run.stdout.count("Hand: #194 Sanji"), 3)

    def test_other_starter_can_finish_against_ai(self):
        run = session("0\n" * 400, "--deck", "ST-02", "--first", "ai", "--level", "fast")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("you play ST-02", run.stdout)
        self.assertIn("Turn 1 · AI's turn", run.stdout)
        self.assertEqual(run.stdout.count("Game over"), 1)

    def test_trigger_without_purpose_and_blind_pick(self):
        cards = {"ST01-014": {"name": "Guard", "trigger": "Gain power"}}
        ask = {"kind": "trigger", "purpose": None, "text": "Gain power",
               "source": {"id": 107, "number": "ST01-014"}}
        text = play.decision_text(ask, cards)
        self.assertIn("#107 Guard", text)
        self.assertIn("Gain power", text)
        blind = {"options": [{"id": 108, "number": None}]}
        text = play.choice_text({"do": "pick_cards", "cards": [108]}, {}, cards, blind)
        self.assertIn("#108", text)
        self.assertNotIn("Guard", text)

    def test_pass_never_answers_mulligan_and_trash_does_not_advance(self):
        run = session("p\n0\ntrash\np\nq\n", "--level", "fast")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Cannot pass", run.stdout)
        self.assertIn("Your trash", run.stdout)
        self.assertIn("Turn 2 · AI's turn", run.stdout)

    def test_roll_starts_before_deal(self):
        run = session("0\nq\n", "--first", "roll", "--level", "fast", seed=1)
        self.assertIn("Go second", run.stdout)
        self.assertNotIn("seat 0", run.stdout)
        self.assertNotIn("Hand: #", run.stdout.split("choose>")[0])
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Your decision: mulligan", run.stdout)
