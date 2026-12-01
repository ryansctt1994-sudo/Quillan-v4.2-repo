"""Append-only, hash-chained audit log of authorization events.

Entries carry hashes, names and reason codes only, never tool arguments.
A hash chain detects edits, reordering and truncation from the middle; it
does not stop someone with write access from rebuilding the whole chain.
Anchor the head hash externally, or sign it, for that.
"""
import json
import threading

from .contracts import canonical_json, canonical_sha256

GENESIS = '0' * 64


class AuditLog:
    def __init__(self):
        self._entries = []
        self._lock = threading.Lock()

    @staticmethod
    def _snapshot(value):
        # Deep, JSON-only copy: callers never share mutable state with stored entries.
        return json.loads(canonical_json(value))

    def append(self, event, at):
        """Store an independent snapshot of ``event`` and return an independent copy of the entry."""
        if not isinstance(event, dict):
            raise TypeError('audit event must be a dict')
        event = self._snapshot(event)
        with self._lock:
            prev = self._entries[-1]['entry_sha256'] if self._entries else GENESIS
            body = {'seq': len(self._entries), 'prev_sha256': prev, 'at': at, 'event': event}
            entry = dict(body, entry_sha256=canonical_sha256(body))
            self._entries.append(entry)
            return self._snapshot(entry)

    def entries(self):
        with self._lock:
            return self._snapshot(self._entries)

    def head(self):
        with self._lock:
            return self._entries[-1]['entry_sha256'] if self._entries else GENESIS

    @staticmethod
    def verify(entries):
        """Return (ok, index_of_first_bad_entry_or_None)."""
        prev = GENESIS
        for i, e in enumerate(entries):
            body = {k: e.get(k) for k in ('seq', 'prev_sha256', 'at', 'event')}
            if (set(e) != set(body) | {'entry_sha256'} or e['seq'] != i or e['prev_sha256'] != prev
                    or canonical_sha256(body) != e['entry_sha256']):
                return False, i
            prev = e['entry_sha256']
        return True, None
