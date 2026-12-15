"""Fixed tree receiver. Pure filesystem and streams. No Git or networking."""

import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import sys

DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def check(v, msg):
    if not v:
        raise RuntimeError(msg)


def mountid(fd):
    if sys.platform == "darwin":
        return os.fstat(fd).st_dev
    with open("/proc/self/fdinfo/" + str(fd)) as h:
        return int(next(x.split()[1] for x in h if x.startswith("mnt_id:")))


def info(fd):
    s = os.fstat(fd)
    if sys.platform == "linux":
        check(not any("acl" in k.lower() for k in os.listxattr(fd)), "ACL mismatch")
    return (s.st_dev, s.st_ino, stat.S_IMODE(s.st_mode), s.st_uid, s.st_gid, mountid(fd))


def safe_name(n):
    check(n not in ("", ".", "..") and "/" not in n and "\x00" not in n, "unsafe component")
    return n


def exists(fd, n):
    try:
        os.stat(safe_name(n), dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def absent(fd, n):
    check(not exists(fd, n), "name already occupied")


def keep(stack, fd):
    stack.callback(os.close, fd)
    return fd


def walk(stack, path, anchors):
    check(len(anchors) == len(path) + 1, "incomplete anchors")
    fd = keep(stack, os.open("/", DIR))
    check(info(fd) == anchors[0], "root changed")
    for n, pin in zip(path, anchors[1:], strict=True):
        fd = keep(stack, os.open(safe_name(n), DIR, dir_fd=fd))
        check(info(fd) == pin, "parent identity changed")
    return fd


def exclusive_rename(parent, old, new, destination=None):
    safe_name(old)
    safe_name(new)
    lib = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        fn, flags = lib.renameatx_np, 4
    elif sys.platform == "linux":
        fn, flags = lib.renameat2, 1
    else:
        raise RuntimeError("no safe rename")
    fn.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    fn.restype = ctypes.c_int
    if fn(parent, os.fsencode(old), parent if destination is None else destination, os.fsencode(new), flags) != 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))


def check_identity(fd, parent, mode, original=None):
    got = info(fd)
    p = info(parent)
    check(
        got[0] == p[0] and got[5] == p[5] and got[2:5] == (mode, os.geteuid(), os.getegid()),
        "mode, owner or mount changed",
    )
    check(original is None or got == original, "inode changed")
    return got


def make_dir(stack, parent, n):
    absent(parent, n)
    os.mkdir(n, 0o700, dir_fd=parent)
    d = keep(stack, os.open(n, DIR, dir_fd=parent))
    stamp = check_identity(d, parent, 0o700)
    check(os.listdir(d) == [], "new folder not empty")
    os.fsync(parent)
    return d, stamp


ROOT = "game-source-v1"
GEN = "generations"
MAX = 256 * 1024 * 1024
CONFIG = b"[core]\n\trepositoryformatversion = 0\n\tbare = true\n"
HEAD = b"ref: refs/heads/main\n"


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def item(b):
    return [len(b), digest(b)]


def valid(hexstr, n):
    return isinstance(hexstr, str) and re.fullmatch("[0-9a-f]{" + str(n) + "}", hexstr)


def generation(m):
    check(valid(m["commit"], 40) and type(m["number"]) is int and 1 <= m["number"] <= 99999999, "generation")
    return "%08d-%s" % (m["number"], m["commit"])


def layout(m):
    pack = m["pack"]
    check(valid(pack, 40), "pack name")
    base = "repo.git/objects/pack/pack-" + pack
    return [
        "source.bundle",
        "repo.git/HEAD",
        "repo.git/config",
        "repo.git/refs/heads/main",
        base + ".pack",
        base + ".idx",
    ]


