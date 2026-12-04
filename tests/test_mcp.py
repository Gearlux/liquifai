"""``liquifai.mcp.LLMSafeMCPServer``: tool schemas every LLM client accepts, and tools only.

NOTE: no ``from __future__ import annotations`` — the SDK reads the live annotations of the tools below.
"""

import asyncio
import json
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp.server.lowlevel.server import NotificationOptions
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from liquifai.mcp import LLMSafeMCPServer

#: What a strict function-calling client refuses in a schema.
FORBIDDEN = ('"$ref"', '"$defs"', '"definitions"', '"const"', '"additionalProperties"')


class Inner(BaseModel):
    """A nested model: pydantic spells it as a ``$ref`` into ``$defs``."""

    level: float = 0.5
    name: Optional[str] = None


class Settings(BaseModel):
    """A typed tool argument holding a nested model."""

    inner: Inner = Inner()
    steps: List[int] = []


def _server(kind: type = LLMSafeMCPServer) -> Any:  # an MCPServer of ``kind`` with one typed tool
    server = kind("demo", instructions="a demo")

    @server.tool()
    def tune(settings: Settings, label: Optional[str] = None) -> Dict[str, Any]:
        """Answer the settings it was handed."""
        return {"level": settings.inner.level, "label": label}

    return server


def _schema(server: Any) -> Dict[str, Any]:
    (tool,) = asyncio.run(server.list_tools())
    return dict(tool.input_schema)


def test_the_plain_sdk_server_advertises_what_a_strict_client_refuses() -> None:
    # the measurement the class answers: without it the nested model is a $ref
    assert '"$ref"' in json.dumps(_schema(_server(MCPServer)))


def test_every_advertised_schema_is_in_the_accepted_subset() -> None:
    blob = json.dumps(_schema(_server()))
    assert not [word for word in FORBIDDEN if word in blob]


def test_the_arguments_are_still_there_after_the_rewrite() -> None:
    schema = _schema(_server())
    assert set(schema["properties"]) == {"settings", "label"}
    assert set(schema["properties"]["settings"]["properties"]) == {"inner", "steps"}
    assert set(schema["properties"]["settings"]["properties"]["inner"]["properties"]) == {"level", "name"}


def test_a_call_is_still_validated_against_the_real_model() -> None:
    server = _server()
    answer = asyncio.run(server.call_tool("tune", {"settings": {"inner": {"level": 0.9}}, "label": "x"}))
    assert answer.structured_content == {"result": {"level": 0.9, "label": "x"}}


def test_it_advertises_tools_only() -> None:
    capabilities = _server()._lowlevel_server.get_capabilities(NotificationOptions(), {})
    assert capabilities.tools is not None
    assert capabilities.resources is None
    assert capabilities.prompts is None


def test_importing_liquifai_does_not_import_the_sdk() -> None:
    code = "import sys, liquifai; assert not [m for m in sys.modules if m == 'mcp' or m.startswith('mcp.')]"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_the_sdk_is_the_mcp_extra_never_a_dependency() -> None:
    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())["project"]
    assert project["optional-dependencies"]["mcp"] == ["mcp>=2.0"]
    assert not [line for line in project["dependencies"] if line.startswith("mcp")]
