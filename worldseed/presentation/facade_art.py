"""Human-scale exterior art assembled only from an observed shell and its style."""
from functools import lru_cache

from .topdown_roofs import ROOF_DIR, roof_surface


@lru_cache(maxsize=24)
def _painting(pg, path):
    # Keep only bounded sources. Large village paintings are shared by
    # distinct physical plans, and must not be decoded again on every step.
    source = pg.image.load(str(path))
    scale = min(1., 512 / max(source.get_size()))
    if scale < 1.:
        source = pg.transform.smoothscale(source, tuple(max(1, round(n*scale)) for n in source.get_size()))
    return source


@lru_cache(maxsize=4)
def door_surface(pg, material, opened):
    """Recessed, iron-strapped leaves share the facade painting's scale."""
    if opened:
        name = 'dev51/door_open.png'
    elif material == 'iron':
        name = 'dev47/door_iron.png'
    else:
        name = 'dev51/door_closed.png'
    source = _painting(pg, ROOF_DIR.parent / 'buildings' / name)
    leaf = pg.transform.smoothscale(source.subsurface(source.get_bounding_rect(16)), (64,120))
    # A shadowed jamb behind the leaf keeps an opening private and softens
    # the transition from the lintel. Never sample the room behind the door.
    s = pg.Surface((64,120),pg.SRCALPHA)
    s.fill((43,31,24))
    s.blit(leaf,(0,0))
    for y in range(11):
        tone = 178+7*y
        s.fill((tone,tone,tone), (0,y,64,1), special_flags=pg.BLEND_RGB_MULT)
    return s


def facade_surface(pg, shell, w, h, path, roof, fit, *, has_leaf):
    """Fit nine source bands to one occupied lot with a fixed door baseline."""
    from worldseed.ui.exterior_view import _door_anchor
    source = _painting(pg, path) if path else None
    axes, door = fit(shell, w, h, source, _door_anchor(shell.function, path))
    left, top, right, bottom = shell.bounds
    columns, rows = right-left+1, bottom-top+1
    cells = frozenset(shell.footprint)
    if source is None:
        sheet = _painting(pg, ROOF_DIR / (roof+'.png'))
        surface = roof_surface(pg, shell, w, h, sheet)
    else:
        # Keep real silhouette alpha for pitched roofs, chimneys and eaves.
        # A separate backing uses a sampled PUBLIC exterior material.
        surface = pg.Surface((w, h), pg.SRCALPHA)
        sx, sy, tx, ty = axes
        # The four notches of a chamfered cottage are real walkable spaces.
        # Set the front in a little, with two recessed wings, so no windows
        # or eaves are sliced off by the missing corner cells.
        if (columns >= 4 and rows >= 4 and len(cells)==columns*rows-4
                and not cells.intersection(((left,top),(right,top),(left,bottom),(right,bottom)))):
            cw, ch = round(w/columns), round(h/rows)
            wing = pg.transform.smoothscale(source.subsurface(source.get_bounding_rect(16)), (w,h-2*ch))
            wing.fill((183,171,161,255),special_flags=pg.BLEND_RGB_MULT)
            surface.blit(wing,(0,ch))
            tx = (cw, *tx[1:-1], w-cw)
        for j in range(len(sy)-1):
            for i in range(len(sx)-1):
                part = (sx[i], sy[j], sx[i+1]-sx[i], sy[j+1]-sy[j])
                size = (tx[i+1]-tx[i], ty[j+1]-ty[j])
                surface.blit(pg.transform.smoothscale(source.subsurface(part), size), (tx[i], ty[j]))
        # A neutral leaf carries no current lock/answer state. Only the
        # separate observed door can replace it or be selected.
        if shell.door_side!='south' or shell.entrance is None:
            # A side entrance is a real threshold elsewhere. Close the
            # painting's decorative front opening with a shuttered window.
            x,y,dw,dh=door
            pg.draw.rect(surface,(97,72,49),door)
            for offset in range(2,dh,max(2,dh//9)):
                pg.draw.line(surface,(61,41,24),(x,y+offset),(x+dw-1,y+offset))
            pg.draw.rect(surface,(53,39,29),door,max(1,dw//11))
        elif not has_leaf:
            x, y, dw, dh = door
            leaf = pg.transform.smoothscale(door_surface(pg,'wood',False), (dw,dh))
            leaf.fill((180,180,180,255),special_flags=pg.BLEND_RGB_MULT)
            surface.blit(leaf,(x,y))
        for j in range(rows):
            for i in range(columns):
                if (i+left, j+top) not in cells:
                    x, y = i*w//columns, j*h//rows
                    surface.fill((0,0,0,0), (x, y, (i+1)*w//columns-x, (j+1)*h//rows-y))
    if shell.entrance is None:
        return surface, (0,0,0,0)
    x, y = shell.entrance
    # A side gate or single-deep porch can't use the cell above it as wall.
    if shell.door_side != 'south' or (x, y-1) not in cells:
        cw, ch = w/columns, h/rows
        door = ((x-left+.12)*cw, (y-top+.04)*ch, .76*cw, .92*ch)
    return surface, door
