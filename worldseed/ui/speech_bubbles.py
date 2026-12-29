"""Short-lived speech follows only visible, already drawn people."""


def active(sim, space=""):
    return tuple(row for row in getattr(sim, "heard_speech", ())
                 if row.space == space and row.until-3 <= sim.clock.minute < row.until
                 and (npc := sim.state.npcs.get(row.uid)) and npc.alive and npc.hp > 0)


def gpu(term, sim, viewport, snapshot):
    inside = snapshot.interior_scene
    rows = active(sim, inside.space_id if inside else "")
    if not rows:
        return
    # Use submitted sprite bounds, including the cutaway transform and the
    # viewport offset. Never project a hidden resident from saved coordinates.
    prefix = "interior-actor:npc:" if inside else "actor:npc:"
    keys = {prefix+row.uid: row.uid for row in rows}
    commands = term._world_commands
    indices = getattr(getattr(term,"_local_motion",None), "indices", range(len(commands)))
    anchors = {}
    for i in indices:
        cmd = commands[i]
        if cmd.visual_id in keys and not cmd.remembered and cmd.opacity > 0:
            left, top, right, _ = cmd.bounds
            anchors[keys[cmd.visual_id]] = (round((left+right)*.5), round(top))
    draw(term, viewport, rows, anchors)


def draw(term, viewport, rows, anchors):
    pg, font, screen, theme = term.pg, term.small_font, term.screen, term._theme
    bounds = viewport.inflate(-8,-8)
    if bounds.width < 92 or bounds.height < 54:
        return
    for row in rows:
        point = anchors.get(row.uid)
        if not point or not bounds.collidepoint(point):
            continue
        x,y = point
        lines = term._wrap_pixel_text(row.text, font, min(242,bounds.width-20))
        height = font.get_linesize()
        width = max(font.size(line)[0] for line in lines)
        box = pg.Rect(0,0,width+20,len(lines)*height+10)
        box.midbottom = x,y-9
        if box.top < bounds.top:
            continue
        box.clamp_ip(bounds)
        fill, edge = theme["panel2"], theme["edge"]
        pg.draw.rect(screen, fill, box, border_radius=8)
        pg.draw.rect(screen, edge, box, 1, border_radius=8)
        tip = max(box.left+11,min(x,box.right-11))
        tail = ((tip-5,box.bottom-1),(x,y-2),(tip+5,box.bottom-1))
        pg.draw.polygon(screen, fill, tail)
        pg.draw.lines(screen, edge, False, tail, 1)
        for i, line in enumerate(lines):
            image = font.render(line,True,theme["text"])
            screen.blit(image,image.get_rect(midtop=(box.centerx,box.y+5+i*height)))
