"""Perks specific to movement, concealment and player recovery."""
from .field_traits import branch, faster, ranks

TREES = {}
TREES["stealth"] = (
    branch("Muffled kit",
           ("hush","Heel to toe","Add 1% noise reduction per rank while sneaking."),
           ("metal","Oiled links","Recover one concealment per metal piece per rank."),
           ("shield","Rim wrap","Gain one concealment per rank with a shield."),
           ("cloth","Padded seams","One concealment per rank per leather or fiber garment."),
           ("hood","Deep cowl","Add one concealment per rank with a stealth hood.")),
    branch("Hide in sight",
           ("cover","Break outline","Cut sight range 2% per rank in partial cover."),
           ("shadow","Black velvet","Cut sight range 2% per rank in low light."),
           ("glare","Against the sun","Cut sight range 1% per rank in bright light."),
           ("bare","Unarmored","Cut sight range 1% per rank without body armor."),
           ("wounded","Stifle pain","Cut sight range 1% per rank while wounded.")),
    branch("Locksmith",
           ("storage","Chest probe","Chest targets gain 2 units each side per rank."),
           ("door","Door rake","Door targets gain 2 units each side per rank."),
           ("breakage","Flex the pick","Reduce door pick breakage 1 point per rank."),
           faster("pins","Count the pins","lockpicking"),
           ("vault","Master wards","Level 30+ locks gain 2 units each side per rank.")),
    branch("Sleight of hand",
           ("slip","Palm a trinket","Cut stall fumbles one point per rank."),
           ("bulk","Bundle lift","Ignore one point of market bulk per rank."),
           ("crowd","Pass in a crowd","Cancel one point of extra witness risk per rank."),
           ("guard","Watch rotation","Reduce guard pressure one point per rank."),
           ("heat","False trail","Ignore one point of market heat risk per rank.")))

TREES["athletics"] = (
    branch("Footwork",
           ("walk","Long stride","Gain 1% walking speed per rank."),
           ("sprint","Quick dash","Gain 1% sprint speed per rank."),
           ("stalk","Low stride","Gain 1% stalking speed per rank."),
           ("diagonal","Sidestep","Gain 1% diagonal speed per rank."),
           ("straight","Line runner","Gain 1% speed along either axis per rank.")),
    branch("Trail running",
           ("snow","Snow shoe","Gain 2% speed per rank on slowing snow."),
           ("depths","Cave runner","Gain 1% underground speed per rank."),
           ("hands","Free arms","Gain 1% speed per rank with an empty main hand."),
           ("hurt","Grit your teeth","Gain 1% speed per rank while hurt."),
           ("carry","Porter stride","Gain 2% speed per rank carrying a carcass.")),
    branch("Packing",
           ("load","Shoulder harness","Add 500 g to pack capacity per rank."),
           ("space","Roll tight","Add one liter of pack space per rank."),
           ("frame","Game frame","Carry 1 kg more per rank with a carcass."),
           ("strap","Harness fit","Add 400 g capacity per rank wearing body gear."),
           ("sling","Balanced sling","Add 500 ml capacity per rank with both hands free.")),
    branch("Vaulting",
           ("pit","Catch the ledge","Take 3% less spike pit damage per rank."),
           ("darts","Serpentine","Take 3% less dart volley damage per rank."),
           ("stone","Tuck and roll","Take 3% less falling stone damage per rank."),
           ("wire","High step","Take 3% less razor wire damage per rank."),
           ("brace","Trap reflex","Reduce trap pain 3% per rank.")))


def stride(state, tile, snow, sprint, dx, dy):
    rank=ranks(state,"athletics")
    mode="stalk" if state.player_hunting_stance=="stalk" else "sprint" if sprint else "walk"
    bonus=rank(mode)+rank("diagonal" if dx and dy else "straight")
    if state.player_wounds: bonus+=rank("hurt")
    if state.carried_carcass: bonus+=2*rank("carry")
    if snow: bonus+=2*rank("snow")
    if tile.z<0: bonus+=rank("depths")
    if not (state.player_readied_weapon or state.player_equipment.get("hand")): bonus+=rank("hands")
    return 1+min(35,bonus)/100


TREES["swimming"] = (
    branch("River craft",
           ("still","Glide","Save 2% stroke cost per rank in still water."),
           ("up","Ferry angle","Save 2% per rank against the current."),
           ("down","Ride the stream","Save 2% per rank with the current."),
           ("across","Side stroke","Save 2% per rank across the current."),
           ("rapids","Read whitewater","Save 3% per rank in rapids.")),
    branch("Buoyancy",
           ("mass","Float bags","Disregard 1 kg per rank in stroke load."),
           ("light","Race trim","Save 1% stroke cost per rank below 5 kg."),
           ("heavy","Tow line","Save 1% stroke cost per rank above 15 kg."),
           ("bare","Shed weight","Save 1% per rank without body armor."),
           ("injured","Rescue stroke","Save 2% per rank while wounded.")),
    branch("Open water",
           ("fresh","Lake swimmer","Save 1% per rank in fresh water."),
           ("salt","Sea lungs","Save 2% per rank in salt water."),
           ("brackish","Estuary drift","Save 2% per rank in brackish water."),
           ("flood","Flood rescue","Save 2% per rank in floodwater."),
           ("wade","Shore footing","4% chance per rank to save a stamina wading.")),
    branch("Endurance swim",
           ("entry","Deep plunge","Lower the 20 stamina entry floor by one per rank."),
           ("diagonal","Scissor kick","Save 1% per rank on diagonal strokes."),
           ("straight","Front crawl","Save 1% per rank on straight strokes."),
           ("loads","Dry sack","4% chance per rank to save one overload stamina at sea or inland swimming."),
           ("recover","Keep afloat","Take 3% less exhaustion damage per rank, minimum one.")))


