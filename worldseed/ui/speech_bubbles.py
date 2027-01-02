"""Short-lived speech follows only visible, already drawn people."""


def active(sim, space=""):
    return tuple(row for row in getattr(sim, "heard_speech", ())
                 if row.space == space and row.until-getattr(row,"duration",3) <= sim.clock.minute < row.until
                 and (npc := sim.state.npcs.get(row.uid)) and npc.alive and npc.hp > 0)


def gpu(term, sim, viewport, snapshot):
    inside = snapshot.interior_scene
    rows = active(sim, inside.space_id if inside else "")
    if not rows:
        term._speech_starts = {}
        return
    # The listening system schedules consecutive turns. Keep the immediately
    # preceding line alongside its reply only if we actually showed it and
    # its speaker is still visible. Never disclose a future line or a name.
    previous = getattr(term,"_speech_starts",{})
    if len(rows)==1 and previous:
        current = rows[0]
        start = current.until-current.duration
        earlier = [r for r in sim.heard_speech if r.space==current.space and
                   r.uid!=current.uid and r.until==start and
                   (r.uid,r.space,r.until,r.text) in previous and
                   (npc:=sim.state.npcs.get(r.uid)) and npc.alive and npc.hp>0]
        rows = (*earlier[-1:],current)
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
    known = getattr(sim.state, "introduced_npcs", ())
    names = {uid: sim.state.npcs[uid].name for uid in anchors if uid in known}
    if not any(row.uid in anchors and row.until>sim.clock.minute for row in rows):
        term._speech_starts = {}
        return
    draw(term, viewport, rows, anchors, names)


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


def _stacks(cards):
    """Connected horizontal spans share one reading order, even across three speakers."""
    right = 0
    stacks = []
    for card in sorted(cards, key=lambda c: c[2].left):
        box = card[2]
        if not stacks or box.left >= right+6:
            stacks.append([])
            right = box.right
        stacks[-1].append(card)
        right = max(right, box.right)
    for stack in stacks:
        yield sorted(stack, key=lambda c: c[0])


def _layout(stack, bounds, now):
    # Insert a new message from the bottom. Its revealed height is exactly
    # the distance older messages travel, so two rows can never cross.
    anchor = min(card[3][1] for card in stack) - 10
    below = max(card[3][1] for card in stack) + 12
    needed = sum(card[2].h + 5 for card in stack)
    under = anchor-bounds.top < needed and bounds.bottom-below > anchor-bounds.top
    total = 0
    visible = []
    for card in reversed(stack):
        box = card[2]
        t = min(1., max(0., (now-card[4])/210))
        h = round((box.h+5)*t*t*(3.-2.*t))
        if h <= 5:
            continue
        if total+h-5 > bounds.h:
            break
        total += h
        visible.append((card, h))
    y = min(bounds.bottom-total+5, max(bounds.top, below if under else anchor-total+5))
    for card,h in reversed(visible):
        box = card[2]
        box.top = y
        yield card, box.clip((box.left, y, box.w, h-5))
        y += h


def draw(term, viewport, rows, anchors, names=None):
    pg, font, screen = term.pg, term.small_font, term.screen
    bounds = viewport.inflate(-8,-8)
    term._speech_ink = []
    term._speech_boxes = []
    reduced = getattr(term,"_reduced_motion",False)
    now = term._speech_frame = pg.time.get_ticks()
    term._speech_until = 0
    if bounds.width < 92 or bounds.height < 54:
        return
    # Exclude status bars and menus before fitting a stack at a screen edge.
    top, bottom = bounds.top, bounds.bottom
    for r in getattr(term, "_field_regions", ()):
        if r.w >= viewport.w*.18 and r.h < viewport.h*.38:
            if r.top < viewport.top+viewport.h*.08:
                top = max(top,r.bottom+4)
            if r.bottom > viewport.bottom-viewport.h*.08:
                bottom = min(bottom,r.top-4)
    bounds.y, bounds.h = top, bottom-top
    previous = getattr(term, "_speech_starts", {})
    starts = term._speech_starts = {}
    cards = []
    ordered = sorted(rows, key=lambda row: row.until-getattr(row,"duration",3))
    for row in ordered:
        point = anchors.get(row.uid)
        if not point or not viewport.collidepoint(point):
            continue
        x, y = map(round, point)
        inset = 23 if row.emoji else 0
        lines = term._wrap_pixel_text(row.text, font, min(300,bounds.width-28-inset))
        if not lines:
            continue
        speaker = (names or {}).get(row.uid, "")
        line_h = font.get_linesize()+4
        width = min(bounds.w-24-inset,max(font.size(line)[0] for line in lines))
        if speaker:
            width = max(width,min(font.size(speaker)[0],bounds.w-24-inset))
        box = pg.Rect(0,0,width+24+inset,(len(lines)+bool(speaker))*line_h+10)
        if box.height > bounds.h:
            continue
        box.centerx = x
        if row.tone in ("shout","pain"):
            # Leave the active combat lane clear even as speakers turn and run.
            box.right = x - 96
            if box.left < bounds.left:
                box.left = x + 96
        box.clamp_ip(bounds)
        key = (row.uid,row.space,row.until,row.text)
        start = previous.get(key, now+95*sum(k not in previous for k in starts))
        if reduced or (not cards and not previous):
            start = now-210
        starts[key] = start
        if start+210>now:
            term._speech_until = max(term._speech_until,start+210)
        cards.append((len(cards), row, box, (x,y), start, speaker, lines, inset, line_h))

    clip = screen.get_clip()
    for stack in _stacks(cards):
        placed = list(_layout(stack, bounds, now))
        for card, area in placed:
            index, row, box, (x,y), _, speaker, lines, inset, height = card
            term._speech_boxes.append((row.uid, area))
            fill, edge, color = INK.get(row.tone,INK["normal"])
            shake = row.tone in ("shout","pain") and not reduced and area.h == box.h
            # A single speaker gets a short pointer. Crowds use paired markers.
            if len(stack)==1 and box.left <= x <= box.right and 0 < y-area.bottom <= 16 and area.h == box.h:
                tip = max(box.left+11,min(x,box.right-11))
                tail = ((tip-5,box.bottom-1),(x,y-2),(tip+5,box.bottom-1))
                pg.draw.polygon(screen,fill,tail)
                pg.draw.lines(screen,edge,False,tail,1)
            screen.set_clip(clip.clip(area))
            pg.draw.rect(screen,fill,box,border_radius=7)
            pg.draw.rect(screen,edge,box,1,border_radius=7)
            left, top = box.x+12+inset, box.y+7
            if row.emoji:
                _emoji(pg,screen,box.x+17,box.centery,row.emoji,edge,fill)
            if speaker:
                _ink(term,term._fit_ui_text(speaker,font,box.w-24-inset),left,top,edge,False)
                top += height
            for i,line in enumerate(lines):
                ink = pg.Rect(left-2,top-2+i*height,box.w-20-inset,height)
                if shake:
                    term._speech_ink.append((ink,fill,line,color))
                _ink(term,line,ink.x+2,ink.y+2,color,shake)
            screen.set_clip(clip)
            if len(stack)>1:
                color = ((255,197,104),(139,219,247),(174,231,146),(255,146,155))[index%4]
                for at_head,pos in enumerate(((area.left+4, area.centery),(x,y-5))):
                    if at_head and any(rect.inflate(10,10).collidepoint(pos) for _,rect in placed):
                        continue
                    pg.draw.circle(screen,(20,31,25),pos,5)
                    pg.draw.circle(screen,color,pos,3)
