"""Host-owned MCP discovery, evidence collection and authorized dispatch."""
from .gateway import (ActionProposal, MCPGateway, MCPServer, ToolDescriptor, collect_evidence,
                      prepare_action)

__all__ = ['ActionProposal', 'MCPGateway', 'MCPServer', 'ToolDescriptor', 'collect_evidence',
           'prepare_action']
