"""Read a committed action or visible worker into a short, detached performance."""
from __future__ import annotations

from dataclasses import dataclass, replace
from worldseed.systems.gear_appearance import material_for

from .actor_poses import Pose, heading
from .human_actions import CYCLES as HUMAN_CYCLES, npc_action, player_action, reaction
from . import trade_motion


# Work families share a rig, with different implements, contact heights and timing.
# The value is the length of one gesture in presentation seconds.
CYCLES = {
    'chop': .96, 'mine': 1.10, 'build': .80, 'craft': .68, 'handcraft': .94, 'salvage': .86,
    'fish': 1.80, 'spear': 1.10, 'net': 1.52, 'handfish': 1.28, 'swim': 1.10,
    'gather': 1.24, 'till': 1.12, 'plant': 1.42, 'water': 1.36,
    'cook': 1.10, 'cut': .82, 'read': 2.2, 'eat': 1.6, 'drink': 1.68,
    'carry': 1.42, 'cast': 1.5, 'search': 1.2, 'work': 1.24, 'wait': 2.4,
    'rest': 2.0, 'treat': 1.32, 'talk': 1.56,
    'training_swing': 1.12, 'mayor_write': 2.16, 'mayor_count': 1.80,
    **trade_motion.CYCLES, **HUMAN_CYCLES,
}

_PLAYER = {
    'ExcavateShaft': 'mine', 'Build': 'build', 'AdvanceBlueprint': 'build',
    'RepairCrossing': 'build', 'FurnishHome':'build', 'Craft': 'craft', 'ComponentCraft': 'craft',
    'ExperimentRecipe': 'craft', 'DiscoveryPot': 'craft', 'DuplicateKey': 'craft',
    'StartSalvage': 'salvage', 'StartSalvageGame': 'salvage', 'QuickSalvage': 'salvage', 'Salvage':'salvage',
    'SalvageAction': 'salvage', 'Dismantle': 'salvage', 'DestroyContainer': 'salvage',
    'ProcessCarcass': 'cut', 'StartProcessing': 'cut', 'CookMeal': 'cook',
    'SearchAnimalHome': 'search', 'LockpickDoor': 'search', 'LockpickContainer': 'search',
    'ForceDoor': 'build', 'ReadBook': 'read', 'ResearchSalvageDossier': 'read',
    'Lesson': 'read', 'Ritual': 'cast', 'ExperimentMagic': 'cast', 'CastMagic': 'cast',
    'Eat': 'eat', 'EatMeal': 'eat_meal', 'Drink': 'drink', 'CollectWater': 'water',
    'Till': 'till', 'Irrigate': 'water', 'Plant': 'plant', 'Fertilize': 'plant',
    'DigChannel': 'till', 'FillChannel': 'till', 'Weed': 'gather', 'TrapVermin': 'kneel',
    'Harvest': 'gather', 'Pickup': 'gather', 'Drop': 'carry', 'MoveContainer': 'carry',
    'DepositBlueprint': 'carry', 'Buy': 'trade', 'Sell': 'trade', 'Barter': 'trade',
    'CaravanTrade': 'trade', 'HarborTrade': 'trade', 'SurveyMine': 'survey',
    'MinePump': 'pump', 'BailShaft': 'water', 'ExamineSign': 'read',
    'Rest': 'rest', 'UseInteriorFurniture': 'rest', 'Wait': 'wait',
    'TreatWound': 'treat', 'TreatDisease': 'treat', 'Equip': 'work', 'Unequip': 'work',
    'Move': 'walk', 'VerticalMove': 'walk', 'UseCrossing': 'walk', 'Disengage': 'walk',
    'Guard': 'guard', 'Aim': 'aim', 'RangedAttack': 'aim', 'Attack': 'strike',
    'ShieldBash': 'strike', 'Dodge': 'guard', 'Parry': 'guard', 'Brace': 'guard',
}
_NPC = {
    'workplace_stow':'carry', 'workplace_unstrap':'carry', 'workplace_pickup':'carry', 'workplace_dropoff':'carry',
    'dock_lift':'carry', 'dock_stow':'carry', 'dock_unstrap':'carry', 'dock_store':'carry',
    'pump_service':'pump', 'dock_caulk':'build', 'dock_signon':'write',
    'fell_tree': 'chop', 'mine_extract': 'mine', 'salvage_materials': 'salvage',
    'farm_plant': 'plant', 'farm_tend': 'till', 'farm_harvest': 'gather',
    'farm_inspect': 'till', 'farm_weed': 'gather', 'farm_trap': 'kneel', 'hunt_game': 'aim',
    'gather_herbs': 'gather', 'gather_fiber': 'cut',
    'dig_clay': 'till', 'farmer_work': 'gather', 'scholar_work': 'write',
    'draw_well_water': 'water', 'drink_well': 'drink', 'drink_freshwater': 'drink',
    'smith_heat': 'smelt', 'smith_shape': 'craft', 'carpenter_work': 'plane',
    'weaver_work': 'weave', 'tanner_work': 'tan', 'miller_work': 'grind', 'brewer_work': 'brew',
    'kitchen_duty': 'cook', 'oven_duty': 'cook', 'cook_work': 'cook', 'baker_work': 'cook',
    'butcher_duty': 'cut', 'butcher_work': 'cut', 'fishing': 'fish', 'fisher_work': 'fish',
    'eat': 'eat', 'eating': 'eat_meal', 'learn': 'read', 'drink': 'drink', 'worship': 'pray',
    'praying': 'pray', 'relaxing': 'sit', 'market_shift': 'trade', 'market_duty': 'trade',
    'commerce_buy': 'trade', 'commerce_sell': 'trade', 'tend_livestock': 'tend_livestock',
    'guard': 'guard', 'territory_guard': 'guard', 'rest': 'rest', 'heal': 'treat',
    'steal': 'search', 'hired_shift': 'work', 'socialize': 'talk', 'clinic_duty': 'treat',
    'collecting goods': 'carry', 'storing goods': 'carry', 'working': 'work', 'work': 'work',
}
_STILL = ('downed', 'dead', 'sleep')


