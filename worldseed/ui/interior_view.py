"""Observational continuous-space interior presentation.

The transform uses fixed-point simulation coordinates. Texture repetition is
only decoration: it does not supply furniture positions or collision cells.
"""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.entities.components import Vitals


@dataclass(frozen=True, slots=True)
class InteriorCamera:
    left: float
    top: float
    scale: float
    screen_x: int
    screen_y: int
    y_scale: float = 0.

    def to_screen(self, x: int, y: int) -> tuple[int, int]:
        return (round(self.screen_x + (x - self.left) * self.scale),
                round(self.screen_y + (y - self.top) * (self.y_scale or self.scale)))

    def to_units(self, x: int, y: int) -> tuple[int, int]:
        return (round(self.left + (x - self.screen_x) / self.scale),
                round(self.top + (y - self.screen_y) / (self.y_scale or self.scale)))


def pointer_units(term, point) -> tuple[int, int] | None:
    """Convert a pointer report without snapping or consulting world terrain."""
    ctx = getattr(term, '_interior_context', None)
    if ctx and ctx['used'].collidepoint(point):
        if ctx.get('arrival'):
            point=ctx['arrival'].inverse(point)
        x, y = ctx['camera'].to_units(*point)
        if 0 <= x < ctx['plan'].width and 0 <= y < ctx['plan'].height:
            return x, y
    return None


def pointer_object(term, point):
    """Select the painted object, not the grid or the furniture's tiny base.

    Render-only silhouettes resolve to stable IDs. Commands still validate the
    real collision footprint, distance and intervening walls.
    """
    ctx = getattr(term, '_interior_context', None)
    if not ctx or not ctx['used'].collidepoint(point):
        return None
    if 'scene' in ctx:
        from .room_targets import hit
        return hit(ctx,ctx['arrival'].inverse(point) if ctx.get('arrival') else point)
    for region in reversed(ctx.get('object_regions', ())):
        base, art = region['base'], region['rect']
        actor = region['kind'] in ('npc','body')
        if not actor and base.collidepoint(point):
            return region
        if art.collidepoint(point):
            mask = region.get('mask')
            if mask is None or mask.get_at((point[0] - art.x, point[1] - art.y)):
                return region
        # Small cutouts remain selectable at zoom-out without broad invisible
        # targets masking an adjacent object or a wall.
        if not actor and (art.width < 18 or art.height < 18):
            if art.inflate(6, 6).collidepoint(point):
                return region
    return None


def refresh_hover(term, *, update_display: bool = True) -> None:
    ctx = getattr(term, '_interior_context', None)
    if not ctx or term._input_mode != 'world' or ctx.get('arrival'):
        return
    point = pointer_units(term, term._last_mouse)
    region = pointer_object(term, term._last_mouse)
    furniture = region['object'] if region else None
    uid = region['uid'] if region else None
    if uid == ctx.get('hover_uid'):
        return
    used = ctx['used']
    # GPU snapshots contain transparent world pixels. Alpha-blitting that
    # snapshot alone cannot erase an earlier hover outline or tooltip.
    term.screen.fill((0, 0, 0, 0), used)
    term.screen.blit(ctx['snapshot'], used.topleft)
    ctx['hover_uid'] = uid
    if furniture:
        rect = region['rect'] if 'draw' in region else region['rect'].union(region['base'])
        old_clip = term.screen.get_clip()
        term.screen.set_clip(used)
        try:
            term.pg.draw.rect(term.screen, term._theme['accent'], rect, 2, border_radius=3)
            if region['kind'] in ('npc','body'):
                sim = ctx['sim']
                person = sim.state.npcs.get(uid)
                name = person.name if person and uid in sim.introduced_npc_ids() else 'Stranger'
                hint = 'Right-click to interact'
            elif region['kind'] == 'gate':
                name = 'Cell gate'
                hint = 'Right-click to inspect or unlock'
            elif region['kind'] == 'stairs':
                name = 'Stairs ' + furniture.direction
                hint = 'Right-click to change floors'
            elif region['kind'] == 'pile':
                name = 'Floor items'
                hint = 'Right-click to pick up'
            else:
                piece = ctx['registry'].settlement_pieces.get(furniture.piece_id)
                container = getattr(ctx['sim'].interiors, 'container_for_furniture', lambda uid: None)(furniture.uid)
                name = container.name if container else (piece.name if piece else furniture.piece_id.split(':')[-1].replace('_', ' ').title())
                hint = 'Right-click to interact or move'
            term._draw_hover_tooltip([name, hint], rect.topright, used)
        finally:
            term.screen.set_clip(old_clip)
    if update_display:
        term.pg.display.update(used)


