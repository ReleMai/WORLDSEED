"""Direction-aware indoor silhouettes. The simulation owns every footprint."""
from functools import lru_cache
from pathlib import Path

from worldseed.systems.interior_furnishing import furniture_base_piece
from worldseed.systems.trade_interiors import orientation

ROOT = Path(__file__).resolve().parents[1]/"assets"/"sprites"/"interiors"/"skydive"
NAMES = frozenset(("chair small_table house_chest millstone cupboard market_stall flour_sacks "
                   "butcher_hooks cloth_roll yarn_basket bench writing_desk feast_table "
                   "large_table stove lamp_stand washbasin bunk_bed loom weapon_rack "
                   "armor_rack cutting_board hearth pantry hamper mayor_desk "
                   "doorway door_closed door_latched").split())


def kind(piece_id,uid):
    from .fixture_art import NEW_FITTINGS
    prop = piece_id.removeprefix("core:").removesuffix("_piece")
    if prop in NEW_FITTINGS:
        return prop
    override = {"core:house_hearth_piece":"hearth", "core:frontier_mayoral_manor":"mayor_desk",
                "core:oak_dresser_piece":"pantry", "core:wicker_hamper_piece":"hamper"}
    if piece_id in override:
        return override[piece_id]
    role = uid.rsplit(":",1)[-1]
    if role in ("weapon_rack","armor_rack"):
        return role
    base = furniture_base_piece(piece_id).removeprefix("core:").removesuffix("_piece")
    if piece_id == "core:corner_settee_piece":
        return ""  # Keep the angled silhouette of the upholstered seat.
    if base == "bakery_oven":
        return "stove"
    return base if base in NAMES else ""


@lru_cache(maxsize=96)
def frame(pg, name, index):
    from .fixture_art import NEW_FITTINGS, workshop_plate
    if name in NEW_FITTINGS:
        return workshop_plate(pg,name)
    if name not in NAMES:
        return None
    sheet = _sheet(pg,name)
    if sheet is None:
        return None
    width,height = sheet.get_size()
    if width not in (height,4*height):
        raise ValueError("Invalid furniture sheet "+name)
    cell = sheet.subsurface(((index%4)*height if width>height else 0,0,height,height))
    bounds = cell.get_bounding_rect(min_alpha=16)
    return cell.subsurface(bounds).copy() if bounds.width and bounds.height else None


@lru_cache(maxsize=32)
def _sheet(pg, name):
    path = ROOT/(name+".png")
    return pg.image.load(str(path)) if path.is_file() else None


@lru_cache(maxsize=96)
def texture(pg, name, index):
    image = frame(pg,name,index)
    if image is None:
        return None
    return f"core:trade_furniture:{name}:{index}",1,pg.image.tobytes(image,"RGBA"),*image.get_size()
