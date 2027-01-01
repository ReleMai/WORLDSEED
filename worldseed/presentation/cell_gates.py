"""Read-only barred leaves for the two custody rooms, aligned to actual wall ends."""
from functools import lru_cache


def visible(sim, plan, admitted):
    if plan.function not in ("prison","stockade"):
        from worldseed.systems.workroom_doors import visible as openings
        return openings(sim,plan,admitted)
    from worldseed.systems.outlaws import active
    district = next((row for row in active(sim)
                     if row["sites"].get(plan.function) == plan.building_id),None)
    if not district:
        return ()
    # custody.locked() may release a player at the end of a sentence. Only
    # its authoritative room records are safe to read from presentation.
    occupied = {c["room"] for c in district["captives"].values() if c["site"] == plan.function}
    from worldseed.systems.cell_doors import bounds
    if plan.function=="prison" and not district.get("evidence_open"):
        from worldseed.systems.watch_evidence import room_in
        if evidence := room_in(plan):
            occupied.add(evidence.uid)
    gates = []
    for room in plan.rooms:
        aperture = bounds(plan, room)
        if aperture:
            a, b, c, e = aperture
            if admitted((a+c)//2, (b+e)//2):
                gates.append((room.uid, aperture, room.uid in occupied))
    return tuple(gates)


@lru_cache(maxsize=4)
def plate(pg, locked):
    # Front-facing ironwork with a narrow side profile. The unlocked leaf
    # retracts to the upper jamb, leaving the passage visibly open.
    out = pg.Surface((46,100),pg.SRCALPHA)
    ink, iron, light = (23,20,26), (84,85,98), (177,175,178)
    brass, gold = (169,94,31), (254,205,87)
    d = pg.draw

    def beam(x,y,w,h):
        d.rect(out,ink,(x,y,w,h))
        d.rect(out,iron,(x+1,y+1,w-2,h-2))
        d.line(out,light,(x+2,y+1),(x+w-3,y+1))
        d.line(out,light,(x+1,y+2),(x+1,y+h-3))

    end = 95 if locked else 23
    for x in (5,13,21,29,37):
        beam(x,4,5,end)
    for y in ((0,19,72,92) if locked else (0,17,92)):
        beam(1,y,44,8)
        for x in (6,22,38):
            d.circle(out,ink,(x,y+4),2)
            d.circle(out,light,(x,y+3),1)
    if locked:
        d.rect(out,ink,(14,34,18,23),border_radius=8)
        d.rect(out,light,(16,36,14,16),3,border_radius=7)
        d.rect(out,ink,(11,45,24,20),border_radius=3)
        d.rect(out,brass,(13,47,20,16),border_radius=2)
        d.rect(out,gold,(14,48,18,4))
        d.circle(out,ink,(23,54),3)
        d.polygon(out,ink,((23,54),(20,60),(26,60)))
    return out


@lru_cache(maxsize=4)
def texture(pg, locked):
    art = plate(pg,locked)
    return "core:cell_gate:"+str(int(locked)),1,pg.image.tobytes(art,"RGBA"),*art.get_size()
