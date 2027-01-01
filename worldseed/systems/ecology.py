from __future__ import annotations
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.systems.population_cycle import local_capacity, needs_identity
from worldseed.systems.state import LivingWorldState, PopulationCohort, CreatureState

ECO_CELL=256

# Founding version 25 expands the ranges of existing species. Climate limits
# still apply at both the cohort sample and the individual landing site.
RANGE_EXTENSIONS = {
    "core:pronghorn": ("sand",),
    "core:red_fox": ("sand", "coastal_gravel"),
    "core:badger": ("sand",),
    "core:elk": ("tundra",),
    "core:grouse": ("tundra",),
    "core:moose": ("wetland", "riverbank"),
    "core:brown_bear": ("tundra", "riverbank"),
    "core:marsh_boar": ("floodplain", "salt_marsh", "wetland"),
    "core:river_otter": ("shore", "salt_marsh", "tidal_flat"),
    "core:great_blue_heron": ("shore", "coastal_gravel"),
}


def surface_habitats(world, species):
    names = tuple(species.habitats)
    if "forest" in names:
        names += ("berry_thicket",)
    if getattr(world, "settlement_plan_version", 0) >= 25:
        names += RANGE_EXTENSIONS.get(species.id, ())
    return names


def cohort_species(species):
    """Pen-only animals belong to the settlement binder, even without a terrain sampler."""
    habitats = species.habitats
    return "night" not in habitats and not (len(habitats) == 1 and "domestic_pen" in habitats)


