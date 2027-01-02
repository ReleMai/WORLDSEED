from __future__ import annotations

"""Cross-record validation for long-lived WORLDSEED simulation state.

This module deliberately validates serialized dictionaries rather than live
objects so the same checks can be used by save tools without booting a world.
Checks are conservative: only references whose ownership contract is explicit
are treated as hard errors.
"""

from collections import Counter
from typing import Any


def _table(raw: dict[str, Any], name: str) -> dict[str, dict[str, Any]]:
    value = raw.get(name, {})
    return value if isinstance(value, dict) else {}


def _validate_interiors(raw: dict[str, Any]) -> list[str]:
    """Validate optional fixed-point indoor records without preparing geography."""
    issues: list[str] = []
    plans, actors = _table(raw, "interiors"), _table(raw, "interior_actors")
    for key in ("interiors", "interior_actors"):
        if key in raw and not isinstance(raw[key], dict):
            issues.append(f"invalid interior table: {key}")
    furniture_ids: set[str] = set()
    for space_id, plan in plans.items():
        if not isinstance(plan, dict):
            issues.append(f"invalid interior record: {space_id}")
            continue
        building_id = plan.get("building_id", "")
        floor_index, floor_count = plan.get("floor_index", 0), plan.get("floor_count", 1)
        valid_floor = (type(floor_index) is int and type(floor_count) is int
                       and 1 <= floor_count <= 3 and 0 <= floor_index < floor_count)
        expected_space = "interior:" + str(building_id)
        if type(floor_index) is int and floor_index:
            expected_space += ":floor:" + str(floor_index)
        if plan.get("uid") != space_id or not building_id or space_id != expected_space:
            issues.append(f"invalid interior identity: {space_id}")
        if not valid_floor:
            issues.append(f"invalid interior floor metadata: {space_id}")
        if type(plan.get("household_supplied", False)) is not bool:
            issues.append(f"invalid interior household supplies flag: {space_id}")
        if type(plan.get("furnishing_version", 0)) is not int or plan.get("furnishing_version", 0) not in (0, 1, 2, 3):
            issues.append(f"unsupported interior furnishing version: {space_id}")
        width, height = plan.get("width"), plan.get("height")
        if type(plan.get("version", 1)) is not int or plan.get("version", 1) not in (1, 2, 3, 4, 5):
            issues.append(f"unsupported interior plan version: {space_id}")
        layout_id = plan.get("layout_id", "")
        if not isinstance(layout_id, str) or (layout_id and (":" not in layout_id or any(c.isspace() for c in layout_id))):
            issues.append(f"invalid interior layout identity: {space_id}")
        for field in ("variant_id", "floor_material", "wall_material"):
            value = plan.get(field, "")
            if not isinstance(value, str) or (value and (":" not in value or any(c.isspace() for c in value))):
                issues.append(f"invalid interior {field}: {space_id}")
        modular=layout_id=='core:modular_home'
        limit=max(100_000,6000*len(plan['rooms'])) if modular and isinstance(plan.get('rooms'),list) else 100_000
        if not all(type(v) is int and 1 <= v <= limit for v in (width, height)):
            issues.append(f"invalid interior dimensions: {space_id}")
            continue
        def point_valid(row: dict, x_key="x", y_key="y") -> bool:
            x, y = row.get(x_key), row.get(y_key)
            return type(x) is int and type(y) is int and 0 <= x <= width and 0 <= y <= height
        def rect_valid(row) -> bool:
            return (isinstance(row, dict) and point_valid(row)
                    and all(type(row.get(k)) is int and row[k] > 0 for k in ("w", "h"))
                    and row["x"] + row["w"] <= width and row["y"] + row["h"] <= height)
        cell_count=((width+499)//500)*((height+499)//500)
        if plan.get("version") == 5 and (modular or cell_count > 4096):
            issues.append(f"invalid expanded settlement floor: {space_id}")
        if not modular:cell_count=min(4096,cell_count)
        explored=plan.get('explored_cells',[])
        if (not isinstance(explored,list) or len(explored)>4096
                or any(type(index) is not int or not 0 <= index < cell_count for index in explored)):
            issues.append(f'invalid interior explored cells: {space_id}')
        detail=plan.get('explored_detail',{})
        if (not isinstance(detail,dict) or len(detail)>4096 or any(
                not isinstance(index,str) or not index.isascii() or not index.isdigit()
                or not 0 <= int(index) < cell_count or type(mask) is not int or not 0 < mask <= 65535
                for index,mask in (detail.items() if isinstance(detail,dict) else ()))):
            issues.append(f'invalid interior explored detail: {space_id}')
        observations=plan.get('observed_objects',[])
        if not isinstance(observations,list) or len(observations)>672:
            issues.append(f'invalid interior observed objects: {space_id}')
        else:
            observed_ids=set()
            for row in observations:
                if not isinstance(row,dict):
                    issues.append(f'invalid interior observation: {space_id}')
                    continue
                uid=row.get('uid')
                kind=row.get('kind')
                ratio=row.get('height_ratio',1.)
                valid_rect=rect_valid(row)
                if kind == 'exit':
                    # The drawn doorway may cross the shell boundary; clips
                    # still restrict it to the observed part of this floor.
                    valid_rect=(all(type(row.get(k)) is int for k in ('x','y','w','h'))
                        and row['w']>0 and row['h']>0 and -500 <= row['x'] < width
                        and -700 <= row['y'] < height and row['x']+row['w'] <= width+500
                        and row['y']+row['h'] <= height+200)
                if (not isinstance(uid,str) or not uid or uid in observed_ids
                        or kind not in ('furniture','stairs','exit') or not valid_rect
                        or not isinstance(row.get('content_id'),str) or not row['content_id']
                        or type(ratio) not in (int,float) or not 0 < ratio <= 8
                        or type(row.get('facing',0)) is not int or not 0 <= row.get('facing',0) < 4
                        or type(row.get('flat',False)) is not bool or type(row.get('solid',False)) is not bool):
                    issues.append(f'invalid interior observation: {space_id}')
                observed_ids.add(str(uid))
        observed_walls=plan.get('observed_walls')
        if observed_walls is not None and (not isinstance(observed_walls,list)
                or len(observed_walls)>256 or any(not rect_valid(row) for row in observed_walls)):
            issues.append(f'invalid interior observed walls: {space_id}')
        if not point_valid(plan, "entry_x", "entry_y"):
            issues.append(f"invalid interior portal position: {space_id}")
        if any(type(plan.get(k)) is not int for k in ("exterior_x", "exterior_y", "exterior_z")):
            issues.append(f"invalid interior exterior anchor: {space_id}")
        door_uid = plan.get("door_uid", "")
        door = _table(raw, "door_security").get(door_uid)
        if not door_uid or (door and door.get("property_id") != building_id):
            issues.append(f"invalid interior door binding: {space_id}")
        for collection in ("rooms", "walls", "furniture", "piles", "stairs"):
            rows = plan.get(collection, [])
            if not isinstance(rows, list):
                issues.append(f"invalid interior {collection}: {space_id}")
                continue
            identifiers: set[str] = set()
            for row in rows:
                if not isinstance(row, dict):
                    issues.append(f"invalid interior {collection} record: {space_id}")
                    continue
                if collection != "walls":
                    uid = row.get("uid", "")
                    if not isinstance(uid, str) or not uid or uid in identifiers:
                        issues.append(f"duplicate or invalid interior {collection} identity: {space_id}")
                    identifiers.add(str(uid))
                if collection == "rooms" and not rect_valid(row.get("rect")):
                    issues.append(f"invalid interior room rectangle: {space_id}")
                elif (collection == "rooms" and plan.get("version") == 5
                      and str(row.get("uid", "")).startswith(str(space_id) + ":wing:")):
                    rect = row["rect"]
                    side = row["uid"].removeprefix(space_id + ":wing:")
                    if not ((side == "west" and rect["x"] == 0)
                            or (side == "east" and rect["x"] + rect["w"] == width)):
                        issues.append(f"invalid interior side room: {space_id}")
                elif collection in {"walls", "furniture", "stairs"} and not rect_valid(row):
                    issues.append(f"invalid interior {collection} rectangle: {space_id}")
                if collection == "stairs":
                    target = plans.get(row.get("target_space_id", ""))
                    valid_target = isinstance(target, dict) and type(target.get("floor_index", 0)) is int
                    expected_direction = "up" if valid_target and valid_floor and target.get("floor_index", 0) > floor_index else "down"
                    if (not valid_target or target.get("building_id") != building_id
                            or not valid_floor or abs(target.get("floor_index", 0) - floor_index) != 1
                            or row.get("direction") != expected_direction):
                        issues.append(f"invalid interior stair binding: {space_id}")
                    elif (type(row.get("target_x")) is not int or type(row.get("target_y")) is not int
                          or not (0 <= row["target_x"] <= target.get("width", 0)
                                  and 0 <= row["target_y"] <= target.get("height", 0))):
                        issues.append(f"invalid interior stair landing: {space_id}")
                    else:
                        returns = target.get("stairs", [])
                        reverse_direction = "down" if row.get("direction") == "up" else "up"
                        if not (isinstance(returns, list) and any(
                                isinstance(back, dict) and back.get("target_space_id") == space_id
                                and back.get("direction") == reverse_direction for back in returns)):
                            issues.append(f"missing reciprocal interior stair binding: {space_id}")
                elif collection == "piles":
                    if not point_valid(row):
                        issues.append(f"invalid interior pile position: {space_id}")
                    items = row.get("items", {})
                    if not isinstance(items, dict) or any(not isinstance(k, str) or type(v) is not int or v < 0 for k, v in items.items()):
                        issues.append(f"negative or invalid interior pile goods: {space_id}")
                if collection == "furniture":
                    uid = str(row.get("uid", ""))
                    if uid in furniture_ids:
                        issues.append(f"duplicate interior furniture identity: {uid}")
                    furniture_ids.add(uid)
    for uid, actor in actors.items():
        if not isinstance(actor, dict):
            issues.append(f"invalid interior actor record: {uid}")
            continue
        plan = plans.get(actor.get("space_id", ""))
        if not isinstance(plan, dict):
            issues.append(f"orphan interior actor space: {uid}")
            continue
        if uid != "player" and uid not in _table(raw, "npcs"):
            issues.append(f"orphan interior NPC actor: {uid}")
        width, height = plan.get("width"), plan.get("height")
        waypoints = actor.get("waypoints", [])
        if not isinstance(waypoints, list) or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in waypoints):
            issues.append(f"invalid interior actor waypoints: {uid}")
            waypoints = []
        points = [(actor.get("x"), actor.get("y"))] + [tuple(p) for p in waypoints]
        if actor.get("target_x") is not None or actor.get("target_y") is not None:
            points.append((actor.get("target_x"), actor.get("target_y")))
        for x, y in points:
            if (type(x) is not int or type(y) is not int or type(width) is not int or type(height) is not int
                    or not (0 <= x <= width and 0 <= y <= height)):
                issues.append(f"interior actor position out of bounds: {uid}")
    for uid,reservation in _table(raw,'activity_reservations').items():
        metadata=reservation.get('metadata',{}) if isinstance(reservation,dict) else {}
        if not isinstance(metadata,dict) or not metadata.get('space_id'):continue
        plan=plans.get(metadata['space_id']) if isinstance(metadata['space_id'],str) else None
        if not isinstance(plan,dict):
            issues.append(f'orphan interior activity space: {uid}')
            continue
        if metadata.get('door_uid')!=plan.get('door_uid'):
            issues.append(f'invalid interior activity door binding: {uid}')
        x,y=metadata.get('interior_use_x'),metadata.get('interior_use_y')
        width,height=plan.get('width'),plan.get('height')
        if (any(type(v) is not int for v in (x,y,width,height)) or not (0<=x<width and 0<=y<height)):
            issues.append(f'invalid interior activity position: {uid}')
        fixture_ids={f.get('uid') for f in plan.get('furniture',[]) if isinstance(f,dict)}
        if reservation.get('target_uid') not in fixture_ids:
            issues.append(f'orphan interior activity fixture: {uid}')
    storage_bindings: set[tuple[str,str]] = set()
    for key,container in _table(raw,'containers').items():
        if not isinstance(container,dict):continue
        space_id=container.get('interior_space_id','')
        if not space_id:continue
        uid=container.get('uid','')
        furnishing_uid=container.get('interior_furniture_uid','')
        if not isinstance(space_id,str) or not isinstance(furnishing_uid,str):
            issues.append(f'invalid interior storage binding type: {uid}')
            continue
        linked_plan = plans.get(space_id)
        if furnishing_uid:
            binding=(space_id,furnishing_uid)
            if binding in storage_bindings:
                issues.append(f'duplicate interior storage furnishing: {uid}')
            storage_bindings.add(binding)
        if (space_id!='interior:'+str(container.get('property_id',''))
                and not (isinstance(linked_plan,dict)
                         and linked_plan.get('building_id')==container.get('property_id'))):
            issues.append(f'invalid interior storage space binding: {uid}')
        if key!='indoor-storage:'+str(uid):
            issues.append(f'invalid interior storage index: {uid}')
        profile=container.get('profile_id','')
        if not isinstance(profile,str) or not profile.startswith('core:'):
            issues.append(f'invalid interior storage profile: {uid}')
        plan=plans.get(space_id)
        # A storage point may be reserved before anyone prepares its interior.
        # A nonempty binding must reference its real furnishing. Empty means
        # migration safely deferred placement while that prepared room is full.
        if plan is not None:
            ids={f.get('uid') for f in plan.get('furniture',[]) if isinstance(f,dict)}
            if furnishing_uid and furnishing_uid not in ids:
                issues.append(f'orphan interior storage furnishing: {uid}')
        elif not furnishing_uid:
            issues.append(f'pending interior storage has no prepared space: {uid}')
        goods=container.get('items',{})
        if not isinstance(goods,dict) or any(type(v) is not int or v<0 for v in goods.values()):
            issues.append(f'negative or invalid interior storage goods: {uid}')
    return issues


