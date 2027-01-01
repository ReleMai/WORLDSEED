"""Read the persistent maker or recovery mark without generating one."""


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
