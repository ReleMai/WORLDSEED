"""A charge is a preview until the player lifts the molten crucible.

Only material counts and 100 ms bellows samples cross the command boundary.
The station recomputes assays, alloy, heat and yield from the current pack.
"""
from array import array
from dataclasses import dataclass

from worldseed.core import daylight
from worldseed.entities.components import Inventory
from . import meal_quality, ore_quality, skills, workshop_perks


FEED = ("core:iron_ore","core:washed_ore_fragments","core:copper_ore",
        "core:copper_granules","core:tin_ore","core:coal")
INPUTS = (*FEED,"core:charcoal","core:metal_scraps")
METALS = ("iron","steel","copper","bronze")
INGOTS = ("core:iron_bloom","core:steel_billet","core:copper_ingot","core:bronze_ingot")
# Sixteen 80 g fragments recover one half-bloom (1 kg after slag).
SCRAPS_PER_PORTION = 16
LIMITS = (6,3,6,6,6,12,12,6*SCRAPS_PER_PORTION)
STEPS = 80
TICK = 100
WINDOW = 65


@dataclass(frozen=True)
class Charge:
    reason: str
    name: str = ""
    count: int = 0
    grade: int = 0
    tin: int = 0
    target: int = 0
    heat: int = 0
    steady: int = 0
    purity: int = 0
    quality: int = 0
    fuel_grade: int | None = None
    scrap_pct: int = 0
    window: int = WINDOW
    scale_loss: int = 0
    cooldown: int = 0

    @property
    def molten(self):
        return not self.reason and self.heat >= self.target-self.window


