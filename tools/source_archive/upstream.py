"""Source acquisition rehearsal. Only local Git file transport is enabled."""

import tempfile
from pathlib import Path

import refresh as r
from receiver import check


def acquire(origin, approved, space):
    """Simulate advertised main, unchanged pin checks and a fresh fetch without writing a remote."""
    check(
        isinstance(origin, Path)
        and origin.resolve() == origin
        and r.HERE is not None
        and origin.is_relative_to(r.HERE),
        "local rehearsal origin required",
    )

    def confirm():
        out = r.git(space, "ls-remote", "--exit-code", "--heads", str(origin), r.REF)
        check(out == f"{approved}\t{r.REF}\n".encode(), "missing or changed canonical main")

    confirm()
    source = space / "clean.git"
    r.new(source)
    r.git(
        source,
        "-c",
        "fetch.fsckObjects=true",
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-auto-maintenance",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        str(origin),
        r.REF + ":" + r.REF,
    )
    proof = r.prove(source, approved)
    check(not (source / "FETCH_HEAD").exists(), "unexpected reference")
    confirm()
    bundle = space / "generated.bundle"
    r.git(source, "bundle", "create", bundle, r.REF)
    check(r.restore(bundle, space / "isolated.git", approved) == proof, "source differs from fresh restore")
    return bundle, confirm


def rehearse(commits):
    with tempfile.TemporaryDirectory(dir=r.HERE) as d:
        root = Path(d)
        parent = root / "target"
        ledger = root / "ledger"
        origin = root / "fixture.git"
        parent.mkdir()
        ledger.mkdir(mode=0o700)
        pins = r.anchors(parent)
        a, b, side, _other, third = commits(origin)

        def point(tip):
            r.git(origin, "update-ref", r.REF, tip)

        def sync(tip, hook=lambda *_: None):
            with tempfile.TemporaryDirectory(dir=root) as scratch:
                bundle, confirm = acquire(origin, tip, Path(scratch))
                return r.refresh(bundle, tip, ledger, parent, pins, confirm, hook)

        def refuse(fn):
            try:
                fn()
            except RuntimeError:
                return
            raise RuntimeError("unexpected acceptance")

        point(a[1])
        check(sync(a[1]) == "published", "initial")
        check(sync(a[1]) == "unchanged", "noop")
        point(b[1])
        refuse(lambda: sync(a[1]))
        check(sync(b[1]) == "published", "advance")
        point(side[1])
        refuse(lambda: sync(side[1]))
        point(third[1])

        def move(phase, _):
            if phase == "prepublish":
                point(side[1])

        refuse(lambda: sync(third[1], move))
        check([m["commit"] for m in r.read_chain(ledger)] == [a[1], b[1]], "invalid ledger")
