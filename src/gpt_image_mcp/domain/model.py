"""The one place a model alias becomes the id sent to OpenAI.

Tools speak in aliases (flare, sunburst) because that is what a calling agent
should choose between. Operators pin a dated snapshot through the environment.
Joining the two happens here and nowhere else, so a test that asserts the exact
id on the wire has a single function to reason about.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gpt_image_mcp.domain.types import ImageModel


def resolve_model_id(alias: ImageModel, snapshot: str | None) -> str:
    """Turn a variant alias and an optional snapshot date into a model id.

    The snapshot is trusted here. Settings refuses anything that is not a
    YYYY-MM-DD date before the server starts, so this is a plain join with no
    second check to drift out of step with the first.

    Args:
        alias: The gpt-image-2.5 variant the tool was called with.
        snapshot: The GPT_IMAGE_SNAPSHOT value, or None to follow the moving alias.

    Returns:
        The alias unchanged, or "<alias>-<snapshot>" when a snapshot is pinned.
    """
    if snapshot is None:
        return alias
    return f"{alias}-{snapshot}"
