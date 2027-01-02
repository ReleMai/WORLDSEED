"""Local craftsmen use the same shift, materials, reservations and market as other trades."""
from worldseed.core.rng import hash_u64

TIPS = (
    ("Where should I start?", "Try a salt dish with one lump. Pull up one side from the foot. Slow down and compress the rim at the top."),
    ("How do I keep the wheel steady?", "The clay slows the wheel as you pull. Use E to speed up and Q to slow down. Stay in the green and ease off near the lip."),
    ("How do I save a thin spot?", "Bring the tool back out to the line and work gently over that ring. I check the lip and foot again before lifting."),
    ("How do I fire a pot?", "Load your bat into one of the six kiln slots. Go back to work. Collect the piece when it cools, and save any shards for grog."),
    ("How do I steady my hands?", "Practise the same shape. Expertise helps the finish. The more you throw, the less your grip slips."),
)

CALLS = (
    "Feel the clay slowing the wheel? Give the treadle another push.",
    "A grain urn wants thirty-nine turns a minute at the wall. Slower at the lip.",
    "Pull from the foot. Ease off the treadle at the rim.",
    "See that thin spot? Pull the clay back out before lifting.",
    "Smooth the wall before you fire. Rough spots crack first.",
    "Save every broken pot. We crush the shards for grog.",
)


def staff(town, skeleton, residents, seed, recruits=()):
    sites = sorted(s.uid for s in skeleton.structures if not s.destroyed and s.function=="pottery")
    if not sites:
        return
    people = [n for n in (*residents,*recruits) if n.alive and n.age>=16]
    assigned = {n.workplace_id for n in people if n.occupation=="potter"}
    fresh = {n.uid for n in recruits}
    available = [n for n in people if not n.workplace_id and not n.employment and not n.assigned_process_id
                 and not n.tasks and (n.occupation in ("potter","unemployed") or
                 (n.uid in fresh and n.occupation in ("farmer","herder","laborer")))]
    for uid in sites:
        if uid in assigned or not available:
            continue
        npc = min(available,key=lambda n:(n.occupation!="potter",n.occupation!="unemployed",n.uid))
        available.remove(npc)
        npc.occupation = "potter"
        npc.workplace_id = uid
    for npc in people:
        if npc.occupation=="potter" and "pottery" not in npc.skills:
            base = 1+min(5,town.population//80)+int("mining" in town.resource_specializations)
            npc.skills["pottery"] = base+hash_u64(seed,"potters.training",town.uid,npc.uid)%3
            npc.skills["kilncraft"] = max(1,npc.skills["pottery"]-1)


def demonstration(sim, voices, slot):
    from . import language, listening, skills
    for voice in voices:
        npc = voice.npc
        if npc.occupation!="potter" or voice.distance>4:
            continue
        line = CALLS[(slot//3+hash_u64(sim.seed,"potters.lecture",npc.uid))%len(CALLS)]
        if listening.speak(sim,npc,line):
            if not language.barrier(sim.state,npc,"conversation"):
                skills.practice(sim,"pottery",1)
            return True
    return False
