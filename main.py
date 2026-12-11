"""Run the Painter-Critic drawing loop.

Each run is saved in its own new folder: outputs/output_1, outputs/output_2, ...
"""
import argparse
import asyncio
import sys
import warnings
from pathlib import Path

# ADK 2.14.1 marks LoopAgent as deprecated; the assignment requires it.
warnings.filterwarnings("ignore", category=DeprecationWarning)

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from agents import build_root_agent
from canvas import reset_canvas
from config import APP_NAME, MAX_ROUNDS, USER_ID
from logger import RunLogger

OUTPUTS = Path(__file__).resolve().parent / "outputs"


def next_output_dir(base: Path) -> Path:
    """Return the next unused base/output_N folder path."""
    used = [p.name.removeprefix("output_") for p in base.glob("output_*")]
    return base / f"output_{max((int(n) for n in used if n.isdigit()), default=0) + 1}"


def prepare_output_dir(out_dir: Path) -> None:
    """Create the folder and remove files left there by an earlier run."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("round_*.png", "conversation_log.txt", "rounds_log.md"):
        for old_file in out_dir.glob(name):
            old_file.unlink()


async def main():
    parser = argparse.ArgumentParser(description="Painter-Critic drawing loop.")
    parser.add_argument("--max-rounds", type=int, default=MAX_ROUNDS)
    parser.add_argument(
        "--out",
        type=Path,
        help="folder to write to; its old run files are replaced "
        "(default: a new outputs/output_N)",
    )
    args = parser.parse_args()
    if args.max_rounds < 1:
        parser.error("--max-rounds must be at least 1")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    reset_canvas()
    out_dir = args.out or next_output_dir(OUTPUTS)
    root_agent = build_root_agent(args.max_rounds, out_dir)
    sessions = InMemorySessionService()
    session = await sessions.create_session(app_name=APP_NAME, user_id=USER_ID)
    runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=sessions)
    start = types.Content(role="user", parts=[types.Part(text="Start drawing.")])

    prepare_output_dir(out_dir)
    logger = RunLogger(out_dir, args.max_rounds)
    completed = False
    try:
        async for event in runner.run_async(
            user_id=USER_ID, session_id=session.id, new_message=start
        ):
            logger.log_event(event)
        completed = True
    finally:
        reason = logger.finish(completed)
        print(f"Rounds: {len(logger.rounds)}. Stopped because {reason}. Files: {out_dir}")


if __name__ == "__main__":
    asyncio.run(main())
