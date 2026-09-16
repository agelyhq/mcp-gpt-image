"""Value types and constants describing what gpt-image-2.5 accepts.

Every literal here mirrors a constraint published by OpenAI. The tool signatures
use these aliases directly, so the MCP schema sent to clients stays in sync with
the API contract without a second declaration.
"""

from __future__ import annotations

from typing import Final, Literal

# The two gpt-image-2.5 variants. Both bill the same per token; they differ in
# speed and in how carefully they follow an edit. A dated snapshot is appended
# by resolve_model_id, never spelled out here.
ImageModel = Literal["gpt-image-2.5-flare", "gpt-image-2.5-sunburst"]
DEFAULT_MODEL: Final[ImageModel] = "gpt-image-2.5-flare"

Quality = Literal["auto", "low", "medium", "high", "xhigh", "max"]
OutputFormat = Literal["png", "jpeg", "webp"]
Moderation = Literal["auto", "low"]

# Measured on 2026-09-16: transparent returns a real RGBA PNG on gpt-image-2.5.
# It is refused with jpeg, which has no alpha channel; validate_background
# catches that combination before the call is billed.
Background = Literal["auto", "opaque", "transparent"]
ALPHA_FORMATS: Final = frozenset({"png", "webp"})

# Mainline chat model driving the image_generation tool in refine_image. An image
# model cannot be the primary model of a Responses call, so this is a separate id.
# "chat-latest" is the one alias that never goes stale: a generation alias such as
# gpt-5.6 has to be bumped by hand every time OpenAI ships a new line. The cost is
# that its behaviour can move under us, which is what GPT_IMAGE_REFINE_MODEL is for.
ORCHESTRATOR_MODEL: Final = "chat-latest"

# A snapshot is the date suffix of a pinned model id, such as 2026-09-08 in
# gpt-image-2.5-flare-2026-09-08. Anything else would 404 on every call, so
# Settings applies this pattern and a malformed value refuses to start. It is
# compiled by pydantic's Rust engine, where `$` is the end of the text and
# "2026-09-08\n" is refused; Python's re.match would let that through, and
# neither engine accepts the other's end-of-text escape, so `$` it is.
SNAPSHOT_PATTERN: Final = r"^\d{4}-\d{2}-\d{2}$"

MAX_PROMPT_CHARS: Final = 32_000
MAX_IMAGES_PER_CALL: Final = 10
MAX_EDIT_IMAGES: Final = 16
MAX_EDIT_IMAGE_BYTES: Final = 50 * 1024 * 1024
MAX_MASK_BYTES: Final = 4 * 1024 * 1024

# Free-form sizes, as enforced on the wire (measured 2026-09-16): both edges
# divisible by 16, the longest edge at most 3840, and the documented aspect
# ratio range of 1:3 to 3:1. The ratio bound is symmetric, so one constant.
PRESET_SIZES: Final = frozenset({"auto", "1024x1024", "1536x1024", "1024x1536"})
SIZE_MULTIPLE: Final = 16
MAX_EDGE: Final = 3840
MAX_ASPECT_RATIO: Final = 3.0

# Which files can be sent as input, and how each one is labelled on the wire.
# One mapping rather than two: a format accepted without a mime type would be
# uploaded as an opaque blob, which the API rejects for no visible reason.
_MIME_BY_SUFFIX: Final = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
EDIT_INPUT_SUFFIXES: Final = frozenset(_MIME_BY_SUFFIX)


def mime_for(suffix: str) -> str:
    """Label a file for upload.

    Suffixes are validated before anything is sent, so an unknown one is a defect
    here rather than caller input. Saying so beats guessing a type the bytes may
    not have.
    """
    return _MIME_BY_SUFFIX.get(suffix.lower(), "application/octet-stream")


# Field descriptions shown to the calling model. Stated once so the three tool
# schemas cannot drift apart.
MODEL_DESCRIPTION: Final = (
    "gpt-image-2.5-flare is the fastest variant and the everyday default. Pick "
    "gpt-image-2.5-sunburst when precision matters more than speed: faithful edits, "
    "detail-rich scenes, small text, several subjects to keep consistent. Sunburst "
    "takes longer per image; both variants cost the same."
)
QUALITY_DESCRIPTION: Final = (
    "low, medium, high, xhigh or max; auto lets the model choose. Each step up costs "
    "more output tokens and takes longer. xhigh and max are for fine detail at large sizes."
)
BACKGROUND_DESCRIPTION: Final = (
    "transparent gives a real alpha channel and needs png or webp output; opaque forces "
    "a filled background; auto lets the model pick."
)
SIZE_DESCRIPTION: Final = (
    "'auto', a preset (1024x1024, 1536x1024, 1024x1536), or any WIDTHxHEIGHT with "
    f"both edges multiples of {SIZE_MULTIPLE}, the longest edge at most {MAX_EDGE}, and "
    "an aspect ratio between 1:3 and 3:1. Pixel count drives the cost: 1280x720 bills "
    "about half of 1024x1024."
)

# Sessions are OpenAI response ids. The prefix is stable enough to reject typos
# locally, before spending a round trip on an id the client invented.
SESSION_ID_PREFIX: Final = "resp_"
SESSION_RETENTION_DAYS: Final = 30
