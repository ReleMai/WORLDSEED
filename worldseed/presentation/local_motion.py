"""Small movements of admitted GPU sprites. Never expand a sight clip."""
from dataclasses import replace
from math import hypot, sin


def _smoke_texture():
    rgba = bytearray()
    for y in range(12):
        for x in range(12):
            distance = hypot(x-5.5, y-5.5)
            rgba.extend((181, 173, 156, int(100 * max(0., 1-distance/6)**2)))
    return bytes(rgba)


SMOKE = _smoke_texture()


class LocalMotion:
    def __init__(self):
        self.positions = {}
        self.moving_until = {}
        self.hp = None
        self.hit_until = -1
        self.attack_until = -1
        self.last_combat = None
        self.indices = ()

    def capture(self, snapshot, commands, hp, combat, now):
        current = {"actor:"+a.uid: a.foot for a in snapshot.actors
                   if a.authorized_visible and a.foot.cell in snapshot.current_cells}
        current["actor:gpu-viewer"] = snapshot.viewer
        self.moving_until = {key: (now+.17 if self.positions.get(key, foot) != foot
                                   else self.moving_until.get(key,-1)) for key,foot in current.items()}
        self.positions = current
        if self.hp is not None and hp < self.hp:
            self.hit_until = now+.24
        if self.hp is not None and combat and combat is not self.last_combat:
            self.attack_until = now+.18
        self.hp, self.last_combat = hp, combat
        self.indices = tuple(i for i,c in enumerate(commands) if not c.remembered and
                             (c.visual_id in current or c.visual_id.startswith("fire:")))

    def animate(self, commands, now, working=False):
        if not self.indices:
            return commands
        rows = list(commands)
        for i in self.indices:
            if i >= len(rows):
                continue
            c = rows[i]
            x,y,r,b = c.bounds
            if c.remembered:
                continue
            if c.visual_id.startswith("fire:"):
                from worldseed.presentation.gl_worldspace import MAX_COMMANDS, SpriteCommand
                phase = now*1.3 + i*.27
                flicker = .93 + .045*sin(phase*13) + .025*sin(phase*7)
                rows[i] = replace(c, opacity=c.opacity*flicker)
                if len(rows) >= MAX_COMMANDS or len(rows)-len(commands) >= 12:
                    continue
                age = phase % 1
                width = (r-x)*(.18+.28*age)
                left = (x+r-width)/2 + sin(phase*4)*width*.24
                top = b-(b-y)*(.45+.55*age)
                rows.append(SpriteCommand("smoke:"+c.visual_id,"local-smoke",1,SMOKE,12,12,
                                          (left,top,left+width,top+width),c.clip_rects,
                                          opacity=.65*sin(age*3.14159),sight_mask=c.sight_mask))
            elif c.visual_id in self.positions:
                moving = self.moving_until[c.visual_id] > now
                player = c.visual_id == "actor:gpu-viewer"
                lift = (1.35*abs(sin(now*11)) if moving else .35*(1+sin(now*2.6+i)))
                if player and working:
                    lift = 1.8*abs(sin(now*9))
                offset = (1.8*sin((self.attack_until-now)*17) if player and now < self.attack_until else 0)
                blink = .70 if player and now < self.hit_until else 1.
                rows[i] = replace(c, bounds=(x+offset,y-lift,r+offset,b-lift),opacity=c.opacity*blink)
        return tuple(rows)
