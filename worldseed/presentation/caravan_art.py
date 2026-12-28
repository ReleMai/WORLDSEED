"""Road parties projected from the visible part of one shipment's route."""
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import blake2b

from worldseed.systems.appearance import default_appearance
from .actor_poses import Pose, heading
from .draft_ox import COATS, DraftOx
from .character_attire import INK, BRASS, WOOL, ramp
from .character_models import CharacterLook, custom_look
from .character_rig import Figure
from .merchant_art import LIVERIES, merchant, miniature
from .wagon_art import Wagon, SIZE


@dataclass(frozen=True,slots=True)
class CaravanLook:
    kind: str
    color: int
    pose: Pose
    person: CharacterLook | None = None
    loaded: bool = False
    front_hitch: bool = False
    coat: int = 0

    @property
    def size(self):
        if self.kind=='wagon':
            return SIZE[0]/66,SIZE[1]/66
        if self.kind=='ox':
            return 2.,1.875 if self.front_hitch else 1.5
        return 1.55,1.55


def _variant(uid,role,n):
    key=f'caravan-livery:{uid}:{role}:{n}'.encode()
    return int.from_bytes(blake2b(key,digest_size=4).digest(),'big')


@lru_cache(maxsize=384)
def _crew(uid,role,index):
    """Stable local wardrobe only. Crew proxies own no loot or simulation state."""
    variant=_variant(uid,role,index)
    if role=='leader':
        return merchant(uid,variant)[1]
    appearance=default_appearance(variant%8)
    appearance['hair_color']=('raven','walnut','chestnut','copper','ash')[(variant//8)%5]
    appearance['hair']=('bob','crop','swept','braid')[(variant//40)%4]
    appearance['tunic']=('ochre','linen','pine','slate')[(variant//160)%4]
    gear={}
    if role=='guard':
        gear={'head':'core:iron_helmet','body':'core:iron_lamellar_vest',
              'hand':'core:iron_sword','offhand':'core:wood_round_shield',
              'legs':'core:reinforced_gaiters'}
    sex='female' if variant&1024 else 'male'
    return custom_look(sex,appearance,gear)


def member(view,kind,index=0,pose=Pose()):
    identity=getattr(view,'leader','') or view.uid
    person=_crew(identity if kind=='leader' else view.uid,kind,index) if kind in ('guard','leader','porter') else None
    color=_variant(identity,'colors',0)%len(LIVERIES)
    loaded=kind=='wagon' and sum(n for _,n in view.goods)>index
    coat=_variant(view.uid,'ox',index)%len(COATS) if kind=='ox' else 0
    return CaravanLook(kind,color,pose,person,loaded,coat=coat)


def leader_portrait(pg,view,size=128):
    identity=getattr(view,'leader','') or view.uid
    return miniature(pg,identity,_variant(identity,'leader',0),member(view,'leader').color,size)


def _slots(view):
    """Slot zero is the leader. Each team uses ox, axle and tail cells."""
    yield 'leader',0,0
    for n in range(min(view.wagons,len(view.trail)//3+1)):
        yield 'ox',n,n*3+1
        yield 'wagon',n,n*3+2
    offset=view.wagons*3+1
    for n in range(min(len(view.trail),view.porters)):
        yield 'porter',n,offset+n
    for n in range(min(len(view.trail),view.guards)):
        yield 'guard',n,offset+view.porters+n


def party(view,admitted):
    """Use route tangents at bends. No member is drawn from remembered cells."""
    from .worldspace import WorldFoot
    from .worldspace_adapter import PreparedActor
    cells=((view.x,view.y),*view.trail)
    positions={slot:(x,y) for slot,x,y in view.crew_spots}
    if view.leader_spot:
        positions[0]=view.leader_spot
    for role,index,i in _slots(view):
        if i>=len(cells):
            break
        x,y=cells[i]
        stationed = i in positions and abs(positions[i][0]-x)+abs(positions[i][1]-y)<=(2 if not i else 1)
        if stationed:
            x,y=positions[i]
        if (x,y,view.z) not in admitted:
            continue
        dx,dy=heading(cells[i-1][0]-x,cells[i-1][1]-y) if i else heading(view.dx,view.dy)
        ox,oy=.5,.5
        if stationed:
            # The captain greets arrivals face-on. Escorts face the street.
            dx,dy=(0,1) if role=='leader' else (cells[i][0]-x,1)
            if (x,y-1) in cells:
                oy=.86
        elif role=='wagon' and i+1<len(cells):
            # Centre a two-cell bed towards its actual tail. Its footprint
            # remains anchored to the admitted axle cell even on a corner.
            tx,ty=cells[i+1]
            if (tx,ty,view.z) in admitted:
                ox+=max(-1,min(1,tx-x))*.43
                oy+=max(-1,min(1,ty-y))*.43
        elif role in ('guard','leader','porter'):
            side=.33 if i%2 else -.33
            ox+=dy*side
            oy-=dx*side
            if role=='leader':
                # A diagonal forward and lateral step must stay in this
                # member's admitted cell, including at the edge of sight.
                ox=min(.95,max(.05,ox+dx*.26))
                oy=min(.95,max(.05,oy+dy*.26))
        elif role=='ox':
            if view.stopped and i+1<len(cells):
                # A tied team lines up with its shafts, even if the captain
                # has already turned the corner on foot.
                dx,dy=heading(x-cells[i+1][0],y-cells[i+1][1])
            ox+=dx*(-.10 if index else .12)
            oy+=dy*.12
        uid=f"caravan:{view.uid.removeprefix('caravan:')}:{role}:{index}"
        look=member(view,role,index,Pose(dx,dy))
        if (role=='ox' and (dx,dy)==(0,1) and i+1<len(cells)
                and cells[i+1]==(x,y-1) and (x,y-1,view.z) in admitted):
            look=replace(look,front_hitch=True)
        yield PreparedActor(uid,'core:caravan_'+role,WorldFoot(x+ox,y+oy,view.z),True,look=look)


def visible_party(sim,admitted,limit):
    if not getattr(sim.state,'caravans',None) or limit<=0:
        return
    from worldseed.systems.caravan_trade import visible_caravans
    for view in visible_caravans(sim):
        for actor in party(view,admitted):
            yield actor
            limit-=1
            if limit<=0:
                return


class CrewFigure(Figure):
    def __init__(self,pg,look):
        super().__init__(pg,replace(look.person,pose=look.pose))
        self.role=look.kind
        self.dye=ramp(LIVERIES[look.color])
        if self.role=='leader':
            self.jacket=self.dye
        elif self.role=='porter':
            self.jacket=ramp((167,120,81))

    def jacket_layer(self):
        super().jacket_layer()
        x,y=self.neck
        u,v=self.hip
        if self.role=='leader':
            for s in (-1,1):
                self.line(INK,(x+s*13,y+4),(x+s*9,y-1),(x,y+12),w=6)
                self.line(WOOL,(x+s*13,y+4),(x+s*9,y-1),(x,y+12),w=4)
                self.line(BRASS,(x+s*13,y+5),(x+s*10,y+2),(x,y+14))
                self.line(BRASS,(u+s*11,v+9),(u+s*5,v+11),(u,v+12),w=2)
            self.line(INK,(x-7,y+4),(u+7,v-4),w=7)
            self.line((103,51,30),(x-7,y+4),(u+7,v-4),w=5)
            self.line(self.dye[5],(x-8,y+4),(u+6,v-4))
            for radius,shade in ((4,INK),(3,BRASS),(2,self.dye[3]),(1,WOOL)):
                self.dot(shade,(x,y+12),radius)
        elif self.role=='guard':
            # The same diamond as the wagon identifies its escort in a garrison.
            self.line(INK,(x-9,y+3),(x+9,y+3),w=7)
            self.line(self.dye[3],(x-9,y+2),(x+9,y+2),w=5)
            self.poly(self.dye[3],(x-8,y+4),(x+8,y+4),(x+6,y+15),(x,y+20),(x-6,y+15),border=INK)
            self.poly(BRASS,(x,y+5),(x+5,y+11),(x,y+16),(x-5,y+11))
            self.dot(self.dye[1],(x,y+11),2)
        elif self.role=='porter':
            # The bundle rides behind the shoulder, held by a diagonal strap.
            self.line(INK,(x-8,y+4),(u+6,v-5),w=4)
            self.line(WOOL,(x-8,y+4),(u+6,v-5),w=2)
            if self.y<=0:
                bx=x-round(13*self.x)
                leather=ramp((163,96,44))
                r=self.pg.Rect(bx-9,y+2,19,23)
                self.d.rect(self.image,leather[2],r,border_radius=4)
                self.d.rect(self.image,INK,r,1,border_radius=4)
                self.line(INK,(bx-10,y+4),(bx+10,y+4),w=9)
                self.line(WOOL,(bx-10,y+4),(bx+10,y+4),w=7)
                for side in (-6,6):
                    self.line(leather[1],(bx+side,y),(bx+side,y+22),w=3)
                    self.dot(BRASS,(bx+side,y+14),1)

    def finish_action(self):
        if self.role=='porter':
            x,y=self.chin
            self.line(INK,(x-11,y-14),(x,y-18),(x+9,y-15),w=6)
            self.line(self.dye[3],(x-11,y-15),(x,y-19),(x+9,y-16),w=4)
            self.line(self.dye[5],(x-9,y-17),(x,y-20),(x+6,y-18))
            if self.y>0:
                # The bedroll peeks over the outer shoulder on arrival.
                bx=x-round(self.x*14) if self.x else x-16
                by=self.neck[1]+5
                for r,c in ((7,INK),(6,WOOL),(5,(152,112,77)),(4,WOOL),(3,(143,98,65)),(1,WOOL)):
                    self.dot(c,(bx,by),r)
                self.line(self.dye[2],(bx-5,by+6),(bx+5,by+6),w=3)
            return
        if self.role!='leader':
            return
        x,y=self.chin
        y=max(12,y-14)
        self.poly(self.dye[2],(x-13,y),(x-9,y-9),(x-1,y-11),(x+9,y-8),(x+13,y),border=INK)
        self.line(self.dye[4],(x-11,y-2),(x-8,y-8),(x-1,y-10),w=2)
        self.line(BRASS,(x-12,y-4),(x,y-6),(x+11,y-4),w=2)
        self.poly(self.dye[2],(x-19,y-4),(x-7,y-2),(x+17,y-5),(x+14,y+1),
                  (x-5,y+2),(x-16,y+1),border=INK)
        self.line(BRASS,(x-17,y-4),(x-7,y-2),(x+16,y-5))
        self.line(self.dye[4],(x-16,y),(x-4,y+1),(x+13,y))
        self.poly(WOOL,(x+7,y-4),(x+12,y-10),(x+21,y-11),(x+17,y-7))
        self.line(BRASS,(x+9,y-3),(x+14,y-8),(x+21,y-11))
        self.dot(INK,(x+8,y-3),4)
        self.dot(BRASS,(x+8,y-3),3)
        self.dot(self.dye[2],(x+8,y-3),1)
        # A brass-clasped ledger rides in the near hand.
        u,v=self.grips[self.sides[1]]
        self.line(INK,(u-4,v+6),(u,v-2),(u+4,v+6),w=2)
        self.d.rect(self.image,INK,(u-7,v+5,16,12),border_radius=2)
        self.d.rect(self.image,(122,59,33),(u-6,v+6,14,9))
        self.line(WOOL,(u-4,v+14),(u+7,v+14))
        self.line(BRASS,(u-6,v+8),(u+7,v+8))
        self.dot(BRASS,(u+1,v+10),2)


@lru_cache(maxsize=160)
def caravan_surface(pg,look):
    if look.kind=='wagon':
        return Wagon(pg,look.pose,LIVERIES[look.color],look.loaded).paint()
    if look.kind=='ox':
        return DraftOx(pg,look,LIVERIES[look.color]).paint()
    return CrewFigure(pg,look).draw()
