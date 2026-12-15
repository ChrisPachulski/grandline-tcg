# Offline source archive rehearsal

Run from the repository root as an ordinary user with Python 3.11+ and system Git on macOS. The receiver also contains a Linux path that needs independent validation.

```sh
(umask 077 && python3 -B -m unittest discover -s tools/source_archive -v)
```

The tests create a private temporary workspace with synthetic commits and remove it on exit. Git accepts only file transport. No application data, deployment targets, remote access or saved credentials are required. This suite is separate from the game verification gates.

## What the tests model

1. Treat the approved main commit as authoritative. Fetch only main into a fresh bare repository, recheck its advertised tip and prove a standalone bundle restores independently.
2. Compare with a separately held receipt chain. For an unchanged tip verify the existing generation. For a new tip require complete history including the previous tip as an ancestor. Reject rewinds and divergence.
3. Exchange a fixed set of files with a child process through pipes. Check directory identities, acquire a lock, create files exclusively and read the staged bytes back. Check digests, strict Git integrity, history and tree in independent copies.
4. Recheck the source before exclusive promotion. Verify the final bytes again before recording a receipt. Retain prior generations. A partial transfer or unacknowledged publication requires manual review. Never assume the newest directory is trustworthy.

## Scope

The temporary source, directory anchors and receipt chain are fixtures. The receiver's storage-policy callback is deliberately empty in this rehearsal. Do not point it at real storage. Live use needs separately reviewed transport, authenticated source and host identities, independently trusted storage and receipt checks, timeouts and operator approval. A writable ancestor can still make an archive unavailable. Keep independent recovery copies.

The suite exercises local filesystem behavior. It establishes neither remote synchronization nor hosted build qualification.