def _visible_target(cohort, species):
    limit = local_capacity(species.carrying_capacity, cohort.habitat)
    return min(max(1, species.group_max), 4, max(0, cohort.count // max(1, limit // 5)))


class EcologySystem:
    def __init__(self,state:LivingWorldState,registry:ContentRegistry,seed:bytes,world=None):
        self.state=state;self.registry=registry;self.seed=seed;self.world=world
    def _cell(self,pos:WorldPos)->tuple[int,int]:return pos.x//ECO_CELL,pos.y//ECO_CELL

    def _surface_suitability(self,cx:int,cy:int,sp)->int:
        if not self.world:return 60
        habitats = surface_habitats(self.world, sp)
        matches=0;climate=0;total=0;viable=0
        # deterministic 4x4 sampling captures mixed ecotones without scanning the whole cell
        for gy in range(4):
            for gx in range(4):
                x=cx*ECO_CELL+32+gx*64;y=cy*ECO_CELL+32+gy*64;p=WorldPos(x,y,0)
                tid=self.world.tile_at(p).terrain_id.split(':')[-1]
                fields=self.world.generator.sample_fields(p);total+=1
                fits=tid in habitats
                if fits:matches+=1
                if sp.min_temp<=fields.temperature<=sp.max_temp and sp.min_moisture<=fields.moisture<=sp.max_moisture:
                    climate+=1
                    if fits:viable+=1
        if not viable:return 0
        habitat=matches*100//max(1,total);clim=climate*100//max(1,total)
        return habitat*3//4+clim//4

    def ensure_cell(self,cx:int,cy:int,z:int=0)->None:
        layer=0 if z>=0 else z
        for sid,sp in self.registry.species.items():
            if not cohort_species(sp):continue
            key=f"{cx},{cy},{layer}:{sid}"
            if key in self.state.cohorts:continue
            rng=PCG32(derive_seed(self.seed,"cohort",cx,cy,layer,sid))
            if layer<0:
                suitability=80 if 'underground' in sp.habitats else 0
            else:
                suitability=0 if 'underground' in sp.habitats else self._surface_suitability(cx,cy,sp)
            if suitability<12 or rng.randbelow(100)>=min(95,35+suitability//2):base=0
            else:
                k=local_capacity(sp.carrying_capacity, suitability)
                base=max(1,k*(20+rng.randbelow(50))//100)
            self.state.cohorts[key]=PopulationCohort(key,cx,cy,sid,base,90,70,0,layer,habitat=suitability)

    def daily_update(self, minute=None) -> None:
        self._advance_cohorts(self.state.clock_minute if minute is None else minute)
        self.reconcile_materialized()

    def _advance_cohorts(self, minute):
        from .population_cycle import census, simulate, commit
        members, rows = census(self.state, self.registry)
        commit(members, simulate(rows, (minute // 43200) % 4))

    def _spawn_position(self,ax:int,ay:int,layer:int,sp,ordinal:int)->tuple[int,int]|None:
        rng=PCG32(derive_seed(self.seed,'individual',ax,ay,layer,sp.id,ordinal))
        fallback=(ax*ECO_CELL+rng.randbelow(ECO_CELL),ay*ECO_CELL+rng.randbelow(ECO_CELL))
        if not self.world:return fallback
        habitats = surface_habitats(self.world, sp)
        for attempt in range(28):
            x=ax*ECO_CELL+rng.randbelow(ECO_CELL);y=ay*ECO_CELL+rng.randbelow(ECO_CELL);p=WorldPos(x,y,layer)
            tile=self.world.tile_at(p);tid=tile.terrain_id.split(':')[-1]
            if not tile.terrain.passable:continue
            if layer<0:
                if 'underground' in sp.habitats:return x,y
            else:
                fields=self.world.generator.sample_fields(p)
                habitat_ok=tid in habitats
                if habitat_ok and sp.min_temp<=fields.temperature<=sp.max_temp and sp.min_moisture<=fields.moisture<=sp.max_moisture:return x,y
        # Remain represented in the cohort rather than force a spawn on rock,
        # open water, or an unsuitable biome after the bounded search.
        return None

    def materialize_near(self,pos:WorldPos,radius_cells:int=0)->None:
        cx,cy=self._cell(pos);layer=0 if pos.z>=0 else pos.z
        for ax in range(cx-radius_cells,cx+radius_cells+1):
            for ay in range(cy-radius_cells,cy+radius_cells+1):
                self.ensure_cell(ax,ay,layer)
                for sid,sp in self.registry.species.items():
                    if not cohort_species(sp):continue
                    ck=f"{ax},{ay},{layer}:{sid}";cohort=self.state.cohorts[ck]
                    if cohort.count<=0:continue
                    prefix=f"wild:{ax}:{ay}:{layer}:{sid}:"
                    existing=sum(prefix+str(i) in self.state.creatures for i in range(4))
                    target = _visible_target(cohort, sp)
                    # Fill holes left by kills. An injured survivor in a higher
                    # slot must keep its exact position, wounds and projectiles.
                    for ordinal in range(target):
                        if existing>=target:break
                        uid=prefix+str(ordinal)
                        if uid in self.state.creatures:continue
                        site=self._spawn_position(ax,ay,layer,sp,ordinal)
                        if site is None:continue
                        x,y=site
                        self.state.creatures[uid]=CreatureState(uid,sid,x,y,layer,sp.max_hp,cohort_key=ck,stamina=sp.stamina)
                        existing+=1

    def reconcile_materialized(self)->None:
        grouped={}
        for c in self.state.creatures.values():
            if c.cohort_key:grouped.setdefault(c.cohort_key,[]).append(c)
        for ck,individuals in grouped.items():
            cohort=self.state.cohorts.get(ck)
            if not cohort:continue
            sp=self.registry.species.get(cohort.species_id)
            if not sp:continue
            target = _visible_target(cohort, sp)
            ordinary = sorted((c for c in individuals if not needs_identity(c, sp)),
                              key=lambda c: c.uid, reverse=True)
            excess = max(0, len(individuals) - target)
            for c in ordinary[:excess]:self.state.creatures.pop(c.uid,None)

    def record_individual_death(self,creature:CreatureState)->None:
        if creature.cohort_key and creature.cohort_key in self.state.cohorts:
            cohort=self.state.cohorts[creature.cohort_key];cohort.count=max(0,cohort.count-1)

    def dematerialize_far(self,player_pos:WorldPos,max_distance:int=420)->None:
        remove=[]
        for uid,c in self.state.creatures.items():
            # Two encounter slots at most. Sunrise releases any embedded gear
            # even if the player crosses a cave or region boundary overnight.
            if c.notable or c.embedded_projectiles or uid.startswith('night:'):continue
            # A returned named team has individual condition and history.
            # Regenerating its pen slot would erase both on the next visit.
            if c.domestic and c.pen_id and c.name:continue
            if c.cohort_key and needs_identity(c, self.registry.species.get(c.species_id)):
                continue
            # Wounded or actively alarmed animals remain physical for a much
            # larger chase envelope so a hunt cannot erase its target merely
            # because the player crossed an ecology/materialization boundary.
            active=bool(c.wounds) or c.behavior not in ("calm","")
            limit=max_distance*2 if active else max_distance
            if c.z!=player_pos.z or abs(c.x-player_pos.x)+abs(c.y-player_pos.y)>limit:remove.append(uid)
        for uid in remove:self.state.creatures.pop(uid,None)

    def update_local_ai(self,player_pos:WorldPos)->list[str]:
        messages=[]
        lookup=getattr(self.state.creatures,"near_rect",None)
        candidates=(lookup(player_pos.x-30,player_pos.y-20,player_pos.x+30,player_pos.y+20,player_pos.z)
                    if callable(lookup) else self.state.creatures.values())
        for c in candidates:
            if c.z!=player_pos.z or abs(c.x-player_pos.x)>30 or abs(c.y-player_pos.y)>20:continue
            before=(c.x,c.y,c.z)
            sp=self.registry.species[c.species_id];dist=abs(c.x-player_pos.x)+abs(c.y-player_pos.y)
            if sp.aggression>=50 and dist<8:
                dx=0 if c.x==player_pos.x else (1 if player_pos.x>c.x else -1);dy=0 if c.y==player_pos.y else (1 if player_pos.y>c.y else -1)
                if abs(player_pos.x-c.x)>abs(player_pos.y-c.y):c.x+=dx
                else:c.y+=dy
                if dist<=1:messages.append(c.uid)
            elif sp.aggression<20 and dist<5:
                c.x += -1 if player_pos.x>c.x else 1 if player_pos.x<c.x else 0;c.y += -1 if player_pos.y>c.y else 1 if player_pos.y<c.y else 0
            if (c.x,c.y,c.z)!=before and callable(getattr(self.state.creatures,"refresh",None)):
                self.state.creatures.refresh(c)
        return messages
