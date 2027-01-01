"""One timber threshold plate per orientation and physical lock state."""
from functools import lru_cache


@lru_cache(maxsize=4)
def leaf(pg, closed, horizontal):
    out = pg.Surface((90,28),pg.SRCALPHA)
    d = pg.draw
    ink,oak,edge = (45,29,19),(118,75,42),(175,132,79)
    d.rect(out,ink,(0,7,90,14))
    d.rect(out,oak,(0,9,90,9))
    d.line(out,edge,(0,10),(89,10))
    for x in (0,81):
        d.rect(out,ink,(x,1,9,26))
        d.rect(out,edge,(x+2,4,5,20))
    end = 80 if closed else 23
    d.rect(out,ink,(7,3,end-3,22))
    for x in range(9,end-3,7):
        d.rect(out,oak,(x,5,6,18))
        d.line(out,edge,(x,5),(x,22))
    if closed:
        d.rect(out,ink,(55,8,12,11))
        d.rect(out,(237,192,104),(57,10,8,7))
    return out if horizontal else pg.transform.rotate(out,90)


@lru_cache(maxsize=4)
def texture(pg,closed,horizontal):
    art = leaf(pg,closed,horizontal)
    return f"core:room_leaf:{closed}:{horizontal}",1,pg.image.tobytes(art,"RGBA"),*art.get_size()
