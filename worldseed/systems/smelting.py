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
METALS = ("iron","steel","copper","bronze")
INGOTS = ("core:iron_bloom","core:steel_billet","core:copper_ingot","core:bronze_ingot")
LIMITS = (6,3,6,6,6,12)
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

    @property
    def molten(self):
        return not self.reason and self.heat >= self.target-WINDOW


def reference(metal, grade, tin, fuel, count, skill, samples, skim=0):
    """Fuel sets the carbon balance. Excessive heat loses usable metal to scale."""
    target = (1580,1510,1130,1080)[metal]
    ideal = (2,4,1,1)[metal]*count
    penalty = abs(ideal-fuel)*9//count
    if metal==3:
        penalty += abs(tin-10)*3
    heat,steady,scale = 350,0,0
    for i,pressure in enumerate(samples):
        heat += pressure*42 + (6 if heat < target-100 else -8) + (i//10%3-1)*4
        heat = max(250,min(target+190,heat))
        steady += abs(heat-target) <= WINDOW
        scale += heat > target+110
    purity = max(1,min(100,30+skim+grade*3//5+min(40,steady)//4-penalty//2-scale//3))
    quality = max(1,min(100,(purity*2+grade)//3+skill-penalty//2-max(0,36-steady)//2))
    return target,heat,steady,purity,quality


def fire(metal, grade, tin, fuel, count, skill, samples, skim=0):
    fn = getattr(daylight.native(),"ws_charge_v1",None)
    if fn:
        row = array("i",(metal,grade,tin,fuel,count,skill,skim,*samples))
        return tuple(daylight._batch(fn,5,row))
    return reference(metal,grade,tin,fuel,count,skill,samples,skim)


def technique(quantities):
    """Apply one workshop path per melt, selected by the dominant feed."""
    iron,washed,copper,granules,_,_ = quantities
    if iron or washed:
        return "core:iron_bloom" if iron>=2*washed else "core:craft_smelt_sorted_iron_fragments"
    return "core:copper_ingot" if copper>=granules else "core:craft_smelt_selected_copper_granules"


def preview(sim, quantities, samples=()):
    if (len(quantities)!=len(FEED) or len(samples)>STEPS
            or any(type(n) is not int or not 0<=n<=limit for n,limit in zip(quantities,LIMITS))
            or any(type(n) is not int or not -1<=n<=1 for n in samples)):
        return Charge("Invalid charge or bellows input.")
    inv = sim.entities.get(sim.player_id,Inventory)
    for item,n in zip(FEED,quantities):
        if n>inv.count(item):
            return Charge(f"Short of {sim.registry.items[item].name.lower()}.")
    iron,washed,copper,granules,tin,coal = quantities
    ferrous = iron+washed*2
    red = copper+granules
    units = ferrous+red
    if ferrous and (red or tin):
        return Charge("Keep iron separate from copper and tin.")
    if not units:
        return Charge("Add copper for bronze." if tin else "Add iron or copper to the crucible.")
    if units>6:
        return Charge("The crucible holds at most three bars.")
    if units%2:
        return Charge("Add one more ore portion for a full bar.")
    count = units//2
    # One washed lot replaces a pair of raw iron portions. Each small tin
    # parcel is 1/9 of a copper pair before allowing for unequal assays.
    mass = [sum(g*n for g,n in ore_quality.runs(sim.state,"player",iid,qty))
            for iid,qty in zip(FEED[:5],quantities[:5])]
    base = (mass[0]+2*mass[1]+mass[2]+mass[3])*9
    recovered = base+2*mass[4]
    percent = (200*mass[4]+recovered//2)//max(1,recovered)
    grade = recovered//(9*units+2*tin)
    metal = (1 if coal>=3*count else 0) if ferrous else (3 if tin else 2)
    name = METALS[metal]
    if tin and not 4<=percent<=22:
        return Charge("Adjust the copper and tin balance.",name,count,grade,percent)
    rid = technique(quantities)
    skim = workshop_perks.rank_for(sim.state,rid,"purity")
    saved = min(count,workshop_perks.rank_for(sim.state,rid,"trim"))
    minimum = count*(2 if ferrous else 1)-saved
    if coal<minimum:
        return Charge(f"Add {minimum-coal} more coal to fire.",name,count,grade,percent)
    # Coal efficiency can cover a shortfall without changing the intended alloy.
    credit = min(saved,max(0,count*(4 if metal==1 else 2)-coal))
    values = fire(metal,grade,percent,coal+credit,count,skills.bonus(sim,"smelting"),samples,skim)
    return Charge("",name,count,grade,percent,*values)


def commit(sim,payload):
    """Called only after the station has verified free tongs, access and reach."""
    if not isinstance(payload,tuple) or len(payload)!=len(FEED)+STEPS:
        return None,"Complete the full melt first."
    quantities = payload[:len(FEED)]
    charge = preview(sim,quantities,payload[len(FEED):])
    if not charge.molten:
        return None,charge.reason or "The charge is too cold to pour."
    inv = sim.entities.get(sim.player_id,Inventory)
    costs = {item:n for item,n in zip(FEED,quantities) if n}
    for item,n in costs.items():
        inv.remove(item,n)
    meal_quality.move(sim.state,costs,"player")
    workshop_perks.after_order(sim,sim.registry.recipes[technique(quantities)])
    skills.practice(sim,"smelting",4+charge.count)
    if charge.name=="steel":
        skills.practice(sim,"steelmaking",2+charge.count)
    result = dict(item=INGOTS[METALS.index(charge.name)],material="core:"+charge.name,
                  count=charge.count,quality=charge.quality,purity=charge.purity)
    return result,f"Molten {charge.name} · {charge.purity}% pure. Carry the crucible to the mold."
