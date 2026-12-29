"""Current actors over the atlas, using the local client's own sprite frames."""
from __future__ import annotations

from worldseed.systems.hex_encounters import contacts
from .atlas_symbols import DARK, GOLD, INK, PANEL, TEAL


def _source(term,sim,row):
    pg = term.pg
    if row.kind=='caravan':
        from worldseed.presentation.caravan_art import caravan_surface, member
        return caravan_surface(pg,member(row.caravan,'wagon'))
    if row.kind=='npc':
        npc = sim.state.npcs.get(row.uid)
        if not npc:
            return
        if row.uid.startswith('bandit:'):
            from worldseed.systems.outlaws import sprite_path
            return term._load_sprite(sprite_path(npc),64,64)
        from worldseed.presentation.character_models import npc_look, model_surface
        return model_surface(pg,npc_look(sim,npc,npc.uid))
    from worldseed.presentation.animal_models import animal_look, animal_surface
    actor = sim.state.creatures.get(row.uid)
    if not actor:
        return
    if look:=animal_look(actor):
        return animal_surface(pg,look)
    # Modded wildlife can still use a registered sprite.
    ref = term._visuals.ref('species',actor.species_id)
    if ref.paths:
        return term._load_sprite(term._visuals.resolve(ref,term._stable_variant(actor.uid,len(ref.paths))),64,64)


def _place(origin,rect,reserve):
    """Spread overlapping contacts at wide zoom. Their exact anchors stay put."""
    for ring in range(5):
        for dx in range(-ring,ring+1):
            for dy in range(-ring,ring+1):
                if max(abs(dx),abs(dy))!=ring:
                    continue
                box = origin.move(dx*(origin.width+2),dy*(origin.height+2))
                if rect.contains(box) and reserve(box):
                    return box


def draw(ui,sim,state,rect,reserve,position):
    pg,term,view = ui.pg,ui.term,state.snapshot
    screen = ui.screen
    state.contacts = ()
    if not state.direct or term._atlas_dragging:
        return
    state.contacts = contacts(sim)
    p = sim.player_pos
    anchor = pg.Rect(0,0,24,24)
    anchor.center = position(view,rect,p.x,p.y)
    reserve(anchor)
    size = 32 if ui.small or view.span>=192 else 40
    spots = []
    for i,row in enumerate(state.contacts):
        if not view.contains(row.x,row.y):
            continue
        origin = pg.Rect(0,0,size,size)
        origin.center = position(view,rect,row.x,row.y)
        box = _place(origin,rect,reserve)
        if not box:
            continue
        color = (255,125,92) if row.hostile else GOLD if row.caravan else TEAL
        if origin.center!=box.center:
            pg.draw.line(screen,DARK,origin.center,box.center,3)
            pg.draw.line(screen,color,origin.center,box.center)
            pg.draw.circle(screen,color,origin.center,2)
        spots.append((i,row,box,color))
    # Ink the tethers under every sprite, including its neighbors.
    for i,row,box,color in spots:
        pg.draw.circle(screen,PANEL,box.center,size//2)
        pg.draw.circle(screen,INK if box.collidepoint(term._last_mouse) else color,box.center,size//2,2)
        image = _source(term,sim,row)
        bounds = image.get_bounding_rect(min_alpha=12) if image else None
        if bounds:
            factor = (size-8)/max(bounds.width,bounds.height)
            sprite = pg.transform.smoothscale(image.subsurface(bounds),
                       (max(1,round(bounds.width*factor)),max(1,round(bounds.height*factor))))
            screen.blit(sprite,sprite.get_rect(center=box.center))
        else:
            ui.label('?',box.center,16,INK,True,'center')
        term._ui_target(box,'ATLAS_SPRITE:'+str(i))
