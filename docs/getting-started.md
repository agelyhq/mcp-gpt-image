# Getting started

From nothing to a generated image, then to the same image edited and refined. Fifteen minutes,
most of it waiting on the API.

## What you need

Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), and an OpenAI API key belonging to an
organisation that has access to image models. A key that works for chat does not automatically
work here: image models are gated separately on some organisations, and the failure is a 401 or
a 403 rather than anything about images. Check the key first if you would rather not debug that
later.

## Install

The published package is `mcp-gpt-image` and the console script has the same name, so nothing
needs to be installed permanently:

```bash
uvx mcp-gpt-image --version
```

That downloads the package into a throwaway environment, prints the version and exits. If it
prints a version, the install story is over. Your MCP client will run the same command.

To work on the source instead:

```bash
git clone https://github.com/agelyhq/mcp-gpt-image.git
cd mcp-gpt-image
make install
cp .env.example .env    # then put your key in it
make run
```

`make run` starts the server on stdio. It will sit there reading its standard input and saying
nothing, which is correct: an MCP server over stdio has no console interface. Ctrl-C to stop it.

## Register it with a client

For Claude Code, one command:

```bash
claude mcp add gpt-image \
  -e OPENAI_API_KEY=sk-... \
  -e GPT_IMAGE_OUTPUT_DIR=/home/you/images \
  -- uvx mcp-gpt-image
```

For any other MCP client, the same thing as JSON:

```json
{
  "mcpServers": {
    "gpt-image": {
      "command": "uvx",
      "args": ["mcp-gpt-image"],
      "env": {
        "OPENAI_API_KEY": "sk-...",
        "GPT_IMAGE_OUTPUT_DIR": "/home/you/images"
      }
    }
  }
}
```

Set `GPT_IMAGE_OUTPUT_DIR` to an absolute path. The default is `./generated-images`, relative to
whatever working directory your client happens to start the server in, and that directory is
rarely the one you think it is. An absolute path removes the question. The directory is created
on the first save, so it does not have to exist yet.

Restart the client, and it should list three tools: `generate_image`, `edit_image` and
`refine_image`.

## Your first image

Ask for something:

```
Generate a wide banner of a lighthouse in a storm, 1536x1024.
```

The agent calls `generate_image(prompt="a wide banner of a lighthouse in a storm",
size="1536x1024")`, and gets back a list with one entry:

```json
[
  {
    "path": "/home/you/images/20260814_142233_051182_a_wide_banner_of_a_lighthouse_in_a_1.png",
    "output_format": "png",
    "revised_prompt": null
  }
]
```

Open the file. The name is the UTC timestamp down to the microsecond, a slug of the prompt, and
the index within the call, which is what makes two simultaneous calls with the same prompt
impossible to collide. The path is absolute, and it is the only thing you ever have to pass
around: no image bytes enter the conversation, so handing this picture to the next tool is free.

The first call is a good moment to check the timeout. gpt-image-2.5 plans before it draws, and a
detailed prompt at a large size can take well over a minute. The default budget is 300 seconds.

It also ran on `gpt-image-2.5-flare`, the fastest variant and the default. Every tool takes a
`model`, and the other value, `gpt-image-2.5-sunburst`, is the one to reach for when an edit has
to respect its source closely or a scene is dense with small detail. Same price per token,
longer wait; [tools.md](tools.md) has the comparison.

## Edit it

`edit_image` takes local paths and one instruction. Composition is the same call as correction:
pass several images and let the prompt decide what each contributes.

```
Take that banner and put the logo from ~/brand/logo.png in the bottom right corner.
```

```
edit_image(
  prompt="place the logo in the bottom right corner, keeping it crisp",
  image_paths=[
    "/home/you/images/20260814_142233_051182_a_wide_banner_of_a_lighthouse_in_a_1.png",
    "/home/you/brand/logo.png"
  ],
  model="gpt-image-2.5-sunburst"
)
```

The result has the same shape as `generate_image`: a list of `{path, output_format,
revised_prompt}`. Both inputs are processed at full fidelity, which is why the logo survives
legibly. There is no fidelity setting to raise, because gpt-image-2.5 has only the one mode.
Sunburst is named here because a logo placement is exactly the kind of edit where the source
must come through untouched; flare would have done it faster, and for a rough draft that is the
right call.

## Refine it

When one instruction will not be the last one, start a session instead:

```
Start a refinement session on the banner: make the sea rougher.
```

```
refine_image(
  instruction="make the sea rougher",
  image_paths=["/home/you/images/20260814_142233_051182_a_wide_banner_of_a_lighthouse_in_a_1.png"]
)
```

This returns one object rather than a list, and it carries a session id:

```json
{
  "path": "/home/you/images/20260814_143010_774219_make_the_sea_rougher_1.png",
  "session_id": "resp_0a1b2c3d4e5f60718293a4b5c6d7e8f9",
  "output_format": "png",
  "revised_prompt": "Edit the provided image: keep the lighthouse, the headland and the storm exactly as they are, and raise the sea state, with taller breaking waves and heavier spray against the rocks..."
}
```

Note the `revised_prompt`. It was `null` on the generation above and it is filled in here,
because only `refine_image` gets one back from the API. It is how the model restated your
instruction to itself, and it is the cheapest way to find out that "rougher" was read as
something you did not mean.

Keep that id. The next correction is one line, with no image attached and no prompt rewritten:

```
refine_image(
  instruction="darken the sky and add a small boat on the left",
  session_id="resp_0a1b2c3d4e5f60718293a4b5c6d7e8f9"
)
```

Every turn returns a session id. Use the newest one. The full lifecycle, the cost trade-off and
what to do when a session expires are in [refinement.md](refinement.md).

## Habits worth forming early

**Pass paths, never bytes.** The whole design rests on it. A path costs a handful of tokens and
is valid input to every tool here.

**Read `output_format` from the result.** Not from your request. The API answered webp requests
with PNG bytes for a while, and although it no longer does as of August 2026, this server still
names files after the bytes that actually arrived rather than after what was asked. The result
is the authoritative answer either way, and [troubleshooting.md](troubleshooting.md) explains
why the opposite would be worse.

**Pair `transparent` with png or webp.** `background="transparent"` gives a real alpha channel,
but JPEG cannot hold one and the API refuses the pair. This server refuses it first, with a
message naming the two formats that work, so the mistake costs a local error and not a round
trip.

**Choose the variant per call, not per project.** Flare for anything you will look at and redo,
sunburst for the edit that has to land. They cost the same, so there is no saving in forcing one
everywhere.

**Use `n` instead of looping.** One call with `n=5` returns five variations and five paths. Five
calls with `n=1` cost the same in images and more in round trips.

## Next

- [tools.md](tools.md), every parameter of the three tools
- [refinement.md](refinement.md), the multi-turn loop in detail
- [configuration.md](configuration.md), every environment variable
- [troubleshooting.md](troubleshooting.md), when something comes back wrong
