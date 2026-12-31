"""Player presence on merchant hulls uses the ordinary fixed-point interior.

The exterior anchor remains ashore while aboard. Only a successful landing
changes the player's world cell. Sailing never prepares ocean terrain.
"""
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from . import crew_watch, dock_work, sea_rescue
from .interior_state import InteriorActor, InteriorFurniture, InteriorPlan, InteriorRect, InteriorRoom

PATCH = {"core:wood": 2, "core:plant_cordage": 1}
POSTS = {"captain": (2700, 2300), "mate": (5550, 5650), "boatswain": (2700, 10200)}


def make_plan(ship, pier):
    """Fixed commercial hull class. Each hold refers to its one freight ledger."""
    fixtures = [
        ("helm", "writing_desk", 3350, 1050, 1300, 750),
        ("mast", "lamp_stand", 3640, 6250, 720, 720),
        ("hold", "ironbound_coffer", 1000, 8850, 1450, 925),
        ("stores", "water_barrel", 5850, 9200, 900, 900),
        ("berth", "bunk_bed", 750, 4550, 1150, 2000),
    ]
    uid = "interior:" + ship.uid
    # Low rails taper in three steps from the shoulders to the bow.
    rails = [InteriorRect(x, y, width, 900)
             for y,width in ((0,2400),(900,1600),(1800,800),(14100,800))
             for x in (0,8000-width)]
    furniture = [InteriorFurniture(ship.uid + ":" + part, "core:" + piece + "_piece",
                                   x, y, w, h, owner_uid=ship.owner_uid)
                 for part,piece,x,y,w,h in fixtures]
    rooms = [InteriorRoom(uid+":"+str(i), title, InteriorRect(0,y,8000,5000))
             for i,(title,y) in enumerate((("Helm",0),("Main deck",5000),("Gangway",10000)))]
    return InteriorPlan(uid, ship.uid, "gangway:"+ship.uid, pier.x,pier.y,pier.z,
                        8000,15000,"Merchant deck","ship_deck",ship.owner_uid,
                        rooms,rails,furniture,4000,14200,version=3,
                        layout_id="core:ship_deck",furnishing_version=2,household_supplied=True,
                        floor_material="core:interior_floor_oak",wall_material="core:interior_wall_timber")


def crew_on_deck(sim, plan):
    """Project existing sailing duties. Never duplicate or reschedule a sailor."""
    if plan.function != "ship_deck":
        return
    ship = sim.state.merchant_ships.get(plan.building_id)
    if not ship:
        return
    for role, uid in ship.enlisted.items():
        npc = sim.state.npcs[uid]
        if npc.alive and crew_watch.sailing(npc) and npc.tasks[0].get("dock_ship") == ship.uid:
            yield uid, InteriorActor(plan.uid, *POSTS[role], action=npc.routine_phase or "aboard")


def occupants(sim, plan):
    yield from sim.interiors.actors_in_space(plan.uid)
    yield from crew_on_deck(sim, plan)


def berth(ship):
    if ship.handling == "unload":
        return ship.destination
    return ship.port if not ship.destination or ship.handling == "load" else ""


def nearby(sim):
    """Commands and presentation both recheck proximity to the same real quay."""
    plan = sim.interiors.current_plan()
    if plan:
        if plan.function == "ship_deck":
            yield sim.state.merchant_ships[plan.building_id]
        return
    pos = sim.player_pos
    if pos.z:
        return
    piers = {}
    for ship in sorted(sim.state.merchant_ships.values(),key=lambda s:s.uid):
        port = berth(ship)
        if not port:
            continue
        if port not in piers:
            site = dock_work.site_at(sim.economy,port)
            piers[port] = site.pier if site else None
        p = piers[port]
        if p and abs(p.x-pos.x)+abs(p.y-pos.y) <= 3:
            yield ship


def _board(sim, ship):
    from .interiors import position_clear
    if sim.combat_active():
        return "You cannot board during combat."
    if any(cart.puller == "player" for cart in sim.state.carts.values()):
        return "Unhitch your cart before boarding."
    site = dock_work.site_at(sim.economy,berth(ship))
    plan = sim.state.interiors.get("interior:"+ship.uid)
    if plan is None:
        plan = make_plan(ship,site.pier)
    if not position_clear(plan,plan.entry_x,plan.entry_y):
        return "The gangway is blocked."
    plan.exterior_x,plan.exterior_y = site.pier.x,site.pier.y
    sim.state.interiors[plan.uid] = plan
    sim.interiors._put_actor("player",InteriorActor(plan.uid,plan.entry_x,plan.entry_y))
    sim._visible_tile_set = set()
    sim._refresh_combat_candidates()
    sim.interiors.remember_player_sight(force=True)
    return "Aboard. Walk forward to the helm. Enter > Interact opens ship duties. Return aft to leave."


