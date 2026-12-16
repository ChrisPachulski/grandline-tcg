"""Review and stage Grandline WebKit profiles from a closed, offline snapshot only.

This is a copy tool. It has no operation that writes into the input or installs
a result. See docs/WEBKIT_RECOVERY.md for the supported snapshot layout.
"""

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

PREFERRED = 48787
DATABASE = "localstorage.sqlite3"
# Observed WebKit top/frame origin pair. Accept only two identical HTTP loopback
# origins. Never infer a port from a hashed directory or from a profile's age.
PREFIX = b"\x04\0\0\0\x01http\x09\0\0\0\x01127.0.0.1\x01"
SCHEMA = "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL ON CONFLICT FAIL)"
KEYS = {
    "captain.v1",
    "decks.v1",
    "voyage.v1",
    "matches",
    "current",
    "favorites",
    "matchup",
    "draft.current",
    "mix",
    "preferences",
    "defaults",
}


# solo.json formats browser/gui.py writes. Schema 2 records the computer's turn decision by decision, so a save can
# stop in the middle of that turn; schema 1 always ended on the player's turn.
SAVE_SCHEMAS = (1, 2)
SAVE_TOKEN_LENGTH = 24  # secrets.token_hex(12), as Table.restore requires


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def known_save(checkpoint: object) -> bool:
    """True for a solo save in a schema this tool knows, with the fields that schema always holds."""
    if not isinstance(checkpoint, dict) or checkpoint.get("schema") not in SAVE_SCHEMAS:
        return False
    if not isinstance(checkpoint.get("token"), str):
        return False
    if checkpoint["schema"] == 1:
        return True
    turns = checkpoint.get("ai_turns")
    return (
        len(checkpoint["token"]) == SAVE_TOKEN_LENGTH
        and isinstance(checkpoint.get("settings"), dict)
        and isinstance(checkpoint.get("moves"), list)
        and isinstance(turns, dict)
        and all(isinstance(turn, list) for turn in turns.values())
        and isinstance(checkpoint.get("fingerprint"), str)
    )


def save_finished(checkpoint: dict, history: bytes | None) -> bool:
    """True when the preferred profile's match history holds the save's match with a result."""
    return bool(history) and any(
        m.get("token") == checkpoint["token"] and m["result"] for m in json.loads(history.decode("utf-16le"))
    )


