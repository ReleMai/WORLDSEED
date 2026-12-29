"""An integer overlay on surface tiles, shared by overland commands and the atlas.

Pointy tops, axial coordinates. A full hex contains exactly 120 tile centres.
The grid has no terrain, roads, people or discovery state of its own.
"""
from __future__ import annotations
from dataclasses import dataclass

from worldseed.core.coords import WorldPos

WIDTH, ROW = 12, 10
HALF = WIDTH//2
OFFSETS = ((1,0),(0,1),(-1,1),(-1,0),(0,-1),(1,-1))
VERTICES = ((0,-2*ROW/3),(HALF,-ROW/3),(HALF,ROW/3),
            (0,2*ROW/3),(-HALF,ROW/3),(-HALF,-ROW/3))


@dataclass(frozen=True,slots=True)
class Hex:
    q: int
    r: int

    @property
    def center(self) -> WorldPos:
        return WorldPos(WIDTH*self.q+HALF*self.r,ROW*self.r)

    def neighbors(self):
        return tuple(Hex(self.q+dq,self.r+dr) for dq,dr in OFFSETS)

    def distance(self,other: Hex) -> int:
        dq,dr = self.q-other.q,self.r-other.r
        return max(abs(dq),abs(dr),abs(dq+dr))

    def toward(self,other: Hex) -> Hex:
        """A heading selects one neighbor, never a route through unseen space."""
        if self==other:
            return self
        goal = other.center
        return min(self.neighbors(),key=lambda h:(h.distance(other),
                   (h.center.x-goal.x)**2+(h.center.y-goal.y)**2))


def at(x:int,y:int) -> Hex:
    # Cube-round the inverse transform using one common denominator. Stable
    # half-open edges avoid different results at negative coordinates or seams.
    size = WIDTH*ROW
    q = x*ROW-y*HALF
    r = y*WIDTH
    s = -q-r
    a,b,c = (q+size//2)//size,(r+size//2)//size,(s+size//2)//size
    if a+b+c:
        da,db,dc = abs(a*size-q),abs(b*size-r),abs(c*size-s)
        if da>=db and da>=dc:
            a = -b-c
        elif db>=dc:
            b = -a-c
    return Hex(a,b)


def containing(point) -> Hex:
    return at(point.x,point.y)


def in_bounds(left,top,width,height):
    """Iterate intersecting rows only, including partially visible edge hexes."""
    for r in range((top-ROW)//ROW+1,(top+height+ROW-1)//ROW+1):
        offset = HALF*r
        for q in range((left-HALF-offset)//WIDTH,(left+width+HALF-offset-1)//WIDTH+1):
            yield Hex(q,r)
