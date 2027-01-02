"""One immutable, equipped appearance shared by creation and both renderers."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

from worldseed.systems.appearance import APPEARANCE_COLORS, default_appearance
from worldseed.systems.gear_appearance import material_for, worn_piece
from .portraits import face_source, portrait_catalog, portrait_spec
from .actor_poses import Pose, posture
from .uniforms import Uniform, outfit


@dataclass(frozen=True, slots=True)
class CharacterLook:
    sex: str
    skin: tuple[int, int, int]
    hair: str
    hair_color: tuple[int, int, int]
    eyes: tuple[int, int, int]
    tunic: tuple[int, int, int]
    gear: tuple[tuple[str, str], ...] = ()
    pose: Pose = Pose()
    base_layer: bool = False
    uniform: Uniform | None = None
    facial_hair: str = 'none'
    scar: str = 'none'
    clothes: str = ''
    player: bool = False
    resident: bool = False
    proportions: tuple[int,int] = (96,96)
    cargo: str = ""
    watch_torch: bool = False
    dune_mail: bool = False
    finishes: tuple[tuple[str, str], ...] = ()

    def material(self, slot='hand'):
        if slot == 'hand' and self.pose.implement:
            # The tool used by a job may differ from the weapon in the snapshot.
            if self.pose.material or self.pose.implement != dict(self.gear).get('hand'):
                return self.pose.material
        if not self.finishes:
            return ''
        return next((m for s, m in self.finishes if s == slot), '')


def gear_finishes(state, gear, owner='player'):
    """Only visible items affect sprite reuse. Never key a cache on mutable gear."""
    if not getattr(state, 'artifacts', None):
        return ()
    finishes = []
    for slot, iid in gear:
        if owner == 'player' and slot not in ('hand', 'sidearm'):
            # A better matching item in the pack must never tint a worn piece.
            piece = worn_piece(state, slot, iid)
            if piece and piece.condition > 0 and piece.material:
                finishes.append((slot, piece.material))
            continue
        if material := material_for(state, iid, owner):
            finishes.append((slot, material))
    return tuple(finishes)


def _equipment(equipment, weapon=None):
    # Copy visible slots only. No inventories or mutable state enter a frame.
    from worldseed.systems.gear_slots import SLOTS
    slots = ("head", "body", "hands", "legs", "offhand", "hand") + tuple(s for s in SLOTS if s not in ("head","body","hand","offhand"))
    return tuple((key, value) for key in slots
                 if (value := (weapon if weapon and key == "hand" else equipment.get(key))))


def custom_look(sex, appearance, equipment=None, weapon=None, *, base_layer=False):
    colors = APPEARANCE_COLORS
    # An omitted preview kit is distinct from an explicitly empty live kit.
    if equipment is None and not base_layer:
        from worldseed.systems.appearance import starting_gear
        equipment = starting_gear("village")
    return CharacterLook(sex, colors[appearance["skin"]], appearance["hair"],
                         colors[appearance["hair_color"]], colors[appearance["eyes"]],
                         colors[appearance["tunic"]], _equipment(equipment or {}, weapon),
                         base_layer=base_layer, facial_hair=appearance.get("facial_hair", "none"),
                         scar=appearance.get("scar", "none"), clothes=appearance.get("clothes", ""), player=True)


def player_look(state, *, activity='', minute=None):
    from worldseed.systems import night_start
    from worldseed.systems.gear_slots import in_hand
    appearance = getattr(state, "player_appearance", None)
    base = custom_look(getattr(state, "player_sex", "male"),
                       appearance or default_appearance(getattr(state, "player_sprite_index", 0)),
                       getattr(state, "player_equipment", {}), in_hand(state),
                       base_layer=getattr(state, "player_origin", "") == night_start.ORIGIN)
    from worldseed.systems.cargo_state import held
    load = held(state)
    body = getattr(state,"carried_carcass",None)
    cargo = load.kind if load else "body:"+body.species_id if body else ""
    return replace(base, cargo=cargo, uniform=outfit(state), finishes=gear_finishes(state, base.gear),
                   pose=posture(state, getattr(state, "clock_minute", 0) if minute is None else minute,
                                      player=True, activity=activity))


@lru_cache(maxsize=2)
def _catalog(version):
    return portrait_catalog(version)


@lru_cache(maxsize=512)
def _npc_base(seed, uid, sex, age, version):
    # Derive the map sprite from the SAME pinned face seen in conversation.
    spec = portrait_spec(seed, uid, sex, age, version=version)
    catalog = _catalog(version)
    palettes = catalog["palettes"]
    # Keep the resident's silhouette tied to the version-pinned face.
    head = catalog["parts"]["head"][spec.head]
    width = min(96, max(85, 92 + 2*(head['width']-14)))
    height = min(96, max(87, 92 + 2*(head['height']-17)))

    def color(part):
        key = getattr(spec, part + "_palette")
        return tuple(palettes[part][key]["colors"][0 if part == "eye" else 1])

    hair = catalog["parts"]["hair"][spec.hair]["style"]
    styles = {
        "afro": "high_curls", "curls": "coils", "high_ponytail": "topknot",
        "tied": "topknot", "bun": "braided_bun", "wavy_bob": "bob", "shag": "bob",
        "side_braid": "braid", "double_braid": "twin_braids",
        "buzz": "crop", "pixie": "crop", "ringlets": "waves",
        "cornrows": "crown_braid", "mohawk": "crest", "half_up": "topknot",
        "fringe": "bob", "parted": "swept",
    }
    scar = {"core:scar_cheek":"cheek", "core:scar_brow":"brow", "core:scar_nose":"nose_bridge"}
    return CharacterLook(sex, color("skin"), styles.get(hair, hair),
                         (195, 196, 182) if spec.age_stage == "elder" else color("hair"),
                         color("eye"), color("cloth"),facial_hair=catalog["parts"]["facial_hair"][spec.facial_hair]["style"],
                         scar=scar.get(spec.markings,"none"),resident=True,proportions=(width,height))


def npc_look(sim, npc, uid, *, activity=''):
    from .work_motion import npc_posture
    seed, captain = face_source(sim,npc,uid)
    base = captain[1] if captain else _npc_base(seed, uid, getattr(npc, "sex", "male"),
                     getattr(npc, "age", 30), getattr(npc, "portrait_version", 1))
    minute = getattr(getattr(sim, "clock", None), "minute", 0)
    pose = posture(npc, minute, activity=activity)
    state = getattr(sim,"state",None)
    if pose.action != 'dead' and getattr(state, 'combat_recovery', {}).get(uid, 0) > minute:
        pose = replace(pose, action='downed')
    pose = npc_posture(sim, npc, pose, activity, minute)
    equipment = getattr(npc,"equipment",{})
    gear = _equipment(equipment)
    if sidearm := equipment.get("sidearm"):
        if (pose.action in ("guard","spear_thrust","knife_stab","axe_swing","strike") or uid==getattr(state,"tactical_foe",None)
                or uid in getattr(state,"tactical_support",())):
            gear = _equipment(equipment, sidearm)
        else:
            gear += (("sidearm",sidearm),)
    cargo = ""
    if getattr(state, "cargo", None) and (getattr(npc, "occupation", "") == "dock_porter"
            or any(t.get("shipment_uid") for t in getattr(npc, "tasks", ()))):
        from worldseed.systems.cargo_state import loads
        carried = loads(state, npc.uid)
        if carried:
            cargo = carried[0].kind
            gear = tuple(g for g in gear if g[0] not in {"hand", "offhand"})
    from worldseed.systems.watch_duty import carries_torch
    watch = bool(not cargo and getattr(npc,'alive',False) and uid not in getattr(state,'interior_actors',{})
                 and carries_torch(npc,minute))
    if watch:
        gear = tuple(g for g in gear if g[0] != 'offhand')
    uniform = outfit(state,npc)
    cloth = uniform.body if uniform and uniform.cut in ("tapster","doctor","nurse") else base.tunic
    return replace(base, uniform=uniform, tunic=cloth, gear=gear, pose=pose, player=False, cargo=cargo,
                   finishes=gear_finishes(state, gear, uid),
                   watch_torch=watch, dune_mail=bool(getattr(npc, 'backstory', {}).get('dune_mail')))


def character_surface(pg, sex, appearance, equipment=None, *, base_layer=False):
    """128×192 creation preview. Keep the cached master read-only."""
    surface = model_surface(pg, custom_look(sex, appearance, equipment, base_layer=base_layer))
    # Keep long weapons inside the portrait without stretching the model.
    bounds=surface.get_bounding_rect()
    margin=min(16,bounds.left,96-bounds.right)
    width=96-2*margin
    height=round(96*128/width)
    portrait=pg.transform.scale(surface.subsurface((margin,0,width,96)),(128,height))
    if height==192:
        return portrait
    preview=pg.Surface((128,192),pg.SRCALPHA)
    preview.blit(portrait,(0,192-height))
    return preview


@lru_cache(maxsize=4)
def _torch(pg):
    from worldseed.config import PACKAGE_ROOT
    return pg.image.load(str(PACKAGE_ROOT/'assets/sprites/ui/watch_torch.png'))


def _carry_flame(pg, figure):
    from .character_tailoring import fingers
    side = -1 if figure.x >= 0 else 1
    grip = figure.grips.get(side)
    if grip:
        # An upright flame stays vertical in every view. The rig supplies the
        # actual wrist location, including step and facing adjustments.
        figure.image.blit(_torch(pg),(grip[0]-16,grip[1]-35))
        fingers(figure,grip)
        return grip[0], grip[1]-24


def model_surface(pg, look, height=96):
    return model_with_flame(pg, look, height)[0]


@lru_cache(maxsize=96)
def model_with_flame(pg, look, height=96):
    """Pixel art anchored at the boots, with bounded reuse for local crowds."""
    from .character_rig import articulated
    from .fall_motion import SECONDS
    wick = None
    if look.pose.action in SECONDS and (look.cargo or look.watch_torch):
        look = replace(look, cargo='', watch_torch=False)
    if look.player or look.resident:
        from .player_rig import PlayerFigure
        figure = PlayerFigure(pg, look)
        master = figure.draw()
        if look.cargo and figure.y >= 0 and look.pose.action not in ("dead", "downed", "sleep"):
            from .freight_art import carry
            carry(figure, look.cargo)
        if look.resident:
            from .work_effects import contact
            contact(pg, master, look.pose)
        if look.watch_torch and look.pose.action not in ('dead','downed','sleep'):
            wick = _carry_flame(pg,figure)
        if look.resident and look.proportions != (96,96):
            fitted = pg.transform.scale(master,look.proportions)
            master = pg.Surface((96,96),pg.SRCALPHA)
            rect = fitted.get_rect(midbottom=(48,96))
            master.blit(fitted,rect)
            if wick:
                wick = rect.x+wick[0]*rect.w/96, rect.y+wick[1]*rect.h/96
    else:
        master = articulated(pg, look)
    if height != 96:
        height = min(384, max(1, height))
        scale = pg.transform.scale if height >= 96 else pg.transform.smoothscale
        master = scale(master, (height, height))
    return master, (wick[0]/96,wick[1]/96) if wick else None
