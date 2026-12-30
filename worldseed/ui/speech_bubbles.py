"""Short-lived speech follows only visible, already drawn people."""


def active(sim, space=""):
    return tuple(row for row in getattr(sim, "heard_speech", ())
                 if row.space == space and row.until-getattr(row,"duration",3) <= sim.clock.minute < row.until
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


# Each mood is identifiable by border shape or icon as well as colour.
INK = {
    "normal": ((18,43,46),(206,170,99),(255,245,217)),
    "whisper": ((27,40,58),(127,175,201),(186,218,232)),
    "pain": ((66,25,28),(246,102,88),(255,221,196)),
    "shout": ((67,39,23),(255,168,54),(255,244,192)),
}


def _emoji(pg, screen, x, y, key, edge, fill):
    """Tiny glyphs drawn here so the bundled typeface needs no emoji font."""
    if key == "heart":
        pg.draw.polygon(screen,(246,108,94),[(x-8,y),(x-8,y-4),(x-4,y-7),(x,y-4),
                       (x+4,y-7),(x+8,y-4),(x+8,y),(x,y+8)])
    elif key == "pain":
        pg.draw.rect(screen,edge,(x-3,y-8,6,16))
        pg.draw.rect(screen,edge,(x-8,y-3,16,6))
    elif key == "coin":
        pg.draw.circle(screen,(251,193,59),(x,y),8)
        pg.draw.circle(screen,(140,75,34),(x,y),6,1)
        pg.draw.line(screen,fill,(x,y-4),(x,y+4),2)
    elif key in ("anger","fear"):
        pg.draw.circle(screen,edge,(x,y),9)
        for side in (-1,1):
            pg.draw.circle(screen,fill,(x+side*3,y-1),1)
            pg.draw.line(screen,fill,(x+side*2,y-3),(x+side*6,y-(5 if key=="anger" else 1)),2)
        pg.draw.ellipse(screen,fill,(x-3,y+2,6,4))
    elif key == "?":
        pg.draw.lines(screen,edge,False,[(x-4,y-4),(x-2,y-7),(x+3,y-7),(x+5,y-4),
                                        (x+4,y-1),(x,y+1),(x,y+3)],2)
        pg.draw.circle(screen,edge,(x,y+6),1)
    else:
        pg.draw.line(screen,edge,(x,y-8),(x,y+2),3)
        pg.draw.circle(screen,edge,(x,y+6),2)


def _ink(term, text, x, y, color, shake):
    pg, font = term.pg, term.small_font
    if not shake:
        term.screen.blit(font.render(text,True,color),(x,y))
        return
    phase = pg.time.get_ticks()//72
    for i,word in enumerate(text.split()):
        offset = (phase + i*3) % 5
        term.screen.blit(font.render(word,True,color),(x+offset%3-1,y+(0,-2,2,-1,1)[offset]))
        x += font.size(word+" ")[0]


def animate(term):
    """Repaint only the insets of agitated speech on an otherwise still frame."""
    dirty = []
    for area, fill, text, color in getattr(term,"_speech_ink",()):
        term.screen.fill(fill,area)
        _ink(term,text,area.left+2,area.top+2,color,True)
        dirty.append(area)
    return dirty


def draw(term, viewport, rows, anchors):
    pg, font, screen = term.pg, term.small_font, term.screen
    bounds = viewport.inflate(-8,-8)
    term._speech_ink = []
    if bounds.width < 92 or bounds.height < 54:
        return
    occupied = []
    for row in reversed(rows):
        point = anchors.get(row.uid)
        if not point or not bounds.collidepoint(point):
            continue
        x,y = point
        fill, edge, color = INK.get(row.tone,INK["normal"])
        shake = row.tone in ("shout","pain") and not getattr(term,"_reduced_motion",False)
        inset = 23 if row.emoji else 0
        lines = term._wrap_pixel_text(row.text, font, min(300,bounds.width-28-inset))
        height = font.get_linesize()+4
        width = max(font.size(line)[0] for line in lines)
        box = pg.Rect(0,0,width+24+inset,len(lines)*height+10)
        if box.height > bounds.h:
            continue
        box.midbottom = x,y-9
        if box.top < bounds.top:
            box.midleft = x+12,y+12
        box.clamp_ip(bounds)
        for other in occupied:
            if box.colliderect(other):
                box.bottom = other.top-4
        if not bounds.contains(box):
            continue
        occupied.append(box)
        radius = 4 if row.tone in ("pain","shout") else 10
        pg.draw.rect(screen,fill,box,border_radius=radius)
        pg.draw.rect(screen,edge,box,2 if row.tone in ("pain","shout") else 1,border_radius=radius)
        if box.bottom < y:
            tip = max(box.left+11,min(x,box.right-11))
            tail = ((tip-5,box.bottom-1),(x,y-2),(tip+5,box.bottom-1))
            pg.draw.polygon(screen,fill,tail)
            pg.draw.lines(screen,edge,False,tail,1)
        if row.emoji:
            _emoji(pg,screen,box.x+17,box.centery,row.emoji,edge,fill)
        for i,line in enumerate(lines):
            area = pg.Rect(box.x+10+inset,box.y+5+i*height,width+4,height)
            if shake:
                term._speech_ink.append((area,fill,line,color))
            _ink(term,line,area.x+2,area.y+2,color,shake)
