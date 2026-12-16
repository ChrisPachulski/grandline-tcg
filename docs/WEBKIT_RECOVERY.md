# Recover a historical Mac profile on a copy

Grandline normally opens at `http://127.0.0.1:48787`. WebKit keeps different
local storage for each port. A previous window on another port may have its
own captain. Opening the usual window can therefore look like a reset.

**Keep every original.** The offline tool stages one complete local profile
at the preferred origin in a new directory. It cannot install anything or
change the running game. It never chooses a winner based on date, XP, name,
number of matches or rank. It never adds up two players' rewards.

## Before you start

Use only a private, already detached snapshot of a fully closed QA profile.
Do not run against a home directory, running app, live database, or synced
folder. Keep the original and a second independent backup. Use Python 3.11+
and no extra packages. The commands below start in the release checkout.

- The input is a small directory that mirrors the QA home's relative paths.
  Include the entire `Library/WebKit/<bundle-id>/` tree with its original
  salt, origin files, databases and sidecars. Include the corresponding
  `Library/Application Support/` app data, settings, deck files, solo
  checkpoint and friend store. Include any related auxiliary files that
  must survive rollback. Do not include unrelated personal files.
- Preserve the app build, roster, maintenance queue and any standalone host
  state separately. This tool cannot capture omitted files, reconstruct
  missing data or certify a running host backup. Keep a filesystem backup
  for permissions, extended attributes and other OS metadata. The tool
  verifies paths and file contents. It rejects links and special files.
- Use fresh output names on private storage with room for multiple copies.
  The report contains captain names and progress. Keep it local.

## Review, then choose

```sh
python3 -B tools/webkit_profiles.py inspect "$SNAPSHOT"
```

Record the full `snapshot` SHA-256 outside the output directory. Compare
all ports and their `profileHash` values. Identical XP does not establish
identity. Different fingerprints may represent independent progress. If
the owner cannot identify the right captain, stop. To compare alternatives,
stage each in a different directory and inspect disposable clones separately.

If port 48787 has no storage yet, keep the first snapshot. On a **second
copy only**, let the same isolated QA WebKit identity open its main menu
at 48787 with sharing and updates off. Close the QA app, preserve that
initialized copy as a new input and inspect it again. Confirm the original
profile hashes remain unchanged. Use the new snapshot hash for this run.
Never synthesize or rename a hashed origin directory. If the normal port
is occupied, defer this step. Do not interrupt another application.

```sh
python3 -B tools/webkit_profiles.py stage "$SNAPSHOT" "$OUT" \
  --source "$CHOSEN_PORT" --expect "$SNAPSHOT_SHA256"
```

The selected and preferred profiles must both pass structural checks.
A divergent nonempty destination causes an error, including a newly
initialized captain. After explicit review, add `--replace-preferred` to
the command above to choose the source over the destination in the staged
copy. If you want the preferred captain, leave the snapshot alone. No
flag can override a changed snapshot or a blocked source or destination.

A successful exit produces three items.

- `recovery/` contains the entire supplied snapshot, verified file by file.
- `staged/` contains the same tree with only the preferred LocalStorage
  directory replaced from the selected origin. The source, other ports
  and all other files remain intact.
- `manifest.json` records the decision, original profile summaries and
  both tree hashes. Discard partial attempts from consideration if any
  command fails. Never use them for play.

## What moves and what stays separate

Grandline's **Transfer library** action copies cosmetic settings, collection
and deck lists. This offline procedure preserves the original WebKit
records together, including XP, packs, awards, quest claims, Voyage receipts,
ranks, history, Draft decisions and results, favorites, preferences and sound.
There is no field merge or re-awarding. A player can keep separate staged
branches of progress, but must select one for the preferred origin.

An active game pointer, unknown key, damaged record, quarantined item,
friend device identity, linked private profile or pending sync command blocks
promotion of that profile. Preserve these as part of the complete recovery
copy. Resolve active play and device ownership separately before proceeding.
Do not delete keys to force a migration. Session-only room seats do not
survive this process. A supplied shared solo checkpoint must be schema 1 or
schema 2 and match a completed preferred-history entry. A schema 2 save can
stop in the middle of the computer's turn; it is refused until that match is
finished. Any other schema is refused. Its file stays in place.

Only the observed Mac WebKit layout with paired loopback HTTP origins and
UTF-16LE ItemTable values is supported. SQLite checks run on disposable
duplicates. Unsupported metadata, unverified WAL frames and integrity
errors require separate review. Missing sidecars cannot always be detected.
Structural validation cannot prove historical game results or deck legality.

## Verify and roll back

Launch only a disposable **clone** of staged data under the separate QA
identity with its own home and loopback-only networking. Check the port,
profile, card counts, packs, XP, quests, ranks, deck names, history and
Draft resume position. Restart twice and check for duplicate rewards.
Check the other origins independently. Never launch the recovery tree.

```sh
python3 -B tools/webkit_profiles.py rollback "$OUT" "$NEW_RESTORED_COPY" \
  --expect "$SNAPSHOT_SHA256"
```

This verifies the recovery tree against the original independent hash,
copies it to a fresh directory, and verifies that copy. It leaves the staged
tree and any later progress intact. Check a clone of the restored copy in
the same isolated QA shell. If an initialization step was necessary, the
earliest untouched snapshot remains the pre-initialization restore point.

No operational cutover is implied by these steps. Production identifiers,
Intel WebKit versions and the actual player's origins require their own
copy-based checks and separate authorization.
