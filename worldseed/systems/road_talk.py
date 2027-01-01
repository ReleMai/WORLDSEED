"""Questions for road company members and people being held in their cells."""
from .outlaws import company
from .road_companies import charter

LINES = {
    "chieftain": ("What earns a place by your fire?", "Our runners start small. Bring me proof you can get past the watch."),
    "lookout": ("What have you seen from the ridge?", "I watch the roads. Dust above the trees means a wagon or a patrol."),
    "gaoler": ("Whose keys are those?", "The stockade keys. I sleep with them under my coat."),
    "fence": ("What’s your price?", "Half the usual price, buying or selling. Fine weapons and valuables keep their worth. Some owners remember a thief for a month."),
    "outrider": ("Who scouts the roads?", "I ride ahead to find the wagons. The company follows when I signal."),
    "raider": ("Where do you take the spoils?", "Back to the loot tent. If the watch takes me first the others get nothing."),
    "poacher": ("What put you in here?", "A snare on charter land. The warden wanted more coin than I had."),
    "courier": ("What happened on the road?", "The company took me on the road. I can still deliver my message if you get me out."),
}


def greeting(state, npc):
    d = company(state, npc)
    if not d or npc.uid not in d["roster"]:
        return ""
    if npc.uid in d["captives"]:
        site = d["captives"][npc.uid]["site"]
        keeper = "warden" if site == "prison" else "gaoler"
        if d.get("promises", {}).get(npc.uid, {}).get("status") == "active":
            return "I haven’t forgotten our bargain. Have you found a way to open the gate?"
        return f"Please, keep your voice down. The {keeper} carries the key. Can you get me out?"
    if not npc.uid.startswith("bandit:"):
        return ""
    if npc.occupation == "fence":
        local = charter(d)
        if (local and d.get("requests", {}).get(local.request) != "paid"
                and (d["member"] or state.player_faction_reputation.get(d["faction"], 0) >= 8)):
            return local.greeting
        return "Buying, selling, or looking for a job? I keep my own counsel."
    if d["member"]:
        return f"Back in camp, are you? The {d['name']} could use another pair of hands."
    return f"You’re on {d['name']} ground. Are you here to pay for passage?"


def topics(n, d):
    if n.uid in d["captives"]:
        return [("story", LINES.get(n.occupation, ("Why are they holding you?",))[0])]
    if not n.uid.startswith("bandit:"):
        return []
    return [("story", LINES.get(n.occupation, ("What’s your part in the company?",))[0]),
            ("camp", "Where can I find a fence?")]


def answer(n, d, action):
    if action == "camp":
        door = d["doors"].get("loot_tent")
        if door:
            return f"The loot tent at {door[0]}, {door[1]}. Ask the fence for work."
        return "We have no trading tent left here."
    if n.uid in d["captives"] and n.occupation not in ("poacher", "courier"):
        return "I lost a fight on patrol. I’d like another chance to get home."
    return LINES.get(n.occupation, ("", "I take my share of the guard shifts and road work."))[1]


def directions(sim,npc,d,topic):
    """A company knows its camp, its fence and the town on its road."""
    from worldseed.core.coords import WorldPos
    from .conversation import _direction
    from . import place_knowledge as places
    position=sim.player_pos
    center=WorldPos(*d["camp"])
    at_camp=max(abs(position.x-center.x),abs(position.y-center.y))<=20
    if at_camp:
        d["camp_known"]=True
    if topic=="place":
        if at_camp:
            if npc.uid in d["captives"]:
                return f"The {d['name']} have me locked in their stockade. The gaoler carries the key."
            return f"This is the {d['name']} camp. Follow the path south to the gate."
        if d["member"] or d.get("camp_known"):
            return f"The {d['name']} camp is {_direction(position,center)}. I’ve marked it on your map."
        return f"The {d['name']} watch this stretch of road."
    if topic=="market":
        if npc.occupation=="fence":
            return "You’ve found me. Ask about fence goods if you have something to sell."
        if at_camp or d["member"]:
            d["camp_known"]=True
            return answer(npc,d,"camp")
        return "Find our fence at the loot tent after you’ve paid for passage."
    if topic=="conditions":
        if d["member"]:
            return "Our scouts watch the wagons. Wear town colors if you want to get past the guards."
        return "Keep clear of the wagons when the outriders close in."
    town=sim.state.settlements[d["town"]]
    places.record_reports(sim.state,{town.uid:places.report(npc,town,sim.clock.minute,"directions")})
    return f"The trail joins the road to {town.name}, {_direction(position,town)}. Watch for patrols."
