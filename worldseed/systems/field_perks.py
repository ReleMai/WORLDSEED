"""Player-owned field abilities. The talent catalog imports the data before play."""
from . import harvest_perks, wild_perks, body_perks
from .field_traits import branch, faster, ranks, reduce_time


TREES = {**harvest_perks.TREES, **wild_perks.TREES, **body_perks.TREES}
TREES["construction"] = (
    branch("Housewright",
           faster("plans","Measured plans","homestead stage"),
           faster("fit","Room fitter","home furnishing"),
           ("floor","Draft seal","Player floors add one shelter per rank before distance falloff."),
           ("wall","Plumb line","Player walls add one roof support per rank before distance falloff."),
           ("roof","Rafter crew","Properly supported player roofs recover one more condition per hour per rank.")),
    branch("Site engineering",
           faster("bridge","Span tables","bridge construction"),
           ("support","Shoring","Player support beams add two roof support per rank before distance falloff."),
           faster("door","Door templates","door hanging"),
           ("patch","Mortise repairs","Restore 2 more condition per rank on public crossings."),
           faster("repairs","Traveling crew","crossing repair")),
    branch("Workshop installation",
           ("station","Level benches","Player stations gain one work bonus per rank before distance falloff."),
           ("fire","Hearth bed","Active player fires provide one extra warmth per rank before distance falloff."),
           ("shelter","Canvas rigging","Player shelters add two shelter per rank before distance falloff."),
           faster("container","Chest frames","storage construction"),
           ("furniture","Upholstery","Player furniture gives two extra comfort per rank before distance falloff.")),
    branch("Storage and reuse",
           ("mass","Iron bands","New player containers carry 4% more weight per rank."),
           ("volume","False bottom","New player containers fit 4% more volume per rank."),
           ("tiles","Lift tiles","Recover 3% more of invested materials per rank when stripping roofs."),
           ("salvage","Crowbar","Recover 2% more of invested materials per rank from fixed structures."),
           ("frame","Save timbers","Recover 2% more wood per rank from fixed structures.")))
TREES["farming"] = (
    branch("Soil building",
           ("n","Green manure","Tilling adds 2 nitrogen per rank."),
           ("p","Break clods","Tilling adds 2 phosphorus per rank."),
           ("k","Mineral layer","Tilling adds 2 potassium per rank."),
           ("humus","Leaf mulch","Tilling adds 3 organic matter per rank."),
           faster("till","Furrow guide","tilling")),
    branch("Seed nursery",
           ("starter","Primed seed","Sown crops start with one hour of growth per rank."),
           ("disease","Clean seed","Reduce seedling disease by 2 per rank."),
           ("bed","Damp mulch","Start new plots with one more moisture per rank."),
           ("rotate","Rested beds","Crop rotation reduces disease pressure by 3 per rank."),
           faster("plant","Seed drill","planting")),
    branch("Tending",
           ("water","Water channels","Irrigation adds 2 more moisture per rank up to 85."),
           ("care","Root wash","Irrigation reduces crop disease by one per rank."),
           ("health","Drought relief","Irrigation restores 2 crop health per rank."),
           ("soil","Bone ash","Bone meal reduces soil disease pressure by 3 more per rank."),
           ("mineral","Balanced feed","Bone meal adds 1 more of each nutrient per rank.")),
    branch("Harvest",
           ("seed","Seed stock","5% chance per rank to save another seed."),
           ("grain","Threshing cloth","5% chance per rank of extra wheat, barley or corn."),
           ("roots","Root fork","5% chance per rank of an extra root or bulb."),
           ("vine","Vine care","5% chance per rank of extra beans, pumpkin, flax or cabbage."),
           faster("harvest","Gathering apron","harvest")))
TREES["salvaging"] = (
    branch("Bench craft",
           ("survey","Test fit","Add 2 recovery quality per rank to any salvage."),
           ("undo","Gentle release","Add 2 quality per rank when prying, sorting or carving."),
           ("tool","Tool roll","Add one tool bonus per rank up to 12."),
           faster("links","Brace links","prying, sorting or carving"),
           ("fasten","Catch screws","Add 2 common recovery points per rank on prying, sorting or carving.")),
    branch("Fracture",
           ("fault","Fault stops","Add 2 quality per rank when crushing brittle goods."),
           faster("tap","Small chisel","crushing"),
           ("strike","Anvil pad","Add 2 common recovery points per rank when crushing."),
           ("wedge","Feather wedge","Add 1% rare recovery per rank when crushing."),
           ("shock","Shock absorber","Add 3 quality per rank to difficulty 3+ crushing work.")),
    branch("Fabric recovery",
           ("layers","Separate layers","Add 2 quality per rank when cleaning or stripping."),
           faster("unpick","Stitch lifter","cleaning and stripping"),
           ("wash","Cold rinse","Add 2 common recovery points per rank when cleaning or stripping."),
           ("dry","Slow drying","Add 1% rare recovery per rank when cleaning or stripping."),
           ("fray","Loose tension","Add 2 extra quality per rank to stripping work.")),
    branch("Scrap dealer",
           ("sort","Sorted trays","Gain 2 points of common recovery per rank."),
           faster("quick","Wrecking bar","salvage"),
           ("rare","Parts magnet","Add 1% per rank to rare recovery."),
           ("priority","Fine sieve","Add 2% per rank to the first listed rare part chance."),
           ("value","Padded bench","Gain 1 quality per rank on finds with rare components.")))


def build_time(state,minutes,tags):
    rank = ranks(state,"construction")
    return reduce_time(minutes,sum(rank(t) for t in set(tags) & BUILD_TAGS))


BUILD_TAGS = {"plans","fit","bridge","door","repairs","container"}


def recovery(state,definition,iid,quantity,pos,roof=False):
    from worldseed.core.rng import hash_u64
    rank = ranks(state,"construction")
    chance = 3*rank("tiles") if roof else 2*rank("salvage") + 2*rank("frame")*int(iid=="core:wood")
    if not chance:
        return quantity//2
    added, fraction = divmod(quantity*chance,100)
    roll = hash_u64(b"construction", "field.recovery.v1",pos.x,pos.y,pos.z,definition.id,iid)%100
    return min(quantity,quantity//2+added+int(roll<fraction))


def enrich(state,soil):
    rank = ranks(state,"farming")
    soil.nitrogen=min(100,soil.nitrogen+2*rank("n"))
    soil.phosphorus=min(100,soil.phosphorus+2*rank("p"))
    soil.potassium=min(100,soil.potassium+2*rank("k"))
    soil.organic=min(100,soil.organic+3*rank("humus"))


def sow_bonus(state,crop,plot,soil):
    rank = ranks(state,"farming")
    plot.growth = min(crop.growth_hours*4-1,plot.growth+rank("starter")*4)
    plot.moisture = min(100,plot.moisture+rank("bed"))
    plot.disease = max(0,plot.disease-2*rank("disease"))
    if soil.last_crop_id and crop.id != soil.last_crop_id:
        soil.disease_pressure = max(0,soil.disease_pressure-3*rank("rotate"))


def crop_bonus(state,crop,roll,amount,seeds):
    rank = ranks(state,"farming")
    name = crop.id.split(":")[-1]
    family = "grain" if name in ("wheat","corn","barley") else "roots" if name in ("turnip","carrot","onion") else "vine"
    return amount+int(roll//100 % 100 < 5*rank(family)), seeds+int(roll//10000 % 100 < 5*rank("seed"))
