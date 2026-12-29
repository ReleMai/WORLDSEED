"""Tracking, fishing and game processing share the live animal and catch records."""
from .field_traits import branch, faster

TREES = {}
TREES["fishing"] = (
    branch("Rod and line",
           ("line","Braided leader","Increase line capacity by 400 g per rank."),
           ("strain","Play the line","Reduce fighting strain by 3 per rank."),
           ("break","Slip clutch","Subtract 3 points per rank from line break risk."),
           ("bare","Fly casting","Remove one point of bare hook penalty per rank."),
           ("cast","Long cast","Add one point per rank to rod catches in deep water.")),
    branch("Net casting",
           ("shoal","School reader","Add 2 points per rank to double catches from schools."),
           ("haul","Circle the shoal","Add 2 points per rank to triple catches in large schools."),
           ("mesh","Knotless mesh","Add 1 quality per rank to netted fish."),
           ("rope","Weighted corners","Raise net weight limit by 300 g per rank."),
           faster("net_time","Net reel","net fishing")),
    branch("Shallow water",
           ("hands","Cupped palms","Add 2 points per rank to hand catch chance."),
           ("grip","Gill hold","Raise hand weight limit by 150 g per rank."),
           ("spear","Read refraction","Add one point per rank to spear catches."),
           ("barb","Clean barb","Recover one quality per rank on speared fish."),
           ("shaft","Long shaft","Raise spear weight limit by 500 g per rank.")),
    branch("Watercraft",
           ("bait","Bait saver","4% chance per rank to keep consumable bait."),
           ("lure","Flash lure","Add one point per rank to catches using reusable lures."),
           ("rare","Rare rises","Ignore one point of species rarity penalty per rank."),
           ("trophy","Trophy angler","Add 2% of species weight range per rank to the size roll."),
           ("rest","Rest the pool","4% chance per rank to reduce pressure caused by a catch by half.")))
TREES["hunting"] = (
    branch("Soft approach",
           ("splash","Silent shallows","Reduce movement noise in water by one per rank."),
           ("scree","Stone steps","Lose one point of movement noise per rank on rock or gravel."),
           ("moss","Soft soles","Lose one point of noise per rank in forest, grass, moss or mud."),
           ("wrap","Wrapped buckles","Mute one point of equipment noise per rank."),
           ("stalk","Slow approach","Reduce stalking movement noise by one percent per rank.")),
    branch("Ambush",
           ("blind","Brush blind","Add one concealment per rank behind natural cover."),
           ("weather","Rain veil","Add one concealment per rank in masking weather."),
           ("still","Still air","Reduce scent by one point per rank in still air."),
           ("wind","Wind reader","Reduce downwind scent by 2 per rank."),
           ("rear","Blind side","Reduce animals' sight score by one per rank from behind.")),
    branch("Quarry",
           ("rest","Sleeping quarry","Reduce perception of resting animals by one per rank."),
           ("feed","Feeding ground","Reduce perception of foraging animals by one per rank."),
           ("drink","Water hole","Reduce perception of drinking animals by one per rank."),
           ("herd","Break the alarm","Reduce hearing of herd prey by one point per rank."),
           ("tracks","Den trails","Detect visible dens one cell farther at ranks 1, 5 and 9.")),
    branch("Patient shot",
           ("head","Eye line","Gain 2 more aim per rank on head shots."),
           ("legs","Anchor low","Gain 2 more aim per rank when aiming at legs."),
           ("center","Silhouette","Gain one more aim per rank on center mass."),
           ("vitals","Heart line","Gain 2 more aim per rank on vitals."),
           ("lead","Lead the target","Cancel 2 points of movement penalty per rank while aiming.")))
