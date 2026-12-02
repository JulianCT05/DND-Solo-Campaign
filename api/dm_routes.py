"""Browser endpoints for the same Dungeon Master used by play_cli.py.

This runs each game in-process through LocalEngine, rather than starting a
second game through api.server's existing GameService routes. Sessions are
in-memory and will reset if the Python server reloads.
"""
from threading import Lock
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/dm", tags=["Dungeon Master / story"])
_sessions = {}   # session_id -> (DungeonMaster instance, lock)
_registry_lock = Lock()


class StartGame(BaseModel):
    character: str = "barbarian_orc_berserker"
    room_id: str = "demo_cellar"
    seed: int | None = None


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
    from llm import LLMConfig, LocalEngine, build_dm

    config = LLMConfig.from_env()
    dm = build_dm(engine=LocalEngine(), config=config)
    try:
        state = dm.start(body.character, body.room_id, body.seed)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    with _registry_lock:
        _sessions[state["session_id"]] = (dm, Lock())
    return {"state": state, "llm_online": bool(config.online), "llm_provider": str(config.provider)}


@router.get("/games/{session_id}")
def current_game(session_id: str):
    dm, lock = _get(session_id)
    with lock:
        return {"state": dm.state()}


@router.post("/games/{session_id}/message")
def handle_message(session_id: str, body: SendMessage):
    dm, lock = _get(session_id)
    with lock:
        before = dm.state()
        out = dm.handle(body.text)
        state = out.get("state") or dm.state()
        return {
            **out,
            "state": state,
            "new_events": _new_events(before, state),
        }
    
