from __future__ import annotations
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import asdict, dataclass
from pathlib import Path
import json,secrets,sys,time,traceback
from worldseed.debug import debug_log_path, native_fault_log, write_crash_report
from worldseed.config import AUTOSAVE_TURNS,DATA_DIR,DEFAULT_SAVE_DIR,ENGINE_VERSION,RESOURCEGEN_VERSION,INITIAL_PREGEN_CHUNK_RADIUS,LOAD_WARM_CHUNK_RADIUS,CHUNK_SIZE
from worldseed.content.registry import ContentRegistry
from worldseed.content.item_catalog import ITEM_TYPE_ORDER, item_sort_key, ordered_items
from worldseed.content.mods import ModManager, ModError
from worldseed.core.coords import WorldPos, split_world, pregen_bounds as _pregen_bounds
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.entities.components import Inventory,PlayerControlled,Position,Renderable,Vitals
from worldseed.entities.store import EntityStore
from worldseed.persistence.database import WorldDatabase
from worldseed.profiling import measure_if_enabled
from worldseed.sim.commands import *
from worldseed.systems import arrows
from worldseed.systems.gear_slots import hand_tool, in_hand
from worldseed.systems.careers import work_title
from worldseed.sim.engine import Simulation
from worldseed.sim.realtime import RealtimeSimulationDriver
from worldseed.systems.state import LivingWorldState, pos_key
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner, settlement_rank_for_population
from worldseed.systems.dialogue import DialogueSystem
from worldseed.systems.dialogue_context import build_dialogue_facts
from worldseed.systems.workshops import WORKSHOP_PROFILES, STATION_PIECE_ALIASES, recipes_for_station, profile_dict
from worldseed.world.region_blocks import RegionBlockPlanner
from worldseed.ui.renderer import Renderer
from worldseed.ui.npc_activity import current_activity, in_sight, possessions_rows, schedule_label, timeline_rows
from worldseed.ui.combat_range import ranged_overlay, melee_overlay, visible_animals, target_still_visible
from worldseed.ui.screens import *
from worldseed.ui.screens import _known_artifacts, _known_books, _known_routes
from worldseed.ui import book_reader, volume_slots
from worldseed.systems import reading
from worldseed.systems.food import serving_verb, shelf_life
from worldseed.ui.terminal import Terminal


def _present_game_frame(term, ctx, renderer, message: str = '', cursor=None, combat_overlay=None) -> None:
    stealth_overlay=ctx.sim.stealth_snapshot() if ctx.sim.state.player_stealth_mode else None
    presenter = getattr(term, 'present_game', None)
    if callable(presenter):
        presenter(ctx.registry, ctx.world, ctx.entities, ctx.sim, ctx.player_id, message, cursor, combat_overlay, stealth_overlay)
    else:
        w, h = term.size()
        term.present(renderer.render(
            ctx.world, ctx.entities, ctx.sim, ctx.player_id, w, h, message,
            cursor=cursor, combat_overlay=combat_overlay, stealth_overlay=stealth_overlay,
        ))

from worldseed.ui.widgets import select_menu, view_text, prompt_text
from worldseed.ui.pointer import WindowCloseRequested
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.layout import screen_width
from worldseed.ui.trade_menu import choose_trade
from worldseed.ui.stock_browser import compare_equipped, next_sort, visible_stacks
from worldseed.ui.wear_picker import choose_wear, equip_label, fit_label
from worldseed.sim.checkpoints import ReloadCheckpoint, check_alive, milestones
from worldseed.ui.startup import StartSelection, main_menu
from worldseed.systems import night_start
from worldseed.ui.navigation import *
from worldseed.ui.router import DIRECTIONS as DIRECTION_KEYS, DIRECT_MENUS as MENU_KEYS, classify_key
from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.world import World
PLAYER_ID=1
UI_BACK='__UI_BACK__'
@dataclass(slots=True)
class GameContext:
    db:WorldDatabase;registry:ContentRegistry;world:World;entities:EntityStore;sim:Simulation;player_id:int

def _safe(name:str)->str:return ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in name.strip()) or 'world'

def _new_world_prompt(term:Terminal):
    from worldseed.ui.startup import new_game_wizard
    return new_game_wizard(term)

def _choose_world(term:Terminal):
    return main_menu(term)

def _find_spawn(world:World,origin:str='wanderer',resources:ResourceSystem|None=None)->WorldPos:
    """Find a connected, zero-supply-capable start without exhaustive scanning.

    Generator v4 uses broad climate/elevation fields, so the origin may sit in a
    large ocean. We first sample terrain directly (which does not materialize
    chunks), then perform expensive resource/connectivity checks for only the
    nearest promising land regions.
    """
    from collections import deque
    from itertools import islice
    from worldseed.world.start_sites import land_sites

    preferred={'core:grass','core:forest','core:sand','core:scrub','core:tundra','core:berry_thicket'}

    def terrain_id(x:int,y:int)->str:
        return world.generator.terrain_at(WorldPos(x,y,0))

    def terrain_passable(x:int,y:int)->bool:
        tid=terrain_id(x,y)
        td=world.registry.terrains.get(tid)
        return bool(td and td.passable)

    def tree_climate_possible(x:int,y:int,tid:str|None=None)->bool:
        tid=tid or terrain_id(x,y);fields=world.generator.sample_fields(WorldPos(x,y,0))
        for rd in world.registry.resources.values():
            if 'tree' not in rd.tags or (rd.terrains and tid not in rd.terrains):continue
            if rd.min_temp<=fields.temperature<=rd.max_temp and rd.min_moisture<=fields.moisture<=rd.max_moisture:return True
        return False

    def open_cell(q:WorldPos)->bool:
        return world.is_passable(q) and (resources is None or not resources.blocks_movement(q))

    coarse=[]
    if world.generator.version>=8:
        # v8 continents and structural basins operate on multi-thousand-cell
        # scales, so the old 576-cell terrain probe can legitimately sit inside
        # a large ocean. Search broad fields first without realizing chunks.
        coarse=land_sites(world.generator)
        # Refine only around promising broad-field samples. This avoids invoking
        # cave-site planning or chunk realization across the full search square.
        offsets=sorted(
            (abs(dx)+abs(dy),dx,dy)
            for dy in range(-96,97,8) for dx in range(-96,97,8)
        )
    else:
        # Frozen v4-v7 startup search.
        step=24;limit=576
        for y in range(-limit,limit+1,step):
            for x in range(-limit,limit+1,step):
                tid=terrain_id(x,y)
                if tid in preferred:
                    tree_penalty=0 if tree_climate_possible(x,y,tid) else 240
                    biome_bonus=0 if tid in {'core:grass','core:forest'} else 8
                    coarse.append((max(abs(x),abs(y))+biome_bonus+tree_penalty,abs(x)+abs(y),x,y))
        coarse.sort()
        offsets=sorted(((abs(dx)+abs(dy),dx,dy) for dy in range(-12,13) for dx in range(-12,13)))

    def refine(cx:int,cy:int)->WorldPos|None:
        fallback=None
        for _,dx,dy in offsets:
            x,y=cx+dx,cy+dy;tid=terrain_id(x,y)
            if tid not in preferred or not terrain_passable(x,y):continue
            open_terrain=sum(terrain_passable(x+ox,y+oy) for ox,oy in ((1,0),(-1,0),(0,1),(0,-1)))
            if open_terrain<3:continue
            p=WorldPos(x,y,0)
            if resources is not None and resources.blocks_movement(p):continue
            if fallback is None:fallback=p
            if tree_climate_possible(x,y,tid):return p
        return fallback

    def opportunity_audit(p:WorldPos):
        primitive=set();edible=False;tree=False;water=False
        if resources is None:return primitive,False,True,True
        for y in range(p.y-14,p.y+15):
            for x in range(p.x-14,p.x+15):
                q=WorldPos(x,y,0)
                if 'water' in world.tile_at(q).terrain.tags:water=True
                fv=resources.feature_at(q)
                if not fv or fv.stage!='mature':continue
                rd=resources.registry.resources.get(fv.feature_id)
                if not rd:continue
                ys=set(rd.yields)
                if not rd.required_tool_tag:
                    if 'core:stone' in ys:primitive.add('stone')
                    if 'core:stout_branch' in ys:primitive.add('branch')
                    if 'core:brush' in ys:primitive.add('fiber')
                    if any(resources.registry.items.get(i) and resources.registry.items[i].nutrition>0 for i in ys):edible=True
                if 'tree' in rd.tags:tree=True
        if not tree:
            # Timber can be somewhat farther away because the player reaches it
            # only after crafting the first chopping tool.
            for y in range(p.y-28,p.y+29,2):
                for x in range(p.x-28,p.x+29,2):
                    fv=resources.feature_at(WorldPos(x,y,0))
                    if not fv or fv.stage!='mature':continue
                    rd=resources.registry.resources.get(fv.feature_id)
                    if rd and 'tree' in rd.tags:tree=True;break
                if tree:break
        return primitive,edible,tree,water

    def reachable(p:WorldPos,radius:int=14)->int:
        if not open_cell(p):return 0
        seen={(p.x,p.y)};q=deque([p])
        while q:
            cur=q.popleft()
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                nx,ny=cur.x+dx,cur.y+dy
                if (nx,ny) in seen or max(abs(nx-p.x),abs(ny-p.y))>radius:continue
                np=WorldPos(nx,ny,0)
                if not open_cell(np):continue
                seen.add((nx,ny));q.append(np)
        return len(seen)

    fallback=None;best=None;best_score=-10**9;viable=0
    # Bound fine checks even in broad climates with few suitable resources.
    for _,__,cx,cy in islice(coarse,160):
        p=refine(cx,cy)
        if p is None:continue
        if fallback is None:fallback=p
        primitive,edible,tree,water=opportunity_audit(p)
        if not {'stone','branch','fiber'}.issubset(primitive) or not tree:continue
        reach=reachable(p,14)
        if reach<450:continue
        tid=world.tile_at(p).terrain_id
        score=reach + (90 if tid in {'core:grass','core:forest'} else 0) + (45 if water else 0) + (30 if edible else 0) - (abs(p.x)+abs(p.y))//8
        if score>best_score:best_score=score;best=p
        viable+=1
        if viable>=5:return best
    return best or fallback or WorldPos(0,0,0)

@dataclass(frozen=True, slots=True)
class VillageTarget:
    region_x:int
    region_y:int
    population:int


def _village_targets(world:World,seed:bytes,reg:ContentRegistry,limit:int=12,*,capital:bool=False,workshop_kind:str=""):
    """Return deterministic settlement candidates without creating regional plans.

    Population is derived from the same settlement RNG position used when a real
    regional planner supplies the anchor. Calling ProceduralSocietyGenerator
    without a planner would consume two RNG draws for its fallback x/y and would
    therefore choose a different population/rank than the eventual settlement.
    """
    from worldseed.world.regional_civilization import RegionalCivilizationPlanner
    civilization=RegionalCivilizationPlanner(world,getattr(world,"settlement_plan_version",1),seed=seed)
    villages=[];others=[]
    def region_has_base_land(rx:int,ry:int)->bool:
        x0,y0=rx*512,ry*512
        for gy in (1,2,3,4,5):
            for gx in (1,2,3,4,5):
                p=WorldPos(x0+gx*512//6,y0+gy*512//6,0)
                if int(world.generator.sample_fields(p).elevation)>=23800:return True
        return False
    for radius in range(0,9):
        for ry in range(-radius,radius+1):
            for rx in range(-radius,radius+1):
                if max(abs(rx),abs(ry))!=radius or not region_has_base_land(rx,ry):continue
                profile=civilization.profile(rx,ry)
                if not profile.settlement_present:continue
                rng=PCG32(derive_seed(seed,"settlement",rx,ry))
                pop=25+rng.randbelow(110)
                charter = getattr(world,"settlement_plan_version",1) >= 13
                if charter:
                    from worldseed.systems.civic_leagues import founding_size, seat_priority
                    bx,by=rx//2*2,ry//2*2
                    peers=[civilization.profile(cx,cy) for cy in (by,by+1) for cx in (bx,bx+1)]
                    peers=[p for p in peers if p.settlement_present]
                    seat=len(peers)>1 and max(peers,key=seat_priority)==profile
                    if not workshop_kind and capital != seat:
                        continue
                    # Prefer seats with several trade partners and villages
                    # with at least one occupied hinterland connection.
                    priority=len(peers)
                    pop,_=founding_size(seed,profile,seat)
                    if workshop_kind:
                        rank = 'capital' if seat else settlement_rank_for_population(pop)
                        if rank not in ('hamlet','village','capital'):
                            continue
                        if rank == workshop_kind:
                            priority += 5
                else:
                    priority=0
                target=VillageTarget(rx,ry,pop)
                # Prefer physically strong sites before proximity. Hydrology can
                # later lower the score of a marginal dry-climate candidate;
                # high-quality candidates are substantially more stable after
                # the authoritative drainage pass.
                row=(-priority,-profile.score,-profile.route_value,abs(rx)+abs(ry),ry,rx,target)
                (villages if charter or settlement_rank_for_population(pop)=='village' else others).append(row)
        if radius>=4 and len(villages)>=max(8,limit):break
    ordered=sorted(villages,key=lambda row:row[:-1])
    ordered+=sorted(others,key=lambda row:row[:-1])
    return tuple(row[-1] for row in ordered[:max(1,int(limit))])

def _find_village_target(world:World,seed:bytes,reg:ContentRegistry):
    rows=_village_targets(world,seed,reg,limit=1)
    return rows[0] if rows else None


def _village_gateway_spawn(world:World,seed:bytes,reg:ContentRegistry,target,*,workshop=False,bandit=False)->WorldPos:
    """Re-score the target region with prepared hydrology, then spawn at a gateway."""
    planner=RegionBlockPlanner(world)
    # A failed/older village-start attempt may already have persisted a plan
    # scored before hydrology existed. Refresh is intentional here: this is a
    # new-world startup path and the hydrology-aware plan is the first valid
    # physical authority for the settlement.
    region=planner.plan(target.region_x,target.region_y,persist=False,refresh=True)
    society=ProceduralSocietyGenerator(seed,reg,planner)
    generated=society.settlement_for_cell(target.region_x,target.region_y)
    if not generated:raise ValueError("Selected village region no longer contains a settlement")
    town=generated[0]
    skeletons=SettlementSkeletonPlanner(world)
    options={}
    if getattr(town, "founding_population", 0):
        if town.is_capital != (target.population >= 300):
            raise ValueError("The prepared watershed changed the ruling seat")
        skeletons.settlements={town.uid:town}
        options=dict(culture_id=town.culture_id,faction_id=town.faction_id)
    skeleton=skeletons.plan(region,town.uid,town.population,persist=False,refresh=True,**options)
    if workshop and not (town.is_capital or skeleton.plan.rank in ('village','hamlet')):
        raise ValueError("The prepared watershed changed the settlement rank")
    if bandit:
        from worldseed.systems.frontier_sites import CAMP
        sites={s.function:s for s in skeleton.structures if s.function in CAMP}
        if set(sites)!=set(CAMP):
            raise ValueError("This road cannot support an outlaw camp.")
        x,y=sites["captain_pavilion"].entrance
        return WorldPos(x,y+1,0)
    commons=list(skeleton.plan.common_cells)
    if commons:
        cx=sum(x for x,_ in commons)//len(commons);cy=sum(y for _,y in commons)//len(commons)
    else:cx,cy=town.x,town.y
    gates=sorted(skeleton.plan.gateway_cells,key=lambda p:(abs(p[0]-cx)+abs(p[1]-cy),p[1],p[0]),reverse=True)

    def dry(q:WorldPos)->bool:
        td=world.registry.terrains.get(world.generator.terrain_at(q))
        env=world.environment_at(q)
        return bool(td and td.passable and 'water' not in td.tags and env is not None and not env.open_water)

    if not workshop and getattr(world, "settlement_plan_version", 1) >= 22:
        from worldseed.systems.inn_staff import sites_for
        if not sites_for(skeleton):
            raise ValueError("No accessible tavern in the prepared town.")
        # This is only the warm-up center. The actual street is chosen after
        # route binding and local activation can change the physical plan.
        for x,y in sorted(commons, key=lambda p: (abs(p[0]-cx)+abs(p[1]-cy),p)):
            point=WorldPos(x,y,0)
            if dry(point):
                return point

    for gx,gy in gates:
        dx=0 if gx==cx else (1 if gx>cx else -1)
        dy=0 if gy==cy else (1 if gy>cy else -1)
        for step in range(2,7):
            q=WorldPos(gx+dx*step,gy+dy*step,0)
            if dry(q):return q
        for radius in range(1,5):
            ring=[]
            for oy in range(-radius,radius+1):
                for ox in range(-radius,radius+1):
                    if max(abs(ox),abs(oy))!=radius:continue
                    q=WorldPos(gx+ox,gy+oy,0)
                    if dry(q):ring.append((abs(ox)+abs(oy),oy,ox,q))
            if ring:return min(ring,key=lambda row:(row[0],row[1],row[2]))[-1]
    candidates=[]
    for radius in range(3,18):
        for oy in range(-radius,radius+1):
            for ox in range(-radius,radius+1):
                if max(abs(ox),abs(oy))!=radius:continue
                q=WorldPos(cx+ox,cy+oy,0)
                if dry(q):candidates.append((abs(ox)+abs(oy),oy,ox,q))
        if candidates:return min(candidates,key=lambda row:(row[0],row[1],row[2]))[-1]
    raise ValueError("Prepared village has no legal exterior spawn cell")


def _find_village_spawn(world:World,seed:bytes,reg:ContentRegistry)->WorldPos|None:
    """Compatibility helper for worlds whose hydrology is already prepared."""
    target=_find_village_target(world,seed,reg)
    return _village_gateway_spawn(world,seed,reg,target) if target is not None else None

def _relocate_spawn_after_hydrology(world:World,pos:WorldPos,resources:ResourceSystem)->WorldPos:
    """Keep a new character off a newly projected deep river/lake cell.

    The original site selection intentionally runs against the cheap base climate
    field before hydrology planning. Once the prepared physical geography exists,
    this bounded deterministic repair chooses the nearest dry/passable cell.
    """
    def good(q:WorldPos)->bool:
        tid=world.generator.terrain_at(q);td=world.registry.terrains.get(tid)
        return bool(td and td.passable and 'water' not in td.tags and not resources.blocks_movement(q))
    if good(pos):return pos
    candidates=[]
    for radius in range(1,33):
        for dy in range(-radius,radius+1):
            for dx in range(-radius,radius+1):
                if max(abs(dx),abs(dy))!=radius:continue
                q=WorldPos(pos.x+dx,pos.y+dy,pos.z)
                if good(q):candidates.append((abs(dx)+abs(dy),dy,dx,q))
        if candidates:return min(candidates,key=lambda row:(row[0],row[1],row[2]))[-1]
    return pos

def _load_context(sel,progress=None,prepare_world:bool=True)->GameContext:
    from worldseed.systems import workshop_start
    if not (isinstance(sel,StartSelection) and sel.is_new and (
            sel.origin in (workshop_start.ORIGIN,workshop_start.POTTER,"bandit") or
            (prepare_world and sel.origin in ("village","capital") and not sel.path.exists()))):
        return _open_world(sel,progress,prepare_world)
    # Street clearance includes the actual residents, wildlife and resources.
    # An occupied block may be detected only after local plans are populated.
    # Reserve this new file exclusively. No existing save can enter cleanup.
    tried=set()
    sel.path.parent.mkdir(parents=True,exist_ok=True)
    for attempt in range(3):
        sel.path.touch(exist_ok=False)
        db=None
        try:
            db=WorldDatabase.create(sel.path,sel.world_name,sel.seed_hex,handoff=getattr(progress,"handoff",False) is True)
            return _open_world(sel,progress,prepare_world,workshop_db=db,tried=tried)
        except Exception as exc:
            if db is not None:
                db.close()
            sel.path.unlink(missing_ok=True)
            if not isinstance(exc,workshop_start.NoFrontage) or attempt==2:
                raise
            if progress:
                progress("Looking for an open street",0.04,"Checking the next settlement")
        # Discard the cyclic simulation and its prepared geography before
        # allocating the next one. Leave the exception scope first.
        import gc
        gc.collect()


def _open_world(sel,progress,prepare_world,*,workshop_db=None,tried=None,reloading=False)->GameContext:
    def emit(phase:str,value:float,detail:str='')->None:
        if progress:progress(phase,max(0.0,min(1.0,float(value))),detail)
    emit('Reading world definition',0.01,'Loading content and generation rules')
    if isinstance(sel,StartSelection):
        path,is_new,name,seed_hex,player_name,origin,build=sel.path,sel.is_new,sel.world_name,sel.seed_hex,sel.player_name,sel.origin,sel.build
    else:
        path,is_new,name,seed_hex=sel;player_name=None;origin=None;build=None
    mod_manager=ModManager(Path.cwd()/"mods")
    try:
        mod_order=mod_manager.resolve()
    except ModError as exc:
        raise RuntimeError(f"Mod configuration error: {exc}") from exc
    reg=ContentRegistry.load(DATA_DIR,[m.path/"data" for m in mod_order if (m.path/"data").exists()])
    emit('Opening seeded world',0.03,'Creating save database' if is_new else 'Opening persistent world')
    handoff=getattr(progress,"handoff",False) is True
    if workshop_db is not None:db=workshop_db
    elif is_new:db=WorldDatabase.create(path,name,seed_hex,handoff=handoff)
    else:db=WorldDatabase.open(path,handoff=handoff);seed_hex=str(db.get_meta('world_seed'))
    if handoff:progress.database=db
    seed=bytes.fromhex(seed_hex)
    try:gen_version=int(db.get_meta('worldgen_version'))
    except KeyError:gen_version=2
    world=World(WorldGenerator(seed,reg,version=gen_version),reg,db,auto_hydrology=False)
    try:world.settlement_plan_version=int(db.get_meta('settlement_plan_version'))
    except KeyError:
        from worldseed.config import LEGACY_SETTLEMENT_PLAN_VERSION
        world.settlement_plan_version=LEGACY_SETTLEMENT_PLAN_VERSION
    try:world.routegen_version=int(db.get_meta('routegen_version'))
    except KeyError:world.routegen_version=1
    try:hydrology_version=int(db.get_meta('hydrology_version'))
    except KeyError:hydrology_version=1
    try:hydrology_morphology_version=int(db.get_meta('hydrology_morphology_version'))
    except KeyError:hydrology_morphology_version=1
    hydrology=HydrologyGenerator(
        world.generator,db,version=hydrology_version,
        morphology_version=hydrology_morphology_version,
    ) if gen_version>=5 else None
    # Resource generation is versioned separately from terrain. RC10 intentionally
    # migrates pre-versioned RC9 saves to the safer v3 placement model while
    # keeping their terrain/worldgen version pinned, so coastlines and biomes do
    # not move underneath an existing character.
    try:resource_version=int(db.get_meta('resourcegen_version'))
    except KeyError:
        resource_version=RESOURCEGEN_VERSION
        db.set_meta('resourcegen_version',resource_version);db.connection.commit()
    world.resourcegen_version=resource_version
    entities=EntityStore();player=entities.spawn(preferred_id=PLAYER_ID)
    pp=db.load_component(player,'Position');ip=db.load_component(player,'Inventory');vp=db.load_component(player,'Vitals')
    state=LivingWorldState.from_dict(db.load_sim_state())
    if is_new:
        state.player_name=(player_name or 'Wanderer').strip() or 'Wanderer'
        state.player_origin=str(origin or 'wilderness')
        if state.player_origin == night_start.ORIGIN:
            state.clock_minute = night_start.START_MINUTE
        state.player_sex=(getattr(sel,'player_sex','male') or 'male').lower();state.player_sprite_index=int(getattr(sel,'player_sprite_index',0) or 0)
        from worldseed.systems.appearance import starting_appearance, starting_gear
        if state.player_origin not in ("workshop","bandit"):
            state.player_equipment.update(starting_gear(state.player_origin))
        state.player_appearance=starting_appearance(state.player_origin, state.player_sprite_index,
                                                   getattr(sel,'player_appearance',None))
        state.player_crafting_discovery_enabled=True
        if build:
            state.player_attributes={str(k):int(v) for k,v in build.get('attributes',{}).items()}
            state.player_skills={str(k):int(v) for k,v in build.get('skills',{}).items()}
            state.player_talents=sorted({str(x) for x in build.get('talents',[])})
        intellect=state.player_attributes.get('intellect',5);scholar=state.player_skills.get('scholarship',0)
        state.player_literacy=max(20,min(100,28+intellect*6+scholar*3+(10 if 'quick_study' in state.player_talents else 0)))
    opening_night = is_new and state.player_origin == night_start.ORIGIN
    from worldseed.systems import workshop_start
    opening_shop = is_new and state.player_origin in (workshop_start.ORIGIN, workshop_start.POTTER)
    spawn_resources=ResourceSystem(state,reg,seed,world)
    village_targets=()
    village_target=None
    if pp is None:
        emit('Selecting viable starting region',0.06,'Scanning deterministic climate, terrain and primitive resources')
        if state.player_origin in ('village','capital','bandit') or opening_shop:
            if opening_shop:
                kind=workshop_start.town_kind(seed) if state.player_origin==workshop_start.ORIGIN else ""
                targets=_village_targets(world,seed,reg,workshop_kind=kind)
                village_targets=tuple(t for t in targets if (t.region_x,t.region_y) not in tried)
                if not village_targets:
                    raise ValueError("No viable workshop town nearby. Try a different seed.")
            else:
                village_targets=_village_targets(world,seed,reg,capital=state.player_origin=='capital')
            if state.player_origin=='bandit':
                village_targets=tuple(t for t in village_targets if (t.region_x,t.region_y) not in tried)
                if not village_targets:
                    raise workshop_start.NoFrontage("No outlaw camp could be reached on a safe road.")
            if state.player_origin in ("village","capital") and tried:
                village_targets=tuple(t for t in village_targets if (t.region_x,t.region_y) not in tried)
            if state.player_origin=='village' and not village_targets:
                raise ValueError("No viable village nearby. Try a different seed.")
            if state.player_origin=='capital' and not village_targets:
                raise ValueError("No viable capital nearby. Try a different seed.")
            village_target=village_targets[0] if village_targets else None
            # Candidate discovery does not create/persist a regional anchor.
            # Prepare geography around the region center first.
            pos=(WorldPos(village_target.region_x*512+256,village_target.region_y*512+256,0)
                 if village_target is not None else None)
        elif opening_night:
            pos = night_start.forest_region(world)
        else:pos=None
        if pos is None:pos=_find_spawn(world,state.player_origin,spawn_resources)
    else:
        pos=WorldPos(int(pp['x']),int(pp['y']),int(pp.get('z',0)))

    if hasattr(progress, "survey") and prepare_world:
        progress.survey(world,pos)
    if is_new and (prepare_world or opening_night or opening_shop):
        # Even reduced tool starts need resident woodland to validate both
        # the survivor and the hunters without generating on a movement path.
        radius=int(INITIAL_PREGEN_CHUNK_RADIUS if prepare_world else LOAD_WARM_CHUNK_RADIUS)
        if hydrology is not None:
            def hydro_progress(i,total,detail):emit('Resolving watersheds',0.08+0.14*(i/max(1,total)),detail)
            if village_targets:
                chosen=None;last_error=None
                for candidate in village_targets:
                    center=WorldPos(candidate.region_x*512+256,candidate.region_y*512+256,0)
                    bounds=_pregen_bounds(center,radius)
                    hydrology.prepare_world_bounds(*bounds,persist=True,progress=hydro_progress)
                    world.generator.attach_hydrology(hydrology)
                    world.prepare_coastal_mouths(bounds)
                    try:
                        if opening_shop and state.player_origin==workshop_start.ORIGIN:
                            tried.add((candidate.region_x,candidate.region_y))
                            chosen=_village_gateway_spawn(world,seed,reg,candidate,workshop=True)
                        elif state.player_origin=="bandit":
                            tried.add((candidate.region_x,candidate.region_y))
                            chosen=_village_gateway_spawn(world,seed,reg,candidate,bandit=True)
                        else:
                            if tried is not None:
                                tried.add((candidate.region_x,candidate.region_y))
                            chosen=_village_gateway_spawn(world,seed,reg,candidate)
                        village_target=candidate
                        pos=chosen
                        break
                    except ValueError as exc:
                        last_error=exc
                        continue
                if chosen is None:
                    raise RuntimeError("No physically viable village start was found in the bounded candidate search.") from last_error
            else:
                bounds=_pregen_bounds(pos,radius)
                hydrology.prepare_world_bounds(*bounds,persist=True,progress=hydro_progress)
                world.generator.attach_hydrology(hydrology)
                world.prepare_coastal_mouths(bounds)
                pos=_relocate_spawn_after_hydrology(world,pos,spawn_resources)
        elif village_target is not None:
            pos=_village_gateway_spawn(world,seed,reg,village_target)
        def terrain_progress(i,total,detail):
            if hasattr(progress,"terrain") and (i==total or i%4==1):
                progress.terrain(world,pos)
            emit('Carving rivers / shaping terrain',0.22+0.33*(i/max(1,total)),f'{detail}  •  {i}/{total} chunks')
        # Keep the prepared watershed footprint above intact. Only bake the
        # near field of terrain and resource tiles before handing over control.
        radius=min(radius, max(3, LOAD_WARM_CHUNK_RADIUS))
        world_stats=world.pre_generate(pos,radius,terrain_progress,persist=True)
        def resource_progress(i,total,detail):emit('Placing natural resources',0.55+0.35*(i/max(1,total)),f'{detail}  •  {i}/{total} chunks')
        resource_stats=spawn_resources.pre_generate(pos,radius,resource_progress,persist=True)
        db.set_meta('pregen_complete',True);db.set_meta('pregen_radius_chunks',radius)
        db.set_meta('pregen_center',[pos.x//32,pos.y//32]);db.set_meta('pregen_surface_chunks',world_stats['total'])
        db.set_meta('pregen_resource_chunks',resource_stats['total']);db.connection.commit()
    elif not is_new and prepare_world:
        warm=int(LOAD_WARM_CHUNK_RADIUS)
        if hydrology is not None:
            bounds=_pregen_bounds(pos,warm)
            def hydro_warm(i,total,detail):emit('Loading watershed plan',0.08+0.16*(i/max(1,total)),detail)
            hydrology.prepare_world_bounds(*bounds,persist=True,progress=hydro_warm)
            world.generator.attach_hydrology(hydrology)
            world.prepare_coastal_mouths(bounds)
        def warm_terrain(i,total,detail):
            if hasattr(progress,"terrain") and (i==total or i%4==1):
                progress.terrain(world,pos)
            emit('Warming nearby terrain',0.24+0.28*(i/max(1,total)),f'{detail}  •  {i}/{total}')
        world.warm_region(pos,warm,warm_terrain)
        def warm_resources(i,total,detail):emit('Warming nearby resources',0.52+0.30*(i/max(1,total)),f'{detail}  •  {i}/{total}')
        spawn_resources.pre_generate(pos,warm,warm_resources,persist=True)
    elif hydrology is not None:
        # Tool/test contexts that skip preparation still get a deterministic
        # geography provider, but normal gameplay prepares caches before entry.
        world.generator.attach_hydrology(hydrology)
    # RC5 introduced blocking natural-resource features.  An older save may
    # have been standing on a coordinate that now deterministically contains
    # a mature tree/boulder.  Preserve the character's valid saved position by
    # treating that one feature as already cleared instead of trapping them.
    if not is_new and spawn_resources.blocks_movement(pos):
        state.resource_depletion[pos_key(pos.x,pos.y,pos.z)]=state.clock_minute
    # Survival starts begin empty. A Workshop kit is issued only after a
    # new household has secured its physical street frontage.
    if ip is None:inv=Inventory({})
    else:inv=Inventory({str(k):int(v) for k,v in ip.get('items',{}).items()})
    if vp is None:
        endurance=state.player_attributes.get('endurance',5);bonus=10 if 'hardy' in state.player_talents else 0
        max_hp=80+endurance*4+bonus;vit=Vitals(hp=max_hp,max_hp=max_hp)
    else:vit=Vitals(**{k:int(v) for k,v in vp.items() if k in Vitals.__dataclass_fields__})
    entities.add(player,Position(pos));entities.add(player,inv);entities.add(player,vit);entities.add(player,PlayerControlled());entities.add(player,Renderable('@',state.player_name))
    emit('Starting living-world simulation',0.92,'Realizing nearby ecology, settlements and history')
    sim=Simulation(world,entities,reg,int(db.get_meta('turn')),state,seed,resources_system=spawn_resources,
                   workshop_profession=getattr(sel,'profession',None) if opening_shop else None,
                   new_settlement=opening_shop or (is_new and prepare_world and state.player_origin in ('village','capital','bandit')),
                   new_wilderness=opening_night or (is_new and prepare_world and state.player_origin=='wilderness'))
    # Simulation discovers the final location after local ecology and buildings
    # are present. Never reveal or report an earlier provisional candidate.
    pos=sim.player_pos
    sim.loaded_mods=[f"{m.id}@{m.version}" for m in mod_order]
    sim.mod_hash=mod_manager.content_hash(mod_order) if mod_order else 'none'
    if len(state.crops) >= 8:
        sim.environment.field_weather.warm(state.crops.values())
    if opening_night:
        sim._message('You wake alone in the woods, bruised and without gear. Each step advances combat. Find cover and escape the hunt.')
    elif is_new:
        if not opening_shop:sim._message(f'{state.player_name} enters the world.')
    else:
        mins=0 if reloading else sim.lod.offline_minutes(time.time())
        if mins:
            summary=sim.advance_offline(mins,sim.state.offline_policy)
            days=max(1,summary.get('days',0));sim._message(f"Time passed while you were away: {days} day{'s' if days!=1 else ''}.")
        else:sim._message('You return to the same persistent world.')
    emit('World ready',1.0,f'Spawn {pos.x}, {pos.y}  •  prepared exploration area loaded')
    sim.state.last_offline_wall_time=time.time();return GameContext(db,reg,world,entities,sim,player)
def _in_fight(ctx):
    return getattr(ctx.sim, 'combat_active', lambda: False)() is True


def _save(ctx:GameContext, *, backup:bool=True)->None:
    check_alive(ctx)
    if _in_fight(ctx):
        raise RuntimeError('Cannot overwrite a safe checkpoint during combat.')
    with measure_if_enabled(getattr(ctx.sim,'profiler',None),'save.total'):
        _save_checkpoint(ctx,backup=backup)

def _save_checkpoint(ctx:GameContext, *, backup:bool=True)->None:
    started=time.perf_counter()
    profiler=getattr(ctx.sim,'profiler',None)
    with measure_if_enabled(profiler,'save.capture'):
        p=ctx.entities.get(ctx.player_id,Position).value
        inventory=dict(ctx.entities.get(ctx.player_id,Inventory).items)
        vitals=asdict(ctx.entities.get(ctx.player_id,Vitals))
        tiles=ctx.world.snapshot_dirty_tiles()
        saved_at=time.time()
        # Capture state before touching the database. A failed snapshot must
        # leave the previous checkpoint metadata and live retry data intact.
        state=ctx.sim.state.checkpoint_snapshot()
        state['last_offline_wall_time']=saved_at
        metadata={
            'last_saved_at':saved_at,'player_name':ctx.sim.state.player_name,
            'player_origin':ctx.sim.state.player_origin,'player_sex':ctx.sim.state.player_sex,
            'player_sprite_index':int(ctx.sim.state.player_sprite_index),
        }
    # Rotating full-database backups are intentionally reserved for explicit
    # save/menu/quit checkpoints. Copying an ever-growing generated-world DB on
    # every routine autosave caused increasingly long apparent freezes during
    # exploration. Autosave still commits all authoritative state atomically.
    if backup and ctx.db.path.exists() and ctx.db.path.stat().st_size>0:
        with measure_if_enabled(profiler,'save.backup'):
            ctx.db.backup(3)
    with measure_if_enabled(profiler,'save.database'):
        ctx.db.save_state(turn=ctx.sim.turn,tile_deltas=tiles.tiles,player_id=ctx.player_id,
                          position=p,inventory=inventory,vitals=vitals,sim_state=state,
                          metadata=metadata,profiler=profiler)
    # save_state returns only after SQLite commits. A later edit, even one
    # restoring the same terrain value, has another revision and stays pending.
    ctx.world.acknowledge_dirty_tiles(tiles)
    ctx.sim.state.last_offline_wall_time=saved_at
    try:
        ctx.sim.debug.event("save",backup=bool(backup),elapsed_ms=round((time.perf_counter()-started)*1000,3),turn=int(ctx.sim.turn),world=str(ctx.db.path))
        ctx.sim.debug.flush()
    except Exception:pass

def _select(terminal:Terminal,title:str,rows:list[tuple[str,str]],allow_escape=True,**kwargs)->str|None:
    return select_menu(terminal,title,rows,allow_escape=allow_escape,**kwargs)

def _view_text(term:Terminal,text:str,**kwargs)->None:
    view_text(term,text,**kwargs)

def _direction(term:Terminal)->tuple[int,int]|None:
    k=select_menu(term,'DIRECTION',[('UP','North'),('RIGHT','East'),('DOWN','South'),('LEFT','West')],subtitle='Choose an adjacent tile.')
    return DIRECTION_KEYS.get(k)
def _nearby_harvest_actions(ctx:GameContext):
    """Snapshot only the five reachable targets, once per selection."""
    from worldseed.ui.world_actions import HarvestAction, harvest_action
    sim=ctx.sim
    actions={}
    for dx,dy in ((0,0),(0,-1),(0,1),(-1,0),(1,0)):
        target=sim.player_pos.moved(dx,dy)
        if hasattr(ctx,'entities'):
            action=harvest_action(ctx,target,abs(dx)+abs(dy))
            if action:actions[target]=action
        elif sim.resources.is_harvestable(target):
            # Lightweight command controllers have no inventory for tool quotes.
            actions[target]=HarvestAction(None,sim.resources.description(target))
    return actions

def _survival_feedback(sim,command)->str:
    """Keep the action result when later events (e.g. combat) also need attention."""
    # Event identity still works after the bounded log reaches 150 entries.
    before=sim.log[-1] if sim.log else None
    sim.execute(command)
    first=None
    for event in reversed(sim.log):
        if event is before:break
        first=event
    if first is None:return ''
    if first is sim.log[-1]:return first.message
    return f'{first.message} | {sim.log[-1].message}'

def _gather_positions(ctx:GameContext,positions:list[WorldPos])->str:
    sim=ctx.sim;p=sim.player_pos;messages=[];seen=set()
    for target in positions:
        key=(target.x,target.y,target.z)
        if key in seen:continue
        seen.add(key)
        dx,dy=target.x-p.x,target.y-p.y
        if abs(dx)+abs(dy)>1:continue
        message=_survival_feedback(sim,GatherCommand(ctx.player_id,dx,dy))
        if message:messages.append(message)
    if not messages:return 'Nothing harvestable is within reach.'
    if len(messages)==1:return messages[0]
    return f'Gathered {len(messages)} nearby targets. ' + ' | '.join(messages)

def _gather_action(ctx:GameContext,term:Terminal)->str:
    """Gather the only nearby target immediately, or multi-select when several are in reach."""
    sim=ctx.sim;p=sim.player_pos
    candidates=_nearby_harvest_actions(ctx)
    if not candidates:return 'Nothing harvestable is within reach.'
    cursor=next(iter(candidates))
    if len(candidates)==1:return candidates[cursor].blocked or _gather_positions(ctx,[cursor])
    renderer=Renderer(ctx.registry);selected=set()
    while True:
        preview=candidates.get(cursor)
        if preview:
            target_desc=' · '.join(filter(None,(preview.label,preview.materials)))
        else:
            target_desc='Nothing harvestable'
        picked=(cursor.x,cursor.y,cursor.z) in selected
        msg=(f'HARVEST — {target_desc} — {"SELECTED" if picked else "not selected"}. '
             f'Click or Space toggles; Enter gathers {len(selected)} selected; C clears; Esc cancels.')
        _present_game_frame(term,ctx,renderer,msg,cursor);k=term.read_key()
        if k.startswith('UI_WORLD:'):
            _,x,y=k.split(':');nxt=WorldPos(int(x),int(y),p.z)
            if abs(nxt.x-p.x)+abs(nxt.y-p.y)<=1:
                cursor=nxt
                if cursor in candidates and not candidates[cursor].blocked:
                    key=(cursor.x,cursor.y,cursor.z)
                    if key in selected:selected.remove(key)
                    else:selected.add(key)
            continue
        if k in ('ESC','q','Q'):return UI_BACK
        if k in ('c','C'):
            selected.clear();continue
        if k in (' ','SPACE','\t'):
            if cursor in candidates and not candidates[cursor].blocked:
                key=(cursor.x,cursor.y,cursor.z)
                if key in selected:selected.remove(key)
                else:selected.add(key)
            continue
        if k in ('\r','\n'):
            if not selected:return 'No harvest targets selected.'
            ordered=[WorldPos(x,y,z) for x,y,z in sorted(selected,key=lambda q:(abs(q[0]-p.x)+abs(q[1]-p.y),q[1],q[0]))]
            return _gather_positions(ctx,ordered)
        direction=DIRECTION_KEYS.get(k.lower() if len(k)==1 else k)
        if direction:
            nxt=cursor.moved(*direction);rdx,rdy=nxt.x-p.x,nxt.y-p.y
            if abs(rdx)+abs(rdy)<=1:cursor=nxt
def _fishing_action(ctx:GameContext,term:Terminal,target:WorldPos|None=None,*,nav=None)->str:
    """Keep casting, gear and bait choices tied to the same visible water."""
    sim=ctx.sim;p=sim.player_pos;inv=ctx.entities.get(ctx.player_id,Inventory)
    if sim.interiors.player_presence() is not None:return 'Go outside to fish.'
    presentation='world_context' if target is not None and getattr(term,'mouse_ui',False) else ''
    if nav is None:nav=NavigationStack(RouteState('fish','Fishing'))
    visible=sim.visible_tiles_set
    candidates={}
    for dy in range(-3,4):
        for dx in range(-3,4):
            distance=abs(dx)+abs(dy)
            if distance>3:continue
            q=p.moved(dx,dy)
            if (target is not None and q!=target) or pos_key(q.x,q.y,q.z) not in visible:continue
            region=sim.fishing.prepared_region_at(q)
            if region is None:continue
            methods=sim.fishing.available_methods(inv,q,distance,region=region)
            candidates[q]=(distance,region,methods)
    if not candidates:return 'No visible fishable water is within casting range.'
    candidates={q:details for q,details in candidates.items() if details[2]}
    if not candidates:
        return 'Stand beside shallow water to fish by hand. For deep water or longer casts, equip a rod and carry line.'
    choose_location=len(candidates)>1
    if choose_location:
        options=[]
        for q in sorted(candidates,key=lambda q:(candidates[q][0],q.y,q.x)):
            _,region,_=candidates[q]
            water=sim.world.prepared_tile_at(q).terrain.name
            options.append((f'{q.x},{q.y}',f'{water} ({q.x},{q.y}) · {region.structure.replace("_"," ")} · {region.salinity} · productivity {region.productivity}'))
        nav.push(RouteState('water','CHOOSE FISHING WATER'))
    else:
        target=next(iter(candidates))
    while True:
        if choose_location:
            choice=_select(term,nav.current.title,options,state=nav.current,
                           subtitle='Hand, spear and net need nearby shallows. Rod range is 3 tiles.')
            if not choice:
                nav.pop()
                return UI_BACK
            x,y=map(int,choice.split(','))
            target=WorldPos(x,y,p.z)
        _,region,methods=candidates[target]
        menu=nav.push(RouteState('method','FISHING METHOD'))
        rows=[]
        for method,label in methods:
            minutes=sim._work_minutes(sim.fishing.method_minutes(method),skill='fishing')
            rows.append((method,f'{method.title()} · {label} · {minutes} min'))
        while True:
            method=_select(term,menu.title,rows,state=menu,presentation=presentation,
                           subtitle=f'{region.depth.title()} · {region.salinity} · {region.structure.replace("_"," ")}')
            if method not in dict(methods):
                nav.pop()
                if not choose_location:return UI_BACK
                break
            bait_id=''
            if method in ('rod','net'):
                bait_rows=[('__none__','No bait')]
                for iid in sim.fishing.bait_options(inv):
                    item=ctx.registry.items[iid]
                    cost='reusable lure' if 'fishing_lure' in item.tags else f'use 1 of {inv.count(iid)}'
                    bait_rows.append((iid,f'{item.name} · {cost}'))
                bait=nav.push(RouteState('bait','BAIT / LURE'))
                selected=_select(term,bait.title,bait_rows,state=bait,presentation=presentation,
                                 subtitle='Select bait to cast or go back to change method.')
                nav.pop()
                if selected not in dict(bait_rows):continue
                bait_id='' if selected=='__none__' else selected
            if (sim.interiors.player_presence() is not None or sim.player_pos!=p
                    or pos_key(target.x,target.y,target.z) not in sim.visible_tiles_set
                    or sim.fishing.prepared_region_at(target)!=region):
                return 'The fishing spot changed. Choose visible water again.'
            return _survival_feedback(sim,FishingCommand(ctx.player_id,target.x-p.x,target.y-p.y,method,bait_id))

def _learn_area_from_npc(ctx:GameContext,npc)->str:
    sim=ctx.sim;town=sim.state.settlements.get(npc.settlement_id)
    if town is None:return f'{npc.name} does not know this country well enough to map it for you.'
    from worldseed.systems.place_knowledge import public_information
    if not public_information(sim.state,npc):
        return f'{npc.name} is not ready to explain the local boundary. Give them space or settle any trouble in town.'
    token=f'{town.region_x},{town.region_y}'
    control=sim.state.territory_control.get(token)
    faction_id=(control.controller_faction_id if control else '') or town.faction_id
    resources=[]
    for iid,qty in sorted(town.stocks.items(),key=lambda row:(-int(row[1]),row[0])):
        if int(qty)<=0:continue
        item=ctx.registry.items.get(iid);resources.append(item.name if item else iid)
        if len(resources)>=6:break
    monuments=[m.uid for m in sim.state.claim_monuments.values() if (m.region_x,m.region_y)==(town.region_x,town.region_y)]
    sim.state.learned_regions[token]={
        'region_x':town.region_x,'region_y':town.region_y,'learned_minute':sim.clock.minute,
        'source_npc_uid':npc.uid,'faction_id':faction_id,'settlement_ids':[town.uid],
        'resources':resources,'monument_uids':sorted(monuments),
    }
    if faction_id:sim.state.discovered_factions=sorted(set(sim.state.discovered_factions+[faction_id]))
    from worldseed.systems.place_knowledge import record_reports, report
    row = report(npc, town, sim.clock.minute, "directions")
    row["note"] = "Local goods · " + ", ".join(resources[:3]) if resources else ""
    record_reports(sim.state, {town.uid: row})
    return f'{npc.name} explains the local boundary, who holds it, and the main goods here: '+(', '.join(resources) if resources else 'no dependable surplus')+'.'

def _gift_npc(ctx:GameContext,term:Terminal,npc)->str:
    inv=ctx.entities.get(ctx.player_id,Inventory)
    rows=[]
    for iid,count in sorted(inv.items.items()):
        item=ctx.registry.items.get(iid)
        if count<=0 or item is None:continue
        if item.nutrition>0 or iid=='core:clean_water' or 'drink' in item.tags:
            rows.append((iid,f'{item.name} — have {count}'))
    if not rows:return 'You have no food or drink to offer.'
    iid=_select(term,'OFFER A GIFT',rows,subtitle='The item is transferred from your pack. Gifts matter more when they answer a real need.')
    if not iid:return 'You decide not to offer anything.'
    item=ctx.registry.items[iid]
    if not inv.remove(iid,1):return 'You no longer have that item.'
    npc.inventory[iid]=npc.inventory.get(iid,0)+1
    rel=npc.relationships.setdefault('player',{'affection':0,'trust':0,'fear':0,'respect':0,'familiarity':0})
    needed=(iid=='core:clean_water' and npc.thirst>=45) or (item.nutrition>0 and npc.hunger>=45)
    trust_gain=4 if needed else 2;affection_gain=5 if needed else 3
    rel['trust']=min(100,int(rel.get('trust',0))+trust_gain)
    rel['affection']=min(100,int(rel.get('affection',0))+affection_gain)
    rel['familiarity']=min(100,int(rel.get('familiarity',0))+3)
    npc.memories.append({'minute':ctx.sim.clock.minute,'type':'gift','subject':'player','item_id':iid,'salience':8,'valence':affection_gain})
    npc.memories=npc.memories[-40:]
    return f'{npc.name} accepts the {item.name.lower()}'+(' gratefully; it answers an immediate need.' if needed else ' with thanks.')

def _conversation_clock_hold(term):
    pause=getattr(term,'pause_realtime',None)
    return pause() if callable(pause) else nullcontext()


def _npc_portrait(sim,npc):
    from worldseed.presentation.portraits import npc_portrait
    return npc_portrait(sim,npc)


def _conversation_menu(ctx:GameContext,term:Terminal,target,response:str='',*,simple=False)->str:
    from worldseed.systems import language
    if language.level(ctx.sim.state, language.spoken(ctx.sim.state,target))<language.FLUENT:
        simple=True
    owner=getattr(ctx.sim,'npcs',None) if getattr(term,'_live_panels',None) else None
    if owner is not None:owner.speaker_uid=target.uid
    try:
        with _conversation_clock_hold(term):
            if simple or hasattr(term, '_floating_feature_shell'):
                from worldseed.ui.chat import speak
                return speak(ctx,term,target)
            # Compatibility for callers requesting the older linked-topic presentation.
            return _conversation_thread(ctx,term,target,response)
    finally:
        if owner is not None:owner.speaker_uid=''


def _company_menu(ctx, term, nav, target):
    from worldseed.systems import martial_training, party
    sim = ctx.sim
    dismiss = target.uid in sim.state.player_party
    commands = {'join': CompanionCommand(ctx.player_id, target.uid, dismiss)}
    rows = [('join', 'Return to your duties' if dismiss else 'Travel with me')]
    for (uid, kind), (label, _) in martial_training.offers(sim, target).items():
        key = f'learn:{kind}:{uid}'
        rows.append((key, label))
        commands[key] = MartialLessonCommand(ctx.player_id, target.uid, uid, kind)
    count = len(party.members(sim))
    subtitle = f'{count} of {party.MAX_MEMBERS} companions. Travel together outdoors.'
    if target.occupation in martial_training.MASTERS:
        subtitle += ' Train with a master outdoors. Bring a known pupil close to join a drill.'
    nav.push(RouteState('company', 'Party and training'))
    choice = _stack_menu(term, nav, rows, subtitle=subtitle)
    if nav.current.route_id == 'company':
        nav.back()
    if choice in commands:
        sim.execute(commands[choice])
        return sim.log[-1].message if sim.log else ''


def _conversation_thread(ctx:GameContext,term:Terminal,target,response:str='')->str:
    from worldseed.systems import party, martial_training
    from worldseed.systems import place_knowledge as places
    sim=ctx.sim;dialogue=DialogueSystem(sim.state,sim.seed)
    if target.uid not in sim.state.introduced_npcs:response=''
    nav=NavigationStack(RouteState('npc-dialogue','Stranger',payload={'topic':'root','response':response}))

    def open_topic(topic_id:str)->None:
        # Returning to an ancestor restores that exact route, including its
        # spoken answer, selection and text page. Cyclic links cannot grow an
        # unbounded session stack. This state is never written into a save.
        for index,route in enumerate(nav._stack):
            if route.payload.get('topic')==topic_id:
                while nav.depth>index+1:nav.back()
                return
        route=RouteState(f'npc-dialogue:{topic_id}',topic_id.replace('_',' ').upper(),payload={'topic':topic_id})
        if nav.depth>=24:nav.replace(route)
        else:nav.push(route)

    while True:
        route=nav.current;topic=str(route.payload.get('topic','root'))
        vitals=ctx.entities.get(ctx.player_id,Vitals)
        if route.route_id == "npc-topic-search":
            found = dialogue.search_topics(target, sim.clock.minute, vitals,
                                           build_dialogue_facts(ctx, target), route.payload["query"])
            matches = found or [("__search_back", "No available matches · Back")]
            choice = _stack_menu(term, nav, matches, subtitle="Only subjects this person is willing to discuss.")
            if choice == "__search_back":
                nav.back()
            elif choice in dict(found):
                open_topic(choice)
            continue
        scene=dialogue.scene(target,sim.clock.minute,vitals,known=target.uid in sim.known_npc_ids(),topic=topic,
                             introduced=target.uid in sim.state.introduced_npcs,
                             facts=build_dialogue_facts(ctx,target))
        if nav.depth==1:nav.current.title=scene.speaker
        # Prose is a retained utterance. New branches sample current world
        # conditions, while returning to a parent preserves what was said.
        route.payload.setdefault('opening',scene.opening)
        route.payload.setdefault('spans',[{'text':span.text,'topic':span.topic} for span in scene.spans])
        route.payload.setdefault('label',scene.topic_label or scene.topic.replace('_',' ').title())
        response=str(route.payload.get('response',''))
        graphical=callable(getattr(term,'present_feature_menu',None))
        rows=[(option.key,option.label) for option in scene.options
              if not (graphical and option.action=='inspect')]
        if nav.depth==1 and target.uid in sim.state.introduced_npcs and getattr(target,'home_id',''):
            rows.insert(2, ('ask_home', 'Tell me about your home and work'))
        if (nav.depth==1 and target.uid in sim.state.introduced_npcs
                and (target.occupation in party.ROLES or target.uid in sim.state.player_party)):
            label = 'Combat master - party and training' if target.occupation in martial_training.MASTERS else 'Travel together'
            rows.insert(1, ('company', label))
        data={'introduced':target.uid in sim.state.introduced_npcs,'question':route.payload.get('question',''),
              'speaker':scene.speaker,'role':scene.role,'opening':route.payload['opening'],'response':response,
              'context':scene.context,'npc_uid':target.uid,'options':rows,'topic':scene.topic,
              'portrait':_npc_portrait(sim,target),'time_paused':not getattr(term,'_live_panels',None) or term._live_panels.clock.effective_paused,
              'relationship':dict(scene.relationship),'transcript_page':route.scroll,
              'spans':route.payload['spans'],'topic_label':route.payload['label'],
              'path':[{'index':i,'label':r.payload.get('label',r.title),'topic':r.payload.get('topic','root')} for i,r in enumerate(nav._stack)],
              'thread':[{'topic':r.payload.get('topic','root'),'label':r.payload.get('label',r.title),
                         'text':r.payload.get('opening',''),'response':r.payload.get('response','')} for r in nav._stack[:-1]]}
        choice=_stack_menu(term,nav,rows,subtitle='Follow highlighted words to explore a topic. Esc returns to the previous thread.',presentation='npc_dialogue',presentation_data=data)
        route.scroll=max(0,int(data.get('transcript_page',route.scroll)))
        if choice in (None,'goodbye'):return response or scene.opening
        if choice=='__BACK__':continue
        if choice=='ask_home' and choice in dict(rows):
            sim.execute(AskHomeCommand(ctx.player_id, target.uid))
            route.payload.update(question=dict(rows)[choice],response=sim.log[-1].message if sim.log else '')
            route.scroll=0
            continue
        if choice=='company' and choice in dict(rows):
            reply = _company_menu(ctx,term,nav,target)
            if reply is not None:
                route.payload.update(question=dict(rows)[choice], response=reply)
                route.scroll=0
            continue
        if choice in ('UI_ACTION:transcript_previous','UI_ACTION:transcript_next'):
            maximum=max(0,int(data.get('transcript_pages',route.scroll+2))-1)
            route.scroll=max(0,min(maximum,route.scroll+(-1 if choice.endswith('previous') else 1)));continue
        if isinstance(choice,str) and choice.startswith('UI_ACTION:path:'):
            try:index=int(choice.rsplit(':',1)[1])
            except ValueError:continue
            if 0<=index<nav.depth-1:
                while nav.depth>index+1:nav.back()
            continue
        if isinstance(choice,str) and choice.startswith('UI_ACTION:topic:'):
            topic_id=choice[len('UI_ACTION:topic:'):]
            # Pointer tokens are untrusted UI input. Only links actually
            # offered in this utterance and the current scene may navigate.
            offered={span.topic for span in scene.spans if span.topic}
            spoken={span['topic'] for span in route.payload['spans'] if span.get('topic')}
            if topic_id in offered & spoken:open_topic(topic_id)
            continue
        if choice=='UI_ACTION:inspect':choice='inspect'
        if choice=='inspect' and not any(o.key=='inspect' for o in scene.options):
            push=getattr(term,'push_floating_panel',None);pop=getattr(term,'pop_floating_panel',None)
            if callable(push):push()
            try:_npc_profile_menu(ctx,term,target.uid)
            finally:
                if callable(pop):pop()
            continue
        if choice in ('UI_ACTION:lessons','UI_ACTION:quests') and target.uid in sim.state.introduced_npcs:
            from worldseed.systems.dialogue import DialogueOption
            verb=choice.partition(':')[2]
            option=DialogueOption(verb,'Practical lessons' if verb=='lessons' else 'Personal requests','',action=verb)
        else:
            option=next((row for row in scene.options if row.key==choice),None)
        if option is None:continue
        if option.next_topic:
            if option.key=='back':nav.back()
            else:open_topic(option.next_topic)
            continue
        if (getattr(term,'_live_panels',None) and option.action!='inspect'
                and sim._conversation_target(target.uid,notify=False) is None):
            route.payload.update(question='Out of earshot', response='Move closer to continue the conversation.')
            route.scroll=0
            continue
        route.payload['question']=option.label
        if option.action=='lessons':
            from worldseed.systems.mentoring import lessons
            from worldseed.sim.commands import LessonCommand
            plans,note=lessons(sim,target)
            if not plans:
                route.payload['response']=note
            else:
                nav.push(RouteState('lesson','Learn from '+target.name))
                selected=_stack_menu(term,nav,[(p.key,f'{p.title} · {p.minutes} min') for p in plans],subtitle=note)
                if nav.current.route_id=='lesson':nav.back()
                if selected in {p.key for p in plans}:
                    last_note=sim.state.conversation_notes[-1:]
                    sim.execute(LessonCommand(ctx.player_id,target.uid,selected))
                    learned=sim.state.conversation_notes[-1:]
                    route.payload['response']=learned[0]['reply'] if learned and learned!=last_note and learned[0]['topic']=='lesson' else (sim.log[-1].message if sim.log else note)
            route.scroll=0
            continue
        if option.action=='introduce':
            sim.execute(IntroduceNPCCommand(ctx.player_id,target.uid))
            response=sim.log[-1].message if sim.log else ''
            nav.reset_to_root();nav.current.selected=0;nav.current.scroll=0
            # Invalidate the stranger transcript cache immediately. Otherwise
            # the new speaker name is known but the on-screen greeting still
            # contains the anonymous pre-introduction utterance until exit.
            nav.current.payload={'topic':'root','response':response}
            updater=getattr(term,'invalidate_dialogue_cache',None)
            if callable(updater):updater()
            continue
        if option.action == "quests":
            from worldseed.ui.quest_board import choose_quest, submit
            command = choose_quest(ctx, term, nav, target.uid)
            if command:
                submit(ctx, term, command)
                route.payload["response"] = sim.log[-1].message if sim.log else ""
                route.scroll = 0
            continue
        dialogue.apply_option(target,option,sim.clock.minute)
        route.scroll=0
        if option.action=='inspect':
            push=getattr(term,'push_floating_panel',None);pop=getattr(term,'pop_floating_panel',None)
            if callable(push):push()
            try:_npc_profile_menu(ctx,term,target.uid)
            finally:
                if callable(pop):pop()
            continue
        if option.action == 'find_topic':
            query = prompt_text(term, 'CONVERSATION TOPICS', 'Search by subject (blank shows all)')
            if query is not None:
                nav.push(RouteState("npc-topic-search", "SEARCH TOPICS", payload={"query": query}))
            continue
        if option.action in {'area', 'chart', 'local_knowledge'}:
            update = ""
            if option.action == 'area':
                response = _learn_area_from_npc(ctx, target)
            elif option.action == 'chart':
                response = places.buy_chart(sim, target.uid, ctx.entities.get(ctx.player_id, Inventory))
            else:
                from worldseed.systems.npc_knowledge import NPCKnowledgeSystem
                knowledge = NPCKnowledgeSystem(sim.state, sim.registry, getattr(sim, 'economy', None))
                response, facts = knowledge.answer(target, option.key)
                update = knowledge.disclose(facts)
            if option.key=='market_news' and getattr(term,'_live_panels',None):
                from worldseed.systems.commission_offers import offers
                paid=offers(sim,target.uid)
                if paid:
                    offer=paid[0]
                    response+=f" I can pay {offer.copper}c for {offer.quantity} × {sim.registry.items[offer.item].name}. Choose Jobs to see my terms."
                else:
                    response+=" I have no personal requests today. Check the public board by the market."
            places.remember(sim.state, target, option.key, option.label, response, sim.clock.minute)
            route.payload['response'] = response + (f"\n\n{update}." if update else "")
            continue
        if option.action=='knowledge':
            before=len(sim.log);sim.begin_conversation(target.uid)
            response=sim.log[-1].message if len(sim.log)>before else f'{target.name} has nothing new to add.'
            route.payload['response']=response
            continue
        if option.action=='gift':route.payload['response']=_gift_npc(ctx,term,target);continue
        if option.action=='trade':
            from worldseed.ui.counter_trade import trade_with_person
            result=trade_with_person(ctx,term,nav,target,'buy')
            if result:route.payload['response']=result
            continue
        if option.action=='attack':
            return _encounter_action(ctx,term,target.uid)
        route.payload['response']=option.response

def _aftermath_action(ctx,term,target,nav=None):
    from worldseed.ui.aftermath_menu import choose
    from worldseed.systems.aftermath import available, fallen
    sim=ctx.sim
    if not available(sim,target):
        return 'That person is no longer in reach or offering terms.'
    if fallen(sim,target):
        # A talk target can fall before the menu opens. Use the same retained
        # loot screen as a direct click, reserving single decisions for bargains.
        return _body_action(ctx,term,target,'open',nav)
    with _conversation_clock_hold(term):
        decision=choose(term,sim,target,nav)
        if not decision:return UI_BACK
        sim.execute(decision)
        return sim.log[-1].message if sim.log else ''


def _approach_person(ctx,term,npc,walk_to_visible_target,nav,*,resolve=False):
    from worldseed.systems import aftermath
    sim=ctx.sim
    # Follow the selected person, never a replacement at their old tile.
    from worldseed.ui.auto_pickup import MAX_AUTO_MOVES
    budget = MAX_AUTO_MOVES
    for attempt in range(5):
        if (sim.state.npcs.get(npc.uid) is not npc or not npc.alive or
                npc.uid in sim.state.interior_actors or not in_sight(sim,npc)):
            return 'That person has moved out of view.'
        now = WorldPos(npc.x,npc.y,npc.z)
        here = sim.player_pos
        if now.z == here.z and abs(now.x-here.x)+abs(now.y-here.y) <= 1:
            if resolve:
                if aftermath.fallen(sim,npc):
                    return _body_action(ctx,term,npc,'open',nav)
                return _aftermath_action(ctx,term,npc,nav)
            return _talk_action(ctx,term,npc.uid)
        if attempt == 4 or budget <= 0:
            return 'They kept moving. Try speaking to them when they stop.'
        if attempt == 0 and not _prepare_player_walk(term):
            return 'World paused. Space resumes walking.'
        def moved(target=now):
            return (sim.state.npcs.get(npc.uid) is not npc or
                    npc.uid in sim.state.interior_actors or
                    (npc.x,npc.y,npc.z) != (target.x,target.y,target.z))
        steps, problem = walk_to_visible_target(sim,ctx.player_id,now,
                                                 budget=budget, target_moved=moved)
        if problem:return problem
        budget -= steps

def _talk_action(ctx:GameContext,term:Terminal,npc_uid:str='')->str:
    with _conversation_clock_hold(term):
        return _talk_action_paused(ctx,term,npc_uid)


def _talk_action_paused(ctx:GameContext,term:Terminal,npc_uid:str='')->str:
    sim=ctx.sim;p=sim.player_pos
    inside=sim.interiors.player_presence()
    if inside is not None:
        from worldseed.systems.conversation import speaker
        nearby=[n for uid,a in sim.interiors.actors_in_space(inside.space_id)
                if (a.x-inside.x)**2+(a.y-inside.y)**2<=1800**2 and (n:=speaker(sim,uid))]
        if npc_uid:nearby=[n for n in nearby if n.uid==npc_uid]
        if not nearby:return 'Nobody is close enough to talk to.'
        uid=nearby[0].uid if len(nearby)==1 else _select(term,'TALK TO',[(n.uid,n.name if n.uid in sim.introduced_npc_ids() else 'Stranger') for n in nearby])
        if not uid:return UI_BACK
        return _conversation_menu(ctx,term,sim.state.npcs[uid],simple=True)
    local = getattr(getattr(sim,'npcs',None),'nearby_npcs',None)
    people = local(p,1) if local else sim.state.npcs.values()
    nearby = {n.uid:n for n in people if n.alive and n.z==p.z
              and n.uid not in sim.state.interior_actors and abs(n.x-p.x)+abs(n.y-p.y)<=1}
    if not nearby:return 'Nobody is close enough to talk to.'
    if not npc_uid and len(nearby)>1:
        known = sim.introduced_npc_ids()
        npc_uid = _select(term, 'TALK TO', [(uid, f'{n.name} — {work_title(n)}' if uid in known
                                              else 'Stranger') for uid,n in nearby.items()])
        if not npc_uid:return UI_BACK
    target = nearby.get(npc_uid) if npc_uid else next(iter(nearby.values()))
    if target is None:return 'That person is no longer close enough to talk to.'
    from worldseed.systems import aftermath
    if aftermath.fallen(sim,target) or aftermath.yielding(sim,target):
        return _aftermath_action(ctx,term,target)
    return _conversation_menu(ctx,term,target,simple=True)

def _near_market(sim:Simulation, settlement_id=''):
    from worldseed.systems.market_access import market_distance
    candidates=[]
    known=sim.known_settlement_ids()
    for uid in ((settlement_id,) if settlement_id else known):
        town=sim.state.settlements.get(uid)
        if not town or uid not in known:continue
        distance=market_distance(sim,town)
        if distance is not None:candidates.append((distance,town))
    return min(candidates,key=lambda row:(row[0],row[1].uid),default=(0,None))[1]

def _casing_notes(ctx:GameContext,term:Terminal,property_id:str)->str:
    sim=ctx.sim;intel=sim.casing.intel_for(property_id);structure=sim.settlement_physicalization.structure_by_id(property_id)
    if intel is None or structure is None:
        return 'No casing notes have been gathered for this property.'
    summary=sim.casing.summary(property_id);known=sim.known_npc_ids()
    owner='Unknown'
    if intel.owner_known:
        if intel.owner_uid in sim.state.npcs:
            owner=sim.state.npcs[intel.owner_uid].name if intel.owner_uid in known else 'Unidentified private owner'
        elif intel.owner_uid in sim.state.settlements:
            town=sim.state.settlements[intel.owner_uid]
            owner=town.name if town.uid in sim.known_settlement_ids() else 'Settlement authority'
        elif intel.owner_uid:
            owner='Known institution'
    room_labels=[]
    for uid in intel.room_ids:
        room=sim.settlement_physicalization.room_by_id(uid)
        if room is not None:room_labels.append(str(room.kind).replace('_',' ').title())
    storage_rows=[]
    for container in sim.property_storage.for_property(property_id):
        if container.uid in intel.storage_uids:
            distance=abs(container.x-sim.player_pos.x)+abs(container.y-sim.player_pos.y)
            storage_rows.append(f'{container.name} — {"within reach" if distance<=1 else "located"}')
    known_occupants=[sim.state.npcs[uid].name for uid in intel.occupant_uids if uid in known and uid in sim.state.npcs]
    unidentified=max(0,len(intel.occupant_uids)-len(known_occupants))
    occupants=', '.join(known_occupants)
    if unidentified:occupants+=((', ' if occupants else '')+f'{unidentified} unidentified')
    lines=[
        f'Property: {str(structure.function).replace("_"," ").title()}',
        f'Exterior survey: {int(summary.get("survey_progress",0))}%',
        f'Main entrance: {"identified" if intel.entrance_known else "not identified"}',
        f'Owner: {owner}',
        f'Attention: {str(summary.get("attention","low")).title()}',
        f'Sessions: {int(summary.get("sessions",0))}',
        '',
        'Known rooms: '+(', '.join(sorted(set(room_labels))) if room_labels else 'none'),
        'Known occupants: '+(occupants or 'none'),
        'Known storage: '+(str(len(storage_rows)) if storage_rows else 'none'),
        'Known access points: '+str(len(intel.door_uids)),
        'Known locks: '+str(len(intel.lock_uids)),
    ]
    lines.extend(f'  {row}' for row in storage_rows[:6])
    lock_rows=[]
    for uid in intel.lock_uids:
        door=sim.property_security.door_by_id(uid)
        if door is None:continue
        state='forced open' if door.forced else 'unlocked' if not door.locked else 'locked'
        lock_rows.append(f'  {door.role.replace("_"," ").title()}: {sim.property_security.lock_band(door.lock_level)} lock — {state} — condition {door.condition}%')
    if lock_rows:lines+=['','Known security:']+lock_rows[:6]
    lines+=['','Observe exposed sides, doors and yards from nearby sightlines. You do not need to squeeze into every alley. Entering rooms still reveals only spaces and storage you physically reach.']
    _view_text(term,box('CASING NOTES',lines,screen_width(term.size()[0],96)))
    return UI_BACK


def _steal_property_storage_action(ctx:GameContext,term:Terminal,container)->str:
    if getattr(term,'mouse_ui',False) and callable(getattr(term,'present_feature_menu',None)):
        return _storage_menu(ctx,term,container.uid)
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    if sim.state.player_hunting_stance!='stalk':
        return 'Select Sneak mode before attempting storage theft.'
    error=_container_reach_error(sim,container)
    if error:return error
    rows=[
        (iid,f'{reg.items[iid].name} — x{n} — value {sim.player_trade_price(container.settlement_id,iid,True)}c')
        for iid,n in sorted(container.items.items()) if n>0 and iid in reg.items
    ]
    if not rows:return f'{container.name} is empty.'
    if hasattr(term,"_panel_item_sprite"):
        from worldseed.ui.rummage import play
        return play(ctx,term,container.items,container=container) or UI_BACK
    iid=_select(term,'PROPERTY STORAGE',rows,subtitle=f'{container.name} • taking an item is theft.')
    if not iid:return UI_BACK
    maximum=min(10,int(container.items.get(iid,0)))
    quantities=[q for q in (1,2,5,10) if q<=maximum]
    qkey=_select(term,'STEAL · QUANTITY',[(str(q),f'{q} × {reg.items[iid].name}') for q in quantities]) if quantities else None
    if not qkey:return UI_BACK
    amount=int(qkey)
    snap=sim.stealth_snapshot();known=sim.known_npc_ids()
    watcher_names=[
        (sim.state.npcs[uid].name if uid in known and uid in sim.state.npcs else 'Stranger')
        for uid in snap.get('seen_by',())
        if uid in sim.state.npcs and sim.state.npcs[uid].settlement_id==container.settlement_id
    ]
    risk='No current observer has line of sight.' if not watcher_names else 'Seen by: '+', '.join(watcher_names[:4])
    confirm=_select(term,'STEAL · REVIEW',[('confirm','Take item'),('back','Cancel')],subtitle=f'{amount} × {reg.items[iid].name}. {risk}')
    if confirm!='confirm':return UI_BACK
    sim.execute(StealContainerCommand(pid,container.uid,iid,amount))
    return sim.log[-1].message if sim.log else ''


def _steal_market_action(ctx:GameContext,term:Terminal,town,*,market_uid="")->str:
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    if not sim.state.player_stealth_mode:
        sim.execute(ToggleStealthCommand(pid,True))
        return sim.log[-1].message if sim.log else ''
    if hasattr(term,"_panel_item_sprite"):
        from worldseed.systems.market_theft import reach
        from worldseed.ui.rummage import play
        access=reach(sim,town,market_uid)
        if not access.can_attempt:return access.reason
        return play(ctx,term,town.stocks,town=town,market_uid=access.property_id) or UI_BACK
    rows=[]
    for iid,n in sorted(town.stocks.items()):
        if n<=0 or iid not in reg.items:continue
        value=sim.player_trade_price(town.uid,iid,True)
        rows.append((iid,f'{reg.items[iid].name} — stock {n} — value {value}c'))
    iid=_select(
        term,'STEAL FROM MARKET',rows,
        subtitle='Sight cones use NPC facing plus real terrain, doors and generated building walls.',
    )
    if not iid:return UI_BACK
    maximum=min(10,town.stocks.get(iid,0))
    quantities=[q for q in (1,2,5,10) if q<=maximum]
    qkey=_select(
        term,'STEAL · QUANTITY',
        [(str(q),f'{q} × {reg.items[iid].name} — value {q*sim.player_trade_price(town.uid,iid,True)}c') for q in quantities],
    ) if quantities else None
    if not qkey:return UI_BACK
    amount=int(qkey)
    snap=sim.stealth_snapshot();seen=list(snap.get('seen_by',()))
    known=sim.known_npc_ids()
    watcher_names=[
        (sim.state.npcs[uid].name if uid in known and uid in sim.state.npcs else 'Stranger')
        for uid in seen if uid in sim.state.npcs and sim.state.npcs[uid].settlement_id==town.uid
    ]
    risk='No current observer has line of sight.' if not watcher_names else 'Seen by: '+', '.join(watcher_names[:4])
    confirm=_select(
        term,'STEAL · REVIEW',
        [('confirm','Take goods'),('back','Cancel')],
        subtitle=f'{amount} × {reg.items[iid].name}. {risk}',
    )
    if confirm!='confirm':return UI_BACK
    sim.execute(StealMarketCommand(pid,town.uid,iid,amount,market_uid=market_uid))
    return sim.log[-1].message if sim.log else ''

def _look_mode(ctx:GameContext,term:Terminal)->None:
    interiors=getattr(ctx.sim,'interiors',None)
    if interiors is not None and interiors.player_presence() is not None:
        from worldseed.ui.interior_inspection import interior_look_screen
        _view_text(term,interior_look_screen(ctx.sim,ctx.registry,screen_width(term.size()[0],88)))
        return
    sim=ctx.sim;renderer=Renderer(ctx.registry);cursor=sim.player_pos
    while True:
        known=sim.is_discovered(cursor)
        if known:
            tile=sim.world.tile_at(cursor);msg=f'LOOK {cursor.x},{cursor.y},z{cursor.z}: {tile.terrain.name}. Enter=details, ESC=exit.'
        else:msg=f'LOOK {cursor.x},{cursor.y},z{cursor.z}: unexplored. Enter=details, ESC=exit.'
        _present_game_frame(term,ctx,renderer,msg,cursor);k=term.read_key()
        if k.startswith('UI_WORLD:'):
            _,x,y=k.split(':');nxt=WorldPos(int(x),int(y),sim.player_pos.z)
            if max(abs(nxt.x-sim.player_pos.x),abs(nxt.y-sim.player_pos.y))<=35:cursor=nxt
            continue
        if k in ('ESC','q','Q'):return
        if k in ('\r','\n'):
            physical=getattr(sim,'settlement_physicalization',None)
            shell=physical.shell_at(cursor) if physical and pos_key(cursor.x,cursor.y,cursor.z) in getattr(sim,'visible_tiles_set',()) else None
            if shell:
                from worldseed.ui.housing_window import show
                show(term,sim,NavigationStack(RouteState('look','Look')),shell.uid,
                     site=physical.structure_by_id(shell.uid))
            elif known:_view_text(term,look_screen(sim,screen_width(term.size()[0],118),cursor))
            continue
        direction=DIRECTION_KEYS.get(k.lower() if len(k)==1 else k)
        if direction:
            nxt=cursor.moved(*direction)
            # Looking is local and cannot force realization of arbitrary distant space.
            if max(abs(nxt.x-sim.player_pos.x),abs(nxt.y-sim.player_pos.y))<=35:cursor=nxt

def _nearby_water(sim:Simulation)->bool:
    return sim.water_access().nearby

def _player_station_ids(sim:Simulation)->set[str]:
    # The same authoritative read is also usable by lightweight UI fixtures.
    return Simulation._player_station_ids(sim)

def _process_carcass_menu(ctx:GameContext,term:Terminal)->str:
    from worldseed.ui.fieldcraft import choose_action
    selection=choose_action(ctx.sim,term,ctx=ctx)
    if selection is None:return UI_BACK
    ctx.sim.execute(ProcessCarcassCommand(ctx.player_id,*selection))
    return ctx.sim.log[-1].message if ctx.sim.log else ''

def _preservation_menu(ctx:GameContext,term:Terminal)->str:
    sim=ctx.sim
    from worldseed.ui.fieldcraft import preservation_rows
    pick=_select(term,'PRESERVE / PROCESS OVER TIME',preservation_rows(sim),
                 subtitle='One batch per station. Collect finished goods from the ground there.')
    if not pick:return UI_BACK
    sim.execute(StartProcessingCommand(ctx.player_id,pick));return sim.log[-1].message if sim.log else ''

def _cooking_menu(ctx:GameContext,term:Terminal)->str:
    sim=ctx.sim;reg=ctx.registry;inv=ctx.entities.get(ctx.player_id,Inventory)
    stations=_player_station_ids(sim)
    water_access=sim.water_access()
    water=water_access.can_drink
    methods=[]
    missing = {m.station for m in reg.cooking_methods.values()} - stations
    weather_notes = {sid: sim.station_weather_warning(sid) for sid in sorted(missing)}
    for m in reg.cooking_methods.values():
        station=reg.structures[m.station].name if m.station in reg.structures else m.station
        ready=m.station in stations and (not m.cookware or inv.count(m.cookware)>0) and (not m.requires_water or water)
        note=[]
        warning = weather_notes.get(m.station)
        if m.station not in stations and not warning:note.append(station)
        if m.cookware and inv.count(m.cookware)<=0:note.append(reg.items[m.cookware].name)
        if m.requires_water and not water:note.append('fresh or clean water')
        if warning:
            status = 'BLOCKED'
            hint = warning + (' Needs ' + ', '.join(note) if note else '')
        else:
            status='READY' if ready else 'NEEDS'
            hint=', '.join(note) if note else (water_access.cooking_note if m.requires_water else station)
        methods.append((m.id,f'[{status}] {m.name} — {hint} · {m.min_ingredients}-{m.max_ingredients} ingredients'))
    from worldseed.ui.meal_menu import choose_recipe
    from worldseed.ui.terminal import pause_realtime_callback
    with pause_realtime_callback(term):
        command = choose_recipe(ctx, term, methods, stations, water_access, weather_notes)
    if command is None:
        return UI_BACK
    sim.execute(command)
    return sim.log[-1].message if sim.log else ''

def _rest_menu(ctx:GameContext,term:Terminal)->str:
    from worldseed.systems.food import CRITICAL_RESERVE_MAX, REST_RESERVE_MINIMUM
    from worldseed.systems.recovery import reserve_levels, rest_conditions
    conditions=rest_conditions(ctx.sim)
    cover='sheltered' if conditions.thermal.sheltered else 'exposed'
    now = ctx.sim.clock.minute
    vitals = ctx.sim.entities.get(ctx.player_id, Vitals)
    rows = []
    for minutes, label in ((60, 'Rest 1 hour'), (240, 'Rest 4 hours'), (480, 'Sleep 8 hours')):
        food, water = reserve_levels(vitals, now, now + minutes)
        warning = ''
        if min(food, water) <= CRITICAL_RESERVE_MAX:
            warning = ' · HP at risk'
        elif min(food, water) < REST_RESERVE_MINIMUM:
            warning = ' · No healing'
        rows.append((str(minutes), f'{label} · Food {food} · Water {water}{warning}'))
    pick=_select(term,'REST / SLEEP',rows,subtitle=f'{conditions.place.title()} · {cover} · {conditions.summary}\nEstimated reserves on waking')
    if not pick:return UI_BACK
    ctx.sim.execute(RestCommand(ctx.player_id,int(pick)));return ctx.sim.log[-1].message if ctx.sim.log else ''

def _hunt_action(ctx:GameContext,term:Terminal,initial:WorldPos|None=None)->str:
    sim=ctx.sim;reg=ctx.registry;inv=ctx.entities.get(ctx.player_id,Inventory);weapon=sim.combat.readied_weapon(inv)
    if not weapon or weapon.range<=1:return 'Ready a ranged or throwable weapon first.'
    p=sim.player_pos;renderer=Renderer(reg);zone='center'
    if initial is not None:
        cursor=initial
    else:
        candidates=visible_animals(sim,p,weapon.range).values()
        target=min(candidates,key=lambda c:abs(c.x-p.x)+abs(c.y-p.y),default=None)
        cursor=WorldPos(target.x,target.y,target.z) if target else p.moved(1,0)
    zones={'1':'center','2':'vitals','3':'head','4':'legs'}
    while True:
        c=visible_animals(sim,cursor).get(cursor)
        desc=(reg.species[c.species_id].name if c else 'No animal');dist=abs(cursor.x-p.x)+abs(cursor.y-p.y)
        aim=sim.state.player_aim_quality if c and sim.state.player_aim_target==c.uid and sim.state.player_aim_zone==zone else 0
        overlay=ranged_overlay(sim,weapon,cursor,zone)
        difficulty=overlay.get('cursor_difficulty','outside sector')
        ammo = f' · {reg.items[weapon.ammo_item].name} ×{inv.count(weapon.ammo_item)}' if weapon.ammo_item else ''
        _present_game_frame(term,ctx,renderer,f'AIM: {desc} | {weapon.name}{ammo} | range {dist}/{weapon.range} | {difficulty.upper()} | zone {zone} | aim {aim}/100 | T steady | Enter fire | 1 center 2 vitals 3 head 4 legs | Esc',cursor,overlay)
        k=term.read_key();low=k.lower() if len(k)==1 else k
        if k.startswith('UI_TARGET_HOVER:'):
            _,x,y=k.split(':');n=WorldPos(int(x),int(y),p.z)
            if 1<=abs(n.x-p.x)+abs(n.y-p.y)<=weapon.range:cursor=n
            continue
        if k.startswith('UI_WORLD:'):
            _,x,y=k.split(':');n=WorldPos(int(x),int(y),p.z)
            if 1<=abs(n.x-p.x)+abs(n.y-p.y)<=weapon.range:cursor=n
            continue
        if low in ('ESC','q'):return UI_BACK
        if low in zones:zone=zones[low];continue
        if low in DIRECTION_KEYS:
            dx,dy=DIRECTION_KEYS[low];n=cursor.moved(dx,dy)
            if abs(n.x-p.x)+abs(n.y-p.y)<=weapon.range:cursor=n
            continue
        if low=='t':
            if not c:continue
            if not target_still_visible(sim,p,cursor,c):return 'That animal is no longer visible there.'
            uid=c.uid;sim.execute(AimCommand(ctx.player_id,uid,zone))
            cursor=next((pos for pos,a in visible_animals(sim,p,weapon.range).items() if a.uid==uid),cursor)
            continue
        if low in ('ENTER',' ','\r','\n'):
            if not c:continue
            if not target_still_visible(sim,p,cursor,c):return 'That animal is no longer visible there.'
            sim.execute(RangedAttackCommand(ctx.player_id,c.uid));return sim.log[-1].message if sim.log else ''

def _body_action(ctx,term,person,initial,nav):
    from worldseed.systems import remains
    from worldseed.ui.combat_result import review, ATTACK, SWITCH
    sim=ctx.sim
    if remains.resolve(sim,person.uid) is not person:
        return 'That target is no longer there.'
    if initial!='open' and not remains.reachable(sim,person):
        return 'Move closer to the body first.'
    if not sim.interiors.player_presence() and getattr(term,'_live_panels',None):
        return _encounter_action(ctx,term,person.uid,initial=initial) or UI_BACK
    with _conversation_clock_hold(term):
        result=review(ctx,term,person,nav,initial=initial)
    if result in (ATTACK,SWITCH):
        return 'Use the graphical client for tactical encounters.'
    return result or UI_BACK


def _encounter_action(ctx,term,uid='',*,initial='open'):
    from worldseed.ui.encounter_panel import panel
    if ctx.sim.interiors.player_presence() is not None:
        from worldseed.systems.remains import indoor_reach
        slot=ctx.sim.state.interior_actors.get(uid)
        if not slot or not indoor_reach(ctx.sim,slot):
            reason='Move within reach on the same side of the door to confront them.'
            ctx.sim._message(reason)
            return reason
    if not getattr(term,'_live_panels',None):
        return 'Use the graphical client for tactical encounters.'
    try:
        reply=panel(ctx,term,uid,initial=initial)
        if reply and reply!=UI_BACK and (not ctx.sim.log or ctx.sim.log[-1].message!=reply):
            ctx.sim._message(reply)
        return reply
    finally:
        term._tactics_closed_turn=ctx.sim.turn

def _melee_attack_action(ctx:GameContext,term:Terminal,initial:WorldPos|None=None)->str:
    sim=ctx.sim;reg=ctx.registry;inv=ctx.entities.get(ctx.player_id,Inventory);weapon=sim.combat.readied_weapon(inv)
    if weapon and 'ranged' in weapon.tags and not weapon.throwable:return f'The {weapon.name.lower()} is not suited to melee.'
    p=sim.player_pos;reach=max(1,weapon.reach if weapon else 1);renderer=Renderer(reg);mode='standard'
    mode_keys={'1':'standard','2':'quick','3':'power','4':'thrust'}
    if initial is not None:
        cursor=initial
    else:
        candidates=[c for pos,c in visible_animals(sim,p,reach).items() if pos!=p]
        target=min(candidates,key=lambda c:abs(c.x-p.x)+abs(c.y-p.y),default=None)
        cursor=WorldPos(target.x,target.y,target.z) if target else p.moved(1,0)
    while True:
        allowed=sim.combat.available_melee_modes(weapon)
        if mode not in allowed:mode='standard'
        profile=sim.combat.melee_mode_profile(weapon,mode)
        dist=abs(cursor.x-p.x)+abs(cursor.y-p.y)
        c=visible_animals(sim,cursor).get(cursor)
        desc=reg.species[c.species_id].name if c else 'Empty tile'
        overlay=melee_overlay(sim,weapon,cursor,mode);difficulty=overlay.get('cursor_difficulty','out of reach')
        name=weapon.name if weapon else 'Unarmed'
        mode_help=' '.join(f'{i}:{m}' for i,m in mode_keys.items() if m in allowed)
        cost=overlay["cursor_cost"]
        _present_game_frame(term,ctx,renderer,f'MELEE: {desc} | {name} | {mode.upper()} | reach {dist}/{reach} | {difficulty.upper()} | stamina {cost} | {mode_help} | Enter attack | Esc',cursor,overlay)
        k=term.read_key();low=k.lower() if len(k)==1 else k
        if k.startswith('UI_TARGET_HOVER:'):
            _,x,y=k.split(':');n=WorldPos(int(x),int(y),p.z)
            if 1<=abs(n.x-p.x)+abs(n.y-p.y)<=reach:cursor=n
            continue
        if k.startswith('UI_WORLD:'):
            _,x,y=k.split(':');n=WorldPos(int(x),int(y),p.z)
            if 1<=abs(n.x-p.x)+abs(n.y-p.y)<=reach:cursor=n
            continue
        if low in ('ESC','q'):return UI_BACK
        if low in mode_keys and mode_keys[low] in allowed:mode=mode_keys[low];continue
        if low in DIRECTION_KEYS:
            dx,dy=DIRECTION_KEYS[low];n=cursor.moved(dx,dy)
            if 1<=abs(n.x-p.x)+abs(n.y-p.y)<=reach:cursor=n
            continue
        if low in ('ENTER',' ','\r','\n'):
            if not c:continue
            if not target_still_visible(sim,p,cursor,c):return 'That animal is no longer visible there.'
            if getattr(term,'_live_panels',None):return _encounter_action(ctx,term,c.uid)
            sim.execute(AttackCommand(ctx.player_id,cursor.x-p.x,cursor.y-p.y,mode));return sim.log[-1].message if sim.log else ''

def _shield_bash_action(ctx:GameContext,term:Terminal)->str:
    sim=ctx.sim;reg=ctx.registry;shield=sim.combat.equipped_shield()
    if not shield:return 'Equip a shield before attempting a bash.'
    p=sim.player_pos;renderer=Renderer(reg)
    candidates=[c for pos,c in visible_animals(sim,p,1).items() if pos!=p]
    target=min(candidates,key=lambda c:c.uid,default=None)
    cursor=WorldPos(target.x,target.y,target.z) if target else p.moved(1,0)
    while True:
        c=visible_animals(sim,cursor).get(cursor)
        desc=reg.species[c.species_id].name if c else 'Empty tile'
        overlay=melee_overlay(sim,None,cursor,'standard')
        _present_game_frame(term,ctx,renderer,f'SHIELD BASH: {desc} | {shield.name} | adjacent | Enter bash | Esc',cursor,overlay)
        k=term.read_key();low=k.lower() if len(k)==1 else k
        if k.startswith('UI_TARGET_HOVER:') or k.startswith('UI_WORLD:'):
            _,x,y=k.split(':');n=WorldPos(int(x),int(y),p.z)
            if abs(n.x-p.x)+abs(n.y-p.y)==1:cursor=n
            continue
        if low in ('ESC','q'):return UI_BACK
        if low in DIRECTION_KEYS:
            dx,dy=DIRECTION_KEYS[low];cursor=p.moved(dx,dy);continue
        if low in ('ENTER',' ','\r','\n'):
            if not c:continue
            if not target_still_visible(sim,p,cursor,c):return 'That animal is no longer visible there.'
            sim.execute(ShieldBashCommand(ctx.player_id,cursor.x-p.x,cursor.y-p.y));return sim.log[-1].message if sim.log else ''

def _disengage_action(ctx:GameContext,term:Terminal)->str:
    sim=ctx.sim;reg=ctx.registry;p=sim.player_pos;renderer=Renderer(reg);cursor=p.moved(1,0)
    while True:
        _present_game_frame(term,ctx,renderer,'DISENGAGE: choose an adjacent retreat tile that increases distance from every adjacent threat | Enter retreat | Esc',cursor)
        k=term.read_key();low=k.lower() if len(k)==1 else k
        if k.startswith('UI_TARGET_HOVER:') or k.startswith('UI_WORLD:'):
            _,x,y=k.split(':');n=WorldPos(int(x),int(y),p.z)
            if abs(n.x-p.x)+abs(n.y-p.y)==1:cursor=n
            continue
        if low in ('ESC','q'):return UI_BACK
        if low in DIRECTION_KEYS:
            dx,dy=DIRECTION_KEYS[low];cursor=p.moved(dx,dy);continue
        if low in ('ENTER',' ','\r','\n'):
            sim.execute(DisengageCommand(ctx.player_id,cursor.x-p.x,cursor.y-p.y))
            return sim.log[-1].message if sim.log else ''

def _combat_arena_menu(ctx:GameContext,term:Terminal)->str:
    """Developer combat laboratory that uses authoritative simulation commands."""
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    nav=NavigationStack(RouteState('arena','COMBAT TEST ARENA'));status=''
    root=[
        ('presets','Load practice orientation'),
        ('items','Spawn weapons, shields & ammunition'),
        ('animals','Spawn an animal at a chosen bearing/range'),
        ('stats','Set combat skills / attributes'),
        ('injuries','Apply or heal injury states'),
        ('hits','Simulate incoming melee / ranged hits'),
        ('clear','Clear test animals and restore player'),
    ]
    while True:
        route=nav.current
        if route.route_id=='arena':
            choice=_stack_menu(term,nav,root,subtitle=status or 'Local test entities have no ecology cohort and do not affect wildlife populations.')
            status=''
            if choice is None:return UI_BACK
            if choice=='__BACK__':continue
            if choice=='clear':
                sim.execute(ArenaClearCommand(pid,True));status=sim.log[-1].message if sim.log else '';continue
            nav.push(RouteState('arena:'+choice,choice.replace('_',' ').title()))
            continue
        if route.route_id=='arena:presets':
            pick=_stack_menu(term,nav,[
                ('close','Close-combat ring — threats from four orientations'),
                ('ranged','Ranged lane — multiple ranges + flank threat'),
                ('injury','Injury lab — fracture, bleeding, treatment & shields'),
                ('shield','Shield gauntlet — all shield types + opposite threats'),
                ('tactics','Tactics field — charges, wolf flanks & herd panic'),
            ])
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            sim.execute(ArenaPresetCommand(pid,pick));status=sim.log[-1].message if sim.log else '';nav.back();continue
        if route.route_id=='arena:items':
            rows=[]
            for item in ordered_items(reg.items.values()):
                if item.weapon_damage>0 or 'shield' in item.tags or 'ammo' in item.tags:
                    amount=20 if 'ammo' in item.tags else 1
                    role='shield' if 'shield' in item.tags else item.weapon_class or item.damage_type
                    rows.append((item.id,f'{item.name} — {role} — spawn x{amount}'))
            pick=_stack_menu(term,nav,rows)
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            item=reg.items[pick];amount=20 if 'ammo' in item.tags else 1
            sim.execute(ArenaSpawnItemCommand(pid,pick,amount));status=sim.log[-1].message if sim.log else '';nav.back();continue
        if route.route_id=='arena:animals':
            rows=[(sp.id,f'{sp.name} — HP {sp.max_hp} | aggression {sp.aggression} | speed {sp.speed}') for sp in sorted(reg.species.values(),key=lambda q:q.name)]
            pick=_stack_menu(term,nav,rows)
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            nav.push(RouteState('arena:animal_position','SPAWN ORIENTATION',payload={'species_id':pick}));continue
        if route.route_id=='arena:animal_position':
            orientations=[
                ('1,0','East adjacent'),('-1,0','West adjacent'),('0,-1','North adjacent'),('0,1','South adjacent'),
                ('2,0','East 2 — close reach drill'),('-2,0','West 2 — close reach drill'),
                ('4,0','East 4 — short ranged'),('0,-4','North 4 — short ranged'),
                ('7,0','East 7 — medium ranged'),('0,7','South 7 — medium ranged'),
                ('9,0','East 9 — long ranged'),('-6,-3','Northwest flank — 9 total range'),
            ]
            pick=_stack_menu(term,nav,orientations)
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            dx,dy=(int(v) for v in pick.split(','))
            sim.execute(ArenaSpawnCreatureCommand(pid,route.payload['species_id'],dx,dy));status=sim.log[-1].message if sim.log else ''
            nav.back();nav.back();continue
        if route.route_id=='arena:stats':
            rows=[]
            for key,val in sorted(sim.state.player_attributes.items()):rows.append(('attribute|'+key,f'Attribute — {key.title()} = {val}'))
            for key,val in sorted(sim.state.player_skills.items()):rows.append(('skill|'+key,f'Skill — {key.replace("_"," ").title()} = {val}'))
            pick=_stack_menu(term,nav,rows)
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            kind,key=pick.split('|',1);nav.push(RouteState('arena:stat_value','SET TEST VALUE',payload={'kind':kind,'key':key}));continue
        if route.route_id=='arena:stat_value':
            lo=1 if route.payload['kind']=='attribute' else 0
            values=sorted(set([lo,2,5,8,10,12,15,20]))
            pick=_stack_menu(term,nav,[(str(v),f'{route.payload["key"].replace("_"," ").title()} → {v}') for v in values if v>=lo])
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            sim.execute(ArenaSetStatCommand(pid,route.payload['kind'],route.payload['key'],int(pick)));status=sim.log[-1].message if sim.log else ''
            nav.back();nav.back();continue
        if route.route_id=='arena:injuries':
            pick=_stack_menu(term,nav,[
                ('heal','Heal / reset all combat injuries'),('light_cut','Light torso cut'),
                ('bleeding_torso','Heavy bleeding torso wound'),('arm_fracture','Left-arm fracture'),
                ('leg_fracture','Left-leg fracture'),('exhausted','Severe stamina exhaustion'),
            ])
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            sim.execute(ArenaInjuryCommand(pid,pick));status=sim.log[-1].message if sim.log else '';nav.back();continue
        if route.route_id=='arena:hits':
            tests=[
                ('melee|blunt|12|front|torso|','Front melee blunt — no active defense'),
                ('melee|blunt|12|front|torso|dodge','Front melee blunt — DODGE test'),
                ('melee|pierce|12|front|torso|parry','Front melee pierce — PARRY test'),
                ('melee|blunt|18|front|torso|guard','Front heavy impact — SHIELD GUARD test'),
                ('melee|blunt|18|front|torso|brace','Front heavy impact — SHIELD BRACE test'),
                ('melee|cut|10|side|left_arm|guard','Side melee cut — guard angle test'),
                ('melee|blunt|16|rear|head|guard','Rear heavy melee — guard failure-angle test'),
                ('ranged|pierce|12|front|torso|dodge','Front arrow — DODGE test'),
                ('ranged|pierce|12|front|torso|guard','Front arrow — SHIELD GUARD test'),
                ('ranged|pierce|12|side|torso|guard','Side arrow — shield angle test'),
                ('ranged|pierce|16|rear|torso|guard','Rear projectile — shield rear coverage test'),
            ]
            pick=_stack_menu(term,nav,tests,subtitle='Defense mode is injected only for this arena strike; front/side/rear follow current facing.')
            if pick=='__BACK__':continue
            if pick is None:return UI_BACK
            kind,dtype,damage,bearing,part,defense=pick.split('|')
            fx=int(sim.state.player_facing_dx);fy=int(sim.state.player_facing_dy)
            if fx==0 and fy==0:fx,fy=0,1
            if bearing=='front':dx,dy=fx,fy
            elif bearing=='rear':dx,dy=-fx,-fy
            else:dx,dy=-fy,fx
            sim.execute(ArenaIncomingHitCommand(pid,kind,dtype,int(damage),dx,dy,part,defense));status=sim.log[-1].message if sim.log else '';nav.back();continue


def _hunting_stance_menu(ctx:GameContext,term:Terminal)->str:
    sim=ctx.sim;current=str(getattr(sim.state,'player_hunting_stance','normal'))
    weather=sim.environment.weather.at(sim.clock.minute,sim.player_pos.x,sim.player_pos.y)
    wx=int(weather.get('wind_dx',0));wy=int(weather.get('wind_dy',0))
    wind='calm'
    if wx or wy:
        horiz='east' if wx>0 else 'west' if wx<0 else ''
        vert='south' if wy>0 else 'north' if wy<0 else ''
        wind='-'.join(x for x in (vert,horiz) if x)
    pick=_select(term,'SNEAK',[
        ('normal',f'Normal{" [CURRENT]" if current=="normal" else ""} — fastest; no concealment stance'),
        ('stalk',f'Sneak{" [CURRENT]" if current=="stalk" else ""} — move quietly, pick locks and steal within reach'),
        ('aggressive',f'Aggressive Stance{" [CURRENT]" if current=="aggressive" else ""} — lockpicking and door bashing'),
    ],subtitle=f'Wind: {wind}. Scent still carries downwind; stance cannot hide scent.')
    if not pick:return UI_BACK
    sim.execute(SetHuntingStanceCommand(ctx.player_id,pick))
    return sim.log[-1].message if sim.log else ''

def _caravan_action(ctx,term,uid,nav):
    from worldseed.sim.commands import AskCaravanCommand
    from worldseed.ui.caravan_exchange import exchange
    from worldseed.ui.terminal import pause_realtime_callback
    receipt=''
    with pause_realtime_callback(term):
        ctx.sim.execute(AskCaravanCommand(ctx.player_id,uid,"hail"))
        while True:
            command=exchange(ctx,term,uid,nav,receipt=receipt)
            if command is None:return receipt or UI_BACK
            if isinstance(command,str):return command
            ctx.sim.execute(command)
            receipt=ctx.sim.log[-1].message if ctx.sim.log else ''
            if ctx.sim.combat_active():
                return _encounter_action(ctx,term,ctx.sim.state.tactical_foe) if getattr(term,'_live_panels',None) else receipt
            if not callable(getattr(term,'present_feature_menu',None)):return receipt


def _caravan_click(ctx,term,target,display_uid):
    """Left-clicks address a specific train. A walk still needs confirmation."""
    from worldseed.systems.caravan_trade import caravan_at
    train=caravan_at(ctx.sim,target)
    if not train or 'caravan:'+train.uid.removeprefix('caravan:')!=display_uid:
        return 'The caravan has moved on.'
    if not train.near:
        return _world_context_menu(ctx,term,target)
    nav=NavigationStack(RouteState('world','World'))
    return _caravan_action(ctx,term,train.uid,nav)


def _personal_choices():
    return [('self:'+key,label.split('] ',1)[-1]) for key,label in ACTION_ROOT if key=='interact']


def _personal_action(ctx,term,choice):
    group=choice.partition(':')[2]
    if group=='wait':
        ctx.sim.execute(WaitCommand(ctx.player_id,10))
        return ctx.sim.log[-1].message if ctx.sim.log else ''
    return _action_palette(ctx,term,group=group)


def _action_palette(ctx:GameContext,term:Terminal,*,group=None)->str:
    """Primary gameplay action hub with retained navigation state.

    ESC from a feature returns to its action category, then to the action root,
    then to gameplay.  Successful world-changing actions close the palette.
    """
    nav=NavigationStack(RouteState(f'action-group:{group}',group.title(),payload={'group':group})
                        if group else RouteState('actions','Actions'))
    submenus={
        'interact':ACTION_INTERACT,'survival':ACTION_SURVIVAL,'work':ACTION_WORK,
        'combat':ACTION_COMBAT,'world':ACTION_WORLD,
    }
    while True:
        route=nav.current
        if route.route_id=='actions':
            choice=_stack_menu(term,nav,ACTION_ROOT,subtitle='Esc returns to gameplay.',
                               presentation='field_actions',presentation_data={'sim':ctx.sim})
            if choice is None:return ''
            if choice=='__BACK__':continue
            if choice=='wait':
                ctx.sim.execute(WaitCommand(ctx.player_id,10));return ctx.sim.log[-1].message if ctx.sim.log else ''
            nav.push(RouteState(f'action-group:{choice}',choice.title(),payload={'group':choice}))
            continue
        if route.route_id.startswith('action-group:'):
            group=route.payload['group'];options=submenus[group]
            fire_actions = {}
            if group=='survival':
                from worldseed.ui.fire_controls import nearby
                fire_actions = nearby(ctx.sim)
                options = list(options)+[(key,row[0]) for key,row in fire_actions.items()]
            if group in ('survival','work') and hasattr(ctx.sim,'water_access'):
                access=ctx.sim.water_access()
                water_labels={'drink':'Drink · '+access.drink_note, 'collect_water':'Collect water · '+access.collection_note}
                options=[(key,water_labels.get(key,label)) for key,label in options]
            if group=='interact' and getattr(ctx.sim,'homestead',None) is not None:
                from worldseed.systems.homestead_blueprints import doorway,door_uid
                p=ctx.sim.player_pos
                cabin_entries=[('enter_cabin:'+site['uid'],'Enter your log cabin')
                               for site in ctx.sim.state.homesteads.values()
                               if int(site['stage'])==4 and (p.x,p.y,p.z)==doorway(site)[1]
                               and ctx.sim.property_security.door_by_id(door_uid(site)) is not None]
                options=cabin_entries+list(options)
            if group=='interact' and getattr(getattr(ctx.sim,'state',None),'caravans',None):
                from worldseed.systems.caravan_trade import visible_caravans
                options=[('caravan:'+v.uid,'Speak to caravan leader '+v.leader)
                         for v in visible_caravans(ctx.sim) if v.near]+list(options)
            if group == 'interact' and getattr(ctx.sim, 'settlement_physicalization', None):
                from worldseed.systems.workplace_hiring import nearby_sites
                options=list(options)+[('job_board:'+site.uid, 'Job board · '+site.function.replace('_',' ').title())
                                       for site in nearby_sites(ctx.sim).values()]
                if getattr(ctx.sim.state, 'player_employment', {}).get('site'):
                    options.append(('player_job', 'My permanent job'))
            if group == "interact" and getattr(getattr(ctx.sim,"state",None),"merchant_ships",None):
                from worldseed.ui.ship_deck import actions
                options = actions(ctx.sim) + list(options)
            action=_stack_menu(term,nav,options)
            if action is None:return ''
            if action=='__BACK__':continue
            if action in fire_actions:
                ctx.sim.execute(fire_actions[action][1])
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action.startswith("vessel:"):
                from worldseed.ui.ship_deck import visit
                result = visit(ctx, term, nav, action.split(":",1)[1])
                if result:return result
                continue
            if action=='player_job':
                from worldseed.ui.workplace_board import position
                result=position(ctx,term,nav,ctx.sim.state.player_employment['site'])
                if result:return result
                continue
            if action.startswith('job_board:'):
                from worldseed.ui.workplace_board import browse
                result=browse(ctx,term,nav,action.split(':',1)[1])
                if result:return result
                continue
            if action.startswith('caravan:'):
                result=_caravan_action(ctx,term,action.split(':',1)[1],nav)
                if result==UI_BACK:continue
                return result
            if action.startswith('enter_cabin:'):
                from worldseed.systems.homestead_blueprints import door_uid
                site=ctx.sim.homestead.completed(action.split(':',1)[1])
                if site is None:continue
                ctx.sim.execute(EnterInteriorCommand(ctx.player_id,door_uid(site)))
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='l':_look_mode(ctx,term);continue
            if action=='farm':
                result=_farm_menu(ctx,term)
                if result==UI_BACK:continue
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='down':ctx.sim.execute(VerticalMoveCommand(ctx.player_id,-1));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='up':ctx.sim.execute(VerticalMoveCommand(ctx.player_id,1));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='g':
                result=_gather_action(ctx,term);
                if result==UI_BACK:continue
                return result
            if action=='shaft':
                ctx.sim.execute(ExcavateShaftCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='cargo':
                from worldseed.ui.cargo_menu import open_cargo
                message = open_cargo(ctx,term,nav)
                if message:
                    return message
                continue
            if action=='mine_pump':
                from worldseed.ui.pump_controls import choose_pump
                command = choose_pump(ctx, term, nav)
                if command is None:
                    continue
                ctx.sim.execute(command)
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action in ('survey_mine','bail_shaft'):
                command=SurveyMineCommand if action=='survey_mine' else BailShaftCommand
                ctx.sim.execute(command(ctx.player_id))
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='drink':ctx.sim.execute(DrinkCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='collect_water':ctx.sim.execute(CollectWaterCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='harbor':
                from worldseed.ui.harbor_trade import open_harbor
                result = open_harbor(ctx, term, UI_BACK)
                if result == UI_BACK:
                    continue
                return result
            if action=='fish':
                result=_fishing_action(ctx,term)
                if result==UI_BACK:continue
                return result
            if action=='rest':
                result=_rest_menu(ctx,term);
                if result==UI_BACK:continue
                return result
            if action=='cook':
                result=_cooking_menu(ctx,term);
                if result==UI_BACK:continue
                return result
            if action=='process':
                result=_process_carcass_menu(ctx,term);
                if result==UI_BACK:continue
                return result
            if action=='preserve':
                result=_preservation_menu(ctx,term);
                if result==UI_BACK:continue
                return result
            if action=='hunt':
                result=_hunt_action(ctx,term);
                if result==UI_BACK:continue
                return result
            if action=='dodge':
                ctx.sim.execute(DodgeCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='parry':
                ctx.sim.execute(ParryCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='guard':
                ctx.sim.execute(GuardCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='brace':
                ctx.sim.execute(BraceCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            if action=='bash':
                result=_shield_bash_action(ctx,term)
                if result==UI_BACK:continue
                return result
            if action=='disengage':
                result=_disengage_action(ctx,term)
                if result==UI_BACK:continue
                return result
            if action=='arena':
                result=_combat_arena_menu(ctx,term)
                if result==UI_BACK:continue
                return result
            if action == "quests":
                from worldseed.ui.quest_board import choose_quest, submit
                command = choose_quest(ctx, term, nav)
                if command:
                    submit(ctx, term, command)
                    return ctx.sim.log[-1].message if ctx.sim.log else ""
                continue
            if action=='talk':
                result=_talk_action(ctx,term)
                if result==UI_BACK:continue
                return result
            if action=='stealth':
                result=_hunting_stance_menu(ctx,term)
                if result==UI_BACK:continue
                return result
            if action=='p':ctx.sim.execute(PickupCommand(ctx.player_id));return ctx.sim.log[-1].message if ctx.sim.log else ''
            result=_handle_menu(ctx,term,action)
            if result==UI_BACK:
                continue
            return result
        if not nav.back():return ''

def _farm_menu(ctx: GameContext, term: Terminal, *, initial='farm') -> str:
    from worldseed.ui.farming import farm_rows, plot_report, plot_summary, seed_rows
    sim = ctx.sim
    titles = {'farm': 'FARMING', 'plant': 'PLANT A SEED', 'care': 'CROP CARE'}
    nav = NavigationStack(RouteState(initial, titles[initial]))
    while True:
        route = nav.current.route_id
        planting = route == 'plant'
        rows = seed_rows(sim) if planting else farm_rows(sim, care=route == 'care')
        subtitle = (f'{sim.clock.season.title()} · Sow one seed on tilled soil. Growth time varies.'
                    if planting else plot_summary(sim))
        action = _stack_menu(term, nav, rows, subtitle=subtitle)
        if action is None:
            return UI_BACK
        if action == '__BACK__':
            continue
        if planting:
            sim.execute(PlantCommand(ctx.player_id, action))
        elif action == 'plant':
            nav.push(RouteState('plant', titles['plant']))
            continue
        elif action == 'inspect':
            nav.push(RouteState('plot', 'INSPECT PLOT'))
            _stack_view(term, nav, plot_report(sim))
            continue
        else:
            command = {'till': TillCommand, 'harvest': HarvestCommand,
                       'dig_channel': DigChannelCommand, 'backfill': FillChannelCommand,
                       'weed': WeedCommand, 'trap': TrapVerminCommand,
                       'water': IrrigateCommand, 'fertilize': FertilizeCommand}[action]
            sim.execute(command(ctx.player_id))
        return sim.log[-1].message if sim.log else ''

def _stack_menu(term: Terminal, nav: NavigationStack, rows, *, subtitle: str = '', presentation: str = '', presentation_data: dict | None = None) -> str | None:
    """Render the current route as a retained menu.

    ESC pops exactly one route. At the navigation root it returns None so the
    owning feature can dismiss back to gameplay.
    """
    current = nav.current
    parent = ' > '.join(r.title for r in nav._stack[:-1]) if nav.depth > 1 else ''
    choice = select_menu(term, current.title, rows, subtitle=subtitle,
                         breadcrumb=parent, state=current, presentation=presentation,
                         presentation_data=presentation_data)
    if choice is None:
        if nav.back():
            return '__BACK__'
        return None
    return choice


def _stack_view(term: Terminal, nav: NavigationStack, text: str, *, presentation: str = '', presentation_data: dict | None = None) -> None:
    """Show a detail route and always restore its exact parent on ESC/Enter."""
    current = nav.current
    parent = ' > '.join(r.title for r in nav._stack[:-1]) if nav.depth > 1 else ''
    view_text(term, text, title=current.title, breadcrumb=parent, state=current, presentation=presentation, presentation_data=presentation_data)
    nav.pop()


def _settlement_rows(sim: Simulation) -> list[tuple[str, str]]:
    p = sim.player_pos
    visited = sim.visited_settlement_ids()
    return [(town.uid, (f'{town.name} | pop {town.population} | stress {town.food_stress} | r({town.region_x},{town.region_y})'
                        if town.uid in visited else f'{town.name} | Known by report'))
            for town in sorted(sim.known_settlements(), key=lambda s:(abs(s.x-p.x)+abs(s.y-p.y),s.name))]

def _known_history(sim: Simulation):
    known=sim.known_event_ids()
    return [e for e in sim.state.history if e.uid in known]

def _known_graves(sim: Simulation):
    discovered=set(sim.state.discovered_tiles);known_people=sim.known_npc_ids()
    return [g for g in sim.state.graves.values() if g.person_uid in known_people or pos_key(g.x,g.y,g.z) in discovered]

def _known_outbreaks(sim: Simulation):
    known=sim.visited_settlement_ids();return [(oid,d) for oid,d in sim.state.diseases.items() if d.settlement_id in known]

def _ledger_rows(sim: Simulation, category: str) -> list[tuple[str, str]]:
    if category == 'people':
        rows=[]
        for n in sorted(sim.known_npcs(),key=lambda n:(not n.alive,n.name,n.uid)):
            town=sim.state.settlements.get(n.settlement_id);town_name=town.name if town and town.uid in sim.known_settlement_ids() else 'unknown settlement'
            rows.append((n.uid,f'{n.name} | age {n.age} | {work_title(n)} | {"alive" if n.alive else "dead"} | {town_name}'))
        return rows
    if category == 'factions':
        return [(f.uid,f'{f.name} | power {f.power} | treasury {f.treasury}c | wars {sum(x in sim.known_faction_ids() for x in f.at_war)}') for f in sorted(sim.known_factions(),key=lambda f:f.name)]
    if category == 'routes':
        rows=[]
        for r in sorted(_known_routes(sim),key=lambda r:(r.danger,-r.traffic,r.uid)):
            a=sim.state.settlements.get(r.origin);b=sim.state.settlements.get(r.destination)
            rows.append((r.uid,f'{a.name if a else "?"} -> {b.name if b else "?"} | danger {r.danger} | traffic {r.traffic}'))
        return rows
    if category == 'artifacts':
        return [(a.uid,f'{a.name} | q{a.quality} cond {a.condition}% | owner {a.owner if a.owner=="player" else "known owner"}') for a in sorted(_known_artifacts(sim),key=lambda a:(a.name,a.uid))]
    if category == 'books':
        return [(b.uid,f'{reading.label(sim.state,b)} | {b.author}') for b in sorted(_known_books(sim),key=lambda b:(b.title,b.uid))]
    if category == 'sites':
        known=sim.known_site_ids();return [(d.uid,f'{d.name} | chunk {d.chunk_x},{d.chunk_y},z{d.z} | {"CLEARED" if d.cleared else "active"}') for d in sorted((x for x in sim.state.dungeon_sites.values() if x.uid in known),key=lambda d:(d.z,d.name))]
    if category == 'events':
        return [(e.uid,f'Y{e.minute//(1440*120)+1} [{e.event_type}] s{e.salience} {e.summary}') for e in sorted(_known_history(sim),key=lambda e:(e.minute,e.uid),reverse=True)]
    if category == 'graves':
        return [(g.uid,f'{g.grave_type}: {g.person_name} | ({g.x},{g.y},z{g.z})') for g in sorted(_known_graves(sim),key=lambda g:(g.person_name,g.uid))]
    if category == 'outbreaks':
        rows=[]
        for oid,d in sorted(_known_outbreaks(sim),key=lambda kv:(-kv[1].infected,kv[0])):
            town=sim.state.settlements.get(d.settlement_id);ddef=sim.registry.diseases.get(d.disease_id)
            rows.append((oid,f'{ddef.name if ddef else d.name or d.disease_id} | {town.name if town else "known settlement"} | active {d.infected} | deaths {d.deaths} | {d.policy}'))
        return rows
    return []

def _ledger_counts(sim: Simulation) -> dict[str,int]:
    return {
        'people':len(sim.known_npc_ids()), 'factions':len(sim.known_faction_ids()),
        'routes':len(_ledger_rows(sim,'routes')), 'artifacts':len(_known_artifacts(sim)),
        'books':len(_known_books(sim)), 'sites':len(sim.known_site_ids()),
        'events':len(_known_history(sim)), 'graves':len(_known_graves(sim)),
        'outbreaks':len(_known_outbreaks(sim)),
    }

def _ledger_detail(sim: Simulation, category: str, uid: str, width: int) -> str:
    funcs = {
        'people': npc_detail_screen, 'factions': faction_detail_screen,
        'routes': route_detail_screen, 'artifacts': artifact_detail_screen,
        'books': book_detail_screen, 'sites': dungeon_detail_screen,
        'events': event_detail_screen, 'graves': grave_detail_screen,
        'outbreaks': disease_detail_screen,
    }
    return funcs[category](sim, uid, width)


def _world_ledger(ctx: GameContext, term: Terminal, nav: NavigationStack | None = None) -> None:
    """Stack-driven ledger. ESC from a detail returns to its list; another ESC
    returns to the ledger categories; another returns to the caller/gameplay.
    """
    sim = ctx.sim
    own_stack = nav is None
    if nav is None:
        nav = NavigationStack(RouteState('ledger', 'World Ledger'))
    elif nav.current.route_id != 'ledger':
        nav.push(RouteState('ledger', 'World Ledger'))
    counts=_ledger_counts(sim)
    categories = [
        ('people',f'Discovered people ({counts["people"]}) — identity, family, relationships, memories'),
        ('factions',f'Known factions ({counts["factions"]}) — rulers, wars, claims, relations'),
        ('routes',f'Known trade routes ({counts["routes"]}) — waypoints, danger, cargo economics'),
        ('artifacts',f'Known artifacts ({counts["artifacts"]}) — components, condition, provenance'),
        ('books',f'Known books ({counts["books"]}) — authors, facts, language, ownership'),
        ('sites',f'Discovered historical sites ({counts["sites"]}) — locks, occupants, timeline'),
        ('events',f'Known historical events ({counts["events"]}) — subjects, causes, salience'),
        ('graves',f'Discovered graves / tombs ({counts["graves"]}) — linked historical people'),
        ('outbreaks',f'Known outbreaks ({counts["outbreaks"]}) — pathogens, cases, policies'),
    ]
    while True:
        route = nav.current
        if route.route_id == 'ledger':
            choice = _stack_menu(term, nav, categories)
            if choice is None:
                return
            if choice == '__BACK__':
                if not own_stack and nav.current.route_id != 'ledger':
                    return
                continue
            nav.push(RouteState(f'ledger-list:{choice}', choice.replace('_',' ').title(), payload={'category':choice}))
            continue
        if route.route_id.startswith('ledger-list:'):
            category = route.payload['category']
            choice = _stack_menu(term, nav, _ledger_rows(sim, category))
            if choice is None:
                return
            if choice == '__BACK__':
                continue
            nav.push(RouteState(f'ledger-detail:{category}:{choice}', 'Record Detail', payload={'category':category,'uid':choice}))
            _stack_view(term, nav, _ledger_detail(sim, category, choice, screen_width(term.size()[0],118)))
            continue
        # Defensive recovery: a foreign route should not trap the user.
        if not nav.back():
            return


def _console_view_text(ctx: GameContext, route_id: str, width: int) -> str:
    sim=ctx.sim; reg=ctx.registry
    inv=ctx.entities.get(ctx.player_id,Inventory)
    if route_id=='alerts': return alerts_screen(sim,width)
    if route_id=='character_sheet': return equipment_screen(sim,reg,inv,width)
    if route_id=='health': return health_screen(sim,width)
    if route_id=='inventory': return inventory_screen(reg,inv,width,sim)
    if route_id=='inspect': return look_screen(sim,width)
    if route_id=='room': return box('ROOM ANALYSIS',[f'{k}: {v}' for k,v in sim.building.room_at(sim.player_pos).items()],width)
    if route_id=='journal': return journal_screen(sim,width)
    if route_id=='region': return world_screen(sim,width)
    if route_id=='ecology': return ecology_screen(sim,width)
    if route_id=='economy': return economy_screen(sim,width)
    if route_id=='people': return society_screen(sim,width)
    if route_id=='factions': return faction_screen(sim,width)
    if route_id=='knowledge': return knowledge_screen(sim,width)
    if route_id=='magic': return magic_screen(sim,width)
    if route_id=='history': return history_screen(sim,width)
    if route_id=='simulation': return simulation_screen(sim,width)
    if route_id=='help': return help_screen(width)
    raise KeyError(route_id)


def _world_console(ctx: GameContext, term: Terminal) -> None:
    """Retained hierarchical World Console.

    This replaces nested blocking menu calls with an explicit screen stack.
    ESC always pops one route and restores the exact parent selection/scroll.
    """
    sim=ctx.sim
    nav=NavigationStack(RouteState('console','World Console'))
    groups={'local':CONSOLE_LOCAL+[('skills','Skills'),('attributes','Attributes')],
            'society':CONSOLE_SOCIETY}
    while True:
        route=nav.current
        if route.route_id=='console':
            choice=_stack_menu(term,nav,WORLD_CONSOLE_ROOT,
                               presentation='field_world',presentation_data={'sim':sim},
                               subtitle='Esc returns to the game. Enter opens one category.')
            if choice is None:return
            if choice=='__BACK__':continue
            nav.push(RouteState(f'group:{choice}',choice.title(),payload={'group':choice}))
            continue
        if route.route_id.startswith('group:'):
            group=route.payload['group'];choice=_stack_menu(term,nav,groups.get(group,[]))
            if choice is None:return
            if choice=='__BACK__':continue
            if choice=='look':
                _look_mode(ctx,term)
            elif choice=='skills':
                from worldseed.ui import skill_journal
                skill_journal.show(term,sim,nav)
            elif choice=='attributes':
                from worldseed.ui import attribute_sheet
                attribute_sheet.show(term,sim,nav)
            else:
                nav.push(RouteState(choice,choice.replace('_',' ').title()))
                _stack_view(term,nav,_console_view_text(ctx,choice,screen_width(term.size()[0],118)))


def _journal_menu(ctx,term):
    nav=NavigationStack(RouteState('play','Field tools'))
    if callable(getattr(term,'_floating_feature_shell',None)):
        from worldseed.ui.lore_journal import open_journal
        open_journal(term,ctx.sim,nav,ctx=ctx)
    else:
        nav.push(RouteState('journal','Journal'))
        while True:
            choice=_stack_menu(term,nav,CONSOLE_WORLD[:1]+CONSOLE_KNOWLEDGE+CONSOLE_RECORDS)
            if choice in (None,'__BACK__'):break
            if choice=='ledger':
                _world_ledger(ctx,term,nav)
            else:
                nav.push(RouteState(choice,choice.title()))
                _stack_view(term,nav,_console_view_text(ctx,choice,screen_width(term.size()[0],118)))
    return UI_BACK


def _settings(ctx:GameContext,term:Terminal,nav:NavigationStack|None=None)->None:
    """Direct settings shortcut uses the same stack behavior as World Console."""
    sim=ctx.sim
    nav=nav or NavigationStack(RouteState('settings','Settings'))
    while True:
        rows=[
            ('color',f'ANSI color: {"ON" if sim.state.ui_color else "OFF"}'),
            ('unicode',f'Unicode glyphs: {"ON" if sim.state.ui_unicode else "OFF"}'),
            ('offline',f'Offline progression: {sim.state.offline_policy.upper()} (OFF / SAFE / FULL)'),
            ('density',f'UI density: {sim.state.ui_density.upper()}'),
            ('backup','Create manual rotating save backup now'),
            ('mods',f'Loaded data mods: {len(getattr(sim,"loaded_mods",[]))}'),
        ]
        if getattr(term, 'display_options', None):
            from worldseed.ui.startup_options import option_rows
            from worldseed.ui.widgets import MenuRow
            rows[:0] = [MenuRow(r.key, f'{r.label} · {value}', r.hint) for r,value in option_rows(term)]
        choice=_stack_menu(term,nav,rows,presentation='field_settings')
        if choice in (None,'__BACK__'):return
        if choice in getattr(term, 'display_options', {}):
            from worldseed.ui.startup_options import change_option
            error=change_option(term,choice,1)
            # A retained HUD drawn before the switch has stale dimensions.
            # Bypass the ordinary refresh callback, which can also autosave.
            live = getattr(term, '_live_panels', None)
            if live and choice in ('mode', 'resolution', 'gui_scale', 'hotbar', 'hotbar_visible'):
                live.refresh(draw=lambda: _present_game_frame(term,ctx,None))
            if error:_view_text(term,error)
        elif choice=='color':sim.state.ui_color=not sim.state.ui_color
        elif choice=='unicode':sim.state.ui_unicode=not sim.state.ui_unicode
        elif choice=='offline':
            order=['off','safe','full'];idx=order.index(sim.state.offline_policy) if sim.state.offline_policy in order else 0;sim.state.offline_policy=order[(idx+1)%len(order)]
        elif choice=='density':sim.state.ui_density='compact' if sim.state.ui_density=='dense' else 'dense'
        elif choice=='backup':
            target=ctx.db.backup(3);nav.push(RouteState('backup','Backup Created'));_stack_view(term,nav,box('BACKUP CREATED',[str(target)],screen_width(term.size()[0],110)))
        elif choice=='mods':
            rows2=getattr(sim,'loaded_mods',[]) or ['No external data mods are active.'];nav.push(RouteState('mods','Data Mods'));_stack_view(term,nav,box('DATA MODS',rows2+[f'hash={getattr(sim,"mod_hash","none")}'],screen_width(term.size()[0],110)))

def _container_reach_error(sim,container):
    if getattr(container,'interior_space_id',''):
        if not sim.interiors.container_in_reach(container.uid):
            return 'Move closer to this container; walls block interaction.'
    elif abs(container.x-sim.player_pos.x)+abs(container.y-sim.player_pos.y)>1 or container.z!=sim.player_pos.z:
        return 'Move next to the storage before opening it.'
    if sim.property_storage.blocks_actor(container,'player'):
        return 'This container is locked. Its contents are concealed.'
    return ''


def _storage_menu_terminal(ctx:GameContext,term:Terminal,container_uid:str|None=None)->str:
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id;inv=ctx.entities.get(pid,Inventory)
    c=next((row for row in sim.state.containers.values() if row.uid==container_uid),None) if container_uid else sim.building.nearby_container(sim.player_pos)
    if not c and container_uid:
        _view_text(term,box('STORAGE',['That container is no longer available.'],screen_width(term.size()[0],88)));return UI_BACK
    if not c:
        _view_text(term,box('STORAGE',['No accessible container is adjacent to you.'],screen_width(term.size()[0],88)));return UI_BACK
    error=_container_reach_error(sim,c)
    if error:return error
    private=c.kind=='property' and c.owner!='player' and c.access!='public'
    nav=NavigationStack(RouteState('storage','Nearby Storage'))
    while True:
        route=nav.current
        if route.route_id=='storage':
            mass,volume=sim.building.container_load(c)
            choice=_stack_menu(term,nav,[
                ('store',f'Store item — {mass/1000:.1f}/{c.capacity_mass_g/1000:.1f} kg'),
                ('take',f'{"Steal" if private else "Take"} item — {volume/1000:.1f}/{c.capacity_volume_ml/1000:.1f} L'+(' — requires Sneak mode' if private and sim.state.player_hunting_stance!='stalk' else '')),
                ('inspect',f'Inspect contents — {sum(c.items.values())} items'),
            ])
            if choice is None:return UI_BACK
            if choice=='__BACK__':continue
            if choice=='inspect':
                slots=_inventory_ui_data(reg,Inventory(dict(c.items)),sim,False,book_owner='container:'+c.uid)['items']
                rows=[f"{m['name']} x{m['count']}" for _,m in sorted(slots.items())]
                nav.push(RouteState('storage-inspect','Container Contents'))
                _stack_view(term,nav,box('CONTAINER CONTENTS',rows or ['Empty.'],screen_width(term.size()[0],96)))
                continue
            if choice=='take' and private and sim.state.player_hunting_stance!='stalk':
                return 'Select Sneak mode before stealing from private storage.'
            nav.push(RouteState(f'storage-{choice}',choice.title(),payload={'mode':choice}))
            continue
        if route.route_id in ('storage-store','storage-take'):
            mode=route.payload['mode']
            source=inv.items if mode=='store' else c.items
            title='STORE WHICH ITEM?' if mode=='store' else 'TAKE WHICH ITEM?'
            owner='player' if mode=='store' else 'container:'+c.uid
            slots=_inventory_ui_data(reg,Inventory(dict(source)),sim,False,book_owner=owner)['items']
            rows=[(key,f"{m['name']} x{m['count']}") for key,m in sorted(slots.items())]
            key=_stack_menu(term,nav,rows,subtitle='Esc returns to the storage menu.')
            if key is None:return UI_BACK
            if key=='__BACK__':continue
            iid=slots[key].get('iid',key)
            copy_id=slots[key].get('book_uid','')
            sim.execute(StoreCommand(pid,iid,1,c.uid,copy_id) if mode=='store' else
                        (StealContainerCommand(pid,c.uid,iid,1,copy_id) if private else TakeFromContainerCommand(pid,iid,1,c.uid,copy_id)))
            return sim.log[-1].message if sim.log else ''
        if not nav.back():return UI_BACK


def _storage_menu(ctx:GameContext,term:Terminal,container_uid:str|None=None)->str:
    """One-screen graphical transfer view with terminal fallback."""
    if not (getattr(term,'mouse_ui',False) and callable(getattr(term,'present_feature_menu',None))):
        return _storage_menu_terminal(ctx,term,container_uid)
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id;inv=ctx.entities.get(pid,Inventory)
    container=next((c for c in sim.state.containers.values() if c.uid==container_uid),None) if container_uid else sim.building.nearby_container(sim.player_pos)
    if not container and container_uid:
        _view_text(term,box('STORAGE',['That container is no longer available.'],screen_width(term.size()[0],88)));return UI_BACK
    if not container:
        _view_text(term,box('STORAGE',['No accessible container is adjacent to you.'],screen_width(term.size()[0],88)));return UI_BACK
    error=_container_reach_error(sim,container)
    if error:return error
    chest=getattr(getattr(term,'_local_sound',None),'chest',None)
    if chest:chest(True)
    try:
        return _transfer_contents(ctx,term,container)
    finally:
        if chest:chest(False)


def _transfer_contents(ctx,term,container):
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    private=container.kind=='property' and container.owner!='player' and container.access!='public'
    uid=container.uid
    nav=NavigationStack(RouteState('container-inventory','CONTAINER STORAGE'))
    action_amount=1;last_selected=None;status='';container_query='';order='Catalog'
    while True:
        container=next((row for row in sim.state.containers.values() if row.uid==uid),None)
        if not container:return status or UI_BACK
        error=_container_reach_error(sim,container)
        if error:return error
        inv=ctx.entities.get(pid,Inventory)
        pack_data=_inventory_ui_data(reg,inv,sim)
        container_data=_inventory_ui_data(reg,Inventory(dict(container.items)),sim,False,book_owner="container:"+uid)
        entries={};rows=[]
        pack_rows=[];container_rows=[]
        for iid,meta in visible_stacks(reg,pack_data['items'],query=container_query,order=order):
            if meta.get('project'):continue
            key=f'pack|{iid}';entries[key]={**meta,'side':'pack','iid':meta.get('iid',iid)};pack_rows.append((key,f"{meta['name']} x{meta['count']}"))
        for iid,meta in visible_stacks(reg,container_data['items'],query=container_query,order=order):
            key=f'container|{iid}';entries[key]={**meta,'side':'container','iid':meta.get('iid',iid)};container_rows.append((key,f"{meta['name']} x{meta['count']}"))
        for i in range(max(len(pack_rows),len(container_rows))):
            if i<len(pack_rows):rows.append(pack_rows[i])
            if i<len(container_rows):rows.append(container_rows[i])
        if not rows:rows=[('__empty__','No matching items' if container_query else 'Both inventories are empty')]
        route=nav.current;route.selected=max(0,min(route.selected,len(rows)-1))
        selected_key=rows[route.selected][0]
        if selected_key!=last_selected:action_amount=1;last_selected=selected_key
        meta=entries.get(selected_key,{})
        count=int(meta.get('count',0));action_amount=max(1,min(action_amount,max(1,count)))
        mass,volume=sim.building.container_load(container)
        data={
            'entries':entries,'selected_key':selected_key,'action_amount':action_amount,
            'pack':pack_data,'container_items':container_data,'sort':order,'query':container_query,
            'stance':sim.state.player_hunting_stance, 'private':private,
            'container':{
                'uid':container.uid,'name':container.name or 'Container','kind':container.kind,'profile':getattr(container,'profile_id','') or getattr(container,'source_id',''),
                'condition':container.condition,'movable':container.movable,
                'mass_kg':mass/1000.0,'volume_l':volume/1000.0,
                'capacity_mass_kg':container.capacity_mass_g/1000.0,
                'capacity_volume_l':container.capacity_volume_ml/1000.0,
                'item_count':sum(container.items.values()),'stack_count':container_data['stack_count'],
            },
        }
        subtitle=status or ('Private storage. Taking items is theft. Sneak is required and witnesses can still report you.' if private else 'Click either side • right-click for actions • Shift-click transfers the full stack. Natural containers can also be moved or broken apart.')
        status=''
        choice=_stack_menu(term,nav,rows,subtitle=subtitle,presentation='container_inventory',presentation_data=data)
        if choice is None:return UI_BACK
        if choice=='__BACK__':continue
        if choice.startswith('UI_STANCE:'):
            stance=choice.split(':',1)[1]
            if stance in ('normal','stalk','aggressive'):
                sim.execute(SetHuntingStanceCommand(pid,'normal' if sim.state.player_hunting_stance == stance else stance))
                status=sim.log[-1].message if sim.log else 'Movement stance updated.'
                # Replace the cached world frame even when the clock is paused.
                live = getattr(term, '_live_panels', None)
                if live:
                    live.refresh()
            continue
        moved=_live_panel_world_move(ctx,term,choice)
        if moved is not None:
            if _container_reach_error(sim,container):
                return moved or 'You move away from the container.'
            status=moved;continue
        if not choice.startswith('UI_ACTION:'):
            last_selected=choice;action_amount=1;continue
        if choice=='UI_ACTION:sort':
            order=next_sort(order)
            route.selected=route.scroll=0
            continue
        if choice=='UI_ACTION:container_search':
            value=prompt_text(term,'STORAGE // SEARCH','Filter both inventories (blank clears):',default=container_query,max_len=48)
            if value is not None:
                container_query=value;route.selected=0;route.scroll=0;last_selected=None
            continue
        if (private and hasattr(term,"_panel_item_sprite") and (choice=='UI_ACTION:take_many'
                or choice in ('UI_ACTION:transfer','UI_ACTION:quick_transfer') and rows
                and 0<=route.selected<len(rows) and entries[rows[route.selected][0]]['side']!='pack')):
            from worldseed.ui.rummage import play
            status=play(ctx,term,container.items,container=container)
            last_selected=None
            action_amount=1
            if sim.state.watch.get(container.settlement_id,{}).get("speaker"):
                return status
            continue
        if choice in ('UI_ACTION:store_many','UI_ACTION:take_many'):
            if choice.endswith('take_many') and private and sim.state.player_hunting_stance!='stalk':
                status='Select Sneak mode before stealing from private storage.'
                continue
            # Bulk actions follow the same filter and order as the visible pane.
            source=pack_rows if choice=='UI_ACTION:store_many' else container_rows
            transferred=0
            for key,_ in source:
                if transferred>=12:break
                iid=entries[key]['iid']
                qty=entries[key]['count']
                before=inv.count(iid) if choice=='UI_ACTION:store_many' else container.items.get(iid,0)
                copy_id=entries[key].get('book_uid','')
                command=(StoreCommand(pid,iid,qty,uid,copy_id) if choice=='UI_ACTION:store_many'
                         else StealContainerCommand(pid,uid,iid,qty,copy_id) if private
                         else TakeFromContainerCommand(pid,iid,qty,uid,copy_id))
                sim.execute(command)
                after=inv.count(iid) if choice=='UI_ACTION:store_many' else container.items.get(iid,0)
                if before>after:transferred+=1
            status=(f'Transferred {transferred} stacks.' if transferred
                    else 'Nothing transferable; check capacity, locks and access.')
            route.selected=0;route.scroll=0;last_selected=None
            continue
        if rows and 0<=route.selected<len(rows):
            selected_key=rows[route.selected][0];meta=entries.get(selected_key,{})
            count=int(meta.get('count',0))
            if selected_key!=last_selected:action_amount=1;last_selected=selected_key
        action=choice.split(':',1)[1]
        if action=='qty_down':action_amount=max(1,action_amount-1);continue
        if action=='qty_up':action_amount=min(max(1,count),action_amount+1);continue
        if action=='qty_all':action_amount=max(1,count);continue
        if action=='split':
            action_amount=max(1,(count+1)//2);status=f'Half-stack selected: {action_amount} of {count}.';continue
        if action in ('transfer','quick_transfer') and meta:
            iid=meta['iid'];amount=count if action=='quick_transfer' else min(action_amount,count)
            copy_id=meta.get('book_uid','')
            if meta['side']=='pack':sim.execute(StoreCommand(pid,iid,amount,uid,copy_id))
            else:sim.execute(StealContainerCommand(pid,uid,iid,amount,copy_id) if private else TakeFromContainerCommand(pid,iid,amount,uid,copy_id))
            status=sim.log[-1].message if sim.log else '';last_selected=None;action_amount=1;continue
        if action.startswith('move:'):
            try:_,dx,dy=action.split(':');dx=int(dx);dy=int(dy)
            except Exception:continue
            sim.execute(MoveContainerCommand(pid,uid,dx,dy))
            status=sim.log[-1].message if sim.log else '';continue
        if action=='destroy':
            sim.execute(DestroyContainerCommand(pid,uid))
            return sim.log[-1].message if sim.log else ''
        continue



def _npc_need_status(value:int)->str:
    value=max(0,min(100,int(value)))
    if value>=80:return 'urgent'
    if value>=60:return 'high'
    if value>=30:return 'moderate'
    return 'low'


def _npc_profile_data(sim:Simulation,npc,active_tab:str)->dict:
    town=sim.state.settlements.get(npc.settlement_id)
    known=sim.known_npc_ids()
    rel_player=npc.relationships.get('player',{})
    familiarity=int(rel_player.get('familiarity',0))
    introduced=npc.uid in known and npc.uid in sim.state.introduced_npcs
    home=sim.settlement_physicalization.structure_by_id(npc.home_id) if introduced and npc.home_id else None
    work=sim.settlement_physicalization.structure_by_id(npc.workplace_id) if introduced and npc.workplace_id else None
    name=npc.name if npc.uid in known else 'Stranger'
    occupation=work_title(npc).title() if npc.uid in known else 'Unknown'
    activity=current_activity(sim,npc)
    summary={
        'name':name,'age':npc.age if npc.uid in known else None,'occupation':occupation,
        'settlement':town.name if town and town.uid in sim.known_settlement_ids() else 'Unknown',
        'activity':activity.label,
        'home':home.function.replace('_',' ').title() if home else '',
        'workplace':work.function.replace('_',' ').title() if work else '',
        'traits':[str(v).title() for v in npc.traits] if familiarity>=16 else [],
        'familiarity':familiarity,
    }
    tabs={}
    worn=[]
    for slot,iid in sorted(getattr(npc,'equipment',{}).items()):
        if int(npc.inventory.get(iid,0))<=0:continue
        item=sim.registry.items.get(iid)
        if item is not None:
            worn.append(item.name)
    visible_injuries=[]
    if npc.hp<85:visible_injuries.append('Visible wounds or impaired movement')
    if npc.infections and npc.hp<70:visible_injuries.append('Visible signs of illness')
    tabs['appearance']=[('Wearing',', '.join(worn) if worn else 'No identifiable equipment'),
                        ('Visible injuries',', '.join(visible_injuries) if visible_injuries else 'None apparent')]
    if npc.uid not in known or npc.uid not in sim.state.introduced_npcs:
        summary={'name':'Stranger','age':None,'occupation':'Unknown','settlement':'Unknown',
                 'activity':'Unknown','home':'','workplace':'','traits':[],'familiarity':0}
        tabs['overview']=[('Identity','Not introduced'),('Information','Introduce yourself to learn about this person')]
        return {'summary':summary,'tabs':tabs,'active_tab':active_tab,'portrait':_npc_portrait(sim,npc)}
    from worldseed.systems.talents import lookup
    from worldseed.systems.industry import career_line
    summary['level']=npc.level
    summary['schedule']=schedule_label(npc,getattr(sim,'seed',b''),sim.state.clock_minute)
    talents=[node.title for key in npc.talents if (node:=lookup(key))]
    overview=[
        ('Level',str(summary['level'])),
        ('Age',str(npc.age) if npc.uid in known else 'Unknown'),
        ('Occupation',occupation),
        ('Career',career_line(npc)),
        ('Talents',', '.join(talents)),
        ('Settlement',summary['settlement']),
        ('Current activity',summary['activity']),
        *activity.rows,
        ('Scheduled now',summary['schedule']),
        ('Position',f'{npc.x}, {npc.y}, z{npc.z}'),
    ]
    if summary['home']:overview.append(('Home',summary['home']))
    if summary['workplace']:overview.append(('Workplace',summary['workplace']))
    if familiarity>=16 and npc.traits:overview.append(('Traits',', '.join(x.title() for x in npc.traits)))
    if familiarity>=24 and npc.wants:overview.append(('Wants',', '.join(str(x) for x in npc.wants[:3])))
    if familiarity>=32 and npc.backstory:
        for key in ('birthplace','upbringing','formative_event','ambition'):
            if npc.backstory.get(key):
                overview.append((key.replace('_',' ').title(),str(npc.backstory[key]).capitalize()))
    overview.append(('Personal timeline','Needs and urgent situations can interrupt these plans'))
    overview.extend(timeline_rows(npc,getattr(sim,'seed',b'')))
    tabs['overview']=overview
    registry=getattr(sim,'registry',None)
    if registry is not None:
        from worldseed.ui.household import budget_rows
        tabs['belongings']=possessions_rows(npc,registry)+budget_rows(sim,npc)

    from worldseed.ui.family_tree import family_rows
    tabs['family']=family_rows(sim.state,npc,known,full=active_tab=='family')

    relations=[]
    for uid,rel in npc.relationships.items():
        if uid!='player' and uid not in known:continue
        if uid=='player':
            label=sim.state.player_name or 'You'
        else:
            other=sim.state.npcs.get(uid);label=other.name if other else 'Unknown'
        affection=int(rel.get('affection',0));trust=int(rel.get('trust',0))
        score=(affection+trust)//2
        tone='close' if score>=55 else 'friendly' if score>=20 else 'neutral' if score>=-20 else 'strained' if score>=-55 else 'hostile'
        notes=[tone]
        if int(rel.get('respect',0))>=45:notes.append('respect')
        if int(rel.get('fear',0))>=45:notes.append('fear')
        role=npc.kinship.get(uid,'').replace('_',' ').title()
        relations.append((label,(', '.join(notes)+(f' · {role}' if role else '')).capitalize()))
    relations.sort(key=lambda row:row[0])
    trust=int(rel_player.get('trust',0));affection=int(rel_player.get('affection',0))
    respect=int(rel_player.get('respect',0));community=DialogueSystem.settlement_standing(sim.state,npc.settlement_id)
    player_skill=getattr(sim,'player_skill',None)
    persuasion=int(player_skill('persuasion')) if callable(player_skill) else 0
    readiness=max(0,min(100,trust+familiarity//2+community//4+persuasion*2))
    social_rows=[
        ('Trust',f'{trust:+d}',(trust+100)//2),
        ('Affection',f'{affection:+d}',(affection+100)//2),
        ('Respect',f'{respect:+d}',(respect+100)//2),
        ('Familiarity',f'{familiarity}/100',familiarity),
        ('Community standing',f'{community:+d}',(community+100)//2),
        ('Information readiness',f'{readiness}/100',readiness),
    ]
    tabs['relations']=social_rows+relations

    needs=[
        ('Hunger',npc.hunger),('Thirst',npc.thirst),('Fatigue',npc.rest),
        ('Health',npc.needs.get('health',max(0,100-npc.hp))),
        ('Social',npc.needs.get('social',0)),('Safety',npc.needs.get('safety',0)),
        ('Faith',npc.needs.get('faith',0)),('Learning',npc.needs.get('learning',0)),
        ('Purpose',npc.needs.get('purpose',0)),
    ]
    tabs['needs']=[(label,_npc_need_status(value),max(0,min(100,int(value)))) for label,value in needs]

    history=[]
    if familiarity>=24:
        for memory in sorted(npc.memories,key=lambda row:int(row.get('minute',0)),reverse=True)[:8]:
            kind=str(memory.get('type','event')).replace('_',' ').title()
            subject=str(memory.get('subject',''))
            subject_label=''
            if subject=='player':subject_label=sim.state.player_name or 'You'
            elif subject in known and subject in sim.state.npcs:subject_label=sim.state.npcs[subject].name
            elif subject in sim.known_settlement_ids() and subject in sim.state.settlements:subject_label=sim.state.settlements[subject].name
            history.append((kind,subject_label or 'Known event'))
    if not history:
        history=[('History','No personal history has been learned yet')]
    tabs['history']=history

    return {'summary':summary,'tabs':tabs,'active_tab':active_tab,'portrait':_npc_portrait(sim,npc)}


def _npc_profile_menu(ctx:GameContext,term:Terminal,npc_uid:str)->str:
    sim=ctx.sim;npc=sim.state.npcs.get(npc_uid)
    if npc is None or not npc.alive:return UI_BACK
    introduced=npc.uid in sim.known_npc_ids() and npc.uid in sim.state.introduced_npcs
    tabs=(('overview','Overview'),('appearance','Worn / Injuries'),('belongings','Cash / Gear / Pack'),('family','Family'),('relations','Relations'),('needs','Needs'),('history','Learned History')) if introduced else (('appearance','Worn / Injuries'),('overview','Unknown person'))
    active='overview' if introduced else 'appearance'
    nav=NavigationStack(RouteState('npc-profile',npc.name if introduced else 'Stranger'))
    while True:
        initial=next((i for i,row in enumerate(tabs) if row[0]==active),0)
        data=_npc_profile_data(sim,npc,active)
        summary=data['summary']
        subtitle=f"{summary['occupation']} · {summary['settlement']} · {summary['activity']}"
        nav.current.selected=initial
        choice=_stack_menu(
            term,nav,list(tabs),subtitle=subtitle,
            presentation='npc_profile',presentation_data=data,
        )
        if not choice:return UI_BACK
        active=choice
        if not getattr(term,'mouse_ui',False):
            page=_npc_profile_data(sim,npc,active)['tabs'].get(active,())
            lines=[]
            for row in page:
                if active=='needs':
                    lines.append(f'{row[0]}: {row[1]}')
                else:
                    lines.append(f'{row[0]}: {row[1]}')
            heading='Family tree' if active=='family' else active.title()
            nav.push(RouteState('npc-profile-'+active,f'{summary["name"]} · {heading}'))
            _stack_view(term,nav,'\n'.join(lines) or 'No known information.')


def _building_context_menu(ctx:GameContext,term:Terminal,building_uid:str,part:str)->str:
    """A roof pixel identifies a static object, never its hidden ground cell."""
    sim=ctx.sim
    if sim.interiors.player_presence() is not None or sim.player_pos.z!=0:return UI_BACK
    site=getattr(getattr(sim,'homestead',None),'completed',lambda uid:None)(building_uid)
    if site:
        from worldseed.systems.homestead_access import structure_projection
        planned=structure_projection(site)
    else:
        planned=sim.settlement_physicalization.structure_by_id(building_uid)
    from worldseed.systems.building_shells import enclosed_shell
    clicked = None
    if part.startswith("door@"):
        try:
            x,y = map(int, part[5:].split(","))
        except ValueError:
            return UI_BACK
        shell = (sim.homestead.completed_shells.get((x,y,0)) if site else
                 sim.settlement_physicalization.shell_at(WorldPos(x,y,0)))
        if not shell or shell.uid != building_uid or (x,y) not in shell.entrances:
            return UI_BACK
        clicked, part = (x,y), "door"
    if not enclosed_shell(planned) or part not in ('body','door'):return UI_BACK
    known=getattr(sim,'visible_tiles_set',None)
    if known is None:known=sim.discovered_tiles_set
    observed=[(x,y) for x,y in planned.footprint if pos_key(x,y,0) in known]
    if not observed:return UI_BACK
    if part=='door':
        target=clicked or planned.entrance
        if target is None or pos_key(*target,0) not in known:return UI_BACK
    else:
        p=sim.player_pos
        target=min(observed,key=lambda cell:(abs(cell[0]-p.x)+abs(cell[1]-p.y),cell))
    return _world_context_menu(ctx,term,WorldPos(*target,0),building_part=part)


def _world_context_menu(ctx:GameContext,term:Terminal,target:WorldPos,*,building_part:str='',
                        preview=False,selected_layer=None):
    """Context actions for a right-clicked world tile; only mutations enforce reach."""
    from worldseed.systems import aftermath
    from worldseed.ui.auto_pickup import MAX_TARGET_DISTANCE, execute_visible_pickup, walk_to_visible_target
    if getattr(term,'pg',None) is not None and callable(getattr(term,'present_game',None)):
        from functools import partial
        from worldseed.presentation.approach_walk import ApproachWalk
        animate = ApproachWalk(term,ctx.sim,lambda: _present_game_frame(
            term,ctx,None,'Walking · Esc to stop'))
        walk_to_visible_target = partial(walk_to_visible_target,animate=animate)
        execute_visible_pickup = partial(execute_visible_pickup,animate=animate)
    from worldseed.ui.world_actions import actors_at, harvest_action, pickup_rows
    from worldseed.systems.water_access import visible_source_at, WaterAccess
    sim=ctx.sim;p=sim.player_pos
    if sim.interiors.player_presence() is not None:return UI_BACK
    if target.z!=p.z:return UI_BACK
    visible=getattr(sim,'visible_tiles_set',None)
    key=pos_key(target.x,target.y,target.z)
    check_sight=visible is not None and (bool(visible) or getattr(term,'mouse_ui',False))
    if check_sight and key not in visible:return UI_BACK
    distance=abs(target.x-p.x)+abs(target.y-p.y)
    rows=[]
    shell=sim.settlement_physicalization.shell_at(target)
    fuel_action=None
    if not shell and not building_part and distance<=1 and key in getattr(sim.state,'structures',{}):
        from worldseed.ui.fire_controls import nearby
        fuel_action=nearby(sim).get('fuel:'+key)
        if fuel_action:
            rows.append(('tend_fire',fuel_action[0]))
    container=None if shell or building_part else sim.building.container_at(target)
    # The ground tile also admits actions. A small crate on it needs a real
    # painted hit for a mouse menu. Keyboard and nearby-storage access remain.
    hits=getattr(term,'_context_container_hits',None)
    if (hits is not None and container and container.source_id=='core:wood_storage_box'
            and container.uid not in hits):
        container=None
    board_at=getattr(sim.settlement_physicalization,'board_at',None)
    board=board_at(target) if board_at and not building_part else None
    bounty=next((sid for sid,point in getattr(sim.settlement_physicalization,"bounty_points",{}).items()
                 if point==target),None)
    if bounty:
        rows.append(("warrants","Read bounty board" if distance<=2 else "Walk to the bounty board"))
    train=None
    if not shell and not building_part and getattr(sim.state,'caravans',None):
        from worldseed.systems.caravan_trade import caravan_at
        train=caravan_at(sim,target)
        if train:
            label=('Speak to '+train.leader+' · Caravan leader' if train.near else
                   'Walk over to speak to '+train.leader if distance<=MAX_TARGET_DISTANCE
                   else 'Inspect '+train.leader+'’s caravan')
            rows.append(('trade_caravan',label))
    if board:
        rows.append(('town_board','Read town notices' if distance<=2 else 'Walk to the quest board'))
    pile=None if shell or building_part else sim.state.ground_piles.get(key)
    creature,npc=(None,None) if shell or building_part else actors_at(sim,target)
    if creature:creature=visible_animals(sim,target).get(target)
    if npc and not in_sight(sim,npc):npc=None
    physical=sim.settlement_physicalization.cell_at(target)
    planned=sim.settlement_physicalization.structure_by_id(physical.structure_id) if physical and physical.structure_id else None
    crossing=None if building_part else sim.settlement_physicalization.crossing_at(target)
    border_post=None if building_part else sim.settlement_physicalization.border_post_at(target)
    door=None if building_part=='body' else sim.property_security.door_at(target)
    homestead=sim.homestead.at(target)
    if homestead is None and hasattr(sim.homestead,'project_at'):
        order=sim.homestead.project_at((target.x,target.y,target.z))
        if order and order.get('annex'):homestead=order
    signs=[] if building_part else sim.hunting.signs_at(target)
    home=None if building_part else sim.hunting.home_at(target)
    monument=None if building_part else next((m for m in sim.state.claim_monuments.values() if not m.placement_pending and (m.x,m.y,0)==(target.x,target.y,target.z)),None)
    from worldseed.systems import remains
    from worldseed.ui import combat_result
    bodies=[] if shell or building_part else list(remains.at(sim,target))
    if creature and aftermath.fallen(sim,creature):
        bodies.insert(0,creature)
    if npc and aftermath.fallen(sim,npc):
        bodies.insert(0,npc)
    body_actions=combat_result.context(sim,bodies)
    if creature and not aftermath.fallen(sim,creature):
        sp=sim.registry.species.get(creature.species_id)
        label=sp.name if sp and creature.species_id in sim.known_species_ids() else 'animal'
        rows.append(('observe_animal',f'Observe {label} — {creature.behavior.replace("_"," ")}'))
        if getattr(term,'_live_panels',None):rows.append(('engage',f'Engage {label} · tactics'))
        inv=ctx.entities.get(ctx.player_id,Inventory);weapon=sim.combat.readied_weapon(inv)
        reach=weapon.reach if weapon else 1
        if 1<=distance<=reach:rows.append(('attack_animal',f'Attack {label} — reach {distance}/{reach}'))
        if weapon and weapon.range>1 and distance<=weapon.range and sim._visible_from(p,target):
            rows.append(('aim_animal',f'Aim at {label} — {weapon.name}'))
            rows.append(('shoot_animal',f'Fire at {label} — range {distance}/{weapon.range}'))
    if npc:
        known=npc.uid in sim.introduced_npc_ids()
        label=npc.name if known else 'Stranger'
        if known:rows.append(('inspect_npc',f'Inspect {label} — {work_title(npc)}'))
        else:rows.append(('observe_npc','Observe person — identity unknown'))
        if distance <= MAX_TARGET_DISTANCE:
            if aftermath.fallen(sim,npc):
                action = 'Check on' if distance<=1 else 'Walk over to'
                rows.insert(0, ('resolve_npc',f'{action} {label} · unconscious'))
            elif aftermath.yielding(sim,npc) and distance<=1:
                rows.insert(0, ('resolve_npc',f'Hear surrender offer from {label}'))
            else:
                rows.insert(0, ('talk_npc', f'Talk to {label}' if distance <= 1 else f'Walk over and talk to {label}'))
            if (getattr(term,'_live_panels',None) and npc.uid not in sim.state.player_party
                    and not aftermath.fallen(sim,npc)):
                rows.append(('confront',f'Confront {label} · talk or fight'))
    field = getattr(sim.settlement_physicalization, 'field_at', lambda pos: None)(target)
    plot = sim.state.crops.get(key) if not (shell or building_part) else None
    if (field or plot) and distance <= MAX_TARGET_DISTANCE:
        rows.append(('field_visit', ('Walk to tend' if distance else 'Tend') +
                     (' · water, weed or inspect' if plot else ' · prepare soil or sow seeds')))
        if plot and plot.mature and plot.health > 0:
            crop_name = sim.registry.crops[plot.crop_id].name
            from worldseed.systems.harvest_rights import permission
            warning = ' · theft' if permission(sim,plot)[0] == 'theft' else ''
            rows.append(('reap_plot', ('Walk & harvest ' if distance else 'Harvest ') + crop_name + warning))
        if plot and getattr(term,'pg',None) and callable(getattr(term,'present_game',None)):
            rows.extend((('weed_area','Weed all plants · drag area'),
                         ('harvest_area','Harvest all plants · drag area')))
    if monument:
        rows.append(('inspect_monument',f'Inspect {monument.monument_type.replace("_"," ").title()}'))
    private_storage=bool(container and container.kind=='property' and container.owner!='player' and container.access!='public')
    from worldseed.ui.interior_workstation import GUIDES, play_station
    fixture_id = physical.fixture_piece_id if not shell and not building_part and physical else ''
    if (not fixture_id and not shell and not building_part and physical
            and getattr(physical,'structure_piece_id','') in GUIDES):
        fixture_id = physical.structure_piece_id
    fixture_piece=sim.registry.settlement_pieces.get(fixture_id) if fixture_id else None
    fixture_station=STATION_PIECE_ALIASES.get(fixture_id)
    from worldseed.systems import yard_work
    yard = None
    if not shell and not building_part and physical:
        yard_id = getattr(physical,'structure_piece_id','') or getattr(physical,'fixture_piece_id','')
        if yard_id in yard_work.LABELS:
            yard = yard_work.exposed(sim,target)
            fixture_piece = yard
        elif yard_id=="core:coal_bin_piece":
            fixture_piece=sim.registry.settlement_pieces.get(yard_id)
    entrance=target
    landing=None
    entry_door=door
    if homestead is not None and homestead['stage']==4:
        from worldseed.systems.homestead_blueprints import doorway
        threshold,apron=doorway(homestead)
        entrance,landing=WorldPos(*threshold),WorldPos(*apron)
    elif shell is not None and shell.entrance is not None:
        if (target.x,target.y) not in getattr(shell, 'entrances', ()):
            entrance=WorldPos(*shell.entrance,0)
    # A roof click can lead to a visible door, never to a hidden room cell.
    entrance_key=pos_key(entrance.x,entrance.y,entrance.z)
    if entry_door is None and visible and entrance_key in visible:
        if shell is not None or landing is not None:
            entry_door=sim.property_security.door_at(entrance)
    entry_distance=abs(entrance.x-p.x)+abs(entrance.y-p.y)
    from worldseed.systems.workplace_hiring import posted
    if (planned and entry_distance<=MAX_TARGET_DISTANCE and posted(sim.state, planned)
            and (not check_sight or entrance_key in visible)):
        rows.append(('workplace_board','Read workplace job board' if entry_distance<=2
                     else 'Walk to workplace job board'))
    approach=entry_distance>1 or (landing is not None and p!=landing)
    if (entry_door is not None and entry_door.role=='entrance' and
            (shell is not None or landing is not None) and entry_distance<=MAX_TARGET_DISTANCE):
        locked=entry_door.locked and sim.property_security.blocks_player(entrance)
        label='Enter cabin' if landing else 'Enter building'
        if locked:label+=' · locked'
        if approach:label='Walk to locked door' if locked else 'Walk to door & enter'
        trespass=not locked and not sim.property_security.interior_entry_permitted(entry_door)
        if trespass:label+=' · trespassing'
        rows.append(('enter_interior' if door is not None else 'enter_via_door',label))
        if (approach or door is None) and planned is not None and planned.function=='residence':
            rows.append(('approach_knock','Walk to door & knock' if approach else 'Knock at the door'))
    if (target.z<0 and distance==1 and sim.state.player_hunting_stance in ('stalk','aggressive')
            and sim.dungeons.is_locked(target)):
        rows.append(('pick_barrier','Pick the ancient lock'))
    if door is not None and distance<=1:
        if planned is not None and planned.function=='residence' and door.role=='entrance':
            rows.append(('knock_property_door','Knock and wait for a resident'))
        if door.locked and not door.forced and not sim.property_security.authorized_player(door):
            lock_label=sim.property_security.lock_band(door.lock_level)
            rows.append(('inspect_property_door',f'Inspect locked door — lock {lock_label}'))
            inv=ctx.entities.get(ctx.player_id,Inventory)
            if sim.state.player_hunting_stance in ('stalk','aggressive'):
                from worldseed.ui.lockpicking import label as lock_action
                rows.append(('lockpick_property_door',lock_action(sim.state,inv,f'Pick lock · {lock_label}')))
            if sim.state.player_hunting_stance=='aggressive':
                rows.append(('force_property_door',f'Force entry — door condition {door.condition}%'))
        elif door.forced:
            rows.append(('inspect_property_door',f'Inspect forced doorway — condition {door.condition}%'))
        else:
            rows.append(('inspect_property_door',f'Inspect doorway — condition {door.condition}%'))
    if fixture_piece is not None and (distance<=1 or yard):
        rows.append(('inspect_fixture',f'Inspect {fixture_piece.name}'))
        if yard and distance<=MAX_TARGET_DISTANCE:
            rows.append(('use_yard',('Walk over · ' if distance>1 else '')+yard_work.LABELS[yard.id]))
        if fixture_id in GUIDES:
            rows.insert(0, ('use_fixture', 'Use '+fixture_piece.name.lower()))
        elif fixture_station in WORKSHOP_PROFILES:
            rows.append(('use_fixture',f'Use {WORKSHOP_PROFILES[fixture_station].title.title()}'))
    stack=getattr(sim.state,"structures",{}).get(key)
    forge = (stack and stack.structure_id=="core:forge" and distance<=1
             and not shell and not building_part and fixture_id not in GUIDES)
    if forge:
        rows.insert(0,("use_forge","Use forge"))
    if stack and stack.structure_id=="core:charcoal_stack" and distance<=1 and not shell and not building_part:
        from worldseed.systems import charcoal
        uid="stack:"+key
        action="load" if uid not in sim.state.charcoal_stacks else "shovel" if charcoal.ready(sim.state,uid,sim.clock.minute) else "check"
        rows.insert(0,("charcoal:"+action,charcoal.progress(sim.state,uid,sim.clock.minute)))
    if planned is not None:
        building_label=str(planned.function).replace('_',' ').title()
        if shell is not None and door is None:
            rows.append(('inspect_building_exterior',f'Examine {building_label} · Housing'))
        if planned.function=='market' and not planned.destroyed and distance<=2:
            rows.append(('use_market_here','Trade at market stall'))
            if sim.state.player_hunting_stance=='stalk':
                rows.append(('steal_market_here','Steal from market stock'))
    if private_storage and distance<=1:
        owner=sim.state.npcs.get(container.owner)
        owner_label=owner.name if owner and owner.uid in sim.known_npc_ids() else 'private owner'
        lock_label=('locked · '+sim.property_security.lock_band(container.lock_level)
                    if container.locked else 'unlocked')
        rows.append(('inspect_property_storage',f'Inspect {container.name} — {owner_label} / {lock_label}'))
        if container.locked and sim.state.player_hunting_stance in ('stalk','aggressive'):
            from worldseed.ui.lockpicking import label as lock_action
            inv=ctx.entities.get(ctx.player_id,Inventory)
            rows.append(('lockpick_property_storage',lock_action(sim.state,inv,f'Pick {container.name} lock')))
        if not container.locked:
            rows.insert(0,('open',f'Open {container.name} · Private'))
    if crossing is not None:
        condition=sim.route_planner.crossing_condition(crossing.route_id,crossing.uid)
        status='closed' if sim.route_planner.crossing_blocked(crossing.route_id,crossing.uid,sim.clock.minute) else 'open'
        rows.append(('inspect_crossing',f'Inspect {crossing.kind} — {condition}% / {status}'))
        if crossing.kind=='ferry' and distance<=3:
            toll=sim.route_planner.crossing_toll(crossing.route_id,crossing.x,crossing.y)
            rows.append(('use_crossing',f'Use ferry'+(f' — toll {toll}c' if toll else '')))
        if condition<100 and distance<=2:
            rows.append(('repair_crossing',f'Repair {crossing.kind} — condition {condition}%'))
    if border_post is not None:
        faction=sim.state.factions.get(border_post.controlling_faction_id)
        name=faction.name if faction else 'local authority'
        paid=int(sim.state.player_toll_passes.get(border_post.uid,0))>sim.clock.minute
        rows.append(('inspect_border_post',f'Border post — {name}'+(' / passage paid' if paid else f' / toll {border_post.toll_copper}c')))
        if distance<=1 and not paid:
            rows.append(('pay_road_toll',f'Pay road toll — {border_post.toll_copper}c'))
    if signs:
        rows.append(('inspect_sign',f'Inspect animal sign — {len(signs)} trace(s) on this tile'))
    if home and home.discovered:
        rows.append(('inspect_home',f'Inspect {home.kind} — animal shelter'))
        if distance<=1:rows.append(('search_home',f'Search {home.kind} — {sum(home.stored_items.values())} cached item(s)'))
    harvest=None if building_part or shell or homestead else harvest_action(ctx,target,distance)
    if harvest:
        rows.append(('gather',harvest.label))
        if harvest.feature and getattr(term,'pg',None):
            rows.append(('resource_area','Gather resources · drag area'))
    water=None
    source=''
    if not building_part and not shell and distance<=1 and hasattr(sim,'water_access'):
        water=sim.water_access(target=target)
        if water.source:
            if water.can_drink:
                terrain=getattr(getattr(sim.world,'prepared_tile_at',lambda _:None)(target),'terrain',None)
                source_note='Wetland · ' if water.source=='fresh' and 'wetland' in getattr(terrain,'tags',()) else ''
                rows.append(('drink_here','Drink · '+source_note+water.drink_note))
                rows.append(('collect_here','Collect · '+water.collection_note))
            else:
                rows.append(('water_info',water.drink_note))
    elif not building_part and not shell and distance<=MAX_TARGET_DISTANCE and hasattr(sim,'water_access'):
        source=visible_source_at(sim,target)
        if source in ('well','fresh'):
            rows.append(('approach_water','Walk to well' if source=='well' else 'Walk to freshwater · untreated'))
        elif source=='salty':
            water=WaterAccess(source)
            rows.append(('water_info',water.drink_note))
    if not building_part and not shell and distance<=3:
        region=sim.fishing.prepared_region_at(target)
        if region:
            inv=ctx.entities.get(ctx.player_id,Inventory)
            if sim.fishing.available_methods(inv,target,distance,region=region):
                rows.append(('fish',f'Fish · {region.depth} water · {region.structure.replace("_"," ")}'))
            elif region.depth=='shallow' and distance>1:
                if 'approach_water' not in dict(rows):
                    rows.append(('approach_water','Walk to shallows to fish by hand'))
            else:
                rows.append(('fish_gear','Deep water · rod and line needed'))
    if pile and pile.items:
        rows.extend(pickup_rows(sim,target,pile,distance))
    if distance<=MAX_TARGET_DISTANCE and container and not private_storage:
        rows.append(('open',('Open ' if distance<=1 else 'Walk & open ')+(container.name or 'container')))
    if homestead is not None and distance<=8:
        label=('House extension · deposit materials' if homestead.get('extension') or homestead.get('annex')
               else 'Inspect cabin & entrance' if homestead['stage']==4 else 'Open cabin blueprint & materials')
        rows.append(('manage_blueprint',label))
        if homestead['stage']==4 and not shell:
            rows.append(('inspect_cabin','Examine cabin · Housing'))
    from worldseed.systems.language_signs import identify
    if not board and identify(shell,physical,board) and distance<=MAX_TARGET_DISTANCE:
        label='Examine sign · local language'
        rows.append(('read_sign',label if distance<=2 else 'Walk over and examine sign'))
    if shell is None or door is not None:
        rows.append(('examine','Examine building · Housing' if shell else 'Examine tile and contents'))
    subtitle='Choose an action.' if distance<=1 else 'Walking uses visible, passable ground.'
    if harvest and harvest.materials:
        subtitle=harvest.materials
    if plot:
        subtitle=f"{sim.registry.crops[plot.crop_id].name} · {plot.growth}% grown · {plot.weeds}% weeds"
    if npc and known:
        subtitle=current_activity(sim,npc).brief
    if building_part and shell is not None:
        subtitle='Find the entrance to go inside.'
        if entry_door is not None:
            subtitle=f'Entrance at {entrance.x}, {entrance.y}.'
    # A single painted pixel can cover multiple real targets. Share this
    # exact action list, including all stack rows and their reach checks.
    signature=(getattr(npc,'uid',None),getattr(creature,'uid',None),getattr(container,'uid',None),
               getattr(train,'uid',None),getattr(door,'uid',None),board,
               getattr(getattr(harvest,'feature',None),'feature_id',None),
               tuple(sorted(pile.items.items())) if pile else (),
               (plot.crop_id,plot.planted_minute,plot.mature) if plot else None)
    if body_actions:
        if npc and aftermath.fallen(sim,npc):
            body_actions.pop(f'body:{npc.uid}:open',None)
        rows[:0]=[(key,label) for key,(label,_,_) in body_actions.items()]
        signature+=(tuple(body_actions),)
    if distance <= 3 and getattr(sim.state,"merchant_ships",None):
        from worldseed.ui.ship_deck import actions as ship_actions
        rows[:0] = ship_actions(sim,target)
    if preview:
        return rows,signature
    layers={}
    if selected_layer is None:
        from worldseed.ui.scene_targets import merge_layers
        cells=getattr(term,'_context_cells',())
        if cells:
            term._context_cells=()
            layers=merge_layers(rows,target,cells,
                                lambda point:_world_context_menu(ctx,term,point,preview=True))
    if target==p:
        rows.extend(_personal_choices())
    nav=NavigationStack(RouteState('world_context',f'WORLD ACTIONS {target.x},{target.y}'))
    first=True
    while True:
        if selected_layer is not None:
            if not first:return UI_BACK
            first=False
            choice,label,expected=selected_layer
            if signature!=expected or dict(rows).get(choice)!=label:
                return 'That target has changed. Select it again.'
        else:
            choice=_select(term,nav.current.title,rows,subtitle=subtitle,state=nav.current,
                           presentation='world_context',presentation_data={'target':(target.x,target.y,target.z)})
        if not choice or choice not in dict(rows):return UI_BACK
        if check_sight and key not in sim.visible_tiles_set:return 'That target is no longer in sight.'
        if sim.interiors.player_presence() is not None or sim.player_pos!=p:return 'Your position changed. Select the target again.'
        if choice.startswith('charcoal:'):
            return sim.execute(CharcoalCommand(ctx.player_id,target,choice.split(':')[1])).chat_reply
        if choice.startswith('self:'):
            result=_personal_action(ctx,term,choice)
            if not result or result==UI_BACK:continue
            return result
        if choice in layers:
            point,selection=layers[choice]
            if check_sight and pos_key(point.x,point.y,point.z) not in sim.visible_tiles_set:
                return 'That target is no longer in sight.'
            result=_world_context_menu(ctx,term,point,selected_layer=selection)
            if result==UI_BACK:continue
            return result
        if choice in ('weed_area','harvest_area','gather_area','resource_area'):
            from worldseed.ui.field_orders import run
            result=run(ctx,term,nav,choice.split('_',1)[0])
            if result is None:continue
            return result
        if choice.startswith("vessel:"):
            from worldseed.ui.ship_deck import visit
            result = visit(ctx,term,nav,choice.split(":",1)[1])
            if result:return result
            continue
        if choice=='read_sign':
            if distance>2:
                if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
                _,problem=walk_to_visible_target(sim,ctx.player_id,target)
                if problem:return problem
            result=sim.execute(ExamineSignCommand(ctx.player_id,target.x,target.y,target.z,''))
            if result.reading_notice:
                nav.push(RouteState('read-sign','Local inscription'))
                _stack_view(term,nav,result.reading_notice)
            return ' · '.join(result.reading_notice.splitlines()) or UI_BACK
        if choice in ('inspect_building_exterior','examine') and shell is not None:
            from worldseed.ui.housing_window import show
            show(term,sim,nav,shell.uid,site=planned)
            continue
        if choice=='inspect_cabin':
            from worldseed.ui.housing_window import show
            from worldseed.systems.homestead_access import structure_projection
            show(term,sim,nav,homestead['uid'],site=structure_projection(homestead))
            continue
        if choice in body_actions:
            _,body,action=body_actions[choice]
            if remains.resolve(sim,body.uid) is not body:
                return 'That target has changed.'
            if distance>1 and action!='open':
                if distance>MAX_TARGET_DISTANCE:return 'Move closer to the body first.'
                if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
                _,problem=walk_to_visible_target(sim,ctx.player_id,target,
                    target_moved=lambda:remains.resolve(sim,body.uid) is not body)
                if problem:return problem
            outcome=_body_action(ctx,term,body,action,nav)
            if outcome==UI_BACK and distance<=1:continue
            return outcome
        if choice=='resolve_npc' and npc and distance<=1:
            result=(_body_action(ctx,term,npc,'open',nav) if aftermath.fallen(sim,npc)
                    else _aftermath_action(ctx,term,npc,nav))
            if result==UI_BACK:
                continue
            return result
        if choice=='trade_caravan' and train:
            current=caravan_at(sim,target)
            if current is None or current.uid!=train.uid:return 'The caravan has moved on.'
            if not current.near:
                if distance>MAX_TARGET_DISTANCE:
                    return f'{current.leader} leads this caravan. Move closer to speak.'
                if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
                _,problem=walk_to_visible_target(sim,ctx.player_id,target)
                if problem:return problem
            result=_caravan_action(ctx,term,current.uid,nav)
            if result!=UI_BACK or not current.near:return result
            continue
        if choice=='tend_fire' and fuel_action:
            sim.execute(fuel_action[1])
            return sim.log[-1].message if sim.log else ''
        if choice=="warrants" and bounty:
            from worldseed.ui.warrants import browse
            if distance>2:
                if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
                _,problem=walk_to_visible_target(sim,ctx.player_id,target)
                if problem:return problem
            with _conversation_clock_hold(term):
                return browse(ctx,term,nav,bounty)
        if choice=='workplace_board' and planned:
            from worldseed.ui.workplace_board import browse
            if entry_distance>2:
                if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
                _,problem=walk_to_visible_target(sim,ctx.player_id,entrance)
                if problem:return problem
            with _conversation_clock_hold(term):
                result=browse(ctx,term,nav,planned.uid)
            if result or entry_distance>2:return result or UI_BACK
            continue
        if choice=='town_board' and board:
            from worldseed.systems.commission_offers import board_location
            from worldseed.ui.quest_board import choose_quest, submit
            if distance>2:
                if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
                _,problem=walk_to_visible_target(sim,ctx.player_id,target)
                if problem:return problem
            place=board_location(sim)
            if not place or place[0].uid!=board or place[2]>2 or board_at(target)!=board or key not in sim.visible_tiles_set:
                return 'Move within two tiles of the visible board to read it.'
            command=choose_quest(ctx,term,nav)
            if command:
                submit(ctx, term, command)
                return sim.log[-1].message if sim.log else ''
            if distance>2:return UI_BACK
            continue
        if choice!='fish':break
        result=_fishing_action(ctx,term,target,nav=nav)
        if result!=UI_BACK:return result
    if choice=='manage_blueprint' and homestead is not None:
        return _homestead_blueprint_panel(ctx,term,homestead['uid'])
    if choice in ('enter_interior','enter_via_door','approach_knock'):
        if check_sight and entrance_key not in sim.visible_tiles_set:return 'The door is no longer in sight.'
        if approach:
            if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
            _,problem=walk_to_visible_target(sim,ctx.player_id,entrance,landing=landing)
            if problem:return problem
        current=sim.property_security.door_at(entrance)
        if current is None or current.uid!=entry_door.uid:return 'That entrance is no longer available.'
        if choice=='approach_knock':
            result=sim.property_security.knock_on_door(current.uid,sim.player_pos,sim.clock.minute,sim.player_skill('persuasion'))
            return str(result.get('message','No one answers.'))
        if sim.property_security.blocks_player(entrance):
            return 'The door is locked. Knock at a residence or use a matching key.'
        if locked:return 'The door has been unlocked. Select it again to enter.'
        if not trespass and not sim.property_security.interior_entry_permitted(current):
            return 'Entry permission changed. Select the door again before entering.'
        sim.execute(EnterInteriorCommand(ctx.player_id,current.uid))
        return sim.log[-1].message if sim.log else ''
    if choice=='use_yard' and yard:
        from worldseed.sim.commands import YardSupplyCommand
        if distance>1:
            _,problem=walk_to_visible_target(sim,ctx.player_id,target)
            if problem:return problem
        p = sim.player_pos
        if (sim.combat_active() or abs(p.x-target.x)+abs(p.y-target.y)!=1
                or yard_work.exposed(sim,target)!=yard):
            return 'Stand beside the yard fixture to use it.'
        if yard.id==yard_work.BLOCK:
            sim.execute(CraftCommand(ctx.player_id,yard_work.SPLIT))
        else:
            sim.execute(YardSupplyCommand(ctx.player_id,target,yard.id))
        return sim.log[-1].message if sim.log else ''
    if choice=='inspect_fixture' and fixture_piece is not None:
        lines=[
            fixture_piece.name,
            f'Type: {str(fixture_piece.category).replace("_"," ").title()}',
        ]
        if fixture_piece.id=="core:coal_bin_piece":
            from worldseed.systems import charcoal
            uid=charcoal.yard_uid(physical)
            if uid in sim.state.charcoal_stacks:
                phase=("Ready for shovelling" if charcoal.ready(sim.state,uid,sim.clock.minute)
                       else charcoal.progress(sim.state,uid,sim.clock.minute))
                lines.append(f"Coal Man · {phase}")
            elif planned and planned.function=="smithy":
                lines.append("Coal Man · No wood burning")
        if yard:
            lines.extend(yard_work.details(yard))
        elif fixture_piece.workplace_role:
            lines.append(f'Profession: {str(fixture_piece.workplace_role).replace("_"," ").title()}')
        if not yard and fixture_piece.work_bonus:
            lines.append(f'Work bonus: +{fixture_piece.work_bonus}')
        if fixture_id in GUIDES:
            lines.append(GUIDES[fixture_id])
        elif fixture_station in WORKSHOP_PROFILES:
            lines.append(WORKSHOP_PROFILES[fixture_station].purpose)
        _view_text(term,box('WORKSHOP OBJECT',lines,screen_width(term.size()[0],92)))
        return UI_BACK
    if choice=='use_forge' and forge:
        from worldseed.ui.smithing import play
        return play(ctx,term,f"core:forge:{target.x}:{target.y}:{target.z}") or UI_BACK
    if choice=='use_fixture' and fixture_id in GUIDES:
        from worldseed.systems import pottery
        return play_station(ctx,term,fixture_id,pottery.fixture_uid(physical,fixture_id)) or UI_BACK
    if choice=='use_fixture' and fixture_station in WORKSHOP_PROFILES:
        return _crafting_menu(ctx,term,'workshops',fixture_station)
    if choice=='inspect_property_storage' and container is not None:
        owner=sim.state.npcs.get(container.owner)
        owner_label=owner.name if owner and owner.uid in sim.known_npc_ids() else ('Player' if container.owner=='player' else 'Private owner')
        lock_state='locked' if container.locked else 'unlocked'
        _view_text(term,box('PROPERTY STORAGE',[
            container.name or 'Storage',
            f'Owner: {owner_label}',
            f'Access: {container.access.title()}',
            f'Lock: {lock_state} / {sim.property_security.lock_band(container.lock_level) if container.lock_level else "none"}',
            f'Contents: {sum(container.items.values())} item(s) in {len(container.items)} stack(s)',
            'Unauthorized removal is theft and requires Sneak mode. Locks and witnesses still matter.'
        ],screen_width(term.size()[0],96)))
        return UI_BACK
    if choice=='pick_barrier':
        from worldseed.ui.lockpicking import attempt
        return attempt(ctx,term,'ruin',target)
    if choice=='lockpick_property_storage' and container is not None:
        from worldseed.ui.lockpicking import attempt
        return attempt(ctx,term,'container',container.uid)
    if choice=='inspect_property_door' and door is not None:
        lock_desc=sim.property_security.lock_band(door.lock_level)
        status='forced open' if door.forced else 'locked' if door.locked else 'unlocked'
        _view_text(term,box('PROPERTY DOOR',[
            f'Access: {door.access.title()}',
            f'Status: {status.title()}',
            f'Lock: {lock_desc}',
            f'Door condition: {door.condition}%',
        ],screen_width(term.size()[0],92)))
        return UI_BACK
    if choice=='knock_property_door' and door is not None:
        result=sim.property_security.knock_on_door(
            door.uid,sim.player_pos,sim.clock.minute,sim.player_skill('persuasion')
        )
        return str(result.get('message','No one answers.'))
    if choice=='lockpick_property_door' and door is not None:
        from worldseed.ui.lockpicking import attempt
        return attempt(ctx,term,'door',door.uid)
    if choice=='force_property_door' and door is not None:
        sim.execute(ForceDoorCommand(ctx.player_id,door.uid))
        return sim.log[-1].message if sim.log else ''
    if choice=='steal_property_storage' and container:
        return _steal_property_storage_action(ctx,term,container)
    if choice=='use_market_here' and planned is not None and physical is not None:
        from worldseed.systems.market_access import stall_keeper
        from worldseed.ui.counter_trade import trade_with_person
        town=sim.state.settlements.get(physical.settlement_id)
        keeper=stall_keeper(sim,town,planned)
        if keeper:
            with _conversation_clock_hold(term):
                return trade_with_person(ctx,term,nav,keeper,'buy') or UI_BACK
        return _handle_menu(ctx,term,'o',market_uid=physical.settlement_id)
    if choice=='steal_market_here' and planned is not None and physical is not None:
        town=sim.state.settlements.get(physical.settlement_id)
        if town:return _steal_market_action(ctx,term,town,market_uid=planned.uid)
        return UI_BACK
    if choice=='inspect_crossing' and crossing is not None:
        condition=sim.route_planner.crossing_condition(crossing.route_id,crossing.uid)
        blocked=sim.route_planner.crossing_blocked(crossing.route_id,crossing.uid,sim.clock.minute)
        infra=sim.state.route_infrastructure.get(crossing.route_id)
        _view_text(term,box('ROUTE CROSSING',[
            f'Type: {crossing.kind.title()}',
            f'Condition: {condition}%',
            f'Status: {"Closed" if blocked else "Open"}',
            f'River class: {crossing.river_class}',
            f'Route hazard: {getattr(infra,"hazard_reason","") or "none"}',
            f'Patrol strength: {crossing.patrol_strength}',
            f'Toll: {crossing.toll_copper}c',
        ],screen_width(term.size()[0],92)))
        return UI_BACK
    if choice=='use_crossing' and crossing is not None:
        sim.execute(UseCrossingCommand(ctx.player_id,crossing.uid))
        return sim.log[-1].message if sim.log else ''
    if choice=='repair_crossing' and crossing is not None:
        sim.execute(RepairCrossingCommand(ctx.player_id,crossing.uid))
        return sim.log[-1].message if sim.log else ''
    if choice=='inspect_border_post' and border_post is not None:
        faction=sim.state.factions.get(border_post.controlling_faction_id)
        rival=sim.state.factions.get(border_post.rival_faction_id)
        _view_text(term,box('BORDER POST',[
            f'Controller: {faction.name if faction else border_post.controlling_faction_id or "unclaimed"}',
            f'Rival: {rival.name if rival else border_post.rival_faction_id or "none"}',
            f'Toll: {border_post.toll_copper}c',
            f'Patrol: {border_post.patrol_strength}/100',
            f'Status: {"Contested" if border_post.contested else "Controlled"}',
            f'Collected: {border_post.treasury_collected}c',
        ],screen_width(term.size()[0],92)))
        return UI_BACK
    if choice=='inspect_monument' and monument is not None:
        token=f'{monument.region_x},{monument.region_y}';intel=sim.state.learned_regions.get(token)
        faction=sim.state.factions.get(monument.controller_faction_id) if intel else None
        resources=', '.join(str(v) for v in intel.get('resources',())[:6]) if intel else 'Unknown — ask an inhabitant about the area'
        owner=(faction.name if faction else ('Unclaimed' if intel else 'Unknown — ask an inhabitant'))
        capture=('Keep a stronger friendly presence here than the defender through daily control updates until capture reaches 100%.' if monument.integrity>0 else 'Repair the ruined monument before establishing control.')
        _view_text(term,box('CLAIM MONUMENT',[
            f'Tier: {monument.monument_type.replace("_"," ").title()}',f'Claim region: {token}',
            f'Owner: {owner}',f'Regional resources: {resources}',f'Integrity: {monument.integrity}%',
            f'Garrison: {monument.garrison_strength if intel else "Unknown"}',f'Capture progress: {monument.capture_progress if intel else "Unknown"}',
            f'How to capture: {capture}',
        ],screen_width(term.size()[0],96)))
        return UI_BACK
    if choice=='pay_road_toll' and border_post is not None:
        sim.execute(PayRoadTollCommand(ctx.player_id,border_post.uid))
        return sim.log[-1].message if sim.log else ''
    if choice in ('field_visit','reap_plot') and (field or plot):
        def ready_to_reap():
            current = sim.state.crops.get(key)
            return current is plot and current and current.mature and current.health > 0

        if choice == 'reap_plot':
            if not ready_to_reap():return 'That crop is no longer ready to harvest.'
            if sim.combat_active():return 'Resolve the threat before harvesting.'
        if sim.player_pos != target:
            if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
            _, problem = walk_to_visible_target(sim, ctx.player_id, target, landing=target)
            if problem:return problem
        if sim.player_pos != target:return 'Stand on the plot to work it.'
        if choice == 'reap_plot':
            if not ready_to_reap():
                return 'That crop is no longer ready to harvest.'
            if sim.combat_active():return 'Resolve the threat before harvesting.'
            sim.execute(HarvestCommand(ctx.player_id))
            return sim.log[-1].message if sim.log else ''
        return _farm_menu(ctx,term)
    if choice in ('talk_npc','resolve_npc') and npc:
        return _approach_person(ctx,term,npc,walk_to_visible_target,nav,resolve=choice=='resolve_npc')
    if choice in ('inspect_npc','observe_npc') and npc:
        if (sim.state.npcs.get(npc.uid) is not npc or (npc.x,npc.y,npc.z)!=(target.x,target.y,target.z)
                or not in_sight(sim,npc)):
            return 'That person has moved out of view.'
    if choice=='inspect_npc' and npc:
        return _npc_profile_menu(ctx,term,npc.uid)
    if choice=='observe_npc' and npc:
        _view_text(term,box('STRANGER',['Talk to this person to learn who they are.',
                        f'Seen at {target.x}, {target.y}.'],screen_width(term.size()[0],72)))
        return UI_BACK
    if choice=='confront' and npc:return _encounter_action(ctx,term,npc.uid)
    if choice=='engage' and creature:return _encounter_action(ctx,term,creature.uid)
    if choice in ('observe_animal','attack_animal','aim_animal','shoot_animal'):
        if not target_still_visible(sim,p,target,creature):
            return 'That animal is no longer visible there.'
    if choice=='observe_animal':
        _view_text(term,look_screen(sim,screen_width(term.size()[0],118),target));return UI_BACK
    if choice=='attack_animal' and creature:
        if getattr(term,'_live_panels',None):return _encounter_action(ctx,term,creature.uid)
        return _melee_attack_action(ctx,term,target)
    if choice=='aim_animal' and creature:
        return _hunt_action(ctx,term,target)
    if choice=='shoot_animal' and creature:
        sim.execute(RangedAttackCommand(ctx.player_id,creature.uid))
        return sim.log[-1].message if sim.log else ''
    if choice=='inspect_sign':
        _view_text(term,look_screen(sim,screen_width(term.size()[0],118),target));return UI_BACK
    if choice=='inspect_home':
        _view_text(term,look_screen(sim,screen_width(term.size()[0],118),target));return UI_BACK
    if choice=='search_home' and home:
        sim.execute(SearchAnimalHomeCommand(ctx.player_id,home.uid))
        return sim.log[-1].message if sim.log else ''
    if choice=='gather':
        if harvest.blocked:return harvest.blocked
        if hasattr(term, '_pickups'):term._pickups=None
        if distance>1:
            if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
            _,problem=walk_to_visible_target(sim,ctx.player_id,target)
            if problem:return problem
        if harvest.feature and sim.resources.feature_at(target)!=harvest.feature:
            return 'That resource is no longer available.'
        return _gather_positions(ctx,[target])
    if choice=='water_info':return water.drink_note
    if choice=='fish_gear':return 'Equip a rod and carry line for deep water, or stand beside shallows to fish by hand.'
    if choice=='approach_water':
        if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
        _,problem=walk_to_visible_target(sim,ctx.player_id,target)
        if problem:return problem
        if (abs(target.x-sim.player_pos.x)+abs(target.y-sim.player_pos.y)>1
                or visible_source_at(sim,target)!=source):
            return 'Water source changed. Choose a visible source again.'
        # Walking can change the available gear, heat and safety of a water source.
        if callable(getattr(term,'present_game',None)):_present_game_frame(term,ctx,None)
        return _world_context_menu(ctx,term,target)
    if choice in ('drink_here','collect_here'):
        if choice=='collect_here' and not water.can_collect:return water.collection_note
        command=DrinkCommand if choice=='drink_here' else CollectWaterCommand
        return _survival_feedback(sim,command(ctx.player_id,target=target))
    if choice in ('pickup','pickup_walk') or choice.startswith(('pickup_same:','pickup_stack:')):
        item_id=choice.partition(':')[2]
        nearby=choice.startswith('pickup_same:')
        if (nearby or distance>1) and not _prepare_player_walk(term):
            return 'World paused. Space resumes walking.'
        if hasattr(term, '_pickups'):term._pickups=None
        return execute_visible_pickup(sim,ctx.player_id,target,item_id=item_id,nearby=nearby)
    if choice=='open' and container:
        if distance>1:
            if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
            _,problem=walk_to_visible_target(sim,ctx.player_id,target)
            if problem:return problem
        if sim.building.container_at(target) is not container:return 'That container has moved.'
        return _storage_menu(ctx,term,container.uid)
    if choice=='examine':
        _view_text(term,look_screen(sim,screen_width(term.size()[0],118),target));return UI_BACK
    return UI_BACK


def _inventory_ui_data(reg:ContentRegistry,inv:Inventory,sim:Simulation,include_artifacts:bool=True,*,book_owner='player')->dict:
    from worldseed.ui.gear_text import stack_finishes, traits_line
    from worldseed.ui import gear_compare
    from worldseed.systems.gear_appearance import piece_for
    total_mass=sum(reg.items[iid].mass_g*n for iid,n in inv.items.items() if iid in reg.items and n>0)
    total_volume=sum(reg.items[iid].volume_ml*n for iid,n in inv.items.items() if iid in reg.items and n>0)
    categories={}
    items={}
    artifacts_by_item={}
    from worldseed.systems import meal_quality, ore_quality
    if include_artifacts:
        worn=set(getattr(sim.state,'player_equipped_artifacts',{}).values())
        for artifact in sim.state.artifacts.values():
            if artifact.owner=='player' and artifact.uid not in worn:
                artifacts_by_item.setdefault(artifact.base_item,[]).append(artifact)
    for item in ordered_items(reg.items[iid] for iid,n in inv.items.items() if iid in reg.items and n>0):
        if item.ammo_item and book_owner == 'player':
            item = arrows.loaded(sim.state, item)
        iid=item.id;n=inv.count(iid)
        cat=item.category or 'misc';categories[cat]=categories.get(cat,0)+n
        durable=sorted(artifacts_by_item.get(iid,()),key=lambda a:(a.condition,a.quality),reverse=True)
        single = durable[0] if n == 1 and len(durable) == 1 and 'gear' in durable[0].components else None
        piece = piece_for(sim.state, iid, book_owner, carried=True)
        if include_artifacts and item.category=='armor' and durable:
            # Fittings take the first carried UID in trade order, unlike readied gear.
            piece = min((a for a in durable if a.condition>0),key=lambda a:a.uid,default=None)
        finishes = stack_finishes(item, durable, n, piece) if include_artifacts else {}
        if not include_artifacts and item.category in ('weapon','tool','armor'):
            piece = gear_compare.next_piece(sim,book_owner,item,n)
            if piece:
                finishes['finish'] = piece.material
                if n==1 and 'gear' in piece.components:
                    single = piece
        material=reg.materials.get(finishes.get('finish', single.material if single else item.material))
        material_name=material.name if material else ''
        detail=[]
        comparison=compare_equipped(item,reg,sim.state)
        if comparison:detail.append(comparison)
        ore_grade = None
        if iid in ore_quality.GRADED:
            detail.extend(ore_quality.details(sim.state, book_owner, iid, n))
            ore_grade = meal_quality.next_grade(sim.state, book_owner, iid)
            if ore_grade is None:
                ore_grade = 50
        elif item.crafting_source:
            detail.append(f'Crafting material: {item.crafting_source.title()} | grade {item.crafting_quality}/100')
        if material:
            detail.append(f'Material: {material.name} | hardness {material.hardness} | toughness {material.toughness}')
        if item.nutrition>0 or item.calories or item.hydration:
            detail.append(f'Per item · {item.calories} kcal | satiety {item.nutrition} | hydration {item.hydration}')
            if item.protein or item.carbs or item.fat or item.fiber:
                detail.append(f'Protein {item.protein} g | carbs {item.carbs} g | fat {item.fat} g | fiber {item.fiber} g')
            if item.food_groups:detail.append('Diet: '+', '.join(x.title() for x in item.food_groups))
        if item.tool_qualities:
            detail.append('Tool: '+', '.join(f'{k.replace("_"," ")} {v}' for k,v in sorted(item.tool_qualities.items())))
        elif item.tool_power:
            detail.append(f'Tool effectiveness {item.tool_power}')
        if item.weapon_damage:
            weapon=f'Weapon: {item.weapon_class or item.damage_type} | {item.damage_type} {item.weapon_damage} | reach {item.reach}'
            if item.range>1:weapon+=f' | range {item.range}'
            weapon+=f' | accuracy {item.accuracy:+d} | stamina {item.stamina_cost}'
            if item.ammo_item:
                ammo = item.ammo_item
                weapon+=f' | ammo {reg.items[ammo].name} ×{inv.count(ammo)}'
            if item.throwable:weapon+=' | throwable / recoverable'
            if item.two_handed:weapon+=' | two-handed'
            detail.append(weapon)
            if item.ammo_item in arrows.STACKS:
                detail.append(reg.items[item.ammo_item].description)
        if item.equip_slot:
            equip=f'Equipment: {fit_label(item)}'
            if item.armor:equip+=f' | armor {item.armor}'
            if item.insulation:equip+=f' | warmth {item.insulation}'
            detail.append(equip)
            if item.coverage:detail.append('Covers: '+', '.join(x.replace('_',' ') for x in item.coverage))
        if item.spoilage_hours:detail.append(shelf_life(item.spoilage_hours))
        if item.utility_roles:detail.append('Roles: '+', '.join(x.replace('_',' ') for x in item.utility_roles))
        if durable:
            detail.append(f'Individual durable items: {len(durable)}')
            artifact_system=getattr(sim,'artifacts',None)
            describe=getattr(artifact_system,'describe_effects',None)
            for artifact in durable:
                detail.append(f'{artifact.name or item.name}: condition {artifact.condition}% | quality {artifact.quality}/100')
                if 'gear' in artifact.components:
                    detail.append(traits_line(artifact))
                artifact_material=reg.materials.get(artifact.material)
                if artifact_material:detail.append('Made from: '+artifact_material.name)
                metadata=artifact.components.get('crafting',{})
                if not isinstance(metadata,dict):metadata={}
                if metadata.get('source'):
                    detail.append('Material source: '+str(metadata['source']).replace('_',' ').title())
                if callable(describe):
                    effects=describe(artifact)
                    benefits=[]
                    if item.weapon_damage:benefits.append(f"Damage ×{effects['damage_percent']/100:.2f}")
                    if item.armor:benefits.append(f"Armor ×{effects['armor_percent']/100:.2f}")
                    if 'tool_percent' in effects and item.category=='tool':
                        benefits.append(f"Tool power ×{effects['tool_percent']/100:.2f}")
                    benefits.extend([f"Durability ×{effects['durability_percent']/100:.2f}",f"Trade value ×{effects['value_percent']/100:.2f}"])
                    detail.append(f"Effective quality {effects['quality']}/100 | "+' | '.join(benefits))
                for slot,component in artifact.components.items():
                    if not isinstance(component,dict) or 'material' not in component:continue
                    component_material=reg.materials.get(component['material'])
                    label=component_material.name if component_material else str(component['material']).replace('core:','').title()
                    detail.append(f"{slot.replace('_',' ').title()}: {label} | grade {component.get('quality',artifact.quality)}/100 | condition {component.get('condition',artifact.condition)}%")
                for ingredient in metadata.get('ingredients',()):
                    ingredient_item=reg.items.get(ingredient.get('id'))
                    name=ingredient_item.name if ingredient_item else str(ingredient.get('name','Material'))
                    source=str(ingredient.get('source','')).replace('_',' ').title()
                    detail.append(f"Input: {name} ×{ingredient.get('qty',1)} | grade {ingredient.get('quality',50)}/100"+(' | '+source if source else ''))
        if item.flavor and item.description and item.flavor.strip('"“”') != item.description:
            detail.append(item.flavor)
        use_kind=''
        use_label='Use'
        if iid == 'core:herbal_tonic':
            if any(uid in sim.state.infections and sim.state.infections[uid].stage == 'symptomatic'
                   for uid in getattr(sim.state, 'player_infections', ())):
                use_kind, use_label = 'tonic', 'Treat illness'
        elif item.nutrition>0:use_kind='eat';use_label=f'Use · {serving_verb(item)}'
        elif iid in arrows.STACKS:
            if iid == (getattr(sim.state,'player_arrow','') or arrows.STANDARD):
                detail.insert(0,'Selected for bows and crossbows')
                use_label='Selected'
            else:
                use_kind='arrow';use_label='Select arrows'
        elif item.weapon_damage>0:use_kind='ready';use_label='Use · Ready weapon'
        elif hand_tool(item):use_kind='ready';use_label='Use · Hold tool'
        elif item.equip_slot:use_kind='equip';use_label=equip_label(item)
        elif iid=='core:book':use_kind='read';use_label='Use · Read'
        if use_kind=='ready' and n>1 and durable:
            use_label='Compare'
        items[iid]={
            'name':item.name,'count':n,'category':cat,
            'quality':ore_grade if ore_grade is not None else (durable[0].quality if durable else item.crafting_quality if item.crafting_source else None),
            'ore_label':(ore_quality.label(ore_grade) if iid in ore_quality.FEED else
                         meal_quality.label(ore_grade)) if ore_grade is not None else "",
            'condition':durable[0].condition if durable else None,
            'mass_kg':item.mass_g*n/1000.0,'unit_mass_kg':item.mass_g/1000.0,
            'volume_l':item.volume_ml*n/1000.0,'unit_volume_l':item.volume_ml/1000.0,
            'description':item.description or item.flavor or '',
            'material':material_name,'equip_slot':item.equip_slot or '',
            'fit_label':fit_label(item) if item.equip_slot else '',
            'nutrition':item.nutrition,'hydration':item.hydration,'calories':item.calories,
            'armor':item.armor,'insulation':item.insulation,'weapon_damage':item.weapon_damage,
            'damage_type':item.damage_type,'tool_power':item.tool_power,
            'tags':list(item.tags),'roles':list(item.utility_roles),
            'detail_lines':detail,
            'can_use':bool(use_kind),'use_kind':use_kind,'use_label':use_label,
        }
        if finishes:
            items[iid].update(finishes)
            items[iid].update(condition=piece.condition if piece else None, quality=piece.quality if piece else None,
                              in_hand=iid==in_hand(sim.state) and book_owner=='player')
        card = gear_compare.inspect(sim,reg,item,piece,n)
        if card:
            items[iid].update(comparison=card,rarity=card['rarity'])
        if single:
            items[iid].update(name=single.name, gear_line=traits_line(single),
                              rarity=single.components['gear']['rarity'])
        if iid==reading.BOOK:
            volume_slots.add_slots(items,sim.state,book_owner)
    from worldseed.ui.stolen_markings import annotate
    annotate(sim.state, items, book_owner)
    vessel=getattr(sim.state,"unfired_vessel",None) if book_owner=="player" else None
    if (getattr(inv,"projects",None) or vessel) and include_artifacts:
        from worldseed.ui import unfinished
        for slot,entry in unfinished.pack(reg,inv,vessel):
            items[slot]=entry
            categories["unfinished"]=categories.get("unfinished",0)+1
            total_mass+=round(entry["mass_kg"]*1000)
            total_volume+=round(entry["volume_l"]*1000)
    equipped={slot:iid for slot,iid in sim.state.player_equipment.items() if iid in reg.items}
    if in_hand(sim.state) in reg.items:equipped['weapon']=in_hand(sim.state)
    # Resolve the same indoor or outdoor destination used by StoreCommand.
    storage = sim._command_container('') if hasattr(sim, '_command_container') else sim.building.nearby_container(sim.player_pos)
    from worldseed.systems.pack_load import player_load
    load=player_load(sim.state,reg,inv) if include_artifacts else None
    body=getattr(sim.state,'carried_carcass',None) if load else None
    return {
        'load':load,
        'carcass':reg.species[body.species_id].name if body and body.species_id in reg.species else '',
        'total_mass_kg':total_mass/1000.0,'total_volume_l':total_volume/1000.0,
        'stack_count':len(items),'item_count':sum(v['count'] for v in items.values()),
        'categories':categories,'items':items,'equipped':equipped,
        'near_storage':bool(storage),
        'player_sex':getattr(sim.state,'player_sex','male'),
        'player_sprite_index':int(getattr(sim.state,'player_sprite_index',0)),
        'player_appearance':dict(getattr(sim.state,'player_appearance',{})),
        'base_layer':getattr(sim.state,'player_origin','') == night_start.ORIGIN,
        'player_name':sim.state.player_name,
    }

def _recipe_ui_data(reg:ContentRegistry,sim:Simulation,inv:Inventory,recipes,*,material_preference:str='auto',order=None,
                    selected_id=None, readiness=None, choices_by_recipe=None)->dict:
    """Project the command's material allocation and quality without changing it."""
    from worldseed.sim.work_duration import player_recipe_minutes
    from worldseed.systems.crafting import batch_recipe, MAX_BATCHES
    from worldseed.systems.skill_catalog import SKILLS
    from worldseed.ui.material_choices import compare_materials, describe_output, order_preference
    from worldseed.ui.recipe_orders import explain_station
    from worldseed.systems.pottery import POT_RECIPES
    stations=_player_station_ids(sim)
    station_notes={}
    rows={}
    skill_query=getattr(sim,'player_skill',None)
    interiors=getattr(sim,'interiors',None)
    presence=getattr(interiors,'player_presence',None)
    indoor=(presence() is not None) if callable(presence) else presence is not None
    bonus_query=getattr(getattr(sim,'building',None),'environmental_bonuses',None)
    work_bonus=0 if indoor or not callable(bonus_query) else int(bonus_query(sim.player_pos).get('work_bonus',0))
    known_items=set(getattr(sim.state,'player_discovered_items',()))|{iid for iid,n in inv.items.items() if n>0}
    unseen=set(sim.state.player_unseen_recipes)
    for r in recipes:
        skill_level=int(skill_query(r.skill)) if callable(skill_query) else 0
        skill_name=SKILLS[r.skill].title if r.skill in SKILLS else r.skill.replace('_',' ').title()
        if r.id in POT_RECIPES:
            from worldseed.ui.pottery import order_quote
            rows[r.id]=order_quote(sim,inv,r,stations,skill_name,skill_level)
            continue
        job=getattr(sim.state,"player_unfinished_crafts",{}).get(r.id)
        if job:
            from worldseed.ui import unfinished
            missing=sim.crafting.missing_requirements(r.id,inv,stations)
            rows[r.id]=unfinished.recipe(sim,inv,r,job,missing)
            rows[r.id].update(skill_level=skill_level,skill_name=skill_name,max_batches=0)
            for output in rows[r.id]['outputs']:
                describe_output(output,reg,job['preference'])
            continue
        amount=order.quantity(r.id) if order else 1
        focused=selected_id is None or r.id==selected_id
        preference=(choices_by_recipe or {}).get(r.id,'auto')
        if focused or readiness is None or amount!=1:
            # Resolve the initial selection for one unit. Enlarging a batch
            # should report a shortage, never silently buy a different tier.
            requested=material_preference if focused else preference
            preference=order_preference(sim.crafting,r,inv,requested)
        r=sim.crafting.player_order(batch_recipe(r,amount),inv)
        missing=(readiness[r.id] if readiness is not None and amount==1 else
                 sim.crafting.missing_requirements(r.id,inv,stations,preference=preference,batches=amount))
        missing=explain_station(sim,r,missing,station_notes)
        minutes=player_recipe_minutes(sim,r,skill_level,work_bonus,amount)
        # Only the focused row needs full ingredient options and graded comparisons.
        if not focused:
            outputs=[dict(id=iid,name=reg.items[iid].name,qty=n) for iid,n in r.outputs.items()]
            for output in outputs:
                describe_output(output,reg,preference)
            rows[r.id]=dict(name=r.name,ready=not missing,missing=missing,minutes=minutes,new=r.id in unseen,outputs=outputs)
            continue
        preview=sim.crafting.preview(r,inv,preference=preference,skill_level=skill_level,work_bonus=work_bonus)
        projected={output['id']:output for output in preview.get('outputs',())}
        outputs=[]
        for iid,n in r.outputs.items():
            iid=arrows.product(iid,preference)
            item=reg.items.get(iid)
            output={'id':iid,'name':item.name if item else iid,'qty':n,
                    'description':item.description if item else '',
                    'roles':list(item.utility_roles) if item else [],
                    'unit_mass_kg':item.mass_g/1000 if item else 0}
            output.update(projected.get(iid,{}))
            points = getattr(sim.state,"craft_expertise",{}).get(output["id"],0)
            if points:
                from worldseed.systems.pottery import rank
                output["expertise"] = points, rank(sim.state, output["id"])
            describe_output(output,reg,preference)
            outputs.append(output)
        inputs=sim.crafting.ingredient_rows(r,inv,preference=preference)
        if getattr(sim.state,'player_crafting_discovery_enabled',False):
            inputs=[dict(row,options=[dict(option) for option in row.get('options',()) if option['id'] in known_items])
                    if row.get('tag') else row for row in inputs]
        inputs.extend({'id':iid,'name':(reg.items[iid].name if iid in reg.items else iid)+' (catalyst)',
                       'need':n,'have':inv.count(iid),'retained':True} for iid,n in r.catalysts.items())
        consumed=preview.get('consumed')
        consumed_items=[dict(row) for row in preview.get('ingredients',())] or [
            {'id':iid,'name':reg.items[iid].name if iid in reg.items else iid,'qty':qty}
            for iid,qty in sorted((consumed or {}).items())]
        rows[r.id]={
            'name':r.name,'category':r.category or 'general','description':r.description or outputs[0]['description'],
            'minutes':minutes,'difficulty':r.difficulty,'skill':r.skill,'skill_name':skill_name,'skill_level':skill_level,
            'batches':amount,'batch_limit':1 if r.process else MAX_BATCHES,
            'tools':[(key,sim.crafting._best_quality(inv,key),need) for key,need in r.tool_qualities.items()],
            'station':reg.structures[r.station].name if r.station and r.station in reg.structures else '',
            'ready':not missing,'missing':list(missing),'outputs':outputs,'inputs':inputs,
            'new':r.id in unseen,
            'material_preference':preference,
            'material_preference_enabled':bool(r.input_tags or getattr(r,'input_units',{})),
            'material_quality_enabled':bool(preview.get('material_quality_enabled')),
            'material_quality':preview.get('material_quality'),'material_source':preview.get('source_label',''),
            'consumed':consumed,'consumed_items':consumed_items,
        }
        choices,maximum=compare_materials(sim.crafting,r,inv,preview,skill_level,work_bonus,
                                          stations=stations,batches=amount)
        rows[r.id]['max_batches']=maximum
        if r.input_tags or choices:
            rows[r.id]['material_choices']=choices
            rows[r.id]['material_preference_enabled']=bool(r.input_tags or any(not c['active'] for c in choices))
    from worldseed.systems.work_queue import units
    return {'recipes':rows,'material_preference':material_preference,'refresh_selection':selected_id is not None,
            'queue_units':units(getattr(sim.state, 'player_work_queue', ()))}


def _design_ui_data(reg:ContentRegistry,inv:Inventory,designs,sim=None)->dict:
    from worldseed.sim.work_duration import player_design_minutes
    rows={}
    for d in designs:
        slots=[]
        for slot,options in d.components.items():
            choices=[]
            for iid,meta in options.items():
                choices.append({'id':iid,'name':reg.items[iid].name if iid in reg.items else iid,'qty':int(meta['qty']),'have':inv.count(iid),'material':reg.materials[meta['material']].name if meta['material'] in reg.materials else meta['material']})
            slots.append({'name':slot,'choices':choices})
        rows[d.id]={'name':d.name,'output_id':d.output_item,'output_name':reg.items[d.output_item].name if d.output_item in reg.items else d.output_item,'minutes':player_design_minutes(sim,d.minutes),'slots':slots,'primary':d.primary_component}
    return {'designs':rows}


def _crafting_home_ui_data(reg:ContentRegistry,sim:Simulation,inv:Inventory,known,ideas)->dict:
    total=max(1,len(reg.recipes));known_n=len(known);items_n=len(set(sim.state.player_discovered_items))
    return {
        'known_recipes':known_n,'total_recipes':len(reg.recipes),'progress':known_n/total,
        'ready_experiments':len(ideas),'known_materials':items_n,
        'experiments_run':int(sim.state.player_crafting_experiments),
        'crafting_skill':sim.player_skill('crafting'),
        'knowledge_count':len(sim.state.player_knowledge),
    }


def _crafting_material_ui_data(reg:ContentRegistry,sim:Simulation)->dict:
    items={}
    for item in ordered_items(reg.items[iid] for iid in set(sim.state.player_discovered_items) if iid in reg.items):
        iid=item.id
        items[iid]={'name':item.name,'category':item.category or 'misc','material':reg.materials[item.material].name if item.material and item.material in reg.materials else '', 'description':item.description or item.flavor or ''}
    return {'items':items,'count':len(items)}


def _crafting_tree_ui_data(reg:ContentRegistry,sim:Simulation,inv:Inventory)->dict:
    from worldseed.systems.crafting import assembly_minutes
    from worldseed.config import MINUTES_PER_ACTION
    nodes=[]
    for rid,status,parents in sim.crafting.discovery_tree_rows(inv):
        r=reg.recipes[rid]
        nodes.append({
            'id':rid,'name':r.name if status=='known' else 'Undiscovered technique','category':r.category or 'general','status':status,
            'parents':[x for x in parents.split(', ') if x],
            'outputs':[iid for iid in r.outputs if iid in reg.items] if status=='known' else [],
            'minutes':max(MINUTES_PER_ACTION,assembly_minutes(r.minutes)) if status=='known' else None,
        })
    return {'nodes':nodes,'known':sum(1 for n in nodes if n['status']=='known'),'total':len(nodes)}


def _salvage_preview_ui_data(reg:ContentRegistry,sim:Simulation,inv:Inventory,item_id:str)->dict:
    """Enrich the salvage read model with only learned downstream techniques."""
    preview=sim.salvaging.preview(item_id,inv)
    if not preview:return {}
    data=dict(preview)
    known=sim.crafting.discovered_recipes(inv)
    for group in ('guaranteed','rare'):
        data[group]=[]
        for component in preview.get(group,()):
            row=dict(component);iid=row['item_id']
            uses=[r.name for r in known if sim.crafting.recipe_uses_item(r,iid) or iid in r.catalysts]
            row['uses']=uses
            from worldseed.systems.salvage_perks import has as has_salvage_perk
            if has_salvage_perk(sim.state, 'tell_tale_marks'):
                row['relevance'] = len(uses)
            item=reg.items.get(iid)
            row['description']=item.description if item else ''
            data[group].append(row)
    data['count']=inv.count(item_id)
    return data


def _salvage_preview_lines(data:dict)->list[str]:
    lines=[data.get('description',''),f"Method: {str(data.get('method','')).replace('_',' ')}",
           f"Time: {data.get('minutes',0)} minutes | Difficulty: {data.get('difficulty',0)}",
           f"Salvaging level {data.get('skill_level',0)} | XP {data.get('skill_xp',0)}/{data.get('skill_threshold',0)}",'',
           'Beginning dismantles ONE item. Escape preserves work so you can resume later.','',
           'RECOVERABLE COMPONENTS']
    for group in ('guaranteed','rare'):
        for row in data.get(group,()):
            low,high=row.get('min',1),row.get('max',1)
            quantity=str(low) if low==high else f'{low}–{high}'
            chance=f" | rare base {row.get('chance_percent',0)}%" if group=='rare' else ' | guaranteed'
            lines.append(f"{row['name']} x{quantity}{chance}")
            if row.get('description'):lines.append('  '+row['description'])
            uses=row.get('uses',())
            lines.append('  Learned uses: '+(', '.join(uses) if uses else 'Handle the component and experiment to learn techniques.'))
    if data.get('rare'):lines+=['','Careful recovery, tools and skill improve rare-component odds.']
    if data.get('tools'):
        lines+=['','TOOL QUALITIES']+[f'{str(key).replace("_"," ").title()} {value}+' for key,value in data['tools'].items()]
    if data.get('reason'):lines+=['',data['reason']]
    return lines


def _salvaging_menu(ctx:GameContext,term:Terminal)->str:
    from worldseed.ui import salvage_orders
    if getattr(term,'mouse_ui',False) and callable(getattr(term,'present_feature_menu',None)):
        from worldseed.ui.salvage_panel import run_salvage_panel
        return run_salvage_panel(ctx,term)
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    nav=NavigationStack(RouteState('salvaging','SALVAGING // CARRIED ITEMS',payload={'query':''}))
    status=''
    while True:
        inv=ctx.entities.get(pid,Inventory);route=nav.current
        if route.route_id=='salvaging':
            query=route.payload.get('query','')
            available=sim.salvaging.available_items(inv)
            entries={row['item_id']:dict(row) for row in available if not query or query.casefold() in row['name'].casefold()}
            rows=[(iid,f"{row['name']} x{row['count']}") for iid,row in entries.items()]
            if sim.salvaging.session_view():rows.insert(0,('__resume__','Finish reserved salvage'))
            else:rows.extend([('__filter__','Filter for salvage all'),('__all__','Salvage all')])
            if not rows:rows.append(('__none__','No salvageable items in your pack'))
            rows+=[('__search__',f'Search carried items'+(f' — {query}' if query else ''))]
            selected_item=route.payload.get('selected_item')
            if selected_item in {key for key,_ in rows}:
                route.selected=next(index for index,(key,_) in enumerate(rows) if key==selected_item)
            data={'mode':'catalogue','items':entries,'query':query,
                  'skill_level':sim.player_skill('salvaging'),'skill_xp':int(getattr(sim.state,'player_salvaging_xp',0)),
                  'skill_threshold':sim.salvaging.skill_threshold(sim.player_skill('salvaging')),
                  'active_session':sim.salvaging.session_view()}
            choice=_stack_menu(term,nav,rows,subtitle=status or 'Inspect an item to preview components and rare recovery odds.',
                               presentation='salvaging',presentation_data=data)
            if 0<=route.selected<len(rows):route.payload['selected_item']=rows[route.selected][0]
            status=''
            if choice is None:return UI_BACK
            if choice=='__BACK__':continue
            if choice.startswith('UI_ACTION:tab:'):
                if choice=='UI_ACTION:tab:salvaging':continue
                return choice
            moved=_live_panel_world_move(ctx,term,choice)
            if moved is not None:status=moved;continue
            if choice in {'__search__','UI_ACTION:search'}:
                nav.push(RouteState('salvaging-search','SALVAGING // SEARCH'))
                value=prompt_text(term,nav.current.title,'Item name (blank shows all):',default=query,max_len=48)
                nav.pop()
                if value is not None:
                    route.payload['query']=value;route.payload.pop('selected_item',None);route.selected=0
                continue
            if choice in ('__all__','__filter__'):
                status=salvage_orders.bulk(ctx,term,nav,edit=choice=='__filter__')
                continue
            if choice=='__resume__':
                session=sim.salvaging.session_view()
                status=salvage_orders.single(ctx,term,nav,session['item_id'],finish=True)
                continue
            if choice in entries:
                route.payload['selected_item']=choice
                nav.push(RouteState('salvaging-item',entries[choice]['name'],payload={'item_id':choice}));continue
            continue
        if route.route_id=='salvaging-item':
            data=_salvage_preview_ui_data(reg,sim,inv,route.payload['item_id'])
            if not data:nav.pop();continue
            rows=[('inspect','Inspect components & crafting uses')]
            if data.get('quick_can_start'):rows.append(('begin','Salvage one item'))
            choice=_stack_menu(term,nav,rows,subtitle=status or data.get('reason') or 'Preview is free. Begin dismantles one carried item.',
                               presentation='salvaging',presentation_data={'mode':'preview',**data})
            status=''
            if choice=='__BACK__':continue
            moved=_live_panel_world_move(ctx,term,choice)
            if moved is not None:status=moved;continue
            if choice=='inspect':
                nav.push(RouteState('salvaging-inspect','SALVAGING // COMPONENT PREVIEW'))
                _stack_view(term,nav,'\n'.join(_salvage_preview_lines(data)));continue
            if choice=='begin':
                before=sim.state.salvaging_attempts
                status=salvage_orders.single(ctx,term,nav,route.payload['item_id'])
                if sim.state.salvaging_attempts>before:
                    result=dict(sim.state.player_salvage_log[-1])
                    nav.push(RouteState('salvaging-result','SALVAGING // RECOVERED PARTS',payload={'result':result}))
                continue
            continue
        result=route.payload.get('result',{})
        outputs=[{'item_id':iid,'name':reg.items[iid].name if iid in reg.items else iid,'count':quantity,
                  'rare':iid in result.get('rare_outputs',{})} for iid,quantity in result.get('outputs',{}).items()]
        data={'mode':'result',**result,'recovered':outputs,
              'skill_threshold':sim.salvaging.skill_threshold(int(result.get('skill_level',0)))}
        choice=_stack_menu(term,nav,[('done','Return to previous screen'),('inspect','Inspect recovered components')],
                           subtitle=f"Recovered {len(outputs)} component kinds. Salvaging XP +{result.get('xp_gained',0)}.",
                           presentation='salvaging',presentation_data=data)
        if choice=='__BACK__':continue
        moved=_live_panel_world_move(ctx,term,choice)
        if moved is not None:status=moved;continue
        if choice=='done':nav.pop();continue
        if choice=='inspect':
            lines=[f"Recovery score: {result.get('score',0)}/{result.get('max_score',6)}",
                   f"Salvaging XP +{result.get('xp_gained',0)} | Level {result.get('skill_level',0)}",'']
            lines += [f"{row['name']} x{row['count']}"+(' (rare)' if row['rare'] else '') for row in outputs]
            nav.push(RouteState('salvaging-result-inspect','SALVAGING // RESULT DETAIL'))
            _stack_view(term,nav,'\n'.join(lines))


def _inventory_menu_terminal(ctx:GameContext,term:Terminal)->str:
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    nav=NavigationStack(RouteState('inventory','INVENTORY // PACK'))
    while True:
        inv=ctx.entities.get(pid,Inventory);route=nav.current;width=screen_width(term.size()[0],108)
        if route.route_id=='inventory':
            inv_ui=_inventory_ui_data(reg,inv,sim)
            choice=_stack_menu(term,nav,[
                ('overview',f'Pack overview — {sum(inv.items.values())} total items'),
                ('browse','Browse / inspect carried items'),
                ('storage','Nearby container storage'),
                ('equipment','Equipment, anatomy & wounds'),
                ('read','Read a carried book'),
            ],subtitle='Esc returns to gameplay.',presentation='inventory_home',presentation_data=inv_ui)
            if choice is None:return UI_BACK
            if choice=='__BACK__':continue
            if choice=='overview':
                nav.push(RouteState('inventory-overview','INVENTORY // PACK OVERVIEW'));_stack_view(term,nav,inventory_screen(reg,inv,width,sim));continue
            if choice=='browse':nav.push(RouteState('inventory-browse','INVENTORY // CARRIED ITEMS'));continue
            if choice=='storage':
                result=_storage_menu(ctx,term)
                if result!=UI_BACK:return result
                continue
            if choice=='equipment':
                result=_handle_menu(ctx,term,'f')
                if result!=UI_BACK:return result
                continue
            if choice=='read':book_reader.open_books(ctx,term,nav);continue
        elif route.route_id=='inventory-browse':
            data=_inventory_ui_data(reg,inv,sim)
            query=route.payload.get('query','')
            order=route.payload.get('sort','Catalog')
            rows=[(iid,f"{meta['name']} x{meta['count']} | {meta['mass_kg']:.1f} kg")
                  for iid,meta in visible_stacks(reg,data['items'],query=query,order=order)]
            iid=_stack_menu(term,nav,rows or [('__search__','No matches · change search')],
                            subtitle=f"/ Search {query} · O Sort by {order}",presentation='inventory_items',presentation_data=data)
            if iid is None:return UI_BACK
            if iid=='__BACK__':continue
            if iid in ('__search__','UI_ACTION:search','UI_ACTION:sort'):
                if iid=='UI_ACTION:sort':
                    route.payload['sort']=next_sort(order)
                else:
                    value=prompt_text(term,'PACK','Name, material, slot or use',default=query)
                    if value is None:continue
                    route.payload['query']=value
                route.selected=route.scroll=0
                continue
            meta=data['items'][iid]
            if meta.get('project'):
                from worldseed.ui.unfinished import resume
                page=nav.push(RouteState('inventory-project',meta['name']))
                act=_stack_menu(term,nav,[('resume',meta['use_label'])],subtitle=meta['description'])
                if act=='resume':
                    nav.back()
                    return resume(sim,meta['project'],ctx,term)
                continue
            nav.push(RouteState(f'inventory-item:{iid}',meta['name'],
                                payload={'iid':meta.get('iid',iid),'book_uid':meta.get('book_uid','')}))
            continue
        elif route.route_id.startswith('inventory-item:'):
            iid=route.payload['iid'];item=reg.items.get(iid)
            if item is None or inv.count(iid)<=0:
                nav.back();continue
            actions=[('inspect','Inspect details'),('drop','Drop one')]
            copy_id=route.payload.get('book_uid','')
            if copy_id:actions.insert(0,('read','Read this volume'))
            if item.nutrition>0:actions.append(('eat',f'{serving_verb(item)} one · {item.calories} kcal · satiety {item.nutrition} · water {item.hydration}'))
            if (item.weapon_damage>0 or hand_tool(item)) and inv.count(iid)>1:
                actions.append(('ready','Compare and equip'))
            elif item.weapon_damage>0:actions.append(('ready',f'Ready weapon — {item.weapon_class or item.damage_type}'))
            elif hand_tool(item):actions.append(('ready','Hold tool'))
            if item.equip_slot:actions.append(('equip',f'{equip_label(item)} · {fit_label(item)}'))
            pack=_inventory_ui_data(reg,inv,sim)
            if pack['items'].get(iid, {}).get('use_kind') == 'arrow':
                actions.append(('arrow','Select arrows'))
            if pack['items'].get(iid, {}).get('use_kind') == 'tonic':
                actions.append(('tonic', 'Treat illness'))
            if pack['near_storage']:actions.append(('store','Store one in nearby container'))
            act=_stack_menu(term,nav,actions,subtitle=route.title if copy_id else f'{item.name} x{inv.count(iid)}',presentation='inventory_item_actions',presentation_data={'item_id':iid,**pack})
            if act is None:return UI_BACK
            if act=='__BACK__':continue
            if act=='inspect':
                nav.push(RouteState(f'inventory-detail:{iid}','INVENTORY // ITEM DETAIL',payload={'iid':iid}));_stack_view(term,nav,item_detail_screen(reg,sim,inv,iid,width),presentation='inventory_item_detail',presentation_data={'item_id':iid,**_inventory_ui_data(reg,inv,sim)});continue
            if act=='read':book_reader.open_books(ctx,term,nav,book_uid=copy_id);continue
            if act=='drop':sim.execute(DropCommand(pid,iid,1,copy_id))
            elif act=='tonic':
                from worldseed.sim.commands import TreatDiseaseCommand
                sim.execute(TreatDiseaseCommand(pid))
            elif act=='eat':sim.execute(EatCommand(pid,iid))
            elif act=='arrow':sim.execute(ReadyWeaponCommand(pid,iid))
            elif act=='ready':
                from worldseed.ui.hand_picker import choose_hand
                command=choose_hand(sim,term,iid)
                if not command:continue
                sim.execute(command)
            elif act=='equip':
                command=choose_wear(sim,term,item)
                if not command:continue
                sim.execute(command)
            elif act=='store':sim.execute(StoreCommand(pid,iid,1,book_uid=copy_id))
            return sim.log[-1].message if sim.log else ''
        if not nav.back():return UI_BACK


def _prepare_player_walk(term:Terminal)->bool:
    driver=getattr(term,'_time_driver',None)
    if driver is not None:
        if driver.paused:return False
        driver.resume_for_movement()
    return True


def _live_panel_world_move(ctx:GameContext,term:Terminal,choice:str)->str|None:
    """Apply WASD from a retained gameplay panel without closing it."""
    if not str(choice).startswith('UI_WORLD_MOVE:'):
        return None
    key=str(choice).rsplit(':',1)[1].lower()
    direction=DIRECTION_KEYS.get(key)
    if not direction:
        return ''
    if not _prepare_player_walk(term):return 'World paused. Space resumes walking.'
    before=len(ctx.sim.log)
    ctx.sim.execute(MoveCommand(ctx.player_id,*direction))
    message=ctx.sim.log[-1].message if len(ctx.sim.log)>before else ''
    # A focused companion panel is composited over a retained parent panel.
    # Repainting the world here would discard that stack.  The command still
    # executes immediately; the uncovered world refreshes when focus returns
    # to one panel or the panels close.  Single-panel movement remains live.
    if not getattr(term,'_floating_panel_stack',None):
        try:_present_game_frame(term,ctx,Renderer(ctx.registry),message)
        except Exception:pass
    return message

def _inventory_menu(ctx:GameContext,term:Terminal,*,focus_book:str='')->str:
    """Unified graphical inventory with terminal fallback.

    Pygame presents the carried-item grid, selected-item information and legal
    actions on one retained surface. The UI only selects intent; all mutations
    still travel through simulation commands. Text terminals retain the older
    hierarchical flow for complete keyboard/fallback compatibility.
    """
    if not (getattr(term,'mouse_ui',False) and callable(getattr(term,'present_feature_menu',None))):
        return _inventory_menu_terminal(ctx,term)
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    nav=NavigationStack(RouteState('inventory','INVENTORY'))
    action_amount=1;last_selected=None;status='';active_filter='all';filter_page=0
    query='';order='Catalog'
    while True:
        inv=ctx.entities.get(pid,Inventory);route=nav.current
        data=_inventory_ui_data(reg,inv,sim)
        for stack,info in data['items'].items():
            info['protected'] = info.get('iid',stack) in sim.state.protected_stacks
        visible_items=visible_stacks(reg,data['items'],active_filter,query,order)
        data.update(query=query,sort=order)
        rows=[(iid,f"{meta['name']} x{meta['count']}") for iid,meta in visible_items]
        if focus_book:
            route.selected=next((i for i,(_,m) in enumerate(visible_items)
                                 if m.get('book_uid')==focus_book),0)
            route.scroll=route.selected
            focus_book=''
        if not rows:
            rows=[('__empty__','Your pack is empty')]
        route.selected=max(0,min(route.selected,len(rows)-1))
        slot=rows[route.selected][0]
        if slot!=last_selected:
            action_amount=1;last_selected=slot
        count=data['items'].get(slot,{}).get('count',0)
        action_amount=max(1,min(action_amount,max(1,count)))
        filters=sorted(data.get('categories',{}),key=lambda cat:(ITEM_TYPE_ORDER.index(cat) if cat in ITEM_TYPE_ORDER else len(ITEM_TYPE_ORDER),cat))
        filter_page=min(filter_page,len(filters)//6)
        data.update({'selected_item_id':slot,'action_amount':action_amount,'active_filter':active_filter,
                     'filter_categories':filters,'filter_page':filter_page})
        subtitle=status
        status=''
        choice=_stack_menu(term,nav,rows,subtitle=subtitle,presentation='inventory_unified',presentation_data=data)
        if choice is None:return UI_BACK
        if choice=='__BACK__':continue
        moved=_live_panel_world_move(ctx,term,choice)
        if moved is not None:
            status=moved;continue
        if choice in ('UI_ACTION:search','UI_ACTION:sort'):
            if choice=='UI_ACTION:search':
                value=prompt_text(term,'PACK','Name, material, slot or use (blank clears)',default=query)
                if value is None:continue
                query=value
            else:
                order=next_sort(order)
            route.selected=route.scroll=0
            last_selected=None
            continue
        if choice=='UI_ACTION:gear':
            from worldseed.ui.character_sheet import character_panel
            if character_panel(ctx,term,'Gear',nav)=='close_pack':return UI_BACK
            continue
        if not choice.startswith('UI_ACTION:'):
            if choice!='__empty__':
                action_amount=1;last_selected=choice
            continue
        action=choice.split(':',1)[1]
        if action.startswith('filter_page:'):
            filter_page=max(0,min(filter_page+(1 if action.endswith(':next') else -1),len(filters)//6));continue
        if action.startswith('filter:'):
            active_filter=action.split(':',1)[1] or 'all';route.selected=0;route.scroll=0;last_selected=None;action_amount=1;continue
        # Explicit keyboard/click navigation can change the retained row before
        # an inline action; hover and viewport scrolling preserve that target.
        slot=rows[route.selected][0]
        meta=data['items'].get(slot,{})
        if meta.get('project'):
            if action=='use':
                from worldseed.ui.unfinished import resume
                status=resume(sim,meta['project'],ctx,term)
            else:
                status="That work is already reserved. Use Resume to finish."
            continue
        selected_iid=meta.get('iid',slot)
        copy_id=meta.get('book_uid','')
        count=meta.get('count',0)
        if slot!=last_selected:
            action_amount=1;last_selected=slot
        if selected_iid not in reg.items or count<=0:
            continue
        if action=='qty_down':
            action_amount=max(1,action_amount-1);continue
        if action=='qty_up':
            action_amount=min(count,action_amount+1);continue
        if action=='qty_all':
            action_amount=count;continue
        if action=='split':
            action_amount=max(1,(count+1)//2)
            status=f'Quantity set to half: {action_amount} of {count}. Drop or store will use that amount.'
            continue
        if action=='protect':
            from worldseed.sim.commands import ProtectStackCommand
            sim.execute(ProtectStackCommand(pid,selected_iid))
        elif action=='drop':
            sim.execute(DropCommand(pid,selected_iid,min(action_amount,count),copy_id))
        elif action in ('store','quick_store'):
            if not data['near_storage']:
                status='No storage nearby.'
                continue
            amount=count if action=='quick_store' else min(action_amount,count)
            sim.execute(StoreCommand(pid,selected_iid,amount,book_uid=copy_id))
        elif action=='use':
            item=reg.items[selected_iid]
            if selected_iid == 'core:herbal_tonic':
                if meta.get('use_kind') != 'tonic':
                    status = 'No symptomatic illness needs treatment.'
                    continue
                from worldseed.sim.commands import TreatDiseaseCommand
                sim.execute(TreatDiseaseCommand(pid))
            elif item.nutrition>0:sim.execute(EatCommand(pid,selected_iid))
            elif selected_iid in arrows.STACKS:sim.execute(ReadyWeaponCommand(pid,selected_iid))
            elif item.weapon_damage>0 or hand_tool(item):
                from worldseed.ui.hand_picker import choose_hand
                command=choose_hand(sim,term,selected_iid)
                if not command:continue
                sim.execute(command)
            elif item.equip_slot:
                command=choose_wear(sim,term,item)
                if not command:continue
                sim.execute(command)
            elif selected_iid=='core:book':
                status=book_reader.open_books(ctx,term,nav,book_uid=copy_id) if copy_id else 'The pages are blank.'
                continue
            else:
                status='That item has no direct inventory action yet.'
                continue
        else:
            continue
        status=sim.log[-1].message if sim.log else ''
        action_amount=1;last_selected=None

def _try_samples(sim, pid, reg, items, station):
    from worldseed.ui.discovery import discovery_result
    known=set(sim.state.player_discovered_recipes)
    previous_hint=next(reversed(sim.state.player_crafting_hints),None)
    message=_survival_feedback(sim,DiscoveryPotCommand(pid,items,station))
    rid,clue=discovery_result(sim.state,known,previous_hint,reg)
    return rid,clue,message


def _crafting_menu_graphical(ctx:GameContext,term:Terminal,initial_tab:str='recipes',initial_station:str='')->str:
    """One retained, movable crafting surface with recipe and discovery tabs."""
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id
    parent_panel=getattr(term,'_floating_panel_id',None)
    def open_inventory_panel():
        if parent_panel=='inventory_unified':return False
        push=getattr(term,'push_floating_panel',None);pop=getattr(term,'pop_floating_panel',None)
        if callable(push):push()
        try:_inventory_menu(ctx,term)
        finally:
            if callable(pop):pop()
        return True
    tab=initial_tab if initial_tab in {'recipes','workshops','discovery','salvaging'} else 'recipes'
    category='all'
    recipe_type=workshop_type='all'
    category_page=0
    recipe_state=RouteState('crafting-recipes','CRAFTING')
    workshop_state=RouteState('crafting-workshop','WORKSHOP')
    pot_state=RouteState('crafting-pot','DISCOVERY')
    salvage_state=RouteState('salvaging-panel','SALVAGING')
    from worldseed.ui.discovery import discovery_data, valid_samples
    from worldseed.ui.material_choices import PREFERENCES, next_preference, order_preference
    nav=NavigationStack(pot_state)
    last_clue=''
    linked_uses=None
    def restore_browser():
        nonlocal recipe_state,category,category_page,recipe_filter,recipe_query,order,linked_uses,material_preference,material_choices,recipe_type
        parent=nav.pop()
        if parent:
            (recipe_state,category,category_page,recipe_filter,recipe_query,order,material_preference,material_choices,recipe_type)=parent.payload['browser']
            linked_uses=None
    from worldseed.ui.recipe_orders import RecipeOrder, matches_recipe, restore_selection
    from worldseed.ui.recipe_orders import product_type, type_tabs, type_selection
    order=RecipeOrder()
    workshop_query=''
    workshop_ready=False
    completed=''
    material_choices={}

    def by_type(recipes, selected):
        tabs=type_tabs(reg,recipes)
        if not any(key==selected for key,_,_ in tabs):
            selected='all'
        if selected!='all':
            recipes=[r for r in recipes if product_type(reg,r)==selected]
        return recipes,tabs,selected

    def chosen_for(rid):
        return material_choices.get(rid,material_preference)

    def choose_material(action,rid,data):
        nonlocal material_preference
        quote=data['recipes'].get(rid)
        if not quote or quote.get('project'):
            return
        pref=next_preference(quote) if action=='UI_ACTION:material_preference' else action.rsplit(':',1)[-1]
        if pref not in PREFERENCES or not any(pref in c['preferences'] for c in quote.get('material_choices',())):
            return
        # A chosen blade or head belongs to its own pattern for this visit.
        # Refined/recovered remain general priorities on unpinned recipes.
        if pref in ('auto','refined','recovered'):
            material_choices.pop(rid,None)
            material_preference=pref
        else:
            material_choices[rid]=pref
            material_preference='auto'

    def requirements(recipes, stations):
        known={r.id for r in recipes}
        tools={}
        return {r.id:sim.crafting.missing_requirements(r.id, inv, stations,
                preference=order_preference(sim.crafting,r,inv,chosen_for(r.id)),
                known=known, tool_cache=tools) for r in recipes}

    def queue_action(route, choice):
        from worldseed.ui.work_queue import handle
        rid=rows[route.selected][0]
        quote=data['recipes'].get(rid)
        return handle(sim,term,route,choice,rid,quote,(quote or {}).get('material_preference','auto'))

    def submit_order(rid, data):
        quote=data['recipes'].get(rid)
        if not quote:
            return '', 'Select a learned recipe.'
        if not quote['ready']:
            return '', quote['missing'][0]
        if quote.get('wheel'):
            from worldseed.ui.pottery import play_nearby
            return rid, play_nearby(ctx,term)
        return rid, _survival_feedback(sim,CraftCommand(pid,rid,quote['material_preference'],quote['batches']))
    workshop_station=str(initial_station or '')
    station_page=0
    material_preference='auto'
    result_dismissed=False
    placed=[];status='';recipe_query='';salvage_return_tab='recipes';recipe_filter='all';discovery_station=''
    while True:
        inv=ctx.entities.get(pid,Inventory)
        if tab=='salvaging':
            from worldseed.ui.salvage_panel import run_salvage_panel
            result=run_salvage_panel(ctx,term,browser=salvage_state,open_pack=open_inventory_panel)
            tab=result.split(':',2)[2] if result.startswith('UI_ACTION:tab:') else salvage_return_tab
            continue
        if tab=='workshops':
            nearby=sorted(
                sid for sid in _player_station_ids(sim)
                if sid in WORKSHOP_PROFILES
            )
            if workshop_station not in nearby:
                workshop_station=nearby[0] if nearby else ''
                workshop_type='all'
                workshop_state.selected=0
            station_rows=[]
            for sid in nearby:
                row=profile_dict(WORKSHOP_PROFILES[sid])
                row['short_title']=WORKSHOP_PROFILES[sid].title.replace("'S",'').replace(' WORKSHOP','').replace(' YARD','')
                station_rows.append(row)
            all_station_recipes=recipes_for_station(reg,workshop_station) if workshop_station else []
            known_ids={r.id for r in sim.crafting.discovered_recipes(inv)}
            if workshop_station=="core:pottery_wheel":
                from worldseed.systems.pottery import distinct_patterns
                all_station_recipes=distinct_patterns(all_station_recipes,known_ids)
            station_recipes=[r for r in all_station_recipes if r.id in known_ids]
            learned=len(station_recipes)
            station_recipes=[r for r in station_recipes if matches_recipe(reg,r,workshop_query)]
            station_recipes,tabs,workshop_type=by_type(station_recipes,workshop_type)
            missing=requirements(station_recipes,set(nearby))
            ready_total=sum(not needs for needs in missing.values())
            if workshop_ready:station_recipes=[r for r in station_recipes if not missing[r.id]]
            station_recipes.sort(key=lambda r:(bool(missing[r.id]),r.name.casefold(),r.id))
            rows=[(r.id,r.name) for r in station_recipes]
            if not rows:
                rows=[('__none__','No discovered process at this station' if workshop_station else 'No workshop station within reach')]
            if completed:
                restore_selection(workshop_state,rows,completed)
                order=RecipeOrder()
                completed=''
            workshop_state.selected=max(0,min(workshop_state.selected,len(rows)-1))
            data=_recipe_ui_data(reg,sim,inv,station_recipes,material_preference=chosen_for(rows[workshop_state.selected][0]),order=order,
                                 selected_id=rows[workshop_state.selected][0],readiness=missing,choices_by_recipe=material_choices)
            data.update({
                'profile':profile_dict(WORKSHOP_PROFILES[workshop_station]) if workshop_station else {},
                'stations':station_rows,'station_id':workshop_station,
                'locked_count':max(0,len(all_station_recipes)-learned),
                'known_total':learned,'ready_total':ready_total,'ready_only':workshop_ready,'query':workshop_query,
                'station_page':station_page,'types':tabs,'selected_type':workshop_type,
            })
            choice=_select(
                term,'WORKSHOP',rows,state=workshop_state,presentation='workshop_station',
                subtitle=status or 'Tab switch · T station · F filter · C make · +/- batches · [ ] details · / search',
                presentation_data=data
            )
            status=''
            if choice is None:return UI_BACK
            if selected:=type_selection(choice,tabs):
                workshop_type=selected
                workshop_state.selected=workshop_state.scroll=0
                continue
            if choice.startswith('UI_ACTION:queue:'):
                status=queue_action(workshop_state,choice)
                continue
            moved=_live_panel_world_move(ctx,term,choice)
            if moved is not None:status=moved;continue
            if choice.startswith('UI_ACTION:tab:'):
                destination=choice.split(':',2)[2]
                if destination in {'recipes','workshops','discovery','salvaging'}:
                    if destination=='salvaging':salvage_return_tab=tab
                    tab=destination
                continue
            if choice.startswith('UI_ACTION:material:') or choice=='UI_ACTION:material_preference':
                choose_material(choice,rows[workshop_state.selected][0],data)
                continue
            if choice=='UI_ACTION:open_inventory':
                if not open_inventory_panel():return UI_BACK
                continue
            if choice=='UI_ACTION:search':
                value=prompt_text(term,'WORKSHOP // SEARCH','Technique, ingredient or product (blank clears)',default=workshop_query,max_len=48)
                if value is not None:workshop_query=value.strip();workshop_state.selected=workshop_state.scroll=0
                continue
            if choice=='UI_ACTION:workshop_ready':
                workshop_ready=not workshop_ready
                workshop_state.selected=workshop_state.scroll=0
                continue
            if choice.startswith('UI_ACTION:workshop_page:'):
                delta=1 if choice.endswith(':next') else -1
                station_page=max(0,min(station_page+delta,max(0,(len(nearby)-1)//4)))
                continue
            if choice=='UI_ACTION:next_station' and nearby:
                index=(nearby.index(workshop_station)+1)%len(nearby)
                station_page=index//4
                choice='UI_ACTION:workshop:'+nearby[index]
            if choice.startswith('UI_ACTION:workshop:'):
                sid=choice.split(':',2)[2]
                if sid in nearby:
                    workshop_station=sid;workshop_state.selected=workshop_state.scroll=0
                    workshop_query='';workshop_ready=False;workshop_type='all'
                continue
            if choice in reg.recipes:
                continue
            if choice.startswith('UI_ACTION:batch:') and station_recipes:
                recipe=station_recipes[workshop_state.selected]
                order.adjust(recipe,choice,data['recipes'][recipe.id])
            elif choice=='UI_ACTION:workshop_craft' and station_recipes:
                completed,status=submit_order(rows[workshop_state.selected][0],data)
            continue
        if tab=='recipes':
            all_known=sim.crafting.discovered_recipes(inv)
            stations=_player_station_ids(sim)
            if linked_uses is not None:
                all_known=[r for r in all_known if r.id in linked_uses]
            categories=['all']+sorted({r.category or 'general' for r in all_known})
            category_page=min(category_page,(len(categories)-1)//6)
            scoped=[r for r in all_known if (category=='all' or (r.category or 'general')==category)
                    and matches_recipe(reg,r,recipe_query)]
            scoped,tabs,recipe_type=by_type(scoped,recipe_type)
            missing_cache=requirements(scoped,stations)
            known=[r for r in scoped if (recipe_filter!='ready' or not missing_cache[r.id])
                   and (recipe_filter!='missing' or bool(missing_cache[r.id]))]
            known.sort(key=lambda r:(r.id not in getattr(inv,'projects',{}),bool(missing_cache[r.id]),r.name.casefold(),r.id))
            rows=[(r.id,r.name) for r in known] or [('__none__','No recipes in this category')]
            if completed:
                restore_selection(recipe_state,rows,completed)
                order=RecipeOrder()
                completed=''
            recipe_state.selected=max(0,min(recipe_state.selected,len(rows)-1))
            if nav.can_go_back and (target:=nav.current.payload.pop('target',None)):
                restore_selection(recipe_state,rows,target)
                recipe_state.scroll=recipe_state.selected
            data=_recipe_ui_data(reg,sim,inv,known,material_preference=chosen_for(rows[recipe_state.selected][0]),order=order,
                                 selected_id=rows[recipe_state.selected][0],readiness=missing_cache,choices_by_recipe=material_choices)
            unseen=set(getattr(sim.state,'player_unseen_recipes',[]));new_categories=sorted({reg.recipes[rid].category or 'general' for rid in unseen if rid in reg.recipes})
            data.update({'categories':categories,'category':category,'category_page':category_page,'new_categories':new_categories,
                         'query':recipe_query,'recipe_filter':recipe_filter,'ready_total':sum(not x for x in missing_cache.values()),
                         'known_total':len(scoped),'types':tabs,'selected_type':recipe_type})
            choice=_select(term,'CRAFTING',rows,state=recipe_state,presentation='crafting_unified',
                           subtitle=status or (('Esc back · ' if nav.can_go_back else 'Tab switch · ') +
                               'C craft · F filter · ←→ category · +/- batches · [ ] details · / search'),presentation_data=data)
            status=''
            if choice is None:
                if not nav.can_go_back:return UI_BACK
                restore_browser()
                tab='discovery'
                continue
            if selected:=type_selection(choice,tabs):
                recipe_type=selected
                recipe_state.selected=recipe_state.scroll=0
                continue
            if choice.startswith('UI_ACTION:queue:'):
                status=queue_action(recipe_state,choice)
                continue
            moved=_live_panel_world_move(ctx,term,choice)
            if moved is not None:status=moved;continue
            if choice.startswith('UI_ACTION:tab:'):
                destination=choice.split(':',2)[2]
                if nav.can_go_back:restore_browser()
                if destination in {'recipes','workshops','discovery','salvaging'}:
                    if destination=='salvaging':salvage_return_tab=tab
                    tab=destination
                continue
            if choice.startswith('UI_ACTION:material:') or choice=='UI_ACTION:material_preference':
                choose_material(choice,rows[recipe_state.selected][0],data)
                continue
            if choice=='UI_ACTION:open_inventory':
                if not open_inventory_panel():return UI_BACK
                continue
            if choice=='UI_ACTION:search':
                value=prompt_text(term,'CRAFTING // SEARCH','Technique, ingredient, station or product (blank clears)',default=recipe_query,max_len=48)
                if value is not None:recipe_query=value;recipe_state.selected=0;recipe_state.scroll=0
                continue
            if choice=='UI_ACTION:cycle_filter':
                next_filter={'all':'ready','ready':'missing','missing':'all'}[recipe_filter]
                choice='UI_ACTION:recipe_filter:'+next_filter
            if choice.startswith('UI_ACTION:recipe_filter:'):
                recipe_filter=choice.rsplit(':',1)[-1];recipe_state.selected=0;recipe_state.scroll=0
                continue
            if choice.startswith('UI_ACTION:category_page:'):
                page_size=6
                delta=1 if choice.endswith(':next') else -1
                category_page=max(0,min(category_page+delta,max(0,(len(categories)-1)//page_size)))
                continue
            if choice in ('UI_ACTION:previous_category','UI_ACTION:next_category'):
                step=-1 if choice=='UI_ACTION:previous_category' else 1
                index=(categories.index(category)+step)%len(categories)
                category_page=index//6
                choice='UI_ACTION:category:'+categories[index]
            if choice.startswith('UI_ACTION:category:'):
                category=choice.split(':',2)[2];recipe_type='all';recipe_query='';recipe_state.selected=0;recipe_state.scroll=0;continue
            if choice in reg.recipes:
                continue
            if choice.startswith('UI_ACTION:batch:') and known:
                recipe=known[recipe_state.selected]
                order.adjust(recipe,choice,data['recipes'][recipe.id])
            elif choice=='UI_ACTION:craft' and known:
                completed,status=submit_order(rows[recipe_state.selected][0],data)
            continue
        placed=valid_samples(placed,inv)
        data=discovery_data(sim,reg,inv,placed,_player_station_ids(sim),discovery_station)
        discovery_station=data['discovery_station']
        entries=data['items']
        rows=[(iid,v['name']) for iid,v in entries.items()] or [('__none__','Gather materials to experiment')]
        pot_state.selected=max(0,min(pot_state.selected,len(rows)-1))
        if result_dismissed or last_clue:data['latest_result']=None
        data['last_clue']=last_clue
        choice=_select(term,'EXPERIMENT GRID',rows,state=pot_state,presentation='discovery_pot',
                       subtitle=status,presentation_data=data)
        status=''
        if choice is None:return UI_BACK
        moved=_live_panel_world_move(ctx,term,choice)
        if moved is not None:status=moved;continue
        if choice.startswith('UI_ACTION:tab:'):
            destination=choice.split(':',2)[2]
            if destination in {'recipes','workshops','discovery','salvaging'}:
                if destination=='salvaging':salvage_return_tab=tab
                tab=destination
            continue
        if choice=='UI_ACTION:open_inventory':
            if not open_inventory_panel():return UI_BACK
            continue
        if choice in {'UI_ACTION:view_recipe','UI_ACTION:uses'} or choice.startswith('UI_ACTION:recipe:'):
            target=None
            if choice=='UI_ACTION:uses':
                uses=entries.get(rows[pot_state.selected][0],{}).get('learned_ids',())
                if not uses:continue
                linked_uses=set(uses)
                status='Learned uses · C craft · Esc back to Discovery'
            else:
                target=(data.get('latest_result') or {}).get('id') if choice=='UI_ACTION:view_recipe' else choice.split(':',2)[2]
                if not target or target not in reg.recipes or not sim.crafting.recipe_is_discovered(target):continue
            recipe_state=nav.push(RouteState('linked-recipes','Recipes',payload={
                'target':target,'browser':(recipe_state,category,category_page,recipe_filter,recipe_query,order,material_preference,material_choices.copy(),recipe_type)}))
            tab='recipes'
            category=recipe_filter=recipe_type='all'
            category_page=0
            recipe_query=''
            order=RecipeOrder()
            continue
        if choice.startswith('UI_ACTION:remove_slot:'):
            try:idx=int(choice.rsplit(':',1)[1])
            except ValueError:continue
            if 0<=idx<len(placed):placed.pop(idx)
            continue
        if choice=='UI_ACTION:dismiss_result':
            if last_clue:last_clue=''
            else:result_dismissed=True
            continue
        if choice=='UI_ACTION:clear':placed.clear();continue
        if choice=='UI_ACTION:next_station' or choice.startswith('UI_ACTION:discovery_station:'):
            ids=[row['id'] for row in data['discovery_stations']]
            sid=ids[(ids.index(discovery_station)+1)%len(ids)] if choice=='UI_ACTION:next_station' else choice.split(':',2)[2]
            if sid in ids:discovery_station=sid
            continue
        if choice=='UI_ACTION:mix':
            if data['state']!='ready':continue
            ingredients=tuple(placed)
            rid,clue,status=_try_samples(sim,pid,reg,ingredients,discovery_station)
            if rid:
                result_dismissed=False
                last_clue=''
                anim=getattr(term,'animate_discovery_pot',None)
                if callable(anim):anim(ingredients,reg.recipes[rid].name)
            if clue:last_clue=clue
            if rid or clue:
                placed.clear()
                status=''
            continue
        if choice in entries:
            if not entries[choice]['can_stage']:status='Inspect learned uses with U.'
            elif len(placed)>=5:status='The experiment grid holds at most five items.'
            elif placed.count(choice)>=inv.count(choice):status='You do not carry another one of those.'
            else:
                placed.append(choice)
                anim=getattr(term,'animate_discovery_placement',None)
                if callable(anim):anim(choice,len(placed)-1)


def _crafting_menu(ctx:GameContext,term:Terminal,initial_tab:str='recipes',initial_station:str='')->str:
    # Hold only the autonomous wall clock. Explicit player commands still charge game time.
    from worldseed.ui.terminal import pause_realtime_callback
    with pause_realtime_callback(term):
        if getattr(term,'mouse_ui',False) and callable(getattr(term,'present_feature_menu',None)):
            return _crafting_menu_graphical(ctx,term,initial_tab,initial_station)
        return _crafting_menu_terminal(ctx,term)


def _crafting_menu_terminal(ctx:GameContext,term:Terminal)->str:
    """Discovery-first crafting browser.

    The terminal backend keeps full keyboard parity while the pygame backend
    renders these top-level routes as graphical tabs/cards. All discovery
    mutation is performed by simulation commands; opening this UI is read-only.
    """
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id;inv=ctx.entities.get(pid,Inventory)
    from worldseed.ui.recipe_orders import RecipeOrder
    from worldseed.ui.terminal_crafting import terminal_browser, terminal_order, terminal_experiment
    home_state=RouteState('crafting-home','CRAFTING MODE // WORKBENCH')
    nav=NavigationStack(home_state)
    def order_detail(r, verb):
        from worldseed.systems.pottery import POT_RECIPES
        if r.id in POT_RECIPES:
            from worldseed.ui.pottery import play_nearby
            return play_nearby(ctx,term)
        def quote(count):
            return _recipe_ui_data(reg,sim,inv,[r],order=RecipeOrder(r.id,count))['recipes'][r.id]
        result=terminal_order(term,nav,r,verb,inv,reg,quote)
        if result:
            count,preference=result
            return _survival_feedback(sim,CraftCommand(pid,r.id,preference,count))
        return None
    while True:
        inv=ctx.entities.get(pid,Inventory)
        known=sorted(sim.crafting.discovered_recipes(inv),key=lambda r:(r.category or 'general',r.name))
        ideas=sim.crafting.researchable_recipes(inv)
        discovered_items=set(sim.state.player_discovered_items)
        nearby_workshops=sorted(
            sid for sid in _player_station_ids(sim)
            if sid in WORKSHOP_PROFILES
        )
        rows=[
            ('recipes',f'Discovered Recipes — {len(known)} known'),
            ('workshops',f'Nearby Workshops — {len(nearby_workshops)} usable station(s)'),
            ('salvaging','Salvaging — recover components from carried finds'),
            ('ideas','Experiment Grid — combine 1–5 carried items'),
            ('materials',f'Materials — {len(discovered_items)} item types examined'),
            ('tree','Tech Tree — trace discovered recipes and future branches'),
        ]
        from worldseed.systems import craft_projects
        rows.extend((craft_projects.owner(rid),craft_projects.label(reg,rid,job)) for rid,job in inv.projects.items())
        if reg.designs:rows.append(('design','Component Designs — choose materials part by part'))
        pick=_select(term,'CRAFTING MODE // WORKBENCH',rows,state=home_state,presentation='crafting_home',presentation_data=_crafting_home_ui_data(reg,sim,inv,known,ideas))
        if not pick:return UI_BACK

        if pick.startswith('work:'):
            from worldseed.ui.unfinished import resume
            return resume(sim,pick[5:])
        if pick=='salvaging':
            _salvaging_menu(ctx,term)
            continue

        if pick in ('workshops','recipes'):
            outcome=terminal_browser(term,nav,sim,reg,inv,known,sorted(_player_station_ids(sim)),
                                     order_detail,workshops=pick=='workshops')
            if outcome is not None:return outcome
            continue

        if pick=='materials':
            by_cat={}
            for item in ordered_items(reg.items[iid] for iid in discovered_items if iid in reg.items):
                by_cat.setdefault(item.category or 'misc',[]).append(item)
            body=['Handled materials give clues. Combine carried materials in the experiment grid to uncover a matching recipe.','']
            if not by_cat:body.append('You have not examined any craft materials yet. Gather or pick up something useful.')
            for cat,items in by_cat.items():
                body.append(cat.replace('_',' ').upper())
                body.extend('  '+it.name for it in items)
                body.append('')
            _view_text(term,box('CRAFTING // MATERIAL DISCOVERIES',body,screen_width(term.size()[0],104)),presentation='crafting_materials',presentation_data=_crafting_material_ui_data(reg,sim))
            continue

        if pick=='tree':
            body=['Legend: [KNOWN] usable now  [TEST] can be learned through trial and error  [LOCKED] needs new material knowledge','']
            for rid,status,parents in sim.crafting.discovery_tree_rows(inv):
                r=reg.recipes[rid]
                if status=='known': label=f'[KNOWN] {r.name}'
                elif status=='experiment': label='[TEST] Try a combination of your materials'
                elif status=='knowledge': label=f'[LOCKED] {r.category.replace("_"," ").title()} technique — outside knowledge required'
                else: label=f'[LOCKED] {r.category.replace("_"," ").title()} technique — discover more materials'
                if parents and status in {'known','experiment'}:
                    parent_names=[reg.recipes[x].name for x in parents.split(', ') if x in reg.recipes]
                    if parent_names:label+='  ← '+', '.join(parent_names)
                body.append(label)
            _view_text(term,box('CRAFTING // DISCOVERY TECH TREE',body,screen_width(term.size()[0],112)),presentation='crafting_tree',presentation_data=_crafting_tree_ui_data(reg,sim,inv))
            continue

        if pick=='ideas':
            terminal_experiment(term,nav,sim,reg,inv,lambda:_player_station_ids(sim),
                                lambda items,station:_try_samples(sim,pid,reg,items,station),order_detail)
            continue

        if pick=='design':
            design_list=list(reg.designs.values())
            design_data=_design_ui_data(reg,inv,design_list,sim)
            did=_select(term,'CRAFTING // COMPONENT DESIGN',[(d.id,f'{d.name} → {reg.items[d.output_item].name} | {design_data["designs"][d.id]["minutes"]}m') for d in design_list],presentation='crafting_designs',presentation_data=design_data)
            if not did:continue
            d=reg.designs[did];choices={};slots=list(d.components.items());idx=0
            while 0<=idx<len(slots):
                slot,options=slots[idx];choice=_select(term,f'CRAFTING // {d.name.upper()} — {slot.upper()}',[(iid,f'{reg.items[iid].name} — have {inv.count(iid)}, need {meta["qty"]} | {reg.materials[meta["material"]].name}') for iid,meta in options.items()],presentation='crafting_component_choices',presentation_data={'design_id':did,'slot':slot,**_design_ui_data(reg,inv,[d],sim)})
                if not choice:
                    if idx==0:break
                    idx-=1;choices.pop(slots[idx][0],None);continue
                choices[slot]=choice;idx+=1
            if choices and idx==len(slots):sim.execute(ComponentCraftCommand(pid,did,choices));return sim.log[-1].message if sim.log else ''
            continue

def _structure_group(st)->str:
    tags=set(st.tags);uses=set(st.uses)
    if {'bed','furniture','container'} & tags or {'sleep','storage','rest'} & uses:return 'camp & furniture'
    if 'station' in tags:return 'workstations'
    if {'wall','door','roof','support'} & tags:return 'building & structure'
    if 'bridge' in tags:return 'travel & access'
    return 'other'


def _homestead_blueprint_panel(ctx:GameContext,term:Terminal,uid:str)->str:
    """Clickable modal for player blueprint stock, stages, and cancellation."""
    from worldseed.systems.homestead_blueprints import (
        STAGES,progress,catalog,material_sources,carried_material)
    sim=ctx.sim
    inv=ctx.entities.get(ctx.player_id,Inventory)

    def completed_panel(site):
        from worldseed.systems.homestead_blueprints import doorway,door_uid
        outside=doorway(site)[1]
        actions=[('enter','Enter your log cabin')]
        if 'rooms' in site and callable(getattr(term,'_floating_feature_shell',None)):
            actions.append(('extend','Extend house · attach rooms'))
        actions.append(('close','Return to the world'))
        choice=_select(term,'LOG CABIN • COMPLETE',actions,
            subtitle=f'Approach the outside doorway at {outside[0]}, {outside[1]} to enter.')
        if choice=='extend':
            from worldseed.ui.home_designer import house_designer
            return house_designer(ctx,term,site['style_id'],site) or UI_BACK
        if choice=='enter':
            sim.execute(EnterInteriorCommand(ctx.player_id,door_uid(site)))
            return sim.log[-1].message if sim.log else ''
        return UI_BACK

    def deposit_requested(iid,amount):
        """Deposit accepted source items against one construction requirement."""
        remaining=max(0,int(amount));deposited=0
        for source in material_sources(iid):
            if not remaining:break
            qty=min(remaining,inv.count(source))
            if qty<=0:continue
            before=inv.count(source)
            sim.execute(DepositBlueprintCommand(ctx.player_id,uid,source,qty))
            accepted=before-inv.count(source)
            deposited+=accepted;remaining-=accepted
        return deposited

    show=getattr(term,'present_homestead_depot',None)
    if callable(show):
        notice='';confirm_cancel=False
        while uid in sim.state.homesteads:
            from worldseed.systems.home_design import project
            site=project(sim.state.homesteads[uid])
            if int(site['stage'])==4:return completed_panel(site)
            ledger=progress(site)
            style=catalog()[1].get(site['style_id'],{})
            materials=[(iid,'Roof thatch (mixed)' if iid=='core:reed_bundle'
                         else ctx.registry.items[iid].name if iid in ctx.registry.items else iid,
                         have,need,carried_material(inv,iid)) for iid,(have,need) in ledger.items()]
            show({'site':site,'style_name':style.get('name','Log cabin').split(' — ')[-1],
                  'stage_name':'Finished' if site['stage']>=4 else STAGES[site['stage']],
                  'materials':materials,'notice':notice,'confirm_cancel':confirm_cancel,
                  'thatch_hint':'Thatch: reeds, pine/juniper boughs, grasses, eelgrass, rushes or brush'})
            key=term.read_key()
            if key=='UI_REDRAW':continue
            if key in ('ESC','UI_ACTION:depot_close'):return UI_BACK
            if key=='UI_ACTION:depot_cancel':
                confirm_cancel=True;notice='';continue
            if key=='UI_ACTION:depot_cancel_back':
                confirm_cancel=False;continue
            if key=='UI_ACTION:depot_cancel_confirm' and confirm_cancel:
                sim.execute(CancelBlueprintCommand(ctx.player_id,uid))
                return sim.log[-1].message if sim.log else ''
            if confirm_cancel:continue
            if key=='UI_ACTION:depot_build':
                sim.execute(AdvanceBlueprintCommand(ctx.player_id,uid))
                notice=sim.log[-1].message if sim.log else ''
                continue
            if key=='UI_ACTION:depot_all':
                count=sum(deposit_requested(iid,need-have)
                          for iid,(have,need) in ledger.items())
                notice=f'Deposited {count} materials.' if count else 'No required materials can be deposited.'
                continue
            for prefix,one in (('UI_ACTION:depot_item_one:',True),
                               ('UI_ACTION:depot_item_all:',False)):
                if not key.startswith(prefix):continue
                iid=key[len(prefix):]
                if iid not in ledger:break
                have,need=ledger[iid]
                qty=min(1,max(0,need-have)) if one else max(0,need-have)
                taken=deposit_requested(iid,qty)
                notice=f'Deposited {taken} materials.' if taken else 'You do not carry more of this material.'
                break
        return UI_BACK
    while uid in sim.state.homesteads:
        site=sim.state.homesteads[uid]
        if int(site['stage'])==4:return completed_panel(site)
        rows=progress(site)
        stage=int(site['stage'])
        label='Complete' if stage>=4 else STAGES[stage]
        deposited=sum(h for h,n in rows.values())
        total=sum(n for h,n in rows.values())
        status=[f'{label} | Supplied: {deposited}/{total} items',
                f"Cabin: {catalog()[1][site['style_id']]['name']}",
                f"Location: {site['x']}, {site['y']} | Rotation: {site['orientation']*90} degrees",
                '']
        status += [f"{'Roof thatch' if iid=='core:reed_bundle' else ctx.registry.items[iid].name if iid in ctx.registry.items else iid}: {have}/{need} (carry {carried_material(inv,iid)})"
                   for iid,(have,need) in rows.items()]
        options=[('inspect','Material ledger and building details')]
        if stage<4:
            options += [('deposit_all','Deposit all carried materials needed'),
                        ('build','Build the next stage (from deposited materials)')]
            options += [(f'deposit:{iid}',f"Deposit {ctx.registry.items[iid].name if iid in ctx.registry.items else iid} — {have}/{need}")
                        for iid,(have,need) in rows.items() if need>have]
            options += [('cancel','Cancel blueprint and recover deposits')]
        choice=_select(term,f'LOG CABIN • {label.upper()}',options,subtitle=f'Site stock {deposited}/{total} | Materials remain deposited until you build.')
        if not choice:return UI_BACK
        if choice=='inspect':
            _view_text(term,box('LOG CABIN BLUEPRINT',status,screen_width(term.size()[0],94),'Esc back'))
            continue
        if choice=='deposit_all':
            for iid,(have,need) in rows.items():
                deposit_requested(iid,need-have)
            continue
        if choice.startswith('deposit:'):
            iid=choice.split(':',1)[1]
            have,need=rows[iid]
            qty=_select(term,'DEPOSIT MATERIAL',[
                ('1','Deposit 1'),('5','Deposit up to 5'),('all','Deposit everything needed that you carry')])
            if qty:
                amount=(need-have) if qty=='all' else int(qty)
                deposit_requested(iid,amount)
            continue
        if choice=='build':
            sim.execute(AdvanceBlueprintCommand(ctx.player_id,uid))
            continue
        if choice=='cancel':
            confirm=_select(term,'REMOVE BLUEPRINT',[('no','Keep blueprint'),('yes','Return deposits and remove unfinished site')])
            if confirm=='yes':
                sim.execute(CancelBlueprintCommand(ctx.player_id,uid))
                return sim.log[-1].message if sim.log else ''
    return UI_BACK

def _choose_log_cabin_style(ctx:GameContext,term:Terminal)->str:
    """Choose an authored cabin appearance, then preview it under the cursor."""
    from worldseed.systems.homestead_blueprints import catalog
    choices=sorted((style for style in catalog()[1].values()
                    if style['home_id']=='log_cabin'),key=lambda row:row['id'])
    panel=getattr(term,'present_homestead_styles',None)
    begin=getattr(term,'begin_homestead_placement',None)
    if callable(panel) and callable(begin):
        selection=0
        while True:
            panel(choices[selection],selection,len(choices))
            key=term.read_key()
            if key=='UI_REDRAW':continue
            if key in ('LEFT','UI_ACTION:cabin_prev'):
                selection=(selection-1)%len(choices);continue
            if key in ('RIGHT','UI_ACTION:cabin_next'):
                selection=(selection+1)%len(choices);continue
            if key=='UI_ACTION:cabin_other':
                result=_building_menu(ctx,term,legacy_only=True)
                if result==UI_BACK:continue
                return result
            if key in ('\r','\n','UI_ACTION:cabin_design','UI_ACTION:port_design'):
                from worldseed.ui.home_designer import house_designer
                from worldseed.systems.ports import STYLE
                result=house_designer(ctx,term,STYLE if key=='UI_ACTION:port_design' else choices[selection]['id'])
                if result:return result
                continue
            if key=='ESC':return UI_BACK
    style=_select(term,'HOMESTEADS  /  LOG CABIN',
                  [(row['id'],row['name']) for row in choices],
                  subtitle='Choose a style, then position the cabin on the world map.')
    if not style:return UI_BACK
    # Terminal-only backend retains keyboard construction without GUI pointers.
    direction=_direction(term)
    if not direction:return UI_BACK
    target=ctx.sim.player_pos.moved(*direction)
    ctx.sim.execute(PlaceBlueprintCommand(ctx.player_id,style,target.x,target.y,0))
    return ctx.sim.log[-1].message if ctx.sim.log else ''


def _building_menu(ctx:GameContext,term:Terminal,*,legacy_only:bool=False)->str:
    interiors=getattr(ctx.sim,'interiors',None)
    if interiors is not None and interiors.player_presence() is not None:
        if callable(getattr(term,'_floating_feature_shell',None)):
            plan=interiors.current_plan()
            if getattr(plan,'owner_uid','')=='player' and ctx.sim.homestead.completed(plan.building_id):
                from worldseed.ui.furnish_designer import interior_designer
                return interior_designer(ctx,term,plan) or UI_BACK
        return 'Exterior construction requires stepping outside. Right-click indoor furniture to reposition furnishings you own.'
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id;inv=ctx.entities.get(pid,Inventory)
    if not legacy_only and callable(getattr(term,'_floating_feature_shell',None)):
        from worldseed.ui.build_catalog import open_catalogue
        result=open_catalogue(ctx,term)
        return UI_BACK if result is None else result
    from worldseed.ui.terminal import pause_realtime_callback
    buildable=[st for st in reg.structures.values() if not {'natural_only','port'}.intersection(st.tags)]
    groups=sorted(set(_structure_group(st) for st in buildable))
    categories=[(g,f'{g.title()} — {sum(1 for st in buildable if _structure_group(st)==g)} plans') for g in groups]
    categories.append(('farm_plot','Farm plot · Till the soil underfoot'))
    if not legacy_only:
        categories.insert(0,('homesteads','Homesteads — log cabins, 10 visual styles'))

    def materials(spec, missing_only=False):
        return [f'{reg.items[i].name} {inv.count(i)}/{n}' for i,n in spec.cost.items()
                if not missing_only or inv.count(i)<n]

    nav=NavigationStack(RouteState('groups','CONSTRUCTION'))
    with pause_realtime_callback(term):
        while True:
            if nav.current.route_id=='groups':
                group=_stack_menu(term,nav,categories)
                if not group:return UI_BACK
                if group=='farm_plot':
                    sim.execute(TillCommand(pid))
                    return sim.log[-1].message if sim.log else ''
                if group=='homesteads':
                    result=_choose_log_cabin_style(ctx,term)
                    if result==UI_BACK:continue
                    return result
                plans=sorted((s for s in buildable if _structure_group(s)==group),key=lambda s:s.name)
                rows=[]
                for st in plans:
                    missing=materials(st,True)
                    hint='Needs '+missing[0] if missing else f'Ready · {sim.construction_minutes(st)} min'
                    rows.append((st.id,f'{st.name} · {hint}'))
                nav.push(RouteState('plans',group.upper()))
            elif nav.current.route_id=='plans':
                sid=_stack_menu(term,nav,rows)
                if sid=='__BACK__':continue
                st=reg.structures[sid]
                missing=materials(st,True)
                duration=sim.construction_minutes(st)
                nav.push(RouteState('plan',st.name))
            elif nav.current.route_id=='plan':
                actions=[('inspect','View all materials and effects')]
                if not missing:
                    actions.insert(0,('place',f'Choose build site · {duration} min'))
                note='Needs '+', '.join(missing) if missing else ' · '.join(materials(st))
                choice=_stack_menu(term,nav,actions,subtitle=note)
                if choice=='inspect':
                    body=[st.description or 'A constructed piece.',', '.join(x.replace('_',' ') for x in st.uses),
                          f'Construction time · {duration} min','','Materials · carried / required',*materials(st)]
                    for label,amount in [('Comfort',st.comfort),('Work bonus',st.work_bonus),('Warmth',st.warmth),('Shelter',st.shelter)]:
                        if amount:body.append(f'{label} {amount:+d}')
                    nav.push(RouteState('requirements',st.name))
                    _stack_view(term,nav,'\n'.join(body))
                elif choice=='place' and not missing:
                    nav.push(RouteState('direction','BUILD SITE'))
            else:
                direction=_stack_menu(term,nav,[('UP','North'),('RIGHT','East'),('DOWN','South'),('LEFT','West')],
                                      subtitle=f'Build {st.name} on an adjacent tile · {duration} min')
                if direction in DIRECTION_KEYS:
                    sim.execute(BuildCommand(pid,sid,*DIRECTION_KEYS[direction]))
                    return sim.log[-1].message if sim.log else ''

def _handle_menu(ctx:GameContext,term:Terminal,key:str,*,market_uid='')->str:
    sim=ctx.sim;reg=ctx.registry;pid=ctx.player_id;lower=key.lower() if len(key)==1 else key
    if lower=='skills':
        from worldseed.ui import skill_journal
        skill_journal.show(term,ctx.sim)
        return UI_BACK
    if lower=='attributes':
        from worldseed.ui import attribute_sheet
        attribute_sheet.show(term,ctx.sim)
        return UI_BACK
    if lower=='journal':return _journal_menu(ctx,term)
    if lower=='drink':sim.execute(DrinkCommand(pid));return sim.log[-1].message if sim.log else ''
    if lower=='collect_water':sim.execute(CollectWaterCommand(pid));return sim.log[-1].message if sim.log else ''
    if lower=='rest':return _rest_menu(ctx,term)
    if lower=='cook':return _cooking_menu(ctx,term)
    if lower=='process':return _process_carcass_menu(ctx,term)
    if lower=='preserve':return _preservation_menu(ctx,term)
    if lower=='hunt':return _hunt_action(ctx,term)
    if lower.startswith('UI_VOLUME:'):
        return _inventory_menu(ctx,term,focus_book=lower.partition(':')[2])
    if lower=='i':
        result=_inventory_menu(ctx,term);return UI_BACK if result==UI_BACK else (sim.log[-1].message if sim.log else result)
    if lower=='?':_view_text(term,help_screen(screen_width(term.size()[0],100)));return ''
    if lower=='l':_look_mode(ctx,term);return ''
    if lower=='m':
        presenter=getattr(term,'present_region_map',None)
        if callable(presenter):
            from worldseed.ui.atlas_map import open_atlas
            contact=open_atlas(term,sim)
            if contact:
                # Always resume on the actual local ground. Context menus
                # retain their own visibility, reach and trade checks.
                target=WorldPos(contact.x,contact.y,0)
                _present_game_frame(term,ctx,None,cursor=target)
                if contact.kind=='caravan':
                    return _caravan_click(ctx,term,target,'caravan:'+contact.uid.removeprefix('caravan:'))
                return _world_context_menu(ctx,term,target)
            return ''
        _view_text(term,world_screen(sim,screen_width(term.size()[0],106)));return ''
    if lower=='h':_view_text(term,history_screen(sim,screen_width(term.size()[0],110)));return ''
    if lower=='v':_view_text(term,faction_screen(sim,screen_width(term.size()[0],110)));return ''
    if lower=='r':room=sim.building.room_at(sim.player_pos);_view_text(term,box('ROOM ANALYSIS',[f'{k}: {v}' for k,v in room.items()],screen_width(term.size()[0],96)));return ''
    if lower=='c':return _crafting_menu(ctx,term)
    if lower=='b':return _building_menu(ctx,term)
    if lower=='u':
        d=_direction(term)
        if not d:return UI_BACK
        sim.execute(DismantleCommand(pid,*d));return sim.log[-1].message if sim.log else ''
    if lower in ('f','gear'):
        from worldseed.ui.health_menu import choose_health_action
        from worldseed.ui.terminal import pause_realtime_callback
        with pause_realtime_callback(term):
            command = choose_health_action(ctx,term,initial='Gear') if lower=='gear' else choose_health_action(ctx,term)
        if command is None:
            return UI_BACK
        sim.execute(command)
        return sim.log[-1].message if sim.log else ''
    if lower=='e':
        from worldseed.ui.meal_menu import choose_food
        from worldseed.ui.terminal import pause_realtime_callback
        with pause_realtime_callback(term):
            command = choose_food(ctx, term)
        if command is None:
            return UI_BACK
        sim.execute(command)
        return sim.log[-1].message if sim.log else ''
    if lower=='x':return _melee_attack_action(ctx,term)
    if lower=='k':
        while True:
            mode=_select(term,'ARCANE ACTION',[
                ('overview','Review magical laws, rituals & contamination'),('cast','Cast discovered law'),
                ('experiment','Experiment with source + form'),('ritual','Perform known ritual')])
            if not mode:return UI_BACK
            if mode=='overview':_view_text(term,magic_screen(sim,screen_width(term.size()[0],110)));continue
            if mode=='cast':
                laws=[(x.uid,f'{x.source}+{x.form} cost {sim.magic.cost(x)}; {x.time_constraint}/{x.terrain_constraint or "any"}') for x in sim.state.magic_laws.values() if f'knowledge:{x.uid}' in sim.state.player_knowledge]
                uid=_select(term,'CAST DISCOVERED LAW',laws)
                if not uid:continue
                sim.execute(CastMagicCommand(pid,uid));return sim.log[-1].message if sim.log else ''
            if mode=='experiment':
                source=_select(term,'EXPERIMENT: SOURCE',[(x,x.title()) for x in ('ember','tide','stone','gale','bloom','shade','star','blood')])
                if not source:continue
                form=_select(term,'EXPERIMENT: FORM',[(x,x.title()) for x in ('project','bind','mend','reveal','ward','shape')])
                if not form:continue
                sim.execute(ExperimentMagicCommand(pid,source,form));return sim.log[-1].message if sim.log else ''
            if mode=='ritual':
                from worldseed.systems import ritual_site
                rows=[]
                for r in sim.state.rituals.values():
                    minutes,required=ritual_site.terms(sim,r)
                    rows.append((r.uid,f'{r.name}: {r.effect}; {minutes}m; participants {required}'))
                rid=_select(term,'RITUAL',rows)
                if not rid:continue
                sim.execute(RitualCommand(pid,rid));return sim.log[-1].message if sim.log else ''
    if lower=='z':
        return book_reader.open_books(ctx,term)
    if lower=='o':
        town=_near_market(sim,market_uid)
        if not town:
            _view_text(term,box('MARKET',['No discovered market is within reach.'],screen_width(term.size()[0],92)))
            return UI_BACK
        nav=NavigationStack(RouteState('market',f'{town.name} MARKET'))
        if hasattr(term, '_floating_feature_shell'):
            command=choose_trade(ctx,term,town,'buy',nav)
            if command is None:return UI_BACK
            if _near_market(sim,town.uid) is not town:return 'Move back to the market before trading.'
            sim.execute(command)
            return sim.log[-1].message if sim.log else ''
        currency='Prices in copper.'
        if town.currency_id:
            quote_name,quote_units=sim.economy.currency_quote(town.uid,10)
            currency=f'{quote_units} {quote_name} ≈ 10 copper.'
        bounty=int(sim.state.player_bounties.get(town.uid,0))
        legal=f' Local bounty: {bounty}c.' if bounty else ''
        stealth_note=''
        if sim.state.player_stealth_mode:
            snap=sim.stealth_snapshot();seen=len(snap.get('seen_by',()))
            stealth_note=f' Stealth active: {seen} observer{"s" if seen!=1 else ""} can currently see you.'
        subtitle=f'{currency} Prices reflect local supply. Barter uses the same valuation.{legal}{stealth_note}'
        while True:
            modes=[('buy','Buy'),('sell','Sell'),('barter','Barter'),('freight','Freight orders')]
            if sim.state.player_stealth_mode:
                modes.extend([('steal','Steal'),('leave_stealth','Leave stealth mode')])
            else:
                modes.append(('stealth','Enter stealth mode'))
            mode=_stack_menu(term,nav,modes,subtitle=subtitle)
            if not mode:return UI_BACK
            if mode=='stealth':
                sim.execute(ToggleStealthCommand(pid,True))
                return sim.log[-1].message if sim.log else ''
            if mode=='leave_stealth':
                sim.execute(ToggleStealthCommand(pid,False))
                return sim.log[-1].message if sim.log else ''
            if mode=='steal':
                result=_steal_market_action(ctx,term,town)
                if result==UI_BACK:continue
                return result
            command=choose_trade(ctx,term,town,mode,nav)
            if command is None:continue
            sim.execute(command)
            return sim.log[-1].message if sim.log else ''

    return ''

def _map_key(key:str,pid:int):
    k=key.lower() if len(key)==1 else key
    if k in DIRECTION_KEYS:return MoveCommand(pid,*DIRECTION_KEYS[k])
    if k=='g':return GatherCommand(pid)
    if k=='.':return WaitCommand(pid,10)
    if k=='>':return VerticalMoveCommand(pid,-1)
    if k=='<':return VerticalMoveCommand(pid,1)
    if k=='p':return PickupCommand(pid)
    if k=='n':return None
    if k=='j':return HarvestCommand(pid)
    return None

def _diagnostics_view(ctx:GameContext,term:Terminal)->str:
    """Show the exact playtest log users can hand back for diagnosis."""
    path=Path(debug_log_path(ctx.sim))
    try:ctx.sim.debug.flush()
    except Exception:pass
    slow=[]
    recent_errors=[]
    if path.exists():
        try:
            lines=path.read_text(encoding='utf-8',errors='replace').splitlines()[-600:]
            for raw in lines:
                try:row=json.loads(raw)
                except Exception:continue
                if not isinstance(row,dict):continue
                if row.get('kind')=='stage' and row.get('slow'):
                    slow.append(f"{row.get('name','stage')}: {row.get('elapsed_ms',0)} ms")
                elif row.get('kind')=='command_end' and row.get('slow'):
                    slow.append(f"{row.get('command','command')}: {row.get('elapsed_ms',0)} ms")
                elif row.get('kind')=='exception':
                    recent_errors.append(f"{row.get('where','runtime')}: {row.get('error','')}")
        except OSError:pass
    size=path.stat().st_size if path.exists() else 0
    lines=[
        'WORLDSEED writes one bounded JSONL diagnostics stream for this play session.',
        '',
        'DEBUG LOG',
        str(path),
        f'Size: {size/1024:.1f} KB',
        f'Turn: {ctx.sim.turn}  Minute: {ctx.sim.clock.minute}',
        f'Position: {ctx.sim.player_pos.x}, {ctx.sim.player_pos.y}, z{ctx.sim.player_pos.z}',
        '',
        'WHAT IT RECORDS',
        '• engine commands and elapsed time',
        '• region/village activation stages and slow-stage flags',
        '• UI actions and gameplay messages',
        '• saves and performance timing',
        '• crashes/exceptions with full Python traceback',
    ]
    if slow:lines+=['','RECENT SLOW OPERATIONS']+['• '+row for row in slow[-12:]]
    if recent_errors:lines+=['','RECENT ERRORS']+['• '+row for row in recent_errors[-6:]]
    profiler=getattr(ctx.sim,'profiler',None)
    if profiler is not None and profiler.enabled:
        report=profiler.snapshot()
        lines+=['','RUNTIME TIMINGS (milliseconds)',
                f"Percentiles cover up to {report['max_samples']} recent samples per stage; lifetime worst retains older stalls."]
        for name,row in sorted(report['stages'].items()):
            lines.append(f"{name}: p50 {row['p50_ms']:.2f}  p95 {row['p95_ms']:.2f}  p99 {row['p99_ms']:.2f}  worst {row['lifetime_worst_ms']:.2f}  n={row['window_count']}")
        if report['dropped_stages']:
            lines.append(f"Stage limit reached: {report['dropped_stages']} unretained samples.")
    else:
        lines+=['','Enable runtime timing with --profile-runtime or WORLDSEED_PROFILE=1.']
    lines+=['','If a freeze or crash occurs, send this JSONL file together with WORLDSEED_CRASH.log if one was created.']
    _view_text(term,box('SESSION DIAGNOSTICS',lines,screen_width(term.size()[0],112)))
    return UI_BACK

def _try_save(ctx:GameContext,term:Terminal|None=None,*,backup:bool=True)->bool:
    """Keep failed checkpoints recoverable without leaving the live world."""
    if _in_fight(ctx):
        if term is not None and backup:
            _view_text(term,'Saving is disabled during combat. Escape or finish the fight first.')
        return False
    try:
        if backup:_save(ctx)
        else:_save(ctx,backup=False)
        return True
    except ReloadCheckpoint:
        raise
    except Exception as exc:
        message='Save failed. Current changes remain in memory.'
        path=str(ctx.db.path)
        try:ctx.sim.debug.exception('save',exc,world=path,backup=bool(backup))
        except Exception:pass
        try:ctx.sim._message(message)
        except Exception:pass
        if term is not None:
            pause=getattr(term,'pause_realtime',None)
            try:
                with pause() if callable(pause) else nullcontext():
                    _view_text(term,box('SAVE FAILED',[
                        message,
                        f'Save path: {path}',
                        f'Error: {exc}',
                        'After fixing disk space or access to this path, open Options > Save game to retry.',
                        'Resume keeps the current session open.'
                    ],screen_width(term.size()[0],110)),title='SAVE FAILED')
            except Exception:
                # A second window-close request while reading the error cannot
                # discard the live world. Recovery still returns to the caller.
                pass
        return False


def _leave_combat(term):
    return _select(term,'Combat in progress · saving disabled',[
        ('stay','Keep playing'),('leave','Leave without saving · lose progress since last checkpoint')
    ],allow_escape=True)=='leave'


def _pause_menu(ctx:GameContext,term:Terminal)->str:
    while True:
        choice=_select(term,'OPTIONS',[
            ('resume','Resume game'),('save','Save game'),
            ('diagnostics','Session diagnostics / debug log'),
            ('console','Open World Console'),('menu','Save & return to main menu'),
            ('quit','Save & quit WORLDSEED'),('settings','Settings'),('help','Controls & help')
        ],allow_escape=True,presentation='field_pause')
        if choice in ('UI_ACTION:hotbar','UI_ACTION:hotbar_visible'):
            from worldseed.ui.startup_options import change_option
            error=change_option(term,choice.partition(':')[2],1)
            live=getattr(term,'_live_panels',None)
            if live:
                live.refresh(draw=lambda:_present_game_frame(term,ctx,None))
            if error:_view_text(term,error)
            continue
        if not choice:return 'resume'
        if choice=='resume':return 'resume'
        if choice=='save':
            if _try_save(ctx,term):return 'saved'
            continue
        if choice=='settings':_settings(ctx,term);continue
        if choice=='help':_handle_menu(ctx,term,'?');continue
        if choice=='diagnostics':_diagnostics_view(ctx,term);continue
        if choice=='console':_world_console(ctx,term);continue
        if choice in {'menu','quit'}:
            if _in_fight(ctx):
                if _leave_combat(term):return choice
                continue
            if _try_save(ctx,term):return choice

def _interior_context_menu(ctx,term,x:int,y:int,object_kind:str='',object_uid:str='')->str:
    """Pointer coordinates and objects belong to the current interior, not a tile."""
    sim=ctx.sim;plan=sim.interiors.current_plan();actor=sim.interiors.player_presence()
    if plan is None or actor is None:return UI_BACK
    if object_kind == "gate":
        if plan.function not in ("prison","stockade"):
            from worldseed.systems import workroom_doors
            room=next((r for r in plan.rooms if r.uid==object_uid),None)
            if not room:
                return UI_BACK
            if not workroom_doors.blocked(sim,plan,room):
                if workroom_doors.opened(sim,room):
                    return f"{room.name} · The door stands open."
                return f"{room.name} · Walk up to open the door."
            if workroom_doors.guest_room(plan,room):
                return f"{room.name} · Locked. Ask the innkeeper downstairs about a room."
            stock=workroom_doors.stock(sim,plan)
            if not workroom_doors.gate_reach(sim,plan,stock):
                return "Stock room locked. Stand beside its door to pick the lock."
            nav=NavigationStack(RouteState("stock-door","Locked stock room"))
            if _select(term,nav.current.title,[("pick","Pick the stock room lock")],
                       state=nav.current,presentation="world_context")=="pick":
                from worldseed.ui.lockpicking import attempt
                return attempt(ctx,term,"container",stock.uid)
            return UI_BACK
        from worldseed.systems import cell_doors
        from worldseed.sim.commands import FrontierCommand
        choices = cell_doors.options(sim, object_uid)
        if not choices:
            return "Move closer to the cell gate."
        nav = NavigationStack(RouteState("cell-gate", "Cell gate"))
        choice = _select(term, nav.current.title, choices, state=nav.current, presentation="world_context")
        if choice not in dict(choices):
            return UI_BACK
        if choice=="pick":
            from worldseed.ui.lockpicking import attempt
            return attempt(ctx,term,"cell",object_uid)
        return sim.execute(FrontierCommand(ctx.player_id, "gate:" + object_uid, choice)).chat_reply
    person_hit=object_kind in ('npc','body')
    furniture=None
    if not person_hit:
        furniture=(next((f for f in plan.furniture if f.uid==object_uid),None)
                   if object_kind=='furniture' else sim.interiors.hit_test(x,y))
    stair=next((s for s in getattr(plan,'stairs',()) if s.uid==object_uid),None) if object_kind=='stairs' else None
    container=sim.interiors.container_for_furniture(furniture.uid) if furniture is not None else None
    rows=[]
    if stair is not None:
        rows.append(('stairs',f'Go {stair.direction} stairs'))
    if furniture is not None:
        piece=sim.registry.settlement_pieces.get(furniture.piece_id)
        label=piece.name if piece else furniture.piece_id.split(':')[-1].replace('_',' ').title()
        if container is not None:
            label=container.name
            from worldseed.systems.furniture_storage import lockable
            lock_state=("Locked" if container.locked else "Unlocked") if lockable(container) else "Open surface"
            rows=[('inspect_storage',f'Inspect {label} · {lock_state}')]
            if furniture.piece_id=="core:washbasin_piece":
                rows.insert(0,("wash","Wash · clean water + soap"))
            if sim.interiors.container_in_reach(container.uid):
                blocked=sim.property_storage.blocks_actor(container,'player')
                if not blocked:
                    rows.append(('open_storage',f'Open {label}'))
                    if container.items.get("core:book", 0):
                        from worldseed.systems.household_goods import readable
                        volumes=readable(sim,furniture.uid)
                        if volumes:
                            manual=all(b.knowledge.startswith('recipe:') for b in volumes)
                            title=reading.label(sim.state,volumes[0]) if len(volumes)==1 else f'{len(volumes)} volumes'
                            rows.append(('read_here',('Read a recipe book' if manual else 'Read a book')+' · '+title))
                elif sim.state.player_hunting_stance in ('stalk','aggressive'):
                    rows.append(('pick_storage',f'Pick {label} lock'))
            if furniture.piece_id in STATION_PIECE_ALIASES:
                rows.append(('use','Craft at '+label))
        else:
            rows=[('inspect',f'Inspect {label}'),('use',f'Use {label}')]
            if plan.function=='market' and furniture.piece_id=='core:market_stall_piece':
                rows[1]=('counter_trade','Speak to the merchant · browse stock')
            if furniture.piece_id in ("core:corner_settee_piece","core:straw_pallet_piece","core:hospital_bed_piece"):
                verb="Sleep" if furniture.piece_id=="core:straw_pallet_piece" else "Rest"
                rows[1]=("rest_here",f"{verb} on {label} · choose duration")
        if plan.function == "inn":
            from worldseed.systems.taverns import booked, rest_minutes
            if booked(sim, plan, furniture.uid) and rest_minutes(sim, plan) >= 30:
                rows.insert(0, ('sleep_inn', f'Sleep in your room · {rest_minutes(sim, plan)} min'))
        from worldseed.ui.interior_workstation import GUIDES, play_station
        if furniture.piece_id in GUIDES:
            # The generic workshop alias would route the furnace to a recipe
            # list. A physical smithy fitting has exactly one use action.
            rows=[row for row in rows if row[0]!='use']
            rows.insert(0,('use','Use '+label.lower()))
        if sim.interiors.can_rearrange(furniture):rows.append(('move',f'Reposition {label} freely'))
    from worldseed.systems import remains, aftermath
    from worldseed.ui import combat_result
    def selected(kind,uid,px,py):
        if person_hit:return (object_kind,object_uid)==(kind,uid)
        return (px-x)**2+(py-y)**2<=500**2
    bodies=[n for n,g in remains.floor_bodies(sim,plan)
            if selected('body',n.uid,g.local_x,g.local_y) and remains.visible_floor(sim,g)]
    people={}
    for uid,presence in sim.interiors.actors_in_space(plan.uid):
        n=sim.state.npcs.get(uid)
        if n is not None and selected('npc',uid,presence.x,presence.y) and in_sight(sim,n):
            if aftermath.fallen(sim,n):
                bodies.append(n)
                continue
            people[uid]=n
            known=uid in sim.introduced_npc_ids()
            if n.uid not in sim.state.player_party:
                rows.append((f'confront:{uid}','Confront · talk or fight'))
            rows.append((f'talk:{uid}',f'Talk to {n.name if known else "Stranger"}'))
            if known:
                rows.append((f'inspect_npc:{uid}',f'Inspect {n.name} · {current_activity(sim,n).brief}'))
    if getattr(sim.state,"frontier",None):
        from worldseed.systems.frontier_actions import fixture_options
        from worldseed.systems.outlaws import active
        if furniture:
            from worldseed.ui.strongbox import SITES
            if (plan.function in SITES and furniture.uid.startswith("frontier:")
                    and sim.interiors.furniture_in_reach(furniture.uid)):
                rows.insert(0,("strongbox","Open "+SITES[plan.function]))
            else:
                rows[:0]=[("district:"+a,label) for a,label in fixture_options(sim,plan,furniture)]
        if plan.function=="prison" and any("player" in r["captives"] for r in active(sim)):
            rows.insert(0,("bail","Post bail · 40c"))
    if person_hit and not (people or bodies):return 'That person has moved out of view.'
    body_actions=combat_result.context(sim,bodies)
    rows[:0]=[(key,label) for key,(label,_,_) in body_actions.items()]
    rows.append(('housing','Examine building · Housing'))
    if getattr(plan,'floor_index',0)>0:
        rows.append(('floor_info','Upstairs — use the stairs to reach the outside entrance'))
    if stair is None:
        for nearby in getattr(plan,'stairs',()):
            if (nearby.x+nearby.w//2-actor.x)**2+(nearby.y+nearby.h//2-actor.y)**2<=1800**2:
                rows.append(('stairs:'+nearby.uid,f'Go {nearby.direction} stairs'))
    pile_uid=object_uid if object_kind=='pile' else ''
    if plan.piles:
        from worldseed.ui.world_actions import floor_pickup_rows
        pickups=floor_pickup_rows(sim,plan,actor,pile_uid)
        if pile_uid and getattr(term,"_interior_context",None):
            pickups.append(("gather_floor","Gather all · drag area"))
        if pile_uid and not pickups:return 'Move closer to the floor items. Walls block pickup.'
        if pile_uid:rows[:0]=pickups
        else:rows.extend(pickups)
    if not person_hit and (x-actor.x)**2+(y-actor.y)**2<=600**2:
        rows.extend(_personal_choices())
    if getattr(sim.state,'carried_carcass',None):
        rows.append(('process','Process carried carcass'))
    job_site = getattr(sim.state, 'player_employment', {}).get('site')
    if job_site:
        rows.append(('player_job', 'My permanent job'))
    if plan.function == "ship_deck":
        rows.insert(0,("deck","Deck duties and ship log"))
    nav=NavigationStack(RouteState('interior-actions','INTERIOR ACTIONS'))
    while True:
        choice=_select(term,nav.current.title,rows,state=nav.current,
                       subtitle='Objects use their actual position and outline.',presentation='world_context')
        if choice=="use" and furniture is not None and furniture.piece_id in GUIDES:
            return play_station(ctx,term,furniture.piece_id,furniture) or UI_BACK
        if choice=="wash" and choice in dict(rows):
            sim.execute(UseInteriorFurnitureCommand(ctx.player_id,furniture.uid,"wash"))
            return sim.log[-1].message if sim.log else UI_BACK
        if choice=="rest_here" and choice in dict(rows):
            if not sim.interiors.furniture_in_reach(furniture.uid,1500):
                return "Move closer to rest."
            if furniture.piece_id == "core:hospital_bed_piece" and sim.interiors.furniture_use_status(furniture.uid) != "available":
                return "This infirmary bed is in use."
            from worldseed.sim.commands import RestCommand
            child=nav.push(RouteState("furniture-rest", "How long?"))
            lengths=[(str(t),f"{t} minutes" if t<60 else f"{t//60} h") for t in (30,60,120,240,480)]
            duration=_select(term,child.title,lengths,state=child,presentation="world_context")
            nav.pop()
            if duration not in dict(lengths):
                continue
            sim.execute(RestCommand(ctx.player_id,int(duration)))
            return sim.log[-1].message if sim.log else UI_BACK
        if choice and choice.startswith('self:'):
            result=_personal_action(ctx,term,choice)
            if not result or result==UI_BACK:continue
            return result
        if choice == 'player_job' and job_site:
            from worldseed.ui.workplace_board import position
            result = position(ctx, term, nav, job_site)
            if result:
                return result
            continue
        if choice=="strongbox" and choice in dict(rows):
            from worldseed.ui.strongbox import browse
            return browse(ctx,term,nav,plan,furniture) or UI_BACK
        if choice and choice in dict(rows) and (choice=="bail" or choice.startswith("district:")):
            from worldseed.sim.commands import FrontierCommand
            uid="player" if choice=="bail" else furniture.uid
            return sim.execute(FrontierCommand(ctx.player_id,uid,choice.removeprefix("district:"))).chat_reply
        if choice == "deck" and plan.function == "ship_deck":
            from worldseed.ui.ship_deck import visit
            result = visit(ctx,term,nav,plan.building_id)
            if result:return result
            continue
        if choice=='housing':
            from worldseed.ui.housing_window import show
            if sim.interiors.current_plan() is not plan:return UI_BACK
            site=sim.settlement_physicalization.structure_by_id(plan.building_id)
            show(term,sim,nav,plan.building_id,site=site,plan=plan)
            continue
        if choice in body_actions:
            _,body,action=body_actions[choice]
            outcome=_body_action(ctx,term,body,action,nav)
            if outcome==UI_BACK:continue
            return outcome
        if choice!='process':break
        result=_process_carcass_menu(ctx,term)
        if result!=UI_BACK:return result
    if choice=='stairs' and stair is not None:sim.execute(UseInteriorStairsCommand(ctx.player_id,stair.uid))
    elif choice and choice.startswith('stairs:'):sim.execute(UseInteriorStairsCommand(ctx.player_id,choice.split(':',1)[1]))
    elif choice=='sleep_inn' and choice in dict(rows):
        from worldseed.sim.commands import RestCommand
        sim.execute(RestCommand(ctx.player_id, 720))
    elif choice=="gather_floor" and choice in dict(rows):
        from worldseed.ui.floor_gather import run
        return run(ctx,term,nav) or UI_BACK
    elif choice=='floor_info':return 'Follow the stairs down to the ground-floor entrance.'
    elif choice=='read_here' and container is not None and choice in dict(rows):
        return book_reader.open_books(ctx,term,nav,furniture.uid)
    elif choice and (choice=='pickup' or choice.startswith('pickup_stack:')):
        sim.execute(PickupCommand(ctx.player_id,item_id=choice.partition(':')[2],interior_pile_uid=pile_uid))
    elif choice=='open_storage' and container is not None:
        sim.execute(UseInteriorFurnitureCommand(ctx.player_id,furniture.uid))
        return _storage_menu(ctx,term,container.uid)
    elif choice=='pick_storage' and container is not None:
        from worldseed.ui.lockpicking import attempt
        return attempt(ctx,term,'container',container.uid)
    elif choice=='inspect_storage' and container is not None:
        reachable=sim.interiors.container_in_reach(container.uid)
        blocked=sim.property_storage.blocks_actor(container,'player')
        if reachable and (plan.building_id in sim.state.properties or plan.owner_uid=='player'):
            sim.execute(InvestigateFurnitureCommand(ctx.player_id,furniture.uid))
        from worldseed.systems.furniture_storage import lockable
        rows=[label,('Lock: locked' if container.locked else 'Lock: unlocked') if lockable(container) else 'No lock fitted.',
              'Private property: unauthorized removal is theft.' if container.owner!='player' and container.access!='public' else 'Accessible storage.',
              'Move closer; walls block interaction.' if not reachable else
              ('Contents concealed by the lock.' if blocked else 'Open to examine individual items.')]
        from worldseed.systems.furniture_storage import storage_function
        function=storage_function(furniture.piece_id)
        if function:rows.append('Use: '+function['purpose'])
        if reachable and not blocked:
            rows.append('Your Housing notes now show what you found here.')
        rows.append(f'Capacity: {container.capacity_mass_g/1000:g} kg / {container.capacity_volume_ml/1000:g} L')
        _view_text(term,box('INDOOR STORAGE',rows,screen_width(term.size()[0],88)))
        return UI_BACK
    elif choice=='counter_trade' and furniture is not None:
        from worldseed.systems import market_counter, conversation
        for uid,_ in sim.interiors.actors_in_space(plan.uid):
            merchant=sim.state.npcs.get(uid)
            if merchant and market_counter.counter(sim,merchant) and conversation.speaker(sim,uid):
                if uid not in sim.state.introduced_npcs:
                    return _talk_action(ctx,term,uid)
                from worldseed.ui.counter_trade import trade_with_person
                return trade_with_person(ctx,term,nav,merchant,'buy')
        return 'Approach the attended side of the desk during business hours.'
    elif choice=='use' and furniture is not None:
        station=STATION_PIECE_ALIASES.get(furniture.piece_id)
        if station:
            status=sim.interiors.furniture_use_status(furniture.uid)
            if status=='busy':return 'This workstation is busy with a worker; wait until its reservation finishes.'
            if status!='available':return 'Move closer to this station; walls block interaction.'
            return _crafting_menu(ctx,term,'workshops',station)
        sim.execute(UseInteriorFurnitureCommand(ctx.player_id,furniture.uid))
    elif choice=='move' and furniture is not None:
        term._interior_placing=furniture.uid
        return 'Left-click a free position for the furniture; right-click cancels. Placement respects walls, objects and exits.'
    elif choice=='inspect' and furniture is not None:
        from worldseed.ui.interior_workstation import workstation_details
        detail=workstation_details(sim,furniture)
        if detail and (plan.building_id in sim.state.properties or plan.owner_uid=='player') and sim.interiors.furniture_in_reach(furniture.uid):
            sim.execute(InvestigateFurnitureCommand(ctx.player_id,furniture.uid))
        geometry=f'{label}\nPosition {furniture.x/1000:.2f}, {furniture.y/1000:.2f}\nSize {furniture.w/1000:.2f} × {furniture.h/1000:.2f}\nFree placement; no outdoor tile snapping.'
        _view_text(term,detail or geometry,title='INTERIOR WORKSTATION' if detail else 'INTERIOR OBJECT')
        return UI_BACK
    elif choice and choice.startswith(('talk:','inspect_npc:','confront:')):
        action,uid=choice.split(':',1)
        if uid not in people or sim.state.npcs.get(uid) is not people[uid] or not in_sight(sim,people[uid]):
            return 'That person has moved out of view.'
        if action=='inspect_npc':return _npc_profile_menu(ctx,term,uid)
        if action=='confront':return _encounter_action(ctx,term,uid)
        return _talk_action(ctx,term,uid)
    else:return UI_BACK
    return sim.log[-1].message if sim.log else ''

class _LeaveGame(Exception):
    """An explicit Options exit also leaves any underlying workbench."""
    def __init__(self, destination):
        self.destination = destination


def _field_action(ctx, term, realtime, key, intent):
    """One command path for the HUD in the world and beside a window."""
    if key in ("UI_HAND:R", "UI_HAND:L", "UI_HAND_PLACE"):
        from worldseed.ui.cargo_menu import open_cargo, placement
        return (placement(ctx,term) if key=="UI_HAND_PLACE" else None) or open_cargo(ctx,term) or ""
    if intent.kind == 'pause':
        with realtime.pause_realtime():
            choice = _pause_menu(ctx, term)
        if choice in ('quit', 'menu'):
            raise _LeaveGame(choice)
        return 'Game saved.' if choice == 'saved' else ''
    if (intent.kind in ('time_pause', 'actions') and getattr(term, '_live_panels', None)
            and ctx.sim.combat_active()):
        return _encounter_action(ctx, term)
    if intent.kind == 'time_pause':
        paused = realtime.toggle_pause()
        if ctx.sim.combat_active():
            return 'Combat pauses time. After combat, time ' + ('stays paused.' if paused else 'resumes.')
        return 'World paused. Space resumes.' if paused else f'World running at {realtime.multiplier}×.'
    if intent.kind == 'time_speed':
        realtime.play(int(intent.value))
        return f'World speed {realtime.multiplier}×' + (
            ' · Paused for combat.' if ctx.sim.combat_active() else
            ' · Paused. Space resumes.' if realtime.paused else '.')
    if intent.kind == 'actions':
        actor = ctx.sim.interiors.player_presence()
        return _interior_context_menu(ctx, term, actor.x, actor.y) if actor is not None else _action_palette(ctx, term)
    if intent.kind in ('quick', 'bind'):
        from worldseed.ui.quick_equipment import activate
        return activate(ctx, term, intent)
    if intent.kind == 'stance':
        mode = str(intent.value)
        ctx.sim.execute(SetHuntingStanceCommand(ctx.player_id,
            'normal' if ctx.sim.state.player_hunting_stance == mode else mode))
        return ctx.sim.log[-1].message if ctx.sim.log else ''
    if intent.kind == 'console':
        _world_console(ctx, term)
        return ''
    if intent.kind == 'settings':
        _settings(ctx, term)
        return ''
    if intent.kind == 'direct_menu':
        result = _handle_menu(ctx, term, str(intent.value))
        return '' if result == UI_BACK else result
    return NotImplemented


def run_game(ctx:GameContext,term:Terminal)->str:
    # Track attempts, including failures, so a failed autosave cannot repeat on
    # every redraw. Options > Save game remains available for an immediate retry.
    renderer=Renderer(ctx.registry);last='';autosave_attempt=ctx.sim.turn
    ctx.sim._reload_on_death=isinstance(ctx,GameContext)
    baseline=milestones(ctx.sim)
    def milestone_save():
        nonlocal baseline, autosave_attempt
        check_alive(ctx)
        current=milestones(ctx.sim)
        if current==baseline or _in_fight(ctx):
            return
        baseline=current
        autosave_attempt=ctx.sim.turn
        if _try_save(ctx,term,backup=False):
            # Command callers inspect the last event for the actual outcome.
            log=ctx.sim.log
            ctx.sim._message('Autosaved.')
            if len(log)>1:
                log[-2],log[-1]=log[-1],log[-2]
    if ctx.sim._reload_on_death:
        # Retire cyclic objects from loading and previously closed worlds
        # before starting the clock. Keep automatic GC enabled during play.
        import gc
        gc.collect()
        ctx.sim._checkpoint_after_action=milestone_save
    realtime=RealtimeSimulationDriver(ctx.sim);realtime.resume()
    install_time=getattr(term,'set_time_controls',None)
    if callable(install_time):install_time(realtime)
    action_presenter=getattr(term,'present_timed_action',None)
    instant_presenter=getattr(term,'present_instant_action',None)
    gathered_presenter=getattr(term,'present_gathered',None)
    if callable(gathered_presenter):
        ctx.sim._gathered_callback=gathered_presenter
    if callable(instant_presenter):
        ctx.sim._instant_action_callback=instant_presenter
    if callable(action_presenter):
        def display_timed_action(command,minutes,advance):
            try:
                term._timer_sim=ctx.sim
                action_presenter(command,minutes,advance,
                                 lambda:_present_game_frame(term,ctx,renderer))
            finally:
                term._timer_sim=None
                # Progress has already advanced the authoritative clock. The
                # normal realtime driver must not catch up wall seconds spent
                # animating the action and charge them a second time.
                realtime.reset_baseline()
        ctx.sim._action_progress_callback=display_timed_action
    install=getattr(term,'set_realtime_callback',None)
    if callable(install):install(realtime.pump)
    install_free=getattr(term,'set_free_movement_callback',None)
    if callable(install_free):
        ctx.sim.set_free_movement_enabled(True)
        def update_free_movement(dt,dx,dy,sprint):
            if realtime.effective_paused:return False
            if dx or dy:realtime.resume_for_movement()
            moved=ctx.sim.update_free_movement(dt,dx,dy,sprint)
            if moved:
                milestone_save()
            return moved
        install_free(update_free_movement)
    install_combat=getattr(term,'set_combat_callback',None)
    if callable(install_combat):install_combat(ctx.sim.combat_active)
    from worldseed.ui.live_panels import LivePanels, ReturnToWorld
    if callable(install_free) and hasattr(term, '_floating_feature_shell'):
        def refresh_world():
            nonlocal autosave_attempt
            milestone_save()
            if ctx.sim.turn-autosave_attempt>=AUTOSAVE_TURNS:
                _try_save(ctx,term,backup=False)
                autosave_attempt=ctx.sim.turn
            _present_game_frame(term,ctx,renderer)
        term._live_panels=LivePanels(term,refresh_world,
            lambda dx,dy:ctx.sim.execute(MoveCommand(ctx.player_id,dx,dy)),realtime,
            redraw=lambda:_present_game_frame(term,ctx,renderer),
            dispatch=lambda key:_field_action(ctx,term,realtime,key,classify_key(key)))
        term._tactics_closed_turn=-1
    try:
        while True:
            try:
                milestone_save()
                if getattr(term, '_live_panels', None):
                    term._live_panels.active_menu = None
                _present_game_frame(term,ctx,renderer,last);last=''
                if (getattr(getattr(ctx.sim,"state",None),"frontier",None) or getattr(getattr(ctx.sim,"state",None),"watch",None)) and not ctx.sim.combat_active():
                    from worldseed.ui.frontier import pending_challenge
                    reply=pending_challenge(ctx,term)
                    if reply is not None:
                        last=reply
                        continue
                if (getattr(term,'_live_panels',None) and ctx.sim.combat_active()
                        and ctx.sim.turn!=term._tactics_closed_turn and ctx.entities.get(ctx.player_id,Vitals).hp>0):
                    last=_encounter_action(ctx,term)
                    continue
                key=term.read_key()
                if key=='UI_REDRAW':
                    if ctx.sim.turn-autosave_attempt>=AUTOSAVE_TURNS:
                        saved=_try_save(ctx,term,backup=False);autosave_attempt=ctx.sim.turn
                        last='Autosaved.' if saved else 'Autosave failed. Current changes remain in memory. Options > Save game to retry.'
                    continue
                try:
                    ctx.sim.debug.event("ui_input",key=str(key),presentation=str(getattr(term,"_current_presentation","")))
                except Exception:
                    pass
                if key=='UI_BLUEPRINT_CANCEL':
                    last='Placement cancelled.';continue
                if key.startswith('UI_BLUEPRINT_PLACE:'):
                    _,x,y,turns=key.split(':')
                    pending=getattr(term,'_homestead_placement',None)
                    if not pending:
                        last='Select a home in the Build menu first.'
                        continue
                    style=str(pending['style_id'])
                    if style == "core:freight":
                        from worldseed.ui.cargo_menu import execute
                        last = execute(ctx,term,CargoCommand(ctx.player_id,"drop",pending["cargo_uid"],x=int(x),y=int(y)))
                        continue
                    old=set(ctx.sim.state.homesteads)
                    outcome=ctx.sim.execute(PlaceBlueprintCommand(ctx.player_id,style,int(x),int(y),int(turns),pending.get('rooms')))
                    placed=outcome.work_completed or bool(set(ctx.sim.state.homesteads)-old)
                    if placed:term._homestead_placement=None
                    last=ctx.sim.log[-1].message if ctx.sim.log else ''
                    continue
                if key.startswith('UI_CARAVAN:'):
                    _,x,y,uid=key.split(':',3)
                    result=_caravan_click(ctx,term,WorldPos(int(x),int(y),ctx.sim.player_pos.z),uid)
                    last='' if result==UI_BACK else result
                    continue
                if key.startswith('UI_WORLD_MENU:'):
                    _,x,y=key.split(':')
                    target=WorldPos(int(x),int(y),ctx.sim.player_pos.z)
                    site=ctx.sim.homestead.project_at((target.x,target.y,target.z))
                    player=ctx.sim.player_pos
                    if site is not None and int(site['stage'])<4 and abs(target.x-player.x)+abs(target.y-player.y)<=8:
                        result=_homestead_blueprint_panel(ctx,term,site['uid'])
                    else:
                        result=_world_context_menu(ctx,term,target)
                    last='' if result==UI_BACK else result
                    continue
                if key.startswith('UI_BUILDING_MENU:'):
                    _,part,uid=key.split(':',2);result=_building_context_menu(ctx,term,uid,part);last='' if result==UI_BACK else result;continue
                if key.startswith('INTERIOR_MOVE:'):
                    if not realtime.paused:
                        realtime.resume_for_movement()
                        _,dx,dy=key.split(':');ctx.sim.execute(MoveCommand(ctx.player_id,int(dx),int(dy)))
                    continue
                if key.startswith('INTERIOR_CONTEXT:'):
                    term._interior_placing=None
                    _,x,y=key.split(':');result=_interior_context_menu(ctx,term,int(x),int(y));last='' if result==UI_BACK else result;continue
                if key.startswith('INTERIOR_OBJECT:'):
                    term._interior_placing=None
                    _,kind,uid=key.split(':',2)
                    actor=ctx.sim.interiors.player_presence()
                    if actor:
                        result=_interior_context_menu(ctx,term,actor.x,actor.y,kind,uid)
                        last='' if result==UI_BACK else result
                    continue
                if key.startswith('INTERIOR_PLACE:'):
                    uid=getattr(term,'_interior_placing',None);term._interior_placing=None
                    if uid:
                        _,x,y=key.split(':');ctx.sim.execute(MoveFurnitureCommand(ctx.player_id,uid,int(x),int(y)))
                        last=ctx.sim.log[-1].message if ctx.sim.log else ''
                    continue
                intent=classify_key(key)
                if getattr(term, '_live_panels', None):
                    term._live_panels.active_menu = intent
                if intent.kind=='quit':
                    if _in_fight(ctx):
                        if _leave_combat(term):return 'quit'
                        continue
                    if _try_save(ctx,term):return 'quit'
                    last='Save failed. Current changes remain in memory. Options > Save game to retry.'
                    continue
                result=_field_action(ctx,term,realtime,key,intent)
                if result is not NotImplemented:
                    last=result
                    continue
                if ctx.sim.interiors.player_presence() is not None and intent.kind in {'gather','farm','vertical'}:
                    last='That action requires outdoor ground. Right-click furniture for interior actions.';continue
                if intent.kind=='move':
                    if realtime.paused and not ctx.sim.combat_active():continue
                    realtime.resume_for_movement()
                    ctx.sim.execute(MoveCommand(ctx.player_id,*intent.value))
                elif intent.kind=='gather':
                    result=_gather_action(ctx,term);last='' if result==UI_BACK else result;continue
                elif intent.kind=='pickup':ctx.sim.execute(PickupCommand(ctx.player_id))
                elif intent.kind=='wait':ctx.sim.execute(WaitCommand(ctx.player_id,int(intent.value)))
                elif intent.kind=='vertical':
                    if realtime.paused:continue
                    realtime.resume_for_movement()
                    ctx.sim.execute(VerticalMoveCommand(ctx.player_id,int(intent.value)))
                elif intent.kind=='farm':
                    if intent.value=='till':ctx.sim.execute(TillCommand(ctx.player_id))
                    elif intent.value=='harvest':ctx.sim.execute(HarvestCommand(ctx.player_id))
                    elif _farm_menu(ctx,term,initial=intent.value)==UI_BACK:continue
                else:
                    continue
                last=ctx.sim.log[-1].message if ctx.sim.log else ''
                if ctx.sim.turn-autosave_attempt>=AUTOSAVE_TURNS:
                    saved=_try_save(ctx,term,backup=False);autosave_attempt=ctx.sim.turn
                    last='Autosaved.' if saved else 'Autosave failed. Current changes remain in memory. Options > Save game to retry.'
            except ReturnToWorld:
                continue
            except _LeaveGame as request:
                return request.destination
    finally:
        if hasattr(term,'_live_panels'):term._live_panels=None
        if hasattr(term,'_craft_menu_request'):term._craft_menu_request=None
        # Export bounded in-memory timing percentiles at session exit; local
        # JSONL diagnostics can still be recovered after a Python exception.
        # The player decides whether to package/share any of this information.
        try:
            runtime_profiler=getattr(ctx.sim,'profiler',None)
            if runtime_profiler is not None and runtime_profiler.enabled:
                ctx.sim.debug.event('profile_summary',profile=runtime_profiler.snapshot())
            ctx.sim.debug.event('playtest_session_end',
                                turn=int(ctx.sim.turn),
                                minute=int(ctx.sim.clock.minute))
            ctx.sim.debug.flush()
        except Exception:
            pass
        ctx.sim._checkpoint_after_action=None
        if callable(action_presenter):ctx.sim._action_progress_callback=None
        if callable(instant_presenter):ctx.sim._instant_action_callback=None
        if callable(gathered_presenter):ctx.sim._gathered_callback=None
        if callable(install_combat):install_combat(None)
        if callable(install):install(None)
        if callable(install_time):install_time(None)
        if callable(install_free):
            install_free(None)
            ctx.sim.set_free_movement_enabled(False)
def _make_display_backend():
    import os
    if '--gpu' in sys.argv or os.environ.get('WORLDSEED_UI', '').lower() == 'gpu':
        from worldseed.ui.gpu_terminal import GpuTerminal
        if not GpuTerminal.available():
            raise RuntimeError('OpenGL requires pygame-ce, moderngl and glcontext; install WORLDSEED[gpu]')
        return GpuTerminal()
    force_terminal='--terminal' in sys.argv
    force_window='--window' in sys.argv
    if not force_terminal:
        try:
            from worldseed.ui.pygame_terminal import PygameTerminal
            if PygameTerminal.available():
                return PygameTerminal()
            if force_window:
                raise RuntimeError('pygame-ce is required for --window. Install with: pip install pygame-ce')
        except Exception:
            if force_window:
                raise
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RuntimeError('No graphical backend available and no interactive terminal was detected. Install pygame-ce or run from a terminal.')
    return Terminal()

@native_fault_log()
def main(*, continue_save: str | None = None)->int:
    try:
        term=_make_display_backend()
    except Exception as exc:
        print(f'WORLDSEED display error: {exc}');return 2
    term.enter()
    try:
        while True:
            if continue_save:
                from worldseed.ui.startup import resume_selection
                sel = resume_selection(continue_save)
                continue_save = None  # A failed load or return to title must never loop.
                if sel is None:
                    _view_text(term, box('CONTINUE', ['The selected save is no longer available.'], min(64, term.size()[0]-2)))
                    continue
            else:
                sel=_choose_world(term)
            if sel is None:return 0
            from worldseed.ui import arrival_loading
            graphical=getattr(term,'_animated_loading',False) is True
            started=time.monotonic()
            last_loading_bucket=[-1]
            last_loading_phase=['Starting load']
            def loading_progress(phase,value,detail=''):
                last_loading_phase[0]=str(phase)
                bucket=int(float(value)*100)
                if not graphical and bucket==last_loading_bucket[0] and bucket not in (0,100):return
                last_loading_bucket[0]=bucket
                presenter=getattr(term,'present_loading',None)
                if callable(presenter):
                    if getattr(sel, 'is_new', True):
                        presenter(phase,value,detail)
                    else:
                        presenter(phase,value,detail,subtitle='LOADING WORLD')
                else:
                    width=34;filled=max(0,min(width,int(width*float(value))))
                    bar='['+'#'*filled+'-'*(width-filled)+']'
                    line=arrival_loading.message(getattr(sel,'is_new',True),time.monotonic()-started,value)
                    term.present(f'WORLDSEED\n\n{line}\n\n{bar} {int(float(value)*100)}%')
            loading_progress('Loading WORLDSEED',0.0,'Preparing deterministic seed data')
            def prepare(selection, loader):
                if graphical:
                    # Finish a new character's first checkpoint even if the user
                    # closes the window during generation. Resumes need no write.
                    checkpoint = (lambda live: _save(live,backup=False)) if selection.is_new else None
                    return arrival_loading.load(term,selection,loader,loading_progress,on_close=checkpoint)
                return loader(selection,loading_progress)
            try:ctx=prepare(sel,_load_context)
            except WindowCloseRequested:
                return 0
            except Exception as exc:
                # Frozen builds previously discarded the traceback here, making
                # post-startup world-load regressions impossible to diagnose.
                # Never mutate a failed save or retry implicitly.
                details=[str(exc),'Failed phase: '+last_loading_phase[0]]
                try:
                    report=write_crash_report(
                        'WORLDSEED LOAD FAILED at '+last_loading_phase[0]+'\n'
                        +traceback.format_exc())
                    details.append('Full traceback: '+str(report))
                except Exception:
                    # A read-only or full disk must not hide the original error.
                    pass
                details.append('The save has not been overwritten.')
                _view_text(term,box('LOAD FAILED',details,min(90,term.size()[0]-2)));continue
            # Loading can take long enough for key-repeat events from the startup
            # wizard to remain queued. Discard only pending gameplay key presses
            # at the transition so a stale Esc cannot immediately open PAUSED.
            discard=getattr(term,'discard_pending_input',None)
            if callable(discard):discard()
            try:
                while True:
                    try:
                        # A new character needs a living checkpoint before the first input.
                        if getattr(sel,'is_new',False) and isinstance(ctx,GameContext):
                            if not _try_save(ctx,term,backup=False):
                                outcome='menu'
                                break
                            sel=StartSelection(ctx.db.path,False)
                            if graphical:
                                from worldseed.ui.arrival import play
                                play(term,ctx)
                                if callable(discard):discard()
                        outcome=run_game(ctx,term)
                        break
                    except ReloadCheckpoint as death:
                        path=ctx.db.path
                        if graphical:
                            from worldseed.ui.final_moments import play
                            play(term,ctx.sim)
                        ctx.db.close()
                        loading_progress('Reloading the last save',0.0,str(death))
                        try:
                            ctx=prepare(StartSelection(path,False),lambda s,p:_open_world(s,p,True,reloading=True))
                        except WindowCloseRequested:
                            outcome='quit'
                            break
                        if ctx.entities.get(ctx.player_id,Vitals).hp<=0:
                            _view_text(term,"This save has no living character. Choose an earlier save.")
                            outcome='menu'
                            break
                        if _in_fight(ctx):
                            _view_text(term,'This older checkpoint resumes during combat. Returning to the title so you can choose another save or try again.')
                            outcome='menu'
                            break
                        ctx.sim._message(f'You died. Reloaded your last save. Cause · {death}')
                        if callable(discard):discard()
                    except WindowCloseRequested:
                        if _in_fight(ctx):
                            outcome='quit'
                            break
                        if _try_save(ctx,term):
                            outcome='quit'
                            break
                        # Re-enter the same live context after a failed modal
                        # close; the database must stay open for retry/resume.
            except Exception as exc:
                # Session diagnostics are continuous, so a crash adds the full
                # traceback and state location to the same shareable JSONL log.
                try:
                    ctx.sim.debug.exception(
                        "run_game",exc,turn=int(ctx.sim.turn),minute=int(ctx.sim.clock.minute),
                        position=(ctx.sim.player_pos.x,ctx.sim.player_pos.y,ctx.sim.player_pos.z),
                        world=str(ctx.db.path),
                    )
                except Exception:
                    pass
                report=write_crash_report(
                    f'WORLDSEED {ENGINE_VERSION} crash at {time.ctime()}\n'
                    f'world={ctx.db.path}\nturn={ctx.sim.turn}\n'
                    f'position={ctx.sim.player_pos}\nminute={ctx.sim.clock.minute}\n'
                    f'debug_log={debug_log_path(ctx.sim)}\n\n'
                    +traceback.format_exc(),
                )
                try:
                    _view_text(term,box('WORLDSEED ERROR',[
                        'The current session stopped because of an unexpected error.',
                        f'Crash summary: {report}',
                        f'Session debug log: {debug_log_path(ctx.sim)}',
                        'Send both files with the seed/coordinates when reporting the issue.'
                    ],min(110,term.size()[0]-2)))
                except Exception:
                    pass
                outcome='menu'
            finally:
                ctx.db.close()
            if outcome=='quit':return 0
            # 'menu' simply loops back into the retained terminal main menu.
    except WindowCloseRequested:
        return 0
    finally:
        term.restore()
