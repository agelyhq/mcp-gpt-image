# CLAUDE.md, mcp-gpt-image

## Purpose

MCP server exposing OpenAI's gpt-image-2.5, in its two variants `gpt-image-2.5-flare`
and `gpt-image-2.5-sunburst`, as three tools: `generate_image`, `edit_image` and
`refine_image`. The point of the server is chaining: Claude generates a picture,
feeds the returned path back in, and keeps correcting it. Every tool takes a
`model` so a workflow can draft on flare and edit on sunburst without a restart.

## Architecture

Three layers, dependencies pointing inward only.

- **Domain** (`domain/`): `types.py` holds every Literal alias and constant that
  mirrors an API constraint, plus the shared `Field` descriptions the three tool
  schemas read; `constraints.py` the rules those constants enforce; `model.py`
  the one function that turns a variant alias into the id sent on the wire;
  `results.py` the data carried between layers; `image_store.py` the only module
  that writes files; `errors.py` the exception hierarchy. Imports neither `openai`
  nor `fastmcp`.
- **Adapters** (`adapters/`): `images_client.py` for `/v1/images`,
  `responses_client.py` for the Responses API image tool, `_errors.py` for the
  single translation from SDK exceptions to domain errors. The only modules that
  call the OpenAI SDK.
- **Tools** (`tools/`): one file per MCP tool, plus `_errors.py`, which turns a
  domain error into a `ToolError`.
- **Composition root**: `server.py`. It builds the one `AsyncOpenAI` client both
  adapters share, and `deps.py` carries the bundle it hands to the tools. That
  bundle sits outside `tools/` because anything inside that package without a
  leading underscore is picked up as a tool.

## Key conventions

- **Tool discovery is automatic.** `tools/__init__.py` imports every module in the
  package that does not start with `_` and calls its `register(mcp, deps)`. A tool
  module without that function raises at startup. Adding a tool means adding a
  file; helpers must be underscore-prefixed or they will be treated as tools.
- **The schema is the validation.** `Literal` aliases and `Field(ge=, le=)`
  become enums and bounds in the MCP tool schema, so the client is refused before
  a call is billed. `domain/constraints.py` only holds what JSON Schema cannot
  express: parsing a free-form size, refusing transparent with jpeg, and touching
  the filesystem.
- **File paths as the interface.** Tools return paths, never bytes. An image never
  enters the conversation, so passing it between tools costs nothing.
- **The extension follows the bytes.** `ImageStore.sniff_format` reads the magic
  bytes and names the file after what actually arrived. The API used to answer webp
  requests with PNG, and a `.webp` file holding PNG bytes breaks the next tool that
  opens it. Measured again on 2026-09-16: webp comes back as real webp, so this is
  insurance against a regression rather than a workaround for a live bug.
- **Errors surface as `ToolError`.** The `as_tool_errors` decorator in
  `tools/_errors.py` catches `ImageError` and nothing else, so a defect in this
  server crashes instead of being dressed up as something the caller did wrong.
  FastMCP passes the message through untouched, which is what lets a calling agent
  fix its own call. `translate_sdk_error` is total for the same reason: it always
  returns an error to raise, so no SDK exception can cross the adapter boundary.
- **Async all the way.** `AsyncOpenAI`, awaited directly. One client is shared;
  each adapter narrows it with `with_options(timeout=...)`, which keeps a single
  connection pool while letting image calls and refinement calls have different
  budgets.

## The model, and where it is decided

Two variants, chosen per call: `ImageModel` in `domain/types.py` is the Literal,
`DEFAULT_MODEL` is `gpt-image-2.5-flare`. Flare is the default because it is the
fastest and the one OpenAI suggests for everyday work, not because it is cheaper.
The two bill identically per token (measured 2026-09-16: same 196 output tokens at
low quality and 1024x1024; flare 8 to 10 s, sunburst 9 to 13 s). Never write that
flare is cheaper.

The snapshot is pinned per process: `GPT_IMAGE_SNAPSHOT`, a `YYYY-MM-DD` date such
as `2026-09-08`, is appended to whichever alias a call names. `resolve_model_id` in
`domain/model.py` is the only place that join happens, so tests assert the exact id
the SDK received in one function. The format is checked once, by
`Field(pattern=SNAPSHOT_PATTERN)` on `Settings.snapshot`: a malformed value is a
pydantic `ValidationError` at startup, so the server never runs with a snapshot that
would 404 every call, and `resolve_model_id` is a plain join with no second check.
The pattern keeps a `$` anchor on purpose: pydantic's Rust engine reads it as the end
of the text, so `2026-09-08\n` is refused, and neither engine compiles the other's
end-of-text escape. A well-formed date that names no snapshot 404s upstream. There is
no environment variable for the variant.

