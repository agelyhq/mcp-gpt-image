"""Size rules, exercised through generate_image.

Free-form sizes are checked locally in the order the API applies them (measured
2026-09-16: divisibility by 16, then the 3840 longest edge), so a refused size
costs no round trip and no bill. edit_image shares validate_size, so one tool is
enough to pin the rule; test_edit.py checks that the guard is wired there too.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from conftest import error_text

if TYPE_CHECKING:
    from conftest import FakeSdk
    from fastmcp import Client


@pytest.mark.parametrize("size", ["auto", "1024x1024", "1536x1024", "1024x1536"])
async def test_generate_preset_sizes_are_sent_as_is(
    client: Client, fake_sdk: FakeSdk, size: str
) -> None:
    async with client:
        result = await client.call_tool("generate_image", {"prompt": "a cat", "size": size})

    assert not result.is_error
    assert fake_sdk.generate_calls[0]["size"] == size


@pytest.mark.parametrize(
    "size",
    [
        # 16:9 at 720p, accepted and echoed by the API on 2026-09-16.
        "1280x720",
        # The largest edge allowed, at exactly the 3:1 ratio bound.
        "3840x1280",
        # And its portrait mirror: the ratio rule is symmetric.
        "1280x3840",
        # A square at the cap.
        "3840x3840",
        "16x16",
    ],
)
async def test_generate_free_form_size_is_forwarded(
    client: Client, fake_sdk: FakeSdk, size: str
) -> None:
    async with client:
        result = await client.call_tool("generate_image", {"prompt": "a banner", "size": size})

    assert not result.is_error
    assert fake_sdk.generate_calls[0]["size"] == size


@pytest.mark.parametrize(
    ("size", "reason"),
    [
        # Not divisible by 16, the first check on the wire. The reasons for the
        # two wire rules are the API's sentences verbatim, so a drift shows here.
        ("1000x1000", "Width and height must both be divisible by 16."),
        ("1024x1000", "Width and height must both be divisible by 16."),
        # Divisibility passes, then the longest edge fails. 4096x1024 also breaks
        # the ratio, and is refused for the edge: the order matches the API's.
        ("4096x1024", "The longest edge must be less than or equal to 3840."),
        ("3856x1024", "The longest edge must be less than or equal to 3840."),
        ("1024x4096", "The longest edge must be less than or equal to 3840."),
        # Both edges pass, so only the ratio is wrong: 3840x1024 is 3.75:1 and
        # 1024x320 is 3.2:1, both beyond 3:1; 320x1024 mirrors it beyond 1:3.
        ("3840x1024", "between 1:3 and 3:1"),
        ("1024x320", "between 1:3 and 3:1"),
        ("320x1024", "between 1:3 and 3:1"),
        ("big", "Use 'auto'"),
        ("1024", "Use 'auto'"),
        ("1024x", "Use 'auto'"),
        ("1024x1024x1024", "Use 'auto'"),
        ("-1024x1024", "Use 'auto'"),
        # A zero dimension clears every bound, then divides by zero in the ratio
        # check. It has to fail as a validation error, not as a raw crash.
        ("0x1024", "Use 'auto'"),
        ("1024x0", "Use 'auto'"),
    ],
)
async def test_generate_invalid_size_names_the_rule_without_calling_the_api(
    client: Client, fake_sdk: FakeSdk, size: str, reason: str
) -> None:
    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "anything", "size": size}, raise_on_error=False
        )

    assert result.is_error
    message = error_text(result)
    assert f"'{size}'" in message
    assert reason in message
    assert fake_sdk.generate_calls == []


async def test_generate_ratio_refusal_never_blames_the_edge(
    client: Client, fake_sdk: FakeSdk
) -> None:
    """A size that passes both wire checks is refused for the ratio and nothing else."""
    async with client:
        result = await client.call_tool(
            "generate_image", {"prompt": "anything", "size": "3840x1024"}, raise_on_error=False
        )

    message = error_text(result)
    assert "between 1:3 and 3:1" in message
    assert "divisible" not in message
    assert "longest edge" not in message
