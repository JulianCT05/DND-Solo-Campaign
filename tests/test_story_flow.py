"""The one-shot plays in order: cabin -> Sal -> cellar -> fight -> chest -> door.
Also: every skill check gets an answer, and the story's secrets stay hidden."""
import sys

import pytest

from api.service import GameService
from check_story import ROOT
from engine import validate_state

sys.path.insert(0, str(ROOT / "josh-llm-layer"))
from llm import FakeClient, LLMConfig, LocalEngine, build_dm  # noqa: E402


@pytest.fixture
def svc(tmp_path):
    return GameService(saves_dir=tmp_path)


@pytest.fixture
def dm(svc):
    d = build_dm(engine=LocalEngine(svc), config=LLMConfig(provider="offline", log_path=""))
    d.start("barbarian_orc_berserker", seed=11, story_id="flooded_cellar")
    return d


def beat(out):
    return out["state"]["story"]["current_beat"]


def texts(out):
    return ([n["text"] for n in out["narrations"] if n["text"]] + [x["line"] for x in out["npc_lines"]]
            + [u["text"] for u in out["story_updates"]] + ([out["question"]] if out["question"] else []))


def to_cellar(dm):
    dm.handle("talk to Sal")
    dm.handle("yes, we'll do it")
    return dm.handle("go down into the basement")


def win_fight(dm):
    for e in dm.state()["enemies"]:
        e.update(hp=0, alive=False)
    dm.state()["mode"] = "combat"
    flow = dm.engine.service.sessions[dm.game_id].flow
    flow.start_combat()
    flow.state["combat"]["initiative_order"] = [{"id": "barbarian_1", "initiative": 20}]
    flow.state["combat"]["active_index"] = 0
    flow._result("barbarian_1", "accepted", [{"type": "combat_start", "seq": 0, "participants": ["barbarian_1"]}]
                 + flow.check_end())
    flow.story.drain()


def test_opening_is_the_cabin(dm):
    assert dm.state()["location"]["room_id"] == "cabin"
    assert "lonely cabin" in dm.opening()[0]["text"]


def test_basement_is_closed_until_the_job_is_accepted(dm):
    for text in ("go down to the basement", "talk to Sal"):
        out = dm.handle(text)
    assert beat(out) == "b_talk"
    assert any(x["speaker"] == "Sal" for x in out["npc_lines"])
    for text in ("go down to the basement", "no, we won't go", "will you pay us?"):
        out = dm.handle(text)
        assert out["state"]["location"]["room_id"] == "cabin" and beat(out) == "b_talk"
    out = dm.handle("yes, we accept")
    assert beat(out) == "b_descend"
    out = dm.handle("go down into the basement")
    assert out["state"]["location"]["room_id"] == "demo_cellar" and beat(out) == "b_arrival"
    assert validate_state(out["state"]) == []


def test_nobody_can_stand_on_sal(dm):
    out = dm.act([{"type": "move", "to": {"x": 4, "y": 1}}])
    assert out["turn_results"][0]["status"] == "rejected"


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("text", ["look around", "what do I see?", "listen", "search the room"])
def test_every_look_gets_an_answer(svc, seed, text):
    d = build_dm(engine=LocalEngine(svc), config=LLMConfig(provider="offline", log_path=""))
    d.start("cleric_dwarf_life", seed=seed, story_id="flooded_cellar")
    out = d.handle(text)
    check = next(e for e in out["turn_results"][0]["events"] if e["type"] == "ability_check")
    said = out["narrations"][0]["text"]
    assert ("bolt is new" in said) == check["success"]
    assert ("Firelight and shadow" in said) == (not check["success"])


def test_check_is_answered_when_the_model_returns_nothing(svc):
    fake = FakeClient(lambda system, user: '{"actions":[{"type":"check","ability":"wis","skill":"perception"}],'
                      '"confidence":0.9,"narrations":[""]}')
    d = build_dm(engine=LocalEngine(svc), config=LLMConfig(provider="offline", log_path=""), client=fake)
    d.start("cleric_dwarf_life", seed=1, story_id="flooded_cellar")
    assert d.handle("look around")["narrations"][0]["text"]


@pytest.mark.parametrize("text", ["end turn", "dance a jig", "examine the hearth", "open the hearth", "hello", "north",
                                  "attack Sal", "look at the trapdoor", "sneak past with stealth", "drink potion"])
def test_nothing_is_met_with_silence(dm, text):
    assert texts(dm.handle(text))


def test_a_look_never_shows_the_sleeping_knife(dm):
    to_cellar(dm)
    for _ in range(10):
        assert "Knife" not in " ".join(texts(dm.handle("look around")))


def test_lower_door_waits_for_the_fight_then_the_key_ends_the_story(dm):
    to_cellar(dm)
    me = dm.state()["party"][0]
    me["position"] = {"x": 6, "y": 2}
    assert "won't open yet" in dm.act([{"type": "interact", "object_id": "cellar_door", "verb": "force"}])["narrations"][0]["text"]
    win_fight(dm)
    assert dm.state()["story"]["current_beat"] == "b_chest"
    me["position"] = {"x": 12, "y": 2}
    out = dm.act([{"type": "interact", "object_id": "old_chest", "verb": "open"}])
    assert beat(out) == "b_door" and any(u["kind"] == "clue" for u in out["story_updates"])
    out = dm.act([{"type": "interact", "object_id": "cellar_door", "verb": "open"}])
    assert out["state"]["mode"] == "victory" and out["state"]["story"]["ending_id"] == "end_victory"


