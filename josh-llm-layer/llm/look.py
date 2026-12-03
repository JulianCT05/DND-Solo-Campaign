"""What the player learns from a skill check, whether it succeeds or fails.

check_result() always returns at least one sentence. The narrator gets it as a
fact; offline it is shown as is. So no check ever ends in silence.
"""
import json
from functools import lru_cache

from .config import find_file
from .context import creatures, fled, player, wound_label

try:   # the engine is missing only when this folder runs alone against a remote API
    from engine.grid import Grid
    from engine.story import holds
except ImportError:
    Grid = holds = None

LOOK_SKILLS = {"perception", "investigation", "survival", "nature"}
OTHER = {
    "stealth": ("You move without a sound.", "A loose board creaks under you. Anyone nearby could have heard it."),
    "athletics": ("Your strength is enough.", "You strain, but it does not give."),
    "acrobatics": ("You keep your balance.", "You stumble and have to catch yourself."),
    "insight": ("You trust your read of the mood: nobody in view is hiding an attack.", "You cannot tell what anyone here is thinking."),
    "persuasion": ("Your words land well.", "Your words do not change any minds."),
    "intimidation": ("Your threat is taken seriously.", "Your threat falls flat."),
    "deception": ("Your story sounds believable.", "Your story does not sound right, even to you."),
}


@lru_cache(maxsize=4)
def load_story(story_id):
    p = find_file(f"data/stories/{story_id}.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def current_beat(state):
    st = state.get("story")
    story = load_story(st["story_id"]) if st else None
    if not story:
        return None
    return next((b for b in story["beats"] if b["id"] == st.get("current_beat")), None)


def story_context(state):
    """Beat facts the narrator may use. Secrets stay out until they unlock."""
    beat = current_beat(state)
    if not beat:
        return ""
    n, story = beat["narrator"], load_story(state["story"]["story_id"])
    facts = list(n.get("allowed_facts", []))
    if holds:
        facts += [s["fact"] for s in n.get("secrets", []) if holds(s["reveal_when"], state)]
    clues = [c["text"] for c in story.get("clues", []) if c["id"] in state["story"]["clues_found"]]
    lines = [f"Scene: {n['scene_text']}", f"Background you may mention: {'; '.join(facts)}."]
    if clues:
        lines.append("Clues the player has found: " + " ".join(clues))
    never = (story.get("narrator_rules") or {}).get("never", [])
    if never:
        lines.append("Never: " + "; ".join(never) + ".")
    return "\n".join(lines)


def talk_topics(state):
    """Topics the player can raise now, for the AI parser."""
    st = state.get("story")
    story = load_story(st["story_id"]) if st else None
    here = {f["id"] for f in state.get("map", {}).get("features", []) or []}
    return [(n["id"], t["id"], t["prompt"]) for n in (story or {}).get("npcs", []) if n["id"] in here
            for t in n.get("topics", []) if not t.get("check") and (holds is None or holds(t.get("available_when"), state))]


def npc_name(state, fid):
    st = state.get("story")
    story = load_story(st["story_id"]) if st else None
    npc = next((n for n in (story or {}).get("npcs", []) if n["id"] == fid), None)
    return npc["name"] if npc else None


def direction(a, b):
    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
    ns = "north" if dy < 0 else "south" if dy > 0 else ""
    ew = "east" if dx > 0 else "west" if dx < 0 else ""
    if abs(dx) > 2 * abs(dy):
        ns = ""
    elif abs(dy) > 2 * abs(dx):
        ew = ""
    return f"to the {ns + ew}" if ns + ew else "at your feet"


def visible(state):
    """(features, enemies) the player has a clear line to. Hidden and sleeping ones are left out."""
    me = player(state)
    feats = [f for f in state.get("map", {}).get("features", []) or [] if f.get("state") != "hidden"]
    foes = [c for c in state.get("enemies", []) if c.get("alive") and not fled(c) and c.get("ai", {}).get("awake", True)]
    if Grid is None or me is None:
        return feats, foes
    g = Grid(state["map"], creatures(state))
    return ([f for f in feats if g.line_of_sight(me["position"], f["position"])],
            [c for c in foes if g.line_of_sight(me["position"], c["position"])])


def describe_feature(f, state):
    name = npc_name(state, f["id"])
    if name:
        return name
    status = f" ({f['state']})" if f.get("state") in ("closed", "open", "locked") else ""
    words = f["id"].replace("_", " ")
    return f"{'an' if words[0] in 'aeiou' else 'a'} {words}{status}"


def surroundings(state):
    me = player(state)
    feats, foes = visible(state)
    out = []
    if feats:
        out.append("You notice " + ", ".join(
            f"{describe_feature(f, state)} {direction(me['position'], f['position'])}" for f in feats) + ".")
    for c in foes:
        out.append(f"{c['name']} is {direction(me['position'], c['position'])}, {wound_label(c)}.")
    return out


def check_result(event, state):
    """Sentences that answer one ability_check event. Never empty."""
    ok, skill = event["success"], event.get("skill")
    target = next((f for f in state.get("map", {}).get("features", []) or []
                   if f["id"] == event.get("target_id")), None)
    if target and skill in LOOK_SKILLS | {None}:
        what = target["id"].replace("_", " ")
        return [target.get("notes") or f"You get a good look at the {what}."] if ok \
            else [f"You study the {what}, but find nothing unusual."]
    me = player(state)
    looking = skill in LOOK_SKILLS or (skill is None and event["ability"] == "wis")
    if me and event.get("actor_id") == me["id"] and looking:
        look = ((current_beat(state) or {}).get("narrator") or {}).get("look") or {}
        if ok:
            return ([look["success"]] if look else []) + surroundings(state) or ["You look carefully. Nothing else is here."]
        return [look.get("failure") or "You look around, but nothing new stands out."]
    good, bad = OTHER.get(skill, ("It works.", "It does not work, and you learn nothing new."))
    return [good if ok else bad]


def seen_in_check(turn_result, state):
    """Ids of creatures a successful look may mention."""
    if any(e["type"] == "ability_check" and e["success"] for e in turn_result.get("events", [])):
        return {c["id"] for c in visible(state)[1]}
    return set()


def interact_detail(event, state):
    """Extra sentences for an interact event: what you see, or why it failed."""
    f = next((f for f in state.get("map", {}).get("features", []) or [] if f["id"] == event["object_id"]), None)
    if f is None:
        return []
    if event["verb"] == "examine":
        status = f" It is {f['state']}." if f.get("state") in ("closed", "open", "locked") else ""
        return [(f.get("notes") or f"You look over the {f['id'].replace('_', ' ')}.") + status]
    if event["result"] == "failure" and event["verb"] in ("open", "unlock") and f.get("state") == "locked":
        return ["It is locked. You need a key, or enough strength to force it." if f["kind"] == "door" else "It is locked."]
    return []


def always_answer(state):
    """Used when a turn produced nothing else to say."""
    beat = current_beat(state)
    if beat:
        hint = (beat.get("hints") or [""])[0]
        return f"Nothing changes for the moment. {hint}".strip()
    return "Nothing changes for the moment. What do you do next?"


def example_for(state):
    beat = current_beat(state)
    return (beat.get("hints") or [None])[0] if beat and state.get("mode") != "combat" else None