def _rect(term, camera, rect):
    x, y = camera.to_screen(rect.x, rect.y)
    return term.pg.Rect(x, y, max(1, round(rect.w * camera.scale)),
                        max(1, round(rect.h * camera.scale)))


def _texture(term, rect, visual_id, *, tile_size=96, fallback=(103, 76, 48)):
    path = term._visuals.resolve(term._visuals.ref('interior_textures', visual_id))
    if path is None:
        path = term._visuals.resolve(term._visuals.ref('interiors', visual_id))
    surface = term._load_sprite(path, tile_size, tile_size, smooth=True)
    term.pg.draw.rect(term.screen, fallback, rect)
    if surface:
        old_clip = term.screen.get_clip()
        term.screen.set_clip(rect.clip(old_clip))
        try:
            for y in range(rect.top, rect.bottom, surface.get_height()):
                for x in range(rect.left, rect.right, surface.get_width()):
                    term.screen.blit(surface, (x, y))
        finally:
            term.screen.set_clip(old_clip)


def _furniture_sprite(term, path, rect, *, piece_id=''):
    """Aspect-fit the authored silhouette without changing furniture collision."""
    cutout=None
    if piece_id.startswith('core:'):
        from worldseed.presentation.furniture_art import furniture_plate
        from worldseed.presentation.fixture_art import fixture_kind, workshop_plate
        kind=fixture_kind(piece_id)
        cutout=furniture_plate(term.pg,kind) or workshop_plate(term.pg,kind)
    if path is None and cutout is None:
        return None
    cache = getattr(term, '_interior_art_sources', None)
    if cache is None:
        cache = term._interior_art_sources = {}
    key = piece_id if cutout is not None else str(path)
    if key not in cache:
        try:
            source = cutout if cutout is not None else term.pg.image.load(key).convert_alpha()
            bounds = source.get_bounding_rect(min_alpha=1)
            source = source.subsurface(bounds).copy() if bounds.width and bounds.height else None
        except (OSError, term.pg.error):
            source = None
        if len(cache) >= 96:
            cache.pop(next(iter(cache)))
        cache[key] = source
    source = cache[key]
    if source is None:
        return None
    ratio = min(rect.width / source.get_width(), rect.height / source.get_height())
    size = (max(1, round(source.get_width() * ratio)), max(1, round(source.get_height() * ratio)))
    scaled = getattr(term, '_interior_art_scaled', None)
    if scaled is None:
        scaled = term._interior_art_scaled = {}
    scale_key = (key, size)
    if scale_key not in scaled:
        if len(scaled) >= 128:
            scaled.clear()
        scaled[scale_key] = term.pg.transform.smoothscale(source, size)
    return scaled[scale_key]


def furniture_art_rect(term, camera, furniture):
    """Ground footprint and upright sprite height are separate authorities."""
    from worldseed.systems.interior_furnishing import furniture_visual
    style = furniture_visual(furniture.piece_id)
    base = _rect(term, camera, furniture)
    canvas = base.copy()
    canvas.height = max(1, round(base.height * style['height_ratio']))
    canvas.midbottom = base.midbottom
    return base, canvas


def _register_object(term, regions, obj, kind, base, sprite, position):
    rect = sprite.get_rect(topleft=position) if sprite else base
    regions.append({'kind': kind, 'uid': obj.uid, 'object': obj, 'base': base,
                    'rect': rect, 'mask': term.pg.mask.from_surface(sprite, 16) if sprite else None})


