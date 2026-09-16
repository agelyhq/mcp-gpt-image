# Tool reference

Three tools. `generate_image` draws from a prompt alone, `edit_image` changes or combines local
files in a single call, `refine_image` works on one image across several turns while the model
remembers what it drew.

Every tool returns file paths and never image bytes. A path returned by one tool is valid input
to another, which is how an image moves through a workflow without entering the conversation.

## Choosing between them

| You want to | Use | Why |
|---|---|---|
| Create a picture from a description | `generate_image` | Cheapest per image, and `n` gives you variations in one call. |
| Make one specific change to files you have | `edit_image` | One round trip, and a mask if the change is local to a region. |
| Merge several pictures into one | `edit_image` | Up to 16 inputs, the prompt decides what each contributes. |
| Correct the same picture repeatedly | `refine_image` | The session remembers, so turn two is an instruction rather than a prompt. |

The dividing line between `edit_image` and `refine_image` is the number of turns you expect, not
the difficulty of the change. One instruction: `edit_image`. Three or more: `refine_image`.
[refinement.md](refinement.md) works through the trade-off in full.

## The model parameter

All three tools take `model`, and it accepts exactly two values.

| Value | Built for | When to pick it |
|---|---|---|
| `gpt-image-2.5-flare` | Speed. The default. | Everyday generation, drafts, variations with `n`, anything you will look at and iterate on. |
| `gpt-image-2.5-sunburst` | Precision. | Edits that must respect their source, several subjects that must stay consistent, small text, detail-dense scenes. |

Both bill the same per token, on output, on text input and on image input, and the same request
costs the same number of output tokens on either. Measured on 2026-09-16 at `quality="low"` and
1024x1024, flare answered in 8 to 10 seconds and sunburst in 9 to 13. So the trade is time
against fidelity, never money, and the default is flare because it is quick, not because it is
cheap.

The variant is chosen per call so a workflow can draft on flare and hand the chosen draft to
sunburst for the careful edit. Both ids are resolved against `GPT_IMAGE_SNAPSHOT` before they are
sent, see [configuration.md](configuration.md).

## generate_image

Draws one or more images from text and saves them.