def reference(metal, grade, tin, fuel, count, skill, samples, skim=0, fuel_grade=50, scrap_pct=0):
    """Fuel sets the carbon balance. Excessive heat loses usable metal to scale."""
    target = (1580,1510,1130,1080)[metal]
    ideal = (2,4,1,1)[metal]*count
    penalty = abs(ideal-fuel)*9//count
    if metal==3:
        penalty += abs(tin-10)*3
    draft = (fuel_grade+5)//10-5
    residue = (scrap_pct+9)//10
    heat,steady,scale = 350,0,0
    for i,pressure in enumerate(samples):
        pulse = pressure*42 + (draft if pressure>0 else 0)
        heat += pulse + (6 if heat < target-100 else -8) + (i//10%3-1)*4
        heat = max(250,min(target+190,heat))
        steady += abs(heat-target) <= WINDOW
        scale += heat > target+110
    purity = max(1,min(100,30+skim+draft-residue+grade*3//5+min(40,steady)//4-penalty//2-scale//3))
    quality = max(1,min(100,(purity*2+grade)//3+skill-residue-penalty//2-max(0,36-steady)//2))
    return target,heat,steady,purity,quality


def fire(metal, grade, tin, fuel, count, skill, samples, skim=0, fuel_grade=50, scrap_pct=0):
    lib = daylight.native()
    fn = getattr(lib,"ws_charge_v2",None)
    # An older library may evaluate an ordinary virgin charge only.
    classic = fuel_grade==50 and scrap_pct==0
    if fn or (classic and hasattr(lib,"ws_charge_v1")):
        row = array("i",(metal,grade,tin,fuel,count,skill,skim,*samples))
        if fn:
            row.extend((fuel_grade,scrap_pct))
        else:
            fn = lib.ws_charge_v1
        return tuple(daylight._batch(fn,5,row))
    return reference(metal,grade,tin,fuel,count,skill,samples,skim,fuel_grade,scrap_pct)


def technique(quantities):
    """Apply one workshop path per melt, selected by the dominant feed."""
    iron,washed,copper,granules = quantities[:4]
    if not (copper or granules):
        return "core:iron_bloom" if iron>=2*washed else "core:craft_smelt_sorted_iron_fragments"
    return "core:copper_ingot" if copper>=granules else "core:craft_smelt_selected_copper_granules"


def preview(sim, quantities, samples=()):
    if (len(quantities) not in (len(FEED),len(INPUTS)) or len(samples)>STEPS
            or any(type(n) is not int or not 0<=n<=limit for n,limit in zip(quantities,LIMITS))
            or any(type(n) is not int or not -1<=n<=1 for n in samples)):
        return Charge("Invalid charge or bellows input.")
    inv = sim.entities.get(sim.player_id,Inventory)
    for item,n in zip(INPUTS,quantities):
        if n>inv.count(item):
            return Charge(f"Short of {sim.registry.items[item].name.lower()}.")
    if len(quantities)==len(FEED):
        quantities = (*quantities,0,0)
    iron,washed,copper,granules,tin,coal,charcoal,scraps = quantities
    fuel = coal+charcoal
    if fuel>12:
        return Charge("Use at most 12 fuel portions in one charge.")
    mass = [sum(g*n for g,n in ore_quality.runs(sim.state,"player",iid,qty)) if qty else 0
            for iid,qty in zip(INPUTS,quantities)]
    burn = (mass[5]+mass[6])//fuel if fuel else None
    # Scrap has no known alloy. It follows the fresh base, or makes iron alone.
    red = copper+granules
    ferrous = not red
    if (iron or washed) and (red or tin):
        return Charge("Keep iron separate from copper and tin.")
    if tin and not red:
        return Charge("Add copper for bronze.")
    unit = SCRAPS_PER_PORTION
    total = unit*(iron+washed*2+red)+scraps
    if not total:
        return Charge("Add ore or metal scraps to the crucible.",fuel_grade=burn)
    if total>6*unit:
        return Charge("The crucible holds at most three bars.")
    portions = total//unit
    if not portions or portions%2:
        missing = 2*unit-total%(2*unit)
        return Charge(f"Finish the bar with ore or {missing} more scraps.",fuel_grade=burn)
    count = portions//2
    # One washed lot replaces a pair of raw iron portions. Each small tin
    # parcel is 1/9 of a copper pair before allowing for unequal assays.
    # An incomplete bundle can enrich lean ore but contributes inclusions too.
    base = (mass[0]+2*mass[1]+mass[2]+mass[3])*unit+mass[7]
    recovered = 9*base+2*mass[4]*unit
    percent = (200*mass[4]*unit+recovered//2)//max(1,recovered)
    grade = recovered//(9*total+2*unit*tin)
    scrap_pct = (100*scraps+total//2)//total
    metal = (1 if fuel>=3*count else 0) if ferrous else (3 if tin else 2)
    name = METALS[metal]
    if tin and not 4<=percent<=22:
        return Charge("Adjust the copper and tin balance.",name,count,grade,percent)
    rid = technique(quantities)
    skim = workshop_perks.rank_for(sim.state,rid,"purity")
    saved = min(count,workshop_perks.rank_for(sim.state,rid,"trim"))
    # Even a fully trained or modded fuel-saving path needs a real fire.
    minimum = max(1,count*(2 if ferrous else 1)-saved)
    if burn is None or fuel<minimum:
        return Charge(f"Add {minimum-fuel} more fuel. Coal and charcoal can mix.",
                      name,count,grade,percent,fuel_grade=burn,scrap_pct=scrap_pct)
    # Fuel efficiency can cover a shortfall without changing the intended alloy.
    credit = min(saved,max(0,count*(4 if metal==1 else 2)-fuel))
    values = fire(metal,grade,percent,fuel+credit,count,skills.bonus(sim,"smelting"),samples,
                  skim,burn,scrap_pct)
    return Charge("",name,count,grade,percent,*values,burn,scrap_pct)


def commit(sim,payload):
    """Called only after the station has verified free tongs, access and reach."""
    from . import draft, moodlets
    if not isinstance(payload,tuple):
        return None,"Complete the full melt first."
    if payload[:1]==(draft.MARK,):
        quantities = payload[1:1+len(INPUTS)]
        samples = payload[1+len(INPUTS):]
        if not draft.HOLD<=len(samples)<=draft.MAX_TICKS or any(type(n)!=int or not 0<=n<=3 for n in samples):
            return None,"Invalid bellows record."
        try:
            charge = draft.assess(sim,preview(sim,quantities),samples)
        except ValueError:
            return None,"Let the bellows refill between strokes."
        if charge.reason or charge.steady<draft.HOLD or abs(charge.heat-charge.target)>charge.window:
            return None,charge.reason or "Keep the melt in the green band for six seconds."
    elif len(payload)-STEPS in (len(FEED),len(INPUTS)):
        # Existing command replays use the original fixed-length pressure units.
        quantities = payload[:-STEPS]
        charge = preview(sim,quantities,payload[-STEPS:])
    else:
        return None,"Complete the full melt first."
    if not charge.molten:
        return None,charge.reason or "The charge is too cold to pour."
    inv = sim.entities.get(sim.player_id,Inventory)
    costs = {item:n for item,n in zip(INPUTS,quantities) if n}
    for item,n in costs.items():
        inv.remove(item,n)
    meal_quality.move(sim.state,costs,"player")
    workshop_perks.after_order(sim,sim.registry.recipes[technique(quantities)])
    skills.practice(sim,"smelting",4+charge.count)
    if hasattr(sim.state,"mood_until"):
        if charge.scale_loss or charge.steady>=draft.HOLD:
            moodlets.impression(sim.state, "scaled" if charge.scale_loss else "true_heat",sim.clock.minute)
        if charge.scrap_pct:
            moodlets.impression(sim.state,"second_life",sim.clock.minute)
        elif charge.name=="bronze" and abs(charge.tin-10)<=1:
            moodlets.impression(sim.state,"fine_alloy",sim.clock.minute)
    if charge.name=="steel":
        skills.practice(sim,"steelmaking",2+charge.count)
    result = dict(item=INGOTS[METALS.index(charge.name)],material="core:"+charge.name,
                  count=charge.count,quality=charge.quality,purity=charge.purity)
    return result,f"Molten {charge.name} · {charge.purity}% pure. Carry the crucible to the mold."
