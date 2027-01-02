"""Read the player's occupied room only. A wall separates neighboring fixtures."""
from dataclasses import dataclass


@dataclass(frozen=True,slots=True)
class Surroundings:
    function: str
    items: frozenset
    hour: int
    temperature: int

    def near(self,*names):
        # Match whole fixture terms, so a woven rug cannot act as an oven.
        return any(("_"+name+"_") in ("_"+item.split(":")[-1]+"_")
                   for item in self.items for name in names)


def taproom(plan,actor):
    if not plan or plan.function!="inn" or plan.floor_index or not actor:
        return False
    # The ground floor's first room is the public hall. Old single-room
    # inns predate the room list. Guest rooms never count as the bar.
    return not plan.rooms or plan.rooms[0].rect.contains(actor.x,actor.y)


def through_room(plan,start,end):
    """A table transmits conversation and warmth. A partition blocks both."""
    from .interiors import _segment_hits_rect
    return not any(_segment_hits_rect(start,end,wall) for wall in plan.walls)


def around(state,vitals,minute):
    actor = getattr(state,"interior_actors",{}).get("player")
    plan = actor and getattr(state,"interiors",{}).get(actor.space_id)
    if not plan:
        return None
    from .interiors import room_at
    room = room_at(plan,actor.x,actor.y)
    items = set()
    if room:
        for obj in plan.furniture:
            dx = max(0,obj.x-actor.x,actor.x-obj.x-obj.w)
            dy = max(0,obj.y-actor.y,actor.y-obj.y-obj.h)
            center = obj.x+obj.w//2,obj.y+obj.h//2
            if (dx*dx+dy*dy <= 2400**2 and room_at(plan,*center) is room
                    and through_room(plan,(actor.x,actor.y),center)):
                items.add(obj.piece_id)
    place = "inn_rooms" if plan.function=="inn" and not taproom(plan,actor) else plan.function
    return Surroundings(place,frozenset(items),minute//60%24,getattr(vitals,"body_temp",50))
