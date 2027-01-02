"""Defensive maneuvers. Coverage and costs are also used by combat previews."""

DEFENSE = {
    "shield": (
        ("Shield angles", (
            ("High guard", "Add 2 points of head and neck coverage per rank.", "high_guard"),
            ("Knee shelter", "Add 2 points of leg coverage per rank.", "knee_shelter"),
            ("Side step", "Add 3 points of side coverage per rank.", "side_step"),
            ("Over the shoulder", "Add 2 points of rear coverage per rank.", "rear"),
            ("Front rank", "Add 1 point of frontal coverage per rank.", "front"),
        )),
        ("Raised guard", (
            ("Quick raise", "Raising guard costs 1 less stamina per four ranks, starting at rank 1.", "raise"),
            ("Arrow screen", "Raised guard adds 2 points of projectile coverage per rank.", "arrow_screen"),
            ("Shield hook", "Guarding softens a blocked strike by 1 per three ranks, starting at rank 1.", "guard_block"),
            ("Rest on the rim", "Guarding offsets 2 fatigue penalties to coverage per rank.", "rest"),
            ("Locked elbow", "Blocking in guard saves 1 stamina per three ranks, starting at rank 1.", "guard_drain"),
        )),
        ("Braced line", (
            ("Plant feet", "Bracing costs 1 less stamina per three ranks, starting at rank 1.", "plant"),
            ("Grounded rim", "Bracing adds 3 stability per rank, up to 100.", "ground"),
            ("Deflection", "Bracing blocks another 2% of incoming damage per rank.", "deflect"),
            ("Catch the point", "Bracing blocks 1 more point per rank against piercing strikes and bites.", "catch"),
            ("Rebound", "A braced block exhausts the attacker by 2 per rank.", "rebound"),
        )),
        ("Shield assault", (
            ("Short drive", "Bashing costs 1 less stamina per three ranks, starting at rank 1.", "short_drive"),
            ("Square hit", "Add 2 points of bash accuracy per rank.", "square"),
            ("Iron boss", "Bashes deal 1 extra damage per two ranks, starting at rank 1.", "boss"),
            ("Rim sweep", "Successful bash staggers last 1 extra turn per six ranks, starting at rank 1.", "sweep"),
            ("Shoulder charge", "Add 2 bash push force per rank and push a second tile at rank 8.", "shove"),
        )),
    ),
    "evasion": (
        ("Footwork", (
            ("Slip step", "Dodging costs 1 less stamina per four ranks, starting at rank 1. Minimum 1.", "slip"),
            ("Duck under", "Add 2 points of active melee dodge chance per rank.", "duck"),
            ("Read the release", "Add 3 points of active ranged dodge chance per rank.", "read_release"),
            ("Keep moving", "Offset 1 point of fatigue penalty to dodge per rank.", "keep_moving"),
            ("Short stride", "A committed dodge tolerates 1 more point of leg impairment per two ranks, starting at rank 1.", "stride"),
        )),
        ("Parrying", (
            ("Small circle", "Parrying costs 1 less stamina per four ranks, starting at rank 1. Minimum 1.", "circle"),
            ("Meet the blade", "Add 2 points of parry chance per rank.", "meet"),
            ("Turn the edge", "Partial parries redirect 1 more damage per two ranks, starting at rank 1.", "turn"),
            ("Perfect bind", "Add 2 points per rank to the full parry window within successful parries.", "bind"),
            ("Knuckle rap", "A successful parry gives the attacker 1 pain per rank.", "rap"),
        )),
        ("Glancing blows", (
            ("Yield to force", "Reduce incoming charge bonuses by 5 percentage points per rank.", "yield"),
            ("Breakfall", "Reduce random fracture chance by 3 points per rank. Bone trauma still fractures.", "breakfall"),
            ("Roll away", "Reduce bleeding from direct hits by 1 per three ranks, starting at rank 1.", "roll"),
            ("Turn sideways", "Reduce cutting damage before shields by another 2% per rank.", "sideways"),
            ("Loose shoulders", "Reduce blunt and crushing damage before shields by another 2% per rank.", "loose"),
        )),
        ("Reversals", (
            ("Reset stance", "A successful dodge restores 1 stamina per three ranks, starting at rank 1.", "reset"),
            ("Blade rest", "Parrying a strike restores 1 stamina per four ranks, starting at rank 1.", "blade_rest"),
            ("Open side", "Offset 1 point of shield weight penalty to dodge per rank.", "open_side"),
            ("Catch breath", "A successful dodge relieves 1 pain per four ranks, starting at rank 1.", "relief"),
            ("Change hands", "Offset 1 point of arm injury penalty to parry per rank.", "change_hands"),
        )),
    ),
}


def steps(rank, size):
    return (rank + size - 1) // size


def cost(state, mode, base):
    from .talents import power
    skill, tag, width = {
        "guard": ("shield","raise",4), "brace": ("shield","plant",3),
        "bash": ("shield","short_drive",3), "dodge": ("evasion","slip",4),
        "parry": ("evasion","circle",4),
    }[mode]
    from .pack_load import stamina_cost
    value = max(1, base - steps(power(state,skill,tag),width))
    # Parry derives from the discounted melee strike already.
    return value if mode=="parry" else stamina_cost(state,value)


def coverage(state, group, attack, arc, guarding, fatigue):
    from .talents import power
    bonus = power(state,"shield","front") if arc == 100 else (
        3 * power(state,"shield","side_step") if arc == 65 else 2 * power(state,"shield","rear"))
    if group == "head":
        bonus += 2 * power(state,"shield","high_guard")
    elif group == "legs":
        bonus += 2 * power(state,"shield","knee_shelter")
    if guarding:
        bonus += min(fatigue, 2 * power(state,"shield","rest"))
        if attack == "ranged":
            bonus += 2 * power(state,"shield","arrow_screen")
    return bonus


def exhaust(target, amount):
    """Residents accumulate fatigue. Animals spend their existing stamina."""
    if hasattr(target,"stamina"):
        target.stamina = max(0,target.stamina-amount)
    else:
        target.rest = min(100,target.rest+amount)


def counter(state, source_uid, *, pain=0, fatigue=0):
    if not (source_uid and (pain or fatigue)):
        return
    target = state.creatures.get(source_uid) or state.npcs.get(source_uid)
    if target and target.hp > 0:
        if pain:
            target.pain = min(100, target.pain + pain)
        if fatigue:
            exhaust(target, fatigue)