TREES["field_dressing"] = (
    branch("Field kit",
           ("carry","Shoulder yoke","Carry a whole carcass up to 5 kg heavier per rank."),
           ("pull","Arrow forceps","Reduce extraction time by 5% per rank."),
           ("camp","Camp dressing","Add one skinning yield point per rank away from worktables."),
           ("fresh","Warm hide","Add 2 skinning yield points per rank in the first two hours."),
           faster("skin","Slip the hide","skinning")),
    branch("Pelts",
           ("pelt","Fur comb","Save a ruined pelt with 5 extra points of chance per rank."),
           ("pluck","Pin feathers","Hand pluck mallards without a skinning tool at one quality per rank."),
           ("hide","Hide stretcher","Add 2 recovery points per rank for fresh hide."),
           ("torn","Patchwork","7% chance per rank to save a ruined hide before skinning."),
           ("bone","Edge scraping","Use cutting tools as skinners at up to one quality per rank.")),
    branch("Anatomy",
           ("parts","Dissection","Add one point of anatomical part recovery chance per rank."),
           ("rare","Specimen jars","Add 2 chance per rank for parts below 50% base rarity."),
           ("organ","Vessel tracing","Add one chance per rank for named organs."),
           ("table","Operating board","Add 2 chance per rank for anatomy at a worktable."),
           faster("inspect","Anatomist","anatomy inspection")),
    branch("Triage",
           ("bruise","Trauma margins","Ignore 3 points of organ damage per rank while extracting."),
           ("fine","Fine tweezers","Add 2 yield points per rank on parts below 500 g."),
           ("mass","Dissection saw","Add 2 yield points per rank on parts above 1 kg."),
           ("deep","Preserve tissue","Add one yield point per rank on damaged specimens."),
           ("bleed","Delicate lift","Raise severe damage threshold by one per rank.")))
TREES["butchery"] = (
    branch("Field carving",
           ("field","Carving stone","Make joint cuts away from a bench with one table bonus per rank."),
           ("order","Seam opening","7% chance per rank to keep the hide intact when butchering first."),
           ("age","Trim edges","Recover 2 lost meat quality per rank on aging, usable carcasses."),
           ("knife","Carving stroke","Add 2 meat quality per rank using a butchering edge."),
           faster("portion","Cut list","butchering")),
    branch("Prime cuts",
           ("haunch","Leg joint","Lower haunch quality threshold by 2 per rank."),
           ("rib","Rib saw","Lower the rib threshold by 2 per rank."),
           ("loin","Silver skin","Lower loin strip threshold by 2 per rank."),
           ("large","Side of venison","Gain 2 meat quality per rank on game over 30 kg."),
           ("small","Small game","Gain 2 meat quality per rank on game up to 10 kg.")),
    branch("Whole animal",
           ("offal","Giblet tray","Gain 3 yield points per rank recovering offal."),
           ("fat","Save trimmings","Gain 3 yield points per rank recovering animal fat."),
           ("meat","Boneless cuts","Gain 2 yield points per rank recovering raw game."),
           ("clean","Clean apron","Gain one meat quality per rank on skinned game."),
           ("board","Butcher block","Gain one meat quality per rank when working at a bench.")),
    branch("Bone work",
           ("split","Split the shank","Debone for marrow in the field on game of at least 20 kg minus 1 kg per rank."),
           ("light","Fine bone saw","Lower the table marrow threshold by half a kilogram per rank."),
           ("marrow","Long bones","5% chance per rank to turn a second bone into marrow bone."),
           ("rack","Bone rack","Cut table deboning time by 2% per rank."),
           faster("frame","Clean frame","deboning")))


def extraction(rank,part,table,rarity):
    return (rank("parts")+2*rank("rare")*int(0 < rarity < 50)
            +rank("organ")*bool(part.get("organ"))+2*rank("table")*bool(table))


def skin_bonus(rank,skin,age,table):
    return (2*rank("hide")*int(skin=="core:fresh_hide")+2*rank("fresh")*int(age<=120)
            +rank("camp")*int(not table))


def cut_quality(rank,species,body,tool,quality,table):
    bonus=2*rank("large") if species.mass_kg>30 else 2*rank("small") if species.mass_kg<=10 else 0
    return (bonus+rank("clean")*int(body.skinned)+rank("board")*bool(table)
            +2*rank("knife")*bool(tool)+min(max(0,body.quality-quality),2*rank("age")))


def cut_yield(rank,item):
    if item=="core:offal":
        return 3*rank("offal")
    if item=="core:animal_fat":
        return 3*rank("fat")
    return 2*rank("meat") if item=="core:raw_game_meat" else 0
