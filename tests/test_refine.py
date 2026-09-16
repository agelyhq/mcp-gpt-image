"""Scenarios for refine_image, the only tool with a memory.

Two models travel on every call: the chat model that is the primary of the
Responses call, and the gpt-image-2.5 variant handed to the image_generation
tool. Session handling and errors have their own file, test_refine_session.py.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from conftest import (
    FLARE,
    FLARE_SNAPSHOT,
    REVISED_PROMPT,
    SNAPSHOT,
    SUNBURST,
    SUNBURST_SNAPSHOT,
    error_text,
    make_client,
    payloads,
)

from gpt_image_mcp.domain.types import ORCHESTRATOR_MODEL

if TYPE_CHECKING:
    from conftest import FakeSdk
    from fastmcp import Client


def _image_tool(model: str, **config: str) -> dict[str, str]:
    """The tool object as the adapter is expected to build it."""
    return {"type": "image_generation", "model": model, **config}


async def test_refine_first_turn_opens_a_session_on_flare(
    client: Client, fake_sdk: FakeSdk
) -> None:
    async with client:
        result = await client.call_tool("refine_image", {"instruction": "draw a lighthouse"})

    refined = payloads(result)
    assert refined["session_id"].startswith("resp_")
    assert Path(refined["path"]).is_file()
    # The Responses path is the one that fills revised_prompt in; the image
    # endpoints leave it null, and test_generate pins that side.
    assert refined["revised_prompt"] == REVISED_PROMPT

    sent = fake_sdk.responses_calls[0]
    assert sent["model"] == ORCHESTRATOR_MODEL
    assert sent["tools"] == [_image_tool(FLARE)]
    assert "previous_response_id" not in sent


async def test_refine_sunburst_configures_the_tool_not_the_primary(
    client: Client, fake_sdk: FakeSdk
) -> None:
    """The image variant goes in the tool object; the primary stays a chat model.

    An image model cannot be the primary of a Responses call, so sending the
    variant there would 400 every turn.
    """
    async with client:
        await client.call_tool(
            "refine_image", {"instruction": "draw a lighthouse", "model": SUNBURST}
        )

    sent = fake_sdk.responses_calls[0]
    assert sent["model"] == ORCHESTRATOR_MODEL
    assert sent["tools"] == [_image_tool(SUNBURST)]


@pytest.mark.parametrize(
    ("alias", "expected"), [(FLARE, FLARE_SNAPSHOT), (SUNBURST, SUNBURST_SNAPSHOT)]
)
async def test_refine_pinned_snapshot_dates_the_tool_model_only(
    output_dir: Path, fake_sdk: FakeSdk, alias: str, expected: str
) -> None:
    """GPT_IMAGE_SNAPSHOT pins the image variant and leaves the chat model alone."""
    async with make_client(output_dir, fake_sdk, gpt_image_snapshot=SNAPSHOT) as client:
        await client.call_tool("refine_image", {"instruction": "draw a lighthouse", "model": alias})

    sent = fake_sdk.responses_calls[0]
    assert sent["tools"] == [_image_tool(expected)]
    assert sent["model"] == ORCHESTRATOR_MODEL


async def test_refine_honours_a_pinned_orchestrator_model(
    output_dir: Path, fake_sdk: FakeSdk
) -> None:
    """GPT_IMAGE_REFINE_MODEL must reach the API, since the default alias can drift."""
    async with make_client(output_dir, fake_sdk, gpt_image_refine_model="gpt-5.6-luna") as client:
        await client.call_tool("refine_image", {"instruction": "draw a lighthouse"})

    sent = fake_sdk.responses_calls[0]
    assert sent["model"] == "gpt-5.6-luna"
    assert sent["tools"] == [_image_tool(FLARE)]


@pytest.mark.parametrize("quality", ["high", "xhigh", "max"])
async def test_refine_quality_configures_the_tool(
    client: Client, fake_sdk: FakeSdk, quality: str
) -> None:
    async with client:
        await client.call_tool(
            "refine_image", {"instruction": "draw a lighthouse", "quality": quality}
        )

    assert fake_sdk.responses_calls[0]["tools"] == [_image_tool(FLARE, quality=quality)]


async def test_refine_quality_auto_leaves_only_the_model_on_the_tool(
    client: Client, fake_sdk: FakeSdk
) -> None:
    async with client:
        await client.call_tool(
            "refine_image", {"instruction": "draw a lighthouse", "quality": "auto"}
        )

    assert fake_sdk.responses_calls[0]["tools"] == [_image_tool(FLARE)]


async def test_refine_dalle_quality_name_is_refused_by_schema(
    client: Client, fake_sdk: FakeSdk
) -> None:
    async with client:
        result = await client.call_tool(
            "refine_image",
            {"instruction": "draw a lighthouse", "quality": "standard"},
            raise_on_error=False,
        )

    assert result.is_error
    assert "quality" in error_text(result)
    assert fake_sdk.responses_calls == []


async def test_refine_first_turn_embeds_seed_images(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    async with client:
        result = await client.call_tool(
            "refine_image",
            {"instruction": "make the sky darker", "image_paths": [str(sample_png)]},
        )

    assert not result.is_error
    content = fake_sdk.responses_calls[0]["input"][0]["content"]
    images = [item for item in content if item["type"] == "input_image"]
    assert len(images) == 1
    assert images[0]["image_url"].startswith("data:image/png;base64,")
    assert content[0] == {"type": "input_text", "text": "make the sky darker"}


async def test_refine_second_turn_chains_on_the_session(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    async with client:
        first = await client.call_tool(
            "refine_image",
            {"instruction": "draw a lighthouse", "image_paths": [str(sample_png)]},
        )
        session_id = payloads(first)["session_id"]

        second = await client.call_tool(
            "refine_image", {"instruction": "remove the boat", "session_id": session_id}
        )

    assert payloads(second)["session_id"] != session_id

    sent = fake_sdk.responses_calls[1]
    assert sent["previous_response_id"] == session_id
    assert sent["input"] == "remove the boat"
    assert sent["tools"] == [_image_tool(FLARE)]
    # The image stays on OpenAI's side, so nothing is re-uploaded on later turns.
    assert "input_image" not in json.dumps(sent, default=str)


async def test_refine_variant_can_change_between_turns(client: Client, fake_sdk: FakeSdk) -> None:
    """Sketch fast on flare, then hand the precise correction to sunburst."""
    async with client:
        first = await client.call_tool("refine_image", {"instruction": "draw a lighthouse"})
        await client.call_tool(
            "refine_image",
            {
                "instruction": "fix the lettering on the sign",
                "session_id": payloads(first)["session_id"],
                "model": SUNBURST,
                "quality": "xhigh",
            },
        )

    assert fake_sdk.responses_calls[0]["tools"] == [_image_tool(FLARE)]
    assert fake_sdk.responses_calls[1]["tools"] == [_image_tool(SUNBURST, quality="xhigh")]