def validate_salvage_session(session: Any, attempts: int) -> list[str]:
    """Check the already-consumed project without looking up world content."""
    if not isinstance(session, dict):
        return ['invalid salvage session']
    if not session:
        return []
    issues = []
    def identity(value):
        return isinstance(value, str) and ':' in value and not any(c.isspace() for c in value)
    if session.get('version') == 2:
        if not identity(session.get('item_id')) or not identity(session.get('definition_id')):
            issues.append('invalid tabletop salvage identity')
        attempt = session.get('attempt')
        if type(attempt) is not int or type(attempts) is not int or not 0 <= attempt < attempts:
            issues.append('invalid tabletop salvage reservation')
        if type(session.get('started_minute')) is not int or session['started_minute'] < 0:
            issues.append('invalid tabletop salvage start time')
        game = session.get('game')
        actions = {
            'disassembly': {'unfasten', 'wedge', 'cut'},
            'fracture': {'tap', 'wedge', 'strike'},
            'recovery': {'unpick', 'wash', 'dry', 'cut'},
        }
        nodes = session.get('nodes')
        if game not in actions or not isinstance(nodes, list) or not 4 <= len(nodes) <= 5:
            issues.append('invalid tabletop salvage puzzle')
            return issues
        if session.get('phase') not in ('inspection', 'work'):
            issues.append('invalid tabletop salvage phase')
        selected = session.get('selected')
        if type(selected) is not int or not 0 <= selected < len(nodes):
            issues.append('invalid tabletop salvage selection')
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                issues.append('invalid tabletop salvage component')
                continue
            if any(not isinstance(node.get(k), str) or not node[k] for k in ('label', 'clue', 'ideal', 'condition')):
                issues.append('invalid tabletop salvage clue')
            if node.get('ideal') not in actions.get(game, set()):
                issues.append('invalid tabletop salvage tool')
            if type(node.get('depends')) is not int or not -1 <= node['depends'] < index:
                issues.append('invalid tabletop salvage dependency')
            if type(node.get('done')) is not bool or type(node.get('surveyed')) is not bool:
                issues.append('invalid tabletop salvage status')
            if type(node.get('grade')) is not int or not 0 <= node['grade'] <= 100:
                issues.append('invalid tabletop salvage quality')
            for damage_field in ('damage', 'splash'):
                amount = node.get(damage_field, 0)
                if type(amount) is not int or not 0 <= amount <= 50:
                    issues.append('invalid tabletop salvage '+damage_field)
            if type(node.get('valuable')) is not bool:
                issues.append('invalid tabletop salvage value')
            if node.get('done') and not node.get('operation'):
                issues.append('completed tabletop part has no operation')
            if not node.get('done') and node.get('grade') != 0:
                issues.append('unfinished tabletop part has quality')
        step = session.get('step')
        if type(step) is not int or step != sum(n.get('done') is True for n in nodes if isinstance(n, dict)):
            issues.append('invalid tabletop salvage progress')
        for field, ceiling in (('score', 100), ('stress', 100), ('mistakes', 5),
                               ('skill_level', 10), ('tool_bonus', 12), ('minutes_spent', 40)):
            value = session.get(field)
            if type(value) is not int or not 0 <= value <= ceiling:
                issues.append('invalid tabletop salvage '+field)
        for key in ('stabilized', 'undone', 'reveal_first'):
            if type(session.get(key)) is not bool:
                issues.append('invalid tabletop salvage '+key)
        history = session.get('history')
        if not isinstance(history, list) or len(history) > len(nodes) or any(
                type(i) is not int or not 0 <= i < len(nodes) for i in history):
            issues.append('invalid tabletop salvage correction history')
        priority = session.get('priority')
        if not isinstance(priority, str) or len(priority) > 120:
            issues.append('invalid tabletop salvage priority')
        if session.get('phase') == 'inspection' and step != 0:
            issues.append('inspection contains completed tabletop work')
        return issues
    if type(session.get('version')) is not int or session.get('version') != 1:
        issues.append('unsupported salvage session version')
    if not identity(session.get('item_id')) or not identity(session.get('definition_id')):
        issues.append('invalid salvage session item identity')
    attempt = session.get('attempt')
    if type(attempt) is not int or type(attempts) is not int or not 0 <= attempt < attempts:
        issues.append('salvage session attempt is not reserved')
    if type(session.get('started_minute')) is not int or session['started_minute'] < 0:
        issues.append('invalid salvage session start time')
    step, score = session.get('step'), session.get('score')
    valid_progress = type(step) is int and 0 <= step <= 2 and type(score) is int and 0 <= score <= 2 * step and score % 2 == 0
    choices = session.get('choices')
    if (not valid_progress or not isinstance(choices, list)
            or any(not isinstance(choice, str) or not choice for choice in choices)
            or (type(step) is int and len(choices) != step)):
        issues.append('invalid salvage decision progress')
    if isinstance(choices, list):
        legal_choices = ({'brace', 'pad', 'brush'}, {'unfasten', 'strip', 'sort', 'crush', 'carve', 'clean'})
        if any(index >= len(legal_choices) or not isinstance(choice, str) or choice not in legal_choices[index]
               for index, choice in enumerate(choices)):
            issues.append('invalid persisted salvage action')
    phase = session.get('phase')
    if phase not in ('inspection', 'disassembly') or (phase == 'inspection' and (step != 0 or score != 0)):
        issues.append('invalid salvage session phase')
    challenges = session.get('challenges')
    if not isinstance(challenges, list) or len(challenges) != 3 or any(type(v) is not int or not 0 <= v <= 2 for v in challenges):
        issues.append('invalid salvage inspection challenges')
    for key, maximum in (('skill_level', 10), ('tool_bonus', 12)):
        if type(session.get(key)) is not int or not 0 <= session[key] <= maximum:
            issues.append(f'invalid salvage session {key}')
    return issues


