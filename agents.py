"""Painter and Critic agents, their callbacks, and the loop that runs them."""
from pathlib import Path

from google.adk.agents import LlmAgent, LoopAgent
from google.adk.models import LlmResponse
from google.adk.tools import exit_loop
from google.genai import types

import canvas
from config import SUBJECT_PROMPT, TARGET_LIST, get_model

SUBJECT = f"Subject: {SUBJECT_PROMPT}\nTarget list:\n{TARGET_LIST}"

# Model calls the Painter may make in one round (each can hold many tool calls).
MAX_PAINTER_STEPS = 4

# What each round adds, so the picture grows step by step. Later rounds use the last entry.
STAGES = [
    "Backdrop ONLY: sky, low sun, 2 mountains with snow caps, and the snowy ground. Plain shapes. "
    "Do NOT draw any houses, trees or snowflakes yet.",
    "Village: add 3 houses with walls, dark roofs, snow on the roofs and yellow windows. "
    "Do NOT draw any trees yet.",
    "Trees: add 2 or 3 plain pine trees and one plain Christmas tree (no decorations yet).",
    "Christmas: add a yellow star and 8 evenly spaced coloured light dots to the christmas_tree.",
    "Light and sky: add a sky gradient (deeper blue at the top, pale warm colour at the horizon), "
    "a soft see-through glow around the sun, and 2 soft clouds.",
    "Depth: shade the side of each mountain away from the sun with a darker see-through polygon "
    "(#30406050), "
    "add a pale far mountain range (mountain_far) and a ground gradient with 2 soft snowdrifts.",
    "House details: add a door, a chimney on the roof, window cross-bars, and a darker "
    "see-through strip down the shaded side of each wall.",
    "Tree details: add a trunk, snow on the branch edges, and darker shading on one side of each "
    "pine; add a soft see-through blue shadow on the snow under each tree and house.",
    "Life: add a small snowman in an empty spot, a winding snowy path from the houses, soft "
    "see-through chimney smoke, and a wreath on one door.",
    "Final polish: add small snowflakes over the scene, warm see-through glow around the windows, "
    "and whatever the Critic says would make the picture more beautiful.",
]

# {critique?} and {stage?} (not f-strings) are filled in by ADK from the session state.
PAINTER_INSTRUCTION = (
    """You are the Painter. You draw on a 200x200 pixel canvas using your drawing tools, and make
the picture a little richer and more realistic every round.
(0,0) is the top-left corner, x goes right, y goes down. Coordinates are 0-199.
The current canvas is attached as an image (enlarged). Look at it before you draw. Grey grid
lines and numbers show canvas coordinates every 50 pixels; they are not part of the drawing.

"""
    + SUBJECT
    + """

Your task this round:
{stage?}

Critic feedback from the last round (empty in round 1):
{critique?}

Names: every shape belongs to a named object. Give all shapes of one thing the same name, and use
one name per house and tree. The first word decides the layer, from back to front: sky, sun,
cloud, mountain, ground, path / snowdrift / shadow, smoke, house, pine / christmas_tree, snowman,
snowflake. Examples: mountain_1, house_2, shadow_house_2, pine_1. The current objects and
their positions are listed with the image.

Rules:
- First fix what the Critic asked for, then do this round's task. Do only this round's task: do
  not draw things ahead of time. Leave everything else alone.
- To add detail to an object, draw more shapes with that object's name. Do not erase it first.
- Only if an object is drawn wrong: call erase_object, then draw that whole object again with all
  its details and the same name.
- To change where an object is: call move_object once, with the new left and top edge.
- Never erase an object to solve an overlap. Never hide a mistake under a new shape.
- The Critic's coordinates are only estimates. Trust the listed object positions, and work out the
  position of every detail from its object's listed position.
- For soft light, shadow and smoke use see-through colours with 8 hex digits, the last two being
  the strength: #ffffff40 is faint, #ffffff90 is strong. Shadows on snow: #5b7aa050.
- Ground: very light blue-white (#e8f1f8) from y 120 down. Roof snow and snowdrifts are white.
- Keep two rows: houses between y 112 and y 157, trees between y 162 and y 196, all between
  x 5 and x 194. Spread them out so that no house or tree overlaps another.
- House recipe: wall (20,132)-(50,157), roof [[15,132],[35,114],[55,132]],
  snow [[24,127],[35,117],[46,127]], window (25,139)-(33,147). Leave room for a door on the right.
- Tree recipe: [[10,196],[24,182],[38,196]], [[13,187],[24,173],[35,187]], [[16,178],[24,163],[32,178]].
  Star and lights belong to christmas_tree; the lights lie on its green triangles.
- Make at most 30 tool calls per round.
- When done, reply with one line saying what you changed. Do not ask questions.
"""
)