def _draw_furniture_shadow(term, base):
    """Soft contact shadow at the feet, never an opaque collision rectangle."""
    size = (max(2, round(base.width * .9)), max(3, min(12, round(base.height * .24))))
    cache = getattr(term, '_interior_contact_shadows', None)
    if cache is None:
        cache = term._interior_contact_shadows = {}
    if size not in cache:
        if len(cache) >= 64:
            cache.clear()
        surface = term.pg.Surface(size, term.pg.SRCALPHA)
        for inset, alpha in ((0, 18), (1, 28), (2, 40)):
            rect = surface.get_rect().inflate(-inset * 2, -inset)
            if rect.width > 0 and rect.height > 0:
                term.pg.draw.ellipse(surface, (20, 15, 10, alpha), rect)
        cache[size] = surface
    term.screen.blit(cache[size], (base.centerx - size[0] // 2, base.bottom - size[1] // 2))


def _draw_tabletop_items(term, furniture, container, canvas):
    """Show real exposed goods on tables; enclosed storage stays enclosed."""
    from worldseed.systems.interior_furnishing import furniture_base_piece
    exposed = {'core:small_table_piece', 'core:large_table_piece',
               'core:writing_desk_piece', 'core:scribe_desk_piece',
               'core:carpenter_bench_piece'}
    if container is None or furniture_base_piece(furniture.piece_id) not in exposed:
        return
    items = sorted(iid for iid, amount in container.items.items() if amount > 0)[:3]
    if not items:
        return
    size = max(4, min(term._tile_px, canvas.width // (len(items) + 1), canvas.height // 3))
    for index, item_id in enumerate(items):
        path = term._visuals.resolve(term._visuals.ref('items', item_id))
        sprite = term._load_sprite(path, size, size, smooth=True)
        if sprite is not None:
            center = (canvas.x + round(canvas.width * (index + 1) / (len(items) + 1)),
                      canvas.y + round(canvas.height * .36))
            term.screen.blit(sprite, sprite.get_rect(center=center))


def _draw_actor(term, camera, looks, uid, actor, regions, occupants):
    from worldseed.presentation.screen_actors import paint_actor
    x, y = camera.to_screen(actor.x, actor.y)
    size = term._tile_px
    if uid in looks:
        image,rect = paint_actor(term,looks[uid],x,y,size)
        if uid != 'player':
            regions.append(dict(uid=uid, kind='npc' if uid in occupants else 'body',
                                object=actor, rect=rect, base=rect, mask=term.pg.mask.from_surface(image,47)))
    else:
        term.pg.draw.circle(term.screen, term._theme['accent'] if uid == 'player' else term._theme['good'], (x, y), max(3, size // 4))


def _draw_backed_tag(term, text, anchor, bounds, *, accent=False, occupied=()):
    """Place readable annotations after objects/lighting, inside the viewport."""
    pg, font = term.pg, term.small_font
    inner = bounds.inflate(-8, -8)
    if inner.width < 20 or inner.height < font.get_height() + 8:
        return None
    max_width = min(260, inner.width - 12)
    lines = term._wrap_pixel_text(str(text), font, max_width)
    limit = min(2, max(1, (inner.height - 8) // font.get_height()))
    if len(lines) > limit:
        lines = lines[:limit-1] + [term._fit_ui_text(' '.join(lines[limit-1:]), font, max_width)]
    labels = [font.render(line, True, term._theme['accent'] if accent else (224, 215, 193)) for line in lines]
    tag = pg.Rect(anchor[0], anchor[1], max(label.get_width() for label in labels) + 12,
                  font.get_height() * len(labels) + 8)
    tag.clamp_ip(inner)
    # Labels for neighboring narrow rooms can share the same row. Move a
    # later pill below the earlier one rather than covering either name.
    for _ in range(len(occupied)+1):
        blocker = next((rect for rect in occupied if tag.colliderect(rect)), None)
        if blocker is None:
            break
        below = tag.move(0, blocker.bottom+4-tag.y)
        if not inner.contains(below):
            break  # On tiny viewports clipping takes priority over spacing.
        tag = below
    pg.draw.rect(term.screen, (25, 29, 29), tag, border_radius=3)
    pg.draw.rect(term.screen, term._theme['accent'] if accent else term._theme['edge_hi'], tag, 1, border_radius=3)
    for index, label in enumerate(labels):
        term.screen.blit(label, (tag.x + 6, tag.y + 4 + index * font.get_height()))
    return tag


def _draw_indoor_light(term, sim, plan, camera, used):
    """Bounded display samples of the same illumination used by detection."""
    from worldseed.systems.illumination import indoor_light, interior_ambient, indoor_sources
    minute = getattr(sim.clock, 'minute', 720)
    ambient = interior_ambient(getattr(sim, 'environment', None), minute, plan)
    sources = indoor_sources(plan)
    floor = term.pg.Rect(*camera.to_screen(0, 0), round(plan.width * camera.scale), round(plan.height * camera.scale))
    visible = floor.clip(used)
    if not visible.width or not visible.height:
        return
    # At most 30 by 22 samples, regardless of total world size or zoom.
    step_x = max(24, (visible.width + 29) // 30)
    step_y = max(24, (visible.height + 21) // 22)
    cols = (visible.width + step_x - 1) // step_x
    rows = (visible.height + step_y - 1) // step_y
    layer = term.pg.Surface((cols, rows), term.pg.SRCALPHA)
    for row, y in enumerate(range(0, visible.height, step_y)):
        for col, x in enumerate(range(0, visible.width, step_x)):
            px = visible.x + min(visible.width - 1, x + step_x // 2)
            py = visible.y + min(visible.height - 1, y + step_y // 2)
            ux, uy = camera.to_units(px, py)
            light = indoor_light(plan, ux, uy, minute, ambient_light=ambient, sources=sources)
            alpha = max(0, min(117, (65535 - light) * 117 // 65535))
            layer.set_at((col, row), (24, 32, 43, alpha))
    term.screen.blit(term.pg.transform.smoothscale(layer, visible.size), visible.topleft)


def draw_indoor_watch(pg, overlay, camera, used, stealth, admitted, floor):
    """Clip the existing sneak overlay to live floor patches and visible observers."""
    from worldseed.systems.interior_state import UNIT
    detected = set(stealth.get('seen_by', ()))
    watched = {}
    for cell,ids in stealth.get('indoor_cells', ()):
        visible = admitted.intersection(ids)
        if visible:
            watched[cell] = bool(detected.intersection(visible))
    if not watched:
        return
    for a,b,c,d in floor:
        cell = a//UNIT,b//UNIT
        if cell not in watched:
            continue
        x,y = camera.to_screen(a,b)
        right,bottom = camera.to_screen(c,d)
        if x>=right or y>=bottom:
            continue
        rect = pg.Rect(x-used.x,y-used.y,right-x,bottom-y)
        alert = watched[cell]
        pg.draw.rect(overlay,(212,102,75,43) if alert else (102,180,188,30),rect)
        ink = (234,149,106,165) if alert else (126,211,210,125)
        i,j = cell
        x,y,r,s = rect.left,rect.top,rect.right-1,rect.bottom-1
        if a%UNIT==0 and (i-1,j) not in watched:pg.draw.line(overlay,ink,(x,y),(x,s))
        if c%UNIT==0 and (i+1,j) not in watched:pg.draw.line(overlay,ink,(r,y),(r,s))
        if b%UNIT==0 and (i,j-1) not in watched:pg.draw.line(overlay,ink,(x,y),(r,y))
        if d%UNIT==0 and (i,j+1) not in watched:pg.draw.line(overlay,ink,(x,s),(r,s))


def _draw_indoor_sidebar(term, sim, plan, player, entities, player_id, side):
    """Location/status shares the exterior controls and does not list hidden NPCs."""
    from worldseed.systems.illumination import indoor_light, light_description, interior_ambient
    pg, screen, th = term.pg, term.screen, term._theme
    toolbar = term._draw_hud_actions(side, getattr(sim.state, 'player_hunting_stance', 'normal'))
    content = pg.Rect(side.x + 8, side.y + 8, max(1, side.width - 16), max(1, toolbar.y - side.y - 16))
    old_clip = screen.get_clip()
    screen.set_clip(content)
    ty = content.y
    gap = 18 if content.height < 300 else 21
    def text(value, color=None, advance=None):
        nonlocal ty
        if ty + term.small_font.get_height() > content.bottom:
            return
        fitted = term._fit_ui_text(str(value), term.small_font, content.width)
        screen.blit(term.small_font.render(fitted, True, color or th['text']), (content.x, ty))
        ty += advance or gap
    try:
        from .experience_hud import draw_identity
        draw_identity(term, sim.state, content.x, ty, content.width, term.small_font)
        ty += gap
        text(plan.name, th['accent'])
        room = next((r for r in plan.rooms if r.rect.x <= player.x < r.rect.x + r.rect.w and r.rect.y <= player.y < r.rect.y + r.rect.h), None)
        floor = int(getattr(plan, 'floor_index', 0)) + 1
        count = int(getattr(plan, 'floor_count', 1))
        text(f'Floor {floor}/{count} · ' + (room.name if room else 'Passage'), th['muted'])
        minute = getattr(sim.clock, 'minute', 720)
        ambient = interior_ambient(getattr(sim, 'environment', None), minute, plan)
        light = indoor_light(plan, player.x, player.y, minute, ambient_light=ambient)
        text(f'Lighting: {light_description(light)} · {light * 100 // 65535}%', th['accent'])
        vit = entities.try_get(player_id, Vitals) or Vitals()
        if content.height < 280 or content.width < 210:
            text(f'Health {vit.hp}/{vit.max_hp} · Stamina {vit.stamina}')
            text(f'Hunger {100-vit.hunger} · Water {100-vit.thirst}')
        else:
            for label, value, maximum in (('Health', vit.hp, vit.max_hp), ('Stamina', vit.stamina, 100),
                                          ('Hunger', 100-vit.hunger, 100), ('Hydration', 100-vit.thirst, 100)):
                text(f'{label}  {value}/{maximum}', advance=17)
                fraction = max(0, min(1, value / max(1, maximum)))
                pg.draw.rect(screen, (45, 50, 52), (content.x, ty-1, content.width, 5), border_radius=2)
                pg.draw.rect(screen, th['good'] if fraction > .35 else th['danger'],
                             (content.x, ty-1, round(content.width * fraction), 5), border_radius=2)
                ty += 10
        if getattr(sim.state, 'player_trespass_property_id', '') == getattr(plan, 'building_id', None):
            text('TRESPASSING', th['danger'])
        if getattr(sim.state, 'player_stealth_mode', False) and getattr(sim, 'stealth', None):
            snap = sim.stealth.status(sim.player_pos, minute)
            text('Stealth: noticed' if snap.get('seen_by') else 'Stealth: unseen', th['danger'] if snap.get('seen_by') else th['good'])
        if content.height >= 280:
            text(sim.clock.label(), th['muted'])
        text('WASD / arrows: free movement', th['muted'])
        text('Right-click people or furniture', th['muted'])
        if getattr(term, '_interior_placing', None):
            text('Left-click: place furniture', th['good'])
    finally:
        screen.set_clip(old_clip)


def draw_interior(term, registry, sim, entities, player_id, message='', *, timings=None, stealth=None) -> None:
    """Draw one prepared plan only; never query exterior spatial systems."""
    if timings is None:
        from worldseed.ui.pygame_terminal import _RenderTimings
        timings = _RenderTimings(getattr(sim, 'profiler', None))
    plan = sim.interiors.current_plan()
    player = sim.interiors.player_presence()
    if plan is None or player is None:
        return
    pg, screen, th = term.pg, term.screen, term._theme
    term._drawing_target = False
    term._combat_targeting = False
    ox, oy, ow, oh = term._draw_chrome('WORLDSEED // INTERIOR')
    sidebar = max(1, min(330, ow // 3))
    footer = max(1, min(130, oh // 4))
    horizontal_gap = min(10, max(0, ow // 16))
    vertical_gap = min(8, max(0, oh // 16))
    used = pg.Rect(ox, oy, max(1, ow - sidebar - horizontal_gap), max(1, oh - footer - vertical_gap))
    side = pg.Rect(used.right + horizontal_gap, oy, sidebar, oh)
    foot = pg.Rect(ox, used.bottom + vertical_gap, used.width, footer)
    for rect in (used, side, foot):
        pg.draw.rect(screen, th['panel2'], rect, border_radius=3)
        pg.draw.rect(screen, th['edge'], rect, 1, border_radius=3)
    scale = term._tile_px / 1000.0
    # Continuous camera origin follows sub-tile positions without snapping.
    camera = InteriorCamera(player.x - used.width / (2 * scale),
                            player.y - used.height / (2 * scale), scale, used.x, used.y)
    object_regions = []
    annotations = []
    from worldseed.systems.illumination import indoor_actor_visible, interior_ambient
    minute = getattr(sim.clock, 'minute', 720)
    ambient = interior_ambient(getattr(sim, 'environment', None), minute, plan)
    from worldseed.systems.interior_state import InteriorActor
    from worldseed.systems.remains import floor_bodies
    actors = [(uid,actor) for uid,actor in sim.interiors.actors_in_space(player.space_id)
              if uid == 'player' or (getattr(sim.state.npcs.get(uid), 'alive', True)
                  and indoor_actor_visible(plan,player.x,player.y,actor.x,actor.y,minute,ambient_light=ambient))]
    occupants = {uid for uid,_ in actors}
    actors.extend((npc.uid,InteriorActor(plan.uid,grave.local_x,grave.local_y))
                  for npc,grave in floor_bodies(sim,plan)
                  if indoor_actor_visible(plan,player.x,player.y,grave.local_x,grave.local_y,
                                          minute,ambient_light=ambient))
    actors.sort(key=lambda row:(row[1].y,row[0]))
    from worldseed.presentation.character_models import npc_look, player_look
    from worldseed.presentation.screen_actors import posed_actors
    from worldseed.presentation.worldspace import WorldFoot
    from worldseed.systems.interior_state import UNIT
    current = {}
    for uid,actor in actors:
        if uid == 'player':
            look = player_look(sim.state,activity=actor.action,minute=minute)
        elif npc:=sim.state.npcs.get(uid):
            look = npc_look(sim,npc,uid,activity=actor.action)
        else:
            continue
        current[uid]=(WorldFoot(actor.x/UNIT,actor.y/UNIT),look)
    looks=posed_actors(term,player.space_id,current)
    actor_index = 0
    old_clip = screen.get_clip()
    screen.set_clip(used)
    timings.mark('render.prepare')
    try:
        screen.fill((12, 14, 15), used)
        floor = pg.Rect(*camera.to_screen(0, 0), max(1, round(plan.width * scale)),
                        max(1, round(plan.height * scale)))
        materials = {key: getattr(plan, key, '') for key in ('floor_material', 'wall_material')}
        floor_id, wall_id = term._visuals.interior_materials(getattr(plan, 'function', 'residence'), **materials)
        _texture(term, floor, floor_id, tile_size=max(48, term._tile_px * 4))
        for room in plan.rooms:
            rect = _rect(term, camera, room.rect)
            room_floor, _ = term._visuals.interior_materials(getattr(plan, 'function', 'residence'), room.name, **materials)
            if room_floor != floor_id:
                _texture(term, rect, room_floor, tile_size=max(48, term._tile_px * 4))
            visible = rect.clip(used)
            if visible.width > 70 and visible.height > 32:
                # The room anchors the label, not its text width. Narrow
                # galleries must not chop ordinary words into tiny fragments;
                # a backed pill may cross a wall but stays in the viewport.
                annotations.append(('room', room.name, (visible.x + 9, visible.y + 7), used))
        for wall in plan.walls:
            rect = _rect(term, camera, wall)
            pg.draw.rect(screen, (34, 30, 27), rect.move(3, 4))
            _texture(term, rect, wall_id, tile_size=48, fallback=(153, 139, 112))
            pg.draw.rect(screen, (74, 65, 53), rect, 1)
        if getattr(plan, 'floor_index', 0) == 0:
            portal = camera.to_screen(plan.entry_x, plan.entry_y)
            doorway = pg.Rect(0, 0, max(12, round(1100 * scale)), max(18, round(1700 * scale)))
            doorway.midbottom = camera.to_screen(plan.entry_x, plan.height - 300)
            from worldseed.presentation.interior_finishes import threshold
            raw_door=threshold(pg)
            width=max(16,round(1650*scale))
            sprite=pg.transform.smoothscale(raw_door,(width,round(width*raw_door.get_height()/raw_door.get_width())))
            if sprite:
                screen.blit(sprite, sprite.get_rect(midbottom=doorway.midbottom))
            pg.draw.circle(screen, th['accent'], portal, max(5, term._tile_px // 3), 2)
            annotations.append(('exit', 'Outside · right-click door', (portal[0] - 90, portal[1] + 12), used))
        timings.mark('render.terrain')
        if plan.function in ("prison","stockade"):
            from worldseed.presentation.cell_gates import visible as visible_gates, plate
            def admitted(x,y):
                return indoor_actor_visible(plan,player.x,player.y,x,y,minute,ambient_light=ambient)
            for uid, (a,b,c,d), locked in visible_gates(sim,plan,admitted):
                size = max(1,round((c-a)*scale)),max(1,round((d-b)*scale))
                sprite = pg.transform.smoothscale(plate(pg,locked),size)
                rect = sprite.get_rect(topleft=camera.to_screen(a,b))
                screen.blit(sprite,rect)
                room = next(r for r in plan.rooms if r.uid == uid)
                _register_object(term, object_regions, room, 'gate', rect, sprite, rect.topleft)
        for stair in getattr(plan, 'stairs', ()):
            rect = _rect(term, camera, stair)
            path = term._visuals.resolve(term._visuals.ref('interior_stairs', stair.direction))
            sprite = _furniture_sprite(term, path, rect)
            position = (rect.centerx - sprite.get_width() // 2, rect.bottom - sprite.get_height()) if sprite else rect.topleft
            if sprite:
                screen.blit(sprite, position)
            _register_object(term, object_regions, stair, 'stairs', rect, sprite, position)
            if rect.colliderect(used):
                annotations.append(('stairs', 'Stairs ' + stair.direction, (rect.x, rect.bottom + 3), used))
        from worldseed.systems.interior_furnishing import furniture_visual, furniture_base_piece
        for furniture in sorted(plan.furniture, key=lambda f: (not furniture_visual(f.piece_id)['flat'], f.y + f.h, f.x, f.uid)):
            if not furniture_visual(furniture.piece_id)['flat']:
                while actor_index < len(actors) and actors[actor_index][1].y <= furniture.y + furniture.h:
                    _draw_actor(term, camera, looks, *actors[actor_index], object_regions, occupants)
                    actor_index += 1
            rect, canvas = furniture_art_rect(term, camera, furniture)
            if not canvas.colliderect(used):
                continue
            piece = registry.settlement_pieces.get(furniture.piece_id)
            path = term._visuals.resolve(term._visuals.ref('interiors', furniture.piece_id))
            container = getattr(sim.interiors, 'container_for_furniture', lambda uid: None)(furniture.uid)
            if (container is not None and not container.uid.startswith('furniture-storage:')
                    and furniture_base_piece(furniture.piece_id) == furniture.piece_id):
                path = term._visuals.resolve(term._visuals.ref('containers', container.profile_id)) or path
            # Exact authored furniture IDs prevent the old generic grey/black
            # block stand-ins. Existing workshop art is resolved by its real
            # piece ID only; legacy clutter uses the same native prop art as
            # the exterior, before truly unknown coverage becomes a glyph.
            if path is None:
                path = term._visuals.resolve(term._visuals.ref('settlement_pieces', furniture.piece_id))
            if furniture.piece_id.startswith("core:frontier_"):
                from worldseed.systems.outlaws import ROOT
                path = ROOT/"frontier"/(furniture.piece_id.split("frontier_")[-1]+"_fixture.png")
            sprite = _furniture_sprite(term, path, canvas, piece_id=furniture.piece_id)
            if getattr(furniture, 'solid', True):
                _draw_furniture_shadow(term, rect)
            if sprite:
                position = (rect.centerx - sprite.get_width() // 2, rect.bottom - sprite.get_height())
                screen.blit(sprite, position)
            elif not term._draw_settlement_yard_piece(piece, rect):
                # Explicit glyph fallback preserves usability without inventing
                # a simulation object or silently borrowing another item's art.
                pg.draw.rect(screen, (132, 99, 63), rect, border_radius=3)
                glyph = term.small_font.render(getattr(piece, 'glyph', '?'), True, th['text'])
                screen.blit(glyph, glyph.get_rect(center=rect.center))
            _register_object(term, object_regions, furniture, 'furniture', rect, sprite,
                             position if sprite else rect.topleft)
            _draw_tabletop_items(term, furniture, container, canvas)
        for pile in getattr(plan, 'piles', ()):
            if not pile.items:
                continue
            x, y = camera.to_screen(pile.x, pile.y)
            item_id = next(iter(pile.items))
            path = term._visuals.resolve(term._visuals.ref('items', item_id))
            sprite = term._load_sprite(path, term._tile_px, term._tile_px, smooth=True)
            if sprite:
                rect = sprite.get_rect(center=(x, y))
                screen.blit(sprite, rect)
                _register_object(term, object_regions, pile, 'pile', rect, sprite, rect.topleft)
        for uid, actor in actors[actor_index:]:
            _draw_actor(term, camera, looks, uid, actor, object_regions, occupants)
        timings.mark('render.objects_actors')
        _draw_indoor_light(term, sim, plan, camera, used)
        if stealth and stealth.get('space_id')==plan.uid and stealth.get('indoor_cells'):
            from worldseed.systems.illumination import indoor_sources
            from worldseed.systems.interior_visibility import visible_floor_rects
            floor = visible_floor_rects(plan,player.x,player.y,minute,ambient,indoor_sources(plan))
            overlay = pg.Surface(used.size,pg.SRCALPHA)
            draw_indoor_watch(pg,overlay,camera,used,stealth,occupants,floor)
            screen.blit(overlay,used.topleft)
        timings.mark('render.effects')
        label_regions = []
        for kind, label, anchor, bounds in annotations:
            # An offscreen exterior doorway must not leave a floating EXIT tag.
            if kind == 'exit' and not used.collidepoint(camera.to_screen(plan.entry_x, plan.entry_y)):
                continue
            tag = _draw_backed_tag(term, label, anchor, bounds, accent=kind != 'room',
                                   occupied=[row['rect'] for row in label_regions])
            if tag is not None:
                label_regions.append({'kind': kind, 'text': label, 'rect': tag})
        from .speech_bubbles import active, draw
        if speakers := active(sim,plan.uid):
            draw(term,used,speakers,{r["uid"]:r["rect"].midtop for r in object_regions if r["kind"]=="npc"})
    finally:
        screen.set_clip(old_clip)
    _draw_indoor_sidebar(term, sim, plan, player, entities, player_id, side)
    term._draw_footer(foot, message or 'Right-click a person or furnishing to interact.', sim)
    term._hover_context = None
    term._hover_map_snapshot = None
    term._weather_animation_context = None
    term._weather_static_snapshot = None
    term._water_animation_cells = []
    term._interior_context = {'used': used, 'camera': camera, 'plan': plan, 'sim': sim,
                              'registry': registry, 'snapshot': screen.subsurface(used).copy(),
                              'hover_uid': None, 'object_regions': object_regions,
                              'label_regions': label_regions, 'side': side}
    refresh_hover(term, update_display=False)
    timings.mark('render.ui')
    if not getattr(term,'_preparing_arrival',False) and not getattr(getattr(term,'_live_panels',None),'refreshing',False):
        pg.display.flip()
    timings.mark('render.present')
    timings.finish()
    term.clock.tick(120)
