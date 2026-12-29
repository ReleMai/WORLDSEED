"""Click live actors and furnishings in the GPU room cutaway."""
from math import ceil, floor

from .scene_targets import sprite_hit_at


def regions(pg, scene, commands, viewport, camera):
    """Consume draw order and current scissors, never saved silhouettes."""
    rows = {'interior:'+row.uid: row for row in scene.objects
            if row.kind in ('furniture','stairs','pile')}
    people = {'interior-actor:'+row.uid: row for row in getattr(scene,'actors',())
              if row.uid.startswith(('npc:', 'body:'))}
    rows.update(people)
    gates = {"interior-bars:" + g[0]: g for g in getattr(scene, "cell_gates", ())}
    rows.update(gates)
    result = []
    for cmd in commands:
        row = rows.get(cmd.visual_id)
        if not row or cmd.remembered or not cmd.clip_rects or cmd.opacity <= 0:
            continue
        a,b,c,d = zip(*cmd.clip_rects)
        left,top = floor(min(a)),floor(min(b))
        art = pg.Rect(left,top,ceil(max(c))-left,ceil(max(d))-top).clip(viewport)
        if not art.width or not art.height:
            continue
        if cmd.visual_id in gates:
            result.append(dict(uid=row[0], kind="gate", object=row, rect=art, base=art, draw=cmd))
            continue
        if cmd.visual_id in people:
            # Upright heads can be well outside the foot cell. Preserve the
            # scene's stable actor identity even when two residents overlap.
            kind,uid = row.uid.split(':',1)
            result.append(dict(uid=uid, kind=kind, object=row, rect=art, base=art, draw=cmd))
            continue
        x,y = camera.to_screen(row.x,row.y)
        r,b = camera.to_screen(row.x+row.w,row.y+row.h)
        base = pg.Rect(x,y,max(1,r-x),max(1,b-y)).clip(viewport)
        result.append(dict(uid=row.uid, kind=row.kind, object=row, rect=art,
                           base=base, draw=cmd))
    return result


def hit(ctx, point):
    """Prefer a painted pixel, then transparent gaps, then nearby live floor."""
    x,y=point
    margin=5
    fallback=None
    near=None
    best=margin*margin+1
    for region in reversed(ctx['object_regions']):
        art=region['rect']
        cmd=region['draw']
        if art.collidepoint(point):
            if sprite_hit_at(((region,cmd),),point):
                return region
            if region['kind'] in ('npc','body'):
                continue
            if fallback is None and any(a<=x+.5<c and b<=y+.5<d for a,b,c,d in cmd.clip_rects):
                fallback=region
        if region['kind'] in ('npc','body'):
            continue
        if not art.inflate(2*margin,2*margin).collidepoint(point) and not region['base'].collidepoint(point):
            continue
        distance=min(max(a-x,0,x-c)**2+max(b-y,0,y-d)**2 for a,b,c,d in cmd.clip_rects)
        if region['base'].collidepoint(point):
            distance=0
        if distance<best:
            best,near=distance,region
    if fallback is not None:
        return fallback
    if near is not None:
        # Neither a forgiving margin nor an offset cabinet base can extend
        # selection into an occluded floor, wall or unexplored area.
        u,v=ctx['camera'].to_units(x,y)
        if any(a<=u<c and b<=v<d for tile in ctx['scene'].tiles for a,b,c,d in (tile.bounds,)):
            return near
    return None