def inventory(root):
    """Fingerprint every supplied file and directory, including sidecars."""
    require(
        root.is_dir() and root != Path.home().resolve() and root.parent != root,
        "Use a separate offline snapshot directory",
    )
    result = {}
    pending = list(root.iterdir())
    while pending:
        path = pending.pop()
        require(not path.is_symlink(), "Snapshot contains a symbolic link")
        key = path.relative_to(root).as_posix()
        if path.is_dir():
            pending.extend(path.iterdir())
            result[key] = None
        else:
            require(path.is_file() and path.stat().st_nlink == 1, "Expected independent regular files")
            with path.open("rb") as stream:
                result[key] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def fingerprint(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def origin_port(folder):
    origin = folder / "origin"
    require(origin.is_file(), "Missing WebKit origin metadata")
    raw = origin.read_bytes()
    port = int.from_bytes(raw[-2:], "little")
    require(port and raw == (PREFIX + port.to_bytes(2, "little")) * 2, "Unknown or ambiguous WebKit origin metadata")
    return port


def records(storage):
    # Even a read can rebuild SQLite's shared-memory file. Work on a throwaway
    # clone with the original WAL and never open the supplied database directly.
    names = {p.name for p in storage.iterdir()}
    require(all(p.is_file() for p in storage.iterdir()), "Unsupported LocalStorage entry")
    require(
        DATABASE in names and names <= {DATABASE, DATABASE + "-wal", DATABASE + "-shm"},
        "Incomplete or unsupported LocalStorage directory",
    )
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp) / DATABASE
        for suffix in ("", "-wal"):
            file = storage / (DATABASE + suffix)
            if file.exists():
                require(file.is_file(), "Invalid database files")
                shutil.copyfile(file, Path(temp) / file.name)
        with closing(sqlite3.connect(db)) as conn:
            # SQLite can ignore a torn WAL tail and return an older, apparently
            # healthy database. Require every supplied frame to be committed.
            wal = db.with_name(DATABASE + "-wal")
            if wal.exists() and wal.stat().st_size:
                page = conn.execute("PRAGMA page_size").fetchone()[0]
                frames, tail = divmod(wal.stat().st_size - 32, page + 24)
                checkpoint = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
                require(
                    not tail and frames > 0 and checkpoint == (0, frames, frames),
                    "Incomplete or unverified write-ahead log",
                )
            conn.execute("PRAGMA query_only=ON")
            require(conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Damaged database")
            schema = conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL").fetchall()
            require(schema == [(SCHEMA,)], "Unsupported WebKit database schema")
            rows = conn.execute("SELECT key,value FROM ItemTable ORDER BY key").fetchall()
    require(all(isinstance(k, str) and isinstance(v, bytes) for k, v in rows), "Unexpected record types")
    return rows


def count(n):
    return type(n) is int and 0 <= n <= 2**53 - 1


def unique_object(pairs):
    item = dict(pairs)
    require(len(item) == len(pairs), "Duplicate JSON field")
    return item


def invalid_number(_):
    raise ValueError("Invalid numeric field")


def profile(rows):
    data = {}
    for key, value in rows:
        name = key.removeprefix("grandline.")
        draft = re.fullmatch(r"draft\.OP-\d+", name)
        require(
            key.startswith("grandline.") and (name in KEYS or draft),
            "Unknown, linked, device, pending or quarantined data. Review separately",
        )
        text = value.decode("utf-16le")
        if name == "draft.current":
            require(re.fullmatch(r"OP-\d+", text), "Invalid draft selection")
            continue
        item = json.loads(text, object_pairs_hook=unique_object, parse_constant=invalid_number)
        if name == "current":
            require(item is None, "Active solo reference. Resolve the match before migration")
            continue
        if name in ("decks.v1", "matches", "favorites"):
            require(isinstance(item, list), "Invalid list")
        else:
            require(isinstance(item, dict), "Invalid record")
        if draft:
            require(
                item.get("edition") == name[6:]
                and isinstance(item.get("results"), dict)
                and isinstance(item.get("picks"), list)
                and len(item["picks"]) <= 72
                and count(item.get("seed"))
                and all(count(i) for i in item["picks"])
                and isinstance(item.get("chosen"), list)
                and all(isinstance(n, str) for n in item["chosen"]),
                "Invalid draft",
            )
        data[name] = item
    if not rows:
        return {"empty": True}
    c = data.get("captain.v1", {})
    require(
        c.get("started") is True
        and isinstance(c.get("name"), str)
        and count(c.get("xp"))
        and count(c.get("packs"))
        and isinstance(c.get("owned"), dict)
        and all(count(n) for n in c["owned"].values())
        and isinstance(c.get("awards"), dict)
        and all(count(n) for n in c["awards"].values())
        and isinstance(c.get("claimed", {}), dict)
        and all(type(v) is bool for v in c.get("claimed", {}).values()),
        "Incomplete captain record",
    )
    v = data.get("voyage.v1", {})
    require(
        isinstance(v.get("receipts", {}), dict)
        and all(isinstance(r, dict) for r in v.get("receipts", {}).values())
        and all(count(v.get(k, 0)) for k in ("deck", "draft")),
        "Invalid Voyage progress",
    )
    decks, matches = data.get("decks.v1", []), data.get("matches", [])
    require(
        all(
            isinstance(d, dict)
            and isinstance(d.get("deck"), dict)
            and isinstance(d["deck"].get("cards"), list)
            and all(
                isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and count(row[1])
                for row in d["deck"]["cards"]
            )
            for d in decks
        ),
        "Invalid deck",
    )
    require(
        all(
            isinstance(m, dict) and isinstance(m.get("result"), dict) and isinstance(m.get("settings"), dict)
            for m in matches
        ),
        "Invalid history",
    )
    return {
        "captain": c["name"],
        "xp": c["xp"],
        "packs": c["packs"],
        "claimed": len(c.get("claimed", {})),
        "cards": sum(c["owned"].values()),
        "decks": len(decks),
        "matches": len(matches),
        "deckRank": v.get("deck", 0),
        "draftRank": v.get("draft", 0),
        "receipts": len(v.get("receipts", {})),
        "draftPicks": {k[6:]: len(d["picks"]) for k, d in data.items() if k.startswith("draft.")},
    }


def review(root):
    web = root / "Library/WebKit"
    require(
        root.resolve() != Path.home().resolve()
        and web.is_dir()
        and not web.is_relative_to(Path.home().resolve() / "Library"),
        "Use a detached Grandline snapshot outside the user Library",
    )
    files = inventory(root)
    stores = [
        path
        for path in web.glob("dev.grandline.*/WebsiteData/Default")
        if re.fullmatch(r"dev\.grandline\.(?:client|qa\.[A-Za-z0-9.-]+)", path.parents[1].name)
    ]
    require(len(stores) == 1, "Expected one Grandline WebKit store in the offline snapshot")
    paths = {}
    report = {"snapshot": fingerprint(files), "profiles": []}
    # Solo checkpoints are shared by the app, not partitioned by WebKit.
    # An unresolved match must stay with its original player.
    solo = list(root.glob("Library/Application Support/*/solo.json"))
    if solo:
        report["sharedCheckpoint"] = "Verify completion against preferred history before staging"
    for storage in sorted(stores[0].glob("*/*/LocalStorage")):
        port = origin_port(storage.parent)
        require(port not in paths, "Duplicate origin. Isolate the correct store first")
        paths[port] = storage.relative_to(root)
        row = {"port": port, "preferred": port == PREFERRED}
        try:
            values = records(storage)
            row.update(profile(values))
            row["records"] = len(values)
            row["profileHash"] = fingerprint({k: hashlib.sha256(v).hexdigest() for k, v in values})
        except (sqlite3.Error, UnicodeError, json.JSONDecodeError, RecursionError):
            row["blocked"] = "Unreadable profile. Keep the original snapshot"
        except ValueError as exc:
            row["blocked"] = str(exc)
        report["profiles"].append(row)
    require(paths, "No supported local storage found")
    require(
        set(root.rglob(DATABASE)) == {root / p / DATABASE for p in paths.values() if (root / p / DATABASE).exists()},
        "Unrecognized extra storage layout",
    )
    require(files == inventory(root), "Input changed during review")
    return report, paths, files


def destination(root, out):
    require(
        not out.is_relative_to(Path.home().resolve() / "Library"),
        "Never write a migration result into the user Library",
    )
    require(
        not out.exists() and not out.is_symlink() and out.parent.is_dir() and not out.is_relative_to(root),
        "Choose a new output directory outside the input",
    )


def stage(root, out, source, expect, replace):
    destination(root, out)
    report, paths, files = review(root)
    require(report["snapshot"] == expect, "Snapshot changed. Inspect again before choosing")
    options = {p["port"]: p for p in report["profiles"]}
    require(source in options and PREFERRED in options, "Source and preferred origin must both exist")
    chosen, prior = options[source], options[PREFERRED]
    require(
        "blocked" not in chosen and "blocked" not in prior and not chosen.get("empty"),
        "Selected or preferred profile is blocked, or the source is empty",
    )
    conflict = not prior.get("empty") and chosen["profileHash"] != prior["profileHash"]
    require(not conflict or replace, "Divergent preferred profile. Explicit --replace-preferred required")
    if source != PREFERRED and report.get("sharedCheckpoint"):
        saves = list(root.glob("Library/Application Support/*/solo.json"))
        require(len(saves) == 1, "Multiple shared checkpoints")
        checkpoint = json.loads(saves[0].read_bytes(), object_pairs_hook=unique_object)
        history = dict(records(root / paths[PREFERRED])).get("grandline.matches")
        require(
            known_save(checkpoint) and save_finished(checkpoint, history),
            "Unresolved shared solo checkpoint. Finish or recover it on a copy first",
        )
    out.mkdir(mode=0o700)
    backup, staged = out / "recovery", out / ".staging"
    shutil.copytree(root, backup)
    require(inventory(backup) == files == inventory(root), "Recovery copy did not verify")
    target = paths[PREFERRED]
    selected = paths[source]

    # Construct a new tree without the target folder, then copy one entire
    # LocalStorage generation, including sidecars. Never combine individual keys.
    def omit(folder, names):
        return [target.name] if Path(folder) == backup / target.parent else []

    shutil.copytree(backup, staged, ignore=omit)
    shutil.copytree(backup / selected, staged / target)
    expected = {k: h for k, h in files.items() if not Path(k).is_relative_to(target)}
    for k, h in files.items():
        if Path(k).is_relative_to(selected):
            expected[(target / Path(k).relative_to(selected)).as_posix()] = h
    after, _, actual = review(staged)
    require(expected == actual and files == inventory(backup) == inventory(root), "Snapshot verification failed")
    report.update(source=source, staged=after["snapshot"], replaced=conflict)
    with (out / ".manifest").open("x") as stream:
        json.dump(report, stream, indent=2)
    staged.rename(out / "staged")
    (out / ".manifest").rename(out / "manifest.json")
    return report


def rollback(root, out, expect):
    destination(root, out)
    backup = root / "recovery"
    require(backup.is_dir() and not backup.is_symlink(), "Missing recovery copy")
    files = inventory(backup)
    require(fingerprint(files) == expect, "Recovery copy does not match original fingerprint")
    out.mkdir(mode=0o700)
    shutil.copytree(backup, out, dirs_exist_ok=True)
    require(inventory(out) == files == inventory(backup), "Rollback verification failed")
    return {"recovered": expect}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "stage", "rollback"):
        sub = commands.add_parser(name)
        sub.add_argument("input", type=Path)
        if name != "inspect":
            sub.add_argument("output", type=Path)
            sub.add_argument("--expect", required=True, help="Original snapshot SHA-256 from inspect")
        if name == "stage":
            sub.add_argument("--source", required=True, type=int, help="Explicit old port to use")
            sub.add_argument("--replace-preferred", action="store_true")
    args = parser.parse_args()
    root = args.input.resolve()
    try:
        if args.command == "inspect":
            result = review(root)[0]
        else:
            out = args.output.parent.resolve() / args.output.name
            if args.command == "stage":
                result = stage(root, out, args.source, args.expect, args.replace_preferred)
            else:
                result = rollback(root, out, args.expect)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
