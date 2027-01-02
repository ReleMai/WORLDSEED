"""Throwing is a replayable sequence of tool contacts, independent of display rate."""
from dataclasses import dataclass

from worldseed.core.daylight import pull_settings, wheel_band
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from . import moodlets, skills

WHEEL = "core:pottery_wheel_piece"
KILN = "core:kiln_piece"
CLAY = "core:clay_lump"
POT = "core:clay_pot"
# Both IDs can occur in learned recipes, queued jobs and paid orders in older saves.
POT_RECIPES = ("core:throw_clay_pot", POT)
MANUAL = "Shape the pot at a pottery wheel, then fire it in a kiln."
BANDS = 25
MIN_RINGS = (BANDS+1)//2
MAX_CONTACTS = 1500
MAX_PULL_MS = 2_000_000_000
TOLERANCE = 5
PULLS = ("Set the foot", "Pull the wall", "Compress the rim")


def zone(band):
    return 0 if band >= 18 else 1 if band >= 6 else 2


@dataclass(frozen=True)
class Pattern:
    clay: int
    height: int
    radii: tuple[int, ...]  # Nine samples from lip to foot.
    speed: int
    angle: int

    def profile(self):
        return [round((a*(3-r)+b*r)/3) for a,b in zip(self.radii,self.radii[1:])
                for r in range(3)] + [self.radii[-1]]


PATTERNS = {
    POT: Pattern(2,216,(90,75,86,118,135,129,116,96,77),48,35),
    "core:wheel_salt_dish": Pattern(1,94,(131,124,120,115,108,98,85,78,77),42,25),
    "core:wheel_reed_cup": Pattern(1,191,(95,89,87,84,82,80,75,69,69),55,35),
    "core:wheel_river_bowl": Pattern(1,148,(148,144,140,132,120,106,83,62,61),46,30),
    "core:wheel_berry_crock": Pattern(2,209,(100,81,107,128,137,134,120,100,78),51,40),
    "core:wheel_lamp_cup": Pattern(1,131,(135,130,123,102,76,46,45,60,69),48,45),
    "core:wheel_pilgrim_flask": Pattern(1,244,(47,36,41,98,118,120,107,76,49),61,50),
    "core:wheel_petal_vase": Pattern(1,267,(69,43,35,37,48,76,84,66,45),66,45),
    "core:wheel_grain_urn": Pattern(3,269,(88,81,111,130,139,133,115,91,75),39,35),
    "core:wheel_ink_bottle": Pattern(1,175,(50,38,33,38,103,104,105,104,100),58,55),
    "core:wheel_spiral_chalice": Pattern(1,258,(108,99,90,77,52,25,22,32,78),62,48),
}
TIERS = (
    (0, "Shabby", (217,166,138)),
    (3, "Common", (239,227,194)),
    (9, "Great", (114,223,168)),
    (20, "Amazing", (109,188,251)),
    (36, "Pristine", (255,204,89)),
)


def valid(raw):
    book, piece = raw.get("craft_expertise", {}), raw.get("unfired_vessel", {})
    return (isinstance(book,dict) and len(book)<=8192 and
            all(isinstance(k,str) and ":" in k and type(v) is int and 0<v<=TIERS[-1][0]
                for k,v in book.items()) and isinstance(piece,dict) and
            (not piece or (set(piece)=={"id","quality","profile"} and isinstance(piece["id"],str)
             and isinstance(piece["profile"],list) and len(piece["profile"])==BANDS
             and all(type(w) is int and 14<=w<=156 for w in piece["profile"])
             and piece["id"] in PATTERNS and type(piece["quality"]) is int and 1<=piece["quality"]<=100)))


def rank(state, iid):
    count = getattr(state,"craft_expertise",{}).get(iid,0)
    return sum(count>=need for need,_,_ in TIERS)-1


def record(state, iid, count=1):
    ledger = getattr(state,"craft_expertise",None)
    if ledger is not None and (iid in ledger or len(ledger)<8192):
        ledger[iid] = min(TIERS[-1][0], ledger.get(iid,0)+count)