def validate(m, old):
    check(
        set(m)
        == {
            "number",
            "commit",
            "previous",
            "previousManifest",
            "tree",
            "history",
            "objects",
            "entries",
            "pack",
            "files",
            "counts",
        },
        "manifest fields",
    )
    check(m["number"] == (old["number"] + 1 if old else 1), "sequence")
    check(m["previous"] == (old["commit"] if old else None), "previous tip")
    check(m["previousManifest"] == (digest(encode(old)) if old else None), "chain")
    generation(m)
    check(valid(m["tree"], 40) and all(valid(m[k], 64) for k in ("history", "objects", "entries")), "digests")
    check(len(m["counts"]) == 3 and all(type(n) is int and 0 < n < 10000000 for n in m["counts"]), "counts")
    files = m["files"]
    check(set(files) == set(layout(m)), "file allowlist")
    for n, h in files.values():
        check(type(n) is int and 0 < n <= MAX and valid(h, 64), "bounds")
    for k, b in [("HEAD", HEAD), ("config", CONFIG), ("refs/heads/main", (m["commit"] + "\n").encode())]:
        check(files["repo.git/" + k] == item(b), "metadata")
    check(len(encode(m)) < 8192, "manifest size")


def spec(m):
    return dict(m["files"], **{"manifest.json": item(encode(m))})


def children(stack, parent, n, create=False):
    if create:
        return make_dir(stack, parent, n)[0]
    d = keep(stack, os.open(safe_name(n), DIR, dir_fd=parent))
    check_identity(d, parent, 0o700)
    return d


