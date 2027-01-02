"""Table service during the quiet part of each round."""
from .interiors import UNIT, segment_clear, position_clear
from .listening import speak

LINES = (
    ("How's the stew?", "I think the carrot won."),
    ("Another mug?", "Just a small lake this time."),
    ("Where's your hat?", "Paid the ferryman with it."),
    ("Who taught you dice?", "A man who owns my boots now."),
    ("Is that my missing spoon?", "It followed me home."),
    ("How's the road east?", "Mostly underneath the river."),
    ("Still writing that song?", "Waiting on a rhyme for turnip."),
    ("Shall I put a log on?", "Aye. My toes will thank you."),
    ("Your usual seat?", "The cat got there first."),
    ("Did your roof hold?", "Depends how you feel about skylights."),
    ("What's in the sack?", "Six onions and several regrets."),
    ("Heard from your brother?", "A letter. Same dreadful spelling."),
    ("Room for a slice of pie?", "I saved a whole corner for it."),
    ("Back from the hills?", "With both knees, just about."),
    ("What's the market saying?", "Buy low. Then it rained."),
    ("Mind the loose board.", "We've met. Twice."),
    ("Good catch today?", "One trout and a wedding ring."),
    ("Where'd you get that scar?", "A goose with a long memory."),
    ("How's the new apprentice?", "Counts to twelve on a good day."),
    ("Shall I draw the curtains?", "Let me watch the carts a while."),
    ("Can you hear the fiddler?", "So can the next village."),
    ("One for the road?", "The road can pay for its own."),
    ("Fresh loaf with that?", "And the heel, if there's one left."),
    ("Any tales worth telling?", "Pull up a chair. It's a long one."),
)


def round_tables(system,npc,plan,actor,minute):
    if minute % 30 >= 17 or system.sim.npcs.speaking(npc):
        return False
    guests = [(uid,other) for uid,other in system.actors_in_space(plan.uid)
              if uid != npc.uid and uid in system.state.npcs and not other.waypoints
              and system.state.npcs[uid].alive and system.state.npcs[uid].tasks
              and system.state.npcs[uid].tasks[0].get("action")=="tavern"]
    if not guests:
        return False
    guests.sort(key=lambda r:r[0])
    uid,guest = guests[(minute//30)%len(guests)]
    other = system.state.npcs[uid]
    if actor.action=="chatting":
        return True
    if actor.action!="visiting tables":
        for dx,dy in sorted(((0,-1),(1,0),(-1,0),(0,1)),
                            key=lambda d:abs(guest.x+d[0]*UNIT-actor.x)+abs(guest.y+d[1]*UNIT-actor.y)):
            pt = guest.x+dx*UNIT, guest.y+dy*UNIT
            if position_clear(plan,*pt) and segment_clear(plan,pt,(guest.x,guest.y)):
                system._household_route(plan,actor,pt)
                if actor.waypoints:
                    actor.target_x,actor.target_y = pt
                    actor.action = "visiting tables"
                    break
    if actor.action!="visiting tables":
        return False
    if actor.waypoints:
        system._walk_inside(npc,plan,actor)
    if not actor.waypoints:
        if (abs(actor.x-guest.x)+abs(actor.y-guest.y)>2*UNIT
                or not segment_clear(plan,(actor.x,actor.y),(guest.x,guest.y))):
            return False
        first,answer = LINES[(minute//30+minute//1440)%len(LINES)]
        speak(system.sim,npc,first)
        speak(system.sim,other,answer)
        actor.action = "chatting"
    return True