CRITIC_INSTRUCTION = (
    """You are the Critic. You evaluate a drawing that grows step by step over about 10 rounds. The
attached image is the Painter's current 200x200 canvas, shown enlarged. Judge only what you can
see in the image. Always give canvas coordinates (0-199).

"""
    + SUBJECT
    + """

The Painter's task this round was:
{stage?}

Reply in exactly this format:
SCORE: <0-10>/10
WORKS WELL:
- <1 to 3 points>
TO CHANGE:
- <1 or 2 points, with the object name>
NEXT STEPS:
- <concrete instructions with object names, coordinates, sizes and colours>

Score the whole picture as finished art, strictly:
- 1-3: only a backdrop. 4-5: most of the target list. 6: every item 1-6, but flat and plain.
- 7: also believable light and depth (gradients, shading). 8: also rich detail on houses and trees.
- 9: also shadows, life and atmosphere. 10: nothing left to improve.

Give at most 2 fixes, the most important first: something broken, floating, overlapping or left
over, or else a detail that would make the picture more beautiful or realistic. Do not list things
as missing if the Painter's task has not reached them yet. Use the object names listed with the
image, and say whether to add detail, erase and redraw, or move. The list is only for names and
positions: judge the quality from the image itself. Houses standing in front of the mountains is
correct. Never ask to erase a tree or house just to make room. Do not ask for changes to things
that already look right.

Stopping rule: call the exit_loop tool only if ALL of these are true: the round is 10 or more,
every required item (1-6) is clearly present and whole, no house or tree overlaps another or is
cut off, and your SCORE is 9 or 10. Write your feedback first, then call it. Otherwise do not
call any tool. The current round number is given with the image.
"""
)


def attach_canvas_image(callback_context, llm_request):
    """Before each model call, add the current canvas PNG to the request."""
    # Only the Painter's copy has a coordinate grid; the Critic sees the clean picture.
    if callback_context.agent_name == "painter":
        png = canvas.get_grid_png_bytes()
    else:
        png = canvas.get_png_bytes()
    state = callback_context.state
    round_no = state.get("round", 1)
    task = ""
    if callback_context.agent_name == "painter":
        state["painter_steps"] = state.get("painter_steps", 0) + 1
        if state["painter_steps"] > MAX_PAINTER_STEPS:
            # Skip the model call and end the Painter's turn, so it cannot draw forever.
            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part(text="Drew this round's changes (step limit reached).")],
                )
            )
    if callback_context.agent_name == "painter" and state["painter_steps"] > 1:
        task = (
            "\n\nThis is the canvas after your tool calls this round. The task is done: do not "
            "repeat it. Call a tool only to repair a clear mistake. Otherwise reply now with one "
            "line saying what you changed, without calling tools."
        )
    elif callback_context.agent_name == "painter":
        # Repeated here, next to the image, because the model follows the last message best.
        task = (
            f"\n\nYour task for round {round_no}: {state.get('stage', '')}\n"
            "Fix the Critic's points, do ONLY this task, then stop. The target list describes "
            "the finished picture: leave its other items for later rounds."
        )
    llm_request.contents.append(
        types.Content(
            role="user",
            parts=[
                types.Part(
                    text=f"Current canvas (200x200), round {round_no}. "
                    f"Objects, back to front:\n{canvas.list_objects()}{task}"
                ),
                types.Part(
                    inline_data=types.Blob(mime_type="image/png", data=png)
                ),
            ],
        )
    )
    return None  # let the model call go ahead


def start_round(callback_context):
    """Before the Painter runs: count up the round number and set its task."""
    round_no = callback_context.state.get("round", 0) + 1
    callback_context.state["round"] = round_no
    callback_context.state["painter_steps"] = 0
    callback_context.state["stage"] = STAGES[min(round_no, len(STAGES)) - 1]


def build_root_agent(max_rounds: int, out_dir: Path) -> LoopAgent:
    """Build the Painter-Critic loop. Round images are saved in out_dir."""

    def save_round_image(callback_context):
        """After the Painter is done: save this round's canvas."""
        canvas.save_png(out_dir / f"round_{callback_context.state['round']:03d}.png")

    painter = LlmAgent(
        name="painter",
        model=get_model(),
        instruction=PAINTER_INSTRUCTION,
        tools=canvas.PAINTER_TOOLS,
        include_contents="none",
        before_agent_callback=start_round,
        before_model_callback=attach_canvas_image,
        after_agent_callback=save_round_image,
        output_key="painter_summary",
    )
    critic = LlmAgent(
        name="critic",
        model=get_model(),
        instruction=CRITIC_INSTRUCTION,
        tools=[exit_loop],
        include_contents="none",
        before_model_callback=attach_canvas_image,
        output_key="critique",
    )
    return LoopAgent(
        name="painter_critic_loop",
        sub_agents=[painter, critic],
        max_iterations=max_rounds,
    )
