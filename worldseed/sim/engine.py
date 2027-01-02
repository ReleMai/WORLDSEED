from __future__ import annotations
from dataclasses import asdict, dataclass, field
from functools import lru_cache, partial
import time
from worldseed.config import MINUTES_PER_ACTION, MOVE_MINUTES, ENGINE_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.core.clock import GameClock
from worldseed.systems import field_perks, craft_projects
from worldseed.core.coords import WorldPos, split_world
from worldseed.core.events import GameEvent, GatheredEvent, MovedEvent, PackReceipt
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory, Position, Vitals
from worldseed.entities.store import EntityStore
from worldseed.sim.commands import *
from worldseed.systems import commissions, encounter, listening, progression, talents, workshop_perks
from worldseed.systems import combat_perks, combat_reactions, hauling, pack_load
from worldseed.sim.timing import should_replay_active_ticks, time_boundaries
from worldseed.systems.state import LivingWorldState, GroundPile, CropPlot, SoilState, pos_key
from worldseed.systems import trauma
from worldseed.systems import skills as player_training
from worldseed.systems.discovery import DiscoveryTiles, DiscoverySet
from worldseed.systems.spatial_index import CreatureSpatialMap, SpatialObjectMap
from worldseed.systems.history import HistorySystem
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.hunting import HuntingSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.ai import NPCSystem
from worldseed.systems.activities import ActivitySystem
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem
from worldseed.systems.npc_home_storage import NPCStorageAccess
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.mining_profession import MiningProfessionSystem
from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.systems.factions import FactionSystem
from worldseed.systems.magic import MagicSystem
from worldseed.systems.combat import CombatSystem
from worldseed.systems.projectiles import ProjectileSystem
from worldseed.systems.test_arena import TestArenaSystem
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.salvaging import SalvagingSystem
from worldseed.systems.building import BuildingSystem
from worldseed.systems.homestead_blueprints import HomesteadBlueprintService
from worldseed.systems.generation import ProceduralSocietyGenerator, MagicGenerator
from worldseed.systems.lod import LODSystem
from worldseed.systems.speciesgen import install_procedural_species
from worldseed.systems.knowledge import KnowledgeSystem
from worldseed.systems.law import LawSystem
from worldseed.systems.family import FamilySystem
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.workplace_logistics import WorkplaceLogisticsSystem
from worldseed.systems.macrohistory import MacroHistorySystem
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.disasters import DisasterSystem
from worldseed.systems.settlements import SettlementLifecycleSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.territory import TerritorySystem
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems import draft_teams
from worldseed.systems.legends import LegendSystem
from worldseed.systems.metallurgy import MetallurgySystem
from worldseed.systems.dungeons import DungeonSystem
from worldseed.systems.civics import CivicsSystem
from worldseed.systems.migration import MigrationSystem
from worldseed.systems.governance import GovernanceSystem
from worldseed.systems.institutions import InstitutionSystem
from worldseed.systems.disease import EpidemiologySystem
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.food import NutritionSystem, CookingSystem, reset_player_diet
from worldseed.systems import metabolism
from worldseed.systems.market_access import can_settle
from worldseed.systems.water_access import WaterAccess, nearby_source, water_access
from worldseed.systems.recovery import advance_vitals, finish_rest, well_fed_hours
from worldseed.systems.recovery import at_pace, STANDING_RECOVERY, WALKING_RECOVERY
from worldseed.systems.processing import ProcessingSystem
from worldseed.systems.fishing import FishingSystem
from worldseed.systems.stealth import StealthSystem
from worldseed.systems import stealth_response
from worldseed.systems.property_intrusion import PhysicalKeySystem, PropertyStorageSystem, PropertySecuritySystem, CasingSystem
from worldseed.systems.interiors import InteriorSystem
from worldseed.world.world import World
from worldseed.world.region_blocks import RegionBlockPlanner, entry_side
from worldseed.debug import SessionDebugLog
from worldseed.profiling import RuntimeProfiler, profiled, runtime_profile_enabled

@dataclass(slots=True)
class TickResult:
    events:list[object]=field(default_factory=list)
    work_completed:bool=False
    work_project:str=''
    queue_consumed:bool=False
    queue_notice:str=''
    reading_notice:str=''
    chat_reply:str=''
    travel:object|None=None
    instant_action:bool=False

