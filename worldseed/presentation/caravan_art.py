"""Road parties projected from the visible part of one shipment's route."""
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import blake2b

from worldseed.systems.appearance import default_appearance
from .actor_poses import Pose, heading
from .animal_models import AnimalLook
from .character_attire import INK, BRASS, WOOL, ramp
from .character_models import CharacterLook, custom_look
from .character_rig import Figure
from .wagon_art import Wagon, SIZE

LIVERIES=((47,144,134),(165,54,56),(66,99,161),(123,72,137))


@dataclass(frozen=True,slots=True)
class CaravanLook:
    kind: str
    color: int
    pose: Pose
    person: CharacterLook | None = None
    loaded: bool = False
    front_hitch: bool = False

    @property
    def size(self):
        if self.kind=='wagon':
            return SIZE[0]/62,SIZE[1]/62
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
    appearance=default_appearance(variant%8)
    appearance['hair_color']=('raven','walnut','chestnut','copper','ash')[(variant//8)%5]
    appearance['hair']=('bob','crop','swept','braid')[(variant//40)%4]
    appearance['tunic']=('ochre','linen','pine','slate')[(variant//160)%4]
    gear={}
    if role=='leader':
        gear={'body':'core:sailcloth_travel_coat','legs':'core:leather_leggings'}
        appearance['hair']='crop'
    elif role=='guard':
        gear={'head':'core:iron_helmet','body':'core:iron_lamellar_vest',
              'hand':'core:iron_sword','offhand':'core:wood_round_shield',
              'legs':'core:reinforced_gaiters'}
    sex='female' if variant&1024 else 'male'
    return custom_look(sex,appearance,gear)


def member(view,kind,index=0,pose=Pose()):
    person=_crew(view.uid,kind,index) if kind in ('guard','leader','porter') else None
    color=_variant(view.uid,'colors',0)%len(LIVERIES)
    loaded=kind=='wagon' and sum(n for _,n in view.goods)>index
    return CaravanLook(kind,color,pose,person,loaded)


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
    for role,index,i in _slots(view):
        if i>=len(cells):
            break
        x,y=cells[i]
        if (x,y,view.z) not in admitted:
            continue
        dx,dy=heading(cells[i-1][0]-x,cells[i-1][1]-y) if i else heading(view.dx,view.dy)
        ox,oy=.5,.5
        if role=='wagon' and i+1<len(cells):
            # Centre a two-cell bed towards its actual tail. Its footprint
            # remains anchored to the admitted axle cell even on a corner.
            tx,ty=cells[i+1]
            if (tx,ty,view.z) in admitted:
                ox+=max(-1,min(1,tx-x))*.43
                oy+=max(-1,min(1,ty-y))*.43
        elif role in ('guard','leader','porter'):
            side=.23 if i%2 else -.23
            ox+=dy*side
            oy-=dx*side
        elif role=='ox':
            ox+=dx*.12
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

    def jacket_layer(self):
        super().jacket_layer()
        x,y=self.neck
        u,v=self.hip
        if self.role=='leader':
            self.line(INK,(x-7,y+4),(u+7,v-4),w=7)
            self.line(self.dye[3],(x-7,y+4),(u+7,v-4),w=5)
            self.line(self.dye[5],(x-8,y+4),(u+6,v-4))
            self.dot(BRASS,(u+5,v-6),2)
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
        if self.role!='leader':
            return
        x,y=self.chin
        y=max(11,y-14)
        self.poly(self.dye[2],(x-11,y),(x-8,y-8),(x+6,y-8),(x+10,y),border=INK)
        self.line(BRASS,(x-9,y-3),(x+9,y-3),w=2)
        self.line(INK,(x-15,y-1),(x,y+1),(x+15,y-1),w=5)
        self.line(self.dye[3],(x-15,y-2),(x,y),(x+15,y-2),w=3)
        self.dot(BRASS,(x+7,y-3),2)
        self.line(WOOL,(x+8,y-5),(x+14,y-10),(x+17,y-10),w=2)


def _ox(pg,look):
    from .animal_art import Plate
    from .animal_angles import TurnedPlate
    cls=TurnedPlate if look.pose.dy else Plate
    cow=cls(pg,AnimalLook('ox',look.color,look.pose),'cattle',(185,130,83))
    image=cow.paint()
    # A crossbar and brass yoke ring differentiate a draft animal from cattle.
    x=64+look.pose.dx*9
    y=48-abs(cow.lift)//3
    if look.pose.dy and not look.pose.dx:
        pts=((x-31,y+1),(x-20,y+8),(x+20,y+8),(x+31,y+1))
    else:
        pts=((x-6,y-17),(x-9,y+1),(x-3,y+20))
    for c,w in ((INK,9),((99,54,31),7),(BRASS,2)):
        pg.draw.lines(image,c,False,pts,w)
    pg.draw.circle(image,INK,pts[1],6)
    pg.draw.circle(image,LIVERIES[look.color],pts[1],5)
    pg.draw.circle(image,BRASS,pts[1],2)
    if look.front_hitch:
        # Looking head-on, shafts reach past the ox's silhouette to the
        # cart above. Extra headroom keeps the hooves on their normal line.
        rig=pg.Surface((128,120),pg.SRCALPHA)
        if (look.pose.dx,look.pose.dy)==(0,1):
            for side in (-1,1):
                a,b=(64+11*side,18),(64+25*side,y+28)
                for color,width in ((INK,6),((132,73,42),4),(BRASS,1)):
                    pg.draw.line(rig,color,a,b,width)
        rig.blit(image,(0,24))
        image=rig
    return image


@lru_cache(maxsize=160)
def caravan_surface(pg,look):
    if look.kind=='wagon':
        return Wagon(pg,look.pose,LIVERIES[look.color],look.loaded).paint()
    if look.kind=='ox':
        return _ox(pg,look)
    return CrewFigure(pg,look).draw()
