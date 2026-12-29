"""Combat schools. A master teaches a named form for a particular weapon family."""
from worldseed.core.rng import hash_u64
from worldseed.systems import fighting, party
from worldseed.systems.place_knowledge import willing
from worldseed.systems.state import pos_key


MASTERS = {"guard", "combat_master"}
FORMS = {"fist": "Palm", "sword": "Crescent", "knife": "Fang", "axe": "Hew",
         "spear": "Lance", "club": "Hammer", "pick": "Hook", "bow": "Volley",
         "sling": "Cast", "crossbow": "Bolt"}
SCHOOLS = ("Ash", "Moon", "Dawn", "Crane", "Briar", "Gale", "Thorn", "Ice", "Sun",
           "Night", "Mist", "Star", "Wolf", "Rose", "Storm", "Flint")
LESSON_MINUTES = 15


def family(weapon):
    if weapon is None:
        return "fist"
    kind = weapon.weapon_class or next((k for k in FORMS if k in weapon.id),
                                       "knife" if weapon.damage_type == "cut" else "club")
    kind = {"staff": "club", "javelin": "spear"}.get(kind, kind)
    return kind if kind in FORMS else "bow" if weapon.range > 1 else "club"


def _signature(sim, master, kind):
    skill = "hunting" if kind in {"bow", "sling", "crossbow"} else "melee"
    level = max(0, master.skills.get(skill, 0))
    rank = min(6, 2 + level)
    school = hash_u64(sim.seed, "combat-school", master.faction_id)
    school_name = SCHOOLS[school % len(SCHOOLS)]
    # A combat forecast may show a technique before an introduction.
    prefix = f"{master.name[:24]}'s " if master.uid in sim.state.introduced_npcs else ""
    title = f"{prefix}{school_name} {FORMS[kind]} {rank}"
    return {"master": master.uid, "name": title, "rank": rank}


def active_form(sim, actor, weapon):
    kind = family(weapon)
    player = actor == "player"
    learner = sim.state if player else actor
    known = getattr(learner, "combat_forms", {}).get(kind, {})
    if (not player and getattr(actor, "occupation", "") in MASTERS and actor.age >= 18
            and kind in {"fist", family(fighting.npc_weapon(sim, actor))}):
        signature = _signature(sim, actor, kind)
        if signature["rank"] >= known.get("rank", 0):
            return signature
    return known


def _pupils(sim, master):
    yield "player", "You", sim.state
    for npc in sim.npcs.nearby_npcs(sim.player_pos, 3):
        if (npc is master or npc.age < 18 or npc.uid not in sim.state.introduced_npcs
                or party._distance(master,npc) > (3 if npc.uid in sim.state.player_party else 2)
                or not willing(sim.state, npc)
                or not party._ready(sim.state, npc, sim.clock.minute)
                or pos_key(npc.x, npc.y, npc.z) not in sim.visible_tiles_set
                or sim.npcs._protected_plan(npc)):
            continue
        yield npc.uid, npc.name, npc


def offers(sim, master):
    """Local menu read model, also rechecked when the lesson is requested."""
    from .language import barrier
    if (not master or master.occupation not in MASTERS or master.age < 18
            or master.uid not in sim.state.introduced_npcs or not willing(sim.state, master)
            or not party._ready(sim.state, master, sim.clock.minute)
            or sim._conversation_target(master.uid, notify=False) is not master
            or sim.npcs._protected_plan(master,allow_guard_duty=True) or sim.combat_active()):
        return {}
    if barrier(sim.state,master):
        return {}
    kinds = sorted({"fist", family(fighting.npc_weapon(sim, master))})
    rows = {}
    for uid, name, learner in _pupils(sim, master):
        for kind in kinds:
            signature = _signature(sim, master, kind)
            if learner.combat_forms.get(kind, {}).get("rank", 0) >= signature["rank"]:
                continue
            rows[(uid, kind)] = (f"{name} · {kind.title()} · {signature['name']} · {LESSON_MINUTES} min", signature)
    return rows


def teach(sim, command):
    master = sim.state.npcs.get(command.npc_uid)
    uid, kind = command.student_uid, command.weapon_class
    row = offers(sim, master).get((uid, kind))
    if row is None:
        return "No lesson available. Meet the master and pupil outdoors, close together and off duty.", 0
    learner = sim.state if uid == "player" else sim.state.npcs[uid]
    form = row[1]
    learner.combat_forms[kind] = dict(form)
    who = "You learn" if uid == "player" else f"{learner.name} learns"
    return f"{who} {form['name']} for {kind} combat.", LESSON_MINUTES


def valid_forms(forms):
    return (isinstance(forms, dict) and len(forms) <= len(FORMS)
            and all(kind in FORMS and isinstance(row, dict) and set(row) == {"name", "rank", "master"}
                    and isinstance(row["name"], str) and 0 < len(row["name"]) <= 80
                    and isinstance(row["master"], str) and 0 < len(row["master"]) <= 256
                    and type(row["rank"]) is int and 1 <= row["rank"] <= 6
                    for kind, row in forms.items()))
