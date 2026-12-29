"""Screen-space hits for admitted objects. Keep ground actions at the physical foot."""
from math import floor


def sprite_targets(snapshot, commands):
    by_id = {'object:' + obj.uid: obj.foot for obj in getattr(snapshot, 'objects', ())}
    by_id.update({'actor:' + actor.uid: actor.foot for actor in getattr(snapshot, 'actors', ())
                  if actor.authorized_visible and not actor.is_viewer})
    if getattr(snapshot,'viewer',None) is not None:
        by_id['actor:gpu-viewer'] = snapshot.viewer
    hits = []
    for draw in reversed(commands):
        foot = by_id.get(draw.visual_id)
        if foot is None or draw.remembered or draw.opacity <= 0:
            continue
        cell = floor(foot.x), floor(foot.y), foot.z
        if cell in snapshot.current_cells:
            hits.append((cell, draw))
    return hits


def sprite_hits_at(hits, pixel):
    """All opaque, admitted sprites at a pixel in front-to-back order."""
    x, y = pixel[0] + .5, pixel[1] + .5
    for cell, draw in hits:
        left, top, right, bottom = draw.bounds
        if not (left <= x < right and top <= y < bottom):
            continue
        if not any(l <= x < r and t <= y < b for l, t, r, b in draw.clip_rects):
            continue
        u = int((x - left) * draw.image_w / (right - left))
        v = int((y - top) * draw.image_h / (bottom - top))
        if draw.rgba[(v * draw.image_w + u) * 4 + 3] >= 48:
            yield cell, draw.visual_id


def sprite_hit_at(hits, pixel):
    return next(sprite_hits_at(hits,pixel),None)


def world_layers(snapshot, commands, context, pixel):
    """Pick through a canopy without consulting any hidden or remembered cell."""
    viewport=context['used']
    if not viewport.collidepoint(pixel):
        return ()
    camera=snapshot.camera
    foot=camera.to_world(pixel[0]+.5-viewport.x,pixel[1]+.5-viewport.y,ground_z=camera.center.z)
    ground=foot.cell
    visible=snapshot.current_cells
    roots={f'feature:{z}:{x}:{y}:{f.feature_id}:{f.stage}':(x,y,z)
           for (x,y,z),f in snapshot.resources if (x,y,z) in visible}
    plants=((roots[base],draw) for draw in reversed(commands)
            if not draw.remembered and draw.opacity>0 and draw.visual_id.endswith((':base',':crown'))
            and (base:=draw.visual_id.rpartition(':')[0]) in roots)
    items=[cell for cell,_ in sprite_hits_at(context.get('sprite_targets',()),pixel)]
    features=[cell for cell,_ in sprite_hits_at(plants,pixel)]
    # A stack's small icon may occupy only a fraction of its physical tile.
    # Keep the whole tile usable, including under a foreground canopy.
    if ground in visible and (any(row.foot.cell==ground for row in snapshot.objects)
                             or ground in roots.values()):
        items.append(ground)
    return tuple(dict.fromkeys(cell for cell in (*items,*features,ground) if cell in visible))


def sprite_target_at(hits, pixel):
    hit = sprite_hit_at(hits,pixel)
    return hit[0] if hit else None


def merge_layers(rows,primary,cells,preview):
    """Include other live actions in the same paged menu, retaining their location."""
    from worldseed.core.coords import WorldPos
    extra={}
    examinations=[]
    for cell in cells:
        point=WorldPos(*cell)
        if point==primary:
            continue
        candidate=preview(point)
        if not isinstance(candidate,tuple):
            continue
        entries,signature=candidate
        for action,label in entries:
            if action=='examine' and len(entries)==1:
                continue
            key='layer:'+str(len(extra))
            extra[key]=(point,(action,label,signature))
            destination=examinations if action=='examine' else rows
            destination.append((key,f'{label} · {point.x}, {point.y}'))
    rows.extend(examinations)
    return extra


def caravan_hit(context, pixel):
    """Accept only the topmost drawn silhouette, including tall wagon covers."""
    if not context or not context['used'].collidepoint(pixel):
        return None
    if 'sprite_targets' in context:
        hit = sprite_hit_at(context['sprite_targets'],pixel)
        if not hit or not hit[1].startswith('actor:caravan:'):
            return None
        (x,y,_), visual = hit
        uid = visual.removeprefix('actor:').rsplit(':',2)[0]
    else:
        parties = context.get('caravan_members')
        if not parties:
            return None
        x = context['left']+(pixel[0]-context['grid_x'])//context['tile_px']
        y = context['top']+(pixel[1]-context['grid_y'])//context['tile_px']
        members = parties.get((x,y,context['z']))
        if not members:
            return None
        uid = members[-1].uid.rsplit(':',2)[0]
    return f'UI_CARAVAN:{x}:{y}:{uid}'
