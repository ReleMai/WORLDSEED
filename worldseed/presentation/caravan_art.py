"""Road parties projected from the visible part of one shipment's route."""
from dataclasses import dataclass, field, replace
from functools import lru_cache

from worldseed.systems.road_crew import passenger, variant as _variant
from worldseed.systems.npc_equipment import road_gear
from .actor_poses import Pose, heading
from .draft_ox import COATS, DraftOx
from .animal_models import coat_variant
from .work_equids import hitched_surface, COLOURS
from .character_models import CharacterLook, _equipment, _npc_base, model_surface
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
    freight: tuple[str, ...] = ()
    species: str = 'core:cow'
    ferry: bool = False
    # Position and speed do not identify a texture.
    travel_seconds: float = field(default=0.,compare=False)
    past: tuple = field(default=(),compare=False)

    @property
    def size(self):
        if self.kind=='cart':
            return 1.57,1.57
        if self.kind=='wagon':
            return SIZE[0]/66,SIZE[1]/66
        if self.kind=='ox':
            scale = {"core:horse":1.06, "core:mule":.94, "core:donkey":.82}.get(self.species, 1.)
            return 2.*scale, (1.875 if self.front_hitch else 1.5)*scale
        return 1.55,1.55


@lru_cache(maxsize=384)
def _crew(uid,role,index):
    """Stable local wardrobe only. Crew proxies own no loot or simulation state."""
    if role=='leader':
        return merchant(uid,_variant(uid,role,index))[1]
    ident,sex,age=passenger(uid,f"{role}{index+1}")
    base=_npc_base(b"caravan-livery",ident,sex,age,2)
    return replace(base,gear=_equipment(road_gear(role)))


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
    track = cells + getattr(view,'past',())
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
        look=replace(look,travel_seconds=getattr(view,'travel_seconds',0.),
                     past=track[i+1:i+9],ferry=(x,y) in getattr(view,'ferry',()))
        if (role=='ox' and (dx,dy)==(0,1) and i+1<len(cells)
                and cells[i+1]==(x,y-1) and (x,y-1,view.z) in admitted):
            look=replace(look,front_hitch=True)
        yield PreparedActor(uid,'core:caravan_'+role,WorldFoot(x+ox,y+oy,view.z),True,look=look)


def _team_look(cart, pose, front=False):
    uid = cart.draft_uid or cart.uid
    coat = (_variant(uid, "ox", 0) % len(COATS) if cart.animal == "core:cow"
            else coat_variant(uid))
    return CaravanLook("ox", 1, pose, front_hitch=front, coat=coat, species=cart.animal)


def visible_carts(sim, admitted):
    """The actor and the cart must both be in sight, even at a camera edge."""
    from .worldspace import WorldFoot
    from .worldspace_adapter import PreparedActor
    from worldseed.systems.cargo_state import loads
    for cart in getattr(sim.state, "carts", {}).values():
        if (cart.x, cart.y, cart.z) not in admitted:
            continue
        if not cart.puller:
            # The parked cart itself is drawn with the ground freight.
            if cart.draft_uid:
                ox = _team_look(cart, Pose(1, 0))
                yield PreparedActor("draft:"+cart.draft_uid, "core:caravan_ox",
                                    WorldFoot(cart.x+.9, cart.y+.3, cart.z), True, look=ox)
            continue
        player = cart.puller == "player"
        carrier = sim.player_pos if player else sim.state.npcs.get(cart.puller)
        if (not carrier or (carrier.x, carrier.y, carrier.z) not in admitted
                or not player and (not carrier.alive or carrier.uid in sim.state.interior_actors)):
            continue
        dx, dy = heading(carrier.x - cart.x, carrier.y - cart.y)
        pose = Pose(dx, dy)
        freight = tuple(c.kind for c in loads(sim.state, cart.uid))
        look = CaravanLook("cart", 1, pose, loaded=bool(freight), freight=freight)
        yield PreparedActor("cart:"+cart.uid, "core:handcart",
                            WorldFoot(cart.x+.5, cart.y+.5, cart.z), True, look=look)
        if cart.animal:
            # The driver walks to the side of the yoke, with the team on the
            # same admitted cell as the driver. Do not project a hidden cell.
            ox_id = cart.draft_uid or cart.uid
            ox = _team_look(cart, pose, dy > 0)
            x, y = carrier.x+.5-.27*dx+.34*dy, carrier.y+.5-.27*dy-.34*dx
            x = min(carrier.x+.95, max(carrier.x+.05, x))
            y = min(carrier.y+.95, max(carrier.y+.05, y))
            yield PreparedActor("draft:"+ox_id, "core:caravan_ox", WorldFoot(x,y,cart.z), True, look=ox)


def visible_party(sim,admitted,limit):
    if limit > 0 and getattr(sim.state, "carts", None):
        for actor in visible_carts(sim, admitted):
            yield actor
            limit -= 1
            if limit <= 0:
                return
    if not getattr(sim.state,'caravans',None) or limit<=0:
        return
    from worldseed.systems.caravan_trade import visible_caravans
    for view in visible_caravans(sim):
        for actor in party(view,admitted):
            yield actor
            limit-=1
            if limit<=0:
                return


@lru_cache(maxsize=160)
def caravan_surface(pg,look):
    if look.ferry:
        # Each articulated flatboat travels with its load. Leave the water
        # between the moorings open to swimmers, even during transit.
        body = caravan_surface(pg,replace(look,ferry=False))
        w,h = body.get_size()
        deck = pg.Surface((w,h),pg.SRCALPHA)
        depth = max(9,h//7)
        for i in range(4):
            inset = 2+i*w//32
            pg.draw.rect(deck,('#3a2219','#80432b','#b87a42','#d79c59')[3-i],
                         (inset,h-depth+i*depth//4,w-2*inset,depth//4+1))
        for x in (w//9,w-w//9):
            pg.draw.line(deck,'#543320',(x,h-depth),(x,h-1),max(2,w//25))
            pg.draw.line(deck,'#f4c578',(x,h-depth),(x,h-3),1)
        deck.blit(body,(0,-max(2,depth//3)))
        return deck
    if look.kind=='cart':
        from .work_effects import cart_surface
        return cart_surface(pg,look)
    if look.kind=='wagon':
        return Wagon(pg,look.pose,LIVERIES[look.color],look.loaded).paint()
    if look.kind=='ox':
        species = look.species.removeprefix("core:")
        if species in COLOURS:
            return hitched_surface(pg, species, look)
        return DraftOx(pg,look,LIVERIES[look.color]).paint()
    return model_surface(pg,replace(look.person,pose=look.pose))
