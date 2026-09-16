"""generate_image: text to image, one shot."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import Field

from gpt_image_mcp.domain.constraints import validate_background, validate_size
from gpt_image_mcp.domain.results import ImageResult
from gpt_image_mcp.domain.types import (
    BACKGROUND_DESCRIPTION,
    DEFAULT_MODEL,
    MAX_IMAGES_PER_CALL,
    MAX_PROMPT_CHARS,
    MODEL_DESCRIPTION,
    QUALITY_DESCRIPTION,
    SIZE_DESCRIPTION,
    Background,
    ImageModel,
    Moderation,
    OutputFormat,
    Quality,
)
from gpt_image_mcp.tools._errors import as_tool_errors

if TYPE_CHECKING:
    from fastmcp import FastMCP

    from gpt_image_mcp.deps import ToolDeps


def register(mcp: FastMCP, deps: ToolDeps) -> None:
    """Register generate_image on the server."""

    @mcp.tool
    @as_tool_errors
    async def generate_image(
        prompt: Annotated[str, Field(max_length=MAX_PROMPT_CHARS)],
        model: Annotated[ImageModel, Field(description=MODEL_DESCRIPTION)] = DEFAULT_MODEL,
        size: Annotated[str, Field(description=SIZE_DESCRIPTION)] = "auto",
        quality: Annotated[Quality, Field(description=QUALITY_DESCRIPTION)] = "auto",
        output_format: OutputFormat = "png",
        output_compression: Annotated[int, Field(ge=0, le=100)] = 100,
        background: Annotated[Background, Field(description=BACKGROUND_DESCRIPTION)] = "auto",
        moderation: Moderation = "auto",
        n: Annotated[int, Field(ge=1, le=MAX_IMAGES_PER_CALL)] = 1,
    ) -> list[ImageResult]:
        """Draw one or more images from a text description and save them to disk.

        Returns the file paths, never the image bytes, so an image costs nothing to
        pass around and can be fed straight back into edit_image or refine_image.

        The output_format field of the result describes the bytes actually written,
        which is what the file is named after. It normally matches the request, and
        it is the value to trust when it does not.

        Args:
            prompt: What to draw. Detail helps; up to 32000 characters.
            model: See the field description. flare for speed, sunburst for precision.
            size: See the field description. Wide sizes are useful for banners.
            quality: See the field description.
            output_format: png keeps detail, jpeg and webp trade some for size.
            output_compression: 0 to 100, only applied to jpeg and webp.
            background: See the field description. transparent needs png or webp.
            moderation: low relaxes the default filtering on legitimate prompts.
            n: How many variations to draw in one call, up to 10.
        """
        validate_size(size)
        validate_background(background, output_format)

        payloads = await deps.images.generate(
            model=model,
            prompt=prompt,
            size=size,
            quality=quality,
            output_format=output_format,
            output_compression=output_compression,
            background=background,
            moderation=moderation,
            n=n,
        )

        return [deps.store.save(payload, prompt, i) for i, payload in enumerate(payloads, start=1)]
