"""A clatter draws listeners toward a place. Hearing alone never identifies a thief."""
from worldseed.core.rng import hash_u64
from worldseed.core.coords import WorldPos


from .field_traits import branch, ranks

TREE = (
    branch("Grip",("lift","Finger strength","Lift 40 g more per rank."),
        ("carry","Palm cradle","Lift 50 g more per rank."),
        ("heavy","Heavy lifting","Lift 80 g more for goods over 2 kg per rank."),
        ("wide","Broad grip","Lift 70 g more per litre of bulk up to 3 L per rank."),
        ("anchor","Elbows in","Lift 100 g more per rank.")),
    branch("Steadiness",("steady","Measured breath","Reduce shake by 2% per rank."),
        ("fine","Pinch grip","Reduce shake on items under 500 g by 3% per rank."),
        ("large","Two hands","Reduce shake over a litre by 3% per rank."),
        ("load","Under load","Reduce shake above half capacity by 4% per rank."),
        ("poise","Still fingers","Reduce shake by 3% per rank.")),
    branch("Handling",("pace","Quick wrists","Move 4 units faster per rank before rustling."),
        ("stall","Open air","Move 6 units faster per rank outside."),
        ("box","Drawer runner","Move 6 units faster per rank indoors."),
        ("light","Feather touch","Move 6 units faster per rank under 500 g."),
        ("flow","Quiet sweep","Move 10 units faster per rank before rustling.")),
    branch("Silence",("rim","Soft edges","Reduce rim noise by 2 per rank."),
        ("scrap","Untangle","Reduce clutter noise by 2 per rank."),
        ("drop","Break the fall","Reduce drop noise by 2 per rank."),
        ("cloth","Muffled cuff","Reduce bump noise by 1 per rank."),
        ("hush","Light touch","Reduce speed noise by 2 per rank.")))


def control(state,item,inside,strength,dexterity,skill):
    rank = ranks(state,"stealing")
    grams = item.mass_g
    litres = min(3,item.volume_ml/1000)
    limit = (650+strength*470+skill*270+dexterity*65+40*rank("lift")+50*rank("carry")
             +80*rank("heavy")*(grams>2000)+int(70*litres*rank("wide"))+100*rank("anchor"))
    load = grams/max(1,limit)
    tremor = (3+10*load+3*litres)/(1+.09*dexterity+.18*skill)
    steady = (2*rank("steady")+3*rank("fine")*(grams<500)+3*rank("large")*(litres>1)
              +4*rank("load")*(load>.5)+3*rank("poise"))
    pace = (4*rank("pace")+6*rank("box" if inside else "stall")+
            6*rank("light")*(grams<500)+10*rank("flow"))
    return limit,min(19,tremor*max(.12,1-steady/100)),pace


def disturb(sim,cmd):
    if noise := getattr(cmd,"noise",0):
        clatter(sim,cmd.item_id,max(0,noise-2*ranks(sim.state,"stealing")("hush")))


def bump(sim,item,reason):
    from . import progression, skills
    rank = ranks(sim.state,"stealing")
    noise = {"rim":48,"drop":100,"clutter":65}[reason]
    # A failed lift never sends a transfer command. Award this attempt here.
    before = getattr(sim.state,"player_experience",0)
    skills.practice(sim,"stealing",1)
    if hasattr(sim,"log"):
        progression.announce(sim,before)
    noise -= 2*rank("scrap" if reason=="clutter" else reason)
    clatter(sim,item,noise-rank("cloth"))


def clatter(sim,item,noise):
    if not noise:
        return
    minute = sim.clock.minute
    inside = sim.interiors.player_presence()
    risk = min(100,noise*(2 if inside else 1))
    # A series of lifts can occur in a single turn. Use the practice counter
    # to vary audible failures without advancing the world clock.
    attempt = getattr(sim.state,"player_skill_checks",{}).get("stealing",0)
    if hash_u64(sim.seed,"clatter",minute,sim.turn,item,attempt)%100 >= risk:
        return
    sim._message("Clatter! The sound carries through the house." if inside else "Clatter! That was loud.")
    if inside:
        plan = sim.interiors.current_plan()
        for uid,actor in sim.interiors.actors_in_space(plan.uid):
            npc = sim.state.npcs.get(uid)
            if not npc or not npc.alive or npc.hp<=0:
                continue
            actor.action = "investigating noise"
            actor.target_x,actor.target_y = inside.x,inside.y
            sim.interiors._household_route(plan,actor,(inside.x,inside.y))
            note(sim,npc,minute,inside.x,inside.y,plan.uid)
    else:
        p = sim.player_pos
        for npc in sim.npcs.indexed_npcs_in_rect(p.x-6,p.y-6,p.x+6,p.y+6,p.z):
            if (npc.alive and npc.hp>0 and npc.uid not in sim.state.interior_actors
                    and abs(npc.x-p.x)+abs(npc.y-p.y)<=6):
                note(sim,npc,minute,p.x,p.y,"")


SEARCH_MINUTES = 6
SEARCH_LINES = (
    ("What was that? I'll take a look.", "Quiet now. Back to it."),
    ("I heard something over there.", "Whatever it was, it's gone quiet."),
    ("Who's there?", "No answer. I'll keep an eye out."),
    ("Something fell. Let me check.", "Well, nothing else has fallen."),
)


def _search(npc):
    # Another memory (including witnessing the theft itself) can follow the noise.
    return next((m for m in reversed(npc.memories) if m.get("type")=="clatter"), None)


def _say(sim,npc,rec,finished):
    from .listening import speak
    index = hash_u64(sim.seed,"investigation.speech",npc.uid,rec["minute"]) % len(SEARCH_LINES)
    speak(sim,npc,SEARCH_LINES[index][int(finished)])


def note(sim,npc,minute,x,y,space):
    rec = _search(npc)
    if (rec and not rec.get("finished") and rec["subject"]==space
            and minute < rec["minute"]+SEARCH_MINUTES):
        # Further bumps redirect the search without repeating the opening line.
        rec.update(x=x,y=y)
        return
    npc.memories.append(dict(type="clatter",minute=minute,subject=space,x=x,y=y,salience=3,valence=-2))
    del npc.memories[:-40]
    _say(sim,npc,npc.memories[-1],False)


def investigate(sim,npc,minute,plan=None,actor=None):
    if not npc.memories:
        return False
    rec = _search(npc)
    if not rec or rec.get("finished") or rec["subject"]!=(plan.uid if plan else ""):
        return False
    end = rec["minute"]+SEARCH_MINUTES
    if minute >= end:
        rec["finished"] = True
        if minute <= end+1:
            _say(sim,npc,rec,True)
        return False
    if plan:
        if actor.waypoints:
            sim.interiors._walk_inside(npc,plan,actor)
    else:
        from .party import advance
        advance(sim,npc,WorldPos(rec["x"],rec["y"],npc.z))
    return True
