"""Visual phase only. The chart's known survey remains the sole weather source."""
from functools import lru_cache
from math import sin


@lru_cache(maxsize=16)
def _bank(pg,variant,storm):
    # Layered gouache-like washes. The edges are soft, the center remains
    # translucent so roads, relief and player marks can still be read.
    src=pg.Surface((112,60),pg.SRCALPHA)
    offset=variant*5
    for x,y,r in ((31,37,15),(64+offset,35,18),(49+offset,28,21),(82,39,11)):
        for inset in range(0,r,2):
            value=(197 if storm else 206)+inset
            alpha=13+164*inset//r
            pg.draw.circle(src,(value-18,value,value+18,alpha),(x,y),r-inset)
    shade=pg.Surface(src.get_size(),pg.SRCALPHA)
    for y in range(24,56):
        pg.draw.line(shade,(32,50,81,(y-23)*3),(16,y),(96,y))
    shade.blit(src,(0,0),special_flags=pg.BLEND_RGBA_MIN)
    src.blit(shade,(0,0))
    return pg.transform.smoothscale(pg.transform.smoothscale(src,(38,20)),(143,71))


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
        cell=(a//111,b//74)
        if cell in occupied:
            continue
        occupied.add(cell)
        seed=x*31+y*19
        wind=sample.get('wind_dx',0)/1024*sample.get('wind_speed',0)/100
        wave=seconds*(.35+abs(wind)*.4)+seed
        dx=round((9+abs(wind)*12)*sin(wave))
        dy=round(5*sin(wave*.65))
        cx,cy=rect.x+a+dx,rect.y+b+dy
        cloud=_bank(pg,seed%3,depth>=4)
        cloud.set_alpha(min(255,round(55+cover*1.9+depth*6)))
        screen.blit(cloud,cloud.get_rect(center=(cx,cy)))
        if depth:
            snow=sample.get('snow',0) or sample.get('kind')=='snow'
            speed=25 if snow else 88
            for i in range(min(15,3+depth)):
                fall=(seconds*(speed+i)+(seed*17+i*31+i*i*7)%131)%39
                u=round(cx+(i*29+seed)%74-37+wind*fall*.48)
                v=round(cy+12+fall)
                if snow:
                    pg.draw.circle(screen,(219,238,248),(u+round(sin(wave+i)*4),v),1+i%2)
                else:
                    pg.draw.line(screen,(128,193,234),(u,v),(u+round(wind*5),v+5+i%5))
