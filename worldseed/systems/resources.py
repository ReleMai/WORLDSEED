from __future__ import annotations
from dataclasses import dataclass
from collections import OrderedDict
from math import floor, sqrt
from worldseed.config import RESOURCEGEN_VERSION, CHUNK_SIZE, RESOURCE_CHUNK_CACHE_LIMIT
from worldseed.core.coords import WorldPos, ChunkKey, split_world
from worldseed.systems.talents import effective
from worldseed.systems.tree_forms import TREE_TRUNK_RADIUS, MAX_TRUNK_RADIUS, TRUNK_RADII, tree_form
from worldseed.core.rng import hash_u64
from worldseed.core.clock import SEASONS, DAYS_PER_SEASON
from worldseed.entities.components import Inventory
from worldseed.systems.state import LivingWorldState, pos_key

# Physical contact is independent of a canopy's artwork rectangle. These feet
# match the established resource projection; the persistent tile remains the
# harvest identity and the conservative center-waypoint blocker.
RESOURCE_FOOT_X = 0.5
RESOURCE_FOOT_Y = 0.95
ACTOR_FOOT_RADIUS = 0.14

_STRUCTURAL_BASES = {
    "core:forest": 100, "core:berry_thicket": 85, "core:grass": 50,
    "core:scrub": 40, "core:tundra": 28, "core:rock": 92, "core:sand": 12,
}
_MAX_STAND_BONUS = 55
_VARIABLE_STANDS = frozenset({"core:forest", "core:grass", "core:berry_thicket"})
_MAX_STRUCTURAL_BUDGET = max(_STRUCTURAL_BASES.values()) + _MAX_STAND_BONUS


def structural_ceiling(tid):
    """Largest possible stand roll for this terrain, before reading any climate."""
    return _STRUCTURAL_BASES.get(tid, 35) + (_MAX_STAND_BONUS if tid in _VARIABLE_STANDS else 0)


@dataclass(frozen=True, slots=True)
class FeatureView:
    feature_id: str
    stage: str = "mature"