class Simulation:
    def __init__(self,world:World,entities:EntityStore,registry:ContentRegistry,turn:int=0,state:LivingWorldState|None=None,world_seed:bytes=b"",resources_system:ResourceSystem|None=None,*,new_wilderness:bool=False,new_settlement:bool=False,workshop_profession:str|None=None)->None:
        self.world=world
        self.entities=entities
        self.registry=registry
        self.turn=turn
        self.log:list[GameEvent]=[]
        self.state=state or LivingWorldState()
        # Legacy saves can have a shield and a formerly one-handed pick.
        # Keep the equipped shield and leave the pick stowed in its inventory.
        if self.state.player_equipment.get("offhand"):
            selected = registry.items.get(self.state.player_readied_weapon or self.state.player_held_tool)
            if selected and selected.two_handed:
                self.state.player_readied_weapon = self.state.player_held_tool = ""
        # Realized creature mutations update a transient local locator. Existing
        # save serialization still reads authoritative CreatureState objects.
        if not isinstance(self.state.creatures, CreatureSpatialMap):
            self.state.creatures=CreatureSpatialMap(self.state.creatures)
        self.state.containers=SpatialObjectMap(self.state.containers)
        # All exterior presentation objects use one authoritative mapping and
        # transient bucket references. Existing content/save dictionaries are
        # converted once here; no renderer read may rebuild the indexes.
        for kind in ("structures", "ground_piles", "carcasses", "graves",
                     "crops", "fires", "fluids", "animal_signs", "animal_homes"):
            mapping=getattr(self.state,kind)
            if not isinstance(mapping,SpatialObjectMap):
                setattr(self.state,kind,SpatialObjectMap(mapping))
        self.seed=world_seed or world.generator.world_seed
        self.profiler=RuntimeProfiler(enabled=runtime_profile_enabled(),max_stages=64)
        self.debug=SessionDebugLog(engine_version=ENGINE_VERSION,world=str(getattr(getattr(world,"delta_source",None),"path","")))
        self.debug.profiler=self.profiler
        self.debug.event("simulation_init",turn=int(turn),clock_minute=int(self.state.clock_minute))
        # One compact authority serves legacy list reads, membership, and exact
        # atlas indexes. Only loading/importing builds indexes over old memory.
        if not isinstance(self.state.discovered_tiles, DiscoveryTiles):
            self.state.discovered_tiles = DiscoveryTiles(self.state.discovered_tiles)
        discovery = self.state.discovered_tiles
        self._discovered_tile_set = DiscoverySet(discovery)
        self._visible_tile_set = set()
        self._discovered_surface_chunks = discovery.surface_chunks
        self._discovered_surface_cells_by_chunk = discovery.surface_cells
        install_procedural_species(self.registry,self.seed)

        self.clock=GameClock(self.state.clock_minute)
        self._last_player_wound_tick_minute=int(self.clock.minute)
        self.history=HistorySystem(self.state)
        self.lod=LODSystem(self.state)
        self.artifacts=ArtifactSystem(self.state,registry,self.seed)
        from worldseed.systems import gear_appearance
        gear_appearance.rebuild(self.state, registry)
        self.metallurgy=MetallurgySystem(self.state,registry,self.seed)
        self.dungeons=DungeonSystem(self.state,registry,self.seed,self.world,self.history)
        self.building=BuildingSystem(self.state,registry)
        self.crafting=CraftingSystem(self.state,registry,self.artifacts,self.metallurgy)
        self.salvaging=SalvagingSystem(self.state,registry)
        pack=self.entities.try_get(self.player_id, Inventory)
        gear_appearance.reconcile_hand(self.state, pack)
        if pack is not None:
            pack.projects=self.state.player_unfinished_crafts
        # Discovery is simulation state, never a renderer side effect. Material
        # types already carried on load are reconciled here once.
        try:self.crafting.sync_discoveries(self.entities.get(self.player_id,Inventory))
        except Exception:pass
        self.resources=resources_system or ResourceSystem(self.state,registry,self.seed,self.world)
        self.fishing=FishingSystem(self.state,registry,self.seed,self.world)
        self.building.attach_resources(self.resources,self.seed)
        self.homestead=HomesteadBlueprintService(self)
        self.building.homestead=self.homestead
        self.nutrition=NutritionSystem(self.state,registry)
        self.food=CookingSystem(self.state,registry,self.nutrition)
        self.processing=ProcessingSystem(self.state,registry,self.building,self.seed)
        self.ecology=EcologySystem(self.state,registry,self.seed,self.world)
        self.economy=EconomySystem(self.state,registry,self.seed,self.history)
        self.metallurgy.industry = self.economy.industry
        self.environment=EnvironmentSystem(self.state,registry,self.seed,self.history,self.world)
        self.economy.weather=self.environment.weather
        self.building.weather=self.environment.weather
        self.hunting=HuntingSystem(self.state,registry,self.seed,self.world,self.environment,self.resources,self.building)
        self.disease=EpidemiologySystem(self.state,registry,self.seed,self.history)
        self.npcs=NPCSystem(self.state,self.seed,self.history,self.world,self.building,self.lod)
        self.npcs.resources=self.resources
        self.disease.npc_index=self.npcs._index_npc
        self.factions=FactionSystem(self.state,self.seed,self.history)
        self.civics=CivicsSystem(self.state,self.seed,self.history)
        self.migration=MigrationSystem(self.state,self.seed,self.history)
        self.migration.npc_index=self.npcs._index_npc
        self.governance=GovernanceSystem(self.state,self.seed,self.history)
        self.institutions=InstitutionSystem(self.state,self.seed,self.history)
        self.knowledge=KnowledgeSystem(self.state,self.seed,self.history)
        from worldseed.systems.reading import prepare_collection
        from worldseed.systems.language import prepare_speakers
        prepare_speakers(self.state)
        prepare_collection(self)
        self.law=LawSystem(self.state,self.seed,self.history)
        self.family=FamilySystem(self.state,self.seed,self.history)
        self.family.npc_index=self.npcs._index_npc
        self.households=HouseholdEconomySystem(self.state,self.seed,registry,self.economy)
        from worldseed.systems.employment import EmploymentSystem
        self.employment = EmploymentSystem(self.economy, self.households, self.migration)
        self.macrohistory=MacroHistorySystem(self.state,self.seed)
        self.magic=MagicSystem(self.state,self.seed,self.history,self.environment)
        self.combat=CombatSystem(self.state,registry,self.seed,self.artifacts)
        self.combat.damage_callback=self._record_damage
        self.projectiles=ProjectileSystem(self.state,registry,self.seed,self.world,self.resources,self.building)
        self.arena=TestArenaSystem(self.state,registry,self.world,self.resources,self.building)
        self.visual_effects:list[dict]=[];self._visual_effect_counter=0
        self.environment.ember_effect = self._emit_visual_effect
        if self.state.player_stealth_mode and self.state.player_hunting_stance=="normal":
            self.state.player_hunting_stance="stalk"
        # Active defense stances are one-exchange runtime intent. Old saves may
        # contain them because the fields are serialized for deterministic
        # roundtrips, but loading a game must not resurrect a stale guard/parry.
        self.state.player_guarding=False;self.state.player_defense_mode="";self.state.player_defense_quality=0;self.state.player_disengage_turn=-1
        self.disasters=DisasterSystem(self.state,self.seed,self.history)
        self.settlement_lifecycle=SettlementLifecycleSystem(self.state,self.seed,self.history)
        self.legends=LegendSystem(self.state,self.seed,self.history)
        self.region_planner=RegionBlockPlanner(world)
        self.settlement_lifecycle.attach_region_planner(self.region_planner)
        self.route_planner=RoutePlanner(world,self.state,self.region_planner)
        self.territory=TerritorySystem(world,self.state,self.region_planner,self.history)
        self.route_planner.attach_territory(self.territory)
        self.economy.attach_route_planner(self.route_planner)
        self.factions.attach_route_planner(self.route_planner)
        self.disasters.attach_transport(self.route_planner,self.region_planner)
        self.npcs.attach_route_planner(self.route_planner)
        self.npcs.attach_territory(self.territory)
        self.settlement_planner=SettlementSkeletonPlanner(world)
        self.settlement_planner.settlements=self.state.settlements
        self.route_planner.ocean.settlement_planner = self.settlement_planner
        self.settlement_physicalization=SettlementPhysicalizationSystem(
            world,registry,self.region_planner,self.settlement_planner,self.route_planner
        )
        # Derived preparation timings only; never held by save or simulation.
        self.settlement_physicalization.profiler=self.profiler
        self.activities=ActivitySystem(self.state,registry,self.settlement_physicalization,self.world)
        self.physical_goods=SettlementPhysicalGoodsSystem(self.state,registry)
        self.mining_profession=MiningProfessionSystem(
            self.state,registry,self.seed,self.world,self.settlement_physicalization,
            self.activities,self.physical_goods,
        )
        self.professions=SettlementProfessionSystem(
            self.state,registry,self.seed,self.world,self.settlement_physicalization,
            self.activities,self.physical_goods,self.resources,
        )
        self.professions.salvaging=self.salvaging
        self.professions.fishing=self.fishing
        self.professions.ecology=self.ecology
        self.npcs.attach_activity_system(self.activities)
        self.npcs.attach_mining_profession(self.mining_profession)
        self.npcs.attach_profession_system(self.professions)
        self.economy.attach_physical_labor_authority(self.mining_profession)
        self.economy.attach_physical_labor_authority(self.professions)
        self.resources.attach_settlement_physicalization(self.settlement_physicalization)
        self.settlement_population=SettlementPopulationBinder(
            self.state,registry,self.seed,self.settlement_physicalization
        )
        self.settlement_population.npc_index=self.npcs._index_npc
        self.family.equipment=self.settlement_population.equipment
        self.employment.moves.npc_system = self.npcs
        self.employment.moves.population_binder = self.settlement_population
        self.building.attach_settlement_physicalization(self.settlement_physicalization)
        self.npcs.attach_settlement_population(
            self.settlement_physicalization,self.settlement_population
        )
        self.npcs.attach_economy(self.economy)
        self.households.attach_physicalization(self.settlement_physicalization)
        self.npcs.attach_households(self.households)
        self.civics.attach_settlement_physicalization(self.settlement_physicalization)
        self.stealth=StealthSystem(
            self.state,self.seed,self.world,self.resources,self.building,
            self.settlement_physicalization,self.environment,
        )
        self.stealth.attach_observer_query(self.npcs.nearby_npcs)
        self.physical_keys=PhysicalKeySystem(self.state,self.seed)
        self.property_storage=PropertyStorageSystem(
            self.state,registry,self.seed,self.settlement_physicalization,self.civics,self.physical_keys
        )
        self.workplace_logistics=WorkplaceLogisticsSystem(self.state,registry,self.seed,self.settlement_physicalization)
        self.economy.attach_workplace_logistics(self.workplace_logistics)
        self.npcs.attach_workplace_logistics(self.workplace_logistics)
        self.property_security=PropertySecuritySystem(
            self.state,registry,self.seed,self.settlement_physicalization,self.civics,self.physical_keys
        )
        self.property_security.homestead=self.homestead
        self.property_security.sim=self
        # Existing completed cabins gain the same stable entrance binding as
        # newly finished cabins; saved lock and interior state is preserved.
        from worldseed.systems.homestead_access import ensure_access
        for site in self.state.homesteads.values():
            if int(site['stage'])==4:ensure_access(self,site)
        self.npcs.attach_property_security(self.property_security)
        self.interiors=InteriorSystem(self)
        self.stealth.attach_interior_system(self.interiors)
        self.activities.attach_interior_system(self.interiors)
        self.settlement_physicalization.attach_interior_state(self.state)
        self.npcs.attach_interior_system(self.interiors)
        self.npcs.outdoor_player = lambda: None if self.interiors.player_presence() else self.player_pos
        self.settlement_population.outdoor_player = self.npcs.outdoor_player
        self.npc_storage=NPCStorageAccess(self.state,self.world,self.settlement_physicalization,self.interiors,self.physical_goods)
        self.npc_commerce=NPCCommerceSystem(self.state,registry,self.economy,self.physical_goods,self.settlement_physicalization,self.npc_storage)
        for system in (self.npcs,self.professions,self.mining_profession):
            system.storage_access=self.npc_storage
            system.commerce=self.npc_commerce
        self.households.storage_access=self.npc_storage
        self.workplace_logistics.storage_access=self.npc_storage
        self.households.commerce=self.npc_commerce
        self.households.active_carrier=lambda npc:self.npcs._tick_managed(npc,self.player_pos)
        from worldseed.systems.settlement_growth import develop_town
        self.settlement_lifecycle.develop = lambda town, minute: develop_town(self, town, minute)
        self.casing=CasingSystem(
            self.state,self.settlement_physicalization,self.civics,self.property_storage,
            self.property_security,
        )
        self.society_gen=ProceduralSocietyGenerator(self.seed,registry,self.region_planner,defer_equipment=True)
        # Runtime locality caches. Expensive region/ecology realization is tied
        # to crossing the corresponding spatial boundary, not to every one-cell
        # movement command. These are reconstruction-only and never persisted.
        self._nearby_region_key=None
        self._nearby_ecology_key=None
        self._nearby_dungeon_key=None
        if not self.state.magic_laws:
            self.state.magic_laws=MagicGenerator(self.seed).laws()
        start=self.player_pos if any(True for _ in entities.query(Position)) else WorldPos(0,0,0)
        self._ensure_nearby_world(start,force=True)
        if new_settlement:
            from worldseed.systems import workshop_start
            if self.state.player_origin == "bandit":
                from worldseed.systems.outlaws import begin
                start=begin(self)
            elif self.state.player_origin in (workshop_start.ORIGIN, workshop_start.POTTER):
                start=workshop_start.begin(self, workshop_profession)
            else:
                from worldseed.systems.town_arrivals import landing as town_landing, learn_local_language
                start=town_landing(self,start)
                self.entities.get(self.player_id,Position).value=start
                if getattr(self.world, "settlement_plan_version", 1) >= 22:
                    self._ensure_nearby_world(start)
                    from worldseed.systems.inn_staff import open_at_generation
                    uid = self.settlement_physicalization.cell_at(start).settlement_id
                    open_at_generation(self, (n for n in self.state.npcs.values()
                                              if n.alive and n.settlement_id == uid
                                              and n.uid not in self.state.interior_actors))
                learn_local_language(self,start)
        if new_wilderness:
            from worldseed.systems import night_start
            if self.state.player_origin == night_start.ORIGIN:
                start = night_start.begin(self,start)
            else:
                from worldseed.systems.wilderness_start import wilderness_start
                start=wilderness_start(self,start)
                self.entities.get(self.player_id,Position).value=start
        self._refresh_combat_candidates()
        if self.interiors.player_presence() is None:
            # Build occupancy once only when loading an old outdoor room position.
            occupied={(n.x,n.y,n.z) for n in self.npcs.nearby_npcs(start, 12)
                      if n.uid not in self.state.interior_actors}
            old_board = self.settlement_physicalization.board_at(start)
            landing=self.settlement_physicalization.displace_shell_position(start,
                lambda pos:(pos.x,pos.y,pos.z) not in occupied and self._prepared_shell_landing(pos))
            if landing is not None and landing!=start:
                self.entities.get(self.player_id,Position).value=landing
                start=landing
                self.state.player_fx=self.state.player_fy=0.5
                self._message('You step beside the town board.' if old_board else
                              'You step outside the building to its accessible frontage.')
            site=self.homestead.at(start)
            if site is not None and int(site['stage'])>=2:
                landing=self.homestead.recovery_landing(site,start)
                if landing is not None:
                    # Repair legacy saves produced by the old unsafe Frame
                    # transition, preferring its doorway and then safe prepared
                    # apron cells. Normal entry/exit still uses the exact door.
                    self.entities.get(self.player_id,Position).value=landing
                    self.state.player_fx=self.state.player_fy=0.5
                    start=landing
                    self._message('You step outside the cabin to safe nearby ground.')
        self.magic.ensure_traditions()
        self.magic.ensure_rituals()
        # Reconstruct current visibility immediately on load. Persistent map
        # memory already exists, but current LOS depends on present weather/time.
        if self.interiors.player_presence() is None:self._discover(start, reward=False)
        else:
            from worldseed.systems.ground_floor import align_actor
            # A saved game may resume in a room without crossing a portal.
            floor = self.interiors.current_plan()
            if floor and not floor.household_supplied and floor.building_id in self.state.properties:
                from worldseed.systems.housing import note_entry
                self.interiors._furnish_prepared((floor,))
                note_entry(self, floor)
            align_actor(self, self.interiors.current_plan(), "player", self.interiors.player_presence())

    @property
    def discovered_tiles_set(self)->DiscoverySet:
        return self._discovered_tile_set

    def _prepared_shell_landing(self,pos:WorldPos)->bool:
        """Load recovery reads prepared local terrain only, never generates it."""
        key,lx,ly=split_world(pos)
        chunk=self.world.cache.peek(key)
        if chunk is None:return False
        terrain=self.registry.terrain(self.registry.terrain_id(chunk.get(lx,ly)))
        if not terrain.passable or 'water' in terrain.tags:return False
        if not self.building.passable(pos,True):return False
        if self.resources.blocks_movement(pos) and not self.settlement_physicalization.clears_natural_feature(pos):return False
        if any(c.hp>0 and (c.x,c.y,c.z)==(pos.x,pos.y,pos.z) for c in self.state.creatures.values()):return False
        return True

    @property
    def visible_tiles_set(self)->set[str]:
        return self._visible_tile_set

    @property
    def discovered_surface_chunks(self)->set[tuple[int,int]]:
        return self._discovered_surface_chunks

    @property
    def discovered_surface_cells_by_chunk(self):
        return self._discovered_surface_cells_by_chunk

    def is_discovered(self,pos:WorldPos)->bool:
        return pos_key(pos.x,pos.y,pos.z) in self._discovered_tile_set

    def _record_discovered_tiles(self,keys:set[str])->None:
        # Preserve direct legacy field assignments by importing them once. Normal
        # movement updates one bitset per touched chunk, never lifetime history.
        if self.state.discovered_tiles is not self._discovered_tile_set.tiles:
            if not isinstance(self.state.discovered_tiles, DiscoveryTiles):
                self.state.discovered_tiles = DiscoveryTiles(self.state.discovered_tiles)
            discovery = self.state.discovered_tiles
            self._discovered_tile_set = DiscoverySet(discovery)
            self._discovered_surface_chunks = discovery.surface_chunks
            self._discovered_surface_cells_by_chunk = discovery.surface_cells
        self._discovered_tile_set.update(keys)

    @property
    def player_id(self)->int:
        ids=list(self.entities.query(Position,Inventory,Vitals));return ids[0] if ids else list(self.entities.query(Position,Inventory))[0]
    @property
    def player_pos(self)->WorldPos:return self.entities.get(self.player_id,Position).value

    def player_attribute(self,key:str,default:int=5)->int:
        from worldseed.systems.pack_load import effective_attribute
        return effective_attribute(self.state,key,default)

    def player_skill(self,key:str)->int:
        return talents.effective(self.state, key)

    def has_talent(self,key:str)->bool:
        return key in self.state.player_talents

    def _emit_visual_effect(self,kind:str,source:WorldPos,target:WorldPos,**meta)->None:
        self._visual_effect_counter+=1
        self.visual_effects.append({
            "uid":self._visual_effect_counter,"kind":str(kind),"turn":self.turn,
            "source":(source.x,source.y,source.z),"target":(target.x,target.y,target.z),**meta,
        })
        if len(self.visual_effects)>24:del self.visual_effects[:-24]

    def _refresh_combat_candidates(self)->None:
        """Rebuild transient encounter locality on simulation paths only."""
        p=self.player_pos
        creatures=self.state.creatures
        lookup=getattr(creatures,"near_rect",None)
        nearby=(lookup(p.x-42,p.y-32,p.x+42,p.y+32,p.z)
                if callable(lookup) else creatures.values())
        self._combat_actor_ids=tuple(
            c.uid for c in nearby if c.hp>0 and c.z==p.z
            and abs(c.x-p.x)<=42 and abs(c.y-p.y)<=32
        )

    def combat_active(self)->bool:
        """Read hostile intent without advancing AI, terrain or game time.

        The nearby actor IDs are reconstructed by simulation updates. Reading
        this from a HUD never scans the world's population or generates tiles.
        Encounter state derives from the saved animal intent, so reloading a
        threatened game retains the pause without a separate combat ledger.
        """
        if getattr(self,'interiors',None) and self.interiors.player_presence() is not None:return False
        p=self.player_pos
        if getattr(self.state,'tactical_foe','') and encounter.named_foe(self):return True
        ids=getattr(self,'_combat_actor_ids',self.state.creatures)
        for uid in ids:
            c=self.state.creatures.get(uid)
            if c is None or c.hp<=0 or c.domestic or c.z!=p.z:continue
            if abs(c.x-p.x)>42 or abs(c.y-p.y)>32:continue
            if encounter.hostile(self,c):return True
        return False

    @profiled('simulation.command')
    def execute(self,command:object)->TickResult:
        # Keep the raw message intact for callers. Only annotate a new entry
        # in the transient Chronicle. Queue steps run their own inner command.
        before=self.state.player_experience
        verb=type(command).__name__
        before_needs = None
        if verb in ("EatCommand","EatMealCommand","DrinkCommand","UseInteriorFurnitureCommand"):
            vit=self.entities.try_get(self.player_id,Vitals)
            if vit:
                before_needs=(vit.hunger,vit.thirst)
        receipt = getattr(self,"_gathered_callback",None)
        exchange = verb in ("BuyCommand","SellCommand","CaravanTradeCommand","HarborTradeCommand") or (
            verb=="ConverseCommand" and command.subject in ("buy","sell"))
        item = "core:copper_coin" if exchange else command.item_id if verb=="DropCommand" else ""
        pack = self.entities.try_get(self.player_id,Inventory) if receipt and item else None
        held = pack.count(item) if pack else 0
        log=getattr(self,'log',None)
        previous=log[-1] if log else None
        materials = None
        if getattr(self.state, "meal_grades", {}).get("player"):
            from worldseed.systems import meal_quality
            carried = self.entities.try_get(self.player_id, Inventory)
            if carried:
                materials = meal_quality.carried_materials(self.state, carried)
        # Compound jobs finish adjusting the queue after their inner action.
        # Never save the half-committed state in between those two steps.
        checkpoint = getattr(self, "_checkpoint_after_action", None)
        if checkpoint:
            self._checkpoint_after_action = None
        try:
            result=Simulation._execute_command(self,command)
        finally:
            if checkpoint:
                self._checkpoint_after_action = checkpoint
        if materials:
            meal_quality.retire_spent_materials(self.state, carried, materials)
        if getattr(self.state, "player_stolen_goods", {}).get("player"):
            from worldseed.systems.stolen_goods import reconcile
            reconcile(self.state, self.entities.get(self.player_id, Inventory))
        if getattr(self.state, "player_hand_artifact", ""):
            from worldseed.systems.gear_appearance import reconcile_hand
            reconcile_hand(self.state, self.entities.try_get(self.player_id, Inventory))
        if before_needs:
            from worldseed.systems.moodlets import aftermath
            aftermath(self,command,before_needs)
        if pack and (delta:=pack.count(item)-held):
            receipt(command,(GatheredEvent(self.player_id,self.player_pos,item,delta),))
        if verb=="GatherCommand" and any(isinstance(e,GatheredEvent) for e in result.events):
            from worldseed.systems.moodlets import remember
            if any(any(k in e.item_id.partition(":")[2].split("_") for k in ("clay","ore","coal","peat")) for e in result.events if isinstance(e,GatheredEvent)):
                remember(self.state,"grime",self.clock.minute)
        gained=self.state.player_experience-before
        event=log[-1] if log else None
        if (gained>0 and event is not previous and isinstance(event,GameEvent)
                and not isinstance(command,(WorkQueueCommand,SalvageAllCommand))):
            log[-1]=GameEvent(event.turn,event.message,gained)
        if gained>0 and not isinstance(command,(WorkQueueCommand,SalvageAllCommand)):
            progression.announce(self,before,preserve_result=event is not previous)
        if checkpoint:
            checkpoint()
        if result.instant_action:
            present = getattr(self, '_instant_action_callback', None)
            if callable(present):
                present(self, command)
        # A queue step forwards the inner command's events after it already notified the HUD.
        if (result.events and not isinstance(command, WorkQueueCommand)
                and (notify := getattr(self, '_gathered_callback', None))):
            received = tuple(e for e in result.events if isinstance(e, GatheredEvent)
                             and e.entity_id == self.player_id and e.amount > 0)
            if received:
                notify(command, received)
        return result

    def _execute_command(self,command:object)->TickResult:
        command_started=time.perf_counter()
        self.debug.event(
            "command_start",command=type(command).__name__,turn=int(self.turn),
            minute=int(self.clock.minute),position=(self.player_pos.x,self.player_pos.y,self.player_pos.z),
        )
        result=TickResult()
        if (getattr(self.state,"smith_work",{}).get("stage") in ("carry","crucible") and
                getattr(command,"actor",None)==self.player_id and not isinstance(command,(
                SmithCommand,MoveCommand,WaitCommand,EnterInteriorCommand,ExitInteriorCommand,
                UseInteriorStairsCommand,VerticalMoveCommand,InvestigateFurnitureCommand))):
            result.chat_reply="Both hands hold the smithing tongs. Set the load down at its station first."
            self._message(result.chat_reply)
            return result
        if (getattr(command, "actor", None) is not None
                and command.actor == getattr(self, "player_id", None)
                and hauling.blocked(self.state, command, self.registry)):
            self._message("Both hands are occupied. Lower your load or park the cart first.")
            return result
        if isinstance(command,HexTravelCommand):
            from worldseed.systems import hex_travel
            result.travel=hex_travel.run(self,command,result)
            self._message(result.travel.message)
            return result
        if isinstance(command,SalvageAllCommand):
            from worldseed.systems.recovery_work import run_all
            self._message(run_all(self, command, result))
            return result
        if isinstance(command,WorkQueueCommand):
            from worldseed.systems.work_queue import handle_queue
            result.queue_notice=handle_queue(self,command,result)
            if result.queue_notice:self._message(result.queue_notice)
            return result
        if getattr(self.state, "player_wounds", ()) and not isinstance(command, (
                WaitCommand, RestCommand, ArenaClearCommand, ArenaPresetCommand, ArenaSetStatCommand)):
            remaining = trauma.blackout(self.state.player_wounds, self.clock.minute)
            if remaining:
                self._message(f"Unconscious. Wait {remaining} game minutes to regain control.")
                return result
        if isinstance(command,(StartSalvageCommand,StartSalvageGameCommand,SalvageActionCommand,QuickSalvageCommand,SalvagePerkCommand,ResetSalvagePerksCommand,ResearchSalvageDossierCommand,
                               CollectWaterCommand,DrinkCommand,CookMealCommand,EatCommand,EatMealCommand,RestCommand,
                               CraftCommand,ComponentCraftCommand,DiscoveryPotCommand,TillCommand,IrrigateCommand,PlantCommand,HarvestCommand,FertilizeCommand,
                               DigChannelCommand,FillChannelCommand,WeedCommand,TrapVerminCommand,
                               PickupCommand,DropCommand,HarborTradeCommand,CaravanTradeCommand,AskCaravanCommand,FreightOrderCommand,
                               AskHomeCommand,ConverseCommand,InvestigateFurnitureCommand,ReadBookCommand,ExamineSignCommand,
                               PlaceBlueprintCommand,DepositBlueprintCommand,AdvanceBlueprintCommand,
                               CancelBlueprintCommand,ExtendHouseCommand,FurnishHomeCommand)):
            if type(command.actor) is not int or command.actor != self.player_id:
                self._message('Only the player may use these commands.');return result
        if isinstance(command, (SpendAttributeCommand, SpendTalentCommand)):
            if type(command.actor) is int and command.actor == self.player_id:
                self._message(progression.spend(self.state, command, crafting=self.crafting))
            return result
        if getattr(command, "book_uid", "") and not isinstance(command, ReadBookCommand):
            from worldseed.systems.reading import valid_transfer
            if not valid_transfer(self, command):
                self._message("That copy is no longer available.")
                return result
        # Interior coordinates never fall through to commands at the outdoor anchor.
        indoor=getattr(self,'interiors',None) is not None and self.interiors.player_presence() is not None
        if isinstance(command,ShipCommand):
            from worldseed.systems import ship_deck
            if type(command.actor) is not int or command.actor != self.player_id:
                self._message("Only the player can take deck duties.")
                return result
            result.chat_reply, duration = ship_deck.execute(self, command)
            self._message(result.chat_reply)
            if not duration:
                return result
            command = WaitCommand(self.player_id, duration)
        if isinstance(command,ExamineSignCommand) and not command.paper_uid:
            from worldseed.systems.language_signs import examine
            result.reading_notice=examine(self,command)
            self._message(" · ".join(result.reading_notice.splitlines()))
            return result
        if isinstance(command,ProtectStackCommand):
            from worldseed.systems.quick_equipment import protect
            if command.actor == self.player_id:
                self._message(protect(self.state,self.entities.get(self.player_id,Inventory),self.registry,command.item_id))
            return result
        if isinstance(command,DropCommand) and command.item_id in self.state.protected_stacks:
            self._message("Protected stack. Unlock it in your pack first.")
            return result
        if isinstance(command,BindQuickSlotCommand):
            from worldseed.systems.quick_equipment import bind
            if command.actor == self.player_id:
                inv = self.entities.get(self.player_id, Inventory)
                self._message(bind(self.state, inv, self.registry, command.key, command.item_id))
            return result
        if isinstance(command,ConverseCommand):
            from worldseed.systems.conversation import converse
            result.chat_reply=converse(self,command)
            self._message(result.chat_reply)
            return result
        if isinstance(command,AskHomeCommand):
            from worldseed.systems.housing import ask_home
            self._message(ask_home(self, command.npc_uid))
            return result
        if isinstance(command,InvestigateFurnitureCommand):
            from worldseed.systems.housing import investigate
            self._message(investigate(self, command.furniture_uid))
            return result
        if isinstance(command,AskCaravanCommand):
            from worldseed.systems.caravan_questions import ask_leader
            self._message("Step outside to speak to the caravan leader." if indoor else
                          ask_leader(self,command.uid,command.topic))
            return result
        if isinstance(command,FreightOrderCommand):
            from worldseed.systems.caravan_customer import execute
            self._message("Step outside to reach the freight counter." if indoor else execute(self,command))
            return result
        if isinstance(command,CaravanTradeCommand):
            from worldseed.systems.caravan_trade import trade_caravan
            if indoor:
                self._message("Step outside to trade with the caravan.")
            else:
                self._message(trade_caravan(self,command.uid,command.item_id,
                                            command.quantity,command.buy,command.unit_price))
            return result
        if isinstance(command,EnterInteriorCommand):
            self._message(self.interiors.enter(command.door_uid));return result
        if isinstance(command,ExitInteriorCommand):
            self._message(self.interiors.exit());return result
        if isinstance(command,UseInteriorStairsCommand):
            self._message(self.interiors.use_stairs(command.stair_uid));return result
        if isinstance(command,SmithCommand):
            from worldseed.systems import smithing
            result.chat_reply,duration=smithing.operate(self,command)
            if duration:
                self.turn+=1
                self._advance_time(duration)
                self._post_action()
            if result.chat_reply:
                self._message(result.chat_reply)
            return result
        if isinstance(command,UseInteriorFurnitureCommand) and command.action in ("throw","fire","collect"):
            from worldseed.systems import pottery
            result.chat_reply, duration = pottery.operate(self,command)
            if duration:
                self.turn += 1
                self._advance_time(duration)
                self._post_action()
            self._message(result.chat_reply)
            return result
        if indoor:
            if isinstance(command,MoveCommand):
                message=self.interiors.move_player(command.dx,command.dy,step=round(180*pack_load.current(self).pace))
                if message:self._message(message)
                return result
            if isinstance(command,MoveFurnitureCommand):
                self._message(self.interiors.rearrange(command.furniture_uid,command.x,command.y));return result
            if isinstance(command,UseInteriorFurnitureCommand):
                if command.action=="wash":
                    from worldseed.systems.washbasin import wash
                    self._message(wash(self.interiors,command.furniture_uid))
                    return result
                message=self.interiors.interact(command.furniture_uid)
                if self.interiors.container_for_furniture(command.furniture_uid) is not None:
                    from worldseed.systems.housing import investigate
                    investigate(self,command.furniture_uid)
                self._message(message)
                if message.startswith('You rest on'):
                    self.turn+=1
                    progress=getattr(self,'_action_progress_callback',None)
                    if callable(progress):
                        progress(command,30,self._advance_time)
                    else:
                        self._advance_time(30)
                    self._post_action()
                    self._sleep_count = getattr(self, "_sleep_count", 0) + 1
                return result
            if isinstance(command,DropCommand):
                inv=self.entities.get(command.actor,Inventory);amount=max(1,int(command.amount))
                from worldseed.systems.artifacts import available_inventory_quantity
                if amount <= available_inventory_quantity(self.state,inv,command.item_id) and inv.remove(command.item_id,amount):
                    pile,owner=pack_load.floor_pile(self)
                    pile.items[command.item_id]=pile.items.get(command.item_id,0)+amount
                    from worldseed.systems.artifacts import transfer_inventory_metadata
                    transfer_inventory_metadata(self.state,self.registry,{command.item_id:amount},'player',owner,self.clock.minute,'Dropped indoors',book_uid=command.book_uid)
                    self._message('You drop the items on the interior floor.')
                else:self._message('You do not carry that many items.')
                return result
            if isinstance(command,PickupCommand):
                from worldseed.systems.artifacts import transfer_inventory_metadata
                from worldseed.systems.interiors import reachable_floor_piles
                plan=self.interiors.current_plan();a=self.interiors.player_presence();inv=self.entities.get(command.actor,Inventory)
                collected=0
                overflow=False
                for pile in reachable_floor_piles(plan,a,command.interior_pile_uid):
                    available={item:n for item,n in pile.items.items()
                           if n>0 and (not command.item_id or item==command.item_id)}
                    taken=pack_load.fitting(self,available,inv)
                    overflow |= taken != available
                    if not taken:continue
                    for item,amount in taken.items():
                        inv.add(item,amount)
                        pile.items[item]-=amount
                        if not pile.items[item]:del pile.items[item]
                        collected+=amount
                    transfer_inventory_metadata(self.state,self.registry,taken,f'{plan.uid}:pile:{pile.uid}','player',self.clock.minute,'Picked up indoors',
                                                received=PackReceipt(result.events,command.actor,self.player_pos))
                    if not pile.items:plan.piles.remove(pile)
                # Indoor pickup returns before the usual post-command inventory sync.
                if collected:
                    result.instant_action = True
                    self.crafting.sync_discoveries(inv)
                self._message('Too heavy · items that would exceed your limit remain on the floor.' if overflow
                              else 'You collect nearby items from the interior floor.' if collected
                              else 'No matching floor items are within reach.')
                return result
            indoor_resolution = isinstance(command,TacticalCommand) and command.verb in (
                "finish", "plunder", "press", "release", "loot_body", "strike", "sneak", "restrain", "capture", "surrender", "parley")
            if not indoor_resolution and not isinstance(command,(WaitCommand,RestCommand,EatCommand,EatMealCommand,DrinkCommand,CookMealCommand,EquipCommand,
                                       UnequipCommand,TreatWoundCommand,TreatDiseaseCommand,ReadBookCommand,FurnishHomeCommand,
                                       SetHuntingStanceCommand,ReadyWeaponCommand,ClearReadyWeaponCommand,
                                       CraftCommand,DiscoveryPotCommand,ComponentCraftCommand,StartSalvageCommand,StartSalvageGameCommand,SalvageActionCommand,QuickSalvageCommand,SalvagePerkCommand,ResetSalvagePerksCommand,ResearchSalvageDossierCommand,StoreCommand,TakeFromContainerCommand,
                                       StealContainerCommand,LockpickContainerCommand,LockpickCellCommand,SetContainerLockCommand,
                                       IntroduceNPCCommand,LessonCommand,CompanionCommand,MartialLessonCommand,PlayerJobCommand,CommissionCommand,FrontierCommand,ProcessCarcassCommand)):
                self._message('That outdoor action is unavailable inside. Right-click an interior object.');return result
        elif isinstance(command,(MoveFurnitureCommand,UseInteriorFurnitureCommand,FurnishHomeCommand)):
            self._message('Enter a building before using interior furniture.');return result
        if not indoor and getattr(command,'container_uid',''):
            target=next((c for c in self.state.containers.values() if c.uid==command.container_uid),None)
            if target is not None and (target.interior_space_id or self.settlement_physicalization.shell_blocks(WorldPos(target.x,target.y,target.z))):
                self._message('That storage is inside a separate building space.');return result
        if isinstance(command,(ArenaSpawnItemCommand,ArenaSpawnCreatureCommand,ArenaSetStatCommand,ArenaInjuryCommand,ArenaPresetCommand,ArenaClearCommand,ArenaIncomingHitCommand)):
            # Developer arena commands deliberately bypass world time, ecology
            # ticks, and crafting discovery so practice cannot reveal recipes or
            # perturb unrelated simulation systems.
            self._arena_command(command)
            self._refresh_combat_candidates()
            return result
        if isinstance(command,(TillCommand,IrrigateCommand,PlantCommand,HarvestCommand,FertilizeCommand,
                               DigChannelCommand,FillChannelCommand,WeedCommand,TrapVerminCommand)):
            from worldseed.systems.land_titles import player_work_allowed
            if not isinstance(command, HarvestCommand) and not player_work_allowed(self, self.player_pos):
                self._message("This field is privately owned. Ask about land in town.")
                return result
            if (isinstance(command,(TillCommand,PlantCommand,FertilizeCommand))
                    and pos_key(self.player_pos.x,self.player_pos.y,self.player_pos.z) in self.state.channels):
                self._message("Backfill this channel before working the soil.")
                return result
        combat_before=self.combat_active()
        effects_before=getattr(self,'_visual_effect_counter',0)
        free_interaction=isinstance(command,(TalkCommand,IntroduceNPCCommand,StartCasingCommand,StopCasingCommand))
        quick_loot=False
        if combat_before and isinstance(command,ProcessCarcassCommand) and command.action in ('recover','salvage'):
            from worldseed.systems.remains import reachable
            quick_loot=reachable(self,self.state.carcasses.get(command.carcass_uid))
        if combat_before and not quick_loot and not free_interaction and not isinstance(command,(
            MoveCommand,VerticalMoveCommand,WaitCommand,AttackCommand,RangedAttackCommand,TacticalCommand,
            ReadyWeaponCommand,ClearReadyWeaponCommand,AimCommand,SetHuntingStanceCommand,
            GuardCommand,DodgeCommand,ParryCommand,BraceCommand,ShieldBashCommand,DisengageCommand,
            PickupCommand,DropCommand,EatCommand,EatMealCommand,DrinkCommand,EquipCommand,
            UnequipCommand,TreatWoundCommand,TreatDiseaseCommand,ToggleStealthCommand,CastMagicCommand,
            UseCrossingCommand,
        )):
            self._message('Combat is paused. Resolve the threat before resting or starting longer work.')
            return result
        minutes=MINUTES_PER_ACTION
        if isinstance(command,MoveCommand):
            # The final successful step can exhaust the team. Time the step
            # at departure pace and let _move explain a blocked team.
            pace = hauling.speed(self.state, self.registry)
            if command.actor == self.player_id:
                pace *= pack_load.current(self).pace
            self._move(command,result)
            if not pace:
                return result
            stance=str(getattr(self.state,"player_hunting_stance","normal"))
            minutes=round(MOVE_MINUTES*(2 if stance=="stalk" else 1)/pace)
        elif isinstance(command,CargoCommand):
            minutes, message = hauling.operate(self, command)
            self._message(message)
            if not minutes:
                return result
        elif isinstance(command,VerticalMoveCommand):self._vertical(command,result)
        elif isinstance(command,GatherCommand):minutes,source,outputs=self._gather(command)
        elif isinstance(command,FishingCommand):minutes=self._fish(command,result)
        elif isinstance(command,HarborTradeCommand):
            from worldseed.systems.harbor import trade
            minutes, message = trade(self, command)
            self._message(message)
            if not minutes:
                return result
        elif isinstance(command,ExcavateShaftCommand):minutes=self._excavate_shaft(command)
        elif isinstance(command,SurveyMineCommand):
            from worldseed.systems.mine_survey import sound
            ok,message=sound(self)
            self._message(message)
            minutes=10 if ok else 0
        elif isinstance(command,MinePumpCommand):
            from worldseed.systems.mine_pumps import operate
            minutes, message = operate(self, command)
            self._message(message)
            if not minutes:
                return result
        elif isinstance(command,BailShaftCommand):
            from worldseed.systems.mine_water import bail
            ok,message=bail(self,self.entities.get(command.actor,Inventory))
            self._message(message)
            minutes=15 if ok else 0
        elif isinstance(command,WaitCommand):
            minutes=1 if combat_before else max(MINUTES_PER_ACTION,command.minutes)
            if combat_before:
                rest=self.entities.get(self.player_id,Vitals)
                rest.stamina=min(100,rest.stamina+8)
            self._message("You wait one combat tick." if combat_before else f"You wait {minutes} minutes.")
        elif isinstance(command,CraftCommand):minutes=self._craft(command,result)
        elif isinstance(command,StartSalvageCommand):minutes=self._start_salvage(command)
        elif isinstance(command,StartSalvageGameCommand):
            ok,msg,minutes=self.salvaging.begin_game(command.item_id,self.entities.get(command.actor,Inventory),self.seed,self.clock.minute,book_uid=command.book_uid)
            self._message(msg)
            if not ok:minutes=0
        elif isinstance(command,SalvagePerkCommand):
            ok,msg=self.salvaging.buy_perk(command.perk_id);self._message(msg);minutes=0
        elif isinstance(command,ResetSalvagePerksCommand):
            ok,msg=self.salvaging.reset_perks();self._message(msg);minutes=0
        elif isinstance(command,ResearchSalvageDossierCommand):
            ok,msg=self.salvaging.claim_dossier(command.station_id,self._player_station_ids())
            self._message(msg);minutes=10 if ok else 0
        elif isinstance(command,SalvageActionCommand):minutes=self._salvage_action(command)
        elif isinstance(command,QuickSalvageCommand):
            minutes=self._quick_salvage(command)
            result.work_completed=minutes>0
        elif isinstance(command,ComponentCraftCommand):minutes=self._component_craft(command,result)
        elif isinstance(command,ExperimentRecipeCommand):minutes=self._experiment_recipe(command)
        elif isinstance(command,DiscoveryPotCommand):
            minutes=self._discovery_pot(command, PackReceipt(result.events, command.actor, self.player_pos))
        elif isinstance(command,PlaceBlueprintCommand):
            from worldseed.systems import ports
            if command.style_id == ports.STYLE:
                minutes,msg = ports.construct(self,command)
                self._message(msg)
                if not minutes:return result
                result.work_completed = True
            else:
                ok,msg=self.homestead.place(command.style_id,command.x,command.y,command.orientation,command.rooms)
                self._message(msg)
                if not ok:return result
        elif isinstance(command,ExtendHouseCommand):
            ok,msg=self.homestead.extend(command.uid,command.rooms)
            self._message(msg)
            if not ok:return result
        elif isinstance(command,FurnishHomeCommand):
            from worldseed.systems.home_furnishings import install
            ok,msg=install(self,command)
            self._message(msg)
            if not ok:return result
            minutes=field_perks.build_time(self.state,self._work_minutes(self._construction_duration(12)),{"fit"})
            player_training.practice(self,"construction",4)
        elif isinstance(command,DepositBlueprintCommand):
            ok,msg=self.homestead.deposit(command.uid,command.item_id,command.amount,self.entities.get(command.actor,Inventory))
            self._message(msg)
        elif isinstance(command,AdvanceBlueprintCommand):
            ok,msg=self.homestead.advance(command.uid)
            if not ok:
                self._message(msg);return result
            minutes=field_perks.build_time(self.state,self._work_minutes(self._construction_duration(35)),{"plans"})
            player_training.practice(self,"construction",6)
            self._message(msg+(f" Construction time: {minutes} game minutes." if ok else ""))
        elif isinstance(command,CancelBlueprintCommand):
            ok,msg=self.homestead.cancel(command.uid,self.entities.get(command.actor,Inventory));self._message(msg)
        elif isinstance(command,CharcoalCommand):
            from worldseed.systems.charcoal import tend
            result.chat_reply,minutes=tend(self,command)
            self._message(result.chat_reply)
            if not minutes:return result
        elif isinstance(command,TendFireCommand):
            from worldseed.systems.hearth import tend
            ok,msg=tend(self,command)
            self._message(msg)
            if not ok:return result
            minutes=1
        elif isinstance(command,BuildCommand):minutes=self._build(command)
        elif isinstance(command,DismantleCommand):self._dismantle(command)
        elif isinstance(command,PickupCommand):self._pickup(command,result);minutes=0
        elif isinstance(command,DropCommand):self._drop(command)
        elif isinstance(command,EatCommand):
            if not self._eat(command):return result
        elif isinstance(command,EatMealCommand):
            if not self._eat_meal(command):return result
        elif isinstance(command,YardSupplyCommand):
            from worldseed.systems import yard_work
            minutes, message = yard_work.use(self,command)
            self._message(message)
        elif isinstance(command,DrinkCommand):minutes=self._drink(command)
        elif isinstance(command,CollectWaterCommand):
            minutes=self._collect_water(command)
            if minutes:
                result.events.append(GatheredEvent(command.actor,command.target or self.player_pos,'core:clean_water',1))
        elif isinstance(command,CookMealCommand):minutes=self._cook(command)
        elif isinstance(command,ProcessCarcassCommand):
            minutes=self._process_carcass(command,PackReceipt(result.events,command.actor,self.player_pos))
            if not minutes:return result
        elif isinstance(command,StartProcessingCommand):minutes=self._start_processing(command)
        elif isinstance(command,RestCommand):minutes=self._rest(command)
        elif isinstance(command,RangedAttackCommand):minutes=self._ranged_attack(command)
        elif isinstance(command,(ReadyWeaponCommand,ClearReadyWeaponCommand)):
            from worldseed.systems.gear_slots import in_hand
            held=in_hand(self.state),self.state.player_hand_artifact,self.state.player_arrow
            minutes=self._ready_weapon(command) if isinstance(command,ReadyWeaponCommand) else self._clear_ready_weapon(command)
            if not minutes:return result
            result.instant_action=held!=(in_hand(self.state),self.state.player_hand_artifact,self.state.player_arrow)
        elif isinstance(command,AimCommand):minutes=self._aim(command)
        elif isinstance(command,SetHuntingStanceCommand):minutes=self._set_hunting_stance(command)
        elif isinstance(command,SearchAnimalHomeCommand):minutes=self._search_animal_home(command)
        elif isinstance(command,GuardCommand):minutes=self._guard(command)
        elif isinstance(command,DodgeCommand):minutes=self._dodge(command)
        elif isinstance(command,ParryCommand):minutes=self._parry(command)
        elif isinstance(command,BraceCommand):minutes=self._brace(command)
        elif isinstance(command,ShieldBashCommand):minutes=self._shield_bash(command)
        elif isinstance(command,DisengageCommand):minutes=self._disengage(command)
        elif isinstance(command,(DigChannelCommand,FillChannelCommand)):
            from worldseed.systems.irrigation import dig
            filling = isinstance(command, FillChannelCommand)
            ok, notice = dig(self, fill=filling)
            self._message(notice)
            if not ok: return result
            minutes=self._work_minutes(8 if filling else 20,skill="farming",tool_qualities=("till",))
            player_training.practice(self,"soilcraft",3)
        elif isinstance(command,(WeedCommand,TrapVerminCommand)):
            from worldseed.systems.cultivation import clear_bed
            pos = self.player_pos
            plot = self.state.crops.get(pos_key(pos.x,pos.y,pos.z))
            weeding = isinstance(command, WeedCommand)
            if not plot or not clear_bed(plot, "weed" if weeding else "trap"):
                self._message("No weeds to pull here." if weeding else "No vermin to clear here.")
                return result
            self._message("You pull weeds from the crop." if weeding else "You clear vermin from the bed.")
            minutes=self._work_minutes(8 if weeding else 12,skill="farming")
        elif isinstance(command,TillCommand):
            if not self.till(): return result
            minutes=self._work_minutes(10,skill="farming",tool_qualities=("till",))
            minutes=max(1,minutes*(100-2*player_training.bonus(self,"soilcraft"))//100)
            player_training.practice(self,"soilcraft",3)
        elif isinstance(command,IrrigateCommand):
            if not self.irrigate(): return result
            minutes=self._work_minutes(10,skill="farming")
        elif isinstance(command,PlantCommand):
            if not self._plant(command): return result
            minutes=self._work_minutes(MINUTES_PER_ACTION,skill="farming")
        elif isinstance(command,HarvestCommand):
            if not self._harvest(command,result): return result
            minutes=self._work_minutes(MINUTES_PER_ACTION,skill="farming")
        elif isinstance(command,TacticalCommand):
            minutes=encounter.commit(self,command,result)
            if isinstance(minutes,str):
                self._message(minutes)
                return result
        elif isinstance(command,AttackCommand):self._attack(command);minutes=1
        elif isinstance(command,ExperimentMagicCommand):
            known = len(self.state.player_knowledge)
            self._message(self.magic.experiment(command.source, command.form,
                          self.entities.get(command.actor, Inventory),
                          self.entities.get(command.actor, Vitals), self.clock.minute))
            if len(self.state.player_knowledge) > known:
                player_training.practice(self, "arcana", 10)
        elif isinstance(command,CastMagicCommand):
            pos=self.entities.get(command.actor,Position).value;tags=set(self.world.tile_at(pos).terrain.tags)
            msg,effects=self.magic.cast(command.law_uid,self.entities.get(command.actor,Vitals),pos,self.clock.minute,self.entities.get(command.actor,Inventory),tags);self._message(msg)
            if effects:player_training.practice(self,"arcana",4)
            if effects.get("form")=="project":self._magic_project(effects)
            elif effects.get("form")=="reveal":self._magic_reveal(effects)
            elif effects.get("form")=="shape":self._magic_shape(effects)
        elif isinstance(command,RitualCommand):
            from worldseed.systems import ritual_site
            pos=self.player_pos
            near,participants=ritual_site.context(self,pos)
            msg,effects,duration=self.magic.perform_ritual(command.ritual_uid,self.entities.get(command.actor,Inventory),self.entities.get(command.actor,Vitals),pos,self.clock.minute,near,participants);self._message(msg)
            if effects:
                ritual_site.apply(self,effects,pos)
                minutes=ritual_site.minutes(self,duration)
                player_training.practice(self,"arcana",7)
        elif isinstance(command,BuyCommand):self._buy(command)
        elif isinstance(command,SellCommand):self._sell(command)
        elif isinstance(command,FrontierCommand):
            from worldseed.systems.frontier_actions import resolve
            if command.actor == self.player_id:
                result.chat_reply = resolve(self, command.uid, command.action,
                                            received=PackReceipt(result.events, command.actor, self.player_pos))
            else:
                result.chat_reply = "Invalid actor."
            self._message(result.chat_reply)
            return result
        elif isinstance(command, PlayerJobCommand):
            from worldseed.systems import player_employment
            pending_shift, message = player_employment.begin(self, command)
            if not pending_shift:
                self._message(message)
                return result
            minutes = 60
        elif isinstance(command,CommissionCommand):
            self._message(commissions.handle(self, command))
            return result
        elif isinstance(command,BarterCommand):self._barter(command)
        elif isinstance(command,StealMarketCommand):
            self._steal_market(command)
            if command.via_minigame:
                minutes=0
        elif isinstance(command,StealContainerCommand):
            self._steal_container(command, PackReceipt(result.events, command.actor, self.player_pos))
            minutes=0
        elif isinstance(command,(LockpickCellCommand,LockpickBarrierCommand)):
            from worldseed.systems.lockpicking import special
            result.chat_reply,minutes=special(self,command)
            self._message(result.chat_reply)
            if not minutes:return result
        elif isinstance(command,LockpickDoorCommand):minutes=self._lockpick_door(command)
        elif isinstance(command,LockpickContainerCommand):minutes=self._lockpick_container(command)
        elif isinstance(command,SetDoorLockCommand):minutes=self._set_door_lock(command)
        elif isinstance(command,SetContainerLockCommand):minutes=self._set_container_lock(command)
        elif isinstance(command,TransferKeyCommand):minutes=self._transfer_key(command)
        elif isinstance(command,DuplicateKeyCommand):minutes=self._duplicate_key(command)
        elif isinstance(command,ForceDoorCommand):minutes=self._force_door(command)
        elif isinstance(command,ToggleStealthCommand):self._toggle_stealth(command);minutes=0
        elif isinstance(command,StartCasingCommand):self._start_casing(command);minutes=0
        elif isinstance(command,StopCasingCommand):self._stop_casing(command);minutes=0
        elif isinstance(command,ExamineSignCommand):
            from worldseed.systems import board_text
            paper = board_text.resolve(self, command)
            if paper is None:
                result.reading_notice = "That paper is no longer in view."
                self._message(result.reading_notice)
                return result
            minutes = paper.minutes
            reading_end = self.clock.minute + minutes
        elif isinstance(command,ReadBookCommand):
            from worldseed.systems.reading import plan_read
            command, minutes, error = plan_read(self, command)
            if error:
                self._message(error)
                return result
            if not minutes:
                result.reading_notice = self._read_book(command)
                return result
            reading_end = self.clock.minute + minutes
        elif isinstance(command,EquipCommand):self._equip(command)
        elif isinstance(command,UnequipCommand):self._unequip(command)
        elif isinstance(command,TreatWoundCommand):
            pack=self.entities.get(command.actor,Inventory)
            before=pack.count(command.item_id)
            message=self.combat.treat_player_wound(command.wound_index,command.item_id,pack)
            if pack.count(command.item_id)<before:player_training.practice(self,"medicine",4)
            self._message(message)
        elif isinstance(command,StoreCommand):self._store(command);minutes=0
        elif isinstance(command,TakeFromContainerCommand):
            self._take_container(command, PackReceipt(result.events, command.actor, self.player_pos))
            minutes=0
        elif isinstance(command,MoveContainerCommand):self._move_container(command)
        elif isinstance(command,DestroyContainerCommand):self._destroy_container(command)
        elif isinstance(command,FertilizeCommand):
            if not self._fertilize(command): return result
            minutes=self._work_minutes(MINUTES_PER_ACTION,skill="farming")
        elif isinstance(command,TalkCommand):self._talk(command);minutes=0
        elif isinstance(command,(CompanionCommand,MartialLessonCommand)):
            if command.actor != self.player_id:
                return result
            if isinstance(command,CompanionCommand):
                from worldseed.systems.party import enlist
                member=command.npc_uid in self.state.player_party
                self._message(enlist(self,command.npc_uid,command.dismiss))
                result.instant_action=member!=(command.npc_uid in self.state.player_party)
                return result
            from worldseed.systems.martial_training import teach
            note,minutes=teach(self,command)
            if minutes and command.student_uid == "player":
                progression.award(self, 10, "melee")
            self._message(note)
            if not minutes:return result
        elif isinstance(command,LessonCommand):
            from worldseed.systems.mentoring import teach
            reply,minutes=teach(self,command)
            if minutes:
                progression.award(self, 10, "scholarship")
            self._message(reply.replace('\n\n',' '))
            if not minutes:return result
        elif isinstance(command,IntroduceNPCCommand):
            known=command.npc_uid in self.state.introduced_npcs
            result.instant_action=self.introduce_npc(command.npc_uid) and not known
            minutes=0
        elif isinstance(command,UseCrossingCommand):minutes=self._use_crossing(command,result)
        elif isinstance(command,RepairCrossingCommand):minutes=self._repair_crossing(command)
        elif isinstance(command,PayRoadTollCommand):minutes=self._pay_road_toll(command)
        elif isinstance(command,TreatDiseaseCommand):
            pack = self.entities.get(command.actor, Inventory)
            before = pack.count("core:herbal_tonic")
            self._message(self.disease.treat_player(pack, self.clock.minute,
                          self.player_skill('medicine'), self.has_talent('field_medic')))
            if pack.count("core:herbal_tonic") < before:
                player_training.practice(self, "medicine", 4)
        else:raise TypeError(f"Unknown command: {type(command).__name__}")
        if not minutes and isinstance(command,(LockpickDoorCommand,LockpickContainerCommand)):
            return result
        if isinstance(command,(TillCommand,IrrigateCommand,PlantCommand,HarvestCommand,FertilizeCommand,
                               DigChannelCommand,FillChannelCommand,WeedCommand,TrapVerminCommand)):
            action = {TillCommand:"till",PlantCommand:"plant",HarvestCommand:"harvest"}.get(type(command))
            if action:
                minutes=field_perks.reduce_time(minutes,field_perks.ranks(self.state,"farming")(action))
            player_training.practice(self,"farming",3)
        if combat_before and isinstance(command,(GuardCommand,BraceCommand)) and self.state.player_guarding:
            player_training.practice(self,"shield",3)
        if isinstance(command,(StartSalvageCommand,StartSalvageGameCommand,SalvageActionCommand,QuickSalvageCommand,SalvagePerkCommand,ResetSalvagePerksCommand,ResearchSalvageDossierCommand,
                               CollectWaterCommand,DrinkCommand,CookMealCommand,CraftCommand,ComponentCraftCommand,DiscoveryPotCommand,
                               ProcessCarcassCommand,StartProcessingCommand)) and minutes == 0:
            return result
        gather_pending = isinstance(command, GatherCommand) and minutes > 0
        if isinstance(command, GatherCommand) and not gather_pending:
            self._deliver_gather(command, source, outputs, result)
        # Loose resources bypass the progress timer. Animate only a real delivery.
        if not minutes and isinstance(command, (PickupCommand, GatherCommand)):
            result.instant_action = any(isinstance(event, GatheredEvent) and event.amount > 0
                                        for event in result.events)
        # Handling a material teaches its identity on the command path.
        try:self.crafting.sync_discoveries(self.entities.get(self.player_id,Inventory))
        except Exception:pass
        if free_interaction:
            return result
        if minutes==0 and isinstance(command,(PickupCommand,GatherCommand,StoreCommand,
                TakeFromContainerCommand,StealContainerCommand,StealMarketCommand)) and not combat_before and not self.combat_active():
            # Inventory discovery and observed appearance still refresh after
            # collection. Do not tick wounds, AI, or zero-minute vitals: repeated
            # clicks and container transfers must not create unclocked simulation exchanges.
            self._discover(self.player_pos)
            self._refresh_combat_candidates()
            return result
        # Every committed action in an encounter buys one physical exchange,
        # including movement (normally wall-clock paced) and inventory actions.
        # Long work is rejected above before it can apply an instant result.
        respond_to_action=combat_before or isinstance(command,TacticalCommand) or self.combat_active()
        # Only accepted actions that bypass the ordinary timer need a cue.
        # Capture defense before the exchange clears the active stance.
        if not respond_to_action:
            result.instant_action=False
        elif isinstance(command,(GuardCommand,DodgeCommand,ParryCommand,BraceCommand)):
            result.instant_action=bool(self.state.player_defense_mode)
        elif isinstance(command,(AttackCommand,RangedAttackCommand,ShieldBashCommand)):
            result.instant_action=self._visual_effect_counter>effects_before
        # Each full beat gives the world a reply. Fast moves leave only a
        # fraction of recovery that carries to the next strike.
        beats=minutes if isinstance(command,TacticalCommand) else 1
        if respond_to_action:minutes=1
        self.turn+=1
        resting=isinstance(command,RestCommand) and minutes>=30
        if resting:bonus_hours=well_fed_hours(self)
        # Charge exertion once at commit. Quotes and animation frames are free.
        if respond_to_action:
            metabolism.exert(self.state, 4)
        elif isinstance(command, (GatherCommand, BuildCommand, ExcavateShaftCommand, BailShaftCommand, MinePumpCommand, AdvanceBlueprintCommand,
                                  TillCommand, IrrigateCommand, PlantCommand, HarvestCommand, DismantleCommand,
                                  DigChannelCommand, FillChannelCommand, WeedCommand, TrapVerminCommand)):
            metabolism.exert(self.state, 2 * minutes)
        elif isinstance(command, (CargoCommand, PlayerJobCommand, FishingCommand, CraftCommand, CookMealCommand, ProcessCarcassCommand,
                                  CollectWaterCommand, ComponentCraftCommand)):
            if not result.work_project:
                metabolism.exert(self.state, minutes)
        presentation_seconds=0.0
        progress=getattr(self,'_action_progress_callback',None)
        advance = self._advance_time
        if minutes > 0 and not respond_to_action:
            # The renderer may split work into arbitrary chunks. Use the whole
            # command to choose the replay policy and replace suspended walks.
            coarse = not should_replay_active_ticks(minutes)
            timed = getattr(getattr(self, "npcs", None), "continuous_motion_enabled", False) is True
            if coarse or timed:
                advance = partial(advance, timed=timed, coarse=coarse)
            if isinstance(command,(WaitCommand,RestCommand)):
                advance = partial(at_pace,self,advance,STANDING_RECOVERY)
        if result.work_project:
            advance=craft_projects.work_clock(self,result.work_project,advance)
        if callable(progress) and minutes>0 and not respond_to_action:
            # UI animates the committed duration while stepping the SAME
            # authoritative world clock. No second charge on panel close.
            started_presentation=time.perf_counter()
            progress(command,minutes,advance)
            presentation_seconds=time.perf_counter()-started_presentation
        else:
            advance(minutes)
        if isinstance(command, PlayerJobCommand):
            self._message(player_employment.complete(self, pending_shift))
        if isinstance(command, WaitCommand) and not combat_before:
            listening.sample(self, minutes, waiting=True)
        if result.work_project:
            craft_projects.settle(self,result.work_project,result)
        if gather_pending:
            self._deliver_gather(command, source, outputs, result)
        if isinstance(command, ExamineSignCommand):
            if (self.clock.minute >= reading_end and self.entities.get(self.player_id, Vitals).hp > 0
                    and board_text.in_reach(self, command)):
                result.reading_notice = paper.study(self)
            else:
                result.reading_notice = "Reading interrupted before the end of the notice."
            self._message(result.reading_notice)
        if isinstance(command, ReadBookCommand):
            if self.clock.minute >= reading_end and self.entities.get(self.player_id, Vitals).hp > 0:
                result.reading_notice = self._read_book(command)
            else:
                self._message("Reading interrupted before the last page.")
        if resting:
            self._message(finish_rest(self,minutes,bonus_hours))
            self._sleep_count = getattr(self, "_sleep_count", 0) + 1
        for beat in range(beats):
            if beat:
                if not self.combat_active() or self.entities.get(self.player_id,Vitals).hp<=0:break
                self.turn+=1
                self._advance_time(1)
            if respond_to_action and self.state.player_party:
                encounter.after_action(self)
            self._post_action(allow_hostile_attacks=respond_to_action)
        if respond_to_action and not self.combat_active():
            self.state.tactical_tempo=0
            self.state.tactical_foe=''
            self.state.tactical_support.clear()
            if self.state.player_party:
                from worldseed.systems.party import command as order_party
                order_party(self,'follow')
        if not combat_before and self.combat_active():
            self._message('Combat paused · Enter for tactics, WASD to step, period to wait.')
        if isinstance(command,(GuardCommand,DodgeCommand,ParryCommand,BraceCommand)):
            self.state.player_guarding=False;self.state.player_defense_mode="";self.state.player_defense_quality=0
        elapsed=max(0.0,(time.perf_counter()-command_started-presentation_seconds)*1000)
        self.debug.event(
            "command_end",command=type(command).__name__,turn=int(self.turn),
            minute=int(self.clock.minute),elapsed_ms=round(elapsed,3),
            presentation_ms=round(presentation_seconds*1000,3),slow=elapsed>=75.0,
            position=(self.player_pos.x,self.player_pos.y,self.player_pos.z),
        )
        return result

    @profiled('simulation.realtime')
    def advance_realtime(self, minutes:int)->int:
        """Advance peaceful play, stopping before the first hostile exchange."""
        advanced=0
        # Catch-up is bounded by the driver, but each boundary must inspect the
        # resulting intent. Otherwise a stalled window can skip the warning and
        # deliver several attacks before the player can choose an action.
        for _ in range(max(0,int(minutes))):
            if self.combat_active():break
            self.turn+=1
            before=self.state.player_experience
            at_pace(self,self._advance_time,getattr(self,"_movement_rate",STANDING_RECOVERY),1)
            self._post_action(allow_hostile_attacks=False)
            listening.sample(self)
            progression.announce(self,before)
            if checkpoint := getattr(self, "_checkpoint_after_action", None):
                checkpoint()
            advanced+=1
            if self.combat_active():
                self._message('Combat paused · Enter for tactics, WASD to step, period to wait.')
                break
        if advanced:self.debug.event("realtime_advance",minutes=advanced,minute=int(self.clock.minute),turn=int(self.turn))
        return advanced

    def advance_offline(self, minutes:int, policy:str="safe") -> dict[str,int]:
        """Fast-forward an absent player's world by meaningful event boundaries.

        SAFE mode advances ecology/economy/crops/logistics while suppressing
        named-character mortality and full faction battle resolution. FULL mode
        runs the complete monthly social stack. OFF performs no progression.
        """
        policy=(policy or "safe").lower()
        if policy not in {"off","safe","full"}:policy="safe"
        if policy=="off" or minutes<=0:
            self.state.last_offline_minutes=0
            self.state.last_offline_summary={"boundaries":0,"days":0,"months":0,"arrivals":0}
            return dict(self.state.last_offline_summary)
        start=self.clock.minute
        end=start+max(0,int(minutes))
        # Midnight maintenance prunes expired effects. Earlier boundaries
        # in the same advance still need the original deadlines.
        prior_effects=dict(self.state.player_food_effects)
        boundaries=self.lod.event_boundaries(start,end)
        summary={"boundaries":len(boundaries),"days":0,"months":0,"arrivals":0,"environment_blocks":0}
        current=start
        # Group coincident boundary kinds so a month/day at midnight is only
        # advanced once while still executing all relevant systems.
        grouped:dict[int,set[str]]={}
        for minute,kind in boundaries:grouped.setdefault(minute,set()).add(kind)
        for minute in sorted(grouped):
            kinds=grouped[minute]
            if minute>current:
                # Environmental state is deliberately coarse offline.
                if "environment" in kinds:
                    draft_teams.advance(self, minute)
                    self.environment.coarse_advance(current,minute);summary["environment_blocks"]+=1
                self.clock.minute=minute;self.state.clock_minute=minute;current=minute
            # Logistics are checked at every coarse environment boundary, not
            # only against arrivals that existed before the offline jump began.
            # Daily economy/migration updates may create new traveling actors
            # mid-fast-forward; processing them every six hours keeps arrival
            # causality bounded without replaying every missed minute.
            if "environment" in kinds or "arrival" in kinds:
                # A rejected delivery can immediately create a return trip.
                # Count completed legs even when the active count is unchanged.
                due = [c for table in (self.state.caravans, self.state.migration_cohorts)
                       for c in table.values() if c.status == "traveling" and c.arrive_minute <= minute]
                self.route_planner.hourly_hazard_update(minute,self.environment);self.disease.transport_update(minute);self.economy.process_caravans(minute);self.households.hourly_update(minute);self.workplace_logistics.hourly_update(minute);self.migration.process(minute);self.disease.transport_update(minute)
                summary["arrivals"] += sum(c.status != "traveling" for c in due)
            if "daily" in kinds:
                self.ecology.daily_update(minute);self.environment.daily_update(minute);self.disease.daily_update(minute,allow_named_mortality=(policy=="full"));self.resources.cleanup_regrown(minute)
                for settlement in self.state.settlements.values():self.institutions.ensure_settlement(settlement.uid)
                self.magic.ensure_traditions();self.magic.ensure_rituals();self.knowledge.bootstrap()
                self.households.daily_update(minute);self.economy.daily_update(minute);self.territory.daily_update(minute);self.route_planner.refresh_territory_control();self.knowledge.daily_update(minute);self.law.daily_update(minute);self.nutrition.daily_update(minute)
                summary["days"]+=1
            if "monthly" in kinds:
                self.route_planner.monthly_update(minute);self.economy.monthly_update(minute);self.disasters.monthly_update(minute);self.civics.monthly_update(minute);self.institutions.monthly_update(minute);self.economy.update_prices();self.governance.monthly_update(minute);self.migration.monthly_update(minute);self.settlement_lifecycle.monthly_update(minute)
                if policy=="full":
                    self.factions.monthly_update(minute);self.family.monthly_update(minute)
                else:
                    # SAFE still advances diplomatic exhaustion/economic pressure
                    # through faction data, but does not resolve named casualties.
                    for faction in self.state.factions.values():
                        if faction.at_war:faction.war_exhaustion=min(100,faction.war_exhaustion+1)
                summary["months"]+=1
        draft_teams.advance(self, end)
        if current<end:
            self.environment.coarse_advance(current,end)
            self.clock.minute=end;self.state.clock_minute=end
        self.disease.transport_update(end);self.economy.process_caravans(end);self.households.hourly_update(end);self.workplace_logistics.hourly_update(end);self.migration.process(end);self.disease.transport_update(end)
        if self.state.prepared_meals:
            self._expire_meals()
        if getattr(self.state, "player_employment", None):
            from worldseed.systems import player_employment
            player_employment.review(self)
        if getattr(self.state, "player_commissions", None):
            commissions.expire(self)
        self.state.offline_policy=policy
        self.state.last_offline_minutes=minutes
        self.state.last_offline_summary=dict(summary)
        from worldseed.systems import night_visitors
        night_visitors.update(self,offline=True)
        self.processing.decay(end)
        self.processing.complete_due(end)
        if getattr(self.state, "kiln_loads", None):
            from worldseed.systems import kilns
            kilns.complete_due(self)
        # Player vitals intentionally do not advance while absent in SAFE mode.
        if policy=="full":
            self._update_vitals(minutes, effects=prior_effects)
        else:
            self._last_player_wound_tick_minute=end
        # Offline/coarse relocation does not execute the local AI tick feed.
        # Rebuild once at this explicit simulation boundary, never on rendering.
        self.npcs.rebuild_spatial_index()
        return summary

    def _expire_meals(self) -> None:
        count = self.nutrition.remove_spoiled(self.clock.minute)
        if count:
            self._message(f"Food spoiled. Lost {count} prepared portion{'s' if count != 1 else ''}.")

    def _advance_time(self,minutes:int,*,timed=False,coarse=False)->None:
        advance_started=time.perf_counter()
        old=self.clock.minute;self.clock.advance(minutes);self.state.clock_minute=self.clock.minute
        if getattr(self.state, "kiln_loads", None):
            from worldseed.systems import kilns
            kilns.complete_due(self)
        if getattr(self.state, "frontier", None) and "player" in self.state.interior_actors:
            from worldseed.systems.custody import finish_sentence
            finish_sentence(self,self.clock.minute)
        player=self.player_pos
        boundaries = getattr(self, "_time_boundaries", time_boundaries)
        replay_active, events = boundaries(old, self.clock.minute, coarse)
        hourly_count = tick_count = 0
        # Fixed local ticks and coarse hourly systems share one ordered game-time
        # boundary stream. At a coincident hour/tick boundary, needs/utility
        # decisions run first and physical Tier-A execution follows.
        for minute, hourly, fixed in events:
            if hourly:
                hourly_count += 1
                hourly_started=time.perf_counter()
                draft_teams.advance(self, minute)
                self.environment.hourly_update(minute);affected_routes=self.route_planner.hourly_hazard_update(minute,self.environment);collapsed=self.building.hourly_update();self.property_security.update_scheduled_locks(minute);self.npcs.decision_update(minute,player,execute_active=not replay_active);self.disease.transport_update(minute);self.economy.process_caravans(minute);self.households.hourly_update(minute);self.workplace_logistics.hourly_update(minute);self.migration.process(minute);self.disease.transport_update(minute);self.magic.hourly_update(minute);self.metallurgy.cool_hourly(minute,1);[self._message(m) for m in self.processing.complete_due(minute)]
                hourly_ms=(time.perf_counter()-hourly_started)*1000
                if hourly_ms>=35:self.debug.event("hourly_tick",minute=int(minute),elapsed_ms=round(hourly_ms,3),slow=hourly_ms>=100)
                if affected_routes:self._refresh_active_transport()
                pf=self.world.generator.sample_fields(player);pw=self.environment.weather.at(minute,player.x,player.y);ambient=-25+(pf.temperature*65)//65535+int(pw.get("temp_delta",0));arc=self.state.arcane_contamination.get(pos_key(player.x,player.y,player.z));self.artifacts.tick_environment("player",ambient,arc.intensity if arc else 0)
                if collapsed:
                    v=self.entities.try_get(self.player_id,Vitals)
                    for cp in collapsed:
                        from worldseed.systems.npc_trauma import injure
                        for npc in self.npcs.nearby_npcs(cp, 0):
                            if npc.uid not in self.state.interior_actors:
                                injure(self.npcs, npc, minute, "chest", "crush", 12)
                        if cp==self.player_pos and v:
                            old_hp=v.hp;v.hp=max(0,v.hp-12);v.pain=min(100,v.pain+20)
                            self.state.player_body_parts["chest"]=max(0,self.state.player_body_parts["chest"]-36)
                            trauma.record(self.state.player_wounds, v, minute,
                                          dict(part="chest", tissue="bone", type="crush", severity=80,
                                               fracture=True, bleeding=0, source="collapsing roof"))
                            self._record_damage("taken",old_hp-v.hp,"Collapsing roof","Player","crushing")
                            self._message("An unsupported roof collapses onto you!")
                        elif abs(cp.x-player.x)+abs(cp.y-player.y)<=8 and cp.z==player.z:self._message("You hear a roof collapse nearby.")
            if fixed:
                tick_count += 1
                self.npcs.tick_update(minute,player)
            if timed:
                from worldseed.systems.free_movement import advance_timed_walks
                advance_timed_walks(self, minute)
        old_day=old//1440;new_day=self.clock.minute//1440
        prior_effects=dict(self.state.player_food_effects) if new_day>old_day else None
        for day in range(old_day+1,new_day+1):
            minute=day*1440;self.ecology.daily_update(minute);self.fishing.daily_update();self.environment.daily_update(minute);self.disease.daily_update(minute);self.resources.cleanup_regrown(minute);[self.institutions.ensure_settlement(s.uid) for s in self.state.settlements.values()];self.magic.ensure_traditions();self.magic.ensure_rituals();self.knowledge.bootstrap();self.households.daily_update(minute);self.economy.daily_update(minute);self.territory.daily_update(minute);self.route_planner.refresh_territory_control();self.knowledge.daily_update(minute);self.law.daily_update(minute);self.nutrition.daily_update(minute)
            if day%30==0:self.route_planner.monthly_update(minute);self.economy.monthly_update(minute);self.disasters.monthly_update(minute);self.civics.monthly_update(minute);self.institutions.monthly_update(minute);self.economy.update_prices();self.governance.monthly_update(minute);self.factions.monthly_update(minute);self.family.monthly_update(minute);self.migration.monthly_update(minute);self.settlement_lifecycle.monthly_update(minute)
        if prior_effects is not None:
            self._update_vitals(minutes, effects=prior_effects)
        else:
            self._update_vitals(minutes)
        if getattr(self.state, 'prepared_meals', None):
            self._expire_meals()
        if getattr(self.state, "player_employment", None):
            from worldseed.systems import player_employment
            player_employment.review(self)
        if getattr(self.state, "player_commissions", None):
            commissions.expire(self)
        if new_day>old_day:self.processing.decay(self.clock.minute)
        if minutes>0 and hasattr(self.state,"last_monster_night"):
            from worldseed.systems import night_visitors
            night_visitors.update(self)
        advance_ms=(time.perf_counter()-advance_started)*1000
        if advance_ms>=20 or minutes>=60:
            self.debug.event(
                "time_advance",minutes=int(minutes),elapsed_ms=round(advance_ms,3),
                hourly_boundaries=hourly_count,fixed_ticks=tick_count,
                day_boundaries=max(0,new_day-old_day),slow=advance_ms>=100,
            )

    def _update_vitals(self, minutes: int, *, effects: dict | None = None) -> None:
        vitals = self.entities.try_get(self.player_id, Vitals)
        if not vitals or minutes <= 0:
            return
        end = int(self.clock.minute)
        if effects is None:
            effects = self.state.player_food_effects
        advance_vitals(self, vitals, end - int(minutes), end, effects)
        self._last_player_wound_tick_minute = end
        # Stop a split progress action at its first fatal interval, before
        # additional animation, any completion reward or a sleep checkpoint.
        if vitals.hp <= 0 and getattr(self, "_reload_on_death", False):
            self._handle_death("died from wounds and exposure")

    @profiled('preparation.total')
    def _ensure_nearby_world(self,pos:WorldPos,force:bool=False)->None:
        """Realize local civilization in bounded stages and log their cost.

        Strategic region plans may exist around the player, but named society,
        physical buildings and NPC binding are materialized only for the active
        512-cell region. This prevents entering a village from synchronously
        constructing up to nine neighboring settlements on the UI thread.
        """
        region_key = rx, ry = self.lod.activation_region(pos, self._nearby_region_key, self.region_planner)
        if force or region_key!=self._nearby_region_key:
            self.debug.event("region_activation_start",region=region_key,force=bool(force),
                             settlements=len(self.state.settlements),npcs=len(self.state.npcs))
            generated_new=False
            with self.debug.stage("region_plans",region=region_key):
                realized=set(self.state.realized_regions)
                for ax in range(rx-1,rx+2):
                    for ay in range(ry-1,ry+2):
                        realized.add(f"{ax},{ay}")
                        # Neighbor blocks are cheap strategic context only.
                        self.region_planner.plan(ax,ay,persist=True)
                self.state.realized_regions=sorted(realized)

            with self.debug.stage("active_society",region=region_key,warn_ms=120):
                key=f"settlement:{rx}:{ry}"
                if key not in self.state.settlements:
                    generated=self.society_gen.settlement_for_cell(rx,ry)
                    if generated:
                        s,npcs,culture,religion,faction=generated
                        self.state.cultures.setdefault(culture.uid,culture)
                        self.state.religions.setdefault(religion.uid,religion)
                        self.state.factions.setdefault(faction.uid,faction)
                        self.state.settlements[s.uid]=s
                        for npc in npcs:self.state.npcs[npc.uid]=npc
                        self.macrohistory.ensure_region(rx,ry,s.name,culture.name)
                        self.society_gen.prepare_hinterland(self.state, s)
                        generated_new=True
                elif key in self.state.settlements:
                    settlement=self.state.settlements[key]
                    if not any(n.settlement_id==settlement.uid or n.uid.startswith(f"npc:{settlement.uid}:")
                               for n in self.state.npcs.values()):
                        if settlement.founding_population:
                            self.macrohistory.ensure_region(rx, ry, settlement.name, self.state.cultures[settlement.culture_id].name)
                        for npc in self.society_gen.promote_residents(self.state, settlement):
                            self.state.npcs[npc.uid]=npc

            # Movement-time route work is strictly local. Full-network cleanup
            # belongs to monthly/background simulation, not a one-tile step.
            with self.debug.stage("local_routes",region=region_key,warn_ms=120):
                self.route_planner.sync(self.state.settlements.values(),(rx,ry),radius=2,persist=True)

            with self.debug.stage("settlement_physicalization",region=region_key,warn_ms=150):
                self.settlement_physicalization.sync(
                    self.state.settlements.values(),(rx,ry),radius=0
                )
            with self.debug.stage("settlement_collision_cleanup",region=region_key):
                self.building.clear_conflicting_generated_natural_containers()
            with self.debug.stage("settlement_population",region=region_key,warn_ms=120):
                self.settlement_population.reconcile_active(self.state.settlements.values())
                if generated_new:
                    from worldseed.systems.settlement_roles import staff_new_settlement
                    skeleton=self.settlement_physicalization.skeleton_for(s.uid)
                    staff_new_settlement(s,skeleton,npcs,self.registry)
                    self.society_gen.supply_starting_equipment(s,npcs)
                newcomers = list(npcs) if generated_new else []
                for uid in self.settlement_physicalization.active_settlement_ids:
                    town = self.state.settlements[uid]
                    skeleton = self.settlement_physicalization.skeleton_for(uid)
                    for resident in self.society_gen.active_households(self.state, town, skeleton):
                        self.state.npcs[resident.uid] = resident
                        newcomers.append(resident)
                self.settlement_population.bind_active(self.state.settlements.values())
                from worldseed.systems.outlaws import activate
                for uid in self.settlement_physicalization.active_settlement_ids:
                    activate(self,self.state.settlements[uid],self.settlement_physicalization.skeleton_for(uid))
                # Activation can introduce/reposition authoritative actors. This
                # explicit preparation keeps render/perception queries local.
                self.npcs.rebuild_spatial_index()

            active_ids=tuple(self.settlement_physicalization.active_settlement_ids)
            with self.debug.stage("active_settlement_identity",region=region_key):
                for settlement_id in active_ids:
                    self.family.ensure_settlement_identity(settlement_id)
                    town=self.state.settlements.get(settlement_id)
                    if town is not None:
                        self.economy.ensure_currency(town)
                        self.civics.ensure_settlement(town.uid)
                        self.institutions.ensure_settlement(town.uid)

            with self.debug.stage("property_sync",region=region_key,warn_ms=120):
                self.property_storage.sync_active()
                # First-day shopping needs real family and storage bindings.
                for settlement_id in active_ids:
                    self.households.sync(settlement_id)
                self.property_security.sync_active()
                self.property_security.update_scheduled_locks(self.clock.minute)
                from worldseed.systems.inn_staff import open_at_generation
                open_at_generation(self, newcomers)
                from worldseed.systems.custody import seed as seed_custody
                for sid in active_ids:
                    if sid in self.state.frontier:
                        seed_custody(self,self.state.frontier[sid])

            if self.state.player_casing_property_id and self.settlement_physicalization.structure_by_id(self.state.player_casing_property_id) is None:
                self.state.player_casing_property_id=""
            if self.state.player_trespass_property_id and self.settlement_physicalization.structure_by_id(self.state.player_trespass_property_id) is None:
                self.state.player_trespass_property_id=""

            if force or generated_new:
                with self.debug.stage("region_global_refresh",region=region_key,warn_ms=120):
                    self.magic.ensure_traditions()
                    self.magic.ensure_rituals()
                    self.economy.update_prices()
                    if generated_new and s.founding_population:
                        self.economy.start_caravans(self.clock.minute)
            self._nearby_region_key=region_key
            self.debug.event("region_activation_end",region=region_key,active_settlements=list(active_ids),
                             generated_new=generated_new,settlements=len(self.state.settlements),npcs=len(self.state.npcs))
        elif pos.z == 0 and self._nearby_ecology_key and self._nearby_ecology_key[2] < 0:
            # Underground activation may precede surface watershed preparation.
            self.territory.materialize_region(rx, ry)

        eco_key=(pos.x//256,pos.y//256,0 if pos.z>=0 else pos.z)
        if force or eco_key!=self._nearby_ecology_key:
            with self.debug.stage("ecology_activation",cell=eco_key,warn_ms=100):
                self.ecology.materialize_near(pos,0)
                self.ecology.dematerialize_far(pos)
            self._nearby_ecology_key=eco_key

        if pos.z<0:
            dungeon_key=(pos.x//32,pos.y//32,pos.z)
            if force or dungeon_key!=self._nearby_dungeon_key:
                with self.debug.stage("dungeon_activation",cell=dungeon_key,warn_ms=100):
                    self.dungeons.activate_at(pos,self.clock.minute)
                self._nearby_dungeon_key=dungeon_key
        else:
            self._nearby_dungeon_key=None

    def _tick_player_wounds(self,vitals:Vitals,*,until:int|None=None)->None:
        """Bleeding is simulated once per elapsed game minute, not per input."""
        now=int(self.clock.minute if until is None else until)
        last=int(getattr(self,'_last_player_wound_tick_minute',now))
        if now<=last:return
        self._last_player_wound_tick_minute=now
        if now-last==1 and now==self.clock.minute:
            self.combat.tick_player_wounds(vitals)
        else:
            self.combat.tick_player_wounds(vitals,now-last,minute=now)

    def _post_action(self,*,allow_hostile_attacks:bool=True)->None:
        if getattr(self.state,'combat_recovery',None):
            encounter.wake(self)
        stealth_response.notice(self)
        inv=self.entities.try_get(self.player_id,Inventory)
        if self.state.player_held_tool and (self.state.player_readied_weapon or
                not inv or inv.count(self.state.player_held_tool)<=0):
            self.state.player_held_tool = ""
        if inv and self.state.player_readied_weapon and inv.count(self.state.player_readied_weapon)<=0:
            self.state.player_readied_weapon="";self.combat.clear_aim()
        if getattr(self,'interiors',None) and self.interiors.player_presence() is not None:
            self.interiors.remember_player_sight()
            # Wounds and illness continue, but outdoor animals/LOS/proximity cannot
            # target an actor whose actual location is in another space.
            v=self.entities.try_get(self.player_id,Vitals)
            self.combat.tick_wounds()
            for message in self.property_security.update_response(self.player_pos,self.clock.minute,self.stealth):
                self._message(message)
            if v:
                self._tick_player_wounds(v)
                before_illness=v.hp
                for message in self.disease.tick_player(self.clock.minute,v):self._message(message)
                self._record_damage("taken",before_illness-v.hp,"Illness","Player","disease")
                if v.hp<=0:self._handle_death('died indoors from wounds and exposure')
            return
        self._ensure_nearby_world(self.player_pos)
        if self.turn % 32 == 0:self.ecology.dematerialize_far(self.player_pos)
        self.dungeons.update_cleared(self.clock.minute)
        self.combat.tick_wounds()
        v=self.entities.try_get(self.player_id,Vitals)
        if v:
            self._tick_player_wounds(v)
            for did in self.disease.local_player_exposure(self.player_pos,self.clock.minute,v):
                ddef=self.registry.diseases.get(did);self._message(f"You may have been exposed to {ddef.name if ddef else did}.")
            before_illness=v.hp
            for msg in self.disease.tick_player(self.clock.minute,v):self._message(msg)
            self._record_damage("taken",before_illness-v.hp,"Illness","Player","disease")
        self._refresh_combat_candidates()
        local=[self.state.creatures[uid] for uid in self._combat_actor_ids]
        before_behavior={c.uid:c.behavior for c in local}
        before_positions={c.uid:WorldPos(c.x,c.y,c.z) for c in local}
        if getattr(self,"_hex_travelling",False):
            from worldseed.systems.hex_encounters import BUFFER
            attackers=self.hunting.update_local_ai(self.player_pos,self.turn,self.clock.minute,approach_limit=BUFFER)
        else:
            from worldseed.systems import beast_alarm
            attackers=self.hunting.update_local_ai(self.player_pos,self.turn,self.clock.minute,
                town_encounter=lambda c, sp: beast_alarm.engage(self, c, sp))
            # Peaceful realtime suppresses attacks on the player only. Visible
            # threats to residents still interrupt work and mobilize the watch.
            # A pending exchange with the player still waits for their input.
            beast_alarm.respond(self, (c for c in local if
                (allow_hostile_attacks if c.uid in attackers or encounter.hostile(self,c)
                 else beast_alarm.dangerous(self.registry.species.get(c.species_id)))))
        # Tactical tells are logged only when the local animal actually changes
        # state, keeping the behavior legible without a renderer-side mutation.
        p=self.player_pos
        lookup=getattr(self.state.creatures,"near_rect",None)
        local=(lookup(p.x-12,p.y-12,p.x+12,p.y+12,p.z)
               if callable(lookup) else self.state.creatures.values())
        for c in sorted(local,key=lambda item:item.uid):
            uid=c.uid
            if (before_behavior.get(uid)==c.behavior or abs(c.x-p.x)+abs(c.y-p.y)>12
                    or not encounter.visible(self,c)):continue
            sp=self.registry.species.get(c.species_id);name=(sp.name if sp else c.species_id)
            if c.behavior=="display":self._message(f"{name} turns broad and gives a threat display.")
            elif c.behavior=="charge":self._message(f"{name} commits to a charge.")
            elif c.behavior=="flank":self._message(f"{name} circles toward your {c.pack_role.replace('_',' ')} side.")
            elif c.behavior=="herd_flee":self._message(f"{name} breaks with the herd in panic.")
            elif c.behavior=="disengage":self._message(f"{name} breaks contact and tries to rejoin its group.")
        v=self.entities.try_get(self.player_id,Vitals)
        if v:
            inv=self.entities.try_get(self.player_id,Inventory)
            if allow_hostile_attacks and self.state.tactical_foe and v.hp>0:
                encounter.respond(self,v)
            for uid in attackers if allow_hostile_attacks else ():
                c=self.state.creatures.get(uid)
                if not c:continue
                p=self.player_pos
                if abs(c.x-p.x)+abs(c.y-p.y)>1:continue
                prior=before_positions.get(uid,WorldPos(c.x,c.y,c.z));prior_dist=abs(prior.x-p.x)+abs(prior.y-p.y)
                if inv and c.behavior=="charge":
                    attempted,stopped,msg=self.combat.intercept_charge(c,inv,self.turn,v.stamina)
                    if attempted:
                        self._message(msg);self.state.player_defense_mode=""
                        if stopped or uid not in self.state.creatures:continue
                elif inv and prior_dist>=2 and c.last_move_turn==self.turn:
                    attempted,stopped,msg=self.combat.intercept_approach(c,inv,self.turn,v.stamina)
                    if attempted:
                        self._message(msg);self.state.player_defense_mode=""
                        if stopped:
                            if uid in self.state.creatures and self._combat_cell_free(prior,ignore_uid=uid):
                                c.x,c.y=prior.x,prior.y;c.facing_dx,c.facing_dy=p.x-prior.x,p.y-prior.y
                                refresh=getattr(self.state.creatures,"refresh",None)
                                if callable(refresh):refresh(c)
                            continue
                p=self.player_pos
                if abs(c.x-p.x)+abs(c.y-p.y)>1:continue
                was_charge=c.behavior=="charge";momentum=int(c.charge_momentum);mode_before=self.state.player_defense_mode
                hp_before=v.hp;wounds_before=len(self.state.player_wounds);source=WorldPos(c.x,c.y,c.z)
                self._emit_visual_effect("animal_attack",WorldPos(c.x,c.y,c.z),p,species_id=c.species_id,attacker=c.uid)
                msg=self.combat.creature_attack_player(c,v,self.turn,c.x-p.x,c.y-p.y)
                self._message(msg)
                hit=v.hp<hp_before or len(self.state.player_wounds)>wounds_before
                self.visual_effects[-1]['hit']=hit
                if was_charge and hit and "evade" not in msg.lower() and not (mode_before=="brace" and "shield" in msg.lower()):
                    sp=self.registry.species.get(c.species_id)
                    if sp:
                        force=sp.charge_power//2+momentum*8+sp.mass_kg//20
                        tiles=2 if momentum>=3 and sp.mass_kg>=180 else 1
                        for extra in self._push_player_from(source,tiles,force):self._message(extra)
            if v.hp<=0:
                killer=self.state.creatures.get(attackers[-1]) if attackers else None
                if killer:
                    self.legends.credit_kill(killer,self.clock.minute,"the player");self._handle_death(f"killed by {killer.name or self.registry.species[killer.species_id].name}")
                else:self._handle_death("died from wounds and exposure")
        self._discover(self.player_pos)

    def known_settlement_ids(self)->set[str]:return set(self.state.discovered_settlements)
    def visited_settlement_ids(self)->set[str]:return set(self.state.visited_settlements)
    def known_npc_ids(self)->set[str]:return set(self.state.discovered_npcs)
    def introduced_npc_ids(self)->set[str]:
        """Personal recognition for live actor labels, separate from testimony."""
        return set(self.state.introduced_npcs)&self.known_npc_ids()
    def known_faction_ids(self)->set[str]:return set(self.state.discovered_factions)
    def known_site_ids(self)->set[str]:return set(self.state.discovered_sites)
    def known_species_ids(self)->set[str]:return set(self.state.discovered_species)
    def known_event_ids(self)->set[str]:return set(self.state.discovered_events)
    def known_creature_ids(self)->set[str]:
        """Named/notable creatures the character has actually learned about.

        Creature materialization is simulation state, not player knowledge.  An
        individual becomes name-known only when a learned historical event
        references it.  Merely existing in an active chunk must never leak its
        generated legend name into the UI.
        """
        learned=self.known_event_ids();out=set()
        for event in self.state.history:
            if event.uid in learned:
                out.update(uid for uid in event.subjects if uid in self.state.creatures)
        return out
    def known_settlements(self):return [s for uid,s in self.state.settlements.items() if uid in self.known_settlement_ids()]
    def known_npcs(self):return [n for uid,n in self.state.npcs.items() if uid in self.known_npc_ids()]
    def known_factions(self):return [f for uid,f in self.state.factions.items() if uid in self.known_faction_ids()]

    @staticmethod
    def _bresenham(a:WorldPos,b:WorldPos):
        x0,y0=a.x,a.y;x1,y1=b.x,b.y;dx=abs(x1-x0);dy=-abs(y1-y0);sx=1 if x0<x1 else -1;sy=1 if y0<y1 else -1;err=dx+dy
        while True:
            yield WorldPos(x0,y0,a.z)
            if x0==x1 and y0==y1:break
            e2=2*err
            if e2>=dy:err+=dy;x0+=sx
            if e2<=dx:err+=dx;y0+=sy

    @staticmethod
    @lru_cache(maxsize=1089)
    def _sight_offsets(dx: int, dy: int):
        """Only the intermediate ray geometry is reusable. Opacity is live."""
        ray = Simulation._bresenham(WorldPos(0,0,0), WorldPos(dx,dy,0))
        return tuple((cell.x, cell.y) for cell in ray)[1:-1]

    def _sight_blocked(self, cell: WorldPos) -> bool:
        return bool(self.world.tile_at(cell).terrain.blocks_sight or
                    (self.resources.blocks_sight(cell) and not self.settlement_physicalization.clears_natural_feature(cell)) or
                    self.building.blocks_sight(cell))

    def _visible_from(self,origin:WorldPos,target:WorldPos,opaque_cache:dict[tuple[int,int,int],bool]|None=None)->bool:
        if origin.z!=target.z:return False
        dx,dy=target.x-origin.x,target.y-origin.y
        if abs(dx)<=16 and abs(dy)<=16:
            offsets=Simulation._sight_offsets(dx,dy)
        else:
            offsets=((p.x-origin.x,p.y-origin.y) for p in list(self._bresenham(origin,target))[1:-1])
        for ox,oy in offsets:
            key=(origin.x+ox,origin.y+oy,origin.z)
            blocked=None if opaque_cache is None else opaque_cache.get(key)
            if blocked is None:
                blocked=Simulation._sight_blocked(self, WorldPos(*key))
                if opaque_cache is not None:opaque_cache[key]=blocked
            if blocked:return False
        return True

    def visibility_radius(self,pos:WorldPos)->int:
        """Current circular sight radius from ability, weather and available light."""
        perception=self.player_attribute('perception')
        survival=self.player_skill('survival')
        keen=2 if self.has_talent('keen_senses') else 0
        from worldseed.systems.body_perks import vision
        # A lightweight sight preview can supply stats without a live character.
        rank=field_perks.ranks(getattr(self,"state",None),"survival")
        base=6+perception//2+survival//4+keen
        if pos.z!=0:
            return max(3,min(9,base-3+vision(rank,"cave",4)))
        weather,lighting=self.environment.visual_conditions(self.clock.minute,pos)
        visibility=max(3,min(8,int(weather.get('visibility',8))))
        # Weather visibility scales range before illumination. Clear daylight is
        # close to full range; fog/storm and darkness contract it naturally.
        ambient=int(getattr(lighting,'ambient_light',65535))
        # Give moving people room at the edge of open daylight. Dense fog,
        # night and caves retain their ranges. The same rays admit land and actors.
        horizon=max(0,min(3,(ambient-22000)//9000))
        # Legacy and unprepared worlds may only have the original sight envelope loaded.
        if (getattr(getattr(self, "world", None), "settlement_plan_version", 1) >= 25
                and visibility >= 7 and ambient >= 36000 and int(weather.get("fog", 0)) < 30):
            horizon += 3
        radius=(base+horizon)*visibility//8
        if ambient<11000:radius=radius*48//100
        elif ambient<22000:radius=radius*62//100
        elif ambient<36000:radius=radius*78//100
        elif ambient<50000:radius=radius*90//100
        radius+=vision(rank,"dark" if ambient<11000 else "dusk" if ambient<36000 else "clear")
        if int(weather.get('fog',0))>=55:radius+=vision(rank,"fog")-1
        return max(3,min(16,radius))

    @staticmethod
    @lru_cache(maxsize=16)
    def _discovery_offsets(radius):
        # Circle geometry alone is reusable. Every opacity test is live.
        return tuple((dx, dy) for dy in range(-radius, radius + 1)
                     for dx in range(-radius, radius + 1) if dx*dx + dy*dy <= radius*radius)

    def _discover(self,pos:WorldPos,*,reward=True)->None:
        if getattr(self, "interiors", None) and self.interiors.player_presence() and self.interiors.current_space():
            self._visible_tile_set = set()
            self.peripheral_lamps = ()
            return
        # Discovery is a real circular sight radius, not a rectangular reveal.
        # Conditions shrink/grow the circle before line-of-sight obstruction.
        radius=self.visibility_radius(pos)
        newly=set();visible=set();opaque_cache={}
        observed=[]
        for dx,dy in Simulation._discovery_offsets(radius):
            x,y=pos.x+dx,pos.y+dy
            key=pos_key(x,y,pos.z);target=WorldPos(x,y,pos.z)
            if self._visible_from(pos,target,opaque_cache):
                visible.add(key)
                observed.append((x,y,pos.z))
                if key not in self._discovered_tile_set:newly.add(key)
        from worldseed.systems.light_sight import attached_sight
        for cell in attached_sight(self, pos, radius, observed, opaque_cache):
            key = pos_key(*cell)
            visible.add(key)
            observed.append(cell)
            if key not in self._discovered_tile_set:
                newly.add(key)
        faces = getattr(getattr(self, "settlement_physicalization", None), "exposed_wall_faces", None)
        if faces and not pos.z:
            def clear_face(x, y):
                blocked = opaque_cache.get((x, y, 0))
                return not (Simulation._sight_blocked(self, WorldPos(x, y)) if blocked is None else blocked)

            for wall in faces(pos, radius, observed, clear_face):
                key = pos_key(*wall)
                observed.append(wall)
                visible.add(key)
                if key not in self._discovered_tile_set:
                    newly.add(key)
        visible.add(pos_key(pos.x,pos.y,pos.z))
        self._visible_tile_set=visible
        # A lantern just beyond the horizon can light visible ground. Record
        # emitters independently, never admitting their tile or its contents.
        from worldseed.systems.illumination import lamps_lit
        self.peripheral_lamps=()
        lookup=getattr(getattr(self,"settlement_physicalization",None),"cell_at",None)
        if not pos.z and lookup and lamps_lit(self.clock.minute):
            self.peripheral_lamps=tuple((pos.x+dx,pos.y+dy,0)
                for dx,dy in Simulation._discovery_offsets(radius+2)
                if dx*dx+dy*dy>radius*radius and
                getattr(lookup(pos.moved(dx,dy)),"fixture_piece_id","")=="core:street_lantern")
        previous_cells = len(self._discovered_tile_set)
        self._record_discovered_tiles(newly)
        if newly and pos.z==0:
            positions=[]
            for token in newly:
                try:
                    x,y,z=(int(v) for v in token.split(','))
                except Exception:
                    continue
                positions.append(WorldPos(x,y,z))
            self.building.materialize_natural_containers(positions)
        # Observe static appearances at the gameplay boundary, never on a
        # renderer read. Memory remains stale until these exact cells are seen
        # again; hidden harvests, buildings and objects cannot refresh it.
        from worldseed.systems.exterior_memory import observe_exterior
        observe_exterior(self, observed)
        settlements=set(self.state.discovered_settlements);factions=set(self.state.discovered_factions)
        npcs=set(self.state.discovered_npcs);sites=set(self.state.discovered_sites);species=set(self.state.discovered_species)
        if pos.z==0:
            # A market can be outside the town center's sight line. Arriving
            # at its visible frontage is itself a visit, even in a large town.
            markets = getattr(getattr(self, "settlement_physicalization", None), "market_points", {})
            boards = getattr(getattr(self, "settlement_physicalization", None), "board_points", {})
            nearby_sites=set()
            physical=getattr(self,"settlement_physicalization",None)
            local=getattr(physical,"cell_at",None)
            structure=getattr(physical,"structure_by_id",None)
            if local:
                for dx,dy in Simulation._discovery_offsets(2):
                    p=WorldPos(pos.x+dx,pos.y+dy,0)
                    if pos_key(p.x,p.y,0) not in visible:
                        continue
                    cell=local(p)
                    if abs(dx)+abs(dy)<=1 and getattr(cell,"structure_piece_role","")=="town_gate":
                        nearby_sites.add(cell.settlement_id)
                    elif structure and getattr(cell,"structure_id",""):
                        site=structure(cell.structure_id)
                        if getattr(site,"building_form","")=="street_stall" and not site.destroyed:
                            nearby_sites.add(cell.settlement_id)
            for s in self.state.settlements.values():
                dist=abs(s.x-pos.x)+abs(s.y-pos.y)
                at_market = any(p is not None and abs(p.x-pos.x)+abs(p.y-pos.y)<=2
                                and pos_key(p.x, p.y, p.z) in visible
                                for p in (markets.get(s.uid), boards.get(s.uid)))
                if s.uid in nearby_sites or at_market or (dist<=10 and self._visible_from(pos,WorldPos(s.x,s.y,0),opaque_cache)):
                    if s.uid not in settlements:
                        self._message(f"You discover {s.name}.")
                        if s.founding_population:
                            rank="Capital" if s.is_capital else "Settlement"
                            market=markets.get(s.uid)
                            hint = f"  Market at {market.x}, {market.y}." if market else ""
                            self._message(f"{rank} · {s.population} residents.{hint} Open Map for settlement information.")
                    settlements.add(s.uid);factions.add(s.faction_id)
                    visited=set(self.state.visited_settlements);visited.add(s.uid);self.state.visited_settlements=sorted(visited)
            for monument in self.state.claim_monuments.values():
                if monument.placement_pending:continue
                target=WorldPos(monument.x,monument.y,0)
                if abs(monument.x-pos.x)+abs(monument.y-pos.y)<=12 and self._visible_from(pos,target,opaque_cache):
                    first=monument.uid not in sites
                    sites.add(monument.uid)
                    monument.discovered_by=sorted(set(monument.discovered_by)|{"player"})
                    if monument.controller_faction_id:
                        factions.add(monument.controller_faction_id)
                    if first:self._message(f"You discover a {monument.monument_type.replace('_',' ')}.")
        # An adjacent person remains a Stranger until you actually speak;
        # proximity alone is not knowledge of identity.
        nearby = getattr(self.state.creatures, "near_rect", None)
        reach = max(10, radius+2)
        creatures = (nearby(pos.x-reach,pos.y-reach,pos.x+reach,pos.y+reach,pos.z)
                     if callable(nearby) else self.state.creatures.values())
        for c in creatures:
            target=WorldPos(c.x,c.y,c.z)
            if c.hp>0 and c.z==pos.z and abs(c.x-pos.x)+abs(c.y-pos.y)<=10 and self._visible_from(pos,target,opaque_cache):
                species.add(c.species_id)
            # A recognized species can be seen beyond identification range.
            # Hearing about it never grants a location or reveals a closed roof.
            if (c.hp>0 and c.z==0 and c.species_id in species
                    and pos_key(c.x,c.y,0) in visible and not self.interiors.player_presence()):
                observed_cell = self.state.exterior_memory.get((c.x,c.y,0))
                if observed_cell and observed_cell.terrain_id and self.world.prepared_tile_at(target):
                    self.state.field_journal.sight(c, self.clock.minute)
        for site in self.state.dungeon_sites.values():
            sx=site.chunk_x*32+16;sy=site.chunk_y*32+16;target=WorldPos(sx,sy,site.z)
            if site.z==pos.z and abs(sx-pos.x)+abs(sy-pos.y)<=12 and self._visible_from(pos,target,opaque_cache):sites.add(site.uid)
        # Very recent high-salience events in the current macro-region can be
        # witnessed directly. Older events require testimony, books or sites.
        events=set(self.state.discovered_events);prx,pry=pos.x//512,pos.y//512
        for ev in self.state.history:
            if (ev.region_x,ev.region_y)==(prx,pry) and ev.salience>=75 and self.clock.minute-ev.minute<=1440:
                events.add(ev.uid)
        if reward:
            # Use first sightings and actual cell discovery, never distance walked.
            explored = len(self._discovered_tile_set) // 32 - previous_cells // 32
            explored += 20 * (len(settlements) - len(self.state.discovered_settlements))
            explored += 10 * (len(sites) - len(self.state.discovered_sites))
            explored += 5 * (len(species) - len(self.state.discovered_species))
            progression.award(self, explored, "naturalism")
        self.state.discovered_settlements=sorted(settlements);self.state.discovered_factions=sorted(factions);self.state.discovered_npcs=sorted(npcs);self.state.discovered_sites=sorted(sites);self.state.discovered_species=sorted(species);self.state.discovered_events=sorted(events)

    def _talk(self,cmd:TalkCommand)->None:
        p=self.entities.get(cmd.actor,Position).value;target=p.moved(cmd.dx,cmd.dy)
        npc=next((n for n in self.state.npcs.values() if n.alive and n.uid not in self.state.interior_actors and (n.x,n.y,n.z)==(target.x,target.y,target.z)),None)
        if not npc:self._message("There is nobody there to speak with.");return
        self.begin_conversation(npc.uid)

    def begin_conversation(self,npc_uid:str)->None:
        """Start an authoritative conversation, including through an answered door."""
        npc=self._conversation_target(npc_uid)
        if npc is None:return
        from worldseed.systems import language, conversation
        if language.level(self.state, language.spoken(self.state,npc))<language.FLUENT:
            self._message(conversation.greeting(self,npc))
            return
        if npc.uid not in self.state.introduced_npcs or npc.uid not in self.state.discovered_npcs:
            self._message("A stranger pauses to hear you. Introduce yourself and ask their name.")
            return
        self._record_player_conversation(npc)
        town=self.state.settlements.get(npc.settlement_id)
        familiarity=int(npc.relationships.get('player',{}).get('familiarity',0))
        # Conversations reveal a bounded piece of world knowledge rather than
        # dumping the NPC's complete database into the UI.
        relatives=[uid for uid in ([npc.spouse_uid] if npc.spouse_uid else [])+list(npc.parents)+list(npc.children) if uid and uid in self.state.npcs and uid not in self.known_npc_ids()]
        if relatives and familiarity>=16:
            uid=relatives[hash_u64(self.seed,"talk-relative",npc.uid,familiarity)//8%len(relatives)];other=self.state.npcs[uid]
            known=set(self.state.discovered_npcs);known.add(uid);self.state.discovered_npcs=sorted(known)
            self._message(f"{npc.name} mentions {other.name}, someone in their family.");return
        from worldseed.systems import place_knowledge as places
        willing = places.willing(self.state, npc)
        routes=[r for r in self.state.trade_routes.values() if npc.settlement_id in (r.origin,r.destination)]
        unknown=[]
        for r in routes:
            uid=r.destination if r.origin==npc.settlement_id else r.origin
            if (uid in self.state.settlements and uid not in self.known_settlement_ids()
                    and uid not in self.state.place_reports):unknown.append(uid)
        if willing and unknown and familiarity>=24 and npc.occupation != 'merchant':
            uid=unknown[hash_u64(self.seed,"talk-place",npc.uid,familiarity)//8%len(unknown)];other=self.state.settlements[uid]
            row = places.report(npc, other, self.clock.minute, "rumor")
            places.record_reports(self.state, {uid: row})
            rumor=f"{npc.name} heard of {other.name}, roughly {row['bearing']}."
            self.state.player_rumors.append(rumor)
            del self.state.player_rumors[:-40]
            self._message(rumor);return
        # Occupation-specific information is learned through people, not from
        # omniscient menus. Hunters/herders can provide a regional wildlife
        # report; merchants can identify a trade road after you have spoken.
        if npc.occupation in {'hunter','herder','farmer'} and familiarity>=12:
            town=self.state.settlements.get(npc.settlement_id)
            if town:
                cx,cy=town.x//256,town.y//256
                options=[c for c in self.state.cohorts.values() if c.region_x==cx and c.region_y==cy and c.z==0 and c.count>0]
                options.sort(key=lambda c:(-c.count,c.species_id))
                for cohort in options:
                    report_key=f'{cx},{cy}:{cohort.species_id}'
                    if report_key not in self.state.population_reports:
                        self.state.population_reports[report_key]=self.clock.minute
                        species=self.registry.species.get(cohort.species_id);name=species.name if species else 'wildlife'
                        known=set(self.state.discovered_species);known.add(cohort.species_id);self.state.discovered_species=sorted(known)
                        self._message(f'{npc.name} describes recent signs of {name.lower()} in the surrounding country.');return
        if willing and npc.occupation=='merchant' and familiarity>=12:
            routes=[r for r in self.state.trade_routes.values() if npc.settlement_id in (r.origin,r.destination) and r.uid not in self.state.discovered_routes]
            if routes:
                route=sorted(routes,key=lambda r:(r.danger,r.distance,r.uid))[0];self.state.discovered_routes=sorted(set(self.state.discovered_routes+[route.uid]))
                other_id=route.destination if route.origin==npc.settlement_id else route.origin;other=self.state.settlements.get(other_id)
                if other:
                    row = places.report(npc, other, self.clock.minute, "directions", route)
                    places.record_reports(self.state, {other.uid: row})
                    self._message(f'{npc.name} tells you that traders travel between here and {other.name}.');return
        relevant=[ev for ev in self.state.history if ev.uid not in self.known_event_ids() and (npc.uid in ev.subjects or npc.settlement_id in ev.subjects or npc.faction_id in ev.subjects)]
        if relevant and familiarity>=16:
            ev=sorted(relevant,key=lambda e:(-e.salience,-e.minute,e.uid))[0];ee=set(self.state.discovered_events);ee.add(ev.uid);self.state.discovered_events=sorted(ee)
            self._message(f"{npc.name} tells you: {ev.summary}");return
        self._message(f"You speak with {npc.name}. They are focused on {npc.goal}.")

    def _conversation_target(self,npc_uid:str, *, notify=True):
        """Resolve a nearby person without granting any identity knowledge."""
        npc=self.state.npcs.get(str(npc_uid))
        if npc and encounter.recovering(self,npc):
            if notify:self._message("They are unconscious. Check on them first.")
            return None
        if npc is None or not npc.alive:
            if notify:self._message("There is nobody there to speak with.")
            return None
        player_inside=self.interiors.player_presence() if getattr(self,'interiors',None) else None
        npc_inside=getattr(self.state,'interior_actors',{}).get(npc.uid)
        if player_inside is not None or npc_inside is not None:
            if (player_inside is None or npc_inside is None or player_inside.space_id!=npc_inside.space_id
                or (player_inside.x-npc_inside.x)**2+(player_inside.y-npc_inside.y)**2>1800**2):
                from worldseed.systems.market_counter import across_desk
                if across_desk(self,npc,player_inside,npc_inside):
                    return npc
                if notify:self._message('That person is in another space or too far away.')
                return None
        else:
            pos=self.player_pos
            if npc.z!=pos.z or abs(npc.x-pos.x)+abs(npc.y-pos.y)>1:
                if notify:self._message('That person is too far away to speak with.')
                return None
        return npc

    def _record_player_conversation(self,npc)->None:
        rel=npc.relationships.setdefault('player',{'affection':0,'trust':0,'fear':0,'respect':0,'familiarity':0})
        conversation_marker=f'player:{int(self.clock.minute)//180}'
        recent=any(m.get('type')=='conversation' and m.get('marker')==conversation_marker for m in npc.memories)
        if not recent:
            rel['familiarity']=min(100,int(rel.get('familiarity',0))+8);rel['trust']=min(100,int(rel.get('trust',0))+1)
            npc.memories.append({'minute':int(self.clock.minute),'type':'conversation','subject':'player','marker':conversation_marker,'salience':3,'valence':1})
            npc.memories=npc.memories[-40:]

    def introduce_npc(self,npc_uid:str)->bool:
        """An explicit exchange teaches identity once, never merely on UI open."""
        npc=self._conversation_target(npc_uid)
        if npc is None:return False
        first=npc.uid not in self.state.introduced_npcs
        self.state.discovered_npcs=sorted(set(self.state.discovered_npcs)|{npc.uid})
        self.state.introduced_npcs=sorted(set(self.state.introduced_npcs)|{npc.uid})
        if first:
            from worldseed.systems.progression import award
            award(self,10,"persuasion")
            self._record_player_conversation(npc)
            from worldseed.systems.social_actions import introduce
            introduce(self.state,npc)
            npc.memories.append({'minute':int(self.clock.minute),'type':'introduction','subject':'player',
                                'player_name':self.state.player_name or 'Wanderer','salience':5,'valence':1})
            npc.memories=npc.memories[-40:]
        from worldseed.systems import language
        prefix=language.translate(self.state, language.spoken(self.state,npc), "My name is")
        self._message(f'You introduce yourself as {self.state.player_name or "Wanderer"}. "{prefix} {npc.name}," they reply.')
        return True

    @staticmethod
    def _step_sign(value:int)->int:
        return 0 if value==0 else (1 if value>0 else -1)

    def _combat_cell_free(self,pos:WorldPos,*,ignore_uid:str="")->bool:
        terrain=self.world.tile_at(pos).terrain
        world_pass=self.world.is_passable(pos) or "water" in terrain.tags
        if self.resources.blocks_movement(pos) and not self.settlement_physicalization.clears_natural_feature(pos):return False
        if not self.building.passable(pos,world_pass):return False
        if not self.environment.fluid_passable(pos) and "water" not in terrain.tags:return False
        if pos==self.player_pos:return False
        nearby=getattr(self.state.creatures,'near_rect',None)
        for c in (nearby(pos.x,pos.y,pos.x,pos.y,pos.z) if callable(nearby) else self.state.creatures.values()):
            if c.uid!=ignore_uid and c.hp>0 and (c.x,c.y,c.z)==(pos.x,pos.y,pos.z):return False
        return True

    def _push_creature_from(self,c,source:WorldPos,tiles:int,force:int)->list[str]:
        messages=[]
        dx=self._step_sign(c.x-source.x);dy=self._step_sign(c.y-source.y)
        if dx and dy:
            if abs(c.x-source.x)>=abs(c.y-source.y):dy=0
            else:dx=0
        if dx==0 and dy==0:return messages
        for _ in range(max(0,int(tiles))):
            nxt=WorldPos(c.x+dx,c.y+dy,c.z)
            if not self._combat_cell_free(nxt,ignore_uid=c.uid):
                messages.append(self.combat.creature_collision_injury(c,self.turn,force,"forced displacement"))
                break
            c.x,c.y=nxt.x,nxt.y;c.facing_dx,c.facing_dy=dx,dy;c.last_move_turn=self.turn
            c.stamina=max(0,c.stamina-4)
            if self.state.player_aim_target==c.uid:self.state.player_aim_quality=max(0,self.state.player_aim_quality-18)
            messages.append(f"The {self.registry.species[c.species_id].name.lower()} is driven back.")
        if c.uid in self.state.creatures:
            refresh=getattr(self.state.creatures,"refresh",None)
            if callable(refresh):refresh(c)
        return messages

    def _push_player_from(self,source:WorldPos,tiles:int,force:int)->list[str]:
        messages=[];pc=self.entities.get(self.player_id,Position);v=self.entities.get(self.player_id,Vitals)
        dx=self._step_sign(pc.value.x-source.x);dy=self._step_sign(pc.value.y-source.y)
        if dx and dy:
            if abs(pc.value.x-source.x)>=abs(pc.value.y-source.y):dy=0
            else:dx=0
        if dx==0 and dy==0:return messages
        for _ in range(max(0,int(tiles))):
            nxt=pc.value.moved(dx,dy)
            terrain=self.world.tile_at(nxt).terrain;world_pass=self.world.is_passable(nxt) or "water" in terrain.tags
            occupied=any(c.hp>0 and (c.x,c.y,c.z)==(nxt.x,nxt.y,nxt.z) for c in self.state.creatures.values())
            security=getattr(self,"property_security",None)
            blocked=(self.resources.blocks_movement(nxt) and not self.settlement_physicalization.clears_natural_feature(nxt)) or bool(security and security.blocks_player(nxt)) or not self.building.passable(nxt,world_pass) or (not self.environment.fluid_passable(nxt) and "water" not in terrain.tags) or occupied
            if blocked:
                messages.append(self.combat.player_collision_injury(v,self.turn,force,"combat collision"))
                break
            old=pc.value;pc.value=nxt;self.combat.clear_aim()
            messages.append(f"You are driven from {old.x},{old.y} to {nxt.x},{nxt.y}.")
        return messages

    def _refresh_active_transport(self)->None:
        if not hasattr(self,"settlement_physicalization"):return
        p=self.player_pos
        self.settlement_physicalization.sync(
            self.state.settlements.values(),(p.x//512,p.y//512),radius=0
        )

    def _use_crossing(self,cmd:UseCrossingCommand,result:TickResult)->int:
        crossing=self.settlement_physicalization.crossing_by_id(cmd.crossing_uid)
        if crossing is None:
            self._message("That crossing is not physically present here.");return 0
        if str(crossing.kind)!="ferry":
            self._message("Walk across this crossing normally.");return 0
        if self.route_planner.crossing_blocked(crossing.route_id,crossing.uid,self.clock.minute):
            self._message("The ferry crossing is closed by current conditions.");return 0
        pc=self.entities.get(cmd.actor,Position);here=pc.value
        a=getattr(crossing,"landing_a",None);b=getattr(crossing,"landing_b",None)
        if a is None or b is None:
            self._message("This ferry has no safe landing prepared.");return 0
        a=tuple(map(int,a));b=tuple(map(int,b))
        da=abs(here.x-a[0])+abs(here.y-a[1]);db=abs(here.x-b[0])+abs(here.y-b[1])
        if min(da,db)>1:
            self._message("Move to a ferry landing first.");return 0
        dest=b if da<=db else a
        toll=self.route_planner.crossing_toll(crossing.route_id,crossing.x,crossing.y)
        inv=self.entities.get(cmd.actor,Inventory)
        if toll>0 and inv.count("core:copper_coin")<toll:
            self._message(f"The ferryman asks {toll} copper coin(s). You cannot pay.");return 0
        if toll>0:
            inv.remove("core:copper_coin",toll)
            self.route_planner.collect_crossing_toll(crossing.route_id,crossing.x,crossing.y,toll)
        old=pc.value;pc.value=WorldPos(dest[0],dest[1],old.z)
        result.events.append(MovedEvent(cmd.actor,old,pc.value))
        self.route_planner.record_usage(crossing.route_id,self.clock.minute,1)
        self._message(f"You cross by ferry"+(f" and pay {toll}c." if toll else "."))
        return max(MINUTES_PER_ACTION,8+int(crossing.river_class)*4)

    def _repair_crossing(self,cmd:RepairCrossingCommand)->int:
        crossing=self.settlement_physicalization.crossing_by_id(cmd.crossing_uid)
        if crossing is None:
            self._message("That crossing is not physically present here.");return 0
        p=self.player_pos
        cells=list(getattr(crossing,"cells",()) or [(crossing.x,crossing.y)])
        cells += [q for q in (getattr(crossing,"landing_a",None),getattr(crossing,"landing_b",None)) if q is not None]
        if min(abs(p.x-int(x))+abs(p.y-int(y)) for x,y in cells)>1:
            self._message("Move beside the damaged crossing to repair it.");return 0
        condition=self.route_planner.crossing_condition(crossing.route_id,crossing.uid)
        if condition>=100:
            self._message("The crossing is already in full repair.");return 0
        costs={"bridge":{"core:wood":4,"core:stone":2},"ferry":{"core:wood":3},"ford":{"core:stone":2}}.get(str(crossing.kind),{"core:wood":2})
        inv=self.entities.get(cmd.actor,Inventory)
        if not inv.has(costs):
            needed=", ".join(f"{n} {iid.split(':')[-1].replace('_',' ')}" for iid,n in costs.items())
            self._message(f"Repair requires {needed}.");return 0
        inv.consume(costs)
        skill=self.player_skill("crafting")
        amount=min(45,20+skill*3)+2*field_perks.ranks(self.state,"construction")("patch")
        self.route_planner.repair_route(crossing.route_id,amount,self.clock.minute,crossing_id=crossing.uid)
        self._refresh_active_transport()
        new_condition=self.route_planner.crossing_condition(crossing.route_id,crossing.uid)
        player_training.practice(self, "construction", 5)
        self._message(f"You repair the {crossing.kind}; condition rises to {new_condition}%.")
        return field_perks.build_time(self.state,self._work_minutes(30,skill="crafting"),{"repairs"})

    def _pay_road_toll(self,cmd:PayRoadTollCommand)->int:
        post=self.state.border_posts.get(cmd.border_post_uid)
        if post is None or not post.active:
            self._message("There is no active toll post here.");return 0
        if abs(self.player_pos.x-post.x)+abs(self.player_pos.y-post.y)>1:
            self._message("Move beside the toll post first.");return 0
        current=int(self.state.player_toll_passes.get(post.uid,0))
        if current>self.clock.minute:
            self._message("Your road passage is already paid.");return 0
        due=max(0,int(post.toll_copper))
        if due<=0:
            self.state.player_toll_passes[post.uid]=self.clock.minute+240
            self._message("The post waves you through.");return 0
        inv=self.entities.get(cmd.actor,Inventory)
        if inv.count("core:copper_coin")<due:
            self._message(f"The road toll is {due} copper coin(s). You cannot pay.");return 0
        inv.remove("core:copper_coin",due)
        collected=self.route_planner.collect_crossing_toll(post.route_id,post.x,post.y,due)
        self.state.player_toll_passes[post.uid]=self.clock.minute+240
        self._message(f"You pay {collected}c at the border post.")
        return MINUTES_PER_ACTION

    def _blocked_movement(self, message: str) -> None:
        """Report one sustained contact without flooding world activity."""
        here = self.player_pos
        token = (here, message)
        if getattr(self, "_last_contact", None) != token:
            self._last_contact = token
            self._message(message)

    def _on_foot_contact(self, pos):
        if self._locked_door_hint(pos):
            return
        if pos.z or getattr(self.world,'settlement_plan_version',0)<14:
            return
        from worldseed.systems.foot_collision import resident_at
        from worldseed.systems.ground_floor import walk_in_door
        if resident_at(self, pos) and any(walk_in_door(self,pos,pos.moved(dx,dy))
                for dx,dy in ((0,-1),(1,0),(0,1),(-1,0))):
            self.npcs.step_aside(pos,self.clock.minute)

    def _locked_door_hint(self, pos: WorldPos) -> bool:
        security = getattr(self, "property_security", None)
        if not security or not security.blocks_player(pos):
            return False
        door = security.door_at(pos)
        band = security.lock_band(door.lock_level) if door else "locked"
        self._blocked_movement(f"The {band} property lock blocks the door.")
        return True

    def _move(self,cmd:MoveCommand,result:TickResult,*,preserve_fraction:bool=False,
              continuous_target:tuple[float,float]|None=None)->None:
        pc=self.entities.get(cmd.actor,Position);old=pc.value;new=old.moved(cmd.dx,cmd.dy)
        from worldseed.systems.foot_collision import resident_at, sweep
        if cmd.dx and cmd.dy and continuous_target is None:
            if sweep(self, old.x+.5, old.y+.5, cmd.dx, cmd.dy, old.z) < 1.:
                self._blocked_movement("There isn't room to step through that gap.")
                return
        from worldseed.systems.ground_floor import walk_in_door
        door_uid = walk_in_door(self, old, new)
        if door_uid:
            if hauling.pulling(self.state) or hauling.held(self.state):
                self._blocked_movement("Park the cart or place the load before entering.")
                return
            if not self._locked_door_hint(new):
                message = self.interiors.enter(door_uid)
                if self.interiors.player_presence():
                    self._message(message)
                else:
                    self._blocked_movement(message)
            return
        if self.dungeons.is_locked(new):
            ok,msg=self.dungeons.try_unlock(new,self.entities.get(cmd.actor,Inventory),self.clock.minute)
            self._message(msg)
            if not ok:return
        from worldseed.systems.swimming import exposure, stroke_cost, practice
        post=self.settlement_physicalization.border_post_at(new)
        if post is not None and int(post.toll_copper)>0 and int(self.state.player_toll_passes.get(post.uid,0))<=self.clock.minute:
            self._blocked_movement(f"A border post blocks the road and demands {post.toll_copper} copper coin(s). Right-click it to pay.");return
        crossing=self.settlement_physicalization.crossing_at(new)
        crossing_walkable=bool(
            crossing and str(crossing.kind) in {"bridge","ford"}
            and not self.route_planner.crossing_blocked(crossing.route_id,crossing.uid,self.clock.minute)
        )
        water=exposure(self,new); old_water=exposure(self,old)
        terrain=self.world.tile_at(new).terrain
        nearby = getattr(self.state.creatures, "near_rect", None)
        occupants = (nearby(new.x,new.y,new.x,new.y,new.z)
                     if callable(nearby) else self.state.creatures.values())
        if any(c.hp>0 and (c.x,c.y,c.z)==(new.x,new.y,new.z) for c in occupants):
            self._blocked_movement("A living creature blocks that space. Use a combat action or disengage around it.");return
        if continuous_target is None and resident_at(self, new):
            self._blocked_movement("Someone is standing there.")
            return
        world_pass=self.world.is_passable(new) or 'water' in terrain.tags
        if (continuous_target is None and self.resources.blocks_movement(new)
                and not self.settlement_physicalization.clears_natural_feature(new)):
            self._blocked_movement(f"{self.resources.description(new)} blocks your path. Harvest it from an adjacent tile.");return
        if self._locked_door_hint(new):
            return
        # A continuous sweep can stop on the near margin of a rail/prop.
        # A discrete move still requires a passable centre.
        if (not self.building.passable(new,world_pass)
                and (continuous_target is None or not world_pass)) or (
            not crossing_walkable and not self.environment.fluid_passable(new) and water.mode!='swimming'
        ):
            if crossing and self.route_planner.crossing_blocked(crossing.route_id,crossing.uid,self.clock.minute):
                self._message(f"The {crossing.kind} crossing is closed or too damaged to use.");return
            if self.settlement_physicalization.shell_at(new):
                self._blocked_movement('The building exterior blocks your path. Right-click its door to enter.');return
            if self.settlement_physicalization.board_at(new):
                self._blocked_movement('Read the town board from beside it.')
                return
            structure = self.building.structure_at(new)
            piece = (self.registry.structures.get(structure.structure_id) if structure
                     else self.settlement_physicalization.piece_def_at(new))
            self._blocked_movement(f"{piece.name} blocks your path." if piece else "You can't cross here.")
            return
        v=self.entities.get(cmd.actor,Vitals)
        cart = hauling.pulling(self.state)
        if cart and cart.draft_uid:
            towed = draft_teams.mass(self.state, self.registry, cart)
            if not draft_teams.pace(self.state, cart, towed):
                self._blocked_movement("Park the cart. Rest or tend the animal, or lighten the load.")
                return
        if water.mode == "swimming" and (cart or hauling.held(self.state)):
            self._blocked_movement("Park or unload before entering deep water.")
            return
        if water.mode != 'dry' and 'water' in terrain.tags:
            from worldseed.systems.ports import sail
            if sail(self,old,new):
                water=exposure(self,new)
        if water.mode=='swimming':
            rank=field_perks.ranks(self.state,"swimming")
            cost=stroke_cost(self,new,cmd.dx,cmd.dy,water)
            if old_water.mode!='swimming' and v.stamina < max(20-rank("entry"),cost+4):
                self._message('Too exhausted to enter swimming depth. Recover on shore first.');return
            # Never immobilize an exhausted swimmer: every stroke toward safety
            # remains possible, but unmet exertion damages health.
            deficit=max(0,cost-v.stamina)
            v.stamina=max(0,v.stamina-cost)
            if deficit:
                deficit=max(1,deficit*(100-3*rank("recover"))//100)
                old_hp=v.hp;v.hp=max(0,v.hp-deficit)
                self._record_damage("taken",old_hp-v.hp,"Exhausted swimming stroke","Player","drowning")
            practice(self)
        elif water.mode=='wading':
            cost=2-field_perks.body_perks.save_stamina(self,new,"wade")
            v.stamina=max(0,v.stamina-pack_load.stamina_cost(self.state,cost))
        self._last_contact = None
        pc.value=new;result.events.append(MovedEvent(cmd.actor,old,new));fluid=self.environment.fluid_at(new)
        if cart:
            cart.x, cart.y, cart.z = old.x, old.y, old.z
            if cart.draft_uid:
                draft_teams.step(self.state, cart, towed, new.x, new.y, new.z)
        if self.state.player_party:
            from worldseed.systems.party import follow
            follow(self)
        if not preserve_fraction:
            self.state.player_fx=0.5;self.state.player_fy=0.5
        self.state.player_facing_dx=0 if cmd.dx==0 else (1 if cmd.dx>0 else -1);self.state.player_facing_dy=0 if cmd.dy==0 else (1 if cmd.dy>0 else -1)
        self.combat.clear_aim()
        movement_noise=self.hunting.movement_noise(new,self.clock.minute)
        if self.state.player_stealth_mode and self.state.player_hunting_stance=="stalk":
            movement_noise=self.stealth.movement_noise(movement_noise)
            stealth_response.notice(self,moved=True)
        self.hunting.note_player_noise(new,movement_noise,self.turn,self.clock.minute,"stealth_movement" if self.state.player_stealth_mode else "movement")
        for security_message in self.property_security.note_player_step(old,new,self.clock.minute,self.stealth):
            self._message(security_message)
        for security_message in self.property_security.update_response(new,self.clock.minute,self.stealth):
            self._message(security_message)
        before_trap_hp=v.hp
        trap_msg=self.dungeons.trigger_trap(new,v,self.turn)
        self._record_damage("taken",before_trap_hp-v.hp,"Dungeon trap","Player","trap")
        if trap_msg:self._message(trap_msg)
        from worldseed.systems.pack_load import player_load
        load = player_load(self.state, self.registry, self.entities.get(cmd.actor, Inventory))
        metabolism.exert(self.state, 1 + load.extra_stamina + (3 if water.mode == "swimming" else 0))
        if load.extra_stamina and water.mode!="swimming":
            player_training.practice(self,"athletics")
        if load.extra_stamina:
            saved=field_perks.body_perks.save_stamina(self,new,"loads") if water.mode=="swimming" else 0
            v.stamina = max(0, v.stamina - pack_load.stamina_cost(self.state,load.extra_stamina-saved))
        if water.mode!='swimming':
            from worldseed.systems.snowpack import effort
            drift=effort(self,new)
            if drift:v.stamina=max(0,v.stamina-pack_load.stamina_cost(self.state,1+drift//25))
        injury_cost=self.combat.leg_injury_penalty()
        if injury_cost:
            v=self.entities.try_get(cmd.actor,Vitals)
            if v:v.stamina=max(0,v.stamina-pack_load.stamina_cost(self.state,injury_cost))
        if water.mode=='swimming':
            self._message(f'You swim: {cost} stamina per stroke. '+('EXHAUSTED! Reach shore or a bridge!' if v.stamina<20 else 'Swimming + Endurance reduce effort.'))
        elif water.mode=='wading':
            self._message('You wade through the shallows.')
        else:
            side=entry_side(old.x,old.y,new.x,new.y) if new.z==0 else None
            if side:
                rx,ry=new.x//512,new.y//512
                plan=self.region_planner.read_prepared(rx,ry)
                label=plan.dominant_biome.replace('_',' ') if plan is not None else 'new'
                self._message(f"You enter a {label} region from the {side}.")
            # Ordinary one-tile movement is intentionally silent. Terrain is
            # already visible in the HUD/hover UI; logging every step drowned
            # meaningful discoveries, hazards, security and combat events.
            else:
                pass
    def set_free_movement_enabled(self,enabled:bool=True)->None:
        """Enable sub-tile outdoor locomotion for graphical realtime play."""
        self.npcs.continuous_motion_enabled=bool(enabled)
        if not enabled:
            self._free_move_blocked=None
            self._movement_rate=STANDING_RECOVERY

    def try_free_movement_step(self,dx:int,dy:int,*,fx:float=0.5,fy:float=0.5)->bool:
        """Cross one outdoor tile through the normal authoritative movement rules."""
        dx=int(dx);dy=int(dy)
        if (dx==0 and dy==0) or abs(dx)>1 or abs(dy)>1:
            return False
        if getattr(self,'interiors',None) and self.interiors.player_presence() is not None:
            return False
        old=self.player_pos
        target=old.moved(dx,dy)
        if not (0.0<=fx<1.0 and 0.0<=fy<1.0):return False
        from worldseed.systems.foot_collision import sweep
        if sweep(self, old.x+self.state.player_fx, old.y+self.state.player_fy,
                 dx+fx-self.state.player_fx, dy+fy-self.state.player_fy, old.z) < 1.0:
            return False
        result=TickResult()
        before=self.state.player_experience
        self._move(MoveCommand(self.player_id,dx,dy),result,preserve_fraction=True,
                   continuous_target=(fx,fy))
        if self.interiors.player_presence():
            progression.announce(self,before)
            return True
        moved=self.player_pos!=old
        if moved:
            self.state.player_fx=fx;self.state.player_fy=fy
            self._discover(self.player_pos)
            self._refresh_combat_candidates()
            progression.announce(self,before)
        return moved

    @profiled('simulation.free_movement')
    def update_free_movement(self,dt:float,dx:float=0.0,dy:float=0.0,sprint:bool=False)->bool:
        """Advance graphical outdoor player/NPC interpolation by wall-clock delta time."""
        if dt<=0.0 or self.combat_active():
            return False
        self._movement_rate=STANDING_RECOVERY
        if sprint:
            vitals = self.entities.get(self.player_id, Vitals)
            sprint = vitals.stamina > 0 and self.state.player_hunting_stance != 'stalk'
        if getattr(self,'interiors',None) and self.interiors.player_presence() is not None:
            actor = self.interiors.player_presence()
            if not self.interiors.current_space() or not (dx or dy):
                return False
            old = actor.x, actor.y
            speed = 3100 if self.state.player_hunting_stance=="stalk" else 7000 if sprint else 4700
            speed *= hauling.speed(self.state, self.registry)
            from worldseed.systems.pack_load import current
            if load := current(self):
                speed *= load.pace
            if self.state.player_wounds:
                from worldseed.systems.trauma import blackout, impairment
                if blackout(self.state.player_wounds, self.clock.minute):
                    return False
                speed *= (100-impairment(self.state.player_wounds,"legs"))/100
            message = self.interiors.move_player(dx,dy,step=round(speed*min(.1,dt)))
            if message:
                if self.interiors.player_presence():
                    self._blocked_movement(message)
                else:
                    self._message(message)
            if sprint:
                self._charge_sprint(vitals, (actor.x-old[0])/1000, (actor.y-old[1])/1000)
            if old != (actor.x, actor.y):
                self._movement_rate=1 if sprint else WALKING_RECOVERY
            return old != (actor.x, actor.y) or bool(message)
        from worldseed.systems.free_movement import update_npcs_free, update_player_free
        if sprint:
            start = self.player_pos
            fx, fy = self.state.player_fx, self.state.player_fy
        player_changed=update_player_free(self,dt,dx,dy,sprint)
        if player_changed:
            self._movement_rate=1 if sprint else WALKING_RECOVERY
        if sprint and player_changed:
            self._charge_sprint(vitals, self.player_pos.x-start.x+self.state.player_fx-fx,
                                self.player_pos.y-start.y+self.state.player_fy-fy)
        redraw = update_npcs_free(self, dt, redraw_cells=self.visible_tiles_set)
        return bool(player_changed or redraw)

    def _charge_sprint(self, vitals, dx, dy):
        # Accumulate fractional cost across frames, including diagonal slides.
        from worldseed.systems.pack_load import exertion_percent
        cost = getattr(self, '_sprint_fraction', 0.0) + 2 * (dx*dx+dy*dy)**0.5 * exertion_percent(self.state)/100
        spent = int(cost)
        self._sprint_fraction = cost - spent
        vitals.stamina = max(0, vitals.stamina - spent)

    def _vertical(self,cmd:VerticalMoveCommand,result:TickResult)->None:
        if cmd.dz not in (-1, 1) or self.interiors.player_presence() is not None:
            self._message("Use a shaft outside, one level at a time.");return
        pc=self.entities.get(cmd.actor,Position);here=self.world.tile_at(pc.value)
        if "shaft" not in here.terrain.tags:
            self._message("There is no traversable shaft here.");return
        new=pc.value.moved(0,0,cmd.dz)
        if cmd.dz>0 and new.z>0:
            self._message("There is nothing above the surface.");return
        dest=self.world.tile_at(new)
        # A vertical connector must be reciprocal. This prevents old/random
        # cave-mouth logic from dropping the player into a solid wall.
        if "shaft" not in dest.terrain.tags:
            if self.world.generator.version<=2:
                # Legacy worlds generated cave mouths and underground shafts
                # independently.  Stabilize a traversed connector as a sparse
                # persistent delta instead of invalidating an old save.
                self.world.set_terrain(new,"core:cave_mouth" if new.z==0 else "core:shaft")
                dest=self.world.tile_at(new)
                self._message("You clear and stabilize the old natural passage.")
            else:
                self._message("The passage does not continue safely to that level.");return
        if cmd.dz < 0 and not self.environment.fluid_passable(new):
            self._message("The landing is flooded. Bail the shaft from Work with a water vessel.");return
        pc.value=new
        self._message("You climb toward the surface." if cmd.dz>0 else "You descend into the earth.")

    def _fish(self,cmd:FishingCommand,result:TickResult)->int:
        origin=self.entities.get(cmd.actor,Position).value
        target=origin.moved(cmd.dx,cmd.dy)
        distance=abs(cmd.dx)+abs(cmd.dy)
        inv=self.entities.get(cmd.actor,Inventory)
        available={method for method,_ in self.fishing.available_methods(inv,target,distance)}
        if cmd.method not in available:
            if not self.fishing.is_fishable(target):
                self._message("There is no fishable water at that target.");return MINUTES_PER_ACTION
            self._message(f"You cannot use {cmd.method} fishing there with your current gear and range.");return MINUTES_PER_ACTION
        before_skill=self.state.player_skills.get('fishing',0)
        technique={"spear":"spearfishing","rod":"angling","net":"netting"}.get(cmd.method)
        ok,msg,minutes,details=self.fishing.attempt(
            target,inv,cmd.method,cmd.bait_id,self.clock.minute,
            self.player_skill('fishing')+player_training.bonus(self,technique)//2,self.player_attribute('perception'),self.player_skill('survival')
        )
        self._message(msg)
        after_skill=self.state.player_skills.get('fishing',0)
        if after_skill>before_skill:
            self._message(f"Fishing improves to {after_skill}. You read water and tackle more efficiently.")
        if ok and details.get('fish'):
            fish=self.registry.fish.get(details['fish'])
            if fish:
                result.events.append(GatheredEvent(cmd.actor,target,fish.item_id,int(details.get('count',1)),
                                                   int(details.get('weight_g',0))))
        if details.get('region'):
            minutes=self._work_minutes(minutes,skill='fishing')
            if technique:player_training.practice(self,technique,4 if ok else 2)
        return max(MINUTES_PER_ACTION,minutes)

    def _deliver_gather(self, command, source, outputs, result):
        # Depletion reserved the node at the start of work. Only completed
        # work can teach an item, satisfy an order or change pack weight.
        if outputs:
            inv = self.entities.get(command.actor, Inventory)
            from worldseed.systems import meal_quality, ore_quality
            for iid, amount in outputs.items():
                grade = None
                if command.actor == self.player_id and (iid in ore_quality.MINED or iid == ore_quality.WOOD):
                    face = source
                    grade = ore_quality.mined_grade(self, inv, face, iid)
                    if (iid in ore_quality.RAW and face.z < 0 and amount >= 3
                            and hash_u64(self.seed, "ore-boulder", face.x, face.y, face.z) % 2 == 0
                            and hauling.bulky_yield(self, "boulder", iid, amount-1, face, grade=grade)):
                        amount = 1
                    if iid in ore_quality.RAW:
                        self._message(f"{ore_quality.label(grade)} {self.registry.items[iid].name} · {grade}% purity.")
                    elif iid == ore_quality.COAL:
                        self._message(f"{meal_quality.label(grade)} coal · q{grade}/100.")
                if command.actor == self.player_id:
                    amount = pack_load.deliver(self, inv, iid, amount, grade)
                    if not amount:continue
                else:
                    inv.add(iid, amount)
                # Bulky ore can remain at the face. Report only the packed portion.
                result.events.append(GatheredEvent(command.actor,source,iid,amount))
            if command.actor == self.player_id:
                from worldseed.systems import smith_repair
                smith_repair.wear_tool(self,inv,outputs)
                self.crafting.sync_discoveries(inv)

    def _gather(self,cmd:GatherCommand)->tuple[int, WorldPos, dict[str, int]]:
        origin=self.entities.get(cmd.actor,Position).value
        pos=origin.moved(cmd.dx,cmd.dy)
        if abs(cmd.dx)+abs(cmd.dy)>1:
            self._message("You can only harvest your tile or an adjacent tile.");return MINUTES_PER_ACTION,pos,{}
        inv=self.entities.get(cmd.actor,Inventory)
        feature=self.resources.feature_at(pos,self.clock.minute)
        definition=self.registry.resources.get(feature.feature_id) if feature is not None else None
        # Harvest replaces the face, so capture the water-bearing tag first.
        breach = pos.z < 0 and not feature and "water_source" in self.world.tile_at(pos).terrain.tags
        ok,msg,minutes,outputs=self.resources.harvest(pos,inv,self.clock.minute,deliver=False)
        base_minutes=minutes
        if ok:
            tile=self.world.tile_at(pos)
            if breach or "water_source" in tile.terrain.tags:self.environment.add_water(pos,200)
            if breach:msg += " The broken aquifer floods the tunnel."
            quality=(definition.required_tool_tag if definition is not None else 'pick' if pos.z<0 else None)
            minutes=self._work_minutes(minutes,tool_qualities=(quality,) if quality else ())
            tags=getattr(definition,"tags",())
            main,technique=(("woodcutting","forestry") if "tree" in tags else
                            ("mining","quarrying") if quality=="pick" or "rock" in tags or "ore" in tags else
                            ("foraging","naturalism"))
            if minutes>0:
                minutes=max(1,minutes*(100-2*player_training.bonus(self,technique))//100)
            if outputs:
                player_training.practice(self,main,3 if minutes else 1)
                player_training.practice(self,technique,2 if minutes else 1)
            msg=msg.replace(f'Work time: {base_minutes} game minutes',f'Work time: {minutes} game minutes')
        self._message(msg)
        duration = 0 if minutes==0 else max(MINUTES_PER_ACTION,minutes)
        return duration, pos, outputs if ok else {}
    def _excavate_shaft(self,cmd:ExcavateShaftCommand)->int:
        pos=self.entities.get(cmd.actor,Position).value;inv=self.entities.get(cmd.actor,Inventory)
        here=self.world.tile_at(pos)
        if self.interiors.player_presence() is not None:
            self._message('Dig outside the building.');return MINUTES_PER_ACTION
        if 'shaft' in here.terrain.tags and 'shaft' in self.world.tile_at(pos.moved(0,0,-1)).terrain.tags:
            self._message('Descend to the lowest landing to extend this shaft.');return MINUTES_PER_ACTION
        if pos.z==0 and (not here.terrain.passable or 'water' in here.terrain.tags):
            self._message('You cannot safely sink a shaft here.');return MINUTES_PER_ACTION
        if self.resources.blocks_movement(pos):
            self._message('Clear the tree or boulder from this tile before sinking a shaft.');return MINUTES_PER_ACTION
        if self.resources.tool_power(inv,'pick')<1:
            self._message('Equip a pick or mining tool to sink a shaft.');return MINUTES_PER_ACTION
        if inv.count('core:wood')<2:
            self._message('You need 2 wood for laddering and temporary shaft supports.');return MINUTES_PER_ACTION
        below=pos.moved(0,0,-1);dest=self.world.tile_at(below)
        inv.remove('core:wood',2)
        # The excavated material is real output; ore-bearing rock yields ore,
        # ordinary strata yield stone. Aquifers are breached into local fluid.
        if dest.terrain.gather_item and dest.terrain.gather_amount>0:
            from worldseed.systems import meal_quality, ore_quality
            debris = {dest.terrain.gather_item:max(1,dest.terrain.gather_amount)}
            ore_quality.associated_tin(self.seed,below,debris)
            for item,count in debris.items():
                grade=ore_quality.mined_grade(self,inv,below,item) if item in ore_quality.MINED else None
                pack_load.deliver(self,inv,item,count,grade)
        self.world.set_terrain(pos,'core:cave_mouth' if pos.z==0 else 'core:shaft')
        self.world.set_terrain(below,'core:shaft')
        if 'water_source' in dest.terrain.tags:
            self.environment.add_water(below,220)
            self._message('You sink a supported shaft and breach water-bearing rock below. Water begins entering the excavation.')
        else:
            self._message('You sink a supported vertical shaft to the level below.')
        duration=self._work_minutes(180,skill='mining',tool_qualities=('pick',))
        player_training.practice(self,"mining",8)
        return duration

    def _player_station_ids(self)->set[str]:
        interiors=getattr(self,'interiors',None)
        if interiors is not None and interiors.player_presence() is not None:
            return interiors.station_ids_near_player()
        return self.building.nearby_station_ids(self.player_pos)

    def station_weather_warning(self, station_id):
        """Explain an unavailable fire station without revealing exterior objects from indoors."""
        if self.interiors.player_presence() is None and self.building.damped_nearby(self.player_pos, station_id):
            for s in self.building._nearby_structures(self.player_pos,2):
                if (s.structure_id==station_id and s.fuel_until is not None
                        and s.fuel_until<=self.clock.minute):
                    return "Fire out. Add wood beside the station."
            return "Fire out in wet weather. Build a roof or wait."
        return ""

    def _resume_craft(self,cmd,result):
        name=craft_projects.key(cmd)
        job=self.state.player_unfinished_crafts[name]
        inv=self.entities.get(cmd.actor,Inventory)
        reason=craft_projects.resume_blocker(self.crafting,name,job,inv,self._player_station_ids())
        if reason:
            self._message(reason)
            return 0
        result.work_project=name
        return max(1,job["total"]-job["spent"])

    def _craft(self,cmd:CraftCommand,result:TickResult|None=None)->int:
        from worldseed.systems.pottery import POT_RECIPES, MANUAL
        if cmd.recipe_id in POT_RECIPES:
            self._message(MANUAL)
            return 0
        if result is not None and cmd.recipe_id in self.state.player_unfinished_crafts:
            return self._resume_craft(cmd,result)
        indoor=getattr(self,'interiors',None) is not None and self.interiors.player_presence() is not None
        bonus=0 if indoor else self.building.environmental_bonuses(self.player_pos).get('work_bonus',0)
        recipe=self.registry.recipes.get(cmd.recipe_id)
        from worldseed.systems.smithing import manual
        if reason:=manual(self.state,recipe,cmd.material_preference):
            self._message(reason)
            return 0
        stations=self._player_station_ids()
        if (not indoor and recipe and recipe.station and recipe.station not in stations
                and not workshop_perks.rank_for(self.state,recipe.id,'portable')
                and self.crafting.recipe_is_discovered(recipe.id)
                and (not recipe.knowledge or recipe.knowledge in self.state.player_knowledge)):
            warning=self.station_weather_warning(recipe.station)
            if warning:
                self._message(warning)
                return 0
        skill=self.player_skill(recipe.skill if recipe is not None else 'crafting')
        from worldseed.sim.work_duration import player_recipe_minutes
        # Quote using the tools held before the order, excluding newly crafted tools.
        duration=player_recipe_minutes(self,recipe,skill,bonus,cmd.batches) if recipe else MINUTES_PER_ACTION
        ok,msg,_=self.crafting.craft(cmd.recipe_id,self.entities.get(cmd.actor,Inventory),stations,self.clock.minute,"player",skill,bonus,preference=cmd.material_preference,batches=cmd.batches,
                                      reserve_minutes=duration if result is not None else 0)
        if result is not None and ok:
            result.work_project=cmd.recipe_id
            return duration
        if ok and recipe:
            from worldseed.systems.fieldcraft import practice
            level=practice(self.state,recipe.skill,4*cmd.batches)
            if level:msg+=' '+level
            player_training.finish_recipe(self,recipe,cmd.batches)
            workshop_perks.after_order(self,recipe)
        self._message(msg)
        return duration if ok else MINUTES_PER_ACTION

    def _component_craft(self,cmd:ComponentCraftCommand,result:TickResult)->int:
        from worldseed.systems.crafting import assembly_minutes
        name=craft_projects.key(cmd)
        if name in self.state.player_unfinished_crafts:
            return self._resume_craft(cmd,result)
        design=self.registry.designs.get(cmd.design_id)
        duration=max(MINUTES_PER_ACTION,self._work_minutes(assembly_minutes(design.minutes),skill="crafting")) if design else 0
        ok,msg,minutes=self.crafting.craft_design(cmd.design_id,cmd.choices,self.entities.get(cmd.actor,Inventory),
                         self._player_station_ids(),self.clock.minute,"player",reserve_minutes=duration)
        if not ok:
            self._message(msg)
            return MINUTES_PER_ACTION
        result.work_project=name
        return minutes
    def _start_salvage(self,cmd:StartSalvageCommand)->int:
        ok,msg,minutes=self.salvaging.begin(cmd.item_id,self.entities.get(cmd.actor,Inventory),self.seed,self.clock.minute,book_uid=cmd.book_uid)
        self._message(msg);return minutes if ok else 0
    def _salvage_action(self,cmd:SalvageActionCommand)->int:
        ok,msg,minutes=self.salvaging.act(cmd.choice_id,self.entities.get(cmd.actor,Inventory),self.seed,self.clock.minute)
        self._message(msg);return minutes if ok else 0
    def _quick_salvage(self,cmd:QuickSalvageCommand)->int:
        if cmd.finish or cmd.count == 1 and type(cmd.count) is int:
            from worldseed.systems.recovery_work import recover
            ok,msg,minutes=recover(self.salvaging,cmd.item_id,self.entities.get(cmd.actor,Inventory),
                                   self.seed,self.clock.minute,cmd.book_uid,finish=cmd.finish)
        else:
            ok,msg,minutes=self.salvaging.quick_batch(cmd.item_id,cmd.count,self.entities.get(cmd.actor,Inventory),self.seed,self.clock.minute,book_uid=cmd.book_uid)
        self._message(msg);return minutes if ok else 0
    def _experiment_recipe(self,cmd:ExperimentRecipeCommand)->int:
        ok,msg,minutes=self.crafting.experiment(cmd.recipe_id,self.entities.get(cmd.actor,Inventory));self._message(msg)
        if ok:
            minutes=self._work_minutes(minutes,skill='crafting')
            player_training.practice(self, 'crafting', 4)
        return max(MINUTES_PER_ACTION,minutes if ok else MINUTES_PER_ACTION)
    def _discovery_pot(self,cmd:DiscoveryPotCommand,received=None)->int:
        station=str(getattr(cmd,'station_id','') or '')
        nearby = self._player_station_ids()
        if not station:
            station = self.crafting.nearby_experiment_site(cmd.items, self.entities.get(cmd.actor,Inventory), nearby)
        if station and station not in nearby:
            warning=self.station_weather_warning(station)
            if warning:
                self._message(warning)
                return 0
            self._message('You must be beside that workshop to experiment there.')
            return MINUTES_PER_ACTION
        ok,msg,minutes=self.crafting.combine_in_pot(
            cmd.items, self.entities.get(cmd.actor,Inventory), self.seed,
            int(getattr(getattr(self,'clock',None),'minute',0)), station_id=station, received=received)
        self._message(msg)
        if ok:
            minutes=self._work_minutes(minutes,skill='crafting')
            player_training.practice(self, 'crafting', 4)
        return max(MINUTES_PER_ACTION,minutes if ok else MINUTES_PER_ACTION)

    def _work_minutes(self,minutes:int,*,skill:str='',tool_qualities:tuple[str,...]=())->int:
        """Adjust successful active work; callers retain failed/instant costs.

        Do not pass a skill or tool quality already used by the owning system
        to scale duration. Waits, rest, combat and transfers never call this.
        """
        from worldseed.sim.work_duration import adjusted_work_minutes
        if minutes<=1 or self.combat_active():return minutes
        vitals=self.entities.try_get(self.player_id,Vitals)
        severity=sum(max(0,int(row.get('severity',0))) for row in self.state.player_wounds)
        severity += 4 * trauma.impairment(self.state.player_wounds, "arms")
        quality=0
        if tool_qualities:
            inv=self.entities.get(self.player_id,Inventory)
            quality=min(self.resources.tool_power(inv,key) for key in tool_qualities)
        indoor=getattr(self,'interiors',None) is not None and self.interiors.player_presence() is not None
        weather={}
        pos=self.player_pos
        if not indoor and pos.z==0:
            from worldseed.systems.weather_exposure import precipitation_blocked
            if not precipitation_blocked(self.state,(pos.x,pos.y,pos.z)):
                weather=self.environment.weather.at(self.clock.minute,pos.x,pos.y)
        fatigue = sum(metabolism.attribute_penalty(self.state, key) for key in ("strength", "endurance"))
        minutes = (minutes * (100 + 8 * fatigue) + 99) // 100
        return adjusted_work_minutes(minutes,skill=self.player_skill(skill) if skill else 0,
            stamina=vitals.stamina if vitals is not None else 100,wound_severity=severity,
            tool_quality=quality,rain=weather.get('rain',0),wind_speed=weather.get('wind_speed',0))
    def _construction_duration(self,base_minutes:int)->int:
        skill=self.player_skill('crafting')
        strength=self.player_attribute('strength')
        skill+=player_training.bonus(self,"construction")//2
        return max(5,int(base_minutes)*max(35,100-skill*5-max(0,strength-5)*2)//100)

    def construction_minutes(self, spec) -> int:
        minutes = self._work_minutes(self._construction_duration(12 + 4 * sum(spec.cost.values())))
        return field_perks.build_time(self.state,minutes,getattr(spec,"tags",()))

    def _build(self,cmd:BuildCommand)->int:
        pos=self.entities.get(cmd.actor,Position).value.moved(cmd.dx,cmd.dy)
        spec=self.registry.structures.get(cmd.structure_id)
        ok,msg=self.building.place(cmd.structure_id,pos,self.entities.get(cmd.actor,Inventory))
        if not ok:self._message(msg);return MINUTES_PER_ACTION
        duration=self.construction_minutes(spec)
        if "fire" in spec.tags:
            station = self.state.structures.get(pos_key(pos.x,pos.y,pos.z))
            if station and station.fuel_until is not None:
                station.fuel_until += duration
        player_training.practice(self,"construction",5)
        self._message(f'{msg} Construction time: {duration} game minutes (crafting skill {self.player_skill("crafting")}).')
        return duration
    def _dismantle(self,cmd:DismantleCommand)->None:
        pos=self.entities.get(cmd.actor,Position).value.moved(cmd.dx,cmd.dy);ok,msg=self.building.dismantle(pos,self.entities.get(cmd.actor,Inventory));self._message(msg)
    def _command_container(self,uid:str):
        interiors=getattr(self,'interiors',None)
        if interiors is not None and interiors.player_presence() is not None:
            plan=interiors.current_plan()
            rows=interiors._storage_by_space.get(plan.uid,{}) if plan else {}
            return next((c for c in rows.values() if (not uid or c.uid==uid) and interiors.container_in_reach(c.uid)),None)
        if uid:
            c=next((row for row in self.state.containers.values() if row.uid==uid),None)
            if c and not c.interior_space_id and not self.settlement_physicalization.shell_blocks(WorldPos(c.x,c.y,c.z)) and c.z==self.player_pos.z and abs(c.x-self.player_pos.x)+abs(c.y-self.player_pos.y)<=1:return c
            return None
        c=self.building.nearby_container(self.player_pos)
        return c if c and not self.settlement_physicalization.shell_blocks(WorldPos(c.x,c.y,c.z)) else None
    def _store(self,cmd:StoreCommand)->None:
        c=self._command_container(cmd.container_uid)
        if not c:self._message("There is no storage container within reach.");return
        if c.kind=="property" and self.property_storage.blocks_actor(c,"player"):
            self._message(f"{c.name or 'That storage'} is locked.");return
        if c.kind=="property" and c.owner!="player" and c.access!="public":
            self._message("That storage belongs to someone else.");return
        ok,msg=self.building.store(c,self.entities.get(cmd.actor,Inventory),cmd.item_id,cmd.amount,book_uid=cmd.book_uid);self._message(msg)
    def _take_container(self,cmd:TakeFromContainerCommand,received=None)->None:
        c=self._command_container(cmd.container_uid)
        if not c:self._message("There is no storage container within reach.");return
        if c.kind=="property" and self.property_storage.blocks_actor(c,"player"):
            self._message(f"{c.name or 'That storage'} is locked.");return
        if c.kind=="property" and c.owner!="player" and c.access!="public":
            self._message("That storage is private. Select Sneak mode to attempt theft.");return
        ok,msg=self.building.take(c,self.entities.get(cmd.actor,Inventory),cmd.item_id,cmd.amount,
                                  book_uid=cmd.book_uid,received=received)
        self._message(msg)
    def _move_container(self,cmd:MoveContainerCommand)->None:
        c=self._command_container(cmd.container_uid)
        if not c:self._message("That container is no longer within reach.");return
        dest=WorldPos(c.x+cmd.dx,c.y+cmd.dy,c.z)
        if abs(dest.x-self.player_pos.x)+abs(dest.y-self.player_pos.y)>2:
            self._message("You need to stay close while moving the container.");return
        if not self.world.is_passable(dest) or self.resources.blocks_movement(dest):
            self._message("The destination is blocked.");return
        ok,msg=self.building.move_container(c,dest);self._message(msg)
    def _destroy_container(self,cmd:DestroyContainerCommand)->None:
        c=self._command_container(cmd.container_uid)
        if not c:self._message("That container is no longer within reach.");return
        ok,msg=self.building.destroy_container(c);self._message(msg)
    def _fertilize(self, cmd: FertilizeCommand) -> bool:
        pos = self.player_pos
        soil = self.state.soils.get(pos_key(pos.x, pos.y, pos.z))
        if not soil:
            self._message("Till this ground before applying bone meal.")
            return False
        if min(soil.nitrogen, soil.phosphorus, soil.potassium, soil.organic) >= 100 and not soil.disease_pressure:
            self._message("The soil is fully replenished. Keep the bone meal.")
            return False
        inv = self.entities.get(cmd.actor, Inventory)
        if not inv.remove("core:bone_meal", 1):
            self._message("You need one bone meal.")
            return False
        rank=field_perks.ranks(self.state,"farming")
        mix=rank("mineral")
        soil.nitrogen = min(100, soil.nitrogen+15+mix)
        soil.phosphorus = min(100, soil.phosphorus+30+mix)
        soil.potassium = min(100, soil.potassium+10+mix)
        soil.organic = min(100, soil.organic+5)
        soil.disease_pressure = max(0, soil.disease_pressure-4-3*rank("soil"))
        self._message(f"Applied one bone meal. Soil N/P/K now {soil.nitrogen}/{soil.phosphorus}/{soil.potassium}.")
        return True

    def _pickup(self,cmd:PickupCommand,result:TickResult|None=None)->None:
        if cmd.interior_pile_uid:
            self._message("That floor pile is indoors.");return
        origin=self.entities.get(cmd.actor,Position).value
        if abs(cmd.dx)+abs(cmd.dy)>1:
            self._message("You can only pick up items from your tile or an adjacent tile.");return
        pos=origin.moved(cmd.dx,cmd.dy);key=pos_key(pos.x,pos.y,pos.z);pile=self.state.ground_piles.get(key)
        if not pile or not pile.items:
            self._message("There is nothing there to pick up." if (cmd.dx or cmd.dy) else "There is nothing here to pick up.");return
        if cmd.item_id:
            count=max(0,int(pile.items.get(cmd.item_id,0)))
            if not count:
                self._message("That item is no longer on the ground.");return
            taken={cmd.item_id:count}
        else:
            taken={iid:n for iid,n in pile.items.items() if n>0}
        inv=self.entities.get(cmd.actor,Inventory)
        available=taken
        taken=pack_load.fitting(self,available,inv)
        if not taken:
            self._message(pack_load.check(self.state,self.registry,inv,available));return
        for iid,n in taken.items():
            inv.add(iid,n)
        from worldseed.systems.artifacts import transfer_inventory_metadata
        transfer_inventory_metadata(self.state,self.registry,taken,f'ground:{pos.x},{pos.y},{pos.z}','player',self.clock.minute,'Picked up',
                                    received=PackReceipt(result.events,cmd.actor,pos) if result is not None else None)
        for iid,n in taken.items():
            left=pile.items.get(iid,0)-n
            if left>0:pile.items[iid]=left
            else:pile.items.pop(iid,None)
        if not pile.items:self.state.ground_piles.pop(key,None)
        if taken!=available:
            self._message("Too heavy · you pick up what fits and leave the rest on the ground.")
        else:
            self._message("You pick up "+("the selected items." if cmd.item_id else "everything on the ground."))
    def _drop(self,cmd:DropCommand)->None:
        inv=self.entities.get(cmd.actor,Inventory)
        from worldseed.systems.artifacts import available_inventory_quantity
        if type(cmd.amount) is not int or cmd.amount <= 0 or cmd.amount > available_inventory_quantity(self.state,inv,cmd.item_id):
            self._message("You do not carry that many unequipped items.");return
        if not inv.remove(cmd.item_id,cmd.amount):self._message("You do not have enough of that item.");return
        pos=self.entities.get(cmd.actor,Position).value;key=pos_key(pos.x,pos.y,pos.z);pile=self.state.ground_piles.setdefault(key,GroundPile(pos.x,pos.y,pos.z,{}));pile.items[cmd.item_id]=pile.items.get(cmd.item_id,0)+cmd.amount
        from worldseed.systems.artifacts import transfer_inventory_metadata
        transfer_inventory_metadata(self.state,self.registry,{cmd.item_id:cmd.amount},'player',f'ground:{pos.x},{pos.y},{pos.z}',self.clock.minute,'Dropped',book_uid=cmd.book_uid)
        self._message("You drop the item.")
    def _eat(self, cmd: EatCommand) -> bool:
        inv = self.entities.get(cmd.actor, Inventory)
        item = self.registry.items.get(cmd.item_id)
        if item and item.nutrition > 0 and not metabolism.fits(self.state, item.nutrition, item.hydration):
            self._message(metabolism.FULL_MESSAGE)
            return False
        if not item or item.nutrition <= 0 or not inv.remove(cmd.item_id, 1):
            self._message("You cannot eat that.")
            return False
        self._message(self.nutrition.consume_item(cmd.item_id, self.entities.get(cmd.actor, Vitals), self.clock.minute))
        workshop_perks.eaten(self.state,self.entities.get(cmd.actor,Vitals),cmd.item_id)
        from worldseed.systems.moodlets import table_service
        table_service(self,item)
        self.disease.food_exposure(cmd.item_id, self.clock.minute, self.turn)
        return True

    def _eat_meal(self, cmd: EatMealCommand) -> bool:
        meal = self.state.prepared_meals.get(cmd.meal_uid)
        if meal is None:
            self._message("That prepared meal is no longer available.")
            return False
        before = meal.portions
        self._message(self.nutrition.consume_meal(meal, self.entities.get(cmd.actor, Vitals), self.clock.minute))
        if meal.portions < before:
            from worldseed.systems.moodlets import table_service
            table_service(self)
        return meal.portions < before

    def water_access(self, target:WorldPos|None=None)->WaterAccess:
        return water_access(self, target)

    def _water_available(self,pos:WorldPos)->bool:
        return nearby_source(self, pos) in ("well", "fresh")

    def _drink(self,cmd:DrinkCommand)->int:
        access=self.water_access(cmd.target)
        if not access.can_drink:
            self._message(access.drink_note);return 0
        pos=self.player_pos;v=self.entities.get(cmd.actor,Vitals)
        rank=field_perks.ranks(self.state,"survival")
        extra=rank("well") if access.source=="well" else rank("ration") if access.carried else 0
        v.thirst=max(0,v.thirst-access.hydration-extra)
        if access.source=='well' or access.carried:
            if access.source=='well':
                self._message("You drink clean water at the well.")
            else:
                self.entities.get(cmd.actor,Inventory).remove('core:clean_water',1)
                self._message("You drink one serving of clean water.")
            return MINUTES_PER_ACTION
        self._message("You drink untreated freshwater. There is a risk of illness.")
        # Untreated water carries a small deterministic disease risk rather than being free perfect water.
        if (self.turn*37 + pos.x*11 + pos.y*17) % 100 * 100 < 8*(100-5*rank("filter")):
            did=next((d.id for d in self.registry.diseases.values() if "waterborne" in d.transmissions), None)
            if did:
                self.disease.expose_player(did,self.clock.minute,'untreated water')
        return MINUTES_PER_ACTION

    def _collect_water(self,cmd:CollectWaterCommand)->int:
        """Draw from a live well, or boil adjacent fresh water in real cookware."""
        access=self.water_access(cmd.target)
        if not access.can_collect:
            self._message(access.collection_note);return 0
        self.entities.get(cmd.actor,Inventory).add('core:clean_water',1)
        player_training.practice(self,"survival",2)
        rank=field_perks.ranks(self.state,"survival")
        if access.source=='well':
            self._message('You draw clean water from the well into your vessel.')
            return field_perks.reduce_time(self._work_minutes(5,skill='survival'),rank('bucket'))
        self._message('You collect and boil freshwater in your pot. Clean water is ready for drinking or crafting.')
        return field_perks.reduce_time(self._work_minutes(20,skill='survival'),rank('boil'))

    def cooking_minutes(self, minutes: int) -> int:
        return max(MINUTES_PER_ACTION, self._work_minutes(minutes, skill='cooking'))

    def _cook(self,cmd:CookMealCommand)->int:
        inv=self.entities.get(cmd.actor,Inventory)
        stations=self._player_station_ids()
        method=self.registry.cooking_methods.get(cmd.method_id)
        access=self.water_access()
        if method and method.station not in stations:
            warning = self.station_weather_warning(method.station)
            if warning:
                self._message(warning)
                return 0
        if method and method.requires_water and not access.can_drink:
            self._message(access.cooking_note);return 0
        ok,msg,minutes,_uid=self.food.cook(cmd.method_id,list(cmd.ingredients),inv,stations,access.can_drink,self.clock.minute)
        if not ok:
            self._message(msg);return 0
        if method.requires_water and not access.nearby:
            inv.remove('core:clean_water',1)
            msg+=' Used 1 carried clean water.'
        self._message(msg)
        duration=self.cooking_minutes(minutes)
        player_training.practice(self,"cooking",4)
        return duration

    def _process_carcass(self,cmd:ProcessCarcassCommand,received=None)->int:
        from worldseed.systems.fieldcraft import practice
        if cmd.actor!=self.player_id:return 0
        skill={'skin':'field_dressing','anatomy':'field_dressing','butcher':'butchery','debone':'butchery'}.get(cmd.action,'')
        ok,msg,minutes=self.processing.process_carcass(
            cmd.carcass_uid,cmd.action,self.entities.get(cmd.actor,Inventory),
            self.player_skill('hunting')+self.player_skill(skill),self.clock.minute,
            pos=self.player_pos,stations=self._player_station_ids(),
            indoors=self.interiors.player_presence() is not None,received=received)
        if ok and skill:
            minutes=self._work_minutes(minutes)
            level=practice(self.state,skill,10)
            if level:msg+=' '+level
        self._message(msg)
        return max(MINUTES_PER_ACTION,minutes) if ok else 0

    def _start_processing(self,cmd:StartProcessingCommand)->int:
        ok,msg,minutes=self.processing.start_job(cmd.process_id,self.player_pos,self.entities.get(cmd.actor,Inventory),self.clock.minute);self._message(msg)
        if ok:
            minutes=self._work_minutes(minutes,skill='crafting')
            player_training.practice(self, 'crafting', 4)
        return max(MINUTES_PER_ACTION,minutes) if ok else 0

    def _rest(self,cmd:RestCommand)->int:
        from worldseed.systems.swimming import exposure
        if not (getattr(self,'interiors',None) and self.interiors.player_presence()) and exposure(self,self.player_pos).mode=='swimming':
            self._message('You cannot rest while swimming. Reach shallows, shore or a bridge.');return MINUTES_PER_ACTION
        indoors = getattr(self, "interiors", None)
        plan = indoors.current_plan() if indoors and indoors.player_presence() else None
        if plan and plan.function == "inn":
            from worldseed.systems.taverns import rest_minutes
            remaining = rest_minutes(self, plan)
            if remaining < 30:
                self._message("Stand by your rented bed with at least 30 minutes before checkout.")
                return 0
            return min(remaining, max(30, int(cmd.minutes)))
        return max(30,min(720,int(cmd.minutes)))

    def _ranged_attack(self,cmd:RangedAttackCommand)->int:
        c=self.state.creatures.get(cmd.target_uid)
        if not c or c.hp<=0:self.combat.clear_aim();self._message("That target is no longer there.");return 1
        p=self.player_pos;target_pos=WorldPos(c.x,c.y,c.z);dist=abs(c.x-p.x)+abs(c.y-p.y);inv=self.entities.get(cmd.actor,Inventory);v=self.entities.get(cmd.actor,Vitals)
        weapon=self.combat.readied_weapon(inv)
        if not weapon or weapon.range<=1:self.combat.clear_aim();self._message("Ready a ranged or throwable weapon first.");return 1
        if dist>weapon.range:self._message(f"The target is beyond the useful range of your {weapon.name.lower()}.");return 1
        if weapon.ammo_item and inv.count(weapon.ammo_item)<=0:self._message(f"You have no {self.registry.items[weapon.ammo_item].name.lower()}.");return 1
        if c.z!=p.z:self.combat.clear_aim();self._message("The target is on another level.");return 1
        dx=c.x-p.x;dy=c.y-p.y
        self.state.player_facing_dx=0 if dx==0 else (1 if dx>0 else -1);self.state.player_facing_dy=0 if dy==0 else (1 if dy>0 else -1)
        aim_quality=self.state.player_aim_quality if self.state.player_aim_target==c.uid else 0
        aim_zone=self.state.player_aim_zone if self.state.player_aim_target==c.uid else "center"
        mods=combat_perks.direct(self.state,c,weapon,"shot",dist,v.stamina)
        recovery=combat_perks.recovery(mods,weapon)
        from worldseed.systems.pack_load import stamina_cost
        cost=stamina_cost(self.state,max(1,weapon.stamina_cost-mods["thrift"]))
        stamina_before=v.stamina;v.stamina=max(0,v.stamina-cost)
        flight=self.projectiles.resolve(p,target_pos,weapon,self.turn,c.uid)
        if flight.stopped_at is not None:
            impact=flight.stopped_at
            projectile_id=None
            if weapon.throwable:
                if inv.remove(weapon.id,1):
                    projectile_id=weapon.id
                    self.artifacts.release_thrown(weapon.id,inv,impact)
            elif weapon.ammo_item:
                inv.remove(weapon.ammo_item,1)
                if recovery and hash_u64(self.seed,"projectile-recovery",self.turn,weapon.id,c.uid,impact.x,impact.y)%100<recovery:
                    projectile_id=weapon.ammo_item
            if projectile_id:self._drop_projectile(projectile_id,impact)
            combat_perks.refund(v,mods,stamina_before-v.stamina,False)
            self._emit_visual_effect("projectile",p,impact,weapon_id=weapon.id,hit=False,blocked=True)
            self.combat.clear_aim();self.hunting.note_player_noise(p,92,self.turn,self.clock.minute,"weapon")
            obstacle=flight.cover_notes[-1] if flight.cover_notes else "cover"
            self._message(f"Your {weapon.name.lower()} strikes {obstacle} before reaching the target.");return 1
        before_wounds=len(c.wounds)
        from worldseed.systems import fighting
        skill=self.player_skill('hunting')+fighting.training_bonus(self,weapon,True,"Normal")
        msg=self.combat.ranged_attack_creature(c,inv,self.turn,dist,self.player_attribute('perception'),skill,weapon.id,aim_zone,aim_quality,stamina_before,flight.cover_penalty,mods=mods)
        fighting.train(self,weapon,True,"Normal",len(c.wounds)>before_wounds)
        alive=c.uid in self.state.creatures
        hit=(len(c.wounds)>before_wounds) if alive else True
        projectile_id=None;visual_impact=target_pos
        if weapon.throwable:
            if inv.remove(weapon.id,1):
                projectile_id=weapon.id
        elif weapon.ammo_item and recovery>0:
            roll=hash_u64(self.seed,"projectile-recovery",self.turn,weapon.id,c.uid,target_pos.x,target_pos.y)%100
            if roll<recovery:projectile_id=weapon.ammo_item
        if not hit:
            visual_impact=self.projectiles.miss_landing(p,target_pos,weapon,self.turn,c.uid)
        if projectile_id:
            embedded_in=''
            if hit and weapon.weapon_class in ("bow","javelin"):
                if alive:
                    embedded_in=c.uid
                    c.embedded_projectiles.append({"item_id":projectile_id,"weapon_id":weapon.id,"turn":self.turn,"part":c.wounds[-1].get("part","torso") if c.wounds else "torso"})
                else:
                    carcass=max((q for q in self.state.carcasses.values() if q.source_uid==c.uid),key=lambda q:q.killed_minute,default=None)
                    if carcass:
                        embedded_in=c.uid
                        carcass.embedded_items[projectile_id]=carcass.embedded_items.get(projectile_id,0)+1
                    else:self._drop_projectile(projectile_id,target_pos)
            elif hit:
                self._drop_projectile(projectile_id,target_pos)
            else:
                self._drop_projectile(projectile_id,visual_impact)
            if weapon.throwable:
                self.artifacts.release_thrown(weapon.id,inv,visual_impact,embedded_in)
        self._emit_visual_effect("projectile",p,visual_impact,weapon_id=weapon.id,hit=hit,blocked=False)
        self.combat.clear_aim()
        if alive:self.hunting.notify_attack(c,p,self.turn,self.clock.minute,loudness=92,hit=hit)
        else:self.hunting.note_player_noise(p,92,self.turn,self.clock.minute,"weapon")
        combat_perks.refund(v,mods,stamina_before-v.stamina,hit)
        if hit and alive:combat_perks.afflict(self,c,mods,False)
        penalty=combat_perks.cover_penalty(mods,flight.cover_penalty)
        if penalty and hit:msg+=f" Cover imposed a {penalty}-point shot penalty."
        self._message(msg);return 1

    def _drop_projectile(self,item_id:str,pos:WorldPos)->None:
        key=pos_key(pos.x,pos.y,pos.z);pile=self.state.ground_piles.get(key)
        if pile is None:pile=GroundPile(pos.x,pos.y,pos.z,{});self.state.ground_piles[key]=pile
        pile.items[item_id]=pile.items.get(item_id,0)+1

    def _set_hunting_stance(self,cmd:SetHuntingStanceCommand)->int:
        self.combat.clear_aim()
        self._message(self.hunting.set_player_stance(cmd.stance))
        return 1

    def _search_animal_home(self,cmd:SearchAnimalHomeCommand)->int:
        home=self.state.animal_homes.get(cmd.home_uid);p=self.player_pos
        if not home or not home.discovered:
            self._message("You cannot identify a searchable animal shelter there.");return 1
        if home.z!=p.z or abs(home.x-p.x)+abs(home.y-p.y)>1:
            self._message("Move within reach of the animal shelter before searching it.");return 1
        if not home.stored_items:
            self._message(f"You search the {home.kind}, but find no cached items.");return 4
        inv=self.entities.get(cmd.actor,Inventory);found=[]
        if reason:=pack_load.check(self.state,self.registry,inv,home.stored_items):
            self._message(reason);return 1
        for iid,n in sorted(list(home.stored_items.items())):
            if n<=0:continue
            inv.add(iid,n);item=self.registry.items.get(iid)
            found.append(f"{n} {item.name.lower() if item else iid}")
        home.stored_items.clear()
        self._message(f"You search the {home.kind} and recover "+", ".join(found)+".")
        return 6

    def _ready_weapon(self,cmd:ReadyWeaponCommand)->int:
        if cmd.actor != self.player_id:return 0
        self._message(self.combat.ready_weapon(cmd.item_id,self.entities.get(cmd.actor,Inventory),cmd.artifact_uid))
        if cmd.artifact_uid != "" and (cmd.artifact_uid != self.state.player_hand_artifact
                or cmd.item_id != (self.state.player_readied_weapon or self.state.player_held_tool)):
            return 0
        return 1

    def _clear_ready_weapon(self,cmd:ClearReadyWeaponCommand)->int:
        self._message(self.combat.clear_ready_weapon());return 1

    def _aim(self,cmd:AimCommand)->int:
        c=self.state.creatures.get(cmd.target_uid)
        if not c or c.hp<=0:self.combat.clear_aim();self._message("That target is no longer there.");return 1
        p=self.player_pos;dist=abs(c.x-p.x)+abs(c.y-p.y)
        if c.z!=p.z:self.combat.clear_aim();self._message("You cannot aim across levels.");return 1
        dx=c.x-p.x;dy=c.y-p.y;self.state.player_facing_dx=0 if dx==0 else (1 if dx>0 else -1);self.state.player_facing_dy=0 if dy==0 else (1 if dy>0 else -1)
        preview=self.projectiles.preview(p,WorldPos(c.x,c.y,c.z))
        if preview.blocked_at:self.combat.clear_aim();self._message("Solid terrain completely blocks that shot.");return 1
        v=self.entities.get(cmd.actor,Vitals)
        if v.stamina<=0:self._message("You are too exhausted to hold a steady aim.");return 1
        v.stamina=max(0,v.stamina-1)
        self._message(self.combat.aim_at(c,cmd.zone,self.player_attribute('perception'),self.player_skill('hunting'),dist));return 1
    def _plant(self, cmd: PlantCommand) -> bool:
        from worldseed.systems.cultivation import in_season, sow
        pos = self.entities.get(cmd.actor, Position).value
        crop = self.registry.crops.get(cmd.crop_id)
        if not crop:
            self._message("Unknown crop.")
            return False
        key = pos_key(pos.x, pos.y, pos.z)
        if key in self.state.crops:
            self._message("Something is already planted here.")
            return False
        field = self.settlement_physicalization.field_at(pos)
        if field is None and self.world.tile_at(pos).terrain_id != "core:tilled_soil":
            self._message("Till this tile with a hoe or digging stick before planting.")
            return False
        if not in_season(crop, self.clock.minute):
            self._message(f"{crop.name} grows in {' and '.join(crop.seasons)}. Keep the seed for planting season.")
            return False
        inv = self.entities.get(cmd.actor, Inventory)
        if not inv.remove(crop.seed_item, 1):
            self._message(f"You need one {self.registry.items[crop.seed_item].name.lower()}.")
            return False
        plot = sow(self.state, crop, pos, self.clock.minute, crops=self.registry.crops,
                   field=field if getattr(self.world, "settlement_plan_version", 0) >= 19 else None)
        plot.player_sown = True
        field_perks.sow_bonus(self.state,crop,plot,self.state.soils[key])
        note = " Repeated crops or disease have stressed this soil." if plot.disease else ""
        self._message(f"You plant {crop.name}. {inv.count(crop.seed_item)} seeds left.{note}")
        return True

    def _harvest(self, cmd: HarvestCommand, result: TickResult|None=None) -> bool:
        from worldseed.systems.cultivation import growth_percent, in_season, reap, sow, yield_counts
        pos = self.entities.get(cmd.actor, Position).value
        plot = self.state.crops.get(pos_key(pos.x, pos.y, pos.z))
        if not plot:
            self._message("There is no crop here.")
            return False
        crop = self.registry.crops[plot.crop_id]
        if not plot.mature:
            self._message(f"{crop.name} is {growth_percent(crop, plot)}% grown. Check the plot before harvesting.")
            return False
        # The plant's potential belongs to its sowing, so waiting a turn cannot
        # reroll it. Subsequent weather, disease and soil still affect the yield.
        from worldseed.systems import harvest_rights
        status, town, owner, field_uid = harvest_rights.permission(self, plot)
        roll = hash_u64(self.seed, "player-crop-yield", crop.id, pos.x, pos.y, pos.z, plot.planted_minute)
        base = crop.yield_min + roll % max(1, crop.yield_max - crop.yield_min + 1)
        skill = self.player_skill("farming")
        amount, seeds = yield_counts(self.state, plot, base, skill)
        amount, seeds = field_perks.crop_bonus(self.state,crop,roll,amount,seeds)
        inv = self.entities.get(cmd.actor, Inventory)
        bundle = (crop.harvest_item in ("core:wheat", "core:barley", "core:flax") and amount >= 4
                  and hauling.can_drop_yield(self,crop.harvest_item,amount,pos))
        replant = status in ("order","staff") and seeds > 0 and in_season(crop,self.clock.minute)
        goods = {crop.seed_item:seeds-int(replant)}
        if not bundle:
            goods[crop.harvest_item] = goods.get(crop.harvest_item,0)+amount
        if reason := pack_load.check(self.state,self.registry,inv,goods):
            self._message(reason)
            return False
        reap(self.state,plot,base,skill)
        note = "Rotate crops to reduce disease."
        if status in ("order", "staff"):
            note = "Harvest job complete." if status == "order" else "Gathered for the farm."
            if replant:
                sow(self.state, crop, pos, self.clock.minute, crops=self.registry.crops,
                    field=self.settlement_physicalization.field_at(pos))
                seeds -= 1
                note += " Replanted one seed for the farm."
        holder = "player"
        if bundle and hauling.bulky_yield(self, "bundle", crop.harvest_item, amount, pos):
            holder = hauling.loads(self.state, hauling.ground(pos))[0].uid
        else:
            inv.add(crop.harvest_item, amount)
            if result is not None:
                result.events.append(GatheredEvent(cmd.actor,pos,crop.harvest_item,amount))
        if seeds:
            inv.add(crop.seed_item, seeds)
            if result is not None:
                result.events.append(GatheredEvent(cmd.actor,pos,crop.seed_item,seeds))
        if status == "theft":
            note = harvest_rights.report(self, town, owner, field_uid, crop, amount, seeds, holder)
        self._message(f"Harvested {amount} {self.registry.items[crop.harvest_item].name.lower()} and {seeds} seeds. {note}")
        return True

    def till(self) -> bool:
        if self.interiors.player_presence() is not None:
            self._message("Tilling requires outdoor soil.")
            return False
        pos = self.player_pos
        key = pos_key(pos.x, pos.y, pos.z)
        tile = self.world.tile_at(pos)
        if key in self.state.crops or key in self.state.structures or key in self.state.containers:
            self._message("This tile is occupied. Find open soil.")
            return False
        if tile.terrain_id == "core:tilled_soil" or self.settlement_physicalization.field_at(pos):
            self._message("Already tilled. Choose a seed to plant.")
            return False
        inv = self.entities.get(self.player_id, Inventory)
        if self.resources.tool_power(inv, "till") < 1:
            self._message("Equip a digging stick, hoe, or other tilling tool.")
            return False
        if "soil" not in tile.terrain.tags:
            self._message("This ground cannot be tilled.")
            return False
        self.world.set_terrain(pos, "core:tilled_soil")
        if key not in self.state.soils:
            fert = self.world.generator.sample_fields(pos).fertility*100//65535
            self.state.soils[key] = SoilState(pos.x, pos.y, pos.z, max(25,fert), max(25,fert*4//5),
                                             max(25,fert*9//10), max(20,fert//2))
        field_perks.enrich(self.state,self.state.soils[key])
        self._message("You till the soil. Plant an in-season seed here.")
        return True

    def irrigate(self) -> bool:
        if self.interiors.player_presence() is not None:
            self._message("Irrigation requires outdoor soil.")
            return False
        pos = self.player_pos
        channel = self.state.channels.get(pos_key(pos.x, pos.y, pos.z))
        if channel:
            from worldseed.systems.irrigation import water_channel
            return water_channel(self, channel)
        plot = self.state.crops.get(pos_key(pos.x, pos.y, pos.z))
        if not plot or plot.mature:
            self._message("Only growing crops need irrigation.")
            return False
        if plot.moisture >= 85:
            self._message("The soil is already wet. More water risks harming the crop.")
            return False
        nearby = self._water_available(pos)
        if not nearby and not self.entities.get(self.player_id, Inventory).remove("core:clean_water", 1):
            self._message("Irrigation needs nearby freshwater, a well or one carried clean water.")
            return False
        rank=field_perks.ranks(self.state,"farming")
        from worldseed.systems.cultivation import irrigate_plot
        shared, stored = irrigate_plot(self.state, plot, 35 + 2*rank("water"))
        plot.disease=max(0,plot.disease-rank("care"))
        plot.health=min(100,plot.health+2*rank("health"))
        source = "nearby water" if nearby else "one carried clean water"
        detail = f" Shared {shared} with adjacent beds." if shared else ""
        if stored:
            detail += f" Stored {stored} at the roots."
        self._message(f"Irrigated with {source}. Moisture is now {plot.moisture}%.{detail}")
        return True

    def _attack(self,cmd:AttackCommand)->None:
        origin=self.player_pos;p=origin.moved(cmd.dx,cmd.dy);distance=abs(cmd.dx)+abs(cmd.dy)
        self.state.player_facing_dx=0 if cmd.dx==0 else (1 if cmd.dx>0 else -1);self.state.player_facing_dy=0 if cmd.dy==0 else (1 if cmd.dy>0 else -1)
        target=min((c for c in self.state.creatures.values() if c.z==p.z and c.x==p.x and c.y==p.y),key=lambda c:c.hp,default=None)
        if not target:self._message("There is nothing there to attack.");return
        inv=self.entities.get(cmd.actor,Inventory);v=self.entities.get(cmd.actor,Vitals);weapon=self.combat.readied_weapon(inv)
        if weapon and "ranged" in weapon.tags and not weapon.throwable:self._message(f"The {weapon.name.lower()} is not suited to melee. Ready a melee weapon or lower it to fight unarmed.");return
        reach=weapon.reach if weapon else 1
        if distance<1 or distance>reach:self._message("That target is beyond your current melee reach.");return
        if distance>1 and not self._visible_from(origin,p):self._message("Something blocks the line of your thrust.");return
        mode=cmd.mode if cmd.mode in self.combat.available_melee_modes(weapon) else "standard"
        mods=combat_perks.direct(self.state,target,weapon,mode,distance,v.stamina)
        stamina_before=v.stamina;cost=self.combat.melee_stamina_cost(weapon,mode,mods=mods)
        if v.stamina<=0:self._message("You are too exhausted to attack effectively.");return
        v.stamina=max(0,v.stamina-cost)
        before_wounds=len(target.wounds);self.combat.clear_aim()
        msg=self.combat.attack_creature(target,inv,self.turn,distance,stamina_before,mode,mods=mods)
        hit=target.uid not in self.state.creatures or len(target.wounds)>before_wounds
        combat_perks.refund(v,mods,stamina_before-v.stamina,hit)
        from worldseed.systems import fighting
        fighting.train(self,weapon,False,"Aggressive" if mode=="power" else "Normal",hit)
        self._emit_visual_effect("melee",origin,p,weapon_id=weapon.id if weapon else "",mode=mode,hit=hit)
        if target.uid in self.state.creatures:
            self.hunting.notify_attack(target,origin,self.turn,self.clock.minute,loudness=42,hit=hit)
            if hit:combat_perks.afflict(self,target,mods,False)
            if hit and mode=="power" and not mods["push"]:
                mass=(weapon.mass_g if weapon else 0);strength=self.player_attribute("strength")
                force=max(0,strength*2+mass//450+(weapon.weapon_damage if weapon else 3))
                if force>=22:
                    for extra in self._push_creature_from(target,origin,1,force):self._message(extra)
        self._message(msg)
    def _guard(self,cmd:GuardCommand)->int:
        shield=self.combat.equipped_shield();v=self.entities.get(cmd.actor,Vitals)
        if not shield:self._message("Equip a shield in your off hand before guarding.");return 1
        cost=combat_reactions.cost(self.state,"guard",max(1,shield.shield_stamina_cost//2))
        if v.stamina<=0:self._message("You are too exhausted to establish a shield guard.");return 1
        v.stamina=max(0,v.stamina-cost);self.state.player_guarding=True;self.state.player_defense_mode="guard";self.state.player_defense_quality=self.combat.shield_coverage_chance("torso","melee",v.stamina,self.state.player_facing_dx,self.state.player_facing_dy)
        self._message(f"You raise the {shield.name.lower()}, widening your interception coverage.");return 1

    def _dodge(self,cmd:DodgeCommand)->int:
        v=self.entities.get(cmd.actor,Vitals)
        cost=combat_reactions.cost(self.state,"dodge",4)
        if v.stamina<cost:self._message("You are too exhausted to commit to an evasive step.");return 1
        stride=combat_reactions.steps(talents.power(self.state,"evasion","stride"),2)
        if self.combat.leg_injury_penalty()>=6+stride:self._message("Your leg injuries make a committed dodge unsafe.");return 1
        v.stamina=max(0,v.stamina-cost);self.state.player_guarding=False;self.state.player_defense_mode="dodge"
        self.state.player_defense_quality=self.combat.active_defense_base("dodge",v,"melee",10)
        self._message(f"You shift your weight into an evasive stance ({self.state.player_defense_quality}% base melee evade window).");return 1

    def _parry(self,cmd:ParryCommand)->int:
        inv=self.entities.get(cmd.actor,Inventory);v=self.entities.get(cmd.actor,Vitals);weapon=self.combat.readied_weapon(inv)
        if not weapon or ("ranged" in weapon.tags and not weapon.throwable):
            self._message("Ready a melee-capable weapon before attempting a parry.");return 1
        cost=combat_reactions.cost(self.state,"parry",max(2,self.combat.melee_stamina_cost(weapon,"quick")//2))
        if v.stamina<cost:self._message("You are too exhausted to hold a reliable parry line.");return 1
        v.stamina=max(0,v.stamina-cost);self.state.player_guarding=False;self.state.player_defense_mode="parry"
        self.state.player_defense_quality=self.combat.active_defense_base("parry",v,"melee",10)
        self._message(f"You set the {weapon.name.lower()} for a parry ({self.state.player_defense_quality}% base interception window).");return 1

    def _brace(self,cmd:BraceCommand)->int:
        shield=self.combat.equipped_shield();v=self.entities.get(cmd.actor,Vitals)
        if not shield:self._message("Equip a shield before bracing.");return 1
        cost=combat_reactions.cost(self.state,"brace",max(2,shield.shield_stamina_cost))
        if v.stamina<cost:self._message("You are too exhausted to brace the shield firmly.");return 1
        v.stamina=max(0,v.stamina-cost);self.state.player_guarding=True;self.state.player_defense_mode="brace"
        self.state.player_defense_quality=min(100,shield.shield_stability+min(20,self.player_skill("shield"))
                                              +3*talents.power(self.state,"shield","ground"))
        self._message(f"You plant your stance behind the {shield.name.lower()}, sacrificing coverage for stronger impact control.");return 1

    def _shield_bash(self,cmd:ShieldBashCommand)->int:
        shield=self.combat.equipped_shield();v=self.entities.get(cmd.actor,Vitals)
        if not shield:self._message("Equip a shield before attempting a bash.");return 1
        origin=self.player_pos;target_pos=origin.moved(cmd.dx,cmd.dy);distance=abs(cmd.dx)+abs(cmd.dy)
        if distance!=1:self._message("A shield bash only reaches an adjacent target.");return 1
        target=min((c for c in self.state.creatures.values() if c.hp>0 and (c.x,c.y,c.z)==(target_pos.x,target_pos.y,target_pos.z)),key=lambda c:c.hp,default=None)
        if not target:self._message("There is nothing there to bash.");return 1
        cost=combat_reactions.cost(self.state,"bash",max(3,shield.shield_stamina_cost+2))
        if v.stamina<cost:self._message("You are too exhausted to drive the shield forward.");return 1
        self.state.player_facing_dx=0 if cmd.dx==0 else (1 if cmd.dx>0 else -1);self.state.player_facing_dy=0 if cmd.dy==0 else (1 if cmd.dy>0 else -1)
        stamina_before=v.stamina;v.stamina=max(0,v.stamina-cost);before=len(target.wounds)
        msg=self.combat.shield_bash(target,self.turn,stamina_before)
        hit=target.uid not in self.state.creatures or len(target.wounds)>before
        self._emit_visual_effect("bash",origin,target_pos,weapon_id=shield.id,hit=hit)
        if target.uid in self.state.creatures:
            self.hunting.notify_attack(target,origin,self.turn,self.clock.minute,loudness=55,hit=hit)
            if hit:
                if target.staggered_until_turn==self.turn+1:
                    target.staggered_until_turn+=combat_reactions.steps(talents.power(self.state,"shield","sweep"),6)
                shove=talents.power(self.state,"shield","shove")
                force=shield.shield_block*2+shield.shield_stability//4+self.player_attribute("strength")+2*shove
                if force>=18:
                    for extra in self._push_creature_from(target,origin,1+int(shove>=8),force):self._message(extra)
        self._message(msg);return 1

    def _disengage(self,cmd:DisengageCommand)->int:
        if abs(cmd.dx)+abs(cmd.dy)!=1:self._message("Choose one adjacent retreat direction.");return 1
        pc=self.entities.get(cmd.actor,Position);v=self.entities.get(cmd.actor,Vitals);old=pc.value;new=old.moved(cmd.dx,cmd.dy)
        threats=[c for c in self.state.creatures.values() if c.hp>0 and c.z==old.z and abs(c.x-old.x)+abs(c.y-old.y)==1]
        if not threats:self._message("There is no adjacent threat to disengage from.");return 1
        old_min=min(abs(c.x-old.x)+abs(c.y-old.y) for c in threats);new_min=min(abs(c.x-new.x)+abs(c.y-new.y) for c in threats)
        if new_min<=old_min:self._message("A disengage must create space from the adjacent threat.");return 1
        terrain=self.world.tile_at(new).terrain;world_pass=self.world.is_passable(new) or "water" in terrain.tags
        occupied=any(c.hp>0 and (c.x,c.y,c.z)==(new.x,new.y,new.z) for c in self.state.creatures.values())
        security=getattr(self,"property_security",None)
        if occupied or (self.resources.blocks_movement(new) and not self.settlement_physicalization.clears_natural_feature(new)) or bool(security and security.blocks_player(new)) or not self.building.passable(new,world_pass) or (not self.environment.fluid_passable(new) and "water" not in terrain.tags):
            self._message("You have no clear retreat path in that direction.");return 1
        from worldseed.systems.pack_load import stamina_cost
        cost=stamina_cost(self.state,5+self.combat.leg_injury_penalty())
        if v.stamina<cost:self._message("You are too exhausted to disengage cleanly.");return 1
        v.stamina-=cost;pc.value=new;self.combat.clear_aim();self.state.player_disengage_turn=self.turn+1
        self.state.player_facing_dx=cmd.dx;self.state.player_facing_dy=cmd.dy
        self.hunting.note_player_noise(new,max(18,self.hunting.movement_noise(new)-8),self.turn,self.clock.minute,"disengage")
        self._message(f"You disengage one step, opening space from the threat ({cost} stamina).");return 1

    def _arena_command(self,cmd)->None:
        inv=self.entities.get(cmd.actor,Inventory);v=self.entities.get(cmd.actor,Vitals);p=self.player_pos
        if isinstance(cmd,ArenaSpawnItemCommand):msg=self.arena.spawn_item(inv,cmd.item_id,cmd.amount)
        elif isinstance(cmd,ArenaSpawnCreatureCommand):msg=self.arena.spawn_creature(p,cmd.species_id,cmd.dx,cmd.dy)
        elif isinstance(cmd,ArenaSetStatCommand):msg=self.arena.set_stat(cmd.stat_type,cmd.key,cmd.value)
        elif isinstance(cmd,ArenaInjuryCommand):msg=self.arena.injury(v,cmd.preset)
        elif isinstance(cmd,ArenaPresetCommand):msg=self.arena.preset(cmd.preset,p,inv,v)
        elif isinstance(cmd,ArenaClearCommand):msg=self.arena.clear(v,cmd.heal)
        elif isinstance(cmd,ArenaIncomingHitCommand):
            part=cmd.part if cmd.part in self.state.player_body_parts else "torso"
            prior_mode=self.state.player_defense_mode;prior_guard=self.state.player_guarding
            mode=cmd.defense_mode if cmd.defense_mode in ("","guard","dodge","parry","brace") else ""
            self.state.player_defense_mode=mode;self.state.player_guarding=mode in ("guard","brace")
            msg=self.combat.resolve_player_hit(v,part,max(1,cmd.damage),cmd.damage_type,cmd.attack_kind,self.turn,"Arena test strike","arena:launcher",cmd.source_dx,cmd.source_dy,2 if cmd.damage_type in ("cut","pierce") else 0,10 if cmd.damage_type=="blunt" else 0)
            self.state.player_defense_mode=prior_mode;self.state.player_guarding=prior_guard
        else:msg="Unknown arena command."
        self._message(msg)

    def _magic_project(self,effects:dict)->None:
        pos=self.player_pos;targets=[c for c in self.state.creatures.values() if c.z==pos.z and abs(c.x-pos.x)+abs(c.y-pos.y)<=4]
        if not targets:self._message("The projected force dissipates without a target.");return
        target=min(targets,key=lambda c:abs(c.x-pos.x)+abs(c.y-pos.y));target.hp-=effects["potency"]*6
        if target.hp<=0:self.state.creatures.pop(target.uid,None);self._message("Arcane force kills the creature.")


    def _equip(self,cmd:EquipCommand)->None:
        from worldseed.systems.gear_slots import fitting
        if cmd.actor!=self.player_id:return
        inv=self.entities.get(cmd.actor,Inventory);item=self.registry.items.get(cmd.item_id)
        if not item or not item.equip_slot:self._message("That item cannot be equipped.");return
        if inv.count(cmd.item_id)<=0:self._message("You are not carrying that item.");return
        if item.equip_slot=="offhand":
            ready=self.combat.readied_weapon(inv) or self.registry.items.get(self.state.player_held_tool)
            if ready and ready.two_handed:self._message(f"Lower the {ready.name.lower()} before equipping an off-hand item.");return
        equipment=self.state.player_equipment
        slot,displaced=fitting(equipment,item,cmd.slot)
        if not slot:self._message("That item does not fit this slot.");return
        artifact=None
        if item.category=="armor" or "durable" in item.tags or slot=="body":
            choices=self.artifacts.trade_candidates(cmd.item_id,"player")
            artifact=choices[0] if choices else None
            if artifact is None and "durable" in item.tags:
                artifact=self.artifacts.create(cmd.item_id,"legacy or market maker",self.clock.minute,quality_hint=50)
        inv.remove(cmd.item_id,1)
        for key in displaced:
            inv.add(equipment.pop(key),1)
            self.state.player_equipped_artifacts.pop(key,None)
        equipment[slot]=cmd.item_id
        if artifact:self.state.player_equipped_artifacts[slot]=artifact.uid
        self._message(f"You equip {artifact.name if artifact else item.name.lower()} on your {slot.replace('_',' ')}." + (f" [{artifact.condition}% condition]" if artifact else ""))

    def _unequip(self,cmd:UnequipCommand)->None:
        from worldseed.systems.gear_slots import storage_key
        if cmd.actor!=self.player_id:return
        # A left or right slot may refer to one physical set in an older save.
        slot=storage_key(self.state.player_equipment,cmd.slot)
        iid=self.state.player_equipment.pop(slot,None)
        if not iid:self._message("Nothing is equipped in that slot.");return
        self.state.player_equipped_artifacts.pop(slot,None)
        self.entities.get(cmd.actor,Inventory).add(iid,1);self._message(f"You remove {self.registry.items[iid].name.lower()}.")

    def _read_book(self,cmd:ReadBookCommand)->str:
        from worldseed.systems.reading import study
        success, notice = study(self, cmd)
        self._message(notice)
        return notice if success else ""

    def _player_trade_quote(self,settlement_id:str,item_id:str,buy:bool,amount:int)->tuple[int,tuple[str,...]]:
        base=self.economy.trade_price(settlement_id,item_id,buy)
        bargain=min(22,self.player_skill('trading')*2+(5 if self.has_talent('haggler') else 0)+self.player_skill('persuasion')//2)
        if not buy:
            bargain=min(22,bargain+workshop_perks.product_rank(self.state,item_id,'market'))
        factor=(100-bargain) if buy else (100+bargain)
        unit=max(1,(base*factor)//100)
        if self.state.player_talent_tree.get("trading"):
            from worldseed.systems import trade_perks
            item=self.registry.items[item_id]
            extra=trade_perks.market_edge(self.state,self.state.settlements[settlement_id],item,buy,amount)
            unit=trade_perks.adjust_price(self,settlement_id,item,buy,unit,extra)
        owner=settlement_id if buy else 'player'
        return self.artifacts.trade_quote(item_id,owner,amount,unit)

    def player_trade_price(self, settlement_id:str, item_id:str, buy:bool)->int:
        """First actual unit's price; use player_trade_total for mixed stacks."""
        return self._player_trade_quote(settlement_id,item_id,buy,1)[0]

    def player_trade_total(self,settlement_id:str,item_id:str,buy:bool,amount:int)->int:
        return self._player_trade_quote(settlement_id,item_id,buy,amount)[0]

    def player_barter_value(self, settlement_id:str, goods:dict[str,int], offered:bool)->int:
        return sum(
            self.player_trade_total(settlement_id,iid,not offered,max(0,int(qty)))
            for iid,qty in goods.items()
            if qty>0
        )

    def player_barter_balance(self, settlement_id:str, offered:dict[str,int], requested:dict[str,int])->int:
        return self.player_barter_value(settlement_id,offered,True)-self.player_barter_value(settlement_id,requested,False)

    def _buy(self,cmd:BuyCommand)->None:
        town=self.state.settlements.get(cmd.settlement_id);inv=self.entities.get(cmd.actor,Inventory)
        if not town or not can_settle(self,town):self._message("You are not close enough to that market.");return
        if type(cmd.amount) is not int or cmd.amount<=0:self._message("Choose a positive whole quantity.");return
        if town.stocks.get(cmd.item_id,0)<cmd.amount:self._message("The market cannot supply that quantity.");return
        price,artifact_uids=self._player_trade_quote(town.uid,cmd.item_id,True,cmd.amount)
        if inv.count("core:copper_coin")<price:self._message(f"You need {price} copper coins.");return
        if reason:=pack_load.check(self.state,self.registry,inv,{cmd.item_id:cmd.amount},{"core:copper_coin":price}):
            self._message(reason);return
        inv.remove("core:copper_coin",price);inv.add(cmd.item_id,cmd.amount);town.stocks[cmd.item_id]-=cmd.amount;town.wealth+=price
        for _ in range(cmd.amount):
            self.metallurgy.transfer_one(cmd.item_id,town.uid,"player",self.clock.minute)
        for uid in artifact_uids:self.artifacts.transfer_uid(uid,"player",self.clock.minute,"purchased")
        from worldseed.systems import meal_quality
        meal_quality.move(self.state, {cmd.item_id:cmd.amount}, town.uid, "player")
        if cmd.item_id=="core:book":
            from worldseed.systems.household_goods import trade_books
            trade_books(self,town,cmd.amount,buy=True,book_uid=cmd.book_uid)
        self.economy.record_transaction(
            town.uid,"player_buy","player",town.uid,copper_value=price,
            minute=self.clock.minute,requested={cmd.item_id:cmd.amount},
        )
        player_training.practice(self,"trading",2)
        self.economy.update_prices();self._message(f"You buy {cmd.amount} {self.registry.items[cmd.item_id].name} for {price}c.")
    def _sell(self,cmd:SellCommand)->None:
        town=self.state.settlements.get(cmd.settlement_id);inv=self.entities.get(cmd.actor,Inventory)
        if not town or not can_settle(self,town):self._message("You are not close enough to that market.");return
        if type(cmd.amount) is not int or cmd.amount<=0:self._message("Choose a positive whole quantity.");return
        from worldseed.systems.artifacts import available_inventory_quantity
        if available_inventory_quantity(self.state,inv,cmd.item_id)<cmd.amount:
            self._message("You do not carry that many unequipped items.");return
        from worldseed.systems import stolen_goods
        if stolen_goods.refused(self, inv, cmd.item_id, cmd.amount, town.uid, market=True):
            self._message("The market recognizes stolen goods. Bring clean stock or wait 30 days.");return
        price,artifact_uids=self._player_trade_quote(town.uid,cmd.item_id,False,cmd.amount)
        if town.wealth<price:self._message("The market lacks enough coin to buy that.");return
        if reason:=pack_load.check(self.state,self.registry,inv,{"core:copper_coin":price},{cmd.item_id:cmd.amount}):
            self._message(reason);return
        inv.remove(cmd.item_id,cmd.amount);inv.add("core:copper_coin",price);town.stocks[cmd.item_id]=town.stocks.get(cmd.item_id,0)+cmd.amount;town.wealth-=price
        for _ in range(cmd.amount):
            self.metallurgy.transfer_one(cmd.item_id,"player",town.uid,self.clock.minute)
        for uid in artifact_uids:self.artifacts.transfer_uid(uid,town.uid,self.clock.minute,"sold")
        from worldseed.systems import meal_quality
        meal_quality.move(self.state, {cmd.item_id:cmd.amount}, "player", town.uid)
        stolen_goods.sold(self,cmd.item_id,cmd.amount,town.uid,market=True)
        if cmd.item_id=="core:book":
            from worldseed.systems.household_goods import trade_books
            trade_books(self,town,cmd.amount,buy=False,book_uid=cmd.book_uid)
        self.economy.record_transaction(
            town.uid,"player_sell","player",town.uid,copper_value=price,
            minute=self.clock.minute,offered={cmd.item_id:cmd.amount},
        )
        player_training.practice(self,"trading",2)
        self.economy.update_prices();self._message(f"You sell {cmd.amount} {self.registry.items[cmd.item_id].name} for {price}c.")


    def _barter(self,cmd:BarterCommand)->None:
        town=self.state.settlements.get(cmd.settlement_id);inv=self.entities.get(cmd.actor,Inventory)
        if not town or not can_settle(self,town):
            self._message("You are not close enough to that market.");return
        if not town.barter_enabled:
            self._message("This market is not accepting barter.");return
        offered=max(1,int(cmd.offered_amount));requested=max(1,int(cmd.requested_amount))
        if cmd.offered_item==cmd.requested_item:
            self._message("A barter needs different offered and requested goods.");return
        from worldseed.systems.artifacts import available_inventory_quantity
        if available_inventory_quantity(self.state,inv,cmd.offered_item)<offered:
            self._message("You do not have the offered quantity.");return
        if town.stocks.get(cmd.requested_item,0)<requested:
            self._message("The market cannot supply the requested quantity.");return
        from worldseed.systems import stolen_goods
        if stolen_goods.refused(self, inv, cmd.offered_item, offered, town.uid, market=True):
            self._message("That market recognizes its stolen goods. Try again after 30 days.");return
        offer={cmd.offered_item:offered};request={cmd.requested_item:requested}
        balance=self.player_barter_balance(town.uid,offer,request)
        if balance<0:
            self._message(f"The offer is short by {-balance}c of local market value.");return
        if reason:=pack_load.check(self.state,self.registry,inv,request,offer):
            self._message(reason);return
        # Preserve the same per-instance ownership used by the value quote.
        artifact_system=getattr(self,'artifacts',None)
        offered_uids=tuple(a.uid for a in artifact_system.trade_candidates(cmd.offered_item,'player')[:offered]) if artifact_system else ()
        requested_uids=tuple(a.uid for a in artifact_system.trade_candidates(cmd.requested_item,town.uid)[:requested]) if artifact_system else ()
        inv.remove(cmd.offered_item,offered);inv.add(cmd.requested_item,requested)
        town.stocks[cmd.offered_item]=town.stocks.get(cmd.offered_item,0)+offered
        town.stocks[cmd.requested_item]-=requested
        stolen_goods.sold(self,cmd.offered_item,offered,town.uid,market=True)
        if "core:book" in (cmd.requested_item,cmd.offered_item):
            from worldseed.systems.household_goods import trade_books
            buy = cmd.requested_item == "core:book"
            trade_books(self,town,requested if buy else offered,buy=buy)
        value=self.player_barter_value(town.uid,request,False)
        from worldseed.systems import meal_quality
        meal_quality.move(self.state, offer, "player", town.uid)
        meal_quality.move(self.state, request, town.uid, "player")
        if artifact_system:
            for uid in offered_uids:artifact_system.transfer_uid(uid,town.uid,self.clock.minute,'bartered')
            for uid in requested_uids:artifact_system.transfer_uid(uid,'player',self.clock.minute,'bartered')
            for _ in range(offered):self.metallurgy.transfer_one(cmd.offered_item,'player',town.uid,self.clock.minute)
            for _ in range(requested):self.metallurgy.transfer_one(cmd.requested_item,town.uid,'player',self.clock.minute)
        self.economy.record_transaction(
            town.uid,"player_barter","player",town.uid,copper_value=value,
            minute=self.clock.minute,offered=offer,requested=request,
        )
        self.economy.update_prices()
        offered_name=self.registry.items[cmd.offered_item].name
        requested_name=self.registry.items[cmd.requested_item].name
        player_training.practice(self, "trading", 2)
        self._message(f"You barter {offered} {offered_name} for {requested} {requested_name}.")

    def stealth_snapshot(self)->dict:
        snap=self.stealth.snapshot(
            self.player_pos,self.clock.minute,active=bool(self.state.player_stealth_mode)
        )
        if self.state.player_trespass_property_id:
            snap["security"]=self.property_security.summary(self.state.player_trespass_property_id)
        return snap

    def _toggle_stealth(self,cmd:ToggleStealthCommand)->None:
        enabled=(not self.state.player_stealth_mode) if cmd.enabled is None else bool(cmd.enabled)
        self.hunting.set_player_stance("stalk" if enabled else "normal")
        if not enabled:
            if self.state.player_casing_property_id:
                self.casing.stop()
            self._message("You leave stealth mode and move normally.")
            return
        snap=self.stealth.snapshot(self.player_pos,self.clock.minute,active=True)
        seen=len(snap.get("seen_by",()))
        if seen:
            self._message(f"You enter stealth mode, but {seen} observer{'s' if seen!=1 else ''} currently has line of sight.")
        else:
            self._message("You enter stealth mode. Observer sight cones are now visible.")

    def _can_pick(self,cmd):
        from worldseed.systems.lockpicking import STANCES
        if self.state.player_hunting_stance not in STANCES:
            self._message("Choose Sneak or Aggressive stance before picking the lock.")
            return False
        return type(cmd.actor) is int and cmd.actor==self.player_id

    def _lockpick_door(self,cmd:LockpickDoorCommand)->int:
        if not self._can_pick(cmd):return 0
        inv=self.entities.get(cmd.actor,Inventory)
        ok,msg,minutes=self.property_security.attempt_lockpick(
            cmd.door_uid,inv,self.player_pos,self.clock.minute,self.stealth,
            self.player_skill("lockpicking"),self.player_attribute("dexterity"),cmd.stops,
        )
        if minutes:
            from worldseed.systems.lockpicking import learn
            learn(self,ok)
        self._message(msg)
        if not minutes:return 0
        for security_message in self.property_security.update_response(
            self.player_pos,self.clock.minute,self.stealth
        ):
            self._message(security_message)
        return max(1,int(minutes or MINUTES_PER_ACTION))

    def _lockpick_container(self,cmd:LockpickContainerCommand)->int:
        if not self._can_pick(cmd):return 0
        if self._command_container(cmd.container_uid) is None:
            self._message("Move next to the storage first; walls block interaction.");return 0
        inv=self.entities.get(cmd.actor,Inventory)
        ok,msg,minutes=self.property_storage.attempt_lockpick(
            cmd.container_uid,inv,self.clock.minute,self.player_skill("lockpicking"),
            self.player_attribute("dexterity"),cmd.stops)
        if minutes:
            from worldseed.systems.lockpicking import learn
            learn(self,ok)
        self._message(msg)
        return minutes

    def _set_door_lock(self,cmd:SetDoorLockCommand)->int:
        ok,msg=self.property_security.set_locked_with_key(cmd.door_uid,"player",cmd.locked);self._message(msg);return 1

    def _set_container_lock(self,cmd:SetContainerLockCommand)->int:
        if self._command_container(cmd.container_uid) is None:
            self._message("Move next to the storage first; walls block interaction.");return 0
        ok,msg=self.property_storage.set_locked_with_key(cmd.container_uid,"player",cmd.locked);self._message(msg);return 1

    def _transfer_key(self,cmd:TransferKeyCommand)->int:
        ok=self.physical_keys.transfer(cmd.key_uid,"player",cmd.to_actor_uid);self._message("You hand over the key." if ok else "You do not possess that key.");return 1

    def _duplicate_key(self,cmd:DuplicateKeyCommand)->int:
        key=self.state.physical_keys.get(cmd.key_uid);inv=self.entities.get(cmd.actor,Inventory)
        if key is None or key.owner_uid!="player":self._message("You do not possess that key.");return 1
        if "core:forge" not in self.building.nearby_station_ids(self.player_pos):self._message("You need a forge to duplicate a key.");return 1
        if inv.count("core:iron_bloom")<1:self._message("You need an iron bloom to forge a duplicate key.");return 1
        inv.remove("core:iron_bloom",1);copy=self.physical_keys.duplicate(cmd.key_uid,"player",self.clock.minute)
        if copy is None:inv.add("core:iron_bloom",1);self._message("You cannot duplicate that key.");return 1
        player_training.practice(self, "smithing", 4)
        self._message(f"You forge a duplicate of {key.label}.");return 30

    def _force_door(self,cmd:ForceDoorCommand)->int:
        if not self._require_aggressive_stance():return 0
        inv=self.entities.get(cmd.actor,Inventory)
        ok,msg,minutes,noise=self.property_security.force_entry(
            cmd.door_uid,inv,self.player_pos,self.clock.minute,self.stealth,
            self.player_attribute("strength"),
        )
        self._message(msg)
        door=self.property_security.door_by_id(cmd.door_uid)
        if door is not None and noise:
            self.hunting.note_player_noise(
                WorldPos(door.x,door.y,door.z),int(noise),self.turn,self.clock.minute,
                "forced_entry",
            )
        for security_message in self.property_security.update_response(
            self.player_pos,self.clock.minute,self.stealth
        ):
            self._message(security_message)
        return max(1,int(minutes or MINUTES_PER_ACTION))

    def _start_casing(self,cmd:StartCasingCommand)->None:
        # Retain the command type for older clients/replays without allowing
        # it to change stance, intel, relationships, or security response.
        self.state.player_casing_property_id=""
        self._message("Casing is disabled. Select Sneak mode to attempt theft.")

    def _stop_casing(self,cmd:StopCasingCommand)->None:
        self._message(self.casing.stop())

    def _require_aggressive_stance(self)->bool:
        if self.state.player_hunting_stance=="aggressive":return True
        self._message("Switch to Aggressive Stance before bashing a door.")
        return False

    def _steal_container(self,cmd:StealContainerCommand,received=None)->None:
        if cmd.via_minigame and (cmd.actor!=self.player_id or type(cmd.amount) is not int or cmd.amount!=1):
            self._message("Only the player can lift one piece at a time.");return
        if self.state.player_hunting_stance!="stalk":
            self._message("Select Sneak mode before attempting theft.");return
        container=self._command_container(cmd.container_uid)
        if container is None or container.kind!="property":
            self._message("That property storage is not within reach.");return
        if self.property_storage.blocks_actor(container,"player"):
            self._message(f"{container.name or 'That storage'} is locked. Pick the lock before taking goods.");return
        amount=max(1,int(cmd.amount))
        if container.items.get(cmd.item_id,0)<amount:
            self._message("That quantity is not present in the storage.");return
        if cmd.item_id not in self.registry.items:
            self._message("That stored good is invalid.");return
        inv = self.entities.get(cmd.actor,Inventory)
        if reason:=pack_load.check(self.state,self.registry,inv,{cmd.item_id:amount}):
            self._message(reason);return
        town=self.state.settlements.get(container.settlement_id)
        if town is None:
            self._message("The property's settlement record is unavailable.");return
        from worldseed.systems.rummage import disturb
        disturb(self,cmd)
        from worldseed.systems.skills import practice
        practice(self,"stealing",6 if cmd.via_minigame else 3)
        witnesses=list(self.stealth.witnesses(self.player_pos,self.clock.minute,town.uid))
        container.items[cmd.item_id]-=amount
        if container.items[cmd.item_id]<=0:
            container.items.pop(cmd.item_id,None)
        inv.add(cmd.item_id,amount)
        from worldseed.systems.artifacts import transfer_inventory_metadata
        moved = transfer_inventory_metadata(self.state,self.registry,{cmd.item_id:amount},f'container:{container.uid}','player',self.clock.minute,'Taken from storage',
                                            book_uid=cmd.book_uid,received=received)
        owner=container.owner or self.civics.owner_for_structure(town.uid,container.property_id) or town.uid
        theft=self.economy.record_theft(
            town.uid,"player",owner,cmd.item_id,amount,self.clock.minute,
            witnessed=bool(witnesses),property_id=container.property_id,
            source_kind="property_storage",witness_uids=witnesses,
        )
        from worldseed.systems.stolen_goods import record
        record(self, cmd.item_id, amount - moved, owner=owner, settlement=town.uid,
               source="property_storage", origin=container.uid, witness_uids=witnesses)
        if witnesses:
            self._message(
                f"You steal {amount} {self.registry.items[cmd.item_id].name} from {container.name.lower()}. "
                "The theft was witnessed."
            )
        else:
            self._message(
                f"You steal {amount} {self.registry.items[cmd.item_id].name} from {container.name.lower()}. "
                "No witness is apparent."
            )

    def _steal_market(self,cmd:StealMarketCommand)->None:
        from worldseed.systems.market_theft import attempt
        self._message(attempt(self,cmd))

    def _magic_reveal(self,effects:dict)->None:
        p=self.player_pos;r=8+effects.get("potency",1)*4;keys=set()
        for y in range(p.y-r,p.y+r+1):
            for x in range(p.x-r,p.x+r+1):keys.add(pos_key(x,y,p.z))
        self._record_discovered_tiles(keys);self._message("Hidden terrain presses into your awareness.")
    def _magic_shape(self,effects:dict)->None:
        p=self.player_pos;source=effects.get("source")
        if source=="tide":self.environment.add_water(p,min(255,80+effects.get("potency",1)*25));self._message("Water gathers from the shaped law.")
        elif source=="ember":self.environment.ignite(p,50+effects.get("potency",1)*8);self._message("Flame takes hold in the world.")
        elif source=="bloom" and p.z==0:self.world.set_terrain(p,"core:grass");self._message("Life reclaims the ground.")
        elif source=="stone" and p.z<0:self.world.set_terrain(p,"core:cave_floor");self._message("Stone yields to your shaping.")
        else:self._message("The law bends, but finds little here to reshape.")

    def _handle_death(self,cause:str)->None:
        if getattr(self, "_reload_on_death", False):
            from .checkpoints import ReloadCheckpoint
            raise ReloadCheckpoint(cause)
        if getattr(self.state, "tavern_stay", None):
            self.state.tavern_stay.clear()
        from worldseed.systems.state import LegacyCharacter
        from worldseed.systems.respawn import nearby_land_spawn
        occupied={(n.x,n.y,n.z) for n in self.state.npcs.values() if n.alive}
        occupied.update((c.x,c.y,c.z) for c in self.state.creatures.values() if c.hp>0)
        def safe_cell(q):
            terrain=self.world.tile_at(q).terrain
            return (terrain.passable and 'water' not in terrain.tags
                    and (q.x,q.y,q.z) not in occupied
                    and not self.resources.blocks_movement(q)
                    and self.building.passable(q,True)
                    and not self.property_security.blocks_player(q)
                    and self.environment.fluid_passable(q))
        known=[]
        for key in self.state.discovered_tiles:
            try:
                x,y,z=map(int,key.split(','))
                if z==0:known.append((x,y))
            except (ValueError,TypeError):continue
        successor=nearby_land_spawn(self.player_pos,self.world.generator.terrain_at,self.registry.terrains,safe_cell,known)
        if successor is None:
            self._message("No safe dry land was found for a successor. No ocean spawn was used.")
            return
        pos=self.player_pos;inv=self.entities.get(self.player_id,Inventory)
        inside=self.interiors.player_presence() if getattr(self,'interiors',None) else None
        if inside is not None:
            from worldseed.systems.interior_state import InteriorPile
            plan=self.interiors.current_plan();pile=InteriorPile(self.state.uid('interior-pile'),inside.x,inside.y)
            plan.piles.append(pile);ground_owner=f'{plan.uid}:pile:{pile.uid}'
        else:
            key=pos_key(pos.x,pos.y,pos.z);pile=self.state.ground_piles.setdefault(key,GroundPile(pos.x,pos.y,pos.z,{}))
            ground_owner=f'ground:{pos.x},{pos.y},{pos.z}'
        hauling.abandon(self, pos)
        if self.state.carried_carcass is not None:
            self.processing.set_down(pos)
        from worldseed.systems.stolen_goods import relocate, records
        for lot in tuple(records(self.state)):
            relocate(self.state, {lot["item_id"]: lot["quantity"]}, "player", ground_owner)
        for iid,n in list(inv.items.items()):pile.items[iid]=pile.items.get(iid,0)+n
        for iid in list(self.state.player_equipment.values()):pile.items[iid]=pile.items.get(iid,0)+1
        self.state.player_equipment.clear();self.state.player_equipped_artifacts.clear();self.state.player_wounds.clear();self.state.player_body_parts=trauma.healthy_parts()
        if "repair" in self.state.smith_work and self.state.smith_work.get("stage") == "carry":
            from worldseed.systems import smith_repair
            smith_repair.drop_on_death(self,pile,ground_owner)
        if self.state.smith_work.get("stage") in ("crucible","carry"):
            self.state.smith_work = {}
        self.state.player_hand_artifact = self.state.player_readied_weapon = self.state.player_held_tool = ""
        self.state.player_arrow = ""
        # A successor cannot inherit the deceased person's active illnesses.
        for uid in self.state.player_infections:self.state.infections.pop(uid,None)
        self.state.player_infections.clear()
        self.state.player_immunities.clear()
        lost_meals = reset_player_diet(self.state)
        from worldseed.systems import meal_quality
        meal_quality.move(self.state, inv.items, "player", ground_owner)
        self.state.player_employment = {}
        if self.state.player_commissions:
            commissions.expire(self, successor=True)
        for a in list(self.state.artifacts.values()):
            if a.owner=="player":self.artifacts.transfer_uid(a.uid,ground_owner,self.clock.minute,"lost with a dead bearer")
        inv.items.clear();name=f"Wanderer {len(self.state.legacy)+1}";self.state.legacy.append(LegacyCharacter(name,max(0,self.clock.minute-365*1440),self.clock.minute,cause,pos.x,pos.y,pos.z,[]));self.history.record("death",f"{name} died: {cause}.",self.clock.minute,pos.x//512,pos.y//512,[name],salience=70)
        v=self.entities.get(self.player_id,Vitals);v.hp=v.max_hp;v.hunger=0;v.thirst=0;v.stamina=100;v.pain=0;v.blood=100;v.body_temp=50;v.wetness=0
        self.state.player_fx=0.5;self.state.player_fy=0.5
        self.entities.get(self.player_id,Position).value=successor
        if inside is not None:self.interiors._remove_actor('player')
        self.hunting.set_player_stance('normal')
        self.state.player_trespass_property_id=''
        self.state.player_aim_target='';self.state.player_aim_quality=0
        self.state.tactical_foe=''
        self.state.tactical_support.clear()
        self.state.tactical_tempo=0
        self.state.player_work_queue.clear()
        craft_projects.abandon_on_death(self.state)
        self.state.player_party.clear()
        self.state.party_target=''
        self.state.party_order='follow'
        self.state.combat_forms.clear()
        loss = f" Prepared portions lost: {lost_meals}." if lost_meals else ""
        self._message(f"Your character dies.{loss} The world continues. A successor enters on dry land at {successor.x},{successor.y}.")
    def _record_damage(self,direction:str,amount:int,source:str,target:str="Player",kind:str="physical",part:str="",*,minute:int|None=None)->None:
        """Persist a bounded source-and-amount history, independent of the UI."""
        amount=max(0,int(amount))
        if not amount:return
        if direction=='taken':self._damage_serial=getattr(self,'_damage_serial',0)+1
        entries=self.state.player_combat_log
        entries.append({"minute":int(self.clock.minute if minute is None else minute),"turn":int(self.turn),
                        "direction":str(direction),"amount":amount,
                        "source":str(source),"target":str(target),
                        "kind":str(kind),"part":str(part)})
        if len(entries)>240:del entries[:-240]

    def _message(self,message:str)->None:
        self.log.append(GameEvent(self.turn,message))
        if len(self.log)>150:del self.log[:-150]
        # Messages are useful for reconstructing a bad playtest but routine
        # movement no longer emits one line per terrain cell.
        debug=getattr(self,"debug",None)
        if debug is not None:
            clock=getattr(self,"clock",None)
            debug.event("game_message",turn=int(self.turn),minute=int(getattr(clock,"minute",0)),message=str(message))
