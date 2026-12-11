"""Shared settings: model, subject prompt and constants."""
import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models.lite_llm import LiteLlm

load_dotenv(Path(__file__).parent / ".env")

APP_NAME = "painter_critic"
USER_ID = "student"
CANVAS_SIZE = 200
MAX_ROUNDS = 30

MODEL_NAME = "openai/jwwqblcgkizlhxjjbkcp"
API_BASE = "https://api.lehmus-ai.oulu.fi/v1"

SUBJECT_PROMPT = (
    "A snowy mountain valley in winter daylight with a small village "
    "getting ready for Christmas."
)

TARGET_LIST = """\
1. Pale blue sky with a low winter sun
2. Grey and white triangle mountains with snow caps
3. White snowy ground across the lower part
4. 3 to 4 small houses: rectangles with triangle roofs, snow on the roofs, warm yellow windows
5. Pine trees made of stacked green triangles
6. One decorated Christmas tree with coloured light dots and a yellow star
7. Optional: small white snowflake dots"""


def get_model() -> LiteLlm:
    """Build the Lehmus Gemma model used by both agents."""
    key = os.environ.get("LEHMUS_API_KEY", "").strip()
    if not key:
        raise SystemExit("LEHMUS_API_KEY is missing. Add it to the .env file.")
    return LiteLlm(model=MODEL_NAME, api_base=API_BASE, api_key=key)
