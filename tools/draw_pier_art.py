"""Original 48px timber deck, lift net, rack, sea chest and skiff tiles."""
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
    s.fill(INK)
    for i in range(6):
        y=i*8
        pg.draw.rect(s,EDGE,(0,y,48,7))
        pg.draw.rect(s,('#966038','#aa6d3d','#9e6339')[i%3],(0,y+1,48,5))
        pg.draw.line(s,OAK,(0,y+1),(47,y+1))
        for j in range(6):
            x=(17*i+21*j)%42
            pg.draw.line(s,'#7b4828' if j%2 else '#ca8952',(x,y+2+j%4),(x+4+j,y+2+j%4))
        for x in (5,42):
            pg.draw.circle(s,INK,(x,y+4),1)
            s.set_at((x,y+3),BRASS)
    for p in [(3,3),(44,44)]:
        for r,c in ((4,INK),(3,LIGHT),(2,WOOD),(1,OAK)):
            pg.draw.circle(s,c,p,r)
    return s


def draw():
    pg.image.save(deck(),str(OUT/'port_deck.png'))
    s=deck()
    pg.draw.rect(s,INK,(7,8,34,33),border_radius=3)
    pg.draw.rect(s,EDGE,(9,10,30,28))
    for y in (11,16,21,26,31):
        pg.draw.rect(s,OAK if y<24 else WOOD,(10,y,28,4))
        pg.draw.line(s,LIGHT if y<24 else OAK,(11,y),(37,y))
    for x in (12,33):
        pg.draw.rect(s,IRON,(x,10,4,29))
        for y in (12,19,33,36):s.set_at((x+1,y),LIGHT)
    pg.draw.rect(s,INK,(8,24,31,3))
    pg.draw.rect(s,BRASS,(21,22,6,9))
    pg.draw.circle(s,INK,(24,26),2)
    pg.image.save(s,str(OUT/'port_crate.png'))
    s=deck()
    pg.draw.rect(s,'#164143',(7,7,34,34))
    for i in range(0,64,6):
        for sign in (1,-1):
            start=max(0,i-32)
            end=min(32,i)
            a=8 if sign>0 else 40
            pg.draw.line(s,'#d5ba85',(a+sign*start,8+i-start),(a+sign*end,8+i-end))
    for x in (7,41):
        beam(s,(x,6),(x,41))
        for y in (9,38):
            pg.draw.circle(s,BRASS,(x,y),3)
            pg.draw.circle(s,LIGHT,(x-1,y-1),1)
    pg.image.save(s,str(OUT/'port_net.png'))
    s=deck()
    for x in (7,40):
        beam(s,(x,9),(x,37))
        beam(s,(x-3,37),(x+3,37))
    beam(s,(4,10),(43,10))
    for x,y in ((15,19),(24,23),(33,20)):
        pg.draw.line(s,'#ffdead',(x,8),(x,y+2))
        pg.draw.polygon(s,INK,[(x,y-2),(x+4,y+6),(x+1,y+12),(x+3,y+15),(x-3,y+15),(x-1,y+11),(x-4,y+6)])
        pg.draw.ellipse(s,'#89aeab',(x-3,y,6,10))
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
