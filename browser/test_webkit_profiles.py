"""Exercise offline recovery exclusively with miniature synthetic app homes."""

import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tools import webkit_profiles as wp


def records(name, xp):
    return {
        "captain.v1": {
            "name": name,
            "xp": xp,
            "packs": 2,
            "started": True,
            "owned": {"fixture": 3},
            "awards": {"game": xp},
            "claimed": {"First voyage": True},
        },
        "decks.v1": [{"name": name, "deck": {"leader": "fixture", "cards": [["fixture", 2]]}}],
        "current": None,
        "voyage.v1": {"deck": 1, "draft": 0, "receipts": {"game": {"won": True}}},
        "matches": [{"token": "game", "result": {"winner": 1}, "settings": {"mode": "extra_ranked"}}],
        "draft.OP-01": {"edition": "OP-01", "seed": 1, "results": {}, "picks": [1, 0], "chosen": []},
        "favorites": ["fixture"],
        "mix": {"enabled": False},
        "preferences": {"still": True},
    }


class OriginTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base / "input"
        self.out = self.base / "prepared"
        self.web = self.root / "Library/WebKit/dev.grandline.qa.fixture/WebsiteData/Default"
        self.first = self.origin(51001, records("One", 100))
        self.second = self.origin(51002, records("Two", 100))
        self.primary = self.origin(48787, records("Preferred", 150))
        self.extra = self.root / "other.dat"
        self.extra.write_bytes(b"opaque auxiliary data")
        self.before = wp.inventory(self.root)
        self.digest = wp.fingerprint(self.before)

    def origin(self, port, entries):
        folder = self.web / str(port) / str(port)
        storage = folder / "LocalStorage"
        storage.mkdir(parents=True)
        (folder / "origin").write_bytes((wp.PREFIX + port.to_bytes(2, "little")) * 2)
        with closing(sqlite3.connect(storage / wp.DATABASE)) as db:
            db.execute(wp.SCHEMA)
            for key, value in entries.items():
                db.execute(
                    "INSERT INTO ItemTable VALUES(?,?)", ("grandline." + key, json.dumps(value).encode("utf-16le"))
                )
            db.commit()
        return storage

    def stage(self, port=51001, replace=True):
        return wp.stage(self.root, self.out, port, wp.fingerprint(wp.inventory(self.root)), replace)

    def test_explicit_choice_no_merge_and_reversible(self):
        with self.assertRaisesRegex(ValueError, "Divergent"):
            self.stage(replace=False)
        self.assertFalse(self.out.exists())
        r = self.stage(51002)
        self.assertTrue(r["replaced"])
        self.assertEqual(wp.inventory(self.root), self.before)
        self.assertEqual(wp.inventory(self.out / "recovery"), self.before)
        staged = self.out / "staged"
        self.assertEqual(wp.records(staged / self.primary.relative_to(self.root)), wp.records(self.second))
        for old in (self.first, self.second):
            self.assertEqual(wp.records(staged / old.relative_to(self.root)), wp.records(old))
        (staged / "other.dat").write_bytes(b"new play")
        restored = self.base / "restored"
        wp.rollback(self.out, restored, self.digest)
        self.assertEqual(wp.inventory(restored), self.before)
        self.assertEqual((staged / "other.dat").read_bytes(), b"new play")
        with self.assertRaises(ValueError):
            wp.rollback(self.out, restored, self.digest)
        with self.assertRaises(ValueError):
            self.stage()

    def test_same_profile_and_empty_target(self):
        shutil.copyfile(self.primary / wp.DATABASE, self.first / wp.DATABASE)
        self.assertFalse(self.stage(replace=False)["replaced"])
        self.out = self.base / "empty"
        with closing(sqlite3.connect(self.primary / wp.DATABASE)) as db:
            db.execute("DELETE FROM ItemTable")
            db.commit()
        self.assertFalse(self.stage(replace=False)["replaced"])

    def test_snapshot_changed_and_recovery_tamper(self):
        self.extra.write_bytes(b"later")
        with self.assertRaisesRegex(ValueError, "Snapshot changed"):
            wp.stage(self.root, self.out, 51001, self.digest, True)
        r = self.stage()
        (self.out / "recovery/other.dat").write_bytes(b"tamper")
        with self.assertRaisesRegex(ValueError, "Recovery copy"):
            wp.rollback(self.out, self.base / "bad", r["snapshot"])
        self.assertFalse((self.base / "bad").exists())

    def test_missing_and_ambiguous_origins(self):
        with self.assertRaises(ValueError):
            self.stage(53000)
        (self.second.parent / "origin").write_bytes((self.first.parent / "origin").read_bytes())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.stage()
        (self.second.parent / "origin").write_bytes(b"unknown")
        with self.assertRaisesRegex(ValueError, "metadata"):
            self.stage()
        shutil.rmtree(self.second.parent)
        shutil.rmtree(self.primary.parent)
        with self.assertRaisesRegex(ValueError, "preferred"):
            self.stage()

    def test_block_malformed_and_nonportable_records(self):
        for key, value in [
            ("captain.v1", '{"truncated"'),
            ("decks.v1", "[{}]"),
            ("matches", "{}"),
            ("current", '{"token":"unfinished"}'),
            ("voyage.v1", '{"deck":-1}'),
            ("draft.OP-01", '{"picks":[]}'),
            ("private.link.v1", "opaque"),
            ("friends.device.v1", "opaque"),
            ("pending.example", "{}"),
            ("captain.v1.unreadable.1", "bad"),
            ("preferences", '{"a":1,"a":2}'),
        ]:
            with self.subTest(key=key):
                shutil.copyfile(self.second / wp.DATABASE, self.first / wp.DATABASE)
                with closing(sqlite3.connect(self.first / wp.DATABASE)) as db:
                    db.execute(
                        "INSERT OR REPLACE INTO ItemTable VALUES (?,?)", ("grandline." + key, value.encode("utf-16le"))
                    )
                    db.commit()
                prior = wp.inventory(self.root)
                with self.assertRaisesRegex(ValueError, "blocked"):
                    self.stage()
                self.assertEqual(wp.inventory(self.root), prior)
                self.assertFalse(self.out.exists())

    def test_block_broken_destination_even_with_consent(self):
        (self.primary / wp.DATABASE).write_bytes(b"not a database")
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.stage()

    def test_unresolved_shared_match(self):
        save = self.root / "Library/Application Support/dev.grandline.client/solo.json"
        save.parent.mkdir(parents=True)
        save.write_text('{"schema":1,"token":"pending"}')
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            self.stage()
        save.write_text('{"schema":1,"token":"game"}')
        self.stage()
        self.assertEqual(save.read_bytes(), (self.out / "staged" / save.relative_to(self.root)).read_bytes())

    def test_wal_frames_on_copy_and_torn_tail(self):
        with closing(sqlite3.connect(self.first / wp.DATABASE)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("DELETE FROM ItemTable WHERE key='grandline.mix'")
            db.commit()
            frozen = self.base / "frozen"
            shutil.copytree(self.first, frozen)
        before = wp.inventory(frozen)
        self.assertNotIn("grandline.mix", dict(wp.records(frozen)))
        self.assertEqual(wp.inventory(frozen), before)
        wal = frozen / (wp.DATABASE + "-wal")
        wal.write_bytes(wal.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "log"):
            wp.records(frozen)

    def test_no_partial_success_or_nested_output(self):
        with self.assertRaises(ValueError):
            wp.stage(self.root, self.root / "nested", 51001, self.digest, True)
        with patch.object(wp.shutil, "copytree", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.stage()
        self.assertFalse((self.out / "manifest.json").exists())
        self.assertEqual(wp.inventory(self.root), self.before)

    def test_no_symlinks(self):
        (self.root / "alias").symlink_to(self.extra)
        with self.assertRaisesRegex(ValueError, "symbolic"):
            self.stage()
