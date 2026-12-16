"""Offline sender and proof for the Grandline main-only archive."""

import contextlib
import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import receiver as wire
from receiver import check, digest, encode, frame, generation, item, layout, send, spec, validate

CODE = Path(__file__).resolve().parent
# Assigned to a private temporary directory by the rehearsal fixture.
HERE: Path | None = None
REF = "refs/heads/main"
GIT = "git"


def git(repo, *cmd, data=None, env_extra=None):
    env = {
        "HOME": str(HERE),
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
    }
    if env_extra:
        env.update(env_extra)
    p = subprocess.run(
        [GIT, "-C", repo, "-c", "pack.threads=1", "-c", "gc.auto=0", *cmd],
        input=data,
        capture_output=True,
        env=env,
        timeout=180,
    )
    check(p.returncode == 0, "git rejected " + cmd[0])
    return p.stdout


def new(repo):
    repo.mkdir()
    git(repo, "init", "-q", "--bare", "--template=", "--initial-branch=main", "--object-format=sha1")


def prove(repo, tip):
    check(
        git(repo, "show-ref").decode() == f"{tip} {REF}\n"
        and git(repo, "symbolic-ref", "HEAD").strip() == REF.encode(),
        "sole main",
    )
    check(
        git(repo, "rev-parse", "--is-bare-repository", "--is-shallow-repository") == b"true\nfalse\n",
        "bare completeness",
    )
    check(
        not git(repo, "remote")
        and not (repo / "objects/info/alternates").exists()
        and not (repo / "objects/info/http-alternates").exists(),
        "remote or alternates",
    )
    check(
        not any(
            p.is_symlink() or p.name.endswith(".promisor") or (p.is_file() and p.stat().st_nlink != 1)
            for p in repo.rglob("*")
        ),
        "links or promisor",
    )
    check(not git(repo, "fsck", "--full", "--strict", "--no-reflogs"), "unexpected unreachable objects")
    history = b"".join(sorted(git(repo, "rev-list", "--parents", "HEAD").splitlines(True)))
    objects = b"".join(sorted(x.split()[0] + b"\n" for x in git(repo, "rev-list", "--objects", "HEAD").splitlines()))
    entries = git(repo, "ls-tree", "-r", "HEAD")
    return {
        "tree": git(repo, "rev-parse", "HEAD^{tree}").strip().decode(),
        "history": digest(history),
        "objects": digest(objects),
        "entries": digest(entries),
        "counts": [len(x.splitlines()) for x in (history, objects, entries)],
    }


def restore(bundle, repo, tip):
    new(repo)
    check(git(repo, "bundle", "list-heads", bundle).decode() == f"{tip} {REF}\n", "wrong bundle tip")
    git(repo, "bundle", "verify", bundle)
    git(
        repo,
        "-c",
        "fetch.fsckObjects=true",
        "-c",
        "fetch.unpackLimit=1",
        "fetch",
        "--quiet",
        "--no-write-fetch-head",
        "--no-tags",
        "--no-auto-maintenance",
        "--no-recurse-submodules",
        bundle,
        REF + ":" + REF,
    )
    return prove(repo, tip)


def put(path, b):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(b)
        f.flush()
        os.fsync(f.fileno())


def anchors(parent):
    with contextlib.ExitStack() as stack:
        return [wire.info(wire.keep(stack, os.open(q, wire.DIR))) for q in list(reversed(parent.parents)) + [parent]]


def read_chain(ledger):
    chain = []
    for p in sorted(ledger.iterdir()):
        check(p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1, "invalid local receipt")
        entry = json.loads(p.read_bytes())
        validate(entry, chain[-1] if chain else None)
        check(p.name == generation(entry) + ".json" and p.read_bytes() == encode(entry), "wrong receipt")
        chain.append(entry)
    return chain


def package(
    bundle: Path, work: Path, tip: str, old: dict[str, Any] | None
) -> tuple[dict[str, Any], Path] | tuple[None, None]:
    check(bundle.stat().st_size <= wire.MAX, "size limit")
    source = work / "source.git"
    proof = restore(bundle, source, tip)
    if old:
        git(source, "cat-file", "-e", old["commit"] + "^{commit}")
        git(source, "merge-base", "--is-ancestor", old["commit"], tip)
        if old["commit"] == tip:
            check(all(old[k] == v for k, v in proof.items()), "same commit changed object history")
            return None, None
    packs = list((source / "objects/pack").glob("*.pack"))
    check(len(packs) == 1, "expected one self-contained pack")
    m: dict[str, Any] = dict(
        number=1 if not old else old["number"] + 1,
        commit=tip,
        previous=old["commit"] if old else None,
        previousManifest=digest(encode(old)) if old else None,
        pack=packs[0].stem[5:],
        **proof,
    )
    payload = work / "send"
    paths = layout(m)
    for rel, b in zip(
        paths,
        [
            bundle.read_bytes(),
            wire.HEAD,
            wire.CONFIG,
            (tip + "\n").encode(),
            packs[0].read_bytes(),
            packs[0].with_suffix(".idx").read_bytes(),
        ],
        strict=True,
    ):
        put(payload / rel, b)
    m["files"] = {rel: item((payload / rel).read_bytes()) for rel in paths}
    validate(m, old)
    put(payload / "manifest.json", encode(m))
    check(prove(payload / "repo.git", tip) == proof, "seed bare repository differs")
    return m, payload


