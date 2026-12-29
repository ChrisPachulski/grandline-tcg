"""What a host open to strangers needs: request limits by network address, a check on captain names, sign-in names with
passwords, blocks between captains, and reports with the operator's answers. Only a host started with --public uses it."""

############### Imports and constants

import hashlib
import hmac
import ipaddress
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable
from typing import Any

SHORT = 4           # a match given up before this turn, the second one of whoever went second, pays nobody
DAILY_MEETINGS = 3  # matches a day between the same two captains that pay
REASONS = ('name', 'stalling', 'cheating', 'other')
ACTIONS = ('ban', 'hide-name', 'lift', 'dismiss')
ENTER_FIRST = 'Sign in or create a captain to play online.'
SUSPENDED = 'This captain is suspended from online play on this host.'
BAD_NAME = 'Choose another captain name. This one cannot be shown to other players.'
# Requests one address may make at once, and how many it earns back each second. A waiting page asks 4 times a second,
# and a household or a school shares one address.
SIGNING = ('enable', 'sign-in', 'set-login')
NO_MATCH = 'That sign-in name and password do not match.'
LIMITS = {'any': (240.0, 40.0), 'enter': (20.0, 1/3), 'captain': (10.0, 1/360), 'heavy': (60.0, 1.0),
          'sign-in': (10.0, 1/60), 'login': (30.0, 1/60)}  # tries by one address, and for one sign-in name by all of them
MOST_BUCKETS = 50000
ENTRIES = ('find', 'create', 'join', 'report', 'block')
# Letters drawn alike, by code point: digits and signs, then Cyrillic and Greek ones.
ALIKE = str.maketrans('013457@$!|\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0455\u03b1\u03bf\u03b9',
                      'oieastasii' 'aeopcyxisaoi')
# Refused wherever they stand in a name, and refused only as a word of their own because innocent names contain them.
ANYWHERE = ('nigger', 'nigga', 'faggot', 'hitler', 'fuck', 'bitch', 'whore', 'rapist', 'porn', 'paedophil', 'pedophil',
            'tranny', 'retard', 'siegheil', 'gaskammer', 'vagina', 'penis')
ALONE = ('cunt', 'shit', 'nazi', 'nazis', 'rape', 'fag', 'fags', 'chink', 'spic', 'gook', 'coon', 'pussy', 'slut', 'jizz',
         'cum', 'kkk', 'wanker', 'dyke', 'paki', 'wetback')
# Names that would pass for the host or for a word the table itself uses.
RESERVED = ('admin', 'administrator', 'moderator', 'mod', 'staff', 'support', 'system', 'official', 'grandline', 'host',
            'opponent', 'you', 'computer')


############### Names

def pattern(word: str) -> str:
    """The word with any letter drawn out; a doubled letter still has to be there twice."""
    return ''.join(letter+'+' for letter in word)


FOUND = re.compile('|'.join(pattern(word) for word in ANYWHERE))
WHOLE = re.compile('|'.join(pattern(word) for word in ALONE))


def name_problem(name: str) -> str | None:
    """Why this name cannot be shown to strangers, or None."""
    if any(unicodedata.category(letter)[0] == 'C' for letter in name):  # control, invisible and direction marks
        return BAD_NAME
    plain = unicodedata.normalize('NFKD', name).casefold()
    plain = ''.join(letter for letter in plain if not unicodedata.combining(letter)).translate(ALIKE)
    words = re.findall('[a-z]+', plain)
    joined = ''.join(words)
    spelled = [joined] if words and all(len(word) == 1 for word in words) else []
    if FOUND.search(joined) or any(WHOLE.fullmatch(word) or word in RESERVED for word in words+spelled):
        return BAD_NAME
    return None


############### Request limits

def network(forwarded: str | None) -> str | None:
    """The visitor's address as the proxy next to this host wrote it: the last entry, since a visitor can write the
    others. One IPv6 customer holds a whole /64, which counts as one. None when there is no usable address."""
    try:
        seen = ipaddress.ip_address((forwarded or '').split(',')[-1].strip())
    except ValueError:
        return None
    if isinstance(seen, ipaddress.IPv6Address):
        if not seen.ipv4_mapped:
            return str(ipaddress.ip_network((seen, 64), strict=False))
        seen = seen.ipv4_mapped
    return str(seen)


def kinds(path: str, data: dict[str, Any]) -> list[str]:
    """The limits one request counts against, besides the one on every request."""
    op = data.get('op')
    if path == '/room' and (op in ENTRIES or op == 'friends' and data.get('action', 'list') != 'list'):
        return ['enter']
    if path == '/profile' and op in ('enable', 'recover', 'link'):
        return ['captain']
    if path == '/profile' and op in SIGNING:
        return ['sign-in']
    if path == '/replay' and op == 'report':
        return ['heavy', 'enter']
    return ['heavy'] if path in ('/list', '/replay') else []