def test_story_survives_save_and_load(dm, svc):
    to_cellar(dm)
    svc.sessions.clear()
    st = svc.load(dm.game_id)
    assert st["story"]["current_beat"] == "b_arrival" and svc.story_view(dm.game_id)["beat"] == "Down the steps"


def test_browser_endpoints(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    import api.server as server
    import api.service as service_module
    monkeypatch.setenv("LLM_PROVIDER", "offline")
    monkeypatch.setattr(service_module, "GameService", lambda: GameService(saves_dir=tmp_path))
    http = TestClient(server.app)
    r = http.post("/dm/games", json={"seed": 3}).json()
    sid = r["state"]["session_id"]
    assert r["opening"] and r["story_view"]["hint"] and r["state"]["location"]["room_id"] == "cabin"
    cells = http.get(f"/dm/games/{sid}/reachable", params={"actor_id": "barbarian_1"}).json()
    out = http.post(f"/dm/games/{sid}/act", json={"actions": [{"type": "move", "to": {k: cells[0][k] for k in "xy"}}]}).json()
    assert out["new_events"] and out["story_view"]
    assert http.post("/dm/games", json={"story_id": "nope"}).status_code == 422
    assert http.get("/characters/cleric_dwarf_life").json()["abilities"]
    assert http.get("/characters/nope").status_code == 404


# ---------------------------------------------------------------- AI storytelling
def ai(parse):
    """A fake model: `parse` is the parser's answer, the other roles get fixed text."""
    import json

    def model(system, user):
        if system.startswith("You convert"):
            return json.dumps(parse)
        if system.startswith("You are the Dungeon Master"):
            n = user.count("\n1. ") + user.count("\n2. ") + user.count("\n3. ")
            return json.dumps({"scenes": ["Snow hisses at the shutters."] * n, "reply": "Your boots drum on the boards."})
        if system.startswith("You voice"):
            return json.dumps({"line": "Sal inclines his head."})
        return json.dumps({"narrations": ["You press on."] * user.count("TURN "), "summary": "s"})
    return FakeClient(model)


def start(svc, client):
    d = build_dm(engine=LocalEngine(svc), config=LLMConfig(provider="offline", log_path=""), client=client)
    d.start("barbarian_orc_berserker", seed=1, story_id="flooded_cellar")
    return d


def talk(topic, text="Lead the way."):
    return {"actions": [{"type": "talk", "target_id": "sal_1", "text": text, "topic_id": topic}], "confidence": 0.9}


def test_ai_tells_the_opening(svc):
    assert all(u["text"] == "Snow hisses at the shutters." for u in start(svc, ai({})).opening())


def test_ai_answers_things_with_no_rule(svc):
    d = start(svc, ai({"actions": [], "confidence": 0.9, "flavor": True}))
    out = d.handle("I dance a jig")
    assert out["narrations"][0]["text"] == "Your boots drum on the boards." and out["question"] is None


def test_ai_can_understand_a_yes_in_any_words_but_only_when_it_is_time(svc):
    d = start(svc, ai(talk("accept")))
    assert beat(d.handle("Lead the way.")) == "b_talk"       # the job hasn't been explained yet
    assert beat(d.handle("Lead the way.")) == "b_descend"
    d = start(svc, ai(talk("none", "yes it is cold, sure")))
    d.handle("hello")
    assert beat(d.handle("yes it is cold, sure")) == "b_talk"  # the AI said this is not a yes


def test_ai_remembers_the_conversation(svc):
    client = ai(talk("none", "My name is Grruk."))
    d = start(svc, client)
    d.handle("My name is Grruk.")
    d.handle("What is my name?")
    assert any("My name is Grruk." in p["user"] and "Recent conversation" in p["user"]
               for p in client.prompts if p["system"].startswith("You voice"))


def test_sals_true_name_is_hidden_from_the_ai_until_the_ledger(svc):
    client = ai(talk("none"))
    d = start(svc, client)
    d.opening()
    d.handle("hello")
    assert not any("ferol" in (p["user"] + p["system"].split("EXAMPLES")[0]).lower() for p in client.prompts)


def test_ai_failure_is_reported_and_the_game_goes_on(svc):
    from llm import LLMError
    d = start(svc, FakeClient(lambda s, u: LLMError("HTTP 401: bad key")))
    out = d.handle("talk to Sal")
    assert out["npc_lines"][0]["line"].startswith("Welcome") and "401" in d.ai_error() and d.ai_error() is None


def test_claude_request_uses_only_settings_current_models_accept():
    import io
    import json

    from llm.client import AnthropicClient, LLMError

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    sent = []

    def opener(answer):
        def go(req, timeout):
            sent.append(json.loads(req.data))
            return Resp(json.dumps(answer).encode())
        return go
    cfg = LLMConfig(provider="anthropic", api_key="k", log_path="")
    good = {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{}"}], "stop_reason": "end_turn"}
    assert AnthropicClient(cfg, opener=opener(good)).complete("s", "u", "m", 250, 0.9, True) == "{}"
    assert "temperature" not in sent[0] and [m["role"] for m in sent[0]["messages"]] == ["user"]
    assert sent[0]["max_tokens"] >= 4000
    with pytest.raises(LLMError):
        AnthropicClient(cfg, opener=opener({"content": [], "stop_reason": "refusal"})).complete("s", "u", "m")