class ResourceSystem:
    """Deterministic habitat-aware resource layer with persistent depletion.

    Ground terrain remains authoritative. Natural resources are overlays selected
    from data definitions using terrain, moisture, temperature, season and patch
    clustering. This keeps trees/forage/stone from rewriting the underlying biome.
    """
    def __init__(self,state:LivingWorldState,registry,world_seed:bytes,world,version:int|None=None):
        self.state=state; self.registry=registry; self.seed=world_seed; self.world=world
        self.settlement_overlay=None
        self.version=int(getattr(world,"resourcegen_version",RESOURCEGEN_VERSION) if version is None else version)
        self.revision=0
        self._raw_cache={}
        self._structural_cache={}
        self._feature_chunk_cache:OrderedDict[tuple[int,int,str],tuple[str|None,...]]=OrderedDict()
        self._feature_chunk_misses:set[tuple[int,int,str]]=set()
        self._feature_chunk_limit=max(16,int(RESOURCE_CHUNK_CACHE_LIMIT))
        self.by_terrain={}
        for f in registry.resources.values():
            # Expansion flora begins with resourcegen v5. Excluding these rows
            # before any weighted choice preserves every legacy v1-v4 cell.
            if self.version<5 and 'salvage_expansion' in f.tags:continue
            for t in (f.terrains or tuple(registry.terrains)):
                self.by_terrain.setdefault(t,[]).append(f)
        for rows in self.by_terrain.values(): rows.sort(key=lambda f:f.id)

    def attach_settlement_physicalization(self,overlay)->None:
        """Bind the active physical settlement plan as a read-time blocker.

        Prepared natural-resource chunks remain deterministic cache data; this
        only suppresses their materialization/interaction where civilization
        owns the physical space.
        """
        self.settlement_overlay=overlay

    def _season(self,minute:int|None=None)->str:
        m=self.state.clock_minute if minute is None else minute
        day=(m//1440)%(DAYS_PER_SEASON*4)
        return SEASONS[(day//DAYS_PER_SEASON)%4]

    def _cache_feature_chunk(self,key:tuple[int,int,str],values:tuple[str|None,...])->None:
        self._feature_chunk_cache[key]=values;self._feature_chunk_cache.move_to_end(key)
        self._feature_chunk_misses.discard(key)
        while len(self._feature_chunk_cache)>self._feature_chunk_limit:
            self._feature_chunk_cache.popitem(last=False)
    def _load_prepared_feature_chunk(self,cx:int,cy:int,season:str)->tuple[str|None,...]|None:
        key=(cx,cy,season)
        cached=self._feature_chunk_cache.get(key)
        if cached is not None:
            self._feature_chunk_cache.move_to_end(key);return cached
        if key in self._feature_chunk_misses:return None
        loader=getattr(self.world.delta_source,'load_generated_resource_chunk',None)
        if callable(loader):
            values=loader(ChunkKey(cx,cy,0),self.version,season)
            if values is not None and len(values)==CHUNK_SIZE*CHUNK_SIZE:
                values=tuple(values);self._cache_feature_chunk(key,values);return values
        self._feature_chunk_misses.add(key);return None
    def _build_feature_chunk(self,cx:int,cy:int,season:str)->tuple[str|None,...]:
        x0=cx*CHUNK_SIZE;y0=cy*CHUNK_SIZE;values=[]
        for ly in range(CHUNK_SIZE):
            y=y0+ly
            for lx in range(CHUNK_SIZE):
                x=x0+lx;tid=self.world.tile_at(WorldPos(x,y,0)).terrain_id
                values.append(self._raw_feature(x,y,tid,season))
        return tuple(values)
    @staticmethod
    def _ordered_chunk_offsets(radius:int):
        r=max(0,int(radius));rows=[(dx,dy) for dy in range(-r,r+1) for dx in range(-r,r+1)]
        rows.sort(key=lambda q:(max(abs(q[0]),abs(q[1])),abs(q[0])+abs(q[1]),q[1],q[0]));return rows
    def pre_generate(self,center:WorldPos,radius_chunks:int,progress=None,persist:bool=True)->dict[str,int]:
        """Prepare current-season natural-resource placement around a spawn.

        The prepared map stores only deterministic base placement. Depletion,
        regrowth, buildings, crops and soil remain live simulation overlays.
        """
        center_key,_,_=split_world(center);season=self._season();offsets=self._ordered_chunk_offsets(radius_chunks);total=len(offsets)
        generated=0;reused=0;storer=getattr(self.world.delta_source,'store_generated_resource_chunk',None)
        for idx,(dx,dy) in enumerate(offsets,1):
            cx,cy=center_key.x+dx,center_key.y+dy;key=(cx,cy,season)
            values=self._load_prepared_feature_chunk(cx,cy,season)
            if values is None:
                values=self._build_feature_chunk(cx,cy,season);generated+=1;self._cache_feature_chunk(key,values)
                if persist and callable(storer):storer(ChunkKey(cx,cy,0),self.version,season,values)
            else:reused+=1
            if progress:progress(idx,total,f'chunk {cx}, {cy}')
        if persist:
            commit=getattr(self.world.delta_source,'commit_generated',None)
            if callable(commit):commit()
        # Per-cell candidate caches are build scratch space. Prepared chunk maps
        # are the compact runtime representation, so release the much larger
        # scratch dictionaries before gameplay begins.
        self._raw_cache.clear();self._structural_cache.clear()
        return {'total':total,'generated':generated,'reused':reused}

    def _placement(self,pos:WorldPos,minute:int|None):
        season=self._season(minute)
        ck,lx,ly=split_world(pos)
        prepared=self._load_prepared_feature_chunk(ck.x,ck.y,season)
        return season,prepared is not None,prepared[ly*CHUNK_SIZE+lx] if prepared is not None else None

    def _base_feature(self,pos:WorldPos,minute:int|None=None,*,collision_only=False,tile_at=None,placement=None)->str|None:
        if pos.z != 0:return None
        if self.settlement_overlay is not None and self.settlement_overlay.clears_natural_feature(pos):
            return None
        key=pos_key(pos.x,pos.y,pos.z)
        if (key in self.state.structures or key in self.state.containers or key in self.state.crops
                or key in self.state.soils or key in getattr(self.state, "channels", ())):
            return None
        tile_at=tile_at or self.world.tile_at
        tid=tile_at(pos).terrain_id
        season,prepared,fid=placement or self._placement(pos,minute)
        if not prepared:
            reed = self.registry.resources.get("core:reed_bed")
            if collision_only and self.version >= 3 and not (reed and reed.blocks_movement):
                # Every blocker is structural. At a season boundary there may
                # be no cached placements yet. Loose forage can't block a path.
                x, y = pos.x, pos.y
                key = x, y, tid, season
                if key in self._raw_cache:
                    return self._raw_cache[key]
                if self._structural_gate(x, y) >= _MAX_STRUCTURAL_BUDGET:
                    return None
                candidate = self._structural_candidate(x, y, tid, season)
                if candidate is None or not self._structural_spaced(x, y, tid, season, candidate, tile_at):
                    return None
                fid = candidate.id
            else:
                fid=self._raw_feature(pos.x,pos.y,tid,season,tile_at)
        # Preserve prepared resourcegen v5 chunks and existing feature choices.
        # Only empty resource cells gain a deterministic shoreline reed patch.
        if fid is None:
            # Non-solid reeds cannot affect an actor's sweep. Sampling their
            # habitat here can load an unprepared neighbor at the path edge.
            if collision_only:
                reed = self.registry.resources.get("core:reed_bed")
                if not reed or not reed.blocks_movement:
                    return None
            fid=self._shoreline_reed(pos,tid,tile_at)
        if not fid:return None
        f=self.registry.resources.get(fid)
        if not f:return None
        # A player-authored terrain delta can invalidate the original prepared
        # surface (for example excavating a cave mouth). Keep the prepared data
        # immutable and simply suppress incompatible placement at read time.
        if f.terrains and tid not in f.terrains:return None
        return fid

    def _shoreline_reed(self,pos:WorldPos,tid:str,tile_at=None)->str|None:
        """Readable reed patches on freshwater shores, wetlands and nearby grass.

        Earlier v5 reads offered reeds mainly on shallow river water and
        gated them behind a high climate moisture threshold. Bank habitats
        count as wet even if the broad climate sample is relatively dry.
        """
        if self.version<5 or "core:reed_bed" not in self.registry.resources:
            return None
        chance={
            "core:riverbank":520,"core:wetland":480,
            "core:floodplain":280,"core:river_shallow":300,
            "core:grass":230,
        }.get(tid,0)
        if not chance:return None
        if hash_u64(self.seed,"shore-reed-patch-v2",pos.x//6,pos.y//6)%1000>=740:
            return None
        if hash_u64(self.seed,"shore-reed-cell-v2",pos.x,pos.y)%1000>=chance:
            return None
        if tid=="core:grass":
            nearby={"core:riverbank","core:wetland","core:floodplain",
                    "core:river_shallow"}
            tile_at=tile_at or self.world.tile_at
            if not any(tile_at(WorldPos(pos.x+dx,pos.y+dy,0)).terrain_id in nearby
                       for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))):
                return None
        fields=self.world.generator.sample_fields(pos)
        reed=self.registry.resources["core:reed_bed"]
        return reed.id if reed.min_temp<=fields.temperature<=reed.max_temp else None

    def _eligible_rows(self,x:int,y:int,tid:str,season:str,*,structural_only=False):
        rows=self.by_terrain.get(tid,())
        if not rows:return (),None
        fields=self.world.generator.sample_fields(WorldPos(x,y,0))
        eligible=[]
        for f in rows:
            if structural_only and not self._is_structural(f):
                continue
            if 'salvage_expansion' in f.tags:
                rarity=5 if 'rare_flora' in f.tags else 28 if 'uncommon_flora' in f.tags else 120
                if hash_u64(self.seed,'salvage-flora-rarity',self.version,f.id,x,y)%1000>=rarity:continue
            if f.seasons and season not in f.seasons:continue
            if not (f.min_temp <= fields.temperature <= f.max_temp):continue
            if not (f.min_moisture <= fields.moisture <= f.max_moisture):continue
            eligible.append(f)
        return tuple(eligible),fields

    @staticmethod
    def _is_structural(f)->bool:
        return bool(f.blocks_movement or "tree" in f.tags or "boulder" in f.tags or "natural_container" in f.tags)

    def _structural_budget(self,tid:str,fields)->int:
        # Per-thousand chance before minimum-distance thinning.  The biome tile
        # itself communicates forest/rock identity; blocking props are accents,
        # not a second wall layer laid over every cell.
        base=_STRUCTURAL_BASES.get(tid,35)
        if fields is None:return base
        if tid in _VARIABLE_STANDS:
            # Wetter/fertile country supports denser stands without letting any
            # local patch become an impassable tree carpet.
            bonus=max(-35,min(_MAX_STAND_BONUS,(fields.moisture-33000)//420 + (fields.fertility-33000)//650))
            base+=bonus
        return max(8,min(300,base))

    def _ground_budget(self,tid:str,fields)->int:
        # Ground forage should read as discoverable pockets rather than a
        # collectible overlay on nearly every other tile. Structural scenery
        # has its own budget; this budget is only for loose/harvestable ground
        # resources such as branches, stones, herbs, berries and clay.
        base={
            "core:forest":155, "core:berry_thicket":185, "core:grass":125,
            "core:scrub":108, "core:tundra":72, "core:rock":92, "core:sand":55,
        }.get(tid,78)
        if fields is not None and tid in {"core:forest","core:grass","core:scrub"}:
            base+=max(-35,min(55,(fields.fertility-32000)//500))
        return max(24,min(240,base))

    def _weighted_pick(self,rows,x:int,y:int,kind:str):
        if not rows:return None
        best=None
        for f in rows:
            # Data density remains the relative species/resource preference, but
            # no longer acts as an independent placement roll for every feature.
            patch=max(1,int(f.patch_scale))
            patch_roll=hash_u64(self.seed,"resource3-patch",self.version,f.id,x//patch,y//patch)%1000
            affinity=max(1,int(f.density)+max(0,520-int(patch_roll))//3)
            raw=hash_u64(self.seed,"resource3-choice",self.version,kind,x,y,f.id)%1_000_000
            score=raw//affinity
            candidate=(score,f.id,f)
            if best is None or candidate[:2]<best[:2]:best=candidate
        return None if best is None else best[2]

    def _structural_candidate(self,x:int,y:int,tid:str,season:str):
        key=(x,y,tid,season)
        if key in self._structural_cache:return self._structural_cache[key]
        value=self._structural_candidate_uncached(x,y,tid,season)
        if len(self._structural_cache)>=131072:self._structural_cache.clear()
        self._structural_cache[key]=value
        return value

    def _structural_gate(self,x:int,y:int)->int:
        return hash_u64(self.seed,"resource3-struct-gate",self.version,x,y)%1000

    def _structural_candidate_uncached(self,x:int,y:int,tid:str,season:str):
        # A single potentially solid cell probes its four neighbours. Most
        # cannot pass even the wettest forest roll. Avoid climate sampling
        # and unrelated rare-flora rolls on the first walk of a new season.
        gate=self._structural_gate(x,y)
        if gate>=structural_ceiling(tid):return None
        rows,fields=self._eligible_rows(x,y,tid,season,structural_only=True)
        if not rows or gate>=self._structural_budget(tid,fields):return None
        return self._weighted_pick(rows,x,y,"struct")

    def _structural_spaced(self,x:int,y:int,tid:str,season:str,f,tile_at=None)->bool:
        # Never consume a terrain bottleneck with an optional natural prop.
        # Water/cliffs/cave mouths define topology; trees and boulders should
        # decorate that topology rather than accidentally sever it.
        if tid == "core:cave_mouth":return False
        tile_at=tile_at or self.world.tile_at
        passable_neighbors=0
        neighbors=[]
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
            np=WorldPos(x+dx,y+dy,0); nt=tile_at(np)
            if nt.terrain_id == "core:cave_mouth":return False
            if nt.terrain.passable:passable_neighbors+=1
            neighbors.append((np.x,np.y,nt.terrain_id))
        if passable_neighbors <= 2:return False
        # Deterministic Matérn-style thinning: among cardinally adjacent blocker
        # candidates only the lowest priority survives.  This guarantees that
        # trees/boulders cannot form solid orthogonal walls while retaining
        # irregular diagonals, groves and rocky clusters.
        priority=hash_u64(self.seed,"resource3-struct-priority",self.version,x,y)
        for nx,ny,ntid in neighbors:
            nf=self._structural_candidate(nx,ny,ntid,season)
            if nf is None:continue
            np=hash_u64(self.seed,"resource3-struct-priority",self.version,nx,ny)
            if (np,nx,ny)<(priority,x,y):return False
        return True

    def _raw_feature(self,x:int,y:int,tid:str,season:str,tile_at=None)->str|None:
        key=(x,y,tid,season)
        if key in self._raw_cache:return self._raw_cache[key]
        value=self._raw_feature_uncached(x,y,tid,season,tile_at)
        if len(self._raw_cache)>=131072:self._raw_cache.clear()
        self._raw_cache[key]=value
        return value

    def _raw_feature_uncached(self,x:int,y:int,tid:str,season:str,tile_at=None)->str|None:
        rows=self.by_terrain.get(tid,())
        if not rows:return None
        # Preserve resourcegen v1/v2 exactly for worlds explicitly pinned to an
        # older resource-generation version. New RC10 worlds and migrated RC9
        # saves use v3's biome budget + spacing model.
        if self.version <= 2:
            fields=self.world.generator.sample_fields(WorldPos(x,y,0))
            candidates=[]
            for f in rows:
                if f.seasons and season not in f.seasons:continue
                if not (f.min_temp <= fields.temperature <= f.max_temp):continue
                if not (f.min_moisture <= fields.moisture <= f.max_moisture):continue
                patch=max(1,f.patch_scale)
                grove=hash_u64(self.seed,"resource-patch",self.version,f.id,x//patch,y//patch)%1000
                local=hash_u64(self.seed,"resource-local",self.version,f.id,x,y)%1000
                threshold=min(930,max(0,f.density + max(0,430-int(grove))//2))
                if local < threshold:
                    score=hash_u64(self.seed,"resource-choice",self.version,x,y,f.id)%100000
                    structural=0 if self._is_structural(f) else 1
                    candidates.append((structural,score,f.id))
            return min(candidates)[2] if candidates else None

        eligible,fields=self._eligible_rows(x,y,tid,season)
        if not eligible:return None
        structural=self._structural_candidate(x,y,tid,season)
        if structural is not None and self._structural_spaced(x,y,tid,season,structural,tile_at):
            return structural.id

        ground=tuple(f for f in eligible if not self._is_structural(f))
        if not ground:return None
        budget=self._ground_budget(tid,fields)
        # Broad patchiness makes forage occur in readable ecological pockets,
        # while a separate local roll prevents every cell in a rich patch from
        # receiving an overlay.
        patch=hash_u64(self.seed,"resource3-ground-patch",self.version,x//6,y//6)%1000
        local=hash_u64(self.seed,"resource3-ground-gate",self.version,x,y)%1000
        # Rich patches remain visibly rewarding, but most ground is left clear.
        # This preserves exploration/readability without making the world bare.
        threshold=max(12,min(330,budget + (115 if patch<220 else 30 if patch<470 else -60)))
        if local>=threshold:return None
        picked=self._weighted_pick(ground,x,y,"ground")
        return picked.id if picked else None

    def feature_at(self,pos:WorldPos,minute:int|None=None)->FeatureView|None:
        fid=self._base_feature(pos,minute)
        if not fid:return None
        return self._feature_view(fid,pos,minute)

    def tree_at(self,pos:WorldPos,minute:int,tile_at)->FeatureView|None:
        """Forestry planning reads sparse terrain with normal placement and regrowth."""
        if pos.z != 0:return None
        placement=self._placement(pos,minute)
        _,prepared,fid=placement
        # Cached placements win. Only unprepared v3+ trees must pass the
        # structural gate, except for a reed fallback tagged as a tree by a mod.
        if fid is not None:
            if "tree" not in getattr(self.registry.resources.get(fid),"tags",()):
                return None
        elif "tree" not in getattr(self.registry.resources.get("core:reed_bed"),"tags",()):
            if prepared or (self.version >= 3 and self._structural_gate(pos.x,pos.y) >= _MAX_STRUCTURAL_BUDGET):
                return None
        fid=self._base_feature(pos,minute,tile_at=tile_at,placement=placement)
        if not fid or "tree" not in self.registry.resources[fid].tags:
            return None
        return self._feature_view(fid,pos,minute)

    def resident_placement(self, pos: WorldPos, minute: int | None = None) -> tuple[bool, str | None]:
        """Return residency and base placement, before depletion and suppression."""
        if pos.z != 0:
            return False, None
        cx, lx = divmod(pos.x, CHUNK_SIZE)
        cy, ly = divmod(pos.y, CHUNK_SIZE)
        values = self._feature_chunk_cache.get((cx, cy, self._season(minute)))
        if values is None:
            return False, None
        return True, values[ly * CHUNK_SIZE + lx]

    def prepared_feature_at(self,pos:WorldPos,minute:int|None=None)->FeatureView|None:
        """Observe only an already resident, prepared natural-feature cell.

        This never loads terrain/resource chunks, generates missing placement,
        changes LRU/miss caches or derives shoreline reeds from empty cells.
        Such reeds remain omitted until explicitly prepared by the simulation.
        Existing structures, containers, crops, soils and settlement clearing
        retain the same suppression authority as normal gameplay queries.
        """
        if pos.z!=0:return None
        # Suppression can only remove a placement. Most prepared cells are
        # empty, so avoid a terrain read and nine apron lookups for those.
        _, fid = self.resident_placement(pos, minute)
        if not fid:return None
        if self.settlement_overlay is not None and self.settlement_overlay.clears_natural_feature(pos):
            return None
        pk=pos_key(pos.x,pos.y,pos.z)
        if (pk in self.state.structures or pk in self.state.containers or pk in self.state.crops
                or pk in self.state.soils or pk in getattr(self.state, "channels", ())):
            return None
        tile=self.world.prepared_tile_at(pos)
        if tile is None:return None
        definition=self.registry.resources.get(fid)
        if definition is None or (definition.terrains and tile.terrain_id not in definition.terrains):
            return None
        return self._feature_view(fid,pos,minute)

    def _feature_view(self,fid:str,pos:WorldPos,minute:int|None=None)->FeatureView|None:
        """Shared authoritative depletion/regrowth projection; no mutation."""
        minute=self.state.clock_minute if minute is None else minute
        harvested=self.state.resource_depletion.get(pos_key(pos.x,pos.y,pos.z))
        if harvested is None:return FeatureView(fid,"mature")
        f=self.registry.resources.get(fid)
        if not f:return None
        elapsed=max(0,minute-int(harvested))
        if "tree" in f.tags:
            if elapsed < 45*1440:return FeatureView(fid,"stump")
            if f.regrow_days and elapsed < f.regrow_days*1440:return FeatureView(fid,"sapling")
            return FeatureView(fid,"mature")
        if f.regrow_days and elapsed >= f.regrow_days*1440:return FeatureView(fid,"mature")
        return FeatureView(fid,"depleted")

    def is_harvestable(self,pos:WorldPos)->bool:
        fv=self.feature_at(pos)
        if fv and fv.stage=="mature":
            f=self.registry.resources.get(fv.feature_id)
            if f and "natural_container" in f.tags:return False
            return True
        t=self.world.tile_at(pos).terrain
        return pos.z<0 and bool(t.gather_item and t.gather_amount>0 and t.depleted_to)

    def _collision_feature(self, pos: WorldPos) -> FeatureView | None:
        fid = self._base_feature(pos, collision_only=True)
        return self._feature_view(fid, pos, None) if fid else None

    def blocks_movement(self,pos:WorldPos)->bool:
        fv=self._collision_feature(pos)
        if not fv or fv.stage!="mature":return False
        f=self.registry.resources.get(fv.feature_id);return bool(f and f.blocks_movement)

    def obstacle_bounds(self, pos: WorldPos):
        """Rectangular resource obstacles only. Tree contact uses the circular sweep."""
        view = self._collision_feature(pos)
        if not view or view.stage != "mature":
            return None
        definition = self.registry.resources.get(view.feature_id)
        if not definition or not definition.blocks_movement or "tree" in definition.tags:
            return None
        if view.feature_id == "core:surface_boulder":
            from .field_forms import BOULDER_BOUNDS, field_variant
            return BOULDER_BOUNDS[field_variant(view.feature_id, pos.x, pos.y, pos.z)]
        return (.13, .17, .87, .88)

    def trunk_radius(self,pos:WorldPos)->float|None:
        """The live circular solid at a mature tree's grounded contact point."""
        fv=self._collision_feature(pos)
        if fv is None or fv.stage!="mature":return None
        definition=self.registry.resources.get(fv.feature_id)
        if not definition or not definition.blocks_movement or "tree" not in definition.tags:
            return None
        radii = TRUNK_RADII.get(fv.feature_id)
        if radii is None:
            return TREE_TRUNK_RADIUS
        return radii[tree_form(fv.feature_id, pos.x, pos.y, pos.z)]

    def motion_fraction(self,start_x:float,start_y:float,end_x:float,end_y:float,
                        z:int,*,actor_radius:float=ACTOR_FOOT_RADIUS)->float:
        """Return the safe fraction of a short actor-foot sweep around trunks.

        Used by simulation locomotion, never rendering. Only nearby resource
        cells are queried; no world population or lifetime depletion scan is
        involved. Sweeping (rather than testing the endpoint) prevents sprint
        tunnelling. A previously embedded actor may move outward after loading
        a save or regrowth, but cannot move deeper into a trunk.
        """
        dx=end_x-start_x;dy=end_y-start_y;a=dx*dx+dy*dy
        if a<=1e-16:return 1.0
        reach=MAX_TRUNK_RADIUS+actor_radius;safe=1.0
        prepared=getattr(self.world,"prepared_tile_at",None)
        # The anchor lies inside its source cell, so one bounded cell margin
        # contains every circle touched by a controller step (<= .36 cells).
        for y in range(floor(min(start_y,end_y)-reach),
                       floor(max(start_y,end_y)+reach)+1):
            for x in range(floor(min(start_x,end_x)-reach),
                           floor(max(start_x,end_x)+reach)+1):
                pos=WorldPos(x,y,z)
                if prepared and prepared(pos) is None:continue
                radius=self.trunk_radius(pos)
                if radius is None:continue
                ox=start_x-(x+RESOURCE_FOOT_X);oy=start_y-(y+RESOURCE_FOOT_Y)
                b=ox*dx+oy*dy;c=ox*ox+oy*oy-(radius+actor_radius)**2
                if c<=1e-10:
                    if b<0:safe=0.0
                    continue
                discriminant=b*b-a*c
                if discriminant<=0:continue
                contact=(-b-sqrt(discriminant))/a
                if 0<=contact<=safe:safe=max(0.0,contact-1e-5)
        return safe

    def blocks_sight(self,pos:WorldPos)->bool:
        if pos.z != 0:return False
        prepared, fid = self.resident_placement(pos)
        if prepared:
            # A cached gap can acquire reeds, but no other overlay can add
            # opacity. Preserve the slow path for opaque modded reeds, live
            # tree depletion, settlement aprons and terrain mutations.
            candidate = self.registry.resources.get(fid or "core:reed_bed")
            if candidate is None or not candidate.blocks_sight:
                return False
        fv=self.feature_at(pos)
        if not fv or fv.stage!="mature":return False
        f=self.registry.resources.get(fv.feature_id);return bool(f and f.blocks_sight)

    def description(self,pos:WorldPos)->str:
        fv=self.feature_at(pos)
        if fv:
            f=self.registry.resources.get(fv.feature_id)
            if f:
                if fv.stage=="stump":return f"Stump of {f.name.lower()}"
                if fv.stage=="sapling":return f"Young {f.name.lower()}"
                if fv.stage=="depleted":return f"Spent {f.name.lower()}"
                return f.name
        return self.world.tile_at(pos).terrain.name

    @staticmethod
    def _quality_name(tag:str)->str:
        return {"axe":"chop","pick":"mine","knife":"cut"}.get(tag,tag)

    def selected_tool(self, inv: Inventory, registry, tag: str | None) -> tuple[int, str]:
        """Use the same implement for the work preview, motion and harvest."""
        from .gear_slots import held_item
        if not tag:
            return 999, ""
        item = held_item(self.state, inv, registry)
        if not item:
            return 0, ""
        power = item.quality(self._quality_name(tag))
        if tag in item.tags:
            power = max(power, item.tool_power or 1)
        from .gear_slots import tool_rating
        return tool_rating(self.state, registry, item, power), item.id if power else ""

    def tool_power(self, inv: Inventory, tag: str) -> int:
        return self.selected_tool(inv, self.registry, tag)[0]

    def harvest_preview(self, pos: WorldPos, inv: Inventory, feature: FeatureView | None,
                        *, terrain=None) -> tuple[bool, str, int, dict[str, int]]:
        """Price a supplied feature or cave wall without looking up or changing the world.

        Durations here are base work minutes. The command applies the player's
        current condition and weather after a successful harvest.
        """
        from .harvest_perks import adjust
        fv = feature
        if fv and fv.stage=="mature":
            f=self.registry.resources[fv.feature_id]
            if "natural_container" in f.tags:
                return False,f"Open, move, or break apart the {f.name.lower()} instead.",5,{}
            tool=self.tool_power(inv,f.required_tool_tag)
            reed_bed=fv.feature_id=="core:reed_bed"
            # A knife/shears improve reed gathering but are not mandatory.
            reed_cutter=self.tool_power(inv,"knife") if reed_bed else 0
            if tool < f.required_tool_power:
                need=f.required_tool_tag or "tool"
                return False,f"You need a suitable {need} equipped to harvest the {f.name.lower()}.",5,{}
            tags=set(f.tags);skill_name='woodcutting' if 'tree' in tags else 'mining' if ('rock' in tags or 'ore' in tags or f.required_tool_tag=='pick') else 'foraging'
            skill=int(effective(self.state, skill_name));talent_bonus=1 if (skill_name=='woodcutting' and 'woodsman' in self.state.player_talents) or (skill_name=='mining' and 'stonewise' in self.state.player_talents) else 0
            out={}
            for iid,(lo,hi) in f.yields.items():
                span=max(1,hi-lo+1);amount=lo+(hash_u64(self.seed,"resource-yield",self.version,pos.x,pos.y,pos.z,iid)%span)
                if f.required_tool_tag and tool>=3:amount+=1
                if reed_bed and reed_cutter>0:amount+=1+min(2,reed_cutter//3)
                amount+=skill//5+talent_bonus
                out[iid]=amount
            effort=max(30,100-skill*5-(min(35,reed_cutter*12) if reed_bed else 0))
            minutes=0 if "instant_pickup" in tags else max(3,f.minutes*effort//100)
            minutes=adjust(self,pos,tags | {f.id.split(":")[-1]},out,minutes)
            pretty=", ".join(f"{n} {self.registry.items[i].name.lower()}" for i,n in out.items())
            detail=f" (foraging {skill}, cutter {reed_cutter})" if reed_bed else ""
            if minutes==0:
                return True,f"You collect {f.name.lower()}: {pretty}.",0,out
            return True,f"You harvest {f.name.lower()}: {pretty}. Work time: {minutes} game minutes{detail}.",minutes,out
        if fv and "instant_pickup" in self.registry.resources[fv.feature_id].tags:
            # A queued second click observes the depleted patch. It must not
            # turn an instant pickup into a failed five-minute work animation.
            return False,"There is nothing left here to collect.",0,{}
        t=terrain
        if pos.z<0 and t and t.gather_item and t.gather_amount>0 and t.depleted_to:
            tool=self.tool_power(inv,"pick")
            if ("ore" in t.tags or "rock" in t.tags) and tool<1:return False,"Equip a pick or mining tool to break this rock.",5,{}
            skill=int(effective(self.state, 'mining'));talent=1 if 'stonewise' in self.state.player_talents else 0
            amount=t.gather_amount+(1 if tool>=4 and "ore" in t.tags else 0)+skill//5+talent
            minutes=max(8,25*max(45,100-skill*6)//100)
            out={t.gather_item:amount}
            targets={"wall", t.gather_item.split(":")[-1]+"_face"}
            if "ore" in t.tags:
                targets.add("ore_face")
            if pos.z < -1:
                targets.add("deep_wall")
            minutes=adjust(self,pos,targets,out,minutes)
            if t.gather_item=="core:copper_ore":
                from .ore_quality import associated_tin
                associated_tin(self.seed,pos,out)
            pretty=", ".join(f"{n} {self.registry.items[i].name.lower()}" for i,n in out.items())
            return True,f"You mine {pretty} from the wall.",minutes,out
        return False,"There is nothing harvestable there.",5,{}

    def harvest(self, pos: WorldPos, inv: Inventory, minute: int, *, deliver: bool = True) -> tuple[bool, str, int, dict[str, int]]:
        feature = self.feature_at(pos, minute)
        terrain = self.world.tile_at(pos).terrain if pos.z < 0 and not feature else None
        result = self.harvest_preview(pos, inv, feature, terrain=terrain)
        ok, _, _, outputs = result
        if ok:
            if deliver:
                from . import meal_quality, ore_quality
                for iid, amount in outputs.items():
                    inv.add(iid, amount)
                    # Direct harvest has no delayed work phase. Engine commands
                    # defer both the items and these marks until work completes.
                    if iid in ore_quality.MINED or iid == ore_quality.WOOD:
                        wood = iid == ore_quality.WOOD
                        grade = ore_quality.assay(None, self.seed, pos, iid,
                                                  effective(self.state, "woodcutting" if wood else "mining"),
                                                  0, self.tool_power(inv, "axe" if wood else "pick"))
                        meal_quality.mark(self.state, "player", iid, amount, grade)
            if feature:
                self.state.resource_depletion[pos_key(pos.x, pos.y, pos.z)] = minute
                self.revision += 1
            else:
                self.world.set_terrain(pos, terrain.depleted_to)
        return result

    def cleanup_regrown(self,minute:int)->None:
        remove=[]
        for key,when in self.state.resource_depletion.items():
            try:x,y,z=(int(q) for q in key.split(','))
            except Exception:continue
            fv=self.feature_at(WorldPos(x,y,z),minute)
            if fv and fv.stage=="mature" and minute>when:remove.append(key)
        for key in remove:self.state.resource_depletion.pop(key,None)
        if remove:self.revision+=1