def proof_copy(out, m, reader):
    for rel, (length, hashval) in sorted(spec(m).items()):
        buf = reader.read(length)
        check(len(buf) == length and digest(buf) == hashval, "read-back mismatch")
        put(out / rel, buf)
    check((out / "manifest.json").read_bytes() == encode(m), "manifest")
    check((out / "repo.git/config").read_bytes() == wire.CONFIG, "config")
    bare = prove(out / "repo.git", m["commit"])
    with tempfile.TemporaryDirectory(dir=HERE) as isolated:
        standalone = restore(out / "source.bundle", Path(isolated) / "fresh.git", m["commit"])
    check(standalone == bare and all(m[k] == v for k, v in bare.items()), "proof failed")


def exchange(p, ledger, m, payload, chain, work, confirm, hook):
    reader, writer = p.stdout, p.stdin
    send(writer, len(chain))
    for e in chain:
        send(writer, e)
    send(writer, m)
    if m is None:
        check(frame(reader) == "unchanged", "expected unchanged")
        proof_copy(work / "unchanged", chain[-1], reader)
        confirm()
        send(writer, "verified")
        check(frame(reader) == "confirmed" and p.wait(timeout=10) == 0, "receiver failed")
        return "unchanged"
    check(frame(reader) == "ready", "ready")
    confirm()
    send(writer, "stage")
    for rel, expected in sorted(spec(m).items()):
        data = (payload / rel).read_bytes()
        check(item(data) == expected, "send digest")
        if rel == "source.bundle":
            hook("transfer", writer)
        writer.write(data)
    send(writer, "end")
    check(frame(reader) == "staged", "stage")
    proof_copy(work / "staged", m, reader)
    hook("prepublish", None)
    confirm()
    check(read_chain(ledger) == chain, "ledger changed")
    send(writer, ["promote", digest(encode(m))])
    check(frame(reader) == "published", "publication")
    proof_copy(work / "published", m, reader)
    send(writer, "verified")
    check(frame(reader) == "confirmed" and p.wait(timeout=10) == 0, "receiver failed")
    hook("after", None)
    confirm()
    check(read_chain(ledger) == chain, "stale ledger")
    tmp = work / "receipt"
    put(tmp, encode(m))
    with contextlib.ExitStack() as stack:
        fd = wire.keep(stack, os.open(ledger, wire.DIR))
        source = wire.keep(stack, os.open(work, wire.DIR))
        # Both paths belong to the private local workspace. No replacement.
        wire.exclusive_rename(source, "receipt", generation(m) + ".json", fd)
        os.fsync(fd)
    return "published"


def local_receiver(parent, pins):
    # Only a child process in the local rehearsal workspace. No network mode.
    check(
        parent.is_relative_to(HERE) and parent == parent.resolve() and parent != HERE,
        "outside local rehearsal",
    )
    code = (
        "import sys,os;sys.path.insert(0,sys.argv[1]);import receiver as r;os.umask(0o077);r.serve(sys.stdin.buffer,sys.stdout.buffer,sys.argv[2:],"
        + repr(pins)
        + ",lambda:None)"
    )
    return subprocess.Popen(
        [sys.executable, "-IBS", "-c", code, str(CODE), *parent.parts[1:]],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=HERE,
    )


def refresh(bundle, tip, ledger, parent, pins, confirm=lambda: None, hook=lambda *args: None):
    check(
        os.geteuid() != 0 and HERE.stat().st_uid == os.geteuid() and stat.S_IMODE(HERE.stat().st_mode) == 0o700,
        "workspace owner",
    )
    check(ledger.is_relative_to(HERE) and ledger.resolve() == ledger and ledger != HERE, "outside ledger")
    check(
        stat.S_IMODE(ledger.stat().st_mode) == 0o700 and ledger.stat().st_uid == os.geteuid(),
        "private ledger",
    )
    with contextlib.ExitStack() as stack:
        fd = wire.keep(stack, os.open(ledger, wire.DIR))
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=HERE) as scratch:
            work = Path(scratch)
            chain = read_chain(ledger)
            m, payload = package(bundle, work, tip, chain[-1] if chain else None)
            p = local_receiver(parent, pins)
            try:
                return exchange(p, ledger, m, payload, chain, work, confirm, hook)
            except BaseException:
                p.stdin.close()
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    p.terminate()
                    p.wait(timeout=4)
                raise
            finally:
                p.stdin.close()
                p.stdout.close()
                p.stderr.close()
