"""Bounded exterior shell read models derived from authoritative buildings."""
from __future__ import annotations

from dataclasses import dataclass


def enclosed_shell(structure) -> bool:
    return bool(structure and getattr(structure,"enclosed",False)
                and not getattr(structure,"destroyed",False)
                and int(getattr(structure,"condition",100))>0
                and getattr(structure,"footprint",()))


@dataclass(frozen=True,slots=True)
class BuildingShell:
    uid: str
    settlement_id: str
    function: str
    content_id: str
    footprint: tuple[tuple[int,int],...]
    entrance: tuple[int,int] | None
    door_uid: str
    orientation: int
    building_form: str
    bounds: tuple[int,int,int,int]
    entrances: tuple[tuple[int,int], ...] = ()
    door_uids: tuple[str, ...] = ()
    regional_style: str = ""

    def wall_base(self, x, y, radius):
        """Local solid at foot level. Recess rear eaves and preserve side jambs."""
        if (x,y) == self.entrance or (x,y) in getattr(self,'entrances',()):
            return (0.,0.,1.,1.)
        cells = self.footprint
        # A body's centre must stay clear of the side masonry, even when
        # walking exactly parallel. Only the thin plinth projects south.
        return (0. if (x-1,y) in cells else .025,
                0. if (x,y-1) in cells else radius,
                1. if (x+1,y) in cells else .975,
                1. if (x,y+1) in cells else .94)

    @property
    def door_side(self) -> str:
        return self.door_side_at(self.entrance)

    def door_side_at(self, cell):
        if cell is None:return "south"
        x,y=cell
        directions=[side for dx,dy,side in ((0,-1,"north"),(1,0,"east"),(0,1,"south"),(-1,0,"west"))
                    if (x+dx,y+dy) not in self.footprint]
        if len(directions)==1:return directions[0]
        left,top,right,bottom=self.bounds
        return min(((abs(y-top),"north"),(abs(x-right),"east"),(abs(y-bottom),"south"),(abs(x-left),"west")),key=lambda r:r[0])[1]


def shell_from_plan(structure,settlement_id:str,pieces=()) -> BuildingShell | None:
    if not enclosed_shell(structure):return None
    cells=tuple(sorted({(int(x),int(y)) for x,y in structure.footprint},key=lambda p:(p[1],p[0])))
    doors=sorted((p for p in pieces if p.structure_plan_id==structure.uid and p.role=="entrance"),key=lambda p:p.uid)
    entrance=tuple(map(int,structure.entrance)) if structure.entrance is not None else None
    selected=next((p for p in doors if entrance==(int(p.x),int(p.y))),doors[0] if doors else None)
    if entrance is None and selected is not None:entrance=(int(selected.x),int(selected.y))
    doors.sort(key=lambda p: p is not selected)
    xs=[x for x,_ in cells];ys=[y for _,y in cells]
    return BuildingShell(str(structure.uid),str(settlement_id),str(structure.function),str(structure.content_id),
        cells,entrance,selected.uid if selected is not None else "",int(getattr(structure,"orientation",0)),
        str(getattr(structure,"building_form","rectangular")),(min(xs),min(ys),max(xs),max(ys)),
        tuple((int(p.x),int(p.y)) for p in doors),tuple(p.uid for p in doors))


def frontage_candidates(shell:BuildingShell, door_uid: str = "") -> tuple[tuple[int,int],...]:
    entrance = shell.entrance
    if door_uid and door_uid != shell.door_uid:
        if door_uid not in shell.door_uids:
            return ()
        entrance = shell.entrances[shell.door_uids.index(door_uid)]
    if entrance is None:return ()
    x,y=entrance;occupied=set(shell.footprint)
    return tuple((x+dx,y+dy) for dx,dy in ((0,1),(-1,0),(1,0),(0,-1)) if (x+dx,y+dy) not in occupied)
