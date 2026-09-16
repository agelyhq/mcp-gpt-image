"""Rules the caller must satisfy, checked before a request is worth sending.

These are model constraints, so they live beside the constants they enforce
rather than in the tool layer. What is not here is deliberate: enums and numeric
bounds are expressed by the tool signatures, which become schema constraints, and
a client is refused by its own MCP library before anything reaches this server.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from gpt_image_mcp.domain.errors import ImageValidationError
from gpt_image_mcp.domain.types import (
    ALPHA_FORMATS,
    EDIT_INPUT_SUFFIXES,
    MAX_ASPECT_RATIO,
    MAX_EDGE,
    MAX_EDIT_IMAGE_BYTES,
    MAX_EDIT_IMAGES,
    MAX_MASK_BYTES,
    PRESET_SIZES,
    SESSION_ID_PREFIX,
    SIZE_MULTIPLE,
)

if TYPE_CHECKING:
    from gpt_image_mcp.domain.types import Background, OutputFormat

_MIN_SESSION_ID_LEN = len(SESSION_ID_PREFIX) + 8


def validate_size(size: str) -> None:
    """Check a size against the rules gpt-image-2.5 enforces.

    The checks run in the order the API applies them (measured 2026-09-16:
    divisibility, then longest edge), and the sentence after the quoted size is
    the API's own for those two, so the message matches what a caller would have
    seen from OpenAI, minus the bill.

    Raises:
        ImageValidationError: the size is malformed or outside the published limits.
    """
    if size in PRESET_SIZES:
        return

    width, height = _parse_dimensions(size)

    if width % SIZE_MULTIPLE or height % SIZE_MULTIPLE:
        raise ImageValidationError(
            f"Invalid size '{size}'. Width and height must both be divisible by {SIZE_MULTIPLE}."
        )
    if max(width, height) > MAX_EDGE:
        raise ImageValidationError(
            f"Invalid size '{size}'. The longest edge must be less than or equal to {MAX_EDGE}."
        )
    if max(width, height) / min(width, height) > MAX_ASPECT_RATIO:
        raise ImageValidationError(
            f"Invalid size '{size}'. The aspect ratio must stay between 1:3 and 3:1."
        )


def validate_background(background: Background, output_format: OutputFormat) -> None:
    """Refuse a transparent background on a format that cannot carry alpha.

    The API answers this with a 400, unbilled, so the check is about giving the
    caller the fix in one round trip rather than about money.

    Raises:
        ImageValidationError: transparent was requested with jpeg output.
    """
    if background == "transparent" and output_format not in ALPHA_FORMATS:
        raise ImageValidationError(
            f"A transparent background needs an alpha channel, which '{output_format}' "
            f"lacks. Use output_format png or webp, or set background to opaque or auto."
        )


def validate_input_images(image_paths: list[str]) -> list[Path]:
    """Resolve input image paths, checking each one exists and can be sent.

    Raises:
        ImageValidationError: a path is missing, is not an image, or is too large.
    """
    if len(image_paths) > MAX_EDIT_IMAGES:
        raise ImageValidationError(f"At most {MAX_EDIT_IMAGES} images, got {len(image_paths)}.")

    return [_resolve_image(raw) for raw in image_paths]


def validate_mask(mask_path: str | None) -> Path | None:
    """Resolve an optional mask path.

    Dimensions must match the first input image, but checking that would mean
    decoding the image, so the API owns that rule.

    Raises:
        ImageValidationError: the mask is missing, not a PNG, or too large.
    """
    if mask_path is None:
        return None

    path = Path(mask_path)
    if not path.is_file():
        raise ImageValidationError(f"Mask file not found: {mask_path}")
    if path.suffix.lower() != ".png":
        raise ImageValidationError(
            f"The mask must be a PNG with an alpha channel, got '{path.suffix}'."
        )
    if path.stat().st_size > MAX_MASK_BYTES:
        raise ImageValidationError(
            f"Mask {mask_path} is over the {MAX_MASK_BYTES // 1024**2}MB limit."
        )

    return path


def validate_session_id(session_id: str) -> None:
    """Reject a session id that cannot be an OpenAI response id.

    Raises:
        ImageValidationError: the id has the wrong shape.
    """
    if not session_id.startswith(SESSION_ID_PREFIX) or len(session_id) < _MIN_SESSION_ID_LEN:
        raise ImageValidationError(
            f"Invalid session_id '{session_id}'. It must be an id returned by a previous "
            f"refine_image call, starting with '{SESSION_ID_PREFIX}'. "
            "Omit it to start a new session."
        )


def _resolve_image(raw: str) -> Path:
    path = Path(raw)
    if not path.is_file():
        raise ImageValidationError(f"Image file not found: {raw}")
    if path.suffix.lower() not in EDIT_INPUT_SUFFIXES:
        raise ImageValidationError(
            f"Unsupported image type '{path.suffix}' for {raw}. "
            f"Use one of {', '.join(sorted(EDIT_INPUT_SUFFIXES))}."
        )
    if path.stat().st_size > MAX_EDIT_IMAGE_BYTES:
        raise ImageValidationError(
            f"Image {raw} is over the {MAX_EDIT_IMAGE_BYTES // 1024**2}MB limit."
        )
    return path


def _parse_dimensions(size: str) -> tuple[int, int]:
    width, _, height = size.partition("x")
    # A zero dimension parses and clears the bounds checks, then divides by zero
    # in the aspect ratio. It has to be rejected here, where the error is typed.
    if not width.isdigit() or not height.isdigit() or not int(width) or not int(height):
        raise ImageValidationError(
            f"Invalid size '{size}'. Use 'auto', a preset, or WIDTHxHEIGHT such as '1536x864'."
        )
    return int(width), int(height)
