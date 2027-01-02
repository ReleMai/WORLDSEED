"""Use a bounded atlas for reputation, relationship ranks and banners."""
from functools import lru_cache
from .field_style import ART
from .book_spread import _label, TEAL, INK


@lru_cache(maxsize=2)
def _sheet(name):
    import pygame as pg
    return pg.image.load(ART/"gatehouse"/(name+".png"))


def rank(score):
    return min(10,max(0,(score+9)//10))


def draw(t,entry,route,box):
    data=route.payload
    pg=t.pg
    if entry.key.startswith("faction:"):
        uid=entry.key.partition(":")[2]
        faction=data.get("banners",{}).get(uid)
        if not faction:
            return False
        index=faction.badge_id
        mark=_sheet("badges").subsurface((index%12*40,index//12*44,40,44))
        scale=max(1,box.h//44)
        badge=pg.transform.scale(mark,(40*scale,44*scale))
        t.screen.blit(badge,badge.get_rect(center=box.center))
        return True
    person=data.get("people",{}).get(entry.speaker)
    if not person or box.w<338 or box.h<103:
        return False
    from worldseed.systems.conversation import attitude
    from .lore_book import _likeness
    size=min(box.h,box.w//3)
    if not _likeness(t,route,entry,pg.Rect(box.x,box.centery-size//2,size,size)):
        return False
    rel=person.relationships.get("player",{})
    atlas=_sheet("ties")
    label=attitude(person)
    i=("Frightened","Wary","Acquaintance","Friendly","Friend").index(label)
    x=box.x+size+14
    t.screen.blit(atlas,(x,box.y),((i+4)*20,0,20,20))
    _label(t,label,(x+25,box.y+10),13,TEAL,box.right-x-25,bold=True)
    pitch=min(21,(box.right-x-69)//10,(box.h-23)//4)
    for index,key in enumerate(("trust","respect","affection","fear")):
        level=rank(rel.get(key,0))
        y=box.y+23+index*(box.h-23)//4
        _label(t,key.title(),(x,y+pitch//2),12,INK,67)
        face=pg.transform.scale(atlas.subsurface((index*20,0,20,20)),(pitch-1,pitch-1))
        dim=face.copy()
        dim.fill((53,56,64,165),special_flags=pg.BLEND_RGBA_MULT)
        for j in range(10):
            t.screen.blit(face if j<level else dim,(x+69+j*pitch,y))
    return True
