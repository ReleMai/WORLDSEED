"""48px pier tiles. Run export_furnishings.py first for the PixelLab fittings."""
from pathlib import Path
import pygame as pg

OUT = Path(__file__).resolve().parents[1]/'worldseed/assets/sprites/structures'
INK, EDGE, WOOD, OAK, LIGHT = '#281916','#57301c','#96572f','#bd7840','#efb76d'
IRON, BRASS = '#364446','#d69e53'


def beam(s,a,b):
    for width,c in [(6,INK),(4,WOOD),(2,OAK)]:
        pg.draw.line(s,c,a,b,width)
    pg.draw.line(s,LIGHT,a,b)


def deck():
    s=pg.Surface((48,48),pg.SRCALPHA)
    s.fill('#3f3029')
    for i in range(8):
        y=i*6
        pg.draw.rect(s,('#966949','#976541','#a5714b','#8c5e3e','#986846')[i%5],(0,y,48,5))
        pg.draw.line(s,'#c1905e',(0,y),(47,y))
        pg.draw.line(s,'#66462e',(0,y+4),(47,y+4))
        for j in range(5):
            x=(17*i+23*j)%45
            pg.draw.line(s,'#795034' if j%2 else '#af7e54',(x,y+1+j%3),(x+2+j*3,y+1+j%3))
        for x in (5,42):
            pg.draw.rect(s,INK,(x,y+2,2,2))
            s.set_at((x,y+2),'#aeac8d')
    for x,y in ((12,14),(33,38)):
        pg.draw.ellipse(s,'#6b462d',(x-4,y-1,9,3))
        pg.draw.line(s,'#a96c42',(x-2,y),(x+2,y))
        s.set_at((x,y),EDGE)
    return s


def fitting(s, kind, x, y, width):
    src=pg.image.load(OUT.parent / 'interiors/guild' / (kind+'.png'))
    height = round(width*src.get_height()/src.get_width())
    shade = pg.Surface((width,height),pg.SRCALPHA)
    pg.draw.ellipse(shade,(24,13,11,135),(0,height//2,width,height//2))
    s.blit(shade,(x,y+2))
    s.blit(pg.transform.smoothscale(src,(width,height)),(x,y))


def draw():
    pg.image.save(deck(),str(OUT/'port_deck.png'))
    s=deck()
    fitting(s,'ironbound_coffer',2,3,44)
    pg.image.save(s,str(OUT/'port_crate.png'))
    s=deck()
    pg.draw.rect(s,INK,(7,14,34,29))
    pg.draw.rect(s,'#164143',(8,15,32,27))
    for i in range(0,58,6):
        for sign in (1,-1):
            start=max(0,i-26)
            end=min(32,i)
            a=8 if sign>0 else 40
            pg.draw.line(s,'#d5ba85',(a+sign*start,15+i-start),(a+sign*end,15+i-end))
    for x in (7,41):
        beam(s,(x,6),(x,41))
        for y in (9,38):
            pg.draw.circle(s,BRASS,(x,y),3)
            pg.draw.circle(s,LIGHT,(x-1,y-1),1)
    beam(s,(7,12),(41,12))
    for x in (10,37):
        pg.draw.line(s,INK,(24,12),(x,40),2)
        pg.draw.line(s,LIGHT,(24,12),(x,40))
    fitting(s,'rope_winch',13,0,22)
    pg.image.save(s,str(OUT/'port_net.png'))
    s=deck()
    for x in (7,40):
        beam(s,(x,9),(x,37))
        beam(s,(x-3,37),(x+3,37))
    beam(s,(4,10),(43,10))
    for x in (7,40):
        for i in range(3):
            pg.draw.line(s,'#d7b981',(x-3,6+i*2),(x+3,9+i*2))
    for x,y in ((15,19),(24,23),(33,20)):
        pg.draw.line(s,'#ffdead',(x,8),(x,y+2))
        pg.draw.polygon(s,INK,[(x,y-2),(x+4,y+6),(x+1,y+12),(x+3,y+15),(x-3,y+15),(x-1,y+11),(x-4,y+6)])
        pg.draw.ellipse(s,'#89aeab',(x-3,y,6,10))
        pg.draw.line(s,'#38616a',(x+2,y+1),(x+2,y+8))
        pg.draw.line(s,'#bc7654',(x-2,y+4),(x+1,y+4))
        pg.draw.polygon(s,'#668f94',[(x,y+9),(x-2,y+14),(x+2,y+14)])
        pg.draw.line(s,'#e5e2c8',(x-1,y+2),(x-1,y+7))
        s.set_at((x+1,y+2),INK)
    pg.image.save(s,str(OUT/'port_rack.png'))
    s=pg.Surface((48,48),pg.SRCALPHA)
    for inset,c in ((0,INK),(2,WOOD),(4,LIGHT),(6,EDGE)):
        pg.draw.polygon(s,c,[(1+inset,29),(10,19+inset),(34,19+inset),(47-inset,30),
                             (35,43-inset),(9,43-inset)])
    for x in (12,30,36):
        pg.draw.line(s,OAK,(x,24),(x,38),3)
    beam(s,(22,4),(22,35))
    pg.draw.polygon(s,'#b44128',[(22,1),(35,3),(22,6)])
    pg.draw.polygon(s,INK,[(23,5),(42,28),(25,32),(5,26)])
    pg.draw.polygon(s,'#f6e0b2',[(24,7),(40,27),(25,30)])
    pg.draw.polygon(s,'#c99d68',[(20,10),(19,28),(7,25)])
    pg.draw.polygon(s,'#498080',[(25,22),(37,24),(39,27),(25,26)])
    pg.draw.line(s,'#ffedce',(8,25),(20,11))
    pg.image.save(s,str(OUT/'port_skiff.png'))


if __name__ == '__main__':
    draw()
