"""Keeper sleight checks and witnessed prison searches use the town watch."""
from worldseed.entities.components import Inventory
from . import justice, skills, stolen_goods


def lift_test(sim, keeper):
    """Return the d20 target and exact displayed odds without drawing a roll."""
    awareness = max(keeper.skills.get(key, 0) for key in ('guard','perception','stealth'))
    difficulty = 13 + min(4, awareness // 2) - sim.player_skill('lockpicking') // 3
    modifier = skills.check_modifier(sim, 'stealth')
    needed = max(2, min(20, difficulty - modifier))
    return needed + modifier, 5 * (21 - needed)


def lifted(sim, keeper, district):
    target, _ = lift_test(sim, keeper)
    _, _, success = skills.check(sim, 'stealth', target, 'keeper.key:' + keeper.uid)
    skills.practice(sim, 'stealth', 3 if success else 1)
    if not success:
        if keeper.occupation == 'warden':
            sid = district['town']
            justice._charge(sim, sid, 'attempted theft', 15, keeper.uid)
            justice._challenge(sim, sid, keeper)
        else:
            district['truce'] = 0
            district['parley'] = keeper.uid
    return success


def prison(sim, npc):
    state = sim.state
    player = state.interior_actors.get('player')
    guard = state.interior_actors.get(npc.uid)
    if not player or not guard or guard.space_id != player.space_id:
        return None
    plan = state.interiors.get(player.space_id)
    district = state.frontier.get(npc.settlement_id, {})
    if (plan and plan.function == 'prison' and npc.alive and npc.occupation in justice.WATCH
            and district.get('sites', {}).get('prison', plan.building_id) == plan.building_id
            and npc.settlement_id in state.settlements
            and 'player' not in district.get('captives', {})
            and npc.uid not in district.get('captives', {})
            and state.combat_recovery.get(npc.uid, 0) <= sim.clock.minute):
        return plan


def challenge(sim, npc):
    """Only called for a guard who has actually spotted the player."""
    plan = prison(sim, npc)
    if not plan:
        return False
    sid = npc.settlement_id
    row = sim.state.watch.setdefault(sid, {})
    if row.get('speaker') or max(row.get('chase',0), row.get('reprieve',0)) > sim.clock.minute:
        return False
    if justice.debt(sim, npc):
        justice._challenge(sim, sid, npc)
    else:
        row.update(speaker=npc.uid, inspection=plan.uid, item='', owner='')
        sim._message('“Stop there! Turn out your pockets. I want to see what you’re carrying.”')
    return True


def search(sim, npc, row):
    """A search exposes the actual claim. Restitution uses the normal transfer."""
    state = sim.state
    inv = sim.entities.get(sim.player_id, Inventory)
    claims = (lot for lot in stolen_goods.records(state)
              if lot['settlement'] == npc.settlement_id
              and (inv.count(lot['item_id']) or lot['item_id'] in state.player_equipment.values()))
    lot = min(claims, key=lambda lot: lot['item_id'] != 'core:cell_key', default=None)
    if lot:
        row.update(item=lot['item_id'], owner=lot['owner'])
        item = sim.registry.items.get(lot['item_id'])
        return f'“Where did you get that {item.name.lower() if item else "property"}? Hand it over.”'
    row.update(speaker='', reprieve=sim.clock.minute + 15)
    return 'The guard finds nothing stolen. “Keep away from the cells. Off you go.”'
