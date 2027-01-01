"""Local road companies and civic posts. Only plans from v16 charter posts."""
from pathlib import Path
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory, Position
from . import language, road_companies
from .frontier_sites import OFFICES, CAMP, SITES
from .state import NPCState, FactionState

KIT = {
    "treasurer": ("counting_vest","gilt_stiletto","mint_book","trading"),
    "mayor": ("alder_robe","alder_cane","civic_seal","persuasion"),
    "quartermaster": ("stores_apron","stores_axe","stores_ring","axes"),
    "general": ("marshal_plate","ruby_sword","field_colors","swords"),
    "scout": ("trail_mantle","trail_bow","brass_glass","archery"),
    "guard": ("watch_mail","watch_pike","watch_horn","spears"),
    "warden": ("gaoler_coat","gaoler_mace","cell_key","clubs"),
}
COMPANIES = ("Red Kites","Black Reeds","Moss Knives","Ash Riders","Broken Lances","Rook Guard")
NAMES = ("Ansel","Vera","Torn","Eri","Kir","Bran","Ida","Ari","Harro","Sura",
         "Venn","Garran","Orrin","Malo","Rell","Aldric","Mira","Merrick","Tarek","Nessa")
EPITHETS = ("Copper-Eye","the Heron","of the Hollow","Wolfsbane","the Jackal","Two Pennies")
ROOT = Path(__file__).resolve().parents[1]/"assets"
COIN = "core:copper_coin"


def company(state,npc):
    if not npc:
        return None
    return getattr(state,"frontier",{}).get(getattr(npc,"backstory",{}).get("district",getattr(npc,"settlement_id","")))


def hostile(sim,npc):
    d = company(sim.state,npc)
    if not d or not npc.alive or npc.hp<18 or npc.uid in d["captives"]:
        return False
    if npc.uid.startswith("bandit:"):
        if d.get("warrants",{}).get(npc.uid,{}).get("status")=="bound":return False
        rep = sim.state.player_faction_reputation.get(d["faction"],0)
        return rep < 8 and not d["member"] and not d["cleared"] and npc.occupation!="poacher" and sim.clock.minute >= d["truce"] and (
            rep < 0 or npc.occupation=="raider" or d["warned"]==npc.uid)
    return npc.occupation in ("guard","scout","general") and d["heat"]>=65


def active(sim):
    for sid in sim.settlement_physicalization.active_settlement_ids:
        d = sim.state.frontier.get(sid)
        if d:
            yield d


def _person(sim, d, post, role, index, face, kit, bandit):
    town = sim.state.settlements[d["town"]]
    seed = hash_u64(sim.seed,"frontier-person",town.uid,post,index)
    uid = ("bandit:" if bandit else "office:")+town.uid+":"+role+str(index)
    x,y = d["doors"][post]
    name = NAMES[face]+" "+(EPITHETS[seed%6] if bandit else ("Ash","Keel","Rill","Moss","Bell","Lake")[seed%6])
    body,hand,badge,skill = kit
    rank = 1+seed%3+4*(role in ("chieftain","general"))
    actor = NPCState(uid,name,20+seed%30,role,["bold" if rank>4 else "careful"],x,y+1,0,
                     "" if bandit else town.uid,d["faction"] if bandit else town.faction_id,
                     sex="female" if face in (1,6,9,14,16,19) else "male",
                     culture_id=town.culture_id,religion_id=town.religion_id,
                     skills={"melee":rank,skill:rank+1},wealth=12+rank*5,
                     workplace_id=d["sites"][post],home_id=d["sites"][post],
                     backstory={"district":town.uid,"post":post,"face":str(face)},
                     equipment={"hand":"core:"+hand,"body":"core:"+body},outfitted=2)
    from collections import Counter
    from .npc_equipment import personal_layers
    if d.get("tradition") == "dune_court" and (bandit or role in ("guard", "warden", "scout", "general")):
        actor.backstory["dune_mail"] = "yes"
    actor.equipment.update(personal_layers(actor))
    actor.inventory = dict(Counter(actor.equipment.values()))
    if role=="fence":
        actor.wealth=420
        actor.inventory.update({"core:lockpick":3,"core:clean_water":2})
    if badge:
        actor.inventory["core:"+badge]=1
    if sim.registry.items["core:"+hand].range>1:
        actor.inventory["core:wood_arrow"]=12
    local = language.for_town(sim.state,town)
    actor.language_fluency[local] = 40 if bandit and d["cant"]!=local else 100
    if bandit:
        actor.language_fluency[d["cant"]] = 100
    if role != "chieftain":
        from .livery import issue
        issue(sim, actor)
    sim.state.npcs[uid] = actor
    d["roster"].append(uid)
    return actor