def _validate_salvaging(raw: dict[str, Any]) -> list[str]:
    issues = []
    skills = raw.get('player_skills', {})
    level = skills.get('salvaging', 0) if isinstance(skills, dict) else 0
    if type(level) is not int or not 0 <= level <= 10:
        issues.append('salvaging skill out of bounds')
        level = 0
    xp = raw.get('player_salvaging_xp', 0)
    if type(xp) is not int or not 0 <= xp < 24 + level * 14:
        issues.append('salvaging practice out of bounds')
    from worldseed.systems.salvage_perks import PERKS, LEVEL_GATES
    perk_list = raw.get('player_salvage_perks', [])
    if (not isinstance(perk_list, list) or len(perk_list) > level
            or len(set(str(p) for p in perk_list)) != len(perk_list)
            or any(p not in PERKS for p in perk_list if isinstance(p, str))
            or any(not isinstance(p, str) for p in perk_list)):
        issues.append('invalid salvaging perk allocation')
    elif isinstance(perk_list, list):
        known = set(perk_list)
        for p in perk_list:
            perk = PERKS[p]
            if level < perk.level or (perk.tier > 1 and not any(
                    other.path == perk.path and other.tier == perk.tier-1 and other.id in known
                    for other in PERKS.values())):
                issues.append('salvaging perk violates level or path prerequisite')
    respecs = raw.get('player_salvage_respecs', 1)
    if type(respecs) is not int or not 0 <= respecs <= 3:
        issues.append('invalid salvaging respec tokens')
    dossiers = raw.get('player_salvage_dossiers', {})
    if (not isinstance(dossiers, dict) or len(dossiers) > 100 or
            any(not isinstance(k, str) or len(k) > 120 or
                not isinstance(v, list) or len(v) > 3 or len(set(map(str, v))) != len(v)
                or any(not isinstance(i, str) or ':' not in i for i in v)
                for k, v in dossiers.items())):
        issues.append('invalid salvage research dossiers')
    attempts = raw.get('salvaging_attempts', 0)
    if type(attempts) is not int or not 0 <= attempts <= 1_000_000_000:
        issues.append('salvaging attempt count out of bounds')
    issues.extend(validate_salvage_session(raw.get('player_salvage_session', {}), attempts))
    rows = raw.get('player_salvage_log', [])
    if not isinstance(rows, list) or len(rows) > 80:
        issues.append('invalid salvage result log')
        return issues
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            issues.append('invalid salvage result record')
            continue
        attempt = row.get('attempt')
        if type(attempt) is not int or type(attempts) is not int or not 0 <= attempt < attempts or attempt in seen:
            issues.append('invalid or duplicate completed salvage attempt')
        if type(attempt) is int:
            seen.add(attempt)
        score = row.get('score')
        if type(score) is not int or not ((0 <= score <= 6 and score % 2 == 0 and row.get('max_score') == 6) or (0 <= score <= 100 and row.get('max_score') == 100)):
            issues.append('invalid salvage result score')
        for key in ('outputs', 'rare_outputs'):
            drops = row.get(key)
            if (not isinstance(drops, dict) or (key == 'outputs' and not drops)
                    or any(not isinstance(iid, str) or ':' not in iid or type(amount) is not int or not 1 <= amount <= 1000
                           for iid, amount in (drops.items() if isinstance(drops, dict) else []))):
                issues.append(f'invalid salvage result {key}')
        if isinstance(row.get('outputs'), dict) and isinstance(row.get('rare_outputs'), dict):
            if any(row['outputs'].get(iid) != amount for iid, amount in row['rare_outputs'].items()):
                issues.append('rare salvage drops disagree with total outputs')
        if type(row.get('completed_minute')) is not int or row['completed_minute'] < 0:
            issues.append('invalid salvage completion time')
    session = raw.get('player_salvage_session', {})
    if isinstance(session, dict) and session and type(session.get('attempt')) is int and session['attempt'] in seen:
        issues.append('salvage attempt is both active and completed')
    return issues


