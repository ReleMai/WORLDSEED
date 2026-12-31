"""Sight-filtered freight overlay and cancellable placement preview for both cameras."""
from worldseed.core.coords import WorldPos
from worldseed.presentation.freight_art import sprite
from worldseed.systems.cargo_state import held
from worldseed.systems.state import pos_key


def held_kind(state):
    if load := held(state):
        return load.kind,load.uid
    body = getattr(state, "carried_carcass", None)
    return ("body:"+body.species_id,"carcass") if body else ("","")


def _rect(pg, ctx, x, y):
    size = ctx["tile_px"]
    return pg.Rect(round(ctx["grid_x"]+(x-ctx["left"])*size),round(ctx["grid_y"]+(y-ctx["top"])*size),
                   max(1,round(size)), max(1,round(size)))


def ghost(term,ctx,state,cell):
    from worldseed.systems.hauling import free_place
    x,y = cell
    sim = ctx["sim"]
    p = WorldPos(x,y,sim.player_pos.z)
    ok = free_place(sim,p)
    if state["cargo_uid"] == "carcass":
        table = sim.state.structures.get(pos_key(x,y,p.z))
        if table and table.structure_id == "core:butcher_table" and abs(x-sim.player_pos.x)+abs(y-sim.player_pos.y)<=1:
            ok = True
    color = (143,245,182) if ok else (255,127,99)
    box = _rect(term.pg,ctx,x,y)
    art = sprite(term.pg,state["kind"],round(box.w*1.25)).copy()
    art.set_alpha(170)
    term.screen.blit(art,art.get_rect(midbottom=box.midbottom))
    term.pg.draw.rect(term.screen,color,box,2)
    return ("Place load here" if ok else "Choose clear ground within one step"),color


def draw(term, ctx, admitted=None):
    if not ctx:
        return
    sim = ctx["sim"]
    if sim.interiors.player_presence():
        return
    pg,screen = term.pg,term.screen
    landing = getattr(term,"_cargo_landing", None)
    if landing:
        elapsed = pg.time.get_ticks()-landing[0]
        if elapsed>=420 or getattr(term,"_reduced_motion",False):
            landing = term._cargo_landing = None
    def place(kind,x,y,z):
        key = pos_key(x,y,z)
        if z != sim.player_pos.z or key not in ctx['visible'] or (admitted is not None and (x,y,z) not in admitted):
            return
        box = _rect(pg,ctx,x,y)
        if not box.colliderect(ctx["used"]):
            return
        size = round(box.w*(1.9 if kind=="cart" else 1.06))
        art = sprite(pg,kind,size)
        center = box.centerx, box.bottom
        if (x,y,z) == (sim.player_pos.x,sim.player_pos.y,sim.player_pos.z):
            center = box.right,box.bottom
        if landing and landing[1:] == (kind,x,y,z):
            t = min(1.,elapsed/270)
            a = _rect(pg,ctx,sim.player_pos.x,sim.player_pos.y)
            center = (round(a.centerx*(1-t)+center[0]*t),round(center[1]-box.h*(1-t*t)*1.25))
            if elapsed>=250:
                radius = int(size*(.26+(elapsed-250)/460))
                for sign in (-1,1):
                    pg.draw.circle(screen,(215,185,138),(box.centerx+sign*radius,box.bottom-2),max(1,size//14))
        screen.blit(art,art.get_rect(midbottom=center))
    old = screen.get_clip()
    screen.set_clip(ctx['used'])
    try:
        for load in sim.state.cargo.values():
            if load.holder.startswith("ground:"):
                place(load.kind,*map(int,load.holder[7:].split(",")))
        for v in sim.state.carts.values():
            if not v.puller:
                place("cart",v.x,v.y,v.z)
        if landing and landing[1].startswith("body:"):
            place(*landing[1:])
    finally:
        screen.set_clip(old)