def limiter(clock: Callable[[], float] = time.monotonic, limits: dict[str, tuple[float, float]] = LIMITS) -> Callable[[str, Iterable[str]], int]:
    """A function that counts a request and gives the seconds its address has to wait, 0 when it may go on."""
    buckets: dict[tuple[str, str], tuple[float, float]] = {}
    lock = threading.Lock()

    def left(key: tuple[str, str], now: float) -> float:
        """Requests this address still has of this kind."""
        most, earned = limits[key[1]]
        had, at = buckets.get(key, (most, now))
        return min(most, had+(now-at)*earned)

    def spend(address: str, wanted: Iterable[str]) -> int:
        """Count one request of each kind."""
        now = clock()
        with lock:
            if len(buckets) >= MOST_BUCKETS:
                for key in [k for k in buckets if left(k, now) >= limits[k[1]][0]]:
                    del buckets[key]
                for key in sorted(buckets, key=lambda k: buckets[k][1])[:max(0, len(buckets)-MOST_BUCKETS//2)]:
                    del buckets[key]
            wait = 0
            for kind in wanted:
                key = (address, kind)
                rest = left(key, now)
                if rest < 1:
                    wait = max(wait, int((1-rest)/limits[kind][1])+1)
                else:
                    buckets[key] = (rest-1, now)
            return wait
    return spend


############### Sign-in names and passwords

def spelled(login: Any) -> str:
    """A sign-in name as it is kept. It is private: other players only ever see the captain's name."""
    name = login.strip().lower() if isinstance(login, str) else ''
    if not re.fullmatch('[a-z0-9_-]{3,20}', name):
        raise ValueError('A sign-in name has 3 to 20 letters, digits, - or _.')
    return name


def sealer(db: sqlite3.Connection) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """A function that replaces the password of a request with its proof. The host's own secret and the sign-in name are
    the salt, so an unknown name costs the same work as a known one. Slow on purpose: call it without the table lock."""
    with db:
        db.execute("INSERT OR IGNORE INTO settings VALUES('sign-in secret',?)", (secrets.token_hex(32),))
    secret = bytes.fromhex(db.execute("SELECT value FROM settings WHERE name='sign-in secret'").fetchone()[0])
    turns = threading.BoundedSemaphore(2)  # each takes 32 MB for about a twentieth of a second

    def seal(data: dict[str, Any]) -> dict[str, Any]:
        """The request with login in its kept form and _proof in place of password."""
        rest = {key: value for key, value in data.items() if key != 'password'}
        if data.get('op') not in SIGNING or 'login' not in data and 'password' not in data:
            return rest
        login, password = spelled(data.get('login')), data.get('password')
        if not isinstance(password, str) or not 10 <= len(password) <= 128:
            raise ValueError('A password has 10 to 128 characters.')
        if data['op'] != 'sign-in' and (login in password.lower() or len(set(password)) < 5):
            raise ValueError('Choose a password that is harder to guess.')
        salt = hmac.digest(secret, login.encode(), 'sha256')
        with turns:
            proof = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()
        return dict(rest, login=login, _proof=proof)
    return seal


def login_of(db: sqlite3.Connection, captain: str) -> str | None:
    """The captain's sign-in name, or None."""
    row = db.execute('SELECT login FROM logins WHERE captain=?', (captain,)).fetchone()
    return row[0] if row else None


def set_login(db: sqlite3.Connection, captain: str, login: str, proof: str) -> None:
    """Give this captain a sign-in name and password in place of any earlier ones."""
    taken = db.execute('SELECT captain FROM logins WHERE login=?', (login,)).fetchone()
    if taken and taken[0] != captain:
        raise ValueError('That sign-in name is taken.')
    db.execute('DELETE FROM logins WHERE captain=?', (captain,))
    db.execute('INSERT INTO logins VALUES(?,?,?)', (login, captain, proof))


def signed_in(db: sqlite3.Connection, login: str, proof: str) -> str:
    """The captain behind a sign-in name and password."""
    row = db.execute('SELECT captain,proof FROM logins WHERE login=?', (login,)).fetchone()
    if not hmac.compare_digest(row[1] if row else '', proof) or not row:
        raise ValueError(NO_MATCH)
    return row[0]


############### Blocks and reports

def setup(db: sqlite3.Connection) -> None:
    """The three tables, empty on a host that never opens to strangers."""
    db.executescript("""
      CREATE TABLE IF NOT EXISTS moderation (captain TEXT PRIMARY KEY, banned INTEGER NOT NULL, nameless INTEGER NOT NULL,
          at REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS blocks (captain TEXT NOT NULL, other TEXT NOT NULL, name TEXT NOT NULL, at REAL NOT NULL,
          PRIMARY KEY(captain, other));
      CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, reporter TEXT NOT NULL, reported TEXT NOT NULL,
          name TEXT NOT NULL, reason TEXT NOT NULL, token TEXT NOT NULL, at REAL NOT NULL,
          state TEXT NOT NULL DEFAULT 'open', UNIQUE(reporter, token));
      CREATE TABLE IF NOT EXISTS meetings (pair TEXT NOT NULL, at REAL NOT NULL);
      CREATE INDEX IF NOT EXISTS meetings_pair ON meetings(pair);
      CREATE TABLE IF NOT EXISTS logins (login TEXT PRIMARY KEY, captain TEXT UNIQUE NOT NULL
          REFERENCES captains(id) ON DELETE CASCADE, proof TEXT NOT NULL);
    """)


def meet(db: sqlite3.Connection, one: str, other: str) -> int:
    """Write down a finished match of these two and give how many they have had within a day, this one included."""
    now, pair = time.time(), ':'.join(sorted((one, other)))
    db.execute('DELETE FROM meetings WHERE at<?', (now-86400,))
    db.execute('INSERT INTO meetings VALUES(?,?)', (pair, now))
    return db.execute('SELECT count(*) FROM meetings WHERE pair=?', (pair,)).fetchone()[0]


def worthless(result: dict[str, Any], turn: int, meetings: int) -> bool:
    """A match between strangers that raises no rank and pays neither: given up at once, or one of many by the same two."""
    return meetings > DAILY_MEETINGS or result['reason'] == 'concession' and turn < SHORT


def standing(db: sqlite3.Connection, captain: str) -> dict[str, bool]:
    """Whether the operator suspended this captain or hid its name."""
    row = db.execute('SELECT banned,nameless FROM moderation WHERE captain=?', (captain,)).fetchone()
    return dict(banned=bool(row and row[0]), nameless=bool(row and row[1]))


def shown_name(db: sqlite3.Connection, captain: str, name: str) -> str:
    """The name other players see. One chosen before the host opened to strangers is checked here too."""
    return 'Captain' if name_problem(name) or standing(db, captain)['nameless'] else name


def apart(db: sqlite3.Connection, one: str, other: str) -> bool:
    """Either of the two has blocked the other."""
    return bool(db.execute('SELECT 1 FROM blocks WHERE (captain=? AND other=?) OR (captain=? AND other=?)',
                           (one, other, other, one)).fetchone())


def block(db: sqlite3.Connection, captain: str, other: str, name: str) -> None:
    """Keep these two apart from now on."""
    db.execute('INSERT OR IGNORE INTO blocks VALUES(?,?,?,?)', (captain, other, name, time.time()))


def unblock(db: sqlite3.Connection, captain: str, other: str) -> None:
    """Take back this captain's own block; one made by the other captain stays."""
    db.execute('DELETE FROM blocks WHERE captain=? AND other=?', (captain, other))


def blocked(db: sqlite3.Connection, captain: str) -> list[dict[str, str]]:
    """The captains this one has blocked, newest first."""
    rows = db.execute('SELECT other,name FROM blocks WHERE captain=? ORDER BY at DESC', (captain,)).fetchall()
    return [dict(id=other, name=name) for other, name in rows]


def report(db: sqlite3.Connection, reporter: str, reported: str, name: str, reason: Any, token: str) -> None:
    """One report for each player and match; a second one replaces the reason of the first."""
    if reason not in REASONS:
        raise ValueError('Choose what happened.')
    db.execute('INSERT INTO reports(reporter,reported,name,reason,token,at) VALUES(?,?,?,?,?,?) '
               'ON CONFLICT(reporter,token) DO UPDATE SET reason=excluded.reason',
               (reporter, reported, name, reason, token, time.time()))


def waiting(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """Open reports by captain, the one reported by most people first."""
    grouped: dict[str, list[tuple[Any, ...]]] = {}
    for row in db.execute("SELECT reported,reporter,name,reason,at FROM reports WHERE state='open' ORDER BY at"):
        grouped.setdefault(row[0], []).append(row)
    listed = [dict(captain=captain, name=rows[-1][2], people=len({row[1] for row in rows}), reports=len(rows),
                   reasons={reason: sum(row[3] == reason for row in rows) for reason in REASONS
                            if any(row[3] == reason for row in rows)}, last=rows[-1][4], **standing(db, captain))
              for captain, rows in grouped.items()]
    return sorted(listed, key=lambda entry: (-entry['people'], -entry['last']))


def decide(db: sqlite3.Connection, action: str, captain: str) -> dict[str, Any]:
    """The operator's answer about one captain. It closes the open reports about them; lift takes back a ban or a hidden name."""
    if not db.execute('SELECT 1 FROM captains WHERE id=? UNION SELECT 1 FROM reports WHERE reported=? UNION '
                      'SELECT 1 FROM moderation WHERE captain=?', (captain,)*3).fetchone():
        raise ValueError('No such captain on this host.')
    now = standing(db, captain)
    after = dict(ban=dict(now, banned=True), lift=dict(banned=False, nameless=False),
                 **{'hide-name': dict(now, nameless=True)}).get(action, now)
    db.execute('INSERT OR REPLACE INTO moderation VALUES(?,?,?,?)', (captain, after['banned'], after['nameless'], time.time()))
    closed = 0 if action == 'lift' else db.execute(
        "UPDATE reports SET state=? WHERE reported=? AND state='open'", (action, captain)).rowcount
    return dict(captain=captain, closed=closed, **after)
