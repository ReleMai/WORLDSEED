"""Roll once on creation or discovery. Reading an item never rolls its traits."""
from worldseed.core.rng import PCG32, derive_seed

ORIGINS = ('craft', 'chest', 'body')
STATS = ('damage_percent', 'armor_percent', 'durability_percent', 'value_percent', 'tool_percent')
RARITIES = ('Common', 'Uncommon', 'Rare', 'Masterwork')
CRAFT_NOTICE = 'Unique craft · '


def craft_notice(piece):
    """A title is earned when rolled, never from an inspection or transfer."""
    mark = piece.components.get('gear', {})
    if mark.get('origin') != 'craft' or not mark.get('named', mark.get('rarity') in RARITIES[2:]):
        return ''
    return f"{CRAFT_NOTICE}{piece.name} · {mark['rarity']} · Q{piece.quality}"


METALS = {'core:crude_metal': 'Crude Metal', 'core:copper': 'Copper',
          'core:bronze': 'Bronze', 'core:iron': 'Iron', 'core:steel': 'Steel'}
# Several wood-hafted tools have the shaft as their catalog material. It is
# the working head, not the heaviest input, that determines the tier.
HEADS = frozenset("""
    felling_axe stone_axe carpenter_brace timber_hook geologists_hammer hardened_ore_auger
    heavy_quarry_pick iron_splitting_wedges harvest_sickle winnowing_sickle soil_turning_fork
    root_lifting_spade barbed_hunting_spear barbed_fishing_trident butcher_cleaver loggers_mattock
    wood_boring_auger crafted_sword crafted_pick crafted_helmet stone_knife crude_knife
    stone_hammer stone_pick crude_hoe long_handled_field_hoe splitting_maul quarry_sledge
    mason_hand_hammer fishing_spear folding_pole_spear tensioned_timber_saw wood_plane
    bone_hand_shears bone_awl leatherworker_awl wooden_spear basalt_head_mace plated_mining_gauntlets
""".split())
WOODEN = {'core:iron_sword', 'core:crafted_sword', 'core:steel_sword'}
FAMILIES = {'core:crafted_sword': 'Sword', 'core:crafted_pick': 'Pickaxe',
            'core:iron_helmet': 'Open Helmet', 'core:steel_helmet': 'Closed Helmet',
            'core:crafted_helmet': 'Helmet', 'core:stone_axe': 'Felling Axe',
            'core:crude_knife': 'Knife', 'core:crude_lockpick': 'Lockpick'}


def is_gear(item):
    return getattr(item, 'category', '') in ('weapon', 'tool', 'armor')


def supports_metal(item):
    return is_gear(item) and (item.material in METALS or item.id.removeprefix('core:') in HEADS)


def tier_name(item, material):
    if material == 'core:wood' and item.id in WOODEN:
        return 'Wooden Sword'
    if material not in METALS or not supports_metal(item):
        return item.name
    base = FAMILIES.get(item.id, item.name)
    for prefix in (*METALS.values(), 'Stone', 'Wooden', 'Bone', 'Crude', 'Tempered'):
        if base.startswith(prefix+' '):
            base = base[len(prefix)+1:]
            break
    return f'{METALS[material]} {base}'


def tier_effects(item, material):
    # Percentage points relative to the same pattern in iron. Quality is
    # independent so a fine earlier metal can still beat poor steel.
    delta = 0
    if supports_metal(item):
        delta = {'core:crude_metal': -20, 'core:copper': -10, 'core:bronze': -3,
                 'core:iron': 0, 'core:steel': 15}.get(material, 0)
    if material == 'core:wood' and item.id in WOODEN:
        delta = -45
    return dict(zip(STATS, (delta if item.weapon_damage else 0, delta if item.armor else 0,
                            delta, delta, delta if item.category == 'tool' else 0)))


def adjusted_stats(damage, armor, durability, value, tool, damage_bonus, armor_bonus,
                   durability_bonus, value_bonus, tool_bonus):
    """Scalar reference for ws_gear_v1. Use integer percentages through resolution."""
    life = max(10, durability + durability_bonus)
    return (max(10, damage + damage_bonus), max(10, armor + armor_bonus), life,
            max(10, value + value_bonus), max(10, tool + tool_bonus),
            (10000 + life // 2) // life)


def apply_effects(effects, bonuses):
    values = adjusted_stats(*(effects.get(k, 100) for k in STATS),
                            *(bonuses.get(k, 0) for k in STATS))
    effects.update(zip((*STATS, 'wear_rate_percent'), values))


def roll_gear(artifact, item, seed, origin, origin_key):
    if origin not in ORIGINS or not is_gear(item) or 'gear' in artifact.components:
        return
    key = origin_key or artifact.uid
    quality = artifact.quality
    material = artifact.material
    rng = PCG32(derive_seed(seed, 'gear.traits.v1', origin, key, item.id, material, quality))
    bonuses = tier_effects(item, material)
    score = quality + rng.randbelow(40) + (5 if material == 'core:steel' else 0)
    rank = 3 if score >= 118 else 2 if score >= 99 else 1 if score >= 80 else 0
    rarity = RARITIES[rank]
    pool = [('durability_percent', 'Stalwart', 'Endurance'),
            ('value_percent', 'Ornate', 'Distinction')]
    if item.weapon_damage:
        pool.append(('damage_percent', 'Heavy' if item.damage_type == 'blunt' else 'Keen', 'Force'))
    if item.armor:
        pool.append(('armor_percent', 'Reinforced', 'Warding'))
    if item.category == 'tool' and (item.tool_qualities or item.tool_power):
        pool.append(('tool_percent', 'Precise', 'Industry'))
    traits = {}
    labels = []
    for _ in range(min(rank, len(pool))):
        stat, prefix, suffix = pool.pop(rng.randbelow(len(pool)))
        amount = 2 * rank + quality // 15 + 1 + rng.randbelow(4)
        if stat == 'tool_percent':
            amount += 15
        traits[stat] = amount
        bonuses[stat] += amount
        labels.append((prefix, suffix))
    base = tier_name(item, material)
    # A single stat stays on the inspection card. Only exceptional pieces
    # earn a prefix and suffix, both describing actual rolled attributes.
    artifact.name = f'{labels[0][0]} {base} of {labels[1][1]}' if rank >= 2 else base
    artifact.components['gear'] = dict(version=1, origin=origin, rarity=rarity,
                                       traits=traits, bonuses=bonuses, base=base)


def valid_record(record):
    """Reject malformed saved rolls instead of silently rerolling a possession."""
    if (not isinstance(record, dict) or type(record.get('version')) is not int
            or record['version'] != 1 or record.get('origin') not in ORIGINS
            or record.get('rarity') not in RARITIES
            or type(record.get('named', False)) is not bool
            or not isinstance(record.get('base'), str) or not record['base'].strip()):
        return False
    traits, bonuses = record.get('traits'), record.get('bonuses')
    if not isinstance(traits, dict) or not isinstance(bonuses, dict):
        return False
    rank = RARITIES.index(record['rarity'])
    return (min(rank, 2) <= len(traits) <= rank and set(bonuses) == set(STATS)
            and all(k in STATS and type(v) is int and 1 <= v <= 32 for k,v in traits.items())
            and all(type(v) is int and v - traits.get(k, 0) in (-45, -20, -10, -3, 0, 15)
                    for k,v in bonuses.items()))
