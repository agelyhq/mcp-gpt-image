"""Scenarios for edit_image, driven through the MCP client: what is sent to the API.

Input files and masks have their own file, test_edit_inputs.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from conftest import (
    FAKE_PNG_BYTES,
    FLARE,
    FLARE_SNAPSHOT,
    FORBIDDEN_KWARGS,
    SNAPSHOT,
    SUNBURST,
    error_text,
    make_client,
    payloads,
)

if TYPE_CHECKING:
    from conftest import FakeSdk
    from fastmcp import Client


async def test_edit_single_image_sends_one_upload_tuple_on_flare(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    async with client:
        result = await client.call_tool(
            "edit_image", {"prompt": "add a red border", "image_paths": [str(sample_png)]}
        )

    images = payloads(result)
    assert len(images) == 1
    assert Path(images[0]["path"]).is_file()
    assert images[0]["revised_prompt"] is None

    sent = fake_sdk.edit_calls[0]
    assert sent["model"] == FLARE
    assert isinstance(sent["image"], tuple)
    assert sent["image"] == ("source.png", FAKE_PNG_BYTES, "image/png")
    assert sent["quality"] == "auto"
    assert sent["background"] == "auto"
    # The SDK has no moderation keyword on edit() yet, so it rides in extra_body
    # and the SDK merges it into the multipart form.
    assert sent["extra_body"] == {"moderation": "auto"}
    assert "moderation" not in sent
    for forbidden in FORBIDDEN_KWARGS:
        assert forbidden not in sent


async def test_edit_sunburst_sends_the_sunburst_id(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    """Sunburst is the variant built for edits that must respect their source."""
    async with client:
        result = await client.call_tool(
            "edit_image",
            {
                "prompt": "keep the face, change the hat",
                "image_paths": [str(sample_png)],
                "model": SUNBURST,
            },
        )

    assert not result.is_error
    assert fake_sdk.edit_calls[0]["model"] == SUNBURST


async def test_edit_pinned_snapshot_dates_the_model(
    output_dir: Path, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    async with make_client(output_dir, fake_sdk, gpt_image_snapshot=SNAPSHOT) as client:
        await client.call_tool(
            "edit_image", {"prompt": "add a hat", "image_paths": [str(sample_png)]}
        )

    assert fake_sdk.edit_calls[0]["model"] == FLARE_SNAPSHOT


async def test_edit_low_moderation_rides_in_extra_body(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    """Measured 2026-09-16: /v1/images/edits accepts moderation on gpt-image-2.5."""
    async with client:
        await client.call_tool(
            "edit_image",
            {"prompt": "a medical diagram", "image_paths": [str(sample_png)], "moderation": "low"},
        )

    assert fake_sdk.edit_calls[0]["extra_body"] == {"moderation": "low"}


@pytest.mark.parametrize("quality", ["xhigh", "max"])
async def test_edit_new_quality_levels_are_sent_unchanged(
    client: Client, fake_sdk: FakeSdk, sample_png: Path, quality: str
) -> None:
    async with client:
        await client.call_tool(
            "edit_image",
            {"prompt": "sharpen the text", "image_paths": [str(sample_png)], "quality": quality},
        )

    assert fake_sdk.edit_calls[0]["quality"] == quality


async def test_edit_dalle_quality_name_is_refused_by_schema(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    async with client:
        result = await client.call_tool(
            "edit_image",
            {"prompt": "add a hat", "image_paths": [str(sample_png)], "quality": "hd"},
            raise_on_error=False,
        )

    assert result.is_error
    assert "quality" in error_text(result)
    assert fake_sdk.edit_calls == []


async def test_edit_transparent_background_is_sent_with_png(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    async with client:
        result = await client.call_tool(
            "edit_image",
            {
                "prompt": "cut out the subject",
                "image_paths": [str(sample_png)],
                "background": "transparent",
                "output_format": "png",
            },
        )

    assert not result.is_error
    assert fake_sdk.edit_calls[0]["background"] == "transparent"


async def test_edit_transparent_jpeg_is_refused_before_reading_any_file(
    client: Client, fake_sdk: FakeSdk
) -> None:
    """The background guard runs before the paths are resolved.

    A missing file is not the error a caller who asked for transparent jpeg
    needs to hear about first.
    """
    async with client:
        result = await client.call_tool(
            "edit_image",
            {
                "prompt": "cut out the subject",
                "image_paths": ["/nonexistent/ghost.png"],
                "background": "transparent",
                "output_format": "jpeg",
            },
            raise_on_error=False,
        )

    assert result.is_error
    assert "alpha channel" in error_text(result)
    assert fake_sdk.edit_calls == []


async def test_edit_invalid_size_is_refused_without_calling_the_api(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    """edit_image shares the size rule with generate_image; the wiring is what is checked."""
    async with client:
        result = await client.call_tool(
            "edit_image",
            {"prompt": "widen it", "image_paths": [str(sample_png)], "size": "1000x1000"},
            raise_on_error=False,
        )

    assert result.is_error
    assert "divisible by 16" in error_text(result)
    assert fake_sdk.edit_calls == []


async def test_edit_never_sends_input_fidelity_even_through_extra_body(
    client: Client, fake_sdk: FakeSdk, sample_png: Path
) -> None:
    """gpt-image-2.5 is always high fidelity and 400s on the parameter (measured 2026-09-16).

    extra_body bypasses the SDK signature, so it is where a stray key would hide.
    """
    async with client:
        await client.call_tool(
            "edit_image",
            {
                "prompt": "add a hat",
                "image_paths": [str(sample_png)],
                "quality": "high",
                "background": "opaque",
            },
        )

    sent = fake_sdk.edit_calls[0]
    for forbidden in FORBIDDEN_KWARGS:
        assert forbidden not in sent
        assert forbidden not in sent["extra_body"]