def put(d, name, stream, expected):
    length, checksum = expected
    fd = os.open(safe_name(name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=d)
    try:
        check_identity(fd, d, 0o600)
        h = hashlib.sha256()
        while length:
            data = stream.read(min(length, 65536))
            check(data and len(data) <= length, "transfer interrupted")
            length -= len(data)
            h.update(data)
            buf = memoryview(data)
            while buf:
                n = os.write(fd, buf)
                check(n > 0, "short write")
                buf = buf[n:]
        check(h.hexdigest() == checksum and os.fstat(fd).st_nlink == 1, "transfer integrity")
        os.fsync(fd)
    finally:
        os.close(fd)
    os.fsync(d)


def get(d, name, expected):
    fd = os.open(safe_name(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=d)
    try:
        s = os.fstat(fd)
        check_identity(fd, d, 0o600)
        check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size == expected[0], "file metadata")
        with os.fdopen(os.dup(fd), "rb") as f:
            data = f.read(s.st_size + 1)
        check(item(data) == expected, "file digest")
        return data
    finally:
        os.close(fd)


def transfer(folder, m, reader=None, writer=None):
    # Paths are derived locally from fixed names and a validated Git pack hash.
    with contextlib.ExitStack() as stack:
        dirs = {"": folder}
        allowed = {"": set()}
        for path, expected in sorted(spec(m).items()):
            prefix = ""
            *parts, leaf = path.split("/")
            for part in parts:
                child = (prefix + "/" + part).strip("/")
                allowed[prefix].add(part)
                if child not in dirs:
                    dirs[child] = children(stack, dirs[prefix], part, reader is not None)
                    allowed[child] = set()
                prefix = child
            allowed[prefix].add(leaf)
            if reader is not None:
                put(dirs[prefix], leaf, reader, expected)
            else:
                data = get(dirs[prefix], leaf, expected)
                if writer is not None:
                    writer.write(data)
        for k, d in dirs.items():
            check(set(os.listdir(d)) == allowed[k], "unexpected file or missing entry")


def frame(reader):
    line = reader.readline(8193)
    check(line.endswith(b"\n") and len(line) <= 8192, "frame")
    return json.loads(line)


def send(writer, obj):
    writer.write(encode(obj))
    writer.flush()


def serve(reader, writer, path, anchors, policy):
    # Mac supplies its trusted manifest chain. The receiver cannot discover and
    # silently adopt an unexpected generation left after an interrupted ACK.
    count = frame(reader)
    check(type(count) is int and 0 <= count <= 10000, "receipt count")
    chain = []
    for _ in range(count):
        entry = frame(reader)
        validate(entry, chain[-1] if chain else None)
        chain.append(entry)
    old = chain[-1] if chain else None
    new = frame(reader)
    if new is not None:
        validate(new, old)
        check(all(x["commit"] != new["commit"] for x in chain), "repeated commit")
    with contextlib.ExitStack() as live:
        parent = walk(live, path, anchors)
        fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pinned = {}

        def inspect(stack, extra=None, hidden=None):
            policy()
            p = walk(stack, path, anchors)
            check(info(p) == info(parent), "anchor changed")
            expected = {generation(e) for e in chain}
            check(
                not any(n.startswith(".gl-incoming-") and n != hidden for n in os.listdir(p)),
                "orphaned staging",
            )
            if not chain and extra is None:
                absent(p, ROOT)
                return p
            vault = children(stack, p, ROOT)
            check(os.listdir(vault) == [GEN], "namespace conflict")
            gens = children(stack, vault, GEN)
            if extra:
                expected.add(generation(extra))
            if hidden and chain:
                expected.add(hidden)
            check(set(os.listdir(gens)) == expected, "unexpected generation or incomplete receipt")
            for key, d in [(ROOT, vault), (GEN, gens)]:
                check(pinned.setdefault(key, info(d)) == info(d), "namespace replaced")
            for entry in chain[:-1]:
                with contextlib.ExitStack() as recent:
                    ancestor = children(recent, gens, generation(entry))
                    check(
                        get(ancestor, "manifest.json", item(encode(entry))) == encode(entry),
                        "old manifest changed",
                    )
            if old:
                previous = children(stack, gens, generation(old))
                check(pinned.setdefault("tail", info(previous)) == info(previous), "previous replaced")
                transfer(previous, old)
            return gens

        base = inspect(live)
        if new is None:
            check(old is not None, "empty replica")
            send(writer, "unchanged")
            transfer(children(live, base, generation(old)), old, writer=writer)
            writer.flush()
            check(frame(reader) == "verified", "no unchanged proof")
            with contextlib.ExitStack() as tmp:
                inspect(tmp)
            send(writer, "confirmed")
            return
        final = generation(new) if old else ROOT
        absent(base, final)
        space = os.fstatvfs(base)
        check(
            space.f_bavail * space.f_frsize > sum(x[0] for x in spec(new).values()) * 2 + 32 * 1024**2,
            "space",
        )
        send(writer, "ready")
        check(frame(reader) == "stage", "missing stage authorization")
        stage = ".gl-incoming-" + secrets.token_hex(12)
        with contextlib.ExitStack() as tmp:
            inspect(tmp)
        staged, stamp = make_dir(live, base, stage)
        target = staged
        if not old:
            target = children(live, children(live, staged, GEN, True), generation(new), True)
        transfer(target, new, reader=reader)
        check(frame(reader) == "end", "trailing transfer")

        def deliver(published):
            with contextlib.ExitStack() as tmp:
                current = inspect(tmp, new if published else None, None if published else stage)
                if published:
                    slot = children(tmp, current, generation(new))
                    obj = slot if old else children(tmp, parent, ROOT)
                else:
                    obj = children(tmp, current, stage)
                    slot = obj
                    if not old:
                        check(os.listdir(obj) == [GEN], "incomplete first namespace")
                        more = children(tmp, obj, GEN)
                        check(os.listdir(more) == [generation(new)], "unexpected stage contents")
                        slot = children(tmp, more, generation(new))
                check(info(obj) == stamp and info(slot) == info(target), "generation replaced")
                send(writer, "published" if published else "staged")
                transfer(slot, new, writer=writer)
                writer.flush()

        deliver(False)
        check(frame(reader) == ["promote", digest(encode(new))], "no verified approval")
        with contextlib.ExitStack() as tmp:
            current = inspect(tmp, hidden=stage)
            check(info(current) == info(base), "parent swapped")
            check(info(children(tmp, current, stage)) == stamp, "staging changed")
            transfer(target, new)
            absent(base, final)
            exclusive_rename(base, stage, final)
            os.fsync(base)
        deliver(True)
        check(frame(reader) == "verified", "no final proof")
        with contextlib.ExitStack() as tmp:
            current = inspect(tmp, new)
            last = children(tmp, current, final if old else generation(new))
            check(info(last) == info(target), "final generation moved")
            transfer(last, new)
        send(writer, "confirmed")
