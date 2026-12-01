"""Durable, multi-process storage for the authorizer (SQLite, standard library only).

``SQLiteNonceLedger`` makes single-use grants survive restarts and hold across
processes: consumption is one atomic INSERT on a primary key.
``SQLiteAuditLog`` keeps the same hash chain as ``AuditLog``; each append reads
the head and inserts the next entry inside one IMMEDIATE transaction, so
concurrent writers from several processes still produce one valid chain.

The database is tamper-evident through ``AuditLog.verify``, not tamper-proof:
anyone who can write the file can rebuild the chain. Anchor ``head()`` elsewhere.
"""
import json
import sqlite3
import time
from contextlib import closing

from .audit import GENESIS, AuditLog
from .contracts import canonical_json, canonical_sha256

_BUSY_TIMEOUT_S = 30


def _connect(path):
    conn = sqlite3.connect(path, timeout=_BUSY_TIMEOUT_S, isolation_level=None)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=FULL')
    return conn


class SQLiteNonceLedger:
    """Drop-in replacement for ``MemoryNonceLedger``."""

    def __init__(self, path):
        self.path = str(path)
        with closing(_connect(self.path)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS used_grants '
                         '(grant_id TEXT PRIMARY KEY, used_at REAL NOT NULL) WITHOUT ROWID')

    def consume(self, grant_id):
        if not isinstance(grant_id, str):
            return False
        with closing(_connect(self.path)) as conn:
            try:
                conn.execute('INSERT INTO used_grants (grant_id, used_at) VALUES (?, ?)', (grant_id, time.time()))
                return True
            except sqlite3.IntegrityError:
                return False

    def prune(self, older_than):
        """Forget grant IDs used before ``older_than`` (epoch seconds).

        Safe only past the longest grant TTL (``MAX_GRANT_TTL_S`` plus clock skew):
        an expired grant is refused for expiry before the ledger is consulted.
        """
        with closing(_connect(self.path)) as conn:
            return conn.execute('DELETE FROM used_grants WHERE used_at < ?', (older_than,)).rowcount


class SQLiteAuditLog(AuditLog):
    """Persistent ``AuditLog``; same entries, chain and verification."""

    def __init__(self, path):
        super().__init__()
        self.path = str(path)
        with closing(_connect(self.path)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, '
                         'entry_sha256 TEXT NOT NULL)')

    def append(self, event, at):
        if not isinstance(event, dict):
            raise TypeError('audit event must be a dict')
        event = self._snapshot(event)
        with closing(_connect(self.path)) as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                row = conn.execute('SELECT seq, entry_sha256 FROM audit ORDER BY seq DESC LIMIT 1').fetchone()
                seq, prev = (row[0] + 1, row[1]) if row else (0, GENESIS)
                body = {'seq': seq, 'prev_sha256': prev, 'at': at, 'event': event}
                digest = canonical_sha256(body)
                conn.execute('INSERT INTO audit (seq, body, entry_sha256) VALUES (?, ?, ?)',
                             (seq, canonical_json(body), digest))
                conn.execute('COMMIT')
            except BaseException:
                conn.execute('ROLLBACK')
                raise
        return self._snapshot(dict(body, entry_sha256=digest))

    def entries(self):
        with closing(_connect(self.path)) as conn:
            rows = conn.execute('SELECT body, entry_sha256 FROM audit ORDER BY seq').fetchall()
        return [dict(json.loads(body), entry_sha256=digest) for body, digest in rows]

    def head(self):
        with closing(_connect(self.path)) as conn:
            row = conn.execute('SELECT entry_sha256 FROM audit ORDER BY seq DESC LIMIT 1').fetchone()
        return row[0] if row else GENESIS
