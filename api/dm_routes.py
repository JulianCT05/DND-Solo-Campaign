"""Browser endpoints for the same Dungeon Master used by play_cli.py.

This runs each game in-process through LocalEngine, rather than starting a
second game through api.server's existing GameService routes. Sessions are
in-memory and will reset if the Python server reloads.
"""
import copy
import sys
from threading import Lock
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .service import BadRequest

router = APIRouter(prefix="/dm", tags=["Dungeon Master / story"])
_LLM_LAYER_PATH = str(Path(__file__).resolve().parents[1] / "josh-llm-layer")
_sessions = {}   # session_id -> (DungeonMaster instance, lock)
_registry_lock = Lock()


class StartGame(BaseModel):
    character: str = "barbarian_orc_berserker"
    room_id: str = "demo_cellar"          # only used when story_id is null
    story_id: str | None = "flooded_cellar"
    seed: int | None = None


class Act(BaseModel):
    actions: list[dict] = Field(min_length=1)


class SendMessage(BaseModel):
    text: str = Field(min_length=1)


def _get(session_id: str):
    with _registry_lock:
        game = _sessions.get(session_id)
    if game is None:
        raise HTTPException(status_code=404, detail="DM session not found. Start a new game (or restart after a server reload).")
    return game


def _new_events(old_state, new_state):
    """Best-effort delta of the bounded `recent_events` list in game state.

    It is a rolling window (up to 30), so it is not a permanent event log.
    """
    before = (old_state or {}).get("recent_events") or []
    after = (new_state or {}).get("recent_events") or []
    overlap = 0
    for count in range(min(len(before), len(after)), 0, -1):
        if before[-count:] == after[:count]:
            overlap = count
            break
    return after[overlap:]


@router.post("/games", status_code=201)
def start_game(body: StartGame):
    # Import lazily: the main engine endpoints can still start if the LLM layer
    # has an optional dependency missing.
    if _LLM_LAYER_PATH not in sys.path:
        sys.path.insert(0, _LLM_LAYER_PATH)
    from llm import LLMConfig, LocalEngine, build_dm

    config = LLMConfig.from_env()
    dm = build_dm(engine=LocalEngine(), config=config)
    try:
        state = dm.start(body.character, body.room_id, body.seed, body.story_id)
    except (BadRequest, ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    with _registry_lock:
        _sessions[state["session_id"]] = (dm, Lock())
    return {"state": state, "opening": dm.opening(), "story_view": dm.engine.service.story_view(state["session_id"]),
            "ai_error": dm.ai_error(), "llm_online": bool(config.online), "llm_provider": str(config.provider)}


@router.get("/games/{session_id}")
def current_game(session_id: str):
    dm, lock = _get(session_id)
    with lock:
        return {"state": dm.state(), "story_view": dm.engine.service.story_view(session_id)}


def _run(session_id, turn):
    dm, lock = _get(session_id)
    with lock:
        before = copy.deepcopy(dm.state())
        try:
            out = turn(dm)
        except BadRequest as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        state = out.get("state") or dm.state()
        return {**out, "state": state, "ai_error": dm.ai_error(), "new_events": _new_events(before, state),
                "story_view": dm.engine.service.story_view(session_id)}


@router.post("/games/{session_id}/message")
def handle_message(session_id: str, body: SendMessage):
    """Something the player typed."""
    return _run(session_id, lambda dm: dm.handle(body.text))


@router.post("/games/{session_id}/act")
def handle_click(session_id: str, body: Act):
    """Something the player clicked on the map."""
    return _run(session_id, lambda dm: dm.act(body.actions))


@router.get("/games/{session_id}/reachable")
def reachable(session_id: str, actor_id: str):
    """Squares that creature can move to now, for the map highlights."""
    dm, lock = _get(session_id)
    with lock:
        try:
            return dm.engine.service.reachable(session_id, actor_id)
        except BadRequest as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