def activate(sim, town, skeleton):
    """Found once. A destroyed building, dead captain or emptied vault stays empty."""
    state = sim.state
    if town.uid in state.frontier or not skeleton or skeleton.plan.version<16:
        return
    sites = {s.function:s for s in skeleton.structures if s.function in SITES and not s.destroyed}
    if not sites:
        return
    h = hash_u64(sim.seed,"road-company",town.uid)
    faction = "road:"+town.uid
    captain = sites.get("captain_pavilion")
    style = getattr(skeleton.plan, "culture_style", "") if skeleton.plan.version >= 25 else ""
    charter = road_companies.REGIONAL.get(style)
    names = charter.names if charter else COMPANIES
    name = names[h % len(names)]
    local = language.for_town(state,town)
    d = state.frontier[town.uid] = dict(town=town.uid,name=name,faction=faction,
        sites={k:s.uid for k,s in sites.items()},doors={k:list(s.entrance) for k,s in sites.items()},
        camp=list(captain.entrance) if captain else [],roster=[],captives={},jobs={},heat=0,
        truce=0,warned="",member=False,rank=0,parley="",key="",cleared=False,raided=-1,
        cant=language.CODES[(h//3)%len(language.CODES)] if h%2 else local,loot={},stores={},sentence=0)
    if charter:
        d["tradition"] = style
    for i,(post,role) in enumerate(OFFICES.items()):
        if role and post in sites:
            _person(sim,d,post,role,0,(h+i)%20,KIT[role],False)
    if "prison" in sites:
        _person(sim,d,"prison","guard",1,(h+9)%20,KIT["guard"],False)
    from .bodyguard import muster
    muster(sim,d,h)
    if "armory" in sites:
        # The initial garrison's reserve is distinct from market stock.
        d["stores"]={"core:watch_mail":2,"core:watch_pike":2,"core:wood_arrow":18,"core:trail_bow":1}
    if not captain:
        return
    state.factions[faction] = FactionState(faction,name,town.culture_id,treasury=0,
                                          relations={town.faction_id:-60})
    d["loot"]={"core:hollow_crown":1,"core:rook_mail":1,"core:stores_ring":1}
    from .stolen_goods import mark
    mark(state, "core:stores_ring", 1, owner=town.uid, settlement=town.uid,
         faction=town.faction_id, source="raid", minute=sim.clock.minute,
         holder=d["sites"].get("loot_tent", d["sites"]["captain_pavilion"]))
    for i,(post,role,face,weapon,skill) in enumerate((
        ("captain_pavilion","chieftain",15+h%5,"ruby_sword","swords"),
        ("raider_tent","raider",h%5,"hook_blade","swords"),
        ("raider_tent","outrider",5+h%6,"red_hatchet","axes"),
        ("stockade","gaoler",12,"gaoler_mace","clubs"),
        ("loot_tent","fence",13+h%2,"thorn_pike","spears"),
        ("raider_tent","lookout",3 if h%2 else 7,"brigand_bow","marksmanship"))):
        if charter and role in ("raider", "outrider"):
            weapon, skill = charter.foot if role == "raider" else charter.scout
        site = post if post in sites else "captain_pavilion"
        npc=_person(sim,d,site,role,i,face,("rook_mail" if not i else "patched_jerkin",
                    weapon,"cell_key" if role=="gaoler" else "",skill),True)
        if i==0:
            d["chief"]=npc.uid
            blade=sim.artifacts.create("core:ruby_sword",npc.uid,sim.clock.minute,90,owner=npc.uid)
            blade.name=npc.name+"’s Last Word"
            coat=sim.artifacts.create("core:rook_mail",npc.uid,sim.clock.minute,85,owner=npc.uid)
            coat.name="Mantle of the "+name
            coat.components["body"]["livery"] = faction
            npc.backstory["uniform"] = coat.uid
    fires=[]
    if skeleton.plan.version>=17 and "raider_tent" in sites:
        from .frontier_camp import muster
        physical = sim.settlement_physicalization
        fires = [WorldPos(p.x,p.y) for p in skeleton.pieces if p.piece_id=="core:camp_bonfire"]
        trail = physical.ambush_paths.get(town.uid,())
        for bunk,_ in enumerate(physical.camp_tents.get(town.uid,())):
            weapon,skill=(("hook_blade","swords"),("red_hatchet","axes"),
                          ("thorn_pike","spears"))[bunk%3]
            if charter:
                weapon, skill = charter.foot if bunk % 2 == 0 else charter.scout
            sentry = _person(sim,d,"raider_tent","raider",bunk+6,(h+bunk+8)%20,
                             ("patched_jerkin",weapon,"",skill),True)
            sentry.backstory["bunk"] = str(bunk)
            if trail and bunk<2:
                sentry.x,sentry.y = trail[min(1+3*bunk,len(trail)-1)]
    # Separate real arrivals along the connected entrance lanes.
    occupied={(n.x,n.y) for n in sim.npcs.nearby_npcs(sim.player_pos,12)}
    roads={p for r in skeleton.roads for p in r.polyline}
    for uid in d["roster"]:
        n=state.npcs[uid]
        if fires and muster(sim,n,town.uid,fires,occupied):
            continue
        available=((n.x+dx,n.y+dy) for dy in range(-4,5) for dx in range(-4,5))
        choices=(p for p in available if p in roads and p not in occupied)
        n.x,n.y=min(choices,key=lambda p:abs(p[0]-n.x)+abs(p[1]-n.y),default=(n.x,n.y))
        occupied.add((n.x,n.y))


ROAD_PATTERNS = ("stone_flake","crude_knife","stone_knife","stone_axe","stone_pick",
                 "stone_hammer","plant_cordage","reclaim_plant_fiber","craft_split_sound_wood",
                 "bandage","splint","string","rope","crude_hand_ties","crude_lockpick")


def teach_runner(sim):
    for key in ROAD_PATTERNS:
        recipe = sim.registry.recipes["core:"+key]
        if recipe.knowledge:
            sim.crafting.learn(recipe.knowledge)
        sim.crafting.record_recipe(recipe.id)


def begin(sim):
    d=next((r for r in active(sim) if set(CAMP).issubset(r["sites"])),None)
    if not d:
        from .workshop_start import NoFrontage
        raise NoFrontage("No safe outlaw camp at this gateway.")
    town=sim.state.settlements[d["town"]]
    d.update(member=True,rank=1,heat=25)
    sim.state.player_faction_reputation.update({d["faction"]:40,town.faction_id:-30})
    sim.state.player_languages[d["cant"]]=100
    inv=sim.entities.get(sim.player_id,Inventory)
    # Readied weapons stay in the pack. Worn garments leave it.
    inv.add("core:hook_blade",1)
    coat=sim.artifacts.create("core:patched_jerkin",d["chief"],sim.clock.minute,50)
    coat.name=f"{d['name']} · Runner’s jerkin"
    coat.components["body"]["livery"]=d["faction"]
    from .appearance import starting_gear
    sim.state.player_equipment.update(starting_gear("bandit"),body=coat.base_item)
    sim.state.player_equipped_artifacts["body"]=coat.uid
    # A runner starts ready to infiltrate a storehouse and eat on the road.
    for item, qty in (("core:lockpick", 5), ("core:plant_cordage", 2), ("core:bread", 2),
                      ("core:clean_water", 2), ("core:stone_knife", 1)):
        inv.add(item, qty)
    teach_runner(sim)
    sim.state.player_readied_weapon="core:hook_blade"
    x,y=d["camp"]
    # A confirmed regional route may use a different gateway than the
    # provisional startup survey. Warm the actual landing before discovery.
    center=WorldPos(x,y)
    if any(sim.world.prepared_tile_at(center.moved(i,j)) is None
           for i in (-18,18) for j in (-18,18)):
        sim.world.pre_generate(center,2,persist=True)
        sim.resources.pre_generate(center,2,persist=True)
        sim._ensure_nearby_world(center)
    taken={(sim.state.npcs[u].x,sim.state.npcs[u].y) for u in d["roster"]}
    nearby=(WorldPos(x+dx,y+dy,0) for dy in range(1,5) for dx in (0,-1,1,-2,2))
    start=next((p for p in nearby if (p.x,p.y) not in taken and sim.settlement_physicalization.passable(p,True)
                and sim._prepared_shell_landing(p)),None)
    if start is None:
        from .workshop_start import NoFrontage
        raise NoFrontage("The captain’s door is blocked.")
    sim.entities.get(sim.player_id,Position).value=start
    sim._message(f"You ride with the {d['name']}. Your captain has work. The watch knows your colors.")
    return start