| Parameter | Type | Allowed values | Default | Behaviour |
|---|---|---|---|---|
| `prompt` | string | up to 32,000 characters | required | What to draw. Detail helps: the model follows long, specific prompts better than short ones. |
| `model` | string | `gpt-image-2.5-flare`, `gpt-image-2.5-sunburst` | `gpt-image-2.5-flare` | See [The model parameter](#the-model-parameter). |
| `size` | string | `auto`, a preset, or `WIDTHxHEIGHT` | `auto` | See [Sizes](#sizes) below. |
| `quality` | string | `auto`, `low`, `medium`, `high`, `xhigh`, `max` | `auto` | Each step up costs more output tokens and takes longer. `xhigh` and `max` are for fine detail at large sizes. `auto` lets the model decide from the prompt. |
| `output_format` | string | `png`, `jpeg`, `webp` | `png` | The format requested. What lands on disk can differ, see [Results](#results). |
| `output_compression` | integer | 0 to 100 | `100` | Only sent for `jpeg` and `webp`. Silently irrelevant for `png`, which is lossless. |
| `background` | string | `auto`, `opaque`, `transparent` | `auto` | `transparent` gives a real alpha channel and needs `png` or `webp`; `opaque` forces a filled background. See [Backgrounds](#backgrounds). |
| `moderation` | string | `auto`, `low` | `auto` | `low` relaxes the default filtering. Useful when legitimate prompts keep being refused. |
| `n` | integer | 1 to 10 | `1` | Variations drawn in one call. Each one is saved as its own file. |

Returns a **list** of results, one per image, in the order the API produced them.

## edit_image

Modifies local images, or composes several of them into one, and saves the result.

| Parameter | Type | Allowed values | Default | Behaviour |
|---|---|---|---|---|
| `prompt` | string | up to 32,000 characters | required | What to change, add, remove, or how to combine the inputs. |
| `image_paths` | list of strings | 1 to 16 paths | required | Local files, `.png` `.jpg` `.jpeg` `.webp`, each under 50 MB. Checked before the call. |
| `mask_path` | string or null | a PNG under 4 MB | `null` | Transparent areas mark what to repaint. Must match the dimensions of the first image. |
| `model` | string | `gpt-image-2.5-flare`, `gpt-image-2.5-sunburst` | `gpt-image-2.5-flare` | Sunburst is the variant built for edits that must respect the source. See [The model parameter](#the-model-parameter). |
| `size` | string | `auto`, a preset, or `WIDTHxHEIGHT` | `auto` | See [Sizes](#sizes). |
| `quality` | string | `auto`, `low`, `medium`, `high`, `xhigh`, `max` | `auto` | Same meaning as on `generate_image`. |
| `output_format` | string | `png`, `jpeg`, `webp` | `png` | The format requested, see [Results](#results). |
| `output_compression` | integer | 0 to 100 | `100` | Only sent for `jpeg` and `webp`. |
| `background` | string | `auto`, `opaque`, `transparent` | `auto` | Same meaning as on `generate_image`, same `png` or `webp` requirement for `transparent`. |
| `moderation` | string | `auto`, `low` | `auto` | Accepted on the edits endpoint for gpt-image-2.5, measured 2026-09-16. Same meaning as on `generate_image`. |
| `n` | integer | 1 to 10 | `1` | Variations produced in one call. |

Returns a **list** of results, same shape as `generate_image`.

There is no `input_fidelity`: gpt-image-2.5 always processes input images at high fidelity, so
faces, logos and lettering survive an edit without anything to switch on. Sending the parameter
gets a 400 from the API, so it is not in the schema.

Passing one image means "change this image". Passing several means "build one image out of
these", and the prompt is what says which contributes what: name them by their content ("put
the logo from the second image in the corner of the first"), because the model has no filenames
to reason about.

A mask is only worth it when the change is confined to a region and the rest must be untouched
pixel for pixel. It is an ordinary PNG with an alpha channel, where transparent means repaint
and opaque means keep. Dimensions must match the first input image, and that check belongs to
the API rather than to this server, because verifying it locally would mean decoding the image.

## refine_image

Refines an image over several turns, keeping the thread with the model.

| Parameter | Type | Allowed values | Default | Behaviour |
|---|---|---|---|---|
| `instruction` | string | up to 32,000 characters | required | What to draw, or what to change since the last turn. |
| `session_id` | string or null | an id from a previous call | `null` | Continues that session. Omit it to start a new one. Must start with `resp_`. |
| `image_paths` | list of strings or null | 1 to 16 paths | `null` | Local images to start the session from. **Rejected when `session_id` is given**, because the session already holds the image and the two describe different starting points. |
| `model` | string | `gpt-image-2.5-flare`, `gpt-image-2.5-sunburst` | `gpt-image-2.5-flare` | The variant that draws this turn. It can change between turns of one session. See below. |
| `quality` | string | `auto`, `low`, `medium`, `high`, `xhigh`, `max` | `auto` | Only sent when it is not `auto`, so `auto` means "let the model decide" rather than a value on the wire. |

Returns a **single object**, not a list. There is no `n`: a conversation refines one image.

Turn one takes an `instruction` and optionally `image_paths`. Turn two and after take an
`instruction` and the `session_id` from the previous turn. Every turn returns a fresh
`session_id`, and it is the newest one you should carry forward. The full workflow is in
[refinement.md](refinement.md).

`model` here names the variant handed to the `image_generation` tool inside the Responses call,
not the chat model that steers the conversation; that one is `GPT_IMAGE_REFINE_MODEL`. Both
variants were accepted by the tool on 2026-09-16. One caveat, measured the same day: the image
item that comes back echoes `quality`, `size`, `output_format` and `background`, but carries no
model field, so the response cannot prove which variant drew. The server sends what you asked
for and has no way to check it afterwards.

Framing and format are deliberately absent here. `size` and `output_format` belong to
`generate_image` and `edit_image`, where the API contract documents them; inside the Responses
image tool only `model` and `quality` are confirmed configuration keys, and this server does not
send parameters it cannot vouch for.

## Sizes

`generate_image` and `edit_image` both accept the same three shapes of value.

| Form | Examples | Notes |
|---|---|---|
| `auto` | `auto` | The model picks a size from the prompt. The default. |
| A preset | `1024x1024`, `1536x1024`, `1024x1536` | Square, landscape, portrait. Always accepted. |
| Any `WIDTHxHEIGHT` | `1280x720`, `1536x864`, `3840x2160`, `1024x3072` | Subject to the four rules below. |

A custom size must satisfy all of:

- both edges are multiples of 16
- the longest edge is at most 3840
- the aspect ratio stays between 1:3 and 3:1
- both parts parse as integers, so `1536 x 864` and `1536X864` are not accepted

So `1280x720` passes, `1000x1000` fails on the multiple, `4096x1024` fails on the edge, and
`3840x1024` fails on the ratio. Checked in this server in the order the API applies them
(measured 2026-09-16: divisibility first, then the longest edge), so a malformed size costs a
validation error rather than a billed round trip and the message matches what OpenAI would have
said. The ratio rule is enforced on the documented value alone: every probe that day was stopped
by the edge check before the API got as far as the ratio, so the exact upstream wording for it
has not been seen.

Pixel count drives the cost. At `quality="low"`, `1280x720` billed 106 output tokens against
196 for `1024x1024`, measured 2026-09-16, so a free-form size that matches your layout is
usually cheaper than a preset you then crop. Large edges are also the slow end: budget for them
in `GPT_IMAGE_TIMEOUT`.

## Backgrounds

`background` takes `auto`, `opaque` or `transparent`.

`transparent` produces a genuine alpha channel. Measured on 2026-09-16, a transparent request
on flare came back as an RGBA PNG (colour type 6) with 72% of its pixels fully clear, which is a
cut-out subject you can composite without a background remover.

It needs an output format that can carry alpha, so `png` or `webp`. With `output_format="jpeg"`
the API refuses the combination with a 400, unbilled, and this server refuses it first:

```
A transparent background needs an alpha channel, which 'jpeg' lacks. Use output_format
png or webp, or set background to opaque or auto.
```

`opaque` forces a filled background even when the prompt reads like a sticker or a logo, and
`auto` leaves the decision to the model.

## Results

`generate_image` and `edit_image` return a list of these. `refine_image` returns one, with an
extra field.

| Field | Type | Present on | Meaning |
|---|---|---|---|
| `path` | string | all three | Absolute path to the saved file. Valid input to any tool here. |
| `output_format` | string | all three | `png`, `jpeg` or `webp`: what the bytes on disk actually are. |
| `revised_prompt` | string or null | all three | The prompt the model rewrote for itself. Always `null` on `generate_image` and `edit_image`, always populated on `refine_image`. |
| `session_id` | string | `refine_image` | The OpenAI response id to pass to the next turn. |

**Only `refine_image` fills in `revised_prompt`.** The Images API returns no rewritten prompt on
gpt-image-2.5 (measured 2026-09-16, on both variants), so the field is `null` on every
`generate_image` and `edit_image` result and there is nothing to read there. The Responses API
behind `refine_image` does return one, a full rewrite of your instruction in the model's own
words, and that is a genuine reason to prefer refinement when you want to see how you were
understood rather than infer it from the picture.

**`output_format` describes the file, not the request.** The API answered webp requests with PNG
bytes for a period; measured again on 2026-09-16 it does not, and a webp request comes back as
real WEBP saved to a `.webp` file. The server nonetheless reads the magic bytes of what arrived
and names the file after them, because naming a file `.webp` on the strength of the request
would let an upstream regression put PNG data behind a `.webp` extension and break the next
program that opens it. So `output_format` in the result is authoritative: read it and you will
always be right, assume it matches your request and you are trusting the API to stay fixed.

Files are written into `GPT_IMAGE_OUTPUT_DIR`, created on first use, and named
`{YYYYMMDD_HHMMSS_ffffff}_{prompt slug}_{index}.{ext}`. The timestamp is UTC with microsecond
precision and the slug is the first 40 characters of the prompt reduced to lowercase
alphanumerics, so two concurrent calls with the same prompt cannot overwrite each other.

## Errors

Failures arrive as MCP tool errors carrying a readable message, not as a successful result with
an error field inside it. That distinction matters for an agent: a tool error is something it
can react to, while a success payload containing an error string usually gets treated as an
image that exists.

| Message starts with | Cause | What to do |
|---|---|---|
| `Rate limited by OpenAI:` | Too many requests or too many tokens per minute. | Wait and retry. Lower `n` if you are batching. |
| `OpenAI rejected the request:` | Bad parameters, or a content policy refusal. | The rest of the message is the API's own words. |
| `OpenAI refused the credentials:` | 401 or 403. | Check `OPENAI_API_KEY` and image model access on the organisation. |
| `OpenAI did not answer in time:` | The call exceeded the timeout. | Raise `GPT_IMAGE_TIMEOUT`, or ask for a smaller size or a lower quality. |
| `Session ... is unknown or expired` | The `session_id` is dead or was never valid. | Start a new session from the last saved file. |
| `The model answered without producing an image` | The reasoning model replied in text instead of drawing. | Phrase the instruction as an explicit request to draw. |
| `Invalid size ...` | Local validation, before any request. | The message names the rule. See [Sizes](#sizes). |
| `A transparent background needs an alpha channel` | Local validation. `transparent` with `jpeg`. | Switch `output_format` to `png` or `webp`. See [Backgrounds](#backgrounds). |
| `Image file not found:` | A path in `image_paths` or `mask_path` does not exist. | Use the absolute paths the tools return. |
| `image_paths cannot be combined with session_id` | Local validation. Both parameters were given to `refine_image`, and they name different starting points. | Drop `session_id` to start from those files, or drop `image_paths` to keep refining the session. |
| `The image could not be written to` | The output directory is read-only, missing or full. | Point `GPT_IMAGE_OUTPUT_DIR` at a writable directory. The message names the one that refused. |

Every one of these is worked through, with the full symptom, in
[troubleshooting.md](troubleshooting.md).
