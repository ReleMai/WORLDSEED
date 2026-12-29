"""Field specializations priced on the actual harvest preview, including cave faces."""
from worldseed.core.rng import hash_u64

# Each entry specifies the feature or terrain tag, result (or work time),
# and per-rank percent. Extra materials always come from a single paid harvest.
PATCHES = {
    "woodcutting": (
        ("Felling", (
            ("Straight notch", "tree", "time", 1),
            ("Heartwood split", "tree", "wood", 3),
            ("Branch hooks", "tree", "stout_branch", 3),
            ("Kindling sack", "tree", "brush", 5),
            ("Bark spud", "tree", "bark", 4))),
        ("Hardwoods", (
            ("Oak wedges", "oak_tree", "time", 2),
            ("Oaken beams", "oak_tree", "wood", 6),
            ("Tanner's oak", "oak_tree", "bark", 5),
            ("Spring poles", "oak_tree", "stout_branch", 4),
            ("White trunks", "birch_tree", "time", 2))),
        ("Conifers", (
            ("Limb ladder", "conifer", "time", 2),
            ("Pine pitchwood", "conifer", "wood", 5),
            ("Bough sling", "conifer", "pine_bough", 6),
            ("Dry needles", "conifer", "brush", 5),
            ("Peel pine", "conifer", "bark", 4))),
        ("Coppicing", (
            ("Paper birch", "birch_tree", "bark", 6),
            ("Birch rods", "birch_tree", "stout_branch", 4),
            ("Water axe", "willow_tree", "time", 2),
            ("Willow wands", "willow_tree", "stout_branch", 6),
            ("Pollarding", "willow_tree", "wood", 5)))),
    "mining": (
        ("Quarry", (
            ("Gravel sieve", "loose_stone", "stone", 4),
            ("Strike seams", "surface_boulder", "time", 2),
            ("Split blocks", "surface_boulder", "stone", 6),
            ("Wash gravel", "surface_boulder", "clay_lump", 3),
            ("Trace metals", "surface_boulder", "copper_ore", 1))),
        ("Underground", (
            ("Face cutting", "wall", "time", 1),
            ("Waste rock", "wall", "stone", 4),
            ("Strata", "stone_face", "time", 2),
            ("Dressed blocks", "stone_face", "stone", 5),
            ("Clay lens", "stone_face", "clay_lump", 3))),
        ("Ore washing", (
            ("Copper veins", "copper_ore_face", "copper_ore", 5),
            ("Green stain", "copper_ore_face", "time", 2),
            ("Magnetite", "iron_ore_face", "iron_ore", 5),
            ("Iron wedges", "iron_ore_face", "time", 2),
            ("Gangue", "ore_face", "stone", 5))),
        ("Deep workings", (
            ("Coal dust", "coal_face", "coal", 5),
            ("Seam drift", "coal_face", "time", 2),
            ("Black bands", "ore_face", "coal", 2),
            ("Deep iron", "deep_wall", "iron_ore", 2),
            ("Deep galleries", "deep_wall", "time", 1)))),
    "foraging": (
        ("Orchard", (
            ("Lowbush", "blueberry_bush", "blueberries", 6),
            ("Thorn gloves", "raspberry_cane", "raspberries", 6),
            ("Runner trails", "strawberry_patch", "wild_strawberries", 6),
            ("Canes", "bush", "brush", 4),
            ("Fruiting tips", "fruit", "crop", 3))),
        ("Digging", (
            ("Forked roots", "root", "crop", 5),
            ("Earth turned", "soil", "earthworms", 4),
            ("Potter's eye", "clay", "clay_lump", 5),
            ("Bank spade", "clay", "time", 2),
            ("Morel rings", "mushroom", "crop", 5))),
        ("Wetlands", (
            ("Marsh rake", "wetland", "reed_bundle", 4),
            ("Rush sheaves", "reed_bed", "reed_bundle", 6),
            ("Cattail beds", "cattail_bed", "cattail_root", 5),
            ("Tide pools", "marine", "crop", 6),
            ("Floating greens", "aquatic_plant", "crop", 3))),
        ("Trail basket", (
            ("Brush bundles", "branch", "brush", 5),
            ("Walking sticks", "branch", "stout_branch", 6),
            ("Winnow", "grain", "wild_grain", 6),
            ("Leaf harvest", "vegetable", "crop", 3),
            ("Stinging stems", "nettle_patch", "nettles", 6)))),
    "naturalism": (
        ("Materia medica", (
            ("Yarrow heads", "yarrow_patch", "yarrow", 6),
            ("Broadleaf", "plantain_patch", "plantain_leaf", 6),
            ("Bitter greens", "dandelion_patch", "dandelion_greens", 5),
            ("Wild pharmacy", "medical", "crop", 3),
            ("Herb understory", "herb", "dandelion_greens", 3))),
        ("Rare flora", (
            ("Seed saving", "rare_flora", "crop", 5),
            ("Hidden shoots", "uncommon_flora", "crop", 5),
            ("Botanical press", "plant", "crop", 2),
            ("Littoral", "coastal_plant", "crop", 5),
            ("Saline soils", "salt_tolerant", "crop", 5))),
        ("Forest floor", (
            ("Oak symbiosis", "oak_tree", "bolete", 3),
            ("Birch symbiosis", "birch_tree", "morel", 3),
            ("Riverbank roots", "willow_tree", "plantain_leaf", 3),
            ("Pine understory", "conifer", "yarrow", 3),
            ("Worm castings", "mushroom", "earthworms", 4))),
        ("Microhabitats", (
            ("Edible shoots", "reed_bed", "cattail_root", 3),
            ("Soil fauna", "root", "earthworms", 3),
            ("Bird feed", "fiber", "wild_grain", 2),
            ("Leaf litter", "branch", "earthworms", 4),
            ("Wet meadow", "wetland", "duckweed", 3))))
}

def _describe(target, result, pct):
    source = {"wall":"cave faces", "ore_face":"ore veins", "deep_wall":"caves below depth 1",
              "crop":"plants"}.get(target, target.replace("_", " "))
    if result == "time":
        return f"{pct}% less work time per rank on {source}."
    item = "the main yield" if result == "crop" else result.replace("_", " ")
    return f"{pct}% chance per rank to gather one extra unit of {item} from {source}."


def _tables():
    trees = {}
    rules = {}
    for skill, branches in PATCHES.items():
        chapters = []
        for title, entries in branches:
            rows = []
            for name,target,result,pct in entries:
                tag = name.lower().replace(" ","_").replace("'","")
                rows.append((name,_describe(target,result,pct),tag))
                rules.setdefault(target,[]).append((skill,tag,result,pct))
            chapters.append((title,tuple(rows)))
        trees[skill] = tuple(chapters)
    return trees,rules


TREES, _RULES = _tables()


def adjust(system,pos,targets,out,minutes):
    """One stable roll per location and perk. No rerolls when reopening a quote."""
    from .talents import power
    discount = 0
    first = next(iter(out),None)
    if first is None:
        return minutes
    for target in sorted(targets):
        for key,tag,result,pct in _RULES.get(target,()):
            rank = power(system.state,key,tag)
            if not rank:
                continue
            if result == "time":
                discount += pct*rank
                continue
            item = first if result == "crop" else "core:"+result
            if item in system.registry.items and hash_u64(
                    system.seed,"harvest.perk.v1",pos.x,pos.y,pos.z,key,tag) % 100 < pct*rank:
                out[item] = out.get(item,0)+1
    return max(1, minutes * (100 - min(45,discount)) // 100) if minutes and discount else minutes
