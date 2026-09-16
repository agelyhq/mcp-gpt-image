"""Scenarios for the server surface itself: which tools exist and what they accept.

The schema is the validation: a value outside an enum is refused by the client's
own MCP library before this server, or the API, sees it. These tests pin what the
three schemas advertise so a drift in a Literal shows up here first.
"""

from __future__ import annotations

import importlib
import re
import sys
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest
from conftest import FLARE, FLARE_SNAPSHOT, SNAPSHOT, SUNBURST, make_settings
from fastmcp import FastMCP
from pydantic import ValidationError

from gpt_image_mcp import tools
from gpt_image_mcp.server import create_server
from gpt_image_mcp.tools import register_all_tools

if TYPE_CHECKING:
    from pathlib import Path

    from conftest import FakeSdk
    from fastmcp import Client

EXPECTED_TOOLS = {"generate_image", "edit_image", "refine_image"}
IMAGE_TOOLS = ("generate_image", "edit_image")
QUALITIES = ["auto", "low", "medium", "high", "xhigh", "max"]
BACKGROUNDS = ["auto", "opaque", "transparent"]


async def _schemas(client: Client) -> dict[str, dict[str, Any]]:
    async with client:
        listed = await client.list_tools()
    return {tool.name: tool.inputSchema["properties"] for tool in listed}


async def test_server_exposes_exactly_three_tools(client: Client) -> None:
    async with client:
        listed = await client.list_tools()

    assert {tool.name for tool in listed} == EXPECTED_TOOLS


async def test_server_every_tool_offers_the_two_variants_with_flare_as_default(
    client: Client,
) -> None:
    """The variant is a per-call choice on all three tools, never an env var."""
    schemas = await _schemas(client)

    for name in EXPECTED_TOOLS:
        model = schemas[name]["model"]
        assert model["enum"] == [FLARE, SUNBURST], name
        assert model["default"] == FLARE, name
        assert "cost the same" in model["description"], name


async def test_server_every_tool_offers_the_six_quality_levels(client: Client) -> None:
    schemas = await _schemas(client)

    for name in EXPECTED_TOOLS:
        assert schemas[name]["quality"]["enum"] == QUALITIES, name
        assert schemas[name]["quality"]["default"] == "auto", name


async def test_server_image_tools_offer_transparent_background(client: Client) -> None:
    """Measured 2026-09-16: gpt-image-2.5 returns a real alpha channel."""
    schemas = await _schemas(client)

    for name in IMAGE_TOOLS:
        assert schemas[name]["background"]["enum"] == BACKGROUNDS, name
    assert "background" not in schemas["refine_image"]


async def test_server_image_tools_offer_moderation(client: Client) -> None:
    """The edits endpoint accepts moderation on gpt-image-2.5, so both tools expose it."""
    schemas = await _schemas(client)

    for name in IMAGE_TOOLS:
        assert schemas[name]["moderation"]["enum"] == ["auto", "low"], name
        assert schemas[name]["moderation"]["default"] == "auto", name
    assert "moderation" not in schemas["refine_image"]


async def test_server_surface_names_only_the_current_model_line(client: Client) -> None:
    """Every model id a client can read off the surface belongs to gpt-image-2.5."""
    async with client:
        listed = await client.list_tools()

    for tool in listed:
        mentions = re.findall(r"gpt-image-\d[\w.-]*", f"{tool.description} {tool.inputSchema}")
        assert mentions, tool.name
        assert all(mention.startswith("gpt-image-2.5") for mention in mentions), tool.name


async def test_server_applies_each_configured_timeout_to_its_adapter(
    output_dir: Path, fake_sdk: FakeSdk
) -> None:
    """Both adapters share one client, so the timeouts must be applied per adapter.

    A shared client with a single timeout would silently give refinement the image
    budget, which is the shorter of the two whenever they are configured apart.
    """
    settings = make_settings(output_dir, gpt_image_timeout=111, gpt_image_refine_timeout=222)

    create_server(settings, sdk=fake_sdk.client)

    assert fake_sdk.timeouts == [111, 222]


@pytest.mark.parametrize(
    "snapshot",
    [
        "latest",
        # A whole model id, the mistake the variable's name invites.
        FLARE_SNAPSHOT,
        # A `$` anchor under Python's re would accept this; pydantic's engine
        # stops at the end of the text, and this case pins that it keeps doing so.
        f"{SNAPSHOT}\n",
    ],
)
def test_server_refuses_to_start_on_a_malformed_snapshot(output_dir: Path, snapshot: str) -> None:
    """A snapshot that is not a date would 404 every call, so Settings refuses it.

    The failure is at construction, before create_server, which is what makes the
    server exit at startup rather than survive until the first tool runs.
    """
    with pytest.raises(ValidationError) as caught:
        make_settings(output_dir, gpt_image_snapshot=snapshot)

    errors = caught.value.errors()
    assert [error["loc"] for error in errors] == [("gpt_image_snapshot",)]
    assert errors[0]["type"] == "string_pattern_mismatch"
    assert errors[0]["input"] == snapshot


def test_server_starts_on_a_dated_snapshot(output_dir: Path) -> None:
    """The one shape the pattern accepts survives construction untouched."""
    assert make_settings(output_dir, gpt_image_snapshot=SNAPSHOT).snapshot == SNAPSHOT


async def test_server_registry_rejects_a_module_without_register(tmp_path: Path) -> None:
    """A file dropped in the tools package must register itself or fail at startup."""
    (tmp_path / "probe_not_a_tool.py").write_text('"""A module that forgot to register."""\n')
    importlib.invalidate_caches()
    tools.__path__.append(str(tmp_path))

    try:
        with pytest.raises(RuntimeError, match="has no register"):
            register_all_tools(FastMCP(name="probe"), MagicMock())
    finally:
        tools.__path__.remove(str(tmp_path))
        sys.modules.pop("gpt_image_mcp.tools.probe_not_a_tool", None)
        importlib.invalidate_caches()
