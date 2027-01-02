"""Small, scalable chart symbols. All marks belong to the atlas UI."""
from __future__ import annotations

from math import cos, radians, sin

INK = (57, 39, 27)
MUTED = (99, 71, 44)
DIM = (119, 97, 71)
PANEL = (247, 230, 190)
LIFT = (237, 210, 157)
EDGE = (164, 117, 63)
TEAL = (23, 79, 71)
GOLD = (149, 53, 31)
DARK = (12, 22, 29)
OUTLINE = (253, 210, 121)
REPORT_SYMBOLS = {"rumor": "?", "directions": "≈", "chart": "×", "landmark": "⌂"}


def glyph(pg, kind, color, size):
    """Draw at twice the design size before scaling to the requested pixels."""
    if kind.startswith('sign:'):
        from .atlas_trades import enamel
        return enamel(pg,kind[5:],size)
    sheet = pg.Surface((64,64),pg.SRCALPHA)

    def line(*points, width=3):
        pg.draw.lines(sheet,color,False,points,width)

    if kind=='building':
        pg.draw.polygon(sheet, (229,176,105), [(11,28),(32,12),(53,28),(53,56),(11,56)])
        line((11,27),(11,56),(53,56),(53,27),width=4)
        pg.draw.polygon(sheet, GOLD, [(1,31),(32,4),(63,31),(52,31),(32,15),(12,31)])
        pg.draw.rect(sheet, TEAL, (25,35,14,21))
        for x in (14,42):
            pg.draw.rect(sheet, INK, (x,34,8,10))
    elif kind=='board':
        for x in (10,47):
            pg.draw.rect(sheet, INK,(x,18,7,44))
        pg.draw.rect(sheet,(147,81,47),(5,15,54,32))
        pg.draw.polygon(sheet,TEAL,[(1,16),(14,4),(50,4),(63,16)])
        for x,y in ((13,19),(34,22)):
            pg.draw.rect(sheet,PANEL,(x,y,16,20))
            for j in (5,11):
                pg.draw.line(sheet,INK,(x+3,y+j),(x+12,y+j),2)
    elif kind=='terrain':
        line((3,51),(23,16),(36,37),(45,23),(61,51),(3,51),width=4)
        line((15,31),(23,35),(29,29))
    elif kind=='topo':
        for i in range(3):
            pg.draw.ellipse(sheet,color,(5+i*10,6+i*7,54-i*19,52-i*18),3)
    elif kind=='note':
        pg.draw.polygon(sheet,color,[(11,5),(41,5),(54,18),(54,58),(11,58)])
        pg.draw.polygon(sheet,(156,70,49),[(39,5),(39,20),(54,20)])
        for y in (26,35,44):
            pg.draw.line(sheet,DARK,(19,y),(45 if y<44 else 34,y),3)
    elif kind=='places':
        pg.draw.circle(sheet,color,(32,23),17,4)
        pg.draw.circle(sheet,color,(32,23),5)
        line((17,31),(32,57),(47,31),width=4)
    elif kind=='claims':
        line((11,58),(11,9),(29,9),(39,16),(55,16),(55,41),(38,41),(29,35),(11,35),width=4)
    elif kind=='influence':
        line((9,10),(32,6),(55,10),(55,33),(49,46),(32,58),(15,46),(9,33),(9,10),width=4)
        line((32,9),(32,55),width=4)
        line((34,30),(53,30),width=4)
    elif kind=='bandit_camp':
        line((4,52),(37,5),width=5)
        line((60,52),(27,5),width=5)
        line((4,52),(60,52),width=5)
        pg.draw.polygon(sheet,color,[(22,51),(32,29),(42,51)])
        line((42,19),(55,13),(60,25),width=4)
    elif kind=='bounty':
        pg.draw.circle(sheet,color,(32,32),24,4)
        pg.draw.circle(sheet,color,(32,32),10,4)
        line((32,1),(32,16),width=4)
        line((32,48),(32,63),width=4)
        line((1,32),(16,32),width=4)
        line((48,32),(63,32),width=4)
    elif kind in ('rain','storm','snow','cloudy','weather'):
        if kind=='weather':
            pg.draw.circle(sheet,color,(39,21),13,3)
        for x,y,r in ((17,33,11),(29,25,14),(46,32,11)):
            pg.draw.circle(sheet,color,(x,y),r)
        pg.draw.rect(sheet,color,(15,30,32,14))
        if kind=='rain':
            for x in (19,32,45):
                line((x,49),(x-5,58),width=4)
        elif kind=='snow':
            for x in (17,32,47):
                pg.draw.circle(sheet,color,(x,54),3)
        elif kind=='storm':
            pg.draw.polygon(sheet,GOLD,[(30,42),(42,42),(34,50),(41,50),(23,63),(30,53),(24,53)])
        elif kind=='weather':
            line((16,50),(11,58))
            line((32,50),(27,58))
    elif kind=='clear':
        pg.draw.circle(sheet,color,(32,32),14)
        for angle in range(0,360,45):
            u,v = cos(radians(angle)),sin(radians(angle))
            line((32+u*20,32+v*20),(32+u*29,32+v*29),width=4)
    elif kind in ('wind','fog'):
        for i,x in enumerate((15,6,18)):
            y = i*14+18
            line((x,y),(58-x//2,y),width=4)
            if kind=='wind' and i<2:
                line((58-x//2,y),(59-x//2,y-6),(54-x//2,y-9),(49-x//2,y-7))
    elif kind=='home':
        pg.draw.circle(sheet,color,(32,32),18,4)
        pg.draw.circle(sheet,color,(32,32),6)
        for dx,dy in ((1,0),(0,1),(-1,0),(0,-1)):
            line((32+dx*18,32+dy*18),(32+dx*29,32+dy*29),width=4)
    elif kind in ('prev','next'):
        sign = -1 if kind=='prev' else 1
        line((32-sign*8,16),(32+sign*8,32),(32-sign*8,48),width=5)
    elif kind=='close':
        line((14,14),(50,50),width=5)
        line((50,14),(14,50),width=5)
    elif kind in ('in','out'):
        line((11,32),(53,32),width=5)
        if kind=='in':
            line((32,11),(32,53),width=5)
    return pg.transform.smoothscale(sheet,(size,size))


class ChartUI:
    """Typography and click targets shared by chart and sidebar."""
    def __init__(self, term, art, size=None):
        self.term, self.art = term, art
        self.pg,self.screen = term.pg,term.screen
        self.width,self.height = size or self.screen.get_size()
        self.small = self.height<620 or self.width<900
        self.scale = .88 if self.small else min(1.35,self.height/820) if self.height>820 else 1.
        if not hasattr(art,'fonts'):
            art.fonts,art.symbols = {},{}

    def font(self, size, bold=False):
        key = (max(11,round(self.scale*size)),bold)
        if key not in self.art.fonts:
            # A few discrete sizes survive window resizes without retaining
            # a second map or a software framebuffer.
            from .field_style import face
            self.art.fonts[key] = face(self.term,key[0],bold=bold)
        return self.art.fonts[key]

    def label(self, text, pos, size=15, color=INK, bold=False, anchor='midleft', width=None):
        font = self.font(size,bold)
        if width is not None:
            text = self.term._fit_ui_text(str(text),font,max(1,width))
        rendered = font.render(str(text),True,color)
        rect = rendered.get_rect(**{anchor:pos})
        self.screen.blit(rendered,rect)
        return rect

    def icon(self, kind, center, size=22, color=TEAL):
        if kind in ('weather','clear','cloudy','rain','storm','fog','snow'):
            from .guild_art import icon
            image = icon(self.pg,'cloudy' if kind=='weather' else kind,size)
        else:
            key = (kind,color,size)
            if key not in self.art.symbols:
                self.art.symbols[key] = glyph(self.pg,*key)
            image = self.art.symbols[key]
        self.screen.blit(image,image.get_rect(center=center))

    def box(self, rect, color=LIFT, border=None, radius=7):
        rect = self.pg.Rect(rect)
        self.pg.draw.rect(self.screen,color,rect,border_radius=radius)
        if border:
            self.pg.draw.rect(self.screen,border,rect,1,border_radius=radius)
        return rect

    def button(self, rect, token, text='', icon='', active=False, enabled=True):
        rect = self.pg.Rect(rect).clip(self.screen.get_rect())
        hover = enabled and rect.collidepoint(self.term._last_mouse)
        bg = TEAL if active else (255,244,211) if hover else LIFT
        self.box(rect,bg,TEAL if active else EDGE,3)
        ink = DIM if not enabled else PANEL if active else INK
        if icon and text:
            x = rect.x+17
            self.icon(icon,(x,rect.centery),20,ink)
            self.label(text,(x+15,rect.centery),15,ink,True,width=rect.width-36)
        elif icon:
            self.icon(icon,rect.center,min(23,rect.height-4),ink)
        else:
            self.label(text,rect.center,15,ink,True,'center',rect.width-8)
        if enabled and rect.width>0 and rect.height>0:
            self.term._ui_target(rect,token)
        return rect
