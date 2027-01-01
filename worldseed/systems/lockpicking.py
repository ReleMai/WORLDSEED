"""Lock plans are derived from the lock, attempt count, skill and equipped tools.

The panel records normalized positions only. A command rebuilds its plan and
judges every stop, so neither a client-side success flag nor wall time is saved.
"""
from dataclasses import dataclass

from worldseed.core.rng import hash_u64
from .field_traits import branch, ranks

CRUDE = "core:crude_lockpick"
PLAIN = "core:lockpick"
FINE = "core:tempered_lockpick"
STANCES = ("stalk", "aggressive")
NO_PICK = "You need a lockpick."
REQUIRES = "Tempered lockpicks need Lockpicking 4 or the Fine tension talent."
TREE = (
    branch("Reading the lock",
           ("guide", "Gauge marks", "Widen each side of every target by 2 units per rank."),
           ("first", "Find the lip", "Widen the opening pin by 5 units each side per rank."),
           ("last", "Final click", "Widen the final pin by 5 units each side per rank."),
           ("ward", "False gates", "Level 30+ locks gain 3 units each side per rank."),
           ("slow", "Patient ear", "Add 40 ms per rank to each sweep.")),
    branch("Keys of the town",
           ("door", "Latch lifter", "Door targets gain 4 units each side per rank."),
           ("container", "Coffer spring", "Chest targets gain 4 units each side per rank."),
           ("cell", "Iron bars", "Cell targets gain 4 units each side per rank."),
           ("ruin", "Buried wards", "Ancient locks gain 4 units each side per rank."),
           ("stalk", "Light touch", "In Sneak, add 40 ms per rank to the sweep.")),
    branch("A pickmaker’s hand",
           ("crude", "Scrap hook", "Crude picks gain 5 units each side per rank."),
           ("plain", "Round file", "Ordinary picks gain 4 units each side per rank."),
           ("temper", "Fine tension", "Use tempered picks early. Gain 3 units each side per rank with them."),
           ("spare", "Spring steel", "Reduce break chance by 1 percentage point per rank."),
           ("brace", "Thumb rest", "Crude picks get 60 ms more per sweep per rank.")),
    branch("Time and pressure",
           ("quick", "Fast turn", "Reduce total game time by 3% per rank."),
           ("rush", "Familiar hinge", "On doors, reduce time by 2% per rank."),
           ("chest", "Box latch", "On storage, reduce time by 2% per rank."),
           ("shackle", "Gaoler’s secret", "On cells, reduce time by 2% per rank."),
           ("hold", "Sure grip", "Allow 1 extra miss at ranks 1, 5 and 9.")),
)


def tool(state, inventory):
    from .gear_slots import in_hand
    held = in_hand(state)
    if held == FINE and inventory.count(FINE) and (state.player_skills.get("lockpicking",0)>=4
                                  or ranks(state,"lockpicking")("temper")):
        return FINE
    return held if held in (PLAIN, CRUDE) and inventory.count(held) else ""


def missing(inv, state):
    from .gear_slots import in_hand
    if inv.count(FINE) and in_hand(state) == FINE:
        return REQUIRES
    return "Equip a lockpick first." if any(inv.count(i) for i in (FINE, PLAIN, CRUDE)) else NO_PICK


@dataclass(frozen=True, slots=True)
class Lock:
    tool: str
    centers: tuple[int,...]
    margins: tuple[int,...]
    sweep_ms: int
    strikes: int
    breakage: int
    minutes: int
    odds: int

    def assess(self, stops):
        """Return pins, missed stops and a final verdict. None means incomplete."""
        pins = misses = 0
        if type(stops) is not tuple or len(stops)>len(self.centers)+self.strikes-1:
            return 0,0,None
        for stop in stops:
            if (type(stop) is not int or not 0<=stop<=1000 or pins==len(self.centers)
                    or misses==self.strikes):
                return 0,0,None
            if abs(stop-self.centers[pins])<=self.margins[pins]:
                pins+=1
            else:
                misses+=1
        verdict = True if pins==len(self.centers) else False if misses==self.strikes else None
        return pins,misses,verdict


