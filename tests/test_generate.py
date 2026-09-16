"""Scenarios for generate_image, driven through the MCP client.

Each test runs the whole path: client, server, tool, fake SDK, file on disk.
Size rules have their own file, test_generate_size.py.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from conftest import (
    FAKE_JPEG_BYTES,
    FLARE,
    FLARE_SNAPSHOT,
    FORBIDDEN_KWARGS,
    SNAPSHOT,
    SUNBURST,
    SUNBURST_SNAPSHOT,
    error_text,
    make_client,
    payloads,
    sdk_error,
)
from openai import BadRequestError, NotFoundError, RateLimitError

if TYPE_CHECKING:
    from conftest import FakeSdk
    from fastmcp import Client


async def test_generate_defaults_write_one_png_on_flare(
    client: Client, fake_sdk: FakeSdk, output_dir: Path
) -> None:
    async with client:
        result = await client.call_tool("generate_image", {"prompt": "a red circle"})

    images = payloads(result)
    assert len(images) == 1
    assert images[0]["output_format"] == "png"
    # Null on /v1/images, a property of that endpoint rather than a missing field.
    assert images[0]["revised_prompt"] is None

    saved = Path(images[0]["path"])
    assert saved.parent == output_dir
    assert saved.is_file()
    assert saved.stat().st_size > 0

    sent = fake_sdk.generate_calls[0]
    assert sent["model"] == FLARE
    assert sent["prompt"] == "a red circle"
    assert sent["n"] == 1
    assert sent["quality"] == "auto"
    assert sent["background"] == "auto"
    assert sent["moderation"] == "auto"
    for forbidden in FORBIDDEN_KWARGS:
        assert forbidden not in sent


async def test_generate_sunburst_sends_the_sunburst_id(client: Client, fake_sdk: FakeSdk) -> None:
    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a dense street scene", "model": SUNBURST}
        )

    assert not result.is_error
    assert fake_sdk.generate_calls[0]["model"] == SUNBURST


@pytest.mark.parametrize(
    ("alias", "expected"), [(FLARE, FLARE_SNAPSHOT), (SUNBURST, SUNBURST_SNAPSHOT)]
)
async def test_generate_pinned_snapshot_dates_the_chosen_variant(
    output_dir: Path, fake_sdk: FakeSdk, alias: str, expected: str
) -> None:
    """GPT_IMAGE_SNAPSHOT is appended to whichever variant the call names."""
    async with make_client(output_dir, fake_sdk, gpt_image_snapshot=SNAPSHOT) as client:
        await client.call_tool("generate_image", {"prompt": "a cat", "model": alias})

    assert fake_sdk.generate_calls[0]["model"] == expected


async def test_generate_unknown_model_id_is_refused_by_schema(
    client: Client, fake_sdk: FakeSdk
) -> None:
    """Only the two variant aliases pass; a dated id or a stranger is refused unbilled."""
    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a cat", "model": FLARE_SNAPSHOT}, raise_on_error=False
        )

    assert result.is_error
    assert "model" in error_text(result)
    assert fake_sdk.generate_calls == []


@pytest.mark.parametrize("quality", ["xhigh", "max"])
async def test_generate_new_quality_levels_are_sent_unchanged(
    client: Client, fake_sdk: FakeSdk, quality: str
) -> None:
    async with client:
        await client.call_tool("generate_image", {"prompt": "a detailed map", "quality": quality})

    assert fake_sdk.generate_calls[0]["quality"] == quality


@pytest.mark.parametrize("quality", ["hd", "standard"])
async def test_generate_dalle_quality_names_are_refused_by_schema(
    client: Client, fake_sdk: FakeSdk, quality: str
) -> None:
    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a cat", "quality": quality}, raise_on_error=False
        )

    assert result.is_error
    assert "quality" in error_text(result)
    assert fake_sdk.generate_calls == []


@pytest.mark.parametrize("output_format", ["png", "webp"])
async def test_generate_transparent_background_is_sent_with_alpha_formats(
    client: Client, fake_sdk: FakeSdk, output_format: str
) -> None:
    async with client:
        result = await client.call_tool(
            "generate_image",
            {"prompt": "a logo", "background": "transparent", "output_format": output_format},
        )

    assert not result.is_error
    sent = fake_sdk.generate_calls[0]
    assert sent["background"] == "transparent"
    assert sent["output_format"] == output_format


async def test_generate_transparent_jpeg_is_refused_before_the_call(
    client: Client, fake_sdk: FakeSdk
) -> None:
    """The API 400s this pair; the server names the fix in one round trip."""
    async with client:
        result = await client.call_tool(
            "generate_image",
            {"prompt": "a logo", "background": "transparent", "output_format": "jpeg"},
            raise_on_error=False,
        )

    assert result.is_error
    message = error_text(result)
    assert "alpha channel" in message
    assert "png or webp" in message
    assert fake_sdk.generate_calls == []


async def test_generate_ten_images_returns_ten_distinct_paths(
    client: Client, fake_sdk: FakeSdk
) -> None:
    async with client:
        result = await client.call_tool("generate_image", {"prompt": "a blue square", "n": 10})

    images = payloads(result)
    paths = {image["path"] for image in images}
    assert len(paths) == 10
    assert all(Path(path).is_file() for path in paths)
    assert fake_sdk.generate_calls[0]["n"] == 10


async def test_generate_webp_request_answered_with_png_is_saved_as_png(
    client: Client, fake_sdk: FakeSdk
) -> None:
    """The extension follows the bytes, so a file never lies about its format."""
    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a purple diamond", "output_format": "webp"}
        )

    images = payloads(result)
    assert images[0]["output_format"] == "png"
    assert images[0]["path"].endswith(".png")
    assert fake_sdk.generate_calls[0]["output_format"] == "webp"


async def test_generate_jpeg_sends_compression(client: Client, fake_sdk: FakeSdk) -> None:
    fake_sdk.image_bytes = FAKE_JPEG_BYTES

    async with client:
        result = await client.call_tool(
            "generate_image",
            {"prompt": "a green triangle", "output_format": "jpeg", "output_compression": 80},
        )

    images = payloads(result)
    assert images[0]["output_format"] == "jpeg"
    assert images[0]["path"].endswith(".jpeg")
    assert fake_sdk.generate_calls[0]["output_compression"] == 80


async def test_generate_png_omits_compression(client: Client, fake_sdk: FakeSdk) -> None:
    async with client:
        await client.call_tool(
            "generate_image",
            {"prompt": "a red circle", "output_format": "png", "output_compression": 80},
        )

    assert "output_compression" not in fake_sdk.generate_calls[0]


async def test_generate_low_moderation_is_forwarded(client: Client, fake_sdk: FakeSdk) -> None:
    async with client:
        await client.call_tool(
            "generate_image", {"prompt": "a medical diagram", "moderation": "low"}
        )

    assert fake_sdk.generate_calls[0]["moderation"] == "low"


async def test_generate_rate_limit_is_reported(client: Client, fake_sdk: FakeSdk) -> None:
    fake_sdk.error = sdk_error(RateLimitError, "Too many requests, slow down", 429)

    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a red circle"}, raise_on_error=False
        )

    assert result.is_error
    assert "Rate limited" in error_text(result)


async def test_generate_bad_request_carries_the_api_message(
    client: Client, fake_sdk: FakeSdk
) -> None:
    fake_sdk.error = sdk_error(BadRequestError, "Unsupported parameter: 'style'", 400)

    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a red circle"}, raise_on_error=False
        )

    assert result.is_error
    assert "Unsupported parameter: 'style'" in error_text(result)


async def test_generate_corrupt_payload_writes_nothing(
    client: Client, fake_sdk: FakeSdk, output_dir: Path
) -> None:
    fake_sdk.b64_override = base64.b64encode(b"not-an-image").decode()

    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "a red circle"}, raise_on_error=False
        )

    assert result.is_error
    assert "not a PNG, a JPEG or a WEBP" in error_text(result)
    assert list(output_dir.glob("*")) == []


async def test_generate_unknown_snapshot_surfaces_the_api_status(
    output_dir: Path, fake_sdk: FakeSdk
) -> None:
    """A well-formed but nonexistent snapshot date comes back from the API as a 404."""
    fake_sdk.error = sdk_error(
        NotFoundError, "The model 'gpt-image-2.5-flare-2099-01-01' does not exist", 404
    )

    async with make_client(output_dir, fake_sdk, gpt_image_snapshot="2099-01-01") as client:
        result = await client.call_tool("generate_image", {"prompt": "a cat"}, raise_on_error=False)

    assert fake_sdk.generate_calls[0]["model"] == "gpt-image-2.5-flare-2099-01-01"
    assert result.is_error
    message = error_text(result)
    assert "404" in message
    assert "2099-01-01" in message