@dataclass(frozen=True, slots=True)
class Gesture:
    action: str
    facing: tuple[int, int] | None = None
    implement: str = ''
    sleep: bool = False
    material: str = ''
    station: str = ''

    def pose(self, original, phase):
        if original.action in ('dead','downed'):
            return original
        if original.action == 'swim':
            return replace(original, phase=phase)
        dx, dy = self.facing or (original.dx, original.dy)
        return Pose(dx, dy, self.action, phase, self.implement,
                    at_target=self.action in ('saw', 'plane', 'weave'), material=self.material)


@dataclass(slots=True)
class InstantGesture:
    """A single committed gesture. The world clock may be paused between turns."""
    gesture: Gesture
    partner: str = ''
    started: float | None = None
    origin: object | None = None

    def sample(self, gait, viewer, prefix, now):
        player = gait.rows.get(viewer)
        if not player or viewer in gait.resting or viewer in gait.transitions:
            return {}
        if self.started is None:
            self.started = now
            self.origin = player.foot
        phase = int((now - self.started) * 8 / CYCLES.get(self.gesture.action, .52))
        if not 0 <= phase < 8 or self.origin != player.foot:
            return {}
        if self.partner:
            key = prefix + self.partner
            other = gait.rows.get(key)
            if not other or key in gait.resting or key in gait.transitions:
                return {}
            dx, dy = other.foot.x - player.foot.x, other.foot.y - player.foot.y
            if dx*dx + dy*dy > 9:
                return {}
            dx, dy = heading(dx, dy)
            return {viewer: Pose(dx, dy, self.gesture.action, phase),
                    key: Pose(-dx, -dy, self.gesture.action, phase)}
        return {viewer: self.gesture.pose(Pose(*player.heading), phase)}


def instant_poses(term, gait, viewer, prefix, now):
    cue = getattr(term, '_instant_gesture', None)
    if (not cue or getattr(term, '_input_mode', 'world') != 'world'
            or getattr(getattr(term, '_live_panels', None), 'refreshing', False)):
        return {}
    poses = {} if getattr(term, '_reduced_motion', False) else cue.sample(gait, viewer, prefix, now)
    if not poses:
        term._instant_gesture = None
    return poses


def visible_gesture(term, command, sim, origin=None, feature=None, registry=None):
    gesture = command_gesture(command, origin, feature, registry, sim)
    if gesture.action == 'sheathe':
        # The command already cleared the hand. Only reuse a visible item.
        previous = getattr(getattr(term, '_snapshot', None), 'viewer_look', None)
        held = dict(previous.gear).get('hand', '') if previous else getattr(term, '_visible_hand', '')
        material = previous.material() if previous else getattr(term, '_visible_hand_material', '')
        gesture = replace(gesture, implement=held, material=material)
    return gesture


