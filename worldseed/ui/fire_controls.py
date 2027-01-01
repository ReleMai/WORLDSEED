"""Visible fires only. Commands recheck proximity, inventory and heat."""
from worldseed.sim.commands import TendFireCommand
from worldseed.systems.hearth import CAPACITY, WOOD, EMBERS, STATIONS, remaining
from worldseed.systems.state import pos_key


def nearby(sim):
    if not getattr(sim,'building',None) or not getattr(sim,'interiors',None) or sim.interiors.player_presence() is not None:
        return {}
    p = sim.player_pos
    now = sim.clock.minute
    options = {}
    for dx,dy,direction in ((0,0,'Here'),(0,-1,'North'),(1,0,'East'),(0,1,'South'),(-1,0,'West')):
        point = p.moved(dx,dy)
        key = pos_key(point.x,point.y,point.z)
        row = sim.state.structures.get(key)
        if (not row or row.structure_id not in STATIONS or row.condition<=0
                or ((dx or dy) and key not in sim.visible_tiles_set)):
            continue
        left = max(0,remaining(row,now))
        verb = 'Relight' if not left else 'Feed'
        name = sim.registry.structures[row.structure_id].name.lower()
        gain = min(WOOD,CAPACITY-left)
        label = (f'{verb} {name} · 1 wood (+{gain} min)' if gain else f'{name.title()} · fully fueled')
        options['fuel:'+key] = (direction+' · '+label,TendFireCommand(sim.player_id,'wood',point.x,point.y,point.z))
    if getattr(sim.state,'player_torch_until',0)>now:
        text = f'Put out torch · {sim.state.player_torch_until-now} min left'
        options['torch'] = (text,TendFireCommand(sim.player_id,'snuff'))
    else:
        options['torch'] = ('Light torch · 1 wood, 1 brush',TendFireCommand(sim.player_id,'torch'))
    return options


def gauge(term,snapshot,viewport):
    """At approach range a segmented meter shows stored fuel or the last embers."""
    if snapshot.interior:
        return
    pg, screen, font = term.pg, term.screen, term.small_font
    from worldseed.presentation.worldspace import WorldFoot
    camera = snapshot.camera
    meters = list(snapshot.meters)
    for fire in snapshot.fires:
        if not fire.structure and fire.fuel is not None:
            meters.append((fire.cell,fire.fuel,80,False))
    vx,vy = camera.to_screen(snapshot.viewer)
    player = pg.Rect(0,0,round(camera.scale*.7),round(camera.scale*1.36))
    player.midbottom = round(vx+viewport.x),round(vy+viewport.y)
    occupied = []
    for cell,left,total,wet in sorted(meters,key=lambda m:abs(m[0][0]-snapshot.viewer.x)+abs(m[0][1]-snapshot.viewer.y)):
        if len(occupied)>=4:
            break
        x,y,z = cell
        if max(abs(x+.5-snapshot.viewer.x),abs(y+.5-snapshot.viewer.y))>3.25:
            continue
        px,py = camera.to_screen(WorldFoot(x+.5,y+.5,z))
        pct = (100*max(0,left)+total-1)//total
        text = ('Wet' if wet else 'Coals' if -EMBERS<left<=0 else 'Out' if left<=0 else f'{pct}%')
        label = font.render(text,True,(255,228,173))
        w = max(72,label.get_width()+48)
        box = pg.Rect(0,0,w,label.get_height()+7)
        box.midbottom = round(px+viewport.x),round(py+viewport.y-camera.scale*.85)
        if cell==snapshot.viewer.cell:
            box.bottom -= round(camera.scale*.6)
        if box.colliderect(player):
            box.left = player.right+4
        while any(box.colliderect(other) for other in occupied):
            box.y -= box.height+2
        if not viewport.contains(box):
            continue
        occupied.append(box)
        pg.draw.rect(screen,(18,32,29),box,border_radius=6)
        pg.draw.rect(screen,(159,112,66),box,1,border_radius=6)
        track = pg.Rect(box.x+6,box.centery-3,box.width-label.get_width()-17,7)
        pg.draw.rect(screen,(55,49,42),track,border_radius=2)
        if pct:
            fill = track.copy()
            fill.w = max(1,round(track.w*pct/100))
            color = (136,181,207) if wet else (255,179,59) if pct>25 else (250,99,44)
            pg.draw.rect(screen,color,fill,border_radius=2)
        for part in range(1,4):
            xx = track.x+round(track.w*part/4)
            pg.draw.line(screen,(48,37,28),(xx,track.top),(xx,track.bottom-1))
        screen.blit(label,(track.right+5,box.centery-label.get_height()//2))
