"""Durable, multi-process storage for the authorizer (SQLite, standard library only).

``SQLiteNonceLedger`` makes single-use grants survive restarts and hold across
processes: consumption is one atomic INSERT on a primary key.
``SQLiteAuditLog`` keeps the same hash chain as ``AuditLog``; each append reads
the head and inserts the next entry inside one IMMEDIATE transaction, so
concurrent writers from several processes still produce one valid chain.

The audit log verifies persisted rows on load, read and append. A trusted external
checkpoint (entry count, digest) additionally binds a prefix. A local chain alone
cannot detect coherent rewrite or tail rollback; retain checkpoints independently.
"""
import json
import re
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


class AuditIntegrityError(RuntimeError):
    """Persisted audit history is invalid or disagrees with a trusted checkpoint."""


class SQLiteAuditLog(AuditLog):
    """Verify persisted history before use, including within append transactions.

    The optional checkpoint is a trusted host-supplied (count, head) tuple from
    separate custody. It binds the prefix, allowing later valid appends. This
    does not protect suffixes newer than the checkpoint or the nonce ledger.
    """

    def __init__(self, path, *, checkpoint=None):
        super().__init__()
        self.path = str(path)
        if checkpoint is not None:
            if (not isinstance(checkpoint, tuple) or len(checkpoint) != 2
                    or type(checkpoint[0]) is not int or checkpoint[0] < 0
                    or not isinstance(checkpoint[1], str)
                    or re.fullmatch(r'[0-9a-f]{64}', checkpoint[1]) is None
                    or (checkpoint[0] == 0 and checkpoint[1] != GENESIS)):
                raise ValueError('invalid trusted audit checkpoint')
        self._checkpoint = checkpoint
        with closing(_connect(self.path)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, '
                         'entry_sha256 TEXT NOT NULL)')
            self._verified_entries(conn)

    def _verified_entries(self, conn):
        rows = conn.execute('SELECT seq, body, entry_sha256 FROM audit ORDER BY seq').fetchall()
        entries = []
        try:
            for index, (seq, raw, digest) in enumerate(rows):
                body = json.loads(raw)
                if (not isinstance(body, dict) or set(body) != {'seq', 'prev_sha256', 'at', 'event'}
                        or type(body['seq']) is not int or body['seq'] != index or seq != index
                        or not isinstance(body['event'], dict) or canonical_json(body) != raw):
                    raise AuditIntegrityError(f'invalid audit row {index}')
                entries.append(dict(body, entry_sha256=digest))
            ok, index = AuditLog.verify(entries)
            if not ok:
                raise AuditIntegrityError(f'invalid audit chain at row {index}')
        except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError) as exc:
            raise AuditIntegrityError('invalid persisted audit encoding') from exc
        if self._checkpoint is not None:
            count, digest = self._checkpoint
            if len(entries) < count or (count and entries[count - 1]['entry_sha256'] != digest):
                raise AuditIntegrityError('audit history conflicts with trusted checkpoint')
        return entries

    def append(self, event, at):
        if not isinstance(event, dict):
            raise TypeError('audit event must be a dict')
        event = self._snapshot(event)
        with closing(_connect(self.path)) as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                entries = self._verified_entries(conn)
                seq = len(entries)
                prev = entries[-1]['entry_sha256'] if entries else GENESIS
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
            return self._verified_entries(conn)

    def checkpoint(self):
        """Return a consistent (count, head) snapshot for external retention."""
        entries = self.entries()
        return len(entries), entries[-1]['entry_sha256'] if entries else GENESIS

    def head(self):
        return self.checkpoint()[1]
