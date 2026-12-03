"""Story runner: makes the game follow data/stories/<story_id>.json.

CombatFlow calls process() with the events of every turn. The runner fires
triggers, reveals clues, finishes and starts beats, and ends the game. It never
rolls dice. Progress is kept in state["story"], so saves and loads just work.

The LLM never decides what happens next: it only voices the updates from here.
"""
import json
import re

from .data import DATA_DIR

STORIES_DIR = DATA_DIR / "stories"
OPENING_VERBS = {"open", "force", "take", "pull"}
STOP = set("a an the and or of to in on at is are was i we you he him it what who about ask do will".split())
NO = re.compile(r"\b(no|not|never|refuse|decline|don'?t|won'?t|can'?t)\b", re.I)


def load_story(story_id, stories_dir=STORIES_DIR):
    path = stories_dir / f"{story_id}.json"
    if not re.fullmatch(r"[a-z0-9_]+", story_id or "") or not path.exists():
        raise FileNotFoundError(f"No story file {story_id}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def feature_of(state, fid):
    return next((f for f in state["map"].get("features", []) if f["id"] == fid), None)


def holds(cond, state):
    """Is this story condition true right now?"""
    if not cond:
        return True
    t, st = cond["type"], state.get("story", {})
    if t == "all":
        return all(holds(c, state) for c in cond["of"])
    if t == "any":
        return any(holds(c, state) for c in cond["of"])
    if t == "not":
        return not holds(cond["of"], state)
    if t == "flag":
        return state["flags"].get(cond["key"], False) == cond.get("value", True)
    if t == "has_item":
        return sum(i["qty"] for i in state.get("inventory", []) if i["item"] == cond["item"]) >= cond.get("qty", 1)
    if t == "beat":
        return st.get("beats", {}).get(cond["id"], "not_started") == cond["status"]
    if t == "objective":
        return st.get("objectives", {}).get(cond["id"]) == cond["status"]
    if t == "clue_found":
        return cond["clue_id"] in st.get("clues_found", [])
    if t == "enemy_dead":
        return any(e["id"] == cond["instance_id"] and not e["alive"] for e in state["enemies"])
    if t == "in_room":
        return state.get("location", {}).get("room_id") == cond["room_id"]
    if t == "feature_state":
        f = feature_of(state, cond["feature_id"])
        return bool(f) and f.get("state") == cond["state"]
    if t == "mode":
        return state["mode"] == cond["is"]
    if t == "player_dead":
        return any(p["controller"] == "player" and not p["alive"] for p in state["party"])
    if t == "party_wiped":
        return all(not p["alive"] for p in state["party"])
    return False


def begin(state, story):
    """Put a fresh story block into a new game state."""
    state["flags"].update({k: v["initial"] for k, v in story["flags"].items()})
    first = story["start"]["first_beat"]
    state["story"] = {
        "story_id": story["story_id"], "current_beat": first, "beats": {first: "active"},
        "objectives": {o["id"]: o["initial"] for o in story.get("objectives", [])},
        "clues_found": [], "npc_attitudes": {n["id"]: n["attitude"] for n in story.get("npcs", [])},
        "fired_triggers": [], "ending_id": None}
    state["summary"]["text"] = story["start"]["intro_text"]


def opening(story):
    beat = next(b for b in story["beats"] if b["id"] == story["start"]["first_beat"])
    return [{"kind": "scene", "title": story["title"], "text": story["start"]["intro_text"]},
            {"kind": "scene", "title": beat["title"], "text": beat["narrator"]["scene_text"]}]


def view(state):
    """What the player may see: the quest panel's text. No hidden story data."""
    if not state.get("story"):
        return None
    story, st = load_story(state["story"]["story_id"]), state["story"]
    beat = next((b for b in story["beats"] if b["id"] == st.get("current_beat")), None)
    return {
        "title": story["title"], "beat": beat["title"] if beat else None,
        "hint": (beat.get("hints") or [None])[0] if beat else None,
        "objectives": [{"text": o["text"], "status": st["objectives"][o["id"]], "optional": o.get("optional", False)}
                       for o in story.get("objectives", []) if st["objectives"][o["id"]] != "hidden"],
        "clues": [c["text"] for c in story.get("clues", []) if c["id"] in st["clues_found"]],
        "npcs": {n["id"]: n["name"] for n in story.get("npcs", []) if feature_of(state, n["id"])},
        "ending": next((e["text"] for e in story["endings"] if e["id"] == st["ending_id"]), None)}


class StoryRunner:
    def __init__(self, flow, story=None):
        self.flow = flow
        self.story = story or load_story(flow.state["story"]["story_id"])
        self.beats = {b["id"]: b for b in self.story["beats"]}
        self.topic_id = None   # topic the parser picked for this talk action
        self.updates = []      # things the DM should tell the player

    @property
    def st(self):
        return self.flow.state["story"]

    def drain(self):
        out, self.updates = self.updates, []
        return out

    def hint(self):
        beat = self.beats.get(self.st.get("current_beat")) or {}
        return (beat.get("hints") or [""])[0]

    # ------------------------------------------------ keeping things in order
    def blocked(self, feature_id, verb):
        """A reason the player can't do this yet, or None."""
        if verb not in OPENING_VERBS | {"unlock"}:
            return None
        for b in self.story["beats"]:
            c = b.get("complete_when") or {}
            if c.get("type") == "feature_state" and c["feature_id"] == feature_id and c["state"] == "open" \
                    and not holds(b.get("available_when"), self.flow.state):
                return f"The {feature_id.replace('_', ' ')} won't open yet. {self.hint()}".strip()
        return None

    # ------------------------------------------------ after every turn
    def process(self, events):
        state = self.flow.state
        if self.st.get("ending_id"):
            return []
        new, queue = [], list(events)
        fought = any(e["type"] == "combat_start" for e in events)
        while True:
            reacted = []
            for e in queue:
                reacted += self._react(e)
            queue = reacted + self._advance(fought)
            new += queue
            if not queue:
                break
        self.st["current_beat"] = next(
            (b["id"] for b in self.story["beats"] if self.st["beats"].get(b["id"]) == "active"), None)
        return new

    def _react(self, e):
        out = []
        if e["type"] == "dialogue":
            out += self._talk(e)
        for c in self.story.get("clues", []):
            if c["id"] not in self.st["clues_found"] and self._finds(c.get("found_by"), e):
                out += self._reveal(c["id"])
        for t in self.story.get("triggers", []):
            if t.get("once", True) and t["id"] in self.st["fired_triggers"]:
                continue
            if t["on"]["event"] == e["type"] and holds(t.get("when"), self.flow.state) \
                    and all(e.get(k) == v for k, v in t["on"].get("match", {}).items()):
                if t["id"] not in self.st["fired_triggers"]:
                    self.st["fired_triggers"].append(t["id"])
                out += self._apply(t["effects"])
        return out

    def _finds(self, by, e):
        if not by or e.get("actor_id") != self.flow.player()["id"]:
            return False
        if "skill" in by:
            if e["type"] != "ability_check" or not e["success"] or e.get("skill") != by["skill"]:
                return False
            if e.get("target_id"):
                return e["target_id"] == by["object_id"]
            f, p = feature_of(self.flow.state, by["object_id"]), self.flow.player()["position"]
            return bool(f) and max(abs(f["position"]["x"] - p["x"]), abs(f["position"]["y"] - p["y"])) <= 1
        if e["type"] != "interact" or e["object_id"] != by["object_id"] or e["result"] != "success":
            return False
        verb = by.get("verb", "examine")
        return e["verb"] == verb or (verb == "open" and e["verb"] in OPENING_VERBS)

    def _talk(self, e):
        """Pick the topic the player raised. The NPC voice then says it."""
        npc = next((n for n in self.story.get("npcs", []) if n["id"] == e["speaker_id"]), None)
        if npc is None or not feature_of(self.flow.state, npc["id"]):
            return []
        state, text = self.flow.state, e.get("topic", "").replace("’", "'")
        said = set(re.findall(r"[a-z']+", text.lower())) - STOP

        def told(t):
            return state["flags"].get(f"told_{npc['id']}_{t['id']}", False)

        picked, self.topic_id = self.topic_id, None
        best, best_score = None, 0
        for t in npc.get("topics", []):
            if t.get("check") or not holds(t.get("available_when"), state):
                continue
            if picked == t["id"]:
                best, best_score = t, 99
            if picked:
                continue
            if t["id"] == "accept" and (NO.search(text) or text.strip().endswith("?")):
                continue
            score = len(said & (set(re.findall(r"[a-z']+", t["prompt"].lower())) - STOP))
            if score and not told(t):
                score += 0.5
            if score > best_score:
                best, best_score = t, score
        first = next(iter(npc.get("topics", [])), None)
        if best is None and first and not told(first) and not first.get("check") \
                and holds(first.get("available_when"), state):
            best = first   # small talk: the NPC brings up the main topic
        if best is None:
            return []
        self.updates.append({"kind": "dialogue", "npc_id": npc["id"], "text": best["info"]})
        state["flags"][f"told_{npc['id']}_{best['id']}"] = True
        return self._apply(best.get("effects", []))

    def _advance(self, fought=False):
        state, out = self.flow.state, []
        for o in self.story.get("objectives", []):
            if self.st["objectives"][o["id"]] in ("hidden", "active"):
                if o.get("complete_when") and holds(o["complete_when"], state):
                    self.st["objectives"][o["id"]] = "complete"
                elif o.get("fail_when") and holds(o["fail_when"], state):
                    self.st["objectives"][o["id"]] = "failed"
        for b in self.story["beats"]:
            cond = b.get("complete_when")
            if self.st["beats"].get(b["id"]) == "active" and cond:
                # a fight can start and finish inside one turn
                started = fought and cond == {"type": "mode", "is": "combat"}
                if started or holds(cond, state):
                    out += self._complete(b)
        for b in self.story["beats"]:
            if self.st["beats"].get(b["id"]) != "complete":
                continue
            for n in b.get("next", []):
                if self.st["beats"].get(n, "not_started") == "not_started" \
                        and holds(self.beats[n].get("available_when"), state):
                    out += self._start(self.beats[n])
        for e in self.story["endings"]:
            if not self.st.get("ending_id") and holds(e["when"], state):
                out += self._end(e)
        return out

    # ------------------------------------------------ changes
    @staticmethod
    def _set(field, value):
        return {"type": "state_change", "seq": 0, "field": field, "value": value}

    def _start(self, b):
        self.st["beats"][b["id"]] = "active"
        self.updates.append({"kind": "scene", "title": b["title"], "text": b["narrator"]["scene_text"]})
        return [self._set(f"story.beats.{b['id']}", "active")] + self._apply(b.get("on_start", []))

    def _complete(self, b):
        self.st["beats"][b["id"]] = "complete"
        return [self._set(f"story.beats.{b['id']}", "complete")] + self._apply(b.get("on_complete", []))

    def _reveal(self, clue_id):
        if clue_id in self.st["clues_found"]:
            return []
        c = next(c for c in self.story["clues"] if c["id"] == clue_id)
        self.st["clues_found"].append(clue_id)
        self.updates.append({"kind": "clue", "title": "Clue found", "text": c["text"]})
        return [self._set(f"story.clues.{clue_id}", True)] + self._apply(c.get("effects", []))

    def _end(self, ending):
        state, out = self.flow.state, []
        self.st["ending_id"] = ending["id"]
        mode = "game_over" if ending["type"] == "defeat" else "victory"
        if state["mode"] != mode:
            state["combat"], state["mode"] = None, mode
            out.append(self._set("mode", mode))
        self.updates.append({"kind": "ending", "title": "The end", "text": ending["text"]})
        return out

    def _apply(self, effects):
        out, state = [], self.flow.state
        for x in effects:
            t = x["type"]
            if t == "set_flag":
                state["flags"][x["key"]] = x["value"]
                out.append(self._set(f"flags.{x['key']}", x["value"]))
            elif t in ("give_item", "remove_item"):
                owner = x.get("owner_id") or self.flow.player()["id"]
                row = next((i for i in state["inventory"] if i["item"] == x["item"] and i["owner_id"] == owner), None)
                if row is None and t == "give_item":
                    row = {"item": x["item"], "qty": 0, "owner_id": owner}
                    state["inventory"].append(row)
                if row:
                    row["qty"] = max(0, row["qty"] + x.get("qty", 1) * (1 if t == "give_item" else -1))
            elif t == "set_feature_state":
                f = feature_of(state, x["feature_id"])
                if f:
                    f["state"] = x["state"]
            elif t == "start_combat":
                out += self.flow.start_combat(surprised=x.get("surprised"))
            elif t == "wake_enemy":
                for en in state["enemies"]:
                    if en["id"] == x["instance_id"]:
                        en["ai"]["awake"] = True
            elif t == "start_beat":
                out += self._start(self.beats[x["beat_id"]])
            elif t == "complete_beat":
                out += self._complete(self.beats[x["beat_id"]])
            elif t == "reveal_clue":
                out += self._reveal(x["clue_id"])
            elif t == "set_objective":
                if self.st["objectives"][x["objective_id"]] not in ("complete", "failed"):
                    self.st["objectives"][x["objective_id"]] = x["status"]
            elif t == "set_attitude":
                self.st["npc_attitudes"][x["npc_id"]] = x["attitude"]
            elif t == "move_party":
                out += self._move_party(x)
            elif t == "end_game":
                out += self._end(next(e for e in self.story["endings"] if e["id"] == x["ending_id"]))
        return out

    def _move_party(self, x):
        from .newgame import load_room, make_enemies
        state, room = self.flow.state, load_room(x["room_id"])
        spawn = [tuple(p) for p in room.get("party_spawn") or [[1, 1]]]
        if "x" in x and "y" in x:
            spawn[0] = (x["x"], x["y"])
        state["map"] = room["map"]
        state["enemies"] = make_enemies(self.flow.data, room)
        state["location"] = {"room_id": room["room_id"], "light": room.get("light", "bright")}
        for k, v in room.get("flags", {}).items():
            state["flags"].setdefault(k, v)
        for i, pc in enumerate(state["party"]):
            cx, cy = spawn[min(i, len(spawn) - 1)]
            pc["position"] = {"x": cx, "y": cy}
        return [self._set("location.room_id", room["room_id"])]
