"""Visual phase only. The chart's known survey remains the sole weather source."""
from functools import lru_cache
from math import sin

from .guild_art import icon


@lru_cache(maxsize=12)
def _cloud(kind,size):
    # Weather marks share the legend's art. Never change the cached UI icon.
    import pygame as pg
    return icon(pg,kind,size).copy()


def weather_ink(pg,screen,survey,rect,tick):
    """Drifting clouds, rain and snow anchored to known weather observations."""
    view=survey.view
    occupied=set()
    seconds=tick/1000
    for x,y,sample in survey.observations.values():
        depth=int(sample.get('rain',0))
        cover=sample.get('cloud_cover',0)
        if not depth and cover<14:
            continue
        a=round((x-view.left+.5)*rect.width/view.span)
        b=round((y-view.top+.5)*rect.height/view.height)
        cell=(a//167,b//116)
        if cell in occupied:
            continue
        occupied.add(cell)
        seed=x*31+y*19
        wind=sample.get('wind_dx',0)/1024*sample.get('wind_speed',0)/100
        wave=seconds*(.35+abs(wind)*.4)+seed
        dx=round((9+abs(wind)*12)*sin(wave))
        dy=round(5*sin(wave*.65))
        cx,cy=rect.x+a+dx,rect.y+b+dy
        kind=sample.get('kind')
        sky = 'storm' if kind=='storm' else 'fog' if kind=='fog' else 'cloudy'
        cloud=_cloud(sky,41+seed%3*8)
        cloud.set_alpha(min(174,round(20+cover*.9+depth*4)))
        screen.blit(cloud,cloud.get_rect(center=(cx,cy)))
        if depth:
            snow=sample.get('snow',0) or sample.get('kind')=='snow'
            speed=25 if snow else 88
            for i in range(min(15,3+depth)):
                fall=(seconds*(speed+i)+(seed*17+i*31+i*i*7)%131)%39
                u=round(cx+(i*29+seed)%46-23+wind*fall*.48)
                v=round(cy+12+fall)
                if snow:
                    pg.draw.circle(screen,(219,238,248),(u+round(sin(wave+i)*4),v),1+i%2)
                else:
                    pg.draw.line(screen,(128,193,234),(u,v),(u+round(wind*5),v+5+i%5))
