from dataclasses import replace
from types import SimpleNamespace
import unittest
from importlib.metadata import PackageNotFoundError, version

from quillan_dreams import DecisionRecord, DecisionRequest, RunPolicy, SensitiveText, run_decision
from quillan_dreams.canonical import canonical_sha256
from quillan_inference import BackendRegistry, InferenceResponse, ModelIdentity, SyntheticBackend
from quillan_mcp import MCPGateway, MCPServer, ToolDescriptor, collect_evidence, prepare_action

try:
    from quillan_authz import Authorizer, Policy, Rule, canonical_sha256 as authz_sha256
except ModuleNotFoundError:
    Authorizer = None

try:
    sdk_version = version('mcp')
except PackageNotFoundError:
    FastMCP = None
else:
    major, minor = map(int, sdk_version.split('.')[:2])
    if major != 1 or minor < 30:
        raise RuntimeError(f'Expected mcp>=1.30,<2, found {sdk_version}')
    from mcp.server.fastmcp import FastMCP
    from mcp.shared.memory import create_connected_server_and_client_session


SCHEMA = {'type': 'object'}
PIN = ToolDescriptor('docs', 'catalog', 'v1', 'read', canonical_sha256(SCHEMA))
ARGS = {'query': '計画'}
REQUEST = DecisionRequest('case-1', 'Find build docs', ('Reproducible',))
RECORD = DecisionRecord(REQUEST, RunPolicy('test'), 'review_required', (), 'Read the docs.')


def tool(name, schema=SCHEMA):
    return SimpleNamespace(name=name, inputSchema=schema, annotations={'readOnlyHint': True})


class ScriptedSession:
    def __init__(self):
        self.calls = []
        self.pages = []
        self.schema = SCHEMA
        self.repeat_cursor = False

    async def list_tools(self, *, cursor=None):
        self.pages.append(cursor)
        if cursor is None:
            return SimpleNamespace(tools=[tool('catalog', self.schema)], nextCursor='page2')
        if self.repeat_cursor:
            return SimpleNamespace(tools=[], nextCursor='page2')
        return SimpleNamespace(tools=[tool('unverified')], nextCursor=None)

    async def call_tool(self, name, *, arguments):
        self.calls.append((name, arguments))
        return SimpleNamespace(isError=False, structuredContent={'private': 'build notes'}, content=[])


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = ScriptedSession()
        self.server = MCPServer('docs', 'v1', self.session)
        self.gateway = MCPGateway([self.server], verified_effects=[PIN])

    async def test_discovery_is_paginated_and_ignores_server_read_only_claims(self):
        self.assertEqual(self.gateway.list_servers(), ('docs',))
        read, unknown = await self.gateway.list_tools()
        self.assertEqual(read, PIN)
        self.assertEqual(unknown.effect, 'external_side_effect')
        self.assertEqual(self.session.pages, [None, 'page2'])
        self.assertEqual(self.session.calls, [])
        self.session.schema = {'type': 'object', 'properties': {'other': {'type': 'string'}}}
        self.assertEqual((await self.gateway.list_tools('docs'))[0].effect, 'external_side_effect')

    async def test_discovery_rejects_cursor_loops(self):
        self.session.repeat_cursor = True
        with self.assertRaisesRegex(ValueError, 'cursor'):
            await self.gateway.list_tools()
        self.assertEqual(self.session.calls, [])

    async def test_unconfigured_dispatch_always_denies(self):
        proposal = prepare_action(RECORD, PIN, ARGS)
        with self.assertRaises(PermissionError):
            await self.gateway.dispatch(RECORD, proposal, ARGS, grant='APPROVED')
        self.assertEqual(proposal.arguments_sha256, canonical_sha256(ARGS))
        self.assertEqual(proposal.record_sha256, RECORD.record_sha256)
        self.assertEqual(self.session.calls, [])

    async def test_record_mismatch_and_unknown_evidence_are_refused(self):
        proposal = prepare_action(RECORD, PIN, ARGS)
        with self.assertRaisesRegex(PermissionError, 'does not bind'):
            await self.gateway.dispatch(replace(RECORD, proposal='Another decision'), proposal, ARGS)
        _, unknown = await self.gateway.list_tools()
        with self.assertRaisesRegex(PermissionError, 'verified read'):
            await collect_evidence(self.gateway, REQUEST, RECORD, prepare_action(RECORD, unknown, ARGS), ARGS)
        self.assertEqual(self.session.calls, [])

    async def test_unknown_dispatch_server_is_denied(self):
        descriptor = replace(PIN, server='missing')
        with self.assertRaisesRegex(PermissionError, 'Unknown MCP server'):
            await self.gateway.dispatch(RECORD, prepare_action(RECORD, descriptor, ARGS), ARGS)
        self.assertEqual(self.session.calls, [])

    async def test_large_evidence_is_bounded_and_hashed(self):
        from hashlib import sha256
        from unittest.mock import AsyncMock
        proposal = prepare_action(RECORD, PIN, ARGS)
        for size in (2048, 20000):
            original = '計' * size
            result = SimpleNamespace(isError=False, structuredContent=None,
                                     content=[SimpleNamespace(type='text', text=original)])
            gateway = SimpleNamespace(dispatch=AsyncMock(return_value=result))
            request = await collect_evidence(gateway, REQUEST, RECORD, proposal, ARGS)
            chunks = [item.text for item in request.evidence]
            self.assertTrue(all(len(chunk) <= 1024 for chunk in chunks))
            self.assertIn(f'original_chars={size}', chunks[0])
            self.assertIn(sha256(original.encode()).hexdigest(), chunks[0])
            self.assertEqual('[truncated]' in chunks[0], size == 20000)
            if size == 2048:
                self.assertEqual(sum(chunk.count('計') for chunk in chunks), size)

    def test_preparation_requires_review_and_exact_json_arguments(self):
        for record in (replace(RECORD, status='diagnostic_only'), replace(RECORD, proposal=None)):
            with self.assertRaises(ValueError):
                prepare_action(record, PIN, ARGS)
        for args in ({'x': (1, 2)}, {'x': {1: 'non-string key'}}, {'x': float('nan')}):
            with self.assertRaises(ValueError):
                prepare_action(RECORD, PIN, args)


