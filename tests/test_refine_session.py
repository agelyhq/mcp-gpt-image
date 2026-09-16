"""Scenarios for refine_image's session handling: stale ids, malformed ids, and
answers that carry no image. Every case is driven through the MCP client."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from conftest import error_text, payloads, sdk_error
from openai import BadRequestError, NotFoundError

if TYPE_CHECKING:
    from pathlib import Path

    from conftest import FakeSdk
    from fastmcp import Client


async def _start_session(client: Client, instruction: str = "draw a lighthouse") -> str:
    result = await client.call_tool("refine_image", {"instruction": instruction})
    return payloads(result)["session_id"]


async def test_refine_expired_session_from_not_found(client: Client, fake_sdk: FakeSdk) -> None:
    async with client:
        session_id = await _start_session(client)
        fake_sdk.error = sdk_error(NotFoundError, "Response not found", 404)

        result = await client.call_tool(
            "refine_image",
            {"instruction": "remove the boat", "session_id": session_id},
            raise_on_error=False,
        )

    assert result.is_error
    message = error_text(result)
    assert "expired" in message
    assert "without session_id" in message


async def test_refine_expired_session_from_bad_request(client: Client, fake_sdk: FakeSdk) -> None:
    """A dropped session can surface as a 400 mentioning the previous response."""
    async with client:
        session_id = await _start_session(client)
        fake_sdk.error = sdk_error(
            BadRequestError, "Previous response with id 'resp_x' not found.", 400
        )

        result = await client.call_tool(
            "refine_image",
            {"instruction": "remove the boat", "session_id": session_id},
            raise_on_error=False,
        )

    assert result.is_error
    message = error_text(result)
    assert "expired" in message
    assert "without session_id" in message


async def test_refine_unrelated_bad_request_keeps_the_session_blameless(
    client: Client, fake_sdk: FakeSdk
) -> None:
    async with client:
        session_id = await _start_session(client)
        fake_sdk.error = sdk_error(
            BadRequestError, "Your request was rejected by our content policy", 400
        )

        result = await client.call_tool(
            "refine_image",
            {"instruction": "draw something forbidden", "session_id": session_id},
            raise_on_error=False,
        )

    assert result.is_error
    message = error_text(result)
    assert "content policy" in message
    assert "expired" not in message


async def test_refine_malformed_session_id_never_reaches_the_api(
    client: Client, fake_sdk: FakeSdk
) -> None:
    async with client:
        result = await client.call_tool(
            "refine_image",
            {"instruction": "remove the boat", "session_id": "abc"},
            raise_on_error=False,
        )

    assert result.is_error
    assert "Invalid session_id 'abc'" in error_text(result)
    assert fake_sdk.responses_calls == []


async def test_refine_answer_without_an_image_asks_for_a_rephrase(
    client: Client, fake_sdk: FakeSdk, output_dir: Path
) -> None:
    fake_sdk.output_items = [SimpleNamespace(type="message", content=[])]

    async with client:
        result = await client.call_tool(
            "refine_image", {"instruction": "what do you think of it?"}, raise_on_error=False
        )

    assert result.is_error
    assert "Phrase the instruction" in error_text(result)
    assert list(output_dir.glob("*")) == []


async def test_refine_rejects_images_on_a_running_session(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    """Passing both is a mistake worth naming, not something to silently drop.

    Ignoring the files would return a plausible image built from none of them,
    which reads as success.
    """
    async with client:
        session = await _start_session(client)
        result = await client.call_tool(
            "refine_image",
            {
                "instruction": "add a boat",
                "session_id": session,
                "image_paths": [str(sample_png)],
            },
            raise_on_error=False,
        )

    assert result.is_error
    assert "cannot be combined" in error_text(result)
    # The first turn is the only call that reached the API.
    assert len(fake_sdk.responses_calls) == 1
