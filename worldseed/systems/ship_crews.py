"""Sign real residents to finite berths without adding a second population."""
from collections import Counter, defaultdict

from worldseed.core.coords import WorldPos

from . import crew_watch
from .fleet_state import POSTS
from .names import npc_sex_for_identity
from .state import NPCState, HouseholdState


class HiringPool:
    """One daily lookup for the home ports that can launch a charter."""

    def __init__(self, economy, ports):
        self.economy = economy
        self.available = defaultdict(dict)
        self.represented = Counter()
        state = economy.state
        ai = getattr(economy, "harbor_ai", None)
        busy = {v.puller for v in state.carts.values()} | {v.holder for v in state.cargo.values()}
        busy.update(hull.owner_uid for hull in state.merchant_ships.values())
        self.home_roll = {uid:hull.uid for hull in state.merchant_ships.values()
                          for uid in hull.enlisted.values() if not hull.destination and hull.port == hull.home}
        busy.update(uid for hull in state.merchant_ships.values()
                    if hull.destination or hull.port != hull.home for uid in hull.enlisted.values())
        for n in state.npcs.values():
            if not n.alive or n.settlement_id not in ports:
                continue
            self.represented[n.settlement_id] += 1
            if (n.occupation not in {"sailor", "unemployed"} or n.age < 18 or n.hp < 40
                    or n.z or n.assigned_process_id or n.employment or n.migration_uid
                    or n.uid in busy or n.uid in state.interior_actors or n.uid.startswith("office:")
                    or ai and (ai.speaking(n) or ai._protected_plan(n))):
                continue
            self.available[n.settlement_id][n.uid] = n

    def capacity(self, town, ship=None):
        uid = ship.uid if ship else ""
        return (sum(self.home_roll.get(n, uid) == uid for n in self.available[town.uid])
                + max(0, town.population-self.represented[town.uid]))

    def _sign(self, ship, role, town, site):
        candidates = self.available[town.uid]
        veteran = ship.enlisted.get(role)
        ready = [uid for uid in candidates if self.home_roll.get(uid,ship.uid) == ship.uid]
        if ready:
            uid = min(ready,key=lambda k:(k != veteran, candidates[k].occupation != "sailor",
                      -candidates[k].skills.get("seamanship",0), k))
            return candidates.pop(uid)
        # Promote one unrepresented resident from the already reserved general
        # labor share. Starting cash and stock must never be minted here.
        state = self.economy.state
        uid = state.uid("npc")
        name = ship.pilot if role == "captain" else ship.crew[role]
        x,y = (site.warehouse.x,site.warehouse.y) if site else (town.x,town.y)
        npc = NPCState(uid,name,28+POSTS.index(role)*3,"sailor",[],x,y,0,town.uid,
                       town.faction_id,sex=npc_sex_for_identity(name,uid),wealth=0,
                       culture_id=town.culture_id,religion_id=town.religion_id)
        if site and (ai := getattr(self.economy, "harbor_ai", None)) and ai.world:
            for dx,dy in ((0,0),(1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(-1,-1),(1,-1)):
                if ai.movement_passable(npc,WorldPos(x+dx,y+dy,0),state.clock_minute):
                    npc.x,npc.y = x+dx,y+dy
                    break
        state.npcs[uid] = npc
        _refresh(self.economy,npc)
        self.represented[town.uid] += 1
        return npc

    def assign(self, ship, town, site, minute):
        from .dock_work import _walk
        state = self.economy.state
        enlisted = {}
        for role in POSTS[:1+len(ship.crew)]:
            npc = self._sign(ship, role, town, site)
            if not npc.family_uid:
                npc.family_uid = "family:" + npc.uid
            home = state.households.get(npc.family_uid)
            if home is None:
                home = state.households[npc.family_uid] = HouseholdState(
                    npc.family_uid,town.uid,home_id=npc.home_id)
            if npc.uid not in home.member_uids:
                home.member_uids.append(npc.uid)
                home.member_uids.sort()
            npc.occupation = "sailor"
            if site:
                npc.workplace_id = site.dock.uid
            enlisted[role] = npc.uid
        ship.enlisted = enlisted
        population = getattr(getattr(self.economy, "harbor_ai", None), "settlement_population", None)
        if (site and population and any(not state.npcs[uid].home_id for uid in enlisted.values())):
            population.bind_settlement(town,reposition_unbound=False)
            for uid in enlisted.values():
                npc = state.npcs[uid]
                family = state.households[npc.family_uid]
                family.home_id = family.home_id or npc.home_id
        ship.watch_minute = minute//60*60
        for role,uid in ship.enlisted.items():
            npc = state.npcs[uid]
            if site and ship.handling == "load":
                npc.tasks = _walk(ship, site.pier, "dock_signon")
                npc.goal, npc.routine_phase = "work", "boarding"
                _refresh(self.economy,npc)
            else:
                board(self.economy,ship,npc,role,minute)


def _refresh(economy,npc):
    if ai := getattr(economy, "harbor_ai", None):
        ai._index_npc(npc)


def board(economy, ship, npc, role, minute):
    if ship.enlisted.get(role) != npc.uid or crew_watch.sailing(npc):
        return
    npc.tasks = [dict(kind="aboard", dock_ship=ship.uid, post=role)]
    npc.routine_phase = "on_watch"
    if role == "captain":
        ship.captain = npc.uid
    crew_watch.provision(economy, economy.state.settlements[ship.home], npc, minute)
    ship.wages[npc.uid] = 2 if role == "captain" else 1
    _refresh(economy,npc)


def ready(economy, ship, site, minute):
    """A named local crew must reach the pier. Reconcile on leaving exact LOD."""
    from .dock_work import _walk
    waiting = False
    for role,uid in ship.enlisted.items():
        npc = economy.state.npcs[uid]
        if not npc.alive or crew_watch.sailing(npc):
            continue
        if not site:
            board(economy,ship,npc,role,minute)
        else:
            waiting = True
            if not any(t.get("dock_ship") == ship.uid for t in npc.tasks):
                npc.tasks = _walk(ship,site.pier,"dock_signon")
    return not waiting


def landed(economy, ship, town, minute):
    crew_watch.settle(economy.state,ship,minute)
    for uid in ship.enlisted.values():
        npc = economy.state.npcs[uid]
        if town.uid == ship.home or not npc.alive:
            npc.tasks[:] = [t for t in npc.tasks if t.get("dock_ship") != ship.uid]
            npc.routine_phase = ""
            if npc.alive:
                npc.goal = "rest" if npc.rest >= 40 else "work"
            _refresh(economy,npc)
            if ship.captain == uid:
                ship.captain = ""
        else:
            # The crew stays with the ship through the foreign port call.
            crew_watch.provision(economy,town,npc,minute)
