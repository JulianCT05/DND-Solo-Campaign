"""The AI storyteller.

voice()      retells the story file's scenes and endings in fresh words
improvise()  answers things the rules engine has no action for ("I dance a jig")

The engine still decides everything that changes the game. Clues are shown word
for word, because the player needs them exact. If the model fails, the written
text is used.
"""
import json
import re

from .client import LLMError, extract_json
from .config import load_prompt
from .context import scene_context
from .look import story_context
from .narrator import DEATH_WORDS

VOICED = {"scene", "ending"}
HISTORY_LINES = 12


def history_text(history):
    return "Recent conversation:\n" + "\n".join(history[-HISTORY_LINES:]) + "\n" if history else ""


def _bad_text(text, source=""):
    """Reasons not to show this text to the player."""
    if not text.strip() or re.search(r"\d", text):
        return True
    if DEATH_WORDS.search(text) and not DEATH_WORDS.search(source):
        return True
    return "ferol" in text.lower() and "ferol" not in source.lower()


class Storyteller:
    def __init__(self, client, model="", history=None, max_tokens=4000):
        self.client = client
        self.model = model
        self.history = history if history is not None else []
        self.max_tokens = max_tokens
        self.system = load_prompt("storyteller_system")

    def _ask(self, user, key):
        reply = self.client.complete(self.system, user, self.model, self.max_tokens, 0.9, json_mode=True)
        return extract_json(reply).get(key)

    def voice(self, updates, state):
        """The same updates, with scene text retold by the model."""
        scenes = [u for u in updates if u["kind"] in VOICED]
        if not scenes:
            return updates
        listed = "\n".join(f"{i}. {u['text']}" for i, u in enumerate(scenes, 1))
        user = (f"{scene_context(state)}\n{history_text(self.history)}\nTASK: retell each scene below.\n{listed}\n\n"
                f'Reply with {{"scenes": [...]}}, exactly {len(scenes)} strings.')
        try:
            texts = self._ask(user, "scenes")
        except (LLMError, ValueError, AttributeError):
            return updates
        if not isinstance(texts, list) or len(texts) != len(scenes):
            return updates
        new = {id(u): str(t).strip() for u, t in zip(scenes, texts) if not _bad_text(str(t), u["text"])}
        return [dict(u, text=new[id(u)], source="llm") if id(u) in new else u for u in updates]

    def improvise(self, text, state):
        """A reply to something with no game effect, or None if the model can't help."""
        user = (f"{scene_context(state)}\n{story_context(state)}\n{history_text(self.history)}\n"
                f"TASK: the player does something that has no game effect: {json.dumps(text)}\n"
                'Say what happens. Reply with {"reply": "..."}.')
        try:
            reply = str(self._ask(user, "reply") or "").strip()
        except (LLMError, ValueError, AttributeError):
            return None
        return None if _bad_text(reply, story_context(state).replace("Ferol Sal before", "")) else reply
