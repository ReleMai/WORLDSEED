"""Read the persistent maker or recovery mark without generating one."""
from collections import Counter


def stack_finishes(item, pieces, count, selected):
    """Keep the physical stack intact. Show each distinct working material once."""
    from worldseed.systems.gear_traits import tier_name
    if not selected or (item.category not in ('tool', 'weapon') and item.equip_slot != 'offhand'):
        return {}
    totals = Counter(piece.material for piece in pieces)
    if len(pieces) < count:
        totals[item.material or ''] += count - len(pieces)
    info = {'finish': selected.material}
    if len(totals) > 1:
        # An iron pattern can now hold several metals or a wooden blade.
        name = tier_name(item, 'core:iron').removeprefix('Iron ')
        info['name'] = name
        info['variants'] = [(key, totals[key]) for key in
                            sorted(totals, key=lambda key: (key != selected.material, key))]
    elif count > 1:
        info['name'] = tier_name(item, selected.material)
    return info


def traits_line(artifact):
    mark = artifact.components.get('gear')
    if not mark:
        return ''
    source = {'craft': 'Crafted', 'body': 'Recovered', 'chest': 'Chest loot'}[mark['origin']]
    bonuses = [f"+{amount}% {stat.removesuffix('_percent')}"
               for stat, amount in mark['traits'].items()]
    return ' · '.join([mark['rarity'], source, *bonuses])


def fitting_text(sim, item, artifact):
    if not artifact or 'gear' not in artifact.components:
        return ''
    effects = sim.artifacts.describe_effects(artifact)
    parts = [artifact.components['gear']['rarity'], f'Q{artifact.quality}']
    if item.weapon_damage:
        parts.append(f"Damage {max(1, item.weapon_damage * effects['damage_percent'] // 100)}")
    if item.armor:
        parts.append(f"Armor ×{effects['armor_percent']/100:.2f}")
    if item.category == 'tool':
        parts.append(f"Tool ×{effects['tool_percent']/100:.2f}")
    parts.append(f'{artifact.condition}% intact')
    return ' · '.join(parts)