class Throw:
    def __init__(self, sim, iid):
        self.iid, self.pattern = iid, PATTERNS[iid]
        self.target = self.pattern.profile()
        self.widths = [78]*BANDS
        self.expertise = rank(sim.state,iid)
        self.pottery = skills.bonus(sim,"pottery")
        self.dexterity = skills.score(sim,"dexterity")
        self.crafting = skills.bonus(sim,"crafting")
        self.control = min(40,2*self.pottery+self.dexterity+self.crafting)
        settings = pull_settings(self.pattern.speed,self.pattern.angle,self.pottery)
        self.settings = settings[:9]
        self.ring_drag, self.pressure_drag = settings[9:]
        self.seed = hash_u64(sim.seed,"wheel.grip",sim.clock.minute,iid)
        self.rhythm = hash_u64(sim.seed,"wheel.speed",sim.clock.minute,iid) & 32767
        self.stage_from = self.stage_to = self.settings[0]*1000
        self.stage_ms = 0
        self.contacts = []
        self.digs = self.strain = self.jitter = 0
        self.touched = set()
        self.steady = set()
        self.travel = 0

    def targets(self, band):
        i = 3*zone(band)
        return self.settings[i:i+3]

    def band_at(self, ms):
        return wheel_band(ms,self.pottery,self.rhythm,self.stage_from,self.stage_to,ms-self.stage_ms)

    def touch(self, band, radius, speed, angle, wet, ms=None):
        if len(self.contacts)>=MAX_CONTACTS or speed==0:
            return
        if not self.contacts or band != self.contacts[-1][0]:
            self.travel += 1
        rpm,tilt,water = self.targets(band)
        contact = (band,radius,speed,angle,wet)
        if ms is not None:
            # Only the input clock is recorded. Replay derives the green band from
            # the same seed and eases from the current base on each change of zone.
            base,center = self.band_at(ms)
            if self.stage_to != rpm*1000:
                self.stage_from,self.stage_to,self.stage_ms = base,rpm*1000,ms
            rpm = (center+500)//1000
            contact += (ms,)
        self.contacts.append(contact)
        deviations = abs(speed-rpm),abs(angle-tilt),abs(wet-water)
        error = sum(deviations)//3
        if max(deviations) <= TOLERANCE:
            self.steady.add(band)
        else:
            self.steady.discard(band)
        risk = max(0,4+error-self.control//2)
        roll = hash_u64(self.seed.to_bytes(8,"little"),"wheel.cut",len(self.contacts))
        self.jitter = round(((roll%201)-100)*max(0,36-self.control+error)/460)
        dig = (roll//201)%1000 < risk*2
        self.digs += int(dig)
        self.strain += error
        for k in range(max(0,band-2),min(BANDS,band+3)):
            pressure = 70-abs(k-band)*26
            cut = radius + self.jitter + (k-band)*(angle-tilt)//6 - 22*dig
            self.widths[k] = min(156,max(14,round(self.widths[k]+(cut-self.widths[k])*pressure/100)))
        self.touched.add(band)

    @property
    def fit(self):
        return max(0,100-round(sum(abs(a-b) for a,b in zip(self.target,self.widths))*2/BANDS))

    @property
    def quality(self):
        finish = (self.fit*3+len(self.touched)*4)//4
        finish += self.expertise*4 - max(0,32-self.control)//2
        finish -= (len(self.touched)-len(self.steady))//2
        return min(100,max(1,finish-self.strain//max(1,len(self.contacts))-min(20,self.digs*3)))


def crack_risk(quality, firing):
    return max(1, 72-quality*7//10-firing)


def on_collection(sim, quality, cracked):
    # The potter learns the outcome when unloading, even after a long absence.
    outcome = "cracked" if cracked else "masterpiece" if quality >= 85 else "fired"
    moodlets.impression(sim.state, outcome, sim.clock.minute)


def stations(sim, piece):
    """Keep wheel and kiln distinct even though both share a workshop tab."""
    studio = sim.interiors
    if studio.player_presence() is not None:
        plan = studio.current_plan()
        if plan:
            for f in plan.furniture:
                if f.piece_id == piece and studio.furniture_use_status(f.uid) == "available":
                    yield f.uid
        return
    pos, building = sim.player_pos, sim.building
    if piece == WHEEL:
        for s in building._nearby_structures(pos, 2):
            if (s.structure_id == "core:pottery_wheel" and s.z == pos.z
                    and max(abs(s.x-pos.x), abs(s.y-pos.y)) <= 2 and not building.damped_station(s)):
                yield f"{s.structure_id}:{s.x}:{s.y}:{s.z}"
    overlay = building.settlement_overlay
    if overlay is not None and pos.z == 0:
        for c in overlay.cells_in_bounds(pos.x-2, pos.y-2, pos.x+2, pos.y+2):
            if piece in (c.fixture_piece_id, c.structure_piece_id):
                yield fixture_uid(c, piece)


def fixture_uid(cell, piece):
    # The same placement may first be exposed in the yard, then in its room.
    field = "fixture_piece_uid" if getattr(cell,"fixture_piece_id","") == piece else "structure_piece_uid"
    return getattr(cell,field,"") or f"{cell.structure_id}:{cell.x}:{cell.y}:{piece}"


def distinct_patterns(recipes, known):
    """Prefer the wheel ID unless this save learned only the old hearth ID."""
    preferred = next((rid for rid in POT_RECIPES if rid in known), POT_RECIPES[0])
    return [r for r in recipes if r.id not in POT_RECIPES or r.id == preferred]


def reserved_order(state):
    """A pre-wheel save may already have paid for one or more pots."""
    return next((rid for rid in POT_RECIPES if rid in state.player_unfinished_crafts), None)


def pot_clay(state, batches=1):
    """Retain the one-lump saving earned on either version of the recipe."""
    from .workshop_perks import rank_for
    saving = max(rank_for(state,rid,"trim") for rid in POT_RECIPES)
    return PATTERNS[POT].clay*batches - min(batches,saving)


def clay_cost(sim, iid):
    if iid == POT:
        return 0 if reserved_order(sim.state) else pot_clay(sim.state)
    return PATTERNS[iid].clay


def _spend_clay(sim, iid, inv):
    # Lift exactly one of the already paid pieces per trip to the kiln.
    rid = reserved_order(sim.state) if iid == POT else None
    if not rid:
        return inv.remove(CLAY, clay_cost(sim,iid))
    job = sim.state.player_unfinished_crafts[rid]
    if job["inputs"].get(CLAY,0) < job["batches"]:
        return False
    if job["batches"] > 1:
        job["inputs"][CLAY] -= job["inputs"][CLAY] // job["batches"]
        job["batches"] -= 1
    else:
        del sim.state.player_unfinished_crafts[rid]
        queue = sim.state.player_work_queue
        if job.get("queued") and queue and queue[0]["id"] == rid:
            from .work_queue import consume_first
            consume_first(queue)
    return True


def operate(sim, command):
    """Validate at commit. Keep one unfired piece on a carrying bat between stations."""
    state = sim.state
    station = KILN if command.action in ("fire","collect") else WHEEL
    if command.actor != sim.player_id or command.furniture_uid not in stations(sim, station):
        return "Stand beside the kiln." if station==KILN else "Stand beside the potter’s wheel.", 0
    inv = sim.entities.get(sim.player_id,Inventory)
    if station==WHEEL:
        iid = command.vessel
        if state.unfired_vessel:
            return "Load your previous piece into a kiln first.", 0
        if (not isinstance(iid,str) or iid not in PATTERNS
                or not isinstance(command.contacts,tuple) or not 1<=len(command.contacts)<=MAX_CONTACTS):
            return "Choose a wheel pattern.", 0
        work = Throw(sim,iid)
        last_ms = 0
        for contact in command.contacts:
            if (not isinstance(contact,tuple) or len(contact) not in (5,6)
                    or len(contact)!=len(command.contacts[0])
                    or any(type(v) is not int or not 0<=v<=limit
                           for v,limit in zip(contact,(BANDS-1,156,100,90,100,MAX_PULL_MS)))):
                return "Invalid rib position.", 0
            if len(contact)==6:
                if contact[5]<last_ms:
                    return "Invalid wheel timing.", 0
                last_ms = contact[5]
            work.touch(*contact)
        if len(work.touched)<MIN_RINGS:
            return "Shape at least half the vessel before lifting it.", 0
        if not _spend_clay(sim,iid,inv):
            return "You need more clay.", 0
        state.unfired_vessel = dict(id=iid,quality=work.quality,profile=work.widths[:])
        moodlets.impression(state, "centred" if len(work.steady)>=18 else "clay_hands", sim.clock.minute)
        if iid == POT:
            for rid in POT_RECIPES:
                if rid in state.player_unseen_recipes:
                    state.player_unseen_recipes.remove(rid)
        record(state,iid)
        skills.practice(sim,"pottery",8)
        skills.practice(sim,"crafting",3)
        name = sim.registry.items[iid].name
        return f"Unfired {name} · quality {work.quality}/100. Take it to the kiln. +1 expertise.", 15
    from . import kilns
    if command.action == "collect":
        return kilns.collect(sim, command.furniture_uid, command.vessel, inv)
    return kilns.load(sim, command.furniture_uid)
