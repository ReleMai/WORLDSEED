"""Ctrl inspection uses only admitted objects and terrain from the live frame."""
from .scene_targets import world_layers


_EVENTS = {"deposit": "Goods delivered", "withdraw": "Supplies collected",
           "damage": "Damage recorded", "repair": "Repairs recorded",
           "sale": "Deed sold", "succession": "Estate transferred"}


def building_record(sim, building_id, *, inside=False):
    """Only the registered address is public. Work records stay inside."""
    prop = sim.state.properties.get(building_id)
    if not prop or prop.registered_minute < 0:
        return ()
    rows = [f"Registered on day {1 + prop.registered_minute // 1440}"]
    if inside:
        for minute, event in reversed(prop.premises_events):
            day, remainder = divmod(minute, 1440)
            rows.append(f"Day {day + 1}  {remainder//60:02}:{remainder%60:02}  {_EVENTS[event]}")
    return tuple(rows)


def title(registry, key, fallback):
    for table in ('species','items','terrains','structures','settlement_pieces','resources'):
        entry = getattr(registry,table,{}).get(key)
        if entry:
            return entry.name
    return fallback.replace('_',' ').capitalize()


def actor_name(ctx, actor):
    if actor.uid.startswith('npc:'):
        uid = actor.uid.partition(':')[2]
        sim = ctx['sim']
        npc = sim.state.npcs.get(uid)
        return npc.name if npc and uid in sim.introduced_npc_ids() else 'Stranger'
    return title(ctx['registry'],actor.content_id,'Traveler')


def information(term, point):
    snap = term._snapshot
    if snap.interior:
        from .interior_view import pointer_object, pointer_units
        ctx = term._interior_context
        if not ctx or not pointer_units(term,point):
            return ()
        hit = pointer_object(term,point)
        if hit:
            obj = hit['object']
            key = getattr(obj,'piece_id','')
            return title(ctx['registry'],key,hit['kind']), 'Right-click to interact'
        from .scene_targets import sprite_hit_at
        actors = {'interior-actor:'+a.uid:a for a in snap.interior_scene.actors}
        hit = sprite_hit_at(((None,d) for d in reversed(term._world_commands)
                             if d.visual_id in actors and not d.remembered and d.opacity>0),point)
        if hit:
            uid=actors[hit[1]].uid
            if uid=='player':
                return ('Right-click yourself for more choices',)
            sim=ctx['sim']
            npc=sim.state.npcs.get(uid)
            return (npc.name if npc and uid in sim.introduced_npc_ids() else 'Stranger',)
        x,y=pointer_units(term,point)
        if any(a<=x<c and b<=y<d for tile in snap.interior_scene.tiles for a,b,c,d in (tile.bounds,)):
            sim = ctx['sim']
            plan = sim.interiors.current_plan()
            record = building_record(sim, plan.building_id, inside=True) if plan else ()
            return (snap.interior_scene.function.replace('_',' ').title(), 'Floor', *record)
        return ()
    ctx = term._hover_context
    if not ctx or not ctx['used'].collidepoint(point):
        return ()
    from .exterior_view import shell_at_pointer
    building = shell_at_pointer(ctx,point)
    if building:
        shell,part = building
        rows = (str(shell.function).replace('_',' ').title(), 'Entrance' if part=='door' else 'Building exterior')
        return rows + building_record(ctx['sim'], shell.uid)
    cells = world_layers(snap,term._world_commands,ctx,point)
    if not cells:
        return ()
    cell = cells[0]
    reg = ctx['registry']
    lines = [actor_name(ctx,a) for a in snap.actors
             if a.authorized_visible and not a.is_viewer and a.foot.cell==cell]
    for row in snap.objects:
        if row.foot.cell == cell:
            lines.append(title(reg,row.content_id,row.kind))
    for pos,feature in snap.resources:
        if pos == cell:
            lines.append(feature.stage.title()+' '+title(reg,feature.feature_id,'plant'))
    terrain = next((key for pos,key in snap.terrain if pos == cell),'')
    tile = reg.terrains.get(terrain)
    if tile:
        lines.append(tile.name+'  ·  '+str(cell[0])+', '+str(cell[1]))
        if 'water_source' in tile.tags:
            lines.append('Water source')
    if cell == snap.viewer.cell:
        lines.insert(0,'Right-click yourself for more choices')
    return tuple(dict.fromkeys(lines))[:6]


def draw(term):
    """A small retained layer avoids erasing the world or uploading the HUD on motion."""
    pg = term._native_pg
    held = (term._snapshot is not None and term._input_mode=='world' and term._world_input_active()
            and bool(pg.key.get_mods() & pg.KMOD_CTRL))
    term._inspecting = held
    if not held:
        return
    point = term._last_mouse
    rows = information(term,point)
    if not rows:
        return
    layer = getattr(term,'_inspect_layer',None)
    key = (rows,term.width,term.height)
    if layer is None or key != term._inspect_key:
        from worldseed.presentation.gl_ui_surface import GPUUICompositor
        font = term.small_font
        w = min(term.width,max(font.size(row)[0] for row in rows)+28)
        h = min(term.height,len(rows)*(font.get_height()+4)+16)
        card = pg.Surface((w,h),pg.SRCALPHA)
        pg.draw.rect(card,(13,29,30,249),card.get_rect(),border_radius=6)
        pg.draw.rect(card,(200,158,81),card.get_rect(),1,border_radius=6)
        for i,row in enumerate(rows):
            card.blit(font.render(row,True,(255,205,116) if i==0 else (224,227,211)),
                      (14,8+i*(font.get_height()+4)))
        if layer is None:
            layer = term._inspect_layer = GPUUICompositor(term._gl,w,h)
        else:
            layer.resize(w,h)
        layer.texture.write(pg.image.tobytes(card,'RGBA'),alignment=1)
        term._inspect_key = key
    x,y = point
    x = x+18 if x+18+layer.width<=term.width else max(0,x-layer.width-12)
    y = y+14 if y+14+layer.height<=term.height else max(0,y-layer.height-12)
    output = getattr(term, '_output_size', (term.width, term.height))
    sx, sy = output[0]/term.width, output[1]/term.height
    layer.present_cached((round(x*sx), round((term.height-y-layer.height)*sy),
                          round(layer.width*sx), round(layer.height*sy)))
    term._gl.viewport = (0,0,*output)
