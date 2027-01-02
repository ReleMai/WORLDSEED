"""Read-only terms. Chat revalidates price, stock and the speaker on confirmation."""
from worldseed.sim.commands import ConverseCommand
from worldseed.systems import taverns
from .session import RouteState


def counter(sim, npc):
    terms = []
    for row in taverns.offers(sim, npc):
        room = row.subject == "inn_room"
        for count in ((1, 3, 7) if room else sorted({1, row.count})):
            price = count * row.copper
            if room:
                text = f"Rent {row.label} · {count} night{'s' if count > 1 else ''}"
            else:
                text = f"Buy {count} × {row.label}"
            terms.append((f"{text} · {price} copper", ConverseCommand(
                sim.player_id, npc.uid, row.subject, row.key, price, count)))
    stay = taverns.active(sim.state, sim.clock.minute)
    if not taverns.on_duty(sim, npc):
        reply = "Meet me inside the tavern between 7 AM and 9:30 PM."
    elif stay:
        remaining = stay["until"] - sim.clock.minute
        reply = f"You already have a room. Checkout at 10 AM, in {remaining//60}h {remaining%60}m."
    elif any(c.subject == "inn_room" for _, c in terms):
        reply = "Rooms are upstairs. Use your bed to sleep. Checkout is at 10 AM."
    else:
        reply = "No upstairs room is available today."
    if taverns.on_duty(sim, npc):
        taken = sum(uid != "player" for uid, _ in
                    taverns.occupants(sim.state, npc.workplace_id, sim.clock.minute))
        if taken:
            reply += " One other guest has a room." if taken == 1 else f" {taken} other guests have rooms."
    return RouteState("tavern", "Food and lodging", payload=dict(terms=terms, reply=reply))
