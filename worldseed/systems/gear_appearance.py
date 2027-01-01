"""Read the working material of the actual piece selected for a hand or tool."""
from .gear_traits import is_gear


def selection_stat(item):
    if item.category == "tool":
        return "tool_percent"
    return "damage_percent" if item.weapon_damage else "armor_percent"


def forget(state, piece):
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
    if index is None or piece.owner in ("destroyed", "consumed"):
        return
    item = registry.items.get(piece.base_item)
    if is_gear(item):
        index.setdefault((piece.owner, piece.base_item), {})[piece.uid] = selection_stat(item)


def rebuild(state, registry):
    state._gear_index.clear()
    for piece in state.artifacts.values():
        track(state, registry, piece)


def piece_for(state, iid, owner="player", *, carried=False):
    """Match best_owned even when wear changes the leading piece of a mixed stack."""
    from .artifacts import ArtifactSystem
    if not iid:
        return None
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
