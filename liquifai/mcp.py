"""An MCP server whose tools every LLM client can call — ``liquifai[mcp]``.

:class:`LLMSafeMCPServer` is the MCP SDK's ``MCPServer`` with two corrections a tools-only server needs:

* every ADVERTISED tool schema is rewritten to the subset LLM function-calling APIs accept
  (``confluid.sanitize_schema``: references inlined, nullable ``anyOf`` collapsed, unsupported keywords dropped);
* the resources and prompts capabilities the SDK announces unconditionally are withdrawn.

The module needs the ``mcp`` package (SDK 2.x), which only the ``mcp`` extra installs; ``import liquifai`` never
reaches it.

NOTE: no ``from __future__ import annotations`` — the SDK reads live annotation objects to build each tool's
argument schema, in this module and in every module that registers a tool.
"""

from typing import Any, List

import mcp.types as mcp_types
from confluid import sanitize_schema
from mcp.server.mcpserver import MCPServer
from mcp.types import Tool as MCPTool


class LLMSafeMCPServer(MCPServer):
    """An ``MCPServer`` that advertises every tool schema in the subset LLM function-calling APIs accept, and
    advertises tools ONLY.

    A pydantic-derived tool schema uses ``$ref`` / ``$defs`` (one per nested model) and ``anyOf`` (for
    ``Optional[...]``). Some clients tolerate those; a strict one — an OpenAPI-3.0 function-calling subset with no
    ``$ref`` — cannot call the tool at all. Only the ADVERTISED schema is rewritten: a real call is still validated
    against the original argument model, so the rewrite never relaxes what a tool accepts.

    It also drops the request handlers a tools-only server never implements, so the capabilities it announces match
    reality: the SDK advertises resources and prompts unconditionally, which baits a client into ``resources/list``,
    and some models read the empty answer as "server not connected" and never call a tool.
    """

    _UNIMPLEMENTED_REQUESTS = (
        mcp_types.ListResourcesRequest,
        mcp_types.ListResourceTemplatesRequest,
        mcp_types.ReadResourceRequest,
        mcp_types.SubscribeRequest,
        mcp_types.UnsubscribeRequest,
        mcp_types.ListPromptsRequest,
        mcp_types.GetPromptRequest,
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:  # the SDK's MCPServer arguments, unchanged
        super().__init__(*args, **kwargs)
        # The low-level registry is keyed by METHOD NAME ("resources/list") and has no public removal call. The name
        # is derived from each request model's own `method` default, so the tuple above is the one source.
        for request_type in self._UNIMPLEMENTED_REQUESTS:
            method = request_type.model_fields["method"].default
            self._lowlevel_server._request_handlers.pop(method, None)

    async def list_tools(self) -> List[MCPTool]:
        tools = await super().list_tools()
        for tool in tools:
            tool.input_schema = sanitize_schema(tool.input_schema)
            if tool.output_schema is not None:
                tool.output_schema = sanitize_schema(tool.output_schema)
        return tools


__all__ = ["LLMSafeMCPServer"]
