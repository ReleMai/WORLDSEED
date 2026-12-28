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


def sprite_target_at(hits, pixel):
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
            return cell
    return None
