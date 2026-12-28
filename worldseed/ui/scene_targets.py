"""Screen-space hits for admitted objects. Keep ground actions at the physical foot."""
from math import floor


def sprite_targets(snapshot, commands):
    by_id = {'object:' + obj.uid: obj.foot for obj in getattr(snapshot, 'objects', ())}
    by_id.update({'actor:' + actor.uid: actor.foot for actor in getattr(snapshot, 'actors', ())
                  if actor.authorized_visible and not actor.is_viewer})
    hits = []
    for draw in reversed(commands):
        foot = by_id.get(draw.visual_id)
        if foot is None or draw.remembered or draw.opacity <= 0:
            continue
        cell = floor(foot.x), floor(foot.y), foot.z
        if cell in snapshot.current_cells:
            hits.append((cell, draw))
    return hits


def sprite_hit_at(hits, pixel):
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
            return cell, draw.visual_id
    return None


def sprite_target_at(hits, pixel):
    hit = sprite_hit_at(hits,pixel)
    return hit[0] if hit else None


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
