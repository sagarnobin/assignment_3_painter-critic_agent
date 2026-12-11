# Painter–Critic: a multi-agent drawing system

Two ADK agents draw a winter village together on a 200x200 canvas. The **Painter** draws with
shape tools, the **Critic** looks at the actual image and gives feedback, and the Painter
improves the picture in the next round.

## 1. Where the deliverables are

| Deliverable | Location |
| --- | --- |
| Source code (start with `main.py`) | [main.py](main.py), [agents.py](agents.py), [canvas.py](canvas.py), [logger.py](logger.py), [config.py](config.py) |
| Pinned requirements | [requirements.txt](requirements.txt) |
| Saved images from all rounds | [outputs/output_1/](outputs/output_1/) (`round_001.png`, `round_002.png`, ...) |
| Full Painter–Critic conversation log | [outputs/output_1/conversation_log.txt](outputs/output_1/conversation_log.txt) |
| Round summary: scores and every Critic review (extra) | [outputs/output_1/rounds_log.md](outputs/output_1/rounds_log.md) |
| Approach, design pattern and tools | Sections 3 to 5 below |
| How to run | Section 2 below |
| Observations on the images | Section 6 below |

Where each grading criterion is covered:

| Criterion | Where to look |
| --- | --- |
| Agent architecture | `PAINTER_INSTRUCTION`, `CRITIC_INSTRUCTION` and `build_root_agent` in [agents.py](agents.py) |
| Multimodal critic | `attach_canvas_image` in [agents.py](agents.py) sends the real image to both agents |
| Iterative improvement | The round images, and Section 6 |
| Image generation and tools | The 8 tools at the end of [canvas.py](canvas.py); `save_round_image` in [agents.py](agents.py) |
| ADK framework usage | `LoopAgent` in [agents.py](agents.py); one `runner.run_async` call in [main.py](main.py) |
| Documentation and reproducibility | This file |

## 2. How to run

**You need:** Python 3.11 or newer (tested with 3.12 on Windows 11), a Lehmus API key, and the
University of Oulu network or VPN. The model can only be reached from that network.

**Step 1. Open a terminal in this folder** (the one with `main.py`).

**Step 2. Create a virtual environment and install the packages.**

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**Step 3. Add your API key.** Copy `.env.example` to a new file named `.env`, then replace
`your-key-here` with your key:

```
LEHMUS_API_KEY=your-key-here
```

**Step 4. Connect to the university network or VPN.**

**Step 5. Quick test with two rounds** (about 3 minutes):

```powershell
.venv\Scripts\python main.py --max-rounds 2 --out test_run
```

**Step 6. Full run:**

```powershell
.venv\Scripts\python main.py
```

On macOS or Linux, use `.venv/bin/python` in steps 5 and 6.

A full run takes about 75 seconds per round, so roughly 15 to 40 minutes. It ends when the Critic
calls `exit_loop` or after 30 rounds. Every full run creates a **new** folder (`outputs/output_N`
with the next free number), so the submitted results are never overwritten. The pictures differ
a little each time because the model's answers vary.

| Option | Meaning |
| --- | --- |
| `--max-rounds N` | Stop after at most N rounds (default 30) |
| `--out FOLDER` | Write to this folder instead of a new one. Run files already in it are replaced |

| Problem | Fix |
| --- | --- |
| `LEHMUS_API_KEY is missing` | Check that `.env` is in the same folder as `main.py` and contains your key |
| Connection error or timeout | Connect to the university network or VPN |

## 3. Subject prompt

> A snowy mountain valley in winter daylight with a small village getting ready for Christmas.

Both agents also get this target list:

1. Pale blue sky with a low winter sun
2. Grey and white triangle mountains with snow caps
3. White snowy ground across the lower part
4. 3 to 4 small houses: rectangles with triangle roofs, snow on the roofs, warm yellow windows
5. Pine trees made of stacked green triangles
6. One decorated Christmas tree with coloured light dots and a yellow star
7. Optional: small white snowflake dots

## 4. Approach and design pattern

### Generator–critic loop

```
            +------------------ LoopAgent (max 30 rounds) ------------------+
            |                                                               |
            |   Painter  -- draws with tools -->  canvas                    |
            |      ^                                 |                      |
            |      | critique                        | image                |
            |      +------------ Critic <------------+                      |
            |                      |                                        |
            +----------------------|----------------------------------------+
                                   +--> exit_loop: picture is good enough
```

We chose the generator–critic pattern because drawing is hard to get right in one attempt but
easy to judge once it can be seen. Separate roles also keep the model from grading its own work
in the same step.

- **Rounds:** ADK's `LoopAgent` runs the Painter and then the Critic each round. `main.py` calls
  `runner.run_async` once and only reads the events, so there is no manual round loop.
- **Stopping:** the Critic calls ADK's built-in `exit_loop` tool, or `max_iterations=30` is reached.
- **Feedback:** the Critic's reply is saved in the session state with `output_key="critique"`, and
  ADK inserts it into the Painter's next instruction through `{critique?}`.
- **Short context:** both agents use `include_contents="none"`, so each request holds only the
  current round, the latest feedback and the latest image. Requests stay small over many rounds.

ADK 2.14.1 marks `LoopAgent` as deprecated, so `main.py` hides that warning.

### The two agents