def _landing(sim, town):
    """Explicit travel command only. Prepare the destination, never a sea path."""
    anchor = WorldPos(town.x,town.y)
    site = dock_work.site_at(sim.economy,town.uid)
    if not site or abs(sim.player_pos.x-site.pier.x)+abs(sim.player_pos.y-site.pier.y) > 12:
        sim._ensure_nearby_world(anchor,force=True)
        site = dock_work.site_at(sim.economy,town.uid)
    if site:
        pier = site.pier
    else:
        # Distant trading ports can lack enough space for a built shipyard.
        # A launch may reach only dry land beside that port's surveyed channel.
        from .ocean_routes import port_approach
        route = port_approach(sim.world.generator,(town.x,town.y))
        if not route:
            return None
        pier = WorldPos(*route[0])
    occupied = {(n.x,n.y,n.z) for n in sim.npcs.nearby_npcs(pier,3)
                if n.uid not in sim.state.interior_actors}
    offsets = ((0,0),(0,1),(-1,0),(1,0),(0,-1))
    for dx,dy in offsets:
        cell = WorldPos(pier.x+dx,pier.y+dy)
        if (cell.x,cell.y,cell.z) in occupied:
            continue
        sim.world.tile_at(cell)
        if sim._prepared_shell_landing(cell):
            return cell


def disembark(sim, plan):
    ship = sim.state.merchant_ships[plan.building_id]
    port = berth(ship)
    if not port:
        return "At sea. Wait for a berth or signal for help from the deck."
    landing = _landing(sim,sim.state.settlements[port])
    if not landing:
        sim._ensure_nearby_world(sim.player_pos)
        return "No clear landing here. Stay aboard until a quay clears or the next port."
    sim.entities.get(sim.player_id,Position).value = landing
    sim.interiors._remove_actor("player")
    sim.state.player_fx = sim.state.player_fy = .5
    sim._discover(landing)
    sim._refresh_combat_candidates()
    return "You cross the gangway to shore."


def execute(sim, command):
    """Return a notice and the duration to spend via ordinary WaitCommand."""
    uid, action = command.ship_uid, command.action
    ship = next((s for s in nearby(sim) if s.uid == uid),None)
    if ship is None:
        return "That vessel is out of reach.", 0
    if not sim.interiors.player_presence():
        if action == "board":
            return _board(sim,ship), 0
        return "Board the ship first.", 0
    if action == "leave":
        return sim.interiors.exit(), 0
    now = int(sim.clock.minute)
    if action == "signal":
        return sea_rescue.dispatch(sim.economy,now,request=uid), 0
    if action == "watch":
        return "You wait for the next change of watch.", 60-now%60
    if action == "helm":
        if berth(ship):
            return "Still moored. Wait until the ship clears the quay.", 0
        if not sim.interiors.furniture_in_reach(uid+":helm",1500):
            return "Walk forward to the helm first.", 0
        if any(s.rescue_for == uid for s in sim.state.merchant_ships.values()):
            return "Hold steady for the approaching tug.", 0
        if ship.condition <= 20:
            return "Patch the hull first or signal for rescue.", 0
        ship.helm_until = now + 60-now%60
        return "You help steer for the rest of this watch.", ship.helm_until-now
    inv = sim.entities.get(sim.player_id,Inventory)
    if action == "patch":
        if not sim.interiors.furniture_in_reach(uid+":hold",1500):
            return "Move to the freight hatch on the left.", 0
        if ship.condition >= 80:
            return "The hull is sound. Only a shipyard can do more.", 0
        if not inv.consume(PATCH):
            return "You need two wood and one plant cordage.", 0
        ship.condition = min(80,ship.condition+25)
        return f"Hull patched to {ship.condition}%.", 15
    if action == "treat":
        if not sim.interiors.furniture_in_reach(uid+":berth",1500):
            return "Move to the crew bunks first.", 0
        crew = (sim.state.npcs[n] for n, _ in crew_on_deck(sim,sim.interiors.current_plan()))
        npc = min((n for n in crew if n.hp < 50),
                  key=lambda n:(n.hp,n.uid), default=None)
        if not npc:
            return "No injured sailor needs care.", 0
        if not inv.remove("core:herbal_tonic",1):
            return "You need one herbal tonic.", 0
        npc.hp = min(100,npc.hp+20)
        return "You treat an injured sailor.", 10
    return "No such deck duty.", 0
