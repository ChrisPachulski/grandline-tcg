"""Offline tests. Run via unittest discovery with a private process umask."""

import fcntl
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import refresh as r
import upstream
from refresh import git, read_chain, refresh, wire


def commits(repo):
    r.new(repo)
    env = {
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "qa@example.invalid",
        "GIT_COMMITTER_EMAIL": "qa@example.invalid",
    }

    def commit(name, parent=None):
        blob = git(repo, "hash-object", "-w", "--stdin", data=name.encode()).strip()
        tree = git(repo, "mktree", data=b"100644 blob " + blob + b"\tfixture\n").strip().decode()
        tip = (
            git(repo, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", name, env_extra=env)
            .strip()
            .decode()
        )
        git(repo, "update-ref", r.REF, tip)
        bundle = repo.parent / (name + ".bundle")
        git(repo, "bundle", "create", bundle, r.REF)
        return bundle, tip

    a = commit("start")
    b = commit("advance", a[1])
    return a, b, commit("side", a[1]), commit("separate"), commit("third", b[1])


def contents(d):
    return {
        p.relative_to(d): (
            p.stat().st_ino,
            p.stat().st_mtime_ns,
            hashlib.sha256(p.read_bytes()).digest() if p.is_file() else None,
        )
        for p in d.rglob("*")
    }


class Rehearse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        scope = patch.object(r, "HERE", Path(workspace.name).resolve(), create=True)
        scope.start()
        cls.addClassCleanup(scope.stop)
        d = tempfile.TemporaryDirectory(dir=r.HERE)
        cls.addClassCleanup(d.cleanup)
        root = Path(d.name)
        cls.a, cls.b, cls.c, cls.d, cls.e = commits(root / "fixture.git")
        small = root / "partial.bundle"
        git(root / "fixture.git", "bundle", "create", small, r.REF, "^" + cls.b[1])
        cls.partial = (small, cls.e[1])

    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory(dir=r.HERE)))
        self.parent = self.dir / "disk" / "backups" / "grandline"
        self.parent.mkdir(parents=True)
        (self.parent / "historical").write_bytes(b"keep")
        self.ledger = self.dir / "receipts"
        self.ledger.mkdir(mode=0o700)
        self.pins = r.anchors(self.parent)
        self.gens = self.parent / wire.ROOT / wire.GEN

    def apply(self: "Rehearse", source: tuple[Path, str], **kwargs: Any) -> str:
        return refresh(*source, self.ledger, self.parent, self.pins, **kwargs)

    def tearDown(self):
        self.assertEqual((self.parent / "historical").read_bytes(), b"keep")

    def test_upstream_fetch_and_rechecks(self):
        upstream.rehearse(commits)

    def test_seed_noop_fast_forwards_and_preserve(self):
        self.assertEqual(self.apply(self.a), "published")
        prior = contents(self.parent)
        self.assertEqual(self.apply(self.a), "unchanged")
        self.assertEqual(prior, contents(self.parent))
        self.assertEqual(self.apply(self.b), "published")
        self.assertEqual(self.apply(self.e), "published")
        self.assertEqual([e["commit"] for e in read_chain(self.ledger)], [self.a[1], self.b[1], self.e[1]])
        first = self.gens / wire.generation(read_chain(self.ledger)[0])
        for p, x in contents(first).items():
            self.assertEqual(x, prior[(first / p).relative_to(self.parent)])
        self.assertEqual(len(list(self.gens.iterdir())), 3)

    def test_refuse_rewind_divergence_missing_parent_partial_and_wrong_pin(self):
        self.apply(self.a)
        self.apply(self.b)
        old = contents(self.parent)
        for source in (self.a, self.c, self.d, self.partial, (self.e[0], self.a[1])):
            with self.subTest(source=source[0].name):
                with self.assertRaises(RuntimeError):
                    self.apply(source)
                self.assertEqual(contents(self.parent), old)

    def test_transfer_cut(self):
        self.apply(self.a)

        def hook(phase, writer):
            if phase == "transfer":
                writer.write(b"short")
                writer.flush()
                raise ConnectionError()

        with self.assertRaises(ConnectionError):
            self.apply(self.b, hook=hook)
        self.assertEqual(len(read_chain(self.ledger)), 1)
        self.assertTrue(any(p.name.startswith(".gl-incoming-") for p in self.gens.iterdir()))
        with self.assertRaises(RuntimeError):
            self.apply(self.b)

    def test_occupied_root(self):
        (self.parent / wire.ROOT).mkdir()
        with self.assertRaises(RuntimeError):
            self.apply(self.a)
        self.assertEqual(os.listdir(self.parent / wire.ROOT), [])

    def test_empty_destination_race(self):
        self.apply(self.a)
        dest = self.gens / ("00000002-" + self.b[1])

        def hook(phase, _):
            if phase == "prepublish":
                dest.mkdir()

        with self.assertRaises(RuntimeError):
            self.apply(self.b, hook=hook)
        self.assertEqual(os.listdir(dest), [])
        self.assertEqual(len(read_chain(self.ledger)), 1)

    def test_ancestor_replaced_during_publish(self):
        self.apply(self.a)
        alt = self.dir / "saved"

        def hook(phase, _):
            if phase == "prepublish":
                self.parent.parent.rename(alt)
                self.parent.mkdir(parents=True)

        try:
            with self.assertRaises(RuntimeError):
                self.apply(self.b, hook=hook)
            self.assertEqual(os.listdir(self.parent), [])
            self.assertEqual(len(read_chain(self.ledger)), 1)
        finally:
            if alt.exists():
                self.parent.rmdir()
                self.parent.parent.rmdir()
                alt.rename(self.parent.parent)

    def test_wrong_source_on_recheck(self):
        n = 0

        def confirm():
            nonlocal n
            n += 1
            if n > 1:
                raise RuntimeError("upstream moved")

        with self.assertRaisesRegex(RuntimeError, "upstream moved"):
            self.apply(self.a, confirm=confirm)
        self.assertFalse(self.gens.exists())

    def test_symlinked_root(self):
        (self.parent / wire.ROOT).symlink_to(self.ledger)
        with self.assertRaises(RuntimeError):
            self.apply(self.a)
        self.assertEqual(os.listdir(self.ledger), [])

    def test_postpublication_interruption(self):
        def hook(phase, _):
            if phase == "after":
                raise ConnectionError()

        with self.assertRaises(ConnectionError):
            self.apply(self.a, hook=hook)
        self.assertTrue(self.gens.is_dir())
        self.assertEqual(read_chain(self.ledger), [])
        with self.assertRaises(RuntimeError):
            self.apply(self.a)

    def test_corrupt_old_generation(self):
        self.apply(self.a)
        first = self.gens / wire.generation(read_chain(self.ledger)[0])
        (first / "source.bundle").write_bytes(b"bad")
        with self.assertRaises(RuntimeError):
            self.apply(self.a)
        with self.assertRaises(RuntimeError):
            self.apply(self.b)

    def test_failed_readback_does_not_promote(self):
        with patch.object(r, "proof_copy", side_effect=RuntimeError("rejected read-back")):
            with self.assertRaisesRegex(RuntimeError, "rejected read-back"):
                self.apply(self.a)
        self.assertFalse(self.gens.exists())
        self.assertEqual(read_chain(self.ledger), [])

    def test_payload_changes_after_proof(self):
        def alter(phase, _):
            if phase == "prepublish":
                (staged,) = self.parent.glob(".gl-incoming-*")
                (next((staged / wire.GEN).iterdir()) / "source.bundle").write_bytes(b"corrupt")

        with self.assertRaises(RuntimeError):
            self.apply(self.a, hook=alter)
        self.assertFalse(self.gens.exists())
        self.assertEqual(read_chain(self.ledger), [])

    def test_unsafe_manifest_paths(self):
        m, _ = r.package(self.a[0], self.dir, self.a[1], None)
        assert m is not None, "a first package always has a manifest"
        for name in ("../escape", "repo.git/hooks/update", "repo.git/objects/info/alternates"):
            bad = dict(m, files={**m["files"], name: wire.item(b"X")})
            with self.assertRaisesRegex(RuntimeError, "allowlist"):
                wire.validate(bad, None)
        bad = dict(m, files={**m["files"], "repo.git/config": wire.item(b'[remote "origin"]')})
        with self.assertRaisesRegex(RuntimeError, "metadata"):
            wire.validate(bad, None)

    def test_occupied_rename_primitive(self):
        fd = os.open(self.parent, wire.DIR)
        try:
            (self.parent / "new").mkdir()
            (self.parent / "existing").mkdir()
            identity = contents(self.parent)
            with self.assertRaises(FileExistsError):
                wire.exclusive_rename(fd, "new", "existing")
            self.assertEqual(identity, contents(self.parent))
        finally:
            os.close(fd)

    def test_destination_lock(self):
        fd = os.open(self.parent, wire.DIR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(RuntimeError):
                self.apply(self.a)
            self.assertFalse(self.gens.exists())
        finally:
            os.close(fd)