def command_gesture(command, origin=None, feature=None, registry=None, sim=None):
    """Use the pre-action visible feature. It may be gone by the next redraw."""
    kind = type(command).__name__.removesuffix('Command')
    station = ''
    action = _PLAYER.get(kind, 'work')
    if kind == 'Rest' and command.minutes >= 30:
        return Gesture('rest', sleep=True)
    dx, dy = getattr(command, 'dx', 0), getattr(command, 'dy', 0)
    target = getattr(command, 'target', None)
    if origin and hasattr(target, 'x'):
        dx, dy = target.x - origin[0], target.y - origin[1]
    if motion := player_action(command, sim):
        return Gesture(motion, heading(dx,dy) if dx or dy else None)
    if kind == 'PlayerJob' and command.action == 'work' and sim:
        action = trade_motion.shift_motion(sim.state, registry)
    if kind == 'TreatWound' and command.item_id == 'core:bandage':
        action = 'bandage'
    if kind == 'Wait' and sim and (fire := trade_motion.fireside(sim, origin)):
        return Gesture('warm', fire)
    if kind == 'UseInteriorFurniture' and sim and trade_motion.seated(sim, command.furniture_uid):
        action = 'sit'
    if kind == 'MinePump':
        action = {'install':'build', 'remove':'salvage', 'refuel':'carry'}.get(command.operation, 'pump')
    if kind == 'YardSupply' and command.piece_id == 'core:training_dummy':
        action = 'training_swing'
    if kind == 'Cargo':
        if command.op == 'chip' and sim:
            from worldseed.systems.gear_slots import in_hand
            tool = in_hand(sim.state)
            return Gesture('mine', None, tool, material=material_for(sim.state, tool))
        action = {'build':'build', 'salvage':'salvage', 'thresh':'gather', 'fill':'water',
                  'pour':'water', 'crush':'grind', 'feed_ox':'feed_livestock', 'water_ox':'water_livestock',
                  'team':'lead_livestock', 'release_ox':'lead_livestock'}.get(command.op, 'carry')
    if kind == 'Gather':
        resource = getattr(feature, 'feature_id', '')
        definition = getattr(registry, 'resources', {}).get(resource)
        tags = getattr(definition, 'tags', ())
        tool = getattr(definition, 'required_tool_tag', None)
        if tool == 'axe' or 'tree' in tags:
            action = 'chop'
        elif tool == 'pick' or 'ore' in tags or (origin and origin[2] < 0 and not feature):
            action = 'mine'
        else:
            action = 'gather'
    elif kind in ('Craft','ComponentCraft'):
        if kind == 'Craft':
            recipe = getattr(registry, 'recipes', {}).get(command.recipe_id)
        else:
            recipe = getattr(registry, 'designs', {}).get(command.design_id)
        if recipe:
            station = recipe.station or ''
            action = trade_motion.recipe_motion(recipe) or ('craft' if recipe.station else 'handcraft')
    elif kind == 'Fishing':
        action = {'rod':'fish', 'net':'net', 'hand':'handfish', 'spear':'spear'}.get(command.method,'fish')
    implement = ''
    if sim and action in ('chop','mine','fish','spear'):
        from worldseed.entities.components import Inventory
        inv=sim.entities.get(sim.player_id,Inventory)
        if kind=='Fishing':
            gear=sim.fishing.gear_for(inv,command.method)
            if gear:
                implement=gear.rod_id or gear.implement_id
        else:
            tag='axe' if action=='chop' else 'pick'
            implement=sim.resources.selected_tool(inv,sim.registry,tag)[1]
        if action == 'chop' and implement in trade_motion.SAWS:
            action = 'saw'
        elif not implement:
            action='gather' if action=='chop' else 'work'
    if sim and action in trade_motion.WORK_SURFACES:
        facing = trade_motion.station_heading(sim, origin, action)
    else:
        facing = heading(dx,dy) if dx or dy else None
    material = material_for(sim.state, implement) if implement else ''
    return Gesture(action, facing, implement, material=material, station=station)


def progress_pose(gesture, original, fraction, seconds, *, reduced=False):
    """Pin first/last frames to the progress bar, including very short jobs."""
    if (gesture.sleep and not reduced and original.action not in ('dead', 'downed', 'swim')):
        from .fall_motion import SECONDS
        start, end = SECONDS['lie_down'], seconds - SECONDS['wake']
        if start < end:
            elapsed = min(1., max(0., fraction)) * seconds
            if elapsed < start:
                return Pose(original.dx, original.dy, 'lie_down', int(8 * elapsed / start))
            if elapsed >= end:
                phase = min(7, int(8 * (elapsed - end) / SECONDS['wake']))
                return Pose(original.dx, original.dy, 'wake', phase)
            return Pose(original.dx, original.dy, 'sleep')
    cycles = max(1, round(seconds / CYCLES.get(gesture.action, .8)))
    phase = 4 if reduced else int(min(.999999,max(0.,fraction)) * cycles * 8) % 8
    return gesture.pose(original, phase)


def active_pose(uid, original, now):
    """Stagger visible workers without introducing a simulation RNG or track."""
    if original.action == "pounce":
        return replace(original,phase=int(now*20)%12)
    if original.action not in CYCLES:
        return original
    offset = sum(map(ord,uid[-12:])) % 8
    phase = (int(8 * now / CYCLES[original.action]) + offset) % 8
    return replace(original, phase=phase)


