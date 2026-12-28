"""Reused pier art for the shared draft board and map-space placement."""
from pathlib import Path

from worldseed.systems.home_design import rotated
from worldseed.systems.ports import preview


def picture(term, sid, width):
    size = max(4, int(width))
    if not hasattr(term,'_pier_art'):
        term._pier_art = {}
    cache=term._pier_art
    key=sid,size
    if key not in cache:
        if len(cache)>=48:
            cache.clear()
        path=Path(__file__).resolve().parents[1]/'assets/sprites/structures'/(sid.split(':')[1]+'.png')
        cache[key]=term.pg.transform.scale(term.pg.image.load(str(path)),(size,size))
    return cache[key]


def ghost(term,ctx,state,cell):
    screen,pg = term.screen,term.pg
    size=ctx['tile_px']
    turn=state['orientation']
    problem,parts=preview(ctx['sim'],*cell,turn,state['rooms'])
    color=(255,137,101) if problem else (125,239,185)
    def box(x,y):
        return pg.Rect(round(ctx['grid_x']+x*size),round(ctx['grid_y']+y*size),size,size)
    old = screen.get_clip()
    screen.set_clip(old.clip(ctx['used']))
    for q,sid in parts.items():
        rect=box(q.x,q.y)
        if rect.colliderect(ctx['used']):
            screen.blit(picture(term,sid,size),rect)
            pg.draw.rect(screen,color,rect,2)
    dx,dy=rotated(0,1,turn)
    x,y=cell
    approach=box(x+dx,y+dy)
    pg.draw.rect(screen,(252,198,112),approach,3)
    pg.draw.line(screen,(252,198,112),approach.center,box(x,y).center,3)
    screen.set_clip(old)
    return problem or 'Click to build. The gold square marks your landing.',color