Adapters receive `snapshot` at construction and the alias on each call
(`ImagesClient.generate/edit(model=...)`, `ResponsesImageClient.start/continue_turn(image_model=...)`,
named apart from the chat model). Tools never see a resolved id.

## What gpt-image-2.5 accepts and refuses

All measured against the live API on 2026-09-16. Do not reintroduce a refused one.

Refused, 400 before billing:

- `input_fidelity` (`invalid_input_fidelity_model`): the model always works at high
  fidelity.
- `response_format` and `style` (`unknown_parameter`): DALL-E parameters, and
  DALL-E was shut down in May 2026.
- `background="transparent"` with `output_format="jpeg"`
  (`invalid_transparent_background_output_format`). `validate_background` refuses
  it locally so the caller gets the fix in one message.

Accepted, and exposed:

- `background="transparent"` returns a real RGBA PNG (colour type 6, 72% of pixels
  fully transparent). `Background` has three values.
- `moderation` on `/v1/images/edits`. The installed SDK's `images.edit()` has no
  keyword for it yet, so it travels in `extra_body`, which the SDK merges into the
  multipart form. Tests assert `kwargs["extra_body"] == {"moderation": ...}` on
  edit and `kwargs["moderation"]` on generate. Move it to a plain kwarg when the SDK
  types it.
- `quality` in six values: `auto`, `low`, `medium`, `high`, `xhigh`, `max`. The last
  two are why `openai>=3.10` is the floor; the ids were already typed `str`.
- Free-form sizes: both edges divisible by 16, longest edge at most 3840, ratio
  within 1:3 to 3:1. The first two rules were seen on the wire with code
  `invalid_value`, in that order, and `validate_size` quotes the API's sentence
  verbatim after the offending size, so tests match on the full sentence. The ratio
  bound is enforced on the documented value only: the edge check preempted every
  probe. `1280x720` was accepted and billed 106 output tokens against 196 for
  1024x1024.
- Inside the Responses `image_generation` tool object, `model` (both variants, with
  `chat-latest` as primary) and `quality` are confirmed keys. The output item echoes
  `quality`, `size`, `output_format`, `background` and `revised_prompt` but no model
  field, so `refine_image` cannot confirm which variant drew.

`revised_prompt` is `null` on `generate_image` and `edit_image`, and populated on
`refine_image`, a property of the Responses API rather than an oversight.

`refine_image` runs on a second, mainline chat model, because an image model cannot
be the primary model of a Responses call. It defaults to `ORCHESTRATOR_MODEL`,
`chat-latest`, the one alias that never needs bumping, and `GPT_IMAGE_REFINE_MODEL`
pins an exact id when the moving alias drifts. Verified accepted on 2026-08-14:
`chat-latest`, `gpt-5.6` (resolves to `gpt-5.6-sol`), `gpt-5.6-sol`, `-terra`,
`-luna`. Note `/v1/models` is not authoritative here: it omits `gpt-5.6`, which
works, and lists `gpt-5.3-chat-latest`, which 404s.

## Commands

```bash
make install   # uv sync --all-extras
make hooks     # install the gitleaks pre-commit hook (core.hooksPath)
make check     # lint + test, on the PC before merging and tagging
make lint      # ruff check, ruff format --check, mypy
make test      # pytest, fully mocked, never hits the network
make run       # start the server on stdio
make build     # uv build
```

## Testing

No unit tests: every test drives the real MCP surface, `fastmcp.Client(server)` calling tools by
name. The single seam is `create_server(settings, sdk=...)`, which injects a mock
in place of `AsyncOpenAI`; there is no `patch()` on an import path. Tests assert on
what was sent to the SDK as much as on what came back, because half the contract is
about parameters this server must never send. Build `Settings(snapshot="2026-09-08")`
to assert a dated id and `Settings()` to assert the bare alias.

Building SDK exceptions in tests needs a duck-typed response object, not a real
one: `openai` 3.x runs on HTTPX2 and constructing a genuine response is a trap.

## Publishing

Version lives in `pyproject.toml` only. A published GitHub release triggers
`release.yml`, which checks the tag against that version, builds,
then uploads through PyPI trusted publishing. No token exists anywhere.
Nothing on GitHub lints or tests: run `make check` on the PC before tagging.