def npc_posture(sim, npc, original, activity, minute):
    """A scheduled goal or walk to a reserved workstation is not actual work."""
    if original.action in _STILL:
        return original
    from worldseed.systems.beast_alarm import STRIKE, ADVANCE, alert
    if alarm := alert(npc,minute):
        if alarm["seen"] == minute and alarm["response"] == STRIKE:
            from .human_actions import attack_motion
            item = npc.equipment.get("hand") or npc.equipment.get("sidearm","")
            return Pose(npc.facing_dx,npc.facing_dy,attack_motion(item))
        if alarm["response"] == ADVANCE:
            return Pose(original.dx,original.dy,"guard")
        return Pose(original.dx,original.dy)
    if motion := reaction(sim, npc, activity, minute):
        return Pose(original.dx, original.dy, motion)
    if activity == 'at the inn':
        return Pose(original.dx, original.dy, 'sit')
    if activity in ('mayor_write', 'mayor_count'):
        return Pose(0, 1, activity)
    task = next(iter(getattr(npc, 'tasks', ())), {})
    kind = task.get('kind')
    facing = original.dx, original.dy
    neutral = Pose(*facing) if original.action == 'work' else original
    if kind == 'activity':
        row = sim.state.activity_reservations.get(task.get('reservation_uid'))
        if (not row or row.actor_uid != npc.uid or row.status != 'active'
                or not 0 <= row.started_minute <= minute or 0 <= row.expires_minute < minute):
            return neutral
        # Indoor stations use continuous coordinates, never the exterior anchor.
        space = row.metadata.get('space_id')
        presence = sim.state.interior_actors.get(npc.uid)
        if space:
            if not presence or presence.space_id != space:
                return neutral
        elif presence or npc.z != row.use_z or max(abs(npc.x-row.use_x),abs(npc.y-row.use_y)) > 1:
            return neutral
        elif (row.x,row.y) != (npc.x,npc.y):
            facing = heading(row.x-npc.x,row.y-npc.y)
    elif kind == 'perform':
        if task.get('started_minute',minute) > minute:
            return neutral
    elif task and kind not in ('social', 'wait'):
        return neutral
    if motion := npc_action(sim, npc, task, activity, minute):
        return Pose(*facing, motion)
    if kind in ('social','wait'):
        return Pose(*facing,'talk' if kind=='social' else 'wait')
    action = task.get('action') or activity or ''
    if kind == 'activity' and action == 'tend_livestock':
        return trade_motion.pen_pose(sim, npc, task, row, facing, minute)
    if kind == 'activity' and action.endswith('_work') and task.get('process_id'):
        if motion := trade_motion.process_motion(sim.registry, task['process_id']):
            return Pose(*facing, motion, at_target=motion in trade_motion.WORK_SURFACES)
    if action == 'guard' and 420 <= minute % 1440 < 1080:
        # Same prepared yard fixtures and reach as town_arrivals.finish_drill.
        if getattr(npc, 'uid', '') in getattr(getattr(sim, 'state', None), 'interior_actors', {}):
            return neutral
        authority = getattr(sim, 'settlement_physicalization', None)
        posts = getattr(authority, 'drill_posts', {}).get(getattr(npc, 'settlement_id', ''), ())
        for post in posts:
            dx, dy = post.x - npc.x, post.y - npc.y
            if abs(dx) + abs(dy) == 1 and post.z == npc.z:
                piece = authority.piece_def_at(post)
                if piece and piece.id == 'core:training_dummy':
                    return Pose(dx, dy, 'training_swing')
                if piece and piece.id == 'core:archery_target':
                    return Pose(dx, dy, 'aim')
    if action in _NPC:
        motion = _NPC[action]
        if motion in ('chop','mine','fish'):
            held = getattr(npc,'equipment',{}).get('hand','')
            if not held and getattr(npc,'outfitted',0):
                return neutral
            if motion=='fish' and held in ('core:fishing_spear','core:barbed_fishing_trident'):
                motion='spear'
            if motion == 'chop' and held in trade_motion.SAWS:
                motion = 'saw'
            return Pose(*facing,motion,implement=held, at_target=motion == 'saw')
        return Pose(*facing, motion, at_target=motion in trade_motion.WORK_SURFACES)
    if kind == 'activity' or task.get('on_complete') == 'profession_process':
        return Pose(*facing, 'craft' if action.endswith('_work') else 'work')
    if kind == 'perform' and action.startswith(('commerce_', 'profession_', 'household_', 'mining_', 'workplace_')):
        return Pose(*facing, 'carry')
    return neutral


def water_look(sim, pos, look):
    """Only for admitted exterior actors. The simulation decides swimming depth."""
    if look.pose.action in _STILL:
        return look
    from worldseed.systems.swimming import exposure
    if exposure(sim, pos, prepared_only=True).mode != 'swimming':
        return look
    return replace(look, pose=replace(look.pose, action='swim'))
