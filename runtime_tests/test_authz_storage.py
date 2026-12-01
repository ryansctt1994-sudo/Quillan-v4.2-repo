import json
import multiprocessing as mp
import sqlite3
import tempfile
import unittest
from pathlib import Path

from quillan_authz import ActionProposal, AuditLog, Authorizer, Policy, Reason, Rule, ToolDescriptor, canonical_sha256
from quillan_authz.storage import SQLiteAuditLog, SQLiteNonceLedger

KEY = bytes(range(32))
SCHEMA = canonical_sha256({'type': 'object'})
WRITE = ToolDescriptor('files', 'write_file', '1.0', 'write', SCHEMA)
POLICY = Policy('p1', (Rule('files', 'write_file', 'write'),), ('alice',))
ARGS = {'path': 'a.txt'}


def _consume(args):
    path, grant_id = args
    return SQLiteNonceLedger(path).consume(grant_id)


def _append_many(args):
    path, worker, n = args
    log = SQLiteAuditLog(path)
    for i in range(n):
        log.append({'type': 'w', 'worker': worker, 'i': i}, float(i))
    return n


class Clock:
    t = 1_000_000.0

    def __call__(self):
        return self.t


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def authorizer(self):
        return Authorizer(KEY, POLICY, ledger=SQLiteNonceLedger(self.dir / 'ledger.db'),
                          audit=SQLiteAuditLog(self.dir / 'audit.db'), clock=Clock())

    def test_grant_cannot_be_replayed_after_restart(self):
        proposal = ActionProposal.for_call('d-1', canonical_sha256({'r': 1}), WRITE, ARGS)
        first = self.authorizer()
        grant = first.issue(proposal, 'alice')
        self.assertTrue(first.check(proposal, ARGS, WRITE, grant).allowed)
        del first  # simulate a process restart: nothing survives but the files
        second = self.authorizer()
        d = second.check(proposal, ARGS, WRITE, grant)
        self.assertEqual((d.allowed, d.reason), (False, Reason.GRANT_REPLAYED))
        entries = second.audit.entries()
        self.assertEqual([e['event'].get('reason') for e in entries], [None, 'allowed_by_grant', 'grant_replayed'])
        self.assertEqual(AuditLog.verify(entries), (True, None))
        self.assertEqual(second.audit.head(), entries[-1]['entry_sha256'])

    def test_exactly_once_across_processes(self):
        path = str(self.dir / 'ledger.db')
        SQLiteNonceLedger(path)
        ctx = mp.get_context('spawn')
        with ctx.Pool(8) as pool:
            results = pool.map(_consume, [(path, 'f' * 32)] * 32)
        self.assertEqual(results.count(True), 1)
        self.assertFalse(SQLiteNonceLedger(path).consume('f' * 32))
        self.assertFalse(SQLiteNonceLedger(path).consume(None))

    def test_concurrent_writers_produce_one_valid_chain(self):
        path = str(self.dir / 'audit.db')
        SQLiteAuditLog(path)
        ctx = mp.get_context('spawn')
        with ctx.Pool(4) as pool:
            self.assertEqual(sum(pool.map(_append_many, [(path, w, 25) for w in range(4)])), 100)
        entries = SQLiteAuditLog(path).entries()
        self.assertEqual([e['seq'] for e in entries], list(range(100)))
        self.assertEqual(AuditLog.verify(entries), (True, None))
        per_worker = {w: [e['event']['i'] for e in entries if e['event']['worker'] == w] for w in range(4)}
        self.assertTrue(all(v == list(range(25)) for v in per_worker.values()))

    def test_tampering_with_the_database_is_detected(self):
        path = self.dir / 'audit.db'
        log = SQLiteAuditLog(path)
        for i in range(3):
            log.append({'type': 'check', 'reason': 'grant_required', 'i': i}, float(i))
        with sqlite3.connect(path) as conn:
            body = json.loads(conn.execute('SELECT body FROM audit WHERE seq=1').fetchone()[0])
            body['event']['reason'] = 'allowed_by_grant'
            conn.execute('UPDATE audit SET body=? WHERE seq=1', (json.dumps(body),))
        self.assertEqual(AuditLog.verify(SQLiteAuditLog(path).entries()), (False, 1))
        with sqlite3.connect(path) as conn:
            conn.execute('DELETE FROM audit WHERE seq=0')
        self.assertEqual(AuditLog.verify(SQLiteAuditLog(path).entries())[0], False)

    def test_snapshots_are_independent_and_bad_events_rejected(self):
        log = SQLiteAuditLog(self.dir / 'audit.db')
        event = {'type': 'x', 'nested': {'n': 1}}
        returned = log.append(event, 1.0)
        event['nested']['n'] = 2
        returned['event']['nested']['n'] = 3
        self.assertEqual(log.entries()[0]['event'], {'type': 'x', 'nested': {'n': 1}})
        with self.assertRaises(ValueError):
            log.append({'bad': float('nan')}, 2.0)
        with self.assertRaises(TypeError):
            log.append('not a dict', 2.0)
        self.assertEqual(len(log.entries()), 1)
        self.assertEqual(AuditLog.verify(log.entries()), (True, None))

    def test_prune_forgets_only_old_ids(self):
        ledger = SQLiteNonceLedger(self.dir / 'ledger.db')
        self.assertTrue(ledger.consume('a' * 32))
        self.assertEqual(ledger.prune(older_than=0), 0)
        self.assertFalse(ledger.consume('a' * 32))
        self.assertEqual(ledger.prune(older_than=float('inf')), 1)
        self.assertTrue(ledger.consume('a' * 32))


if __name__ == '__main__':
    unittest.main()
