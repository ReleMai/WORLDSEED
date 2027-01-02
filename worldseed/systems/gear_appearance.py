"""Read the working material of the actual piece selected for a hand or tool."""
from .gear_traits import is_gear
from .gear_slots import selected_implement


# Unmarked units share catalog stats. Selecting one must not roll new gear or
# silently inherit a crafted sibling's bonuses. An empty selection means auto.
UNMARKED = 'unmarked'


def selection_stat(item):
    if item.category == "tool":
        return "tool_percent"
    return "damage_percent" if item.weapon_damage else "armor_percent"


def forget(state, piece):
    if getattr(state, 'player_hand_artifact', '') == piece.uid:
        state.player_hand_artifact = ''
    index = getattr(state, "_gear_index", None)
    if not index:
        return
    key = piece.owner, piece.base_item
    bucket = index.get(key)
    if bucket:
        bucket.pop(piece.uid, None)
        if not bucket:
            del index[key]


def track(state, registry, piece):
    index = getattr(state, "_gear_index", None)
    if index is None or piece.owner == "consumed":
        return
    if piece.owner == "destroyed":
        from .smith_repair import broken
        if not broken(piece):
            return
    item = registry.items.get(piece.base_item)
    if is_gear(item):
        index.setdefault((piece.owner, piece.base_item), {})[piece.uid] = selection_stat(item)


def rebuild(state, registry):
    state._gear_index.clear()
    for piece in state.artifacts.values():
        track(state, registry, piece)


def hand_pieces(state, iid):
    """Individual units still in the pack, ranked as in automatic selection."""
    from .artifacts import ArtifactSystem
    bucket = getattr(state, '_gear_index', {}).get(('player', iid), {})
    worn = getattr(state, 'player_equipped_artifacts', {}).values()
    rows = (a for uid in bucket if uid not in worn and (a := state.artifacts.get(uid))
            and a.owner == 'player' and a.base_item == iid)
    return sorted(rows, key=lambda a: ArtifactSystem.rank(a, bucket[a.uid]), reverse=True)


def _usable_unit(state, iid, uid):
    a = state.artifacts.get(uid)
    if (a and a.owner == 'player' and a.base_item == iid and a.condition > 0
            and uid not in state.player_equipped_artifacts.values()):
        return a


def can_select(state, inv, iid, uid):
    """Check a picker request against current ownership, not its preview."""
    if not isinstance(uid, str) or not iid or not inv or inv.count(iid) <= 0:
        return False
    if uid == UNMARKED:
        return inv.count(iid) > len(state._gear_index.get(('player', iid), {}))
    return _usable_unit(state, iid, uid) is not None


def reconcile_hand(state, inv):
    """Keep the normal best-of-stack fallback after losing a chosen unit."""
    uid = state.player_hand_artifact
    if uid and not can_select(state, inv, selected_implement(state), uid):
        state.player_hand_artifact = ''


def valid_hand(raw, inventory=None):
    """Older saves only record the base item and keep automatic selection."""
    uid = raw.get('player_hand_artifact', '')
    if uid == '':
        return True
    iid = raw.get('player_readied_weapon') or raw.get('player_held_tool')
    records = raw.get('artifacts', {})
    worn = raw.get('player_equipped_artifacts', {})
    if (not isinstance(uid, str) or not isinstance(iid, str) or ':' not in iid
            or not isinstance(records, dict) or not isinstance(worn, dict)
            or uid in worn.values()):
        return False
    count = inventory.get(iid) if isinstance(inventory, dict) else None
    if inventory is not None and (type(count) is not int or count <= 0):
        return False
    if uid == UNMARKED:
        return inventory is None or count > sum(
            isinstance(a, dict) and a.get('owner') == 'player' and a.get('base_item') == iid
            and key not in worn.values() for key, a in records.items())
    a = records.get(uid)
    return (isinstance(a, dict) and a.get('uid') == uid and a.get('base_item') == iid
            and a.get('owner') == 'player' and type(a.get('condition')) is int and a['condition'] > 0)


def piece_for(state, iid, owner="player", *, carried=False):
    """Match best_owned even when wear changes the leading piece of a mixed stack."""
    from .artifacts import ArtifactSystem
    if not iid:
        return None
    if owner == 'player' and iid == selected_implement(state):
        uid = getattr(state, 'player_hand_artifact', '')
        if uid == UNMARKED:
            return None
        if uid and (selected := _usable_unit(state, iid, uid)):
            return selected
    bucket = getattr(state, "_gear_index", {}).get((owner, iid))
    if not bucket:
        return None
    # Hands reference pack items. Worn shields have been removed from the pack.
    worn = state.player_equipped_artifacts.values() if carried and owner == 'player' else ()
    candidates = (a for uid in bucket if uid not in worn and (a := state.artifacts.get(uid))
                  and a.owner == owner and a.condition > 0 and a.base_item == iid)
    return max(candidates, key=lambda a: ArtifactSystem.rank(a, bucket[a.uid]), default=None)


def material_for(state, iid, owner="player"):
    best = piece_for(state, iid, owner)
    return best.material if best else ""


def worn_piece(state, slot, iid):
    if slot == 'hand':
        return piece_for(state, iid)
    uid = getattr(state, 'player_equipped_artifacts', {}).get(slot)
    piece = getattr(state, 'artifacts', {}).get(uid)
    if piece and piece.owner == 'player' and piece.base_item == iid:
        return piece