def _validate_crafted_artifacts(raw: dict[str, Any]) -> list[str]:
    """Validate the opt-in material-quality payload without changing legacy artifacts."""
    issues: list[str] = []
    def identity(value):
        return isinstance(value, str) and ':' in value and not any(c.isspace() for c in value)
    def grade(value):
        return type(value) is int and 0 <= value <= 100
    sources = {'', 'raw', 'refined', 'recovered', 'mixed'}
    for uid, artifact in _table(raw, 'artifacts').items():
        if not isinstance(artifact, dict):
            continue
        components = artifact.get('components', {})
        durability_bonus = 0
        if isinstance(components, dict) and 'gear' in components:
            from worldseed.systems.gear_traits import valid_record
            if not valid_record(components['gear']) or not grade(artifact.get('quality')):
                issues.append(f'invalid equipment attributes: {uid}')
                continue
            durability_bonus = components['gear']['bonuses']['durability_percent']
        metadata = components.get('crafting') if isinstance(components, dict) else None
        if not isinstance(metadata, dict) or 'quality_version' not in metadata:
            continue
        if type(metadata['quality_version']) is not int or metadata['quality_version'] != 1:
            issues.append(f'unsupported artifact crafting quality version: {uid}')
            continue
        quality = artifact.get('quality')
        if not grade(quality):
            issues.append(f'crafted artifact quality out of bounds: {uid}')
        if 'material_quality' in metadata and not grade(metadata['material_quality']):
            issues.append(f'crafted artifact material quality out of bounds: {uid}')
        if 'source' in metadata and (not isinstance(metadata['source'], str) or metadata['source'] not in sources):
            issues.append(f'invalid crafted artifact material source: {uid}')
        if 'recipe_id' in metadata and not identity(metadata['recipe_id']):
            issues.append(f'invalid crafted artifact recipe identity: {uid}')
        remainder = metadata.get('wear_remainder', 0)
        if type(remainder) is not int or not grade(quality) or not 0 <= remainder < max(10, 50 + quality + durability_bonus):
            issues.append(f'crafted artifact wear remainder out of bounds: {uid}')
        for part, row in components.items():
            if not isinstance(row, dict) or 'material' not in row:
                continue
            if (not isinstance(row['material'], str) or not row['material']
                    or not grade(row.get('quality')) or not grade(row.get('condition'))):
                issues.append(f'invalid crafted artifact component: {uid}/{part}')
        if 'ingredients' in metadata:
            ingredients = metadata['ingredients']
            if not isinstance(ingredients, list):
                issues.append(f'invalid crafted artifact ingredient list: {uid}')
                continue
            for row in ingredients:
                if (not isinstance(row, dict) or not identity(row.get('id'))
                        or not isinstance(row.get('name'), str) or not grade(row.get('quality'))
                        or type(row.get('qty')) is not int or row['qty'] <= 0
                        or type(row.get('mass_g')) is not int or row['mass_g'] <= 0
                        or not isinstance(row.get('source'), str) or row['source'] not in sources
                        or not isinstance(row.get('material'), str) or not row['material']):
                    issues.append(f'invalid crafted artifact ingredient: {uid}')
    return issues


