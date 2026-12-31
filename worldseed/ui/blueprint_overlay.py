"""Map-space drafting overlay for the native renderer's transparent HUD."""
from worldseed.systems.home_design import room_sites, MODULES
from worldseed.systems.homestead_blueprints import doorway


def draw_placement(term, force=False, update_display=True):
    state = getattr(term, '_homestead_placement', None)
    ctx = getattr(term, '_hover_context', None)
    backdrop = getattr(term, '_blueprint_backdrop', None)
    if not state or not ctx or backdrop is None or term._input_mode != 'world':
        return
    cell = term._blueprint_cursor_cell(term._last_mouse)
    turn = state['orientation']
    marker = (cell, turn)
    if marker == term._hover_cell and not force:
        return
    term._hover_cell = marker
    pg, screen, rect = term.pg, term.screen, ctx['used']
    previous = screen.get_clip()
    screen.set_clip(rect)
    try:
        screen.fill((0,0,0,0),rect)
        screen.blit(backdrop,rect)
        reason = 'Point to the centre of your main hall'
        font = term.small_font
        color = (249,193,98)
        if state['style_id']=='core:freight':
            from .cargo_view import ghost
            reason = 'Choose a nearby tile'
            if cell:
                reason,color=ghost(term,ctx,state,cell)
        elif cell and state['style_id']=='core:port':
            from .port_art import ghost
            reason,color=ghost(term,ctx,state,cell)
        elif cell:
            ok, reason, site = ctx['sim'].homestead.preview(
                state['style_id'], *cell, turn, state.get('rooms'))
            color = (116,236,180) if ok else (255,139,113)
            if site:
                tile = ctx['tile_px']
                def at(x,y):
                    return round(ctx['grid_x']+x*tile),round(ctx['grid_y']+y*tile)
                for kind, part in room_sites(site):
                    x,y = part['x'],part['y']
                    a,b = at(x,y)
                    c,d = at(x+3,y+3)
                    box = pg.Rect(a,b,c-a,d-b)
                    if not rect.colliderect(box):
                        continue
                    pg.draw.rect(screen, (13,54,52,165) if ok else (82,34,30,165), box)
                    for i in (1,2):
                        pg.draw.line(screen, (*color,95),at(x+i,y),at(x+i,y+3))
                        pg.draw.line(screen, (*color,95),at(x,y+i),at(x+3,y+i))
                    pg.draw.rect(screen, (*color,235), box, 2)
                    for corner in (box.topleft,box.topright,box.bottomleft,box.bottomright):
                        pg.draw.circle(screen,(255,222,150),corner,3)
                    name = 'Main hall' if kind == 'hall' else MODULES[kind][0]
                    label = font.render(term._fit_ui_text(name,font,box.width-8),True,(255,243,214))
                    target = label.get_rect(center=box.center)
                    pg.draw.rect(screen,(10,26,28,245),target.inflate(10,6),border_radius=3)
                    screen.blit(label,target)
                (x,y,_),(u,v,_) = doorway(site)
                base = at((x+u+1)/2,(y+v+1)/2)
                tip = at(u+.5,v+.5)
                dx,dy = (x-u)*tile*.34,(y-v)*tile*.34
                pg.draw.line(screen, (255,214,122), (base[0]-dy,base[1]+dx),
                             (base[0]+dy,base[1]-dx),6)
                pg.draw.polygon(screen,(255,214,122),[tip,
                    (tip[0]+dx-dy*.55,tip[1]+dy+dx*.55),
                    (tip[0]+dx+dy*.55,tip[1]+dy-dx*.55)])
                if ok:
                    reason = 'Click to mark the site'
        tip_box = pg.Rect(rect.x+6,rect.bottom-39,rect.width-12,33)
        pg.draw.rect(screen,(8,25,28,245),tip_box,border_radius=4)
        spin = "" if state["style_id"]=="core:freight" else "   ·   R  Rotate"
        msg = f'{reason}{spin}   ·   Right-click  Cancel'
        line = font.render(term._fit_ui_text(msg,font,max(1,tip_box.width-12)),True,color)
        screen.blit(line,line.get_rect(center=tip_box.center))
    finally:
        screen.set_clip(previous)
    if update_display:
        pg.display.update(rect)