def plan(state, seed, inv, kind, uid, level, attempt, dexterity, skill=None):
    pick = tool(state,inv)
    if not pick:
        return None
    r = ranks(state,"lockpicking")
    sneak = ranks(state,"stealth")
    if skill is None:
        skill = state.player_skills.get("lockpicking",0)
    band = max(0,min(5,level//10))
    count = 3 + min(3,band//2 + int(kind in ("cell","ruin")))
    centers = tuple(220 + hash_u64(seed,"lock.pins",kind,uid,attempt,i)%561 for i in range(count))
    grade = {CRUDE:-20, PLAIN:0, FINE:32}[pick]
    width = 109 - 10*band + grade + 4*skill + 2*(dexterity-5) + 2*r("guide") + 4*r(kind)
    width += 2*sneak({"door":"door","container":"storage"}.get(kind,""))
    if level>=30:
        width += 3*r("ward") + 2*sneak("vault")
    width += {CRUDE:5*r("crude"), PLAIN:4*r("plain"), FINE:3*r("temper")}[pick]
    margins = tuple(max(35,min(210,width + (5*r("first") if i==0 else 5*r("last")
                                    if i==count-1 else 0))) for i in range(count))
    sweep = 1470-90*band + 35*skill + 5*grade + 40*r("slow")
    if state.player_hunting_stance=="stalk":
        sweep += 40*r("stalk")
    if pick==CRUDE:
        sweep += 60*r("brace")
    strikes = 3 + int(pick==FINE) + (r("hold")+3)//4
    breakage = {CRUDE:49,PLAIN:25,FINE:15}[pick] - skill - r("spare")
    if kind=="door":
        breakage -= sneak("breakage")
    speed = 3*r("quick") + 2*sneak("pins") + 2*r({"door":"rush","container":"chest","cell":"shackle"}.get(kind,""))
    minutes = max(1,(5+max(0,band-2))*max(25,100-speed)//100)
    odds = max(5,min(96,31+7*skill+2*dexterity-level+(width-88)//2))
    return Lock(pick,centers,margins,sweep,strikes,max(0,breakage),minutes,odds)


def resolve(plan, stops, inv, seed, uid, attempt, minute):
    """A legacy command without a trace uses its existing skill check."""
    if stops is None:
        verdict = (
            hash_u64(seed,"lock.auto",uid,attempt,minute)%100 < plan.odds)
    else:
        verdict = plan.assess(stops)[2]
    if verdict is None:
        return None,"That lock has changed. Try again.",0
    if not verdict:
        snaps = hash_u64(seed,"lock.wear",uid,attempt,minute)%100 < plan.breakage
        if snaps:
            inv.remove(plan.tool,1)
        return False,"The pick snaps." if snaps else "The lock holds. Your pick survives.",plan.minutes
    return True,"The lock opens.",plan.minutes


def learn(sim, success):
    from .skills import practice
    practice(sim,"lockpicking",6 if success else 2)
    if sim.state.player_hunting_stance=="stalk":
        practice(sim,"stealth",2 if success else 1)



def preview(sim, kind, uid):
    from worldseed.entities.components import Inventory
    from .state import pos_key
    inv = sim.entities.get(sim.player_id, Inventory)
    if kind!="cell" and sim.state.player_hunting_stance not in STANCES:
        return "Choose Sneak or Aggressive stance to work a lock."
    if kind=="cell":
        from .cell_doors import locate
        found = locate(sim,uid)
        if not found or not found[1]:
            return "Move close to an occupied cell."
        from .watch_evidence import GATE
        level = 46 if found[1]==GATE else 34 if found[0]["captives"][found[1]]["site"]=="prison" else 21
        attempt = sim.clock.minute
    elif kind=="ruin":
        p=sim.player_pos
        if (uid.z!=p.z or abs(uid.x-p.x)+abs(uid.y-p.y)!=1 or not sim.dungeons.is_locked(uid)
                or pos_key(uid.x,uid.y,uid.z) not in sim.visible_tiles_set):
            return "Stand beside the locked barrier."
        level, attempt, uid = 45, sim.clock.minute, pos_key(uid.x,uid.y,uid.z)
    else:
        if kind=="door":
            target = sim.property_security.door_by_id(uid)
            p=sim.player_pos
            if (not target or abs(target.x-p.x)+abs(target.y-p.y)>1 or target.z!=p.z
                    or sim.interiors.player_presence()):
                return "Stand beside the locked door."
            if target.forced or sim.property_security.authorized_player(target):
                return "You can already enter."
        else:
            target = sim._command_container(uid)
            if not target:
                return "Move closer to the storage."
            if not sim.property_storage.blocks_actor(target,"player"):
                return "You already have access."
        if not target.locked:
            return "It is already unlocked."
        level, attempt=target.lock_level, target.pick_attempts+1
    return plan(sim.state,sim.seed,inv,kind,uid,level,attempt,sim.player_attribute("dexterity")) or missing(inv, sim.state)


def special(sim, command):
    """Resolve gates and ancient locks against an occupied room or live barrier."""
    from worldseed.entities.components import Inventory
    from worldseed.sim.commands import LockpickCellCommand
    from worldseed.core.coords import WorldPos
    from .state import pos_key
    from . import cell_doors
    if type(command.actor) is not int or command.actor != sim.player_id or command.stops is None:
        return "Invalid lock attempt.",0
    cell = isinstance(command,LockpickCellCommand)
    target = command.room_uid if cell else WorldPos(command.x,command.y,command.z)
    lock = preview(sim, "cell" if cell else "ruin", target)
    if isinstance(lock,str):
        return lock,0
    minute = sim.clock.minute
    inv = sim.entities.get(sim.player_id,Inventory)
    uid = target if cell else pos_key(target.x,target.y,target.z)
    ok,msg,minutes = resolve(lock,command.stops,inv,sim.seed,uid,minute,minute)
    if ok:
        if cell:
            d, prisoner = cell_doors.locate(sim,target)
            msg=cell_doors.free(sim,d,prisoner,"pick",opened=True)
        else:
            sim.dungeons.release_barrier(uid)
            msg="The ancient mechanism clicks open."
    if minutes:
        learn(sim,ok)
    return msg,minutes