| | Painter | Critic |
| --- | --- | --- |
| Knows it is | drawing on a canvas | evaluating a picture |
| Sees | the canvas with a coordinate grid | the clean canvas |
| Tools | 8 drawing tools | `exit_loop` only |
| Gets | the Critic's feedback and this round's task | this round's task |
| Produces | drawing calls and a one-line summary | a score, what works, what to change, next steps |

**Building up in stages.** Early versions drew nearly everything in round 1 and had little left to
improve. Each round now also has a task (`STAGES` in `agents.py`): backdrop, houses, trees,
decorations, sky and light, mountain depth, house details, tree details, village life, and final
polish. A callback sets the task for the round. The Critic's feedback is always handled first, and
from round 10 the Critic leads the polishing.

### How the agents see the canvas

Before every model call, `attach_canvas_image` (a `before_model_callback`) adds the current canvas
as a PNG `types.Part` with `inline_data`. LiteLLM converts it to the OpenAI vision format. The image
is enlarged three times so small details are visible; the canvas itself stays 200x200. A list of
the objects and their positions comes with it, so the agents do not have to guess coordinates.

## 5. Tools and why

| Tool | Used for |
| --- | --- |
| `fill_background` | The base colour behind everything |
| `draw_rectangle` | Walls, windows, doors, ground |
| `draw_gradient` | Sky and ground that fade between two colours |
| `draw_ellipse` | Sun, lights, snowman, snowflakes |
| `draw_line` | Window bars, path |
| `draw_polygon` | Mountains, roofs, trees, star |
| `erase_object` | Removing one object cleanly |
| `move_object` | Fixing overlaps without redrawing |

- **Shapes instead of pixels:** a scene needs 40,000 pixels but only a few dozen shapes, and the
  model can reason about shapes such as "a roof on top of a wall".
- **Simple arguments:** flat numbers and colour names make the tool calls reliable.
- **Named objects:** each shape belongs to an object such as `house_1`, and the picture is redrawn
  from the list of objects. Erasing or moving one restores what was behind it.
- **Layers:** the object's name decides its depth, so a cloud added late still goes behind a mountain.
- **See-through colours** (such as `#5b7aa050`) give soft shadows, glow and smoke.
- **Forgiving errors:** a bad colour or point returns `error: ...` instead of crashing the run, so
  the model can try again.

## 6. Observations

These observations are about the submitted run in `outputs/output_1`: **10 rounds, 160 tool calls,
no tool errors**, stopped by the Critic with `exit_loop`.

| Round 1 (score 2) | Round 3 (score 5) | Round 5 (score 5) | Round 8 (score 8) | Round 10 (score 9) |
| --- | --- | --- | --- | --- |
| ![Round 1](outputs/output_1/round_001.png) | ![Round 3](outputs/output_1/round_003.png) | ![Round 5](outputs/output_1/round_005.png) | ![Round 8](outputs/output_1/round_008.png) | ![Round 10](outputs/output_1/round_010.png) |

| Round | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Critic score | 2 | 4 | 5 | 6 | 5 | 6 | 7 | 8 | 9 | 9 |

### What went well

- **Clear progress.** The picture grows from a plain backdrop into a village with a gradient sky,
  clouds, doors, chimneys, tree shadows, a path and a snowman.
- **The feedback loop works.** In round 3 the Critic said the trees overlapped the houses, and the
  Painter moved them. In round 4 it saw that the roof snow was floating above the roofs, and in
  round 5 the Painter redrew all three houses correctly.
- **Mistakes disappear cleanly.** Erased and moved objects leave no marks behind.
- **The score follows the picture.** It dropped from 6 to 5 in round 5 even though the sky improved,
  because the new sun glow ran off the canvas edge.

### What went wrong

- **The Critic sometimes misreads small details.** In rounds 9 and 10 it asked for an orange
  "snowflake" to be made white. It was the snowman's carrot nose.
- **Bad advice makes the picture worse.** In round 6 the Critic wanted the snowdrifts to be light
  grey. The Painter obeyed with two big grey rectangles, and part of the snow has looked like a
  grey floor since round 7.
- **Shading went too far.** In round 6 the Painter darkened both whole mountains instead of one side
  of each, so the white snow caps turned grey.
- **Small details miss their target.** The window bars added in round 7 do not line up with the
  windows, and the chimney smoke looks like grey spots on the mountains.
- **The Painter sometimes overstates its work.** In round 4 it reported adding snow to the roofs, but
  the snow was floating in the air. This is why a separate Critic that sees the image is useful.
- **The Critic is generous.** It gave 9/10 and stopped while still asking for one more change.

### What we learned while building it

| Problem in earlier test runs | What fixed it |
| --- | --- |
| Corrections were painted over old shapes and the picture became a mess (scores jumped between 4 and 9 over 15 rounds) | Named objects with `erase_object` and `move_object` |
| The model guessed coordinates badly | A list of object positions sent with the image, plus a grid for the Painter |
| Almost everything was drawn in round 1, so later rounds had little to improve | One task per round (`STAGES`) |
| In one run the Painter repeated the same task 200+ times in a single round | The task is given once per round, with at most 4 Painter model calls per round |

## 7. Files

| File | Purpose |
| --- | --- |
| `main.py` | Entry point: command-line options and the single `runner.run_async` call |
| `agents.py` | Painter and Critic instructions, callbacks and the `LoopAgent` |
| `canvas.py` | The 200x200 canvas and the 8 drawing tools |
| `logger.py` | Writes the conversation log and the round summary |
| `config.py` | Model settings, subject prompt and target list |
| `requirements.txt` | Pinned package versions |
| `.env.example` | Template for the API key file |