def stroke_savings(state, terrain, mass, flow, dx, dy, water):
    rank=ranks(state,"swimming")
    total=2*rank(flow)+rank("diagonal" if dx and dy else "straight")
    if "rapids" in terrain.tags: total+=3*rank("rapids")
    if mass<5000: total+=rank("light")
    if mass>15000: total+=rank("heavy")
    if not state.player_equipment.get("body"): total+=rank("bare")
    if state.player_wounds: total+=2*rank("injured")
    if water.salinity in {"fresh","salt","brackish"}:
        total+=rank(water.salinity)*(1 if water.salinity=="fresh" else 2)
    if water.depth=="floodwater": total+=2*rank("flood")
    return min(55,total)


def save_stamina(sim, pos, tag):
    from worldseed.core.rng import hash_u64
    rank=ranks(sim.state,"swimming")(tag)
    return int(rank>0 and hash_u64(sim.seed,"swim.perk.v1",sim.clock.minute,pos.x,pos.y,pos.z,tag)%100<4*rank)


TREES["survival"] = (
    branch("Water seeker",
           ("well","Deep draught","Gain one more hydration per rank at wells."),
           ("ration","Sip slowly","Gain one more hydration per rank drinking packed water."),
           faster("bucket","Windlass","well collection"),
           faster("boil","Banked coals","boiling water"),
           ("filter","Clear sediment","Lower untreated water exposure risk 5% per rank.")),
    branch("Hard weather",
           ("rain","Shingle cloak","Gain 3% less wetness per rank in rain."),
           ("sun","Sun dry","Dry 3% faster per rank in warmth outdoors."),
           ("wind","Air the folds","Dry 3% faster per rank in a breeze."),
           ("shelter","Hang clothes","Dry 3% faster per rank under shelter."),
           ("fire","Turn by the fire","Dry 3% faster per rank near heat.")),
    branch("Rationing",
           ("meal","Stretch a serving","One extra satiety per rank from prepared meals."),
           ("soup","Save the broth","One extra hydration per rank from moist meals."),
           ("fiber","Chew the greens","One extra satiety per rank from fibrous food."),
           ("raw","Clean the catch","Reduce raw fish exposure risk 5% per rank."),
           ("meat","Inspect meat","Reduce raw meat exposure risk 5% per rank.")),
    branch("Outlook",
           ("cave","Echo sense","One more cell of cave sight per four ranks, starting now."),
           ("dark","Night eyes","One more cell in darkness per five ranks, starting now."),
           ("dusk","Twilight watch","One more cell in dim light per five ranks, starting now."),
           ("fog","Mist reader","One more cell in heavy fog per five ranks, starting now."),
           ("clear","Lookout","One more cell in bright weather per five ranks, starting now.")))


def vision(rank, tag, interval=5):
    return (rank(tag)+interval-1)//interval


def drying(state, amount, sun, breeze, covered, warmth):
    rank=ranks(state,"survival")
    bonus=sum(rank(tag) for tag,active in (("sun",sun), ("wind",breeze),
                                                ("shelter",covered), ("fire",warmth)) if active)
    return amount + (amount*3*bonus+99)//100


TREES["medicine"] = (
    branch("Dressings",
           ("wrap","Pressure wrap","Bandages treat one extra severity per rank."),
           ("disinfect","Boil linen","Bandages clear two infection per rank."),
           ("internal","Compression","Bandages reduce organ injury by one per rank."),
           ("clean","Rinse deeply","Washing removes two more infection per rank."),
           ("stitch","Close the cut","Washing heals one severity per rank on cuts.")),
    branch("Bone setter",
           ("splint","Align the bone","Splints treat one extra severity per rank."),
           ("brace","Rest the joint","Splinted fractures mend two hours sooner per rank."),
           ("bone","Traction","Mend fractures 3% faster per rank."),
           ("knit","Natural setting","Unbraced breaks set four hours sooner per rank."),
           ("scar","Rehabilitation","Lose one point less function per rank to unbraced fractures.")),
    branch("Aftercare",
           ("rest","Bed rest","Mend 2% faster per rank during recovery."),
           ("fresh","Change gauze","Mend bandaged wounds 2% faster per rank."),
           ("soap","Sterile care","Mend washed wounds 2% faster per rank."),
           ("sepsis","Drain infection","Start severe infection damage one point later per rank."),
           ("barrier","Keep dirt out","Raise dirty wound infection threshold one per rank.")),
    branch("Physic",
           ("dose","Measure tonic","Immediate tonic care gains one point per rank."),
           ("treated","Steady dosage","Reduce treated illness severity one more per rank."),
           ("stress","Bolster immunity","Offset one illness stress per rank."),
           ("onset","Early diagnosis","Reduce first symptom severity one per rank."),
           ("fever","Manage fever","Raise systemic illness damage threshold one per rank.")))
