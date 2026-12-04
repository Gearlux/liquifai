# An MCP server every LLM client can call

`liquifai.mcp.LLMSafeMCPServer` is the MCP SDK's `MCPServer` with two corrections for a server that offers tools.
It needs the extra:

```bash
pip install "liquifai[mcp]"
```

```python
from typing import Any, Dict, Optional

from liquifai.mcp import LLMSafeMCPServer
from pydantic import BaseModel


class Settings(BaseModel):
    level: float = 0.5
    name: Optional[str] = None


server = LLMSafeMCPServer("demo", instructions="What the client tells its model about this server.")


@server.tool()
def tune(settings: Settings) -> Dict[str, Any]:
    """Answer the level it was handed."""
    return {"level": settings.level}


if __name__ == "__main__":
    server.run()
```

Everything else is the SDK's: `@server.tool()`, `server.run()`, the transports.

## What it changes

**The advertised schemas.** A tool argument typed with a pydantic model is advertised with `$ref` / `$defs`, and an
`Optional[...]` with `anyOf`. A strict function-calling client — an OpenAPI-3.0 subset — refuses such a tool
outright. `LLMSafeMCPServer` passes every advertised `input_schema` and `output_schema` through
`confluid.sanitize_schema`: references are written out, a nullable `anyOf` is collapsed, unsupported keywords are
dropped. A call is still validated against the original model, so the rewrite never widens what a tool accepts.

**The announced capabilities.** The SDK announces resources and prompts whether a server has any or not. A client
then asks for the resource list, gets an empty answer, and some models read that as "not connected" and never call
a tool. `LLMSafeMCPServer` withdraws those capabilities: it announces tools only.

## Rules for a module that registers tools

- No `from __future__ import annotations`: the SDK reads the live annotation objects to build each argument schema.
- Register tools only. A server that needs resources or prompts uses the SDK's `MCPServer` directly.
