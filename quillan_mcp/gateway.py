"""MCP adapters for already initialized, host-owned Python SDK sessions."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import re
from typing import Protocol

from quillan_dreams import DecisionRecord, DecisionRequest, SensitiveText
from quillan_dreams.canonical import canonical_json, canonical_sha256

try:
    import quillan_authz
except ModuleNotFoundError as exc:
    if exc.name != 'quillan_authz':
        raise
    from . import _pending_authz as quillan_authz

ActionProposal = quillan_authz.ActionProposal
ToolDescriptor = quillan_authz.ToolDescriptor
MAX_DISCOVERY_PAGES = 64
_NAME = re.compile(r'[A-Za-z0-9._:/@-]{1,128}')


class MCPSession(Protocol):
    async def list_tools(self, *, cursor: str | None = None): ...
    async def call_tool(self, name: str, *, arguments: dict): ...


@dataclass(frozen=True)
class MCPServer:
    """Pin a host-configured server name, deployment version and session."""
    name: str
    version: str
    session: MCPSession = field(repr=False)

    def __post_init__(self):
        if not all(isinstance(value, str) and _NAME.fullmatch(value)
                   for value in (self.name, self.version)):
            raise ValueError('Expected valid server name and deployment version')


def _snapshot_arguments(arguments):
    if type(arguments) is not dict:
        raise TypeError('MCP arguments must be a JSON object')
    # Freeze the value used for checking and dispatch before any await.
    snapshot = json.loads(canonical_json(arguments))
    if snapshot != arguments:
        raise ValueError('MCP arguments must contain only JSON values and string keys')
    return snapshot


def prepare_action(record: DecisionRecord, tool: ToolDescriptor, arguments: dict) -> ActionProposal:
    """Bind a host-selected tool and arguments to a DREAMS proposal."""
    if not isinstance(record, DecisionRecord) or record.status != 'review_required' or not record.proposal:
        raise ValueError('A DREAMS review_required record with a visible proposal is required')
    if not isinstance(tool, ToolDescriptor):
        raise TypeError('Expected a ToolDescriptor')
    return ActionProposal.for_call(record.request.decision_id, record.record_sha256,
                                   tool, _snapshot_arguments(arguments))


class MCPGateway:
    """Single application entry point for tool calls. Keep instances in the host."""

    def __init__(self, servers, *, verified_effects=(), authorizer=None):
        self._servers = {}
        for server in servers:
            if not isinstance(server, MCPServer) or server.name in self._servers:
                raise ValueError('Expected uniquely named MCP servers')
            self._servers[server.name] = server

        self._effects = {}
        for descriptor in verified_effects:
            if not isinstance(descriptor, ToolDescriptor) or descriptor.effect not in ('read', 'write'):
                raise ValueError('Expected host-verified read or write descriptors')
            key = (descriptor.server, descriptor.tool, descriptor.version, descriptor.input_schema_sha256)
            if key in self._effects:
                raise ValueError('Duplicate verified tool descriptor')
            self._effects[key] = descriptor.effect

        if authorizer is not None and not isinstance(authorizer, getattr(quillan_authz, 'Authorizer', ())):
            raise TypeError('Expected a host-configured quillan_authz.Authorizer')
        self._check = quillan_authz.deny_all if authorizer is None else authorizer.check

    def list_servers(self) -> tuple[str, ...]:
        return tuple(sorted(self._servers))

    async def _discover(self, server):
        tools = {}
        cursors = set()
        cursor = None
        for _ in range(MAX_DISCOVERY_PAGES):
            page = await server.session.list_tools(cursor=cursor)
            for tool in page.tools:
                name, schema = tool.name, tool.inputSchema
                if (not isinstance(name, str) or not _NAME.fullmatch(name) or name in tools or
                        not isinstance(schema, Mapping)):
                    raise ValueError('Invalid or duplicate MCP tool metadata')
                digest = canonical_sha256(_snapshot_arguments(dict(schema)))
                key = (server.name, name, server.version, digest)
                effect = self._effects.get(key, 'external_side_effect')
                tools[name] = ToolDescriptor(server.name, name, server.version, effect, digest)
            cursor = page.nextCursor
            if cursor is None:
                return tools
            if not isinstance(cursor, str) or cursor in cursors:
                raise ValueError('Invalid or repeated MCP discovery cursor')
            cursors.add(cursor)
        raise ValueError('MCP discovery page limit exceeded')

    async def list_tools(self, server: str | None = None) -> tuple[ToolDescriptor, ...]:
        names = self.list_servers() if server is None else (server,)
        descriptors = []
        for name in names:
            tools = await self._discover(self._servers[name])
            descriptors.extend(tools[tool] for tool in sorted(tools))
        return tuple(descriptors)

    async def dispatch(self, record: DecisionRecord, proposal: ActionProposal, arguments: dict, *, grant=None):
        """Check the exact argument snapshot and live descriptor, then make one call."""
        if not isinstance(proposal, ActionProposal) or not isinstance(proposal.tool, ToolDescriptor):
            raise TypeError('Expected an ActionProposal with a ToolDescriptor')
        actual_arguments = _snapshot_arguments(arguments)
        expected = prepare_action(record, proposal.tool, actual_arguments)
        if (proposal.decision_id, proposal.record_sha256) != (expected.decision_id, expected.record_sha256):
            raise PermissionError('MCP proposal does not bind to this DREAMS record')

        server = self._servers.get(proposal.tool.server)
        if server is None:
            raise PermissionError('Unknown MCP server')
        live_tool = (await self._discover(server)).get(proposal.tool.tool)
        try:
            decision = self._check(proposal, actual_arguments, live_tool, grant)
        except Exception:
            raise PermissionError('MCP tool authorization failed') from None
        if not isinstance(decision, quillan_authz.AuthzDecision) or decision.allowed is not True:
            raise PermissionError('MCP tool authorization denied')
        if proposal != expected or live_tool != proposal.tool:
            raise PermissionError('MCP arguments or live tool differ from the proposal')
        return await server.session.call_tool(live_tool.tool, arguments=actual_arguments)


async def collect_evidence(gateway: MCPGateway, request: DecisionRequest, record: DecisionRecord,
                           proposal: ActionProposal, arguments: dict, *, grant=None) -> DecisionRequest:
    """Attach bounded MCP text or structured results as sensitive follow-up evidence."""
    if (not isinstance(request, DecisionRequest) or not isinstance(record, DecisionRecord) or
            request.decision_id != record.request.decision_id):
        raise ValueError('Evidence must be for the same DREAMS decision')
    if (not isinstance(proposal, ActionProposal) or not isinstance(proposal.tool, ToolDescriptor) or
            proposal.tool.effect != 'read'):
        raise PermissionError('MCP evidence collection requires a verified read tool')
    if len(request.evidence) >= 16:
        raise ValueError('DREAMS evidence limit already reached')

    result = await gateway.dispatch(record, proposal, arguments, grant=grant)
    if result.isError is not False:
        raise ValueError('MCP tool returned an error')
    if result.structuredContent is not None:
        items = (canonical_json(result.structuredContent),)
    else:
        items = tuple(block.text for block in result.content if block.type == 'text')
    if not items:
        raise ValueError('MCP tool returned no text or structured evidence')
    try:
        return replace(request, evidence=(*request.evidence, *(SensitiveText(item) for item in items)))
    except ValueError:
        return _chunk_evidence(request, '\n'.join(items))


def _chunk_evidence(request, text):
    """Keep the longest prefix fitting both item and serialized request limits."""
    digest = sha256(text.encode('utf-8')).hexdigest()
    metadata = f'[MCP original_chars={len(text)} sha256={digest}]'
    slots = 16 - len(request.evidence)

    def candidate(length):
        header = metadata + (' [truncated]' if length < len(text) else '')
        chunks = [header + ' ' + text[:min(length, 1023 - len(header))]]
        consumed = len(chunks[0]) - len(header) - 1
        for start in range(consumed, length, 1020):
            chunks.append('MCP ' + text[start:min(start + 1020, length)])
        return replace(request, evidence=(*request.evidence, *(SensitiveText(chunk) for chunk in chunks)))

    low, high = 0, min(len(text), slots * 1024)
    if high == len(text):
        try:
            return candidate(high)
        except ValueError:
            high -= 1
    best = candidate(0)
    while low <= high:
        mid = (low + high) // 2
        try:
            best = candidate(mid)
        except ValueError:
            high = mid - 1
        else:
            low = mid + 1
    return best
