"""Check that the AI storyteller works:  python check_ai.py
Makes one small, real call with the key in josh-llm-layer/.env."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "josh-llm-layer"))
from llm import LLMConfig, LLMError, make_client  # noqa: E402

cfg = LLMConfig.from_env()
if not cfg.online:
    print("AI is OFF: no API key found. Put your key in josh-llm-layer/.env, then run this again.")
    sys.exit(1)
try:
    text = make_client(cfg).complete("You are a Dungeon Master.", "Describe a snowy cabin in one sentence.",
                                     cfg.narrator_model, 2000)
except LLMError as e:
    print("AI call FAILED:", e)
    sys.exit(1)
print(f"AI is ON ({cfg.provider}, {cfg.narrator_model}):\n{text}")