@unittest.skipUnless(Authorizer is not None, 'requires PR #10')
class AuthorizedGatewayTests(unittest.IsolatedAsyncioTestCase):
    def test_hash_equivalence(self):
        from quillan_dreams._canonical_fallback import canonical_sha256 as standalone
        for value in ('計画', {'items': [[1, 'é'], None]}):
            self.assertEqual(standalone(value), authz_sha256(value))
        for value in (float('nan'), {1: 'a'}, {'items': [{1: 'a'}]}):
            for digest in (standalone, authz_sha256):
                with self.assertRaises(ValueError):
                    digest(value)

    async def test_exact_grant_swaps_live_drift_and_replay(self):
        payload = RECORD.to_dict()
        digest = payload.pop('record_sha256')
        self.assertEqual(digest, authz_sha256(payload))
        session = ScriptedSession()
        authz = Authorizer(b't' * 32, Policy('v1', (Rule('docs', 'catalog', 'read'),), ('tester',)))
        gateway = MCPGateway([MCPServer('docs', 'v1', session)], verified_effects=[PIN], authorizer=authz)
        proposal = prepare_action(RECORD, PIN, ARGS)
        grant = authz.issue(proposal, 'tester')

        with self.assertRaises(PermissionError):
            await gateway.dispatch(RECORD, proposal, {'query': 'swapped'}, grant=grant)
        session.schema = {'type': 'object', 'properties': {'other': {'type': 'string'}}}
        with self.assertRaises(PermissionError):
            await gateway.dispatch(RECORD, proposal, ARGS, grant=grant)
        session.schema = SCHEMA
        next_request = await collect_evidence(gateway, REQUEST, RECORD, proposal, ARGS, grant=grant)
        self.assertEqual(next_request.evidence, (SensitiveText('{"private":"build notes"}'),))
        with self.assertRaises(PermissionError):
            await gateway.dispatch(RECORD, proposal, ARGS, grant=grant)
        self.assertEqual(session.calls, [('catalog', ARGS)])
        self.assertEqual([entry['event']['reason'] for entry in authz.audit.entries()[1:]],
                         ['arguments_mismatch', 'tool_changed', 'allowed_by_grant', 'grant_replayed'])

    @unittest.skipUnless(FastMCP is not None, 'requires an MCP Python SDK')
    async def test_in_memory_mcp_evidence_uses_dreams_disclosure(self):
        mcp = FastMCP('docs')

        @mcp.tool()
        def lookup(query: str) -> dict:
            return {'query': query, 'note': 'private build notes'}

        authz = Authorizer(b't' * 32, Policy('v1', (Rule('docs', 'lookup', 'read', auto=True),), ()))
        async with create_connected_server_and_client_session(mcp) as session:
            server = MCPServer('docs', 'v1', session)
            descriptor, = await MCPGateway([server]).list_tools()
            pinned_read = replace(descriptor, effect='read')
            gateway = MCPGateway([server], verified_effects=[pinned_read], authorizer=authz)
            proposal = prepare_action(RECORD, pinned_read, ARGS)
            request = await collect_evidence(gateway, REQUEST, RECORD, proposal, ARGS)

        prompts = []

        class ExternalBackend(SyntheticBackend):
            def identity(self):
                return ModelIdentity('test', 'scripted', 'none', 'external')

            def generate(self, request, deadline):
                prompts.append(request.prompt)
                return InferenceResponse(request.request_id, 'Advisory text.', self.identity(),
                                         len(request.prompt), 5, 'length')

        registry = BackendRegistry()
        registry.register('test', ExternalBackend(max_context_tokens=8192, max_new_tokens=32))
        result = run_decision(registry, request, RunPolicy('test', allow_external=True, max_new_tokens=32,
                                                           sensitive_roles=('evidence',)))
        self.assertEqual(result.status, 'review_required')
        self.assertEqual([i for i, prompt in enumerate(prompts) if 'private build notes' in prompt], [1])
        self.assertEqual(result.request.evidence, ('[redacted]',))


if __name__ == '__main__':
    unittest.main()