def validate_sim_state(raw: dict[str, Any] | None, *, player_inventory=None) -> list[str]:
    if not raw:
        return []
    issues: list[str] = []
    from worldseed.systems.hearth import STATIONS
    from worldseed.systems.moodlets import valid as valid_moods
    if not valid_moods(raw.get("mood_until",{})):
        issues.append("invalid moodlet clocks")
    for uid, faction in raw.get("factions",{}).items():
        badge = faction.get("badge_id",0)
        if type(badge) is not int or not 0 <= badge < 216:
            issues.append(f"invalid faction badge at {uid}")
    for uid,record in raw.get("theft_records",{}).items():
        if record.get("outcome","") not in ("","returned","reported"):
            issues.append(f"invalid theft outcome at {uid}")
    expiry = raw.get("player_torch_until",0)
    if type(expiry) is not int or expiry < 0:
        issues.append("invalid torch expiry")
    for key,station in raw.get("structures",{}).items():
        end = station.get("fuel_until") if isinstance(station,dict) else None
        if end is not None and (type(end) is not int or end < 0 or station.get("structure_id") not in STATIONS):
            issues.append(f"invalid station fuel at {key}")
    from worldseed.systems.stolen_goods import valid as valid_goods
    from worldseed.systems.npc_equipment import EQUIPMENT_SLOTS
    if not valid_goods(raw.get("player_stolen_goods", {})):
        issues.append("invalid stolen goods")
    from worldseed.systems.frontier_state import valid as valid_frontier
    if not valid_frontier(raw):
        issues.append("invalid frontier district")
    if "player_appearance" in raw:
        from worldseed.systems.appearance import valid_appearance
        if not valid_appearance(raw["player_appearance"]):
            issues.append("invalid player appearance")
    if "player_employment" in raw:
        from worldseed.systems.player_employment import valid as valid_player_employment
        if not valid_player_employment(raw):
            issues.append("invalid player employment")
    if "player_commissions" in raw or "player_faction_reputation" in raw:
        from worldseed.systems.commission_state import valid_commissions
        if not valid_commissions(raw):
            issues.append("invalid player commissions or faction reputation")
    if "place_reports" in raw or "conversation_notes" in raw:
        from worldseed.systems.place_knowledge import valid_places
        if not valid_places(raw):
            issues.append("invalid place reports or conversation notes")
    if "player_metabolism" in raw:
        from worldseed.systems.metabolism import valid
        if not valid(raw["player_metabolism"]):
            issues.append("invalid player metabolism")
    from worldseed.systems import meal_quality
    issues.extend(meal_quality.validate(raw, player_inventory))
    if "prepared_meals" in raw and not isinstance(raw["prepared_meals"], dict):
        issues.append("invalid prepared meal table")
    for uid, meal in _table(raw, "prepared_meals").items():
        if not isinstance(meal, dict) or meal.get("uid") != uid:
            issues.append(f"invalid prepared meal identity: {uid}")
            continue
        remaining = meal.get("portions", 1)
        quality = meal.get("quality", 50)
        if type(quality) is not int or not 0 <= quality <= 100:
            issues.append(f"invalid prepared meal quality: {uid}")
        total = meal.get("batch_portions", remaining)
        if type(remaining) is not int or type(total) is not int or not 1 <= remaining <= total <= 2:
            issues.append(f"invalid prepared meal portions: {uid}")
        expiry = meal.get("spoil_minute", 0)
        if type(expiry) is not int or expiry < 0:
            issues.append(f"invalid prepared meal expiry: {uid}")
    if 'discovered_chunks' in raw or 'discovered_format_version' in raw:
        from worldseed.systems.discovery import validate_discovery_chunks
        issues.extend(validate_discovery_chunks(raw.get('discovered_chunks'), raw.get('discovered_format_version')))
    if 'field_journal' in raw:
        from worldseed.systems.field_journal import FieldJournal
        try:
            FieldJournal.from_dict(raw['field_journal'])
        except ValueError as error:
            issues.append(f'invalid field journal: {error}')
    if 'exterior_memory' in raw:
        from worldseed.systems.exterior_memory import ExteriorMemory
        try:
            ExteriorMemory.from_dict(raw['exterior_memory'])
        except (ValueError,TypeError,KeyError,IndexError,AttributeError) as error:
            issues.append(f'invalid exterior appearance memory: {error}')
    issues.extend(_validate_interiors(raw))
    from worldseed.systems.home_design import validate_homes
    issues.extend(validate_homes(raw.get('homesteads',{})))
    from worldseed.systems.fieldcraft import validate_fieldcraft
    issues.extend(validate_fieldcraft(raw))
    from worldseed.systems.skills import validate as validate_skills
    issues.extend(validate_skills(raw))
    from worldseed.systems.progression import validate as validate_progression
    issues.extend(validate_progression(raw))
    issues.extend(_validate_salvaging(raw))
    issues.extend(_validate_crafted_artifacts(raw))
    xp=raw.get('player_swimming_xp',0)
    skill=(raw.get('player_skills',{}) or {}).get('swimming',0)
    if not isinstance(xp,int) or not 0<=xp<120:issues.append('swimming practice out of bounds')
    if not isinstance(skill,int) or not 0<=skill<=10:issues.append('swimming skill out of bounds')
    experiments=raw.get('player_crafting_experiments',0)
    if not isinstance(experiments,int) or not 0<=experiments<=1_000_000:
        issues.append('crafting experiment count out of bounds')
    for key in ('player_discovered_items','player_discovered_recipes'):
        rows=raw.get(key,[]) or []
        if not isinstance(rows,list) or any(not isinstance(v,str) for v in rows):
            issues.append(f'invalid crafting discovery list: {key}')
        elif len(rows)!=len(set(rows)):
            issues.append(f'duplicate crafting discovery entries: {key}')
    journal = raw.get('player_crafting_log', [])
    if not isinstance(journal, list) or len(journal) > 80:
        issues.append('invalid crafting discovery history')
    else:
        learned = raw.get('player_discovered_recipes', [])
        if not isinstance(learned, list):learned=[]
        for entry in journal:
            if not isinstance(entry, dict):
                issues.append('invalid crafting discovery history entry')
                continue
            rid = entry.get('recipe_id')
            samples = entry.get('ingredients')
            minute = entry.get('minute')
            more = entry.get('also_learned', [])
            if (not isinstance(rid, str) or rid not in learned
                    or not isinstance(more, list) or len(more) > len(learned)
                    or any(not isinstance(other,str) or other not in learned or other==rid for other in more)
                    or len(set(more))!=len(more)
                    or (more and (not isinstance(samples,list) or len(samples)!=1))
                    or not isinstance(minute, int) or minute < 0
                    or not isinstance(samples, list) or not 1 <= len(samples) <= 5
                    or any(not isinstance(iid, str) for iid in samples)):
                issues.append('invalid crafting discovery history entry')
    settlements = _table(raw, "settlements")
    introduced=raw.get('introduced_npcs',[]) or []
    if not isinstance(introduced,list) or any(not isinstance(uid,str) for uid in introduced):
        issues.append('invalid NPC introduction list')
    else:
        if len(introduced)!=len(set(introduced)):issues.append('duplicate NPC introductions')
        known=raw.get('discovered_npcs',[]) or []
        if isinstance(known,list) and any(uid not in known for uid in introduced):
            issues.append('introduced NPC identity is not discovered')
    npcs = _table(raw, "npcs")
    factions = _table(raw, "factions")
    monuments = _table(raw, "claim_monuments")
    territory = _table(raw, "territory_control")
    routes = _table(raw, "trade_routes")
    caravans = _table(raw, "caravans")
    properties = _table(raw, "properties")
    from worldseed.systems.housing import valid_notes
    for uid, evidence in _table(raw, "casing_intel").items():
        if not isinstance(evidence, dict) or not valid_notes(evidence):
            issues.append(f"invalid household notes: {uid}")
    migrations = _table(raw, "migration_cohorts")
    from worldseed.persistence.employment import employment_issues
    issues.extend(employment_issues(npcs, settlements, _table(raw, "households"), migrations))
    cohorts = _table(raw, "cohorts")
    offices = _table(raw, "offices")
    dynasties = _table(raw, "dynasties")
    claims = _table(raw, "claims")
    libraries = _table(raw, "libraries")
    schools = _table(raw, "knowledge_schools")
    institutions = _table(raw, "religious_institutions")
    religions = _table(raw, "religions")
    books = _table(raw, "books")
    texts = raw.get("player_read_texts", [])
    if (not isinstance(texts, list) or any(not isinstance(t, str) or not t for t in texts)
            or len(set(texts)) != len(texts)):
        issues.append("invalid read texts")
    edition = raw.get("reading_edition", 0)
    attempts = raw.get("language_attempts", 0)
    if type(attempts) is not int or attempts < 0:
        issues.append("invalid language attempts")
    languages = raw.get("player_languages", {})
    if not isinstance(languages, dict) or any(
            not isinstance(k, str) or not k or type(v) is not int or not 0 <= v <= 100
            for k, v in languages.items()):
        issues.append("invalid player languages")
    vocabulary = raw.get("player_vocabulary", {})
    from worldseed.systems.language import MAX_WORDS
    if not isinstance(vocabulary, dict) or any(
            not isinstance(k, str) or not k or not isinstance(words, list)
            or len(words) > MAX_WORDS or any(not isinstance(w, str) or not w.isalpha() for w in words)
            or len(set(words)) != len(words) for k, words in vocabulary.items()):
        issues.append("invalid player vocabulary")
    if type(edition) is not int or edition not in (0, 1, 2, 3):
        issues.append("invalid reading edition")
    diseases = _table(raw, "diseases")
    infections = _table(raw, "infections")

    for uid, row in settlements.items():
        if int(row.get("population", 0)) < 0:
            issues.append(f"negative settlement population: {uid}")
        if int(row.get("wealth", 0)) < 0:
            issues.append(f"negative settlement wealth: {uid}")
        if int(row.get("food_stress", 0)) not in range(0, 101):
            issues.append(f"settlement food stress out of bounds: {uid}")
        stocks = row.get("stocks", {}) or {}
        if any(int(v) < 0 for v in stocks.values()):
            issues.append(f"negative settlement stock: {uid}")
        fid = str(row.get("faction_id", ""))
        if fid and fid not in factions:
            issues.append(f"orphan settlement faction: {uid}->{fid}")

    for uid, row in _table(raw, "households").items():
        if row.get("budgets", []) != []:
            from worldseed.systems.household_budget import valid_budgets
            if not valid_budgets(row["budgets"]):
                issues.append(f"invalid household budgets: {uid}")
    for uid, row in settlements.items():
        from worldseed.systems.civic_leagues import LEAGUES
        population = row.get("founding_population", 0)
        prosperity = row.get("founding_prosperity", 0)
        capital = row.get("is_capital", False)
        seats = row.get("council", {})
        if (type(population) is not int or not 0 <= population <= (1200 if capital else 600)
                or type(prosperity) is not int or not 0 <= prosperity <= 100
                or type(capital) is not bool or (capital and population < 300)
                or not isinstance(seats, dict)
                or (not capital and seats)
                or (capital and (set(seats) != set(LEAGUES)
                                 or any(type(v) is not int or v < 0 for v in seats.values())
                                 or sum(seats.values()) != 100))):
            issues.append(f"invalid settlement charter: {uid}")
        if type(row.get("founding_fields_sown", False)) is not bool:
            issues.append(f"invalid founding sowing flag: {uid}")
        load = row.get("market_load", 0)
        if row.get("development", []) != []:
            from worldseed.systems.settlement_growth import valid_development
            if not valid_development(row["development"], uid):
                issues.append(f"invalid settlement development: {uid}")
        if type(load) is not int or not 0 <= load <= 24:
            issues.append(f"invalid market load: {uid}")
    from worldseed.systems.craft_projects import valid as valid_projects
    from worldseed.systems.pottery import valid as valid_expertise
    if not valid_expertise(raw):
        issues.append("invalid craft expertise or unfired vessel")
    from worldseed.systems.smithing import valid as valid_smith
    if not valid_smith(raw):
        issues.append("invalid smithing work")
    from worldseed.systems.charcoal import valid as valid_stacks
    if not valid_stacks(raw):
        issues.append("invalid charcoal stack")
    from worldseed.systems.kilns import valid as valid_kilns
    if not valid_kilns(raw):
        issues.append("invalid kiln loads")
    if not valid_projects(raw.get("player_unfinished_crafts", {})):
        issues.append("invalid unfinished crafting projects")
    from worldseed.systems.work_queue import valid_queue
    if not valid_queue(raw.get("player_work_queue", [])):
        issues.append("invalid player work queue")
    graves = raw.get("graves", {})
    if not isinstance(graves,dict):
        issues.append("invalid graves")
        graves = {}
    for key,record in graves.items():
        if not isinstance(record,dict) or record.get("grave_type")!="body":
            continue
        if (not isinstance(record.get("space_id",""),str)
                or any(type(record.get(field,0)) is not int for field in ("local_x","local_y"))
                or type(record.get("death_minute")) is not int
                or record["death_minute"] < 0 or key != "grave:"+str(record.get("person_uid",""))):
            issues.append(f"invalid body location: {key}")
    recovery = raw.get("combat_recovery", {})
    if (not isinstance(recovery, dict) or len(recovery)>128 or
            any(not isinstance(k, str) or type(v) is not int or v<0 for k,v in recovery.items())):
        issues.append("invalid combat recovery times")
    tempo = raw.get("tactical_tempo", 0)
    if type(tempo) is not int or not 0 <= tempo < 100 or not isinstance(raw.get("tactical_foe", ""), str):
        issues.append("invalid combat state")
    from worldseed.systems.assault_response import MAX_SUPPORT
    support = raw.get("tactical_support", [])
    primary = raw.get("tactical_foe", "")
    followers = raw.get("player_party", [])
    if (not isinstance(support,list) or len(support)>MAX_SUPPORT
            or support and (not isinstance(primary,str) or primary not in npcs)
            or any(not isinstance(uid,str) or uid not in npcs or uid==primary
                   or isinstance(followers,list) and uid in followers for uid in support)
            or len(support)!=len(set(support))):
        issues.append("invalid combat reinforcements")
    from worldseed.systems.trauma import valid_wounds
    from worldseed.systems import npc_metabolism
    if not valid_wounds(raw.get("player_wounds", []), 80):
        issues.append("invalid player wounds")
    from worldseed.systems.quick_equipment import valid_bindings
    from worldseed.systems.quick_equipment import valid_protection
    if not valid_protection(raw.get("protected_stacks", [])):
        issues.append("invalid protected stacks")
    if not valid_bindings(raw.get("player_quick_slots", {})):
        issues.append("invalid quick equipment")
    from worldseed.systems.gear_slots import valid_held_tool
    if not valid_held_tool(raw):
        issues.append("invalid held tool")
    from worldseed.systems.gear_appearance import valid_hand
    if not valid_hand(raw, player_inventory):
        issues.append("invalid hand equipment instance")
    from worldseed.systems.arrows import valid_selection
    if not valid_selection(raw.get("player_arrow", "")):
        issues.append("invalid arrow selection")
    equipment = raw.get("player_equipment", {})
    instances = raw.get("player_equipped_artifacts", {})
    if not isinstance(equipment,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in equipment.items()):
        issues.append("invalid player equipment")
    else:
        from worldseed.systems.gear_slots import PAIRS
        if any(key in equipment and set(pair).intersection(equipment) for key,pair in PAIRS.items()):
            issues.append("overlapping paired equipment")
    if (not isinstance(instances,dict) or any(not isinstance(uid,str) for uid in instances.values())
            or len(set(instances.values()))!=len(instances)):
        issues.append("invalid player equipment instances")
    parts = raw.get("player_body_parts", {})
    if not isinstance(parts, dict) or any(type(v) is not int or not 0 <= v <= 100 for v in parts.values()):
        issues.append("invalid player anatomy")
    from worldseed.systems.party import MAX_MEMBERS, ORDERS
    from worldseed.systems.martial_training import valid_forms
    roster = raw.get("player_party", [])
    target = raw.get("party_target", "")
    order = raw.get("party_order", "follow")
    if (not isinstance(roster, list) or len(roster) > MAX_MEMBERS
            or any(not isinstance(uid, str) or uid not in npcs for uid in roster)
            or len(set(roster)) != len(roster)):
        issues.append("invalid player party")
    if (not isinstance(order, str) or order not in ORDERS or not isinstance(target, str)
            or len(target) > 256 or order == "focus" and not target):
        issues.append("invalid party order")
    if not valid_forms(raw.get("combat_forms", {})):
        issues.append("invalid player combat forms")
    from worldseed.systems.beast_alarm import valid_memory
    for uid, row in npcs.items():
        memories = row.get("memories", [])
        if not isinstance(memories, list) or any(
                not valid_memory(m) for m in memories if isinstance(m, dict) and m.get("type") == "beast_alarm"):
            issues.append(f"invalid NPC beast alarm: {uid}")
        if not valid_forms(row.get("combat_forms", {})):
            issues.append(f"invalid NPC combat forms: {uid}")
        if not npc_metabolism.valid(row.get("metabolism", {})):
            issues.append(f"invalid NPC metabolism: {uid}")
        hour = row.get("last_trauma_hour", -1)
        if (type(hour) is not int or hour < -1 or not valid_wounds(row.get("wounds", []), 16)
                or any(type(row.get(k, 0)) is not int or not 0 <= row.get(k, 0) <= 100
                       for k in ("blood", "pain"))):
            issues.append(f"invalid NPC trauma: {uid}")
        if any(type(t.get("_route_failures", 1)) is not int or not 1 <= t.get("_route_failures", 1) <= 4
               for t in row.get("tasks", []) if isinstance(t, dict)):
            issues.append(f"invalid route retries: {uid}")
        if row.get("workshop_days", []) != []:
            from worldseed.systems.workshop_accounts import valid_workshop_days
            if not valid_workshop_days(row["workshop_days"]):
                issues.append(f"invalid workshop accounts: {uid}")
        portrait_version = row.get("portrait_version", 1)
        if type(portrait_version) is not int or portrait_version not in (1, 2):
            issues.append(f"invalid NPC portrait version: {uid}")
        sid = str(row.get("settlement_id", ""))
        if sid and sid not in settlements:
            issues.append(f"orphan NPC settlement: {uid}->{sid}")
        spouse = str(row.get("spouse_uid", ""))
        if spouse and spouse not in npcs:
            issues.append(f"orphan NPC spouse: {uid}->{spouse}")
        marriages = row.get("marriages", {})
        if not isinstance(marriages, dict) or any(
            partner == uid or partner not in npcs or type(date) is not int or date < -1
            for partner, date in marriages.items()
        ):
            issues.append(f"invalid NPC marriages: {uid}")
        if (any(type(row.get(key, -1)) is not int or row.get(key, -1) < -1
                for key in ("birth_minute", "estate_minute"))
                or (row.get("estate_minute", -1) >= 0 and row.get("alive", True))):
            issues.append(f"invalid NPC family dates: {uid}")
        for child in row.get("children", []) or []:
            if child not in npcs:
                issues.append(f"orphan NPC child: {uid}->{child}")
        for parent in row.get("parents", []) or []:
            if parent not in npcs:
                issues.append(f"orphan NPC parent: {uid}->{parent}")
        if int(row.get("wealth", 0)) < 0:
            issues.append(f"negative NPC wealth: {uid}")
        if int(row.get("hp", 0)) < 0:
            issues.append(f"negative NPC hp: {uid}")
        inventory = row.get("inventory", {})
        valid_inventory = isinstance(inventory, dict) and all(
            isinstance(iid, str) and ":" in iid and not any(c.isspace() for c in iid)
            and type(qty) is int and qty >= 0
            for iid, qty in inventory.items()
        )
        if not valid_inventory:
            issues.append(f"invalid NPC inventory: {uid}")
        if type(row.get("outfitted", 0)) is not int or row.get("outfitted", 0) not in (0, 1, 2):
            issues.append(f"invalid NPC outfit stage: {uid}")
        equipment = row.get("equipment", {})
        if not isinstance(equipment, dict) or any(
            slot not in EQUIPMENT_SLOTS
            or not isinstance(iid, str)
            for slot, iid in (equipment.items() if isinstance(equipment, dict) else ())
        ):
            issues.append(f"invalid NPC equipment: {uid}")
        elif valid_inventory and any(
            int(inventory.get(iid, 0)) < count for iid, count in Counter(equipment.values()).items()
        ):
            issues.append(f"NPC equipment exceeds carried inventory: {uid}")

    carried_deliveries = Counter()
    for uid, row in _table(raw, 'household_deliveries').items():
        physical = row.get('physical_cargo', False)
        if type(physical) is not bool:
            issues.append(f'invalid household cargo mode: {uid}')
        if physical and row.get('status') == 'carried':
            quantity = row.get('quantity', 0)
            if type(quantity) is not int or quantity < 0:
                issues.append(f'invalid household cargo quantity: {uid}')
            else:
                carried_deliveries[(row.get('carrier_uid', ''), row.get('item_id', ''))] += quantity
    for (carrier, item), quantity in carried_deliveries.items():
        inventory = npcs.get(carrier, {}).get('inventory', {})
        if not isinstance(inventory, dict) or not isinstance(inventory.get(item, 0), int) or inventory.get(item, 0) < quantity:
            issues.append(f'household delivery exceeds carried inventory: {carrier}:{item}')

    outbound = Counter()
    for uid, row in routes.items():
        origin = str(row.get("origin", "")); dest = str(row.get("destination", ""))
        if origin not in settlements:
            issues.append(f"orphan route origin: {uid}->{origin}")
        if dest not in settlements:
            issues.append(f"orphan route destination: {uid}->{dest}")
        danger = int(row.get("danger", 0))
        if not 0 <= danger <= 100:
            issues.append(f"route danger out of bounds: {uid}")
        if int(row.get("capacity", 0)) < 0:
            issues.append(f"negative route capacity: {uid}")
        outbound[origin] += 1
    for origin, count in outbound.items():
        if count > 6:
            issues.append(f"trade graph exceeds partner budget: {origin} has {count}")

    from worldseed.systems.cargo_state import cargo_errors
    issues.extend(cargo_errors(raw))
    from worldseed.systems.taverns import stay_errors
    issues.extend(stay_errors(raw))
    from worldseed.systems.fleet_state import valid_fleet
    if not valid_fleet(raw):
        issues.append("invalid merchant fleet or ship manifest")
    from worldseed.persistence.caravans import caravan_issues
    from worldseed.systems.caravan_order_state import valid_contracts
    if not valid_contracts(raw):
        issues.append("invalid guild treasury or freight order")
    for uid, row in caravans.items():
        if str(row.get("origin", "")) not in settlements:
            issues.append(f"orphan caravan origin: {uid}")
        if str(row.get("destination", "")) not in settlements:
            issues.append(f"orphan caravan destination: {uid}")
        route = str(row.get("route_id", ""))
        if route and route not in routes:
            # Completed historical logistics may outlive a route until pruning;
            # only traveling caravans require a live route contract.
            if row.get("status") == "traveling":
                issues.append(f"traveling caravan missing route: {uid}->{route}")
        issues.extend(caravan_issues(uid,row,settlements,routes))

    for uid, row in migrations.items():
        if str(row.get("origin", "")) not in settlements:
            issues.append(f"orphan migration origin: {uid}")
        if str(row.get("destination", "")) not in settlements:
            issues.append(f"orphan migration destination: {uid}")
        if int(row.get("count", 0)) < 0:
            issues.append(f"negative migration count: {uid}")

    for uid, row in properties.items():
        registered = row.get("registered_minute", -1)
        events = row.get("premises_events", [])
        if type(registered) is not int or registered < -1:
            issues.append(f"invalid property registration: {uid}")
        if (not isinstance(events, list) or len(events) > 4 or (events and registered == -1)
                or any(not isinstance(e, list) or len(e) != 2 or type(e[0]) is not int or e[0] < 0
                       or e[1] not in ("deposit", "withdraw", "damage", "repair", "sale", "succession")
                       for e in events)):
            issues.append(f"invalid property activity: {uid}")
        for key in ("rent_balance", "leased_until"):
            amount = row.get(key, 0)
            if type(amount) is not int or amount < 0:
                issues.append(f"invalid property {key}: {uid}")
        if row.get("rent_balance") and row.get("owner_uid") != "player":
            issues.append(f"rent balance owed to non-player: {uid}")
        sid = str(row.get("settlement_id", ""))
        if sid and sid not in settlements:
            issues.append(f"orphan property settlement: {uid}->{sid}")
        condition = int(row.get("condition", 0))
        if not 0 <= condition <= 100:
            issues.append(f"property condition out of bounds: {uid}")
        for occupant in row.get("occupants", []) or []:
            if occupant not in npcs:
                issues.append(f"orphan property occupant: {uid}->{occupant}")

    from worldseed.systems.pump_state import pump_errors
    issues.extend(pump_errors(raw))

    for uid, row in _table(raw, "channels").items():
        if (type(row.get("x")) is not int or type(row.get("y")) is not int
                or uid != f"{row.get('x')},{row.get('y')},0" or uid in _table(raw, "crops")
                or any(type(row.get(key)) is not int or not 0 <= row[key] <= limit
                       for key, limit in (("bed", 65535), ("intake", 15), ("water", 100)))):
            issues.append(f"invalid irrigation channel: {uid}")
    for uid, row in _table(raw, "crops").items():
        issuer, until = row.get("harvest_issuer", ""), row.get("harvest_until", 0)
        if (type(row.get("player_sown", False)) is not bool or type(until) is not int or until < 0
                or not isinstance(issuer, str) or len(issuer)>256 or bool(issuer) != bool(until)):
            issues.append(f"invalid crop harvest rights: {uid}")
        for key, limit in (("weeds", 100), ("vermin", 20)):
            value = row.get(key, 0)
            if type(value) is not int or not 0 <= value <= limit:
                issues.append(f"crop {key} out of bounds: {uid}")
    for uid, row in _table(raw, "creatures").items():
        product_day = row.get("last_product_day", -1)
        if type(product_day) is not int or product_day < -1:
            issues.append(f"invalid livestock product day: {uid}")

    for uid, row in _table(raw, "soils").items():
        water = row.get("root_water", 0)
        if type(water) is not int or not 0 <= water <= 60:
            issues.append(f"soil water reserve out of bounds: {uid}")
        deep, capacity = row.get("subsoil_water", 0), row.get("subsoil_capacity", 0)
        if type(deep) is not int or type(capacity) is not int or not 0 <= deep <= capacity <= 240:
            issues.append(f"soil deep water reserve out of bounds: {uid}")

    for uid, row in cohorts.items():
        habitat = row.get("habitat", -1)
        if type(habitat) is not int or not -1 <= habitat <= 100:
            issues.append(f"cohort habitat out of bounds: {uid}")
        for key in ("birth_remainder", "death_remainder"):
            remainder = row.get(key, 0)
            if type(remainder) is not int or not 0 <= remainder < 1000:
                issues.append(f"cohort {key} out of bounds: {uid}")
        if int(row.get("count", 0)) < 0:
            issues.append(f"negative cohort: {uid}")
        for key in ("mean_health", "stored_energy", "disease"):
            value = int(row.get(key, 0))
            if value < 0:
                issues.append(f"negative cohort {key}: {uid}")

    for uid, row in offices.items():
        faction = str(row.get("faction_id", "")); holder = str(row.get("holder_uid", ""))
        if faction not in factions:
            issues.append(f"orphan office faction: {uid}->{faction}")
        if holder and holder not in npcs:
            issues.append(f"orphan office holder: {uid}->{holder}")

    for uid, row in dynasties.items():
        faction = str(row.get("faction_id", "")); founder = str(row.get("founder_uid", ""))
        if faction and faction not in factions:
            issues.append(f"orphan dynasty faction: {uid}->{faction}")
        if founder and founder not in npcs:
            issues.append(f"orphan dynasty founder: {uid}->{founder}")

    for uid, row in claims.items():
        claimant = str(row.get("claimant_id", ""))
        if claimant and claimant not in factions:
            issues.append(f"orphan claim claimant: {uid}->{claimant}")
        if row.get("target_type") == "settlement" and str(row.get("target_id", "")) not in settlements:
            issues.append(f"orphan settlement claim target: {uid}")

    known_sites = raw.get("discovered_sites", [])
    discovered_sites = {s for s in known_sites if isinstance(s, str)} if isinstance(known_sites, list) else set()
    for uid, row in monuments.items():
        if not isinstance(row.get("placement_pending", False), bool):
            issues.append(f"invalid claim monument placement_pending: {uid}")
        if row.get("placement_pending") and (row.get("discovered_by") or uid in discovered_sites):
            issues.append(f"unplaced claim monument already discovered: {uid}")
        for key in ("integrity", "garrison_strength", "supply_level", "capture_progress"):
            if not 0 <= int(row.get(key, 0)) <= 100:
                issues.append(f"claim monument {key} out of bounds: {uid}")
        controller = str(row.get("controller_faction_id", ""))
        claimant = str(row.get("claimant_faction_id", ""))
        if controller and controller not in factions:
            issues.append(f"orphan claim monument controller: {uid}->{controller}")
        if claimant and claimant not in factions:
            issues.append(f"orphan claim monument claimant: {uid}->{claimant}")
        if int(row.get("max_reach", 0)) not in range(1, 9):
            issues.append(f"claim monument reach out of bounds: {uid}")

    for token, row in territory.items():
        try:
            rx, ry = str(token).split(",", 1); int(rx); int(ry)
        except Exception:
            issues.append(f"invalid territory region key: {token!r}")
        for key in ("control_strength", "rival_strength"):
            if not 0 <= int(row.get(key, 0)) <= 100:
                issues.append(f"territory {key} out of bounds: {token}")
        for key in ("controller_faction_id", "rival_faction_id"):
            faction = str(row.get(key, ""))
            if faction and faction not in factions:
                issues.append(f"orphan territory faction: {token}->{faction}")

    for uid, row in libraries.items():
        sid = str(row.get("settlement_id", ""))
        if sid not in settlements:
            issues.append(f"orphan library settlement: {uid}->{sid}")
        for book_uid in row.get("book_uids", []) or []:
            if book_uid not in books:
                issues.append(f"orphan library book: {uid}->{book_uid}")

    for uid, row in schools.items():
        if str(row.get("settlement_id", "")) not in settlements:
            issues.append(f"orphan school settlement: {uid}")
        for member in row.get("member_uids", []) or []:
            if member not in npcs:
                issues.append(f"orphan school member: {uid}->{member}")

    for uid, row in institutions.items():
        if str(row.get("settlement_id", "")) not in settlements:
            issues.append(f"orphan religious institution settlement: {uid}")
        rel = str(row.get("religion_id", ""))
        if rel and rel not in religions:
            issues.append(f"orphan religious institution religion: {uid}->{rel}")
        for priest in row.get("priest_uids", []) or []:
            if priest not in npcs:
                issues.append(f"orphan priest: {uid}->{priest}")


    for uid, row in diseases.items():
        sid=str(row.get("settlement_id", ""))
        if sid and sid not in settlements:
            issues.append(f"orphan disease settlement: {uid}->{sid}")
        infected=int(row.get("infected",0));recovered=int(row.get("recovered",0));deaths=int(row.get("deaths",0));immune=int(row.get("immune",0))
        if min(infected,recovered,deaths,immune)<0:
            issues.append(f"negative disease count: {uid}")
        if not 0<=int(row.get("severity",0))<=100:
            issues.append(f"disease severity out of bounds: {uid}")
        if not 0<=int(row.get("contagiousness",0))<=100:
            issues.append(f"disease contagiousness out of bounds: {uid}")

    player_infections=set(raw.get("player_infections",[]) or [])
    for uid,row in infections.items():
        host_type=str(row.get("host_type",""));host_id=str(row.get("host_id",""))
        if host_type=="npc" and host_id not in npcs:
            issues.append(f"orphan infection NPC host: {uid}->{host_id}")
        if host_type=="player" and uid not in player_infections and str(row.get("stage",""))!="recovered":
            issues.append(f"active player infection not referenced by player: {uid}")
        if int(row.get("severity",0))<0 or int(row.get("viral_load",0))<0:
            issues.append(f"negative infection metric: {uid}")

    for uid,row in npcs.items():
        for inf in row.get("infections",[]) or []:
            if inf not in infections:
                issues.append(f"orphan NPC infection: {uid}->{inf}")

    for uid,row in caravans.items():
        if any(int(v)<0 for v in (row.get("pathogen_load",{}) or {}).values()):
            issues.append(f"negative caravan pathogen load: {uid}")
    for uid,row in migrations.items():
        if any(int(v)<0 for v in (row.get("pathogen_load",{}) or {}).values()):
            issues.append(f"negative migration pathogen load: {uid}")

    history = raw.get("history", []) or []
    event_ids = [str(e.get("uid", "")) for e in history if isinstance(e, dict)]
    if len(event_ids) != len(set(event_ids)):
        issues.append("duplicate live history event id")
    archive = raw.get("history_archive", {}) or {}
    for key, row in archive.items():
        if int((row or {}).get("count", 0)) < 0:
            issues.append(f"negative history archive count: {key}")

    for token in raw.get("realized_regions", []) or []:
        try:
            x, y = str(token).split(",", 1); int(x); int(y)
        except Exception:
            issues.append(f"invalid realized region key: {token!r}")

    return sorted(set(issues))
