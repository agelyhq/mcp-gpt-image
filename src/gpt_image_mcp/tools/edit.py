"""edit_image: local images in, edited image out, one shot."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import Field

from gpt_image_mcp.domain.constraints import (
    validate_background,
    validate_input_images,
    validate_mask,
    validate_size,
)
from gpt_image_mcp.domain.results import ImageResult
from gpt_image_mcp.domain.types import (
    BACKGROUND_DESCRIPTION,
    DEFAULT_MODEL,
    MAX_EDIT_IMAGES,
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
    """Register edit_image on the server."""

    @mcp.tool
    @as_tool_errors
    async def edit_image(
        prompt: Annotated[str, Field(max_length=MAX_PROMPT_CHARS)],
        image_paths: Annotated[list[str], Field(min_length=1, max_length=MAX_EDIT_IMAGES)],
        mask_path: str | None = None,
        model: Annotated[ImageModel, Field(description=MODEL_DESCRIPTION)] = DEFAULT_MODEL,
        size: Annotated[str, Field(description=SIZE_DESCRIPTION)] = "auto",
        quality: Annotated[Quality, Field(description=QUALITY_DESCRIPTION)] = "auto",
        output_format: OutputFormat = "png",
        output_compression: Annotated[int, Field(ge=0, le=100)] = 100,
        background: Annotated[Background, Field(description=BACKGROUND_DESCRIPTION)] = "auto",
        moderation: Moderation = "auto",
        n: Annotated[int, Field(ge=1, le=MAX_IMAGES_PER_CALL)] = 1,
    ) -> list[ImageResult]:
        """Modify local images, or compose several of them into one, and save the result.

        Pass one image to change it, or several to combine them: the prompt decides
        what each one contributes. Every input is processed at full fidelity, so
        faces, logos and text survive the edit without a setting to turn on.

        Use this for a single instruction. When an image needs several rounds of
        correction, refine_image keeps the conversation and costs less to steer.

        Args:
            prompt: What to change, add, remove, or how to combine the inputs.
            image_paths: Local paths to the source images, up to 16, under 50MB each.
            mask_path: Optional PNG whose transparent areas mark what to repaint.
                It must match the dimensions of the first image.
            model: See the field description. sunburst is the one built for edits
                that must respect the source.
            size: See the field description.
            quality: See the field description.
            output_format: png keeps detail, jpeg and webp trade some for size.
            output_compression: 0 to 100, only applied to jpeg and webp.
            background: See the field description. transparent needs png or webp.
            moderation: low relaxes the default filtering on legitimate prompts.
            n: How many variations to produce in one call, up to 10.
        """
        validate_size(size)
        validate_background(background, output_format)
        images = validate_input_images(image_paths)
        mask = validate_mask(mask_path)

        payloads = await deps.images.edit(
            model=model,
            prompt=prompt,
            image_paths=images,
            mask_path=mask,
            size=size,
            quality=quality,
            output_format=output_format,
            output_compression=output_compression,
            background=background,
            moderation=moderation,
            n=n,
        )

        return [deps.store.save(payload, prompt, i) for i, payload in enumerate(payloads, start=1)]
