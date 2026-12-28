"""Paint the two brass and leather field tools at a 32-pixel design scale."""
from pathlib import Path
import pygame as pg

ROOT = Path(__file__).resolve().parents[1] / "worldseed/assets/sprites/ui/gpu_controls"


def plate(surface, bounds, colors):
    rect = pg.Rect(bounds)
    for color in colors:
        pg.draw.rect(surface, color, rect, border_radius=2)
        rect.inflate_ip(-2, -2)


def paint(surface, path):
    """Glaze with side light, fine wood grain and cast shadows."""
    s = pg.transform.scale(surface,(128,128))
    for y in range(128):
        for x in range(128):
            r,g,b,a=s.get_at((x,y))
            if not a:
                continue
            gleam = 20 - (x + 2*y)*.11 + ((x*31+(y//3)*67) % 19-9)*.63
            if y%4 == 0:gleam += 9
            tint = tuple(min(255,max(0,round(c+gleam))) for c in (r,g,b))
            s.set_at((x,y),(*tint,a))
    pg.image.save(s,str(path))


def draw():
    ink, brass, shine = '#1e1716', '#c98335', '#f5d383'
    leather = [ink, '#643328', '#aa5732', '#81402a']
    s = pg.Surface((32,32), pg.SRCALPHA)
    plate(s,(5,3,22,27),leather)
    plate(s,(6,20,20,9),[ink,'#bc8847','#e6c288'])
    pg.draw.line(s, '#916637',(9,25),(25,25))
    pg.draw.polygon(s,'#9a3029',[(18,23),(22,23),(22,31),(20,29),(18,31)])
    plate(s,(4,2,24,23),leather)
    plate(s,(5,3,5,21),[ink,'#a76534','#713924'])
    for y in (5,18):
        plate(s,(4,y,6,4),[ink,brass])
        pg.draw.line(s,shine,(5,y+1),(8,y+1))
    for r,c in ((7,ink),(6,brass),(5,'#226461'),(3,shine)):
        pg.draw.polygon(s,c,[(18,13-r),(18+r,13),(18,13+r),(18-r,13)])
    plate(s,(24,11,6,6),[ink,brass,shine])
    paint(s,ROOT/'journal.png')
    s.fill((0,0,0,0))
    plate(s,(2,4,28,24),[ink,'#96602f','#533225','#273c3c','#1c3031'])
    for y,x in ((10,19),(16,11),(22,17)):
        pg.draw.line(s,ink,(5,y),(26,y),3)
        pg.draw.line(s,brass,(6,y),(25,y))
        for r,c in [(4,ink),(3,brass),(2,shine),(1,'#855329')]:
            pg.draw.circle(s,c,(x,y),r)
        pg.draw.line(s,'#fff1bd',(x-2,y-1),(x,y-2))
    paint(s,ROOT/'options.png')


if __name__ == '__main__':
    draw()
