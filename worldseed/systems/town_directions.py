"""A resident's directions, resolved against just their materialized town."""
from functools import lru_cache
import json

from worldseed.config import DATA_DIR
from . import place_knowledge


@lru_cache(maxsize=1)
def script():
    return json.loads((DATA_DIR / "town_stories.json").read_text(encoding="utf-8"))


def destination(sim, sid, key):
    from .workplace_hiring import posted
    physical = sim.settlement_physicalization
    if key in ("board", "bounty"):
        points = physical.board_points if key == "board" else physical.bounty_points
        p = points.get(sid)
        return (p.x, p.y) if p else None
    plan = physical.skeleton_for(sid)
    if not plan:
        return None
    p = sim.player_pos
    options = []
    for site in plan.structures:
        if site.destroyed or site.condition <= 0:
            continue
        if key == "hiring":
            if not posted(sim.state, site):
                continue
        elif site.function != key:
            continue
        # Direct people to the public side of the door or a field gate.
        points = [site.entrance] if site.entrance else site.footprint
        for x, y in points:
            options.append((abs(x-p.x)+abs(y-p.y), y, x))
    if options:
        _, y, x = min(options)
        return x, y


def ask(sim, npc, subject):
    key = subject.partition(":")[2]
    row = script()["places"]["choices"].get(key)
    if not row:
        return "Which place do you mean?"
    p = sim.player_pos
    town = sim.state.settlements.get(npc.settlement_id)
    if (not town or p.z or abs(p.x-town.x)+abs(p.y-town.y) > 100
            or npc.uid.startswith("bandit:") or not place_knowledge.public_information(sim.state,npc)):
        return "Try asking a local resident. I can’t give you directions here."
    point = destination(sim, town.uid, key)
    label = row["tags"][0]
    if not point:
        article = "an" if label[0].lower() in "aeiou" else "a"
        return f"I don’t know of {article} {label.lower()} in {town.name}."
    dx, dy = point[0]-p.x, point[1]-p.y
    steps = []
    if dx:
        steps.append(f"{abs(dx)} {'east' if dx > 0 else 'west'}")
    if dy:
        steps.append(f"{abs(dy)} {'south' if dy > 0 else 'north'}")
    origin = "the door" if sim.interiors.player_presence() else "here"
    offset = " and ".join(steps)
    lead = f"From {origin}, it’s {offset}." if steps else ("It’s right by the door." if origin=="the door" else "It’s right here.")
    reply = f"{lead} {row['text']}\n{label} · Map pin ({point[0]}, {point[1]})"
    place_knowledge.remember(sim.state, npc, subject, row["label"], reply,
                             sim.clock.minute, landmark=[label, *point])
    return reply
