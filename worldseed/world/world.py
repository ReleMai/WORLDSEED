from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType
from typing import Protocol, Callable, Mapping
from worldseed.config import (
    DEFAULT_CACHE_CHUNKS, CHUNK_SIZE, HYDROLOGY_VERSION,
    HYDROLOGY_MORPHOLOGY_VERSION, COAST_MORPHOLOGY_VERSION,
)
from worldseed.content.registry import ContentRegistry, TerrainDef
from worldseed.core.coords import ChunkKey, WorldPos, chunk_origin, split_world
from worldseed.world.cache import ChunkCache
from worldseed.world.chunk import Chunk
from worldseed.world.generator import WorldGenerator

class DeltaSource(Protocol):
    def load_chunk_deltas(self,key:ChunkKey)->dict[tuple[int,int],str]:...
@dataclass(frozen=True,slots=True)
class TileView:
    position:WorldPos; terrain_id:str; terrain:TerrainDef

@dataclass(frozen=True,slots=True)
class DirtyTileSnapshot:
    """Detached pending terrain and mutation identities for one checkpoint."""
    tiles:Mapping[WorldPos,str]
    revisions:Mapping[WorldPos,int]

class World:
    def __init__(self,generator:WorldGenerator,registry:ContentRegistry,delta_source:DeltaSource,cache_chunks:int=DEFAULT_CACHE_CHUNKS,auto_hydrology:bool=True)->None:
        self.generator=generator; self.registry=registry; self.delta_source=delta_source; self.dirty_tiles:dict[WorldPos,str]={}; self.revision=0
        self._dirty_tile_revisions:dict[WorldPos,int]={}
        coast_version=COAST_MORPHOLOGY_VERSION if self.generator.version>=8 else 0
        getter=getattr(delta_source,'get_meta',None)
        if callable(getter) and self.generator.version>=8:
            try:coast_version=int(getter('coast_morphology_version'))
            except (KeyError,TypeError,ValueError):coast_version=0
        setter=getattr(self.generator,'set_coast_morphology_version',None)
        if callable(setter):setter(coast_version)
        if auto_hydrology and self.generator.version>=5 and getattr(self.generator,'hydrology',None) is None:
            from worldseed.world.hydrology import HydrologyGenerator
            hydrology_version=HYDROLOGY_VERSION
            morphology_version=HYDROLOGY_MORPHOLOGY_VERSION
            if callable(getter):
                try:hydrology_version=int(getter('hydrology_version'))
                except (KeyError,TypeError,ValueError):hydrology_version=1
                try:morphology_version=int(getter('hydrology_morphology_version'))
                except (KeyError,TypeError,ValueError):morphology_version=1
            self.generator.attach_hydrology(HydrologyGenerator(
                self.generator,delta_source,version=hydrology_version,
                morphology_version=morphology_version,
            ))
        self.cache=ChunkCache(cache_chunks,self._load_chunk)
    def _chunk_from_ids(self,key:ChunkKey,terrain_ids)->Chunk|None:
        if terrain_ids is None or len(terrain_ids)!=(CHUNK_SIZE*CHUNK_SIZE):return None
        chunk=Chunk.empty(key)
        try:
            for i,tid in enumerate(terrain_ids):
                if tid is None:return None
                chunk.terrain[i]=self.registry.terrain_index(str(tid))
            return chunk
        except Exception:
            return None
    def _surface_cache_contract(self,key:ChunkKey):
        hydro=getattr(self.generator,'hydrology',None)
        if key.z==0 and self.generator.version>=5 and hydro is not None:
            return (
                int(self.generator.version),
                int(getattr(hydro,'version',1)),
                int(getattr(hydro,'morphology_version',1)),
                int(getattr(self.generator,'coast_morphology_version',0)),
            )
        return None
    def _cached_chunk(self, key: ChunkKey) -> Chunk | None:
        surface_contract=self._surface_cache_contract(key)
        if surface_contract is not None:
            loader=getattr(self.delta_source,'load_generated_surface_chunk',None)
            if callable(loader):
                return self._chunk_from_ids(key,loader(key,*surface_contract))
        else:
            loader=getattr(self.delta_source,'load_generated_chunk',None)
            if callable(loader):
                return self._chunk_from_ids(key,loader(key,self.generator.version))
        return None

    def _load_chunk(self,key:ChunkKey)->Chunk:
        chunk=self._cached_chunk(key)
        if chunk is None:
            chunk=self.generator.generate_chunk(key)
            # Surface terrain depends on drainage, river morphology and Phase-5
            # coast materialization. V5+ surface caches are keyed by every
            # active projection contract; underground/pre-hydrology caches keep
            # the older worldgen-only key.
            terrain_ids=[self.registry.terrain_id(v) for v in chunk.terrain]
            surface_contract=self._surface_cache_contract(key)
            if surface_contract is not None:
                storer=getattr(self.delta_source,'store_generated_surface_chunk',None)
                if callable(storer):storer(key,*surface_contract,terrain_ids)
            else:
                storer=getattr(self.delta_source,'store_generated_chunk',None)
                if callable(storer):storer(key,self.generator.version,terrain_ids)
        for (lx,ly),tid in self.delta_source.load_chunk_deltas(key).items(): chunk.set(lx,ly,self.registry.terrain_index(tid))
        return chunk
    @staticmethod
    def _ordered_chunk_offsets(radius:int):
        r=max(0,int(radius))
        rows=[(dx,dy) for dy in range(-r,r+1) for dx in range(-r,r+1)]
        rows.sort(key=lambda q:(max(abs(q[0]),abs(q[1])),abs(q[0])+abs(q[1]),q[1],q[0]))
        return rows
    def prepare_coastal_mouths(self, bounds) -> None:
        """Build derived mouth indexes during explicit startup/preparation only."""
        gen=self.generator;hydro=getattr(gen,'hydrology',None)
        if gen.version<8 or gen.coast_morphology_version<2 or hydro is None:return
        min_x,max_x,min_y,max_y=hydro.domains_for_world_bounds(*bounds)
        for y in range(min_y,max_y+1):
            for x in range(min_x,max_x+1):
                domain=hydro.cached_domain(x,y)
                if domain is not None:gen.coastal_mouths.plans(domain)

    def pre_generate(self,center:WorldPos,radius_chunks:int,progress:Callable[[int,int,str],None]|None=None,persist:bool=True)->dict[str,int]:
        """Generate a square surface envelope around ``center`` before play.

        WORLDSEED remains unbounded; this prepares the high-probability early
        exploration area and persists the deterministic base chunks so crossing
        a chunk edge does not invoke the terrain generator in the movement loop.
        """
        center_key,_,_=split_world(center)
        offsets=self._ordered_chunk_offsets(radius_chunks);total=len(offsets)
        # v5 terrain is a projection of hydrology. Prepare the entire requested
        # envelope as one hydrology window before any chunk is generated so
        # adjacent chunks cannot independently invent river seams.
        hydro=getattr(self.generator,'hydrology',None)
        if self.generator.version>=5 and hydro is not None and center.z==0:
            r=max(0,int(radius_chunks))
            x0=(center_key.x-r)*CHUNK_SIZE;y0=(center_key.y-r)*CHUNK_SIZE
            x1=(center_key.x+r+1)*CHUNK_SIZE-1;y1=(center_key.y+r+1)*CHUNK_SIZE-1
            hydro.prepare_world_bounds(x0,y0,x1,y1,persist=persist)
        generated=0;reused=0
        loader=getattr(self.delta_source,'load_generated_chunk',None)
        storer=getattr(self.delta_source,'store_generated_chunk',None)
        for idx,(dx,dy) in enumerate(offsets,1):
            key=ChunkKey(center_key.x+dx,center_key.y+dy,center.z)
            chunk=None
            surface_contract=self._surface_cache_contract(key)
            if surface_contract is not None:
                surface_loader=getattr(self.delta_source,'load_generated_surface_chunk',None)
                if callable(surface_loader):
                    chunk=self._chunk_from_ids(key,surface_loader(key,*surface_contract))
            elif callable(loader):
                chunk=self._chunk_from_ids(key,loader(key,self.generator.version))
            if chunk is None:
                chunk=self.generator.generate_chunk(key);generated+=1
                if persist:
                    terrain_ids=[self.registry.terrain_id(v) for v in chunk.terrain]
                    if surface_contract is not None:
                        surface_storer=getattr(self.delta_source,'store_generated_surface_chunk',None)
                        if callable(surface_storer):surface_storer(key,*surface_contract,terrain_ids)
                    elif callable(storer):
                        storer(key,self.generator.version,terrain_ids)
            else:reused+=1
            # New-world pregeneration has no deltas, but applying them here keeps
            # this method correct if it is reused for an existing world later.
            for (lx,ly),tid in self.delta_source.load_chunk_deltas(key).items():
                chunk.set(lx,ly,self.registry.terrain_index(tid))
            self.cache.put(key,chunk)
            if progress:progress(idx,total,f'chunk {key.x}, {key.y}')
        if persist:
            commit=getattr(self.delta_source,'commit_generated',None)
            if callable(commit):commit()
        # The prepared chunks are now materialized in the LRU/SQLite store; the
        # generator's large interpolation lattice scratch cache no longer buys
        # us anything for this area and can consume tens of MB after a wide pass.
        lattice=getattr(self.generator,'_lattice_cache',None)
        if isinstance(lattice,dict):lattice.clear()
        return {'total':total,'generated':generated,'reused':reused}
    def warm_region(self,center:WorldPos,radius_chunks:int,progress:Callable[[int,int,str],None]|None=None)->None:
        center_key,_,_=split_world(center);offsets=self._ordered_chunk_offsets(radius_chunks);total=len(offsets)
        for idx,(dx,dy) in enumerate(offsets,1):
            key=ChunkKey(center_key.x+dx,center_key.y+dy,center.z);self.cache.get(key)
            if progress:progress(idx,total,f'chunk {key.x}, {key.y}')
    def tile_at(self,pos:WorldPos)->TileView:
        key,lx,ly=split_world(pos); chunk=self.cache.get(key); tid=self.registry.terrain_id(chunk.get(lx,ly)); return TileView(pos,tid,self.registry.terrain(tid))

    def surface_reader(self) -> Callable[[WorldPos], TileView]:
        """Read exact sparse cells for one simulation planning pass.

        Use only in the active area, never for presentation or remote planning.
        Discard before mutations. Missing chunks use the same cell projection
        as generate_chunk (site overlays and shaft repairs are underground).
        """
        @lru_cache(maxsize=32)
        def stored(key: ChunkKey):
            return self._cached_chunk(key), self.delta_source.load_chunk_deltas(key)

        def read(pos: WorldPos) -> TileView:
            if pos.z != 0:
                raise ValueError("surface_reader requires a surface position")
            key, lx, ly = split_world(pos)
            chunk = self.cache.peek(key)  # Includes pinned, unsaved changes.
            if chunk is None:
                chunk, deltas = stored(key)
                tid = deltas.get((lx, ly))
                if tid is not None:
                    return TileView(pos, tid, self.registry.terrain(tid))
            tid = self.registry.terrain_id(chunk.get(lx, ly)) if chunk is not None else self.generator.terrain_at(pos)
            return TileView(pos, tid, self.registry.terrain(tid))

        return read

    def excavated_mouths_near(self, x: int, y: int) -> tuple[WorldPos, ...]:
        """Find supported surface digs within one chunk's travel, including unsaved work."""
        center, _, _ = split_world(WorldPos(x, y))
        found = set()
        for cx in range(center.x - 1, center.x + 2):
            for cy in range(center.y - 1, center.y + 2):
                key = ChunkKey(cx, cy, 0)
                origin = chunk_origin(key)
                for (lx, ly), tid in self.delta_source.load_chunk_deltas(key).items():
                    pos = origin.moved(lx, ly)
                    if self.dirty_tiles.get(pos, tid) == "core:cave_mouth":
                        found.add(pos)
                # Pending edits pin their chunk. Search only the nine local
                # chunks, even if the player has thousands of unsaved edits.
                chunk = self.cache.peek(key)
                if chunk is None or not self.dirty_tiles:
                    continue
                mouth = self.registry.terrain_index("core:cave_mouth")
                for i, value in enumerate(chunk.terrain):
                    if value == mouth:
                        pos = origin.moved(i % CHUNK_SIZE, i // CHUNK_SIZE)
                        if pos in self.dirty_tiles:
                            found.add(pos)
        return tuple(sorted((p for p in found if abs(p.x-x) + abs(p.y-y) <= CHUNK_SIZE),
                            key=lambda p: (abs(p.x-x) + abs(p.y-y), p.y, p.x)))

    def underground_reader(self) -> Callable[[WorldPos], TileView]:
        """Short-lived sparse reader for cave work. Discard before any mutation.

        Site overlays can change individual cave cells, so a site requires the
        complete generator projection. Ordinary rock follows terrain_at exactly.
        """
        @lru_cache(maxsize=32)
        def stored(key):
            chunk = self._cached_chunk(key)
            if chunk is None and self.generator.sites.has_site(key):
                chunk = self.generator.generate_chunk(key)
            return chunk, self.delta_source.load_chunk_deltas(key)

        def read(pos):
            if pos.z >= 0:
                raise ValueError("underground_reader requires a cave position")
            key, lx, ly = split_world(pos)
            chunk = self.cache.peek(key)
            if chunk is None:
                chunk, deltas = stored(key)
                tid = deltas.get((lx, ly))
                if tid is not None:
                    return TileView(pos, tid, self.registry.terrain(tid))
            tid = self.registry.terrain_id(chunk.get(lx, ly)) if chunk else self.generator.terrain_at(pos)
            return TileView(pos, tid, self.registry.terrain(tid))

        return read

    def prepared_tile_at(self,pos:WorldPos)->TileView|None:
        """Observe materialized terrain without loading or touching cache order.

        Missing resident chunks remain unknown even when a generated copy may
        exist on disk. Preparation/loading belongs to the simulation owner,
        never a renderer, hover or other observational consumer.
        """
        key,lx,ly=split_world(pos)
        chunk=self.cache.peek(key)
        if chunk is None:return None
        tid=self.registry.terrain_id(chunk.get(lx,ly))
        return TileView(pos,tid,self.registry.terrain(tid))
    def set_terrain(self,pos:WorldPos,terrain_id:str)->None:
        if terrain_id not in self.registry.terrains:raise KeyError(terrain_id)
        key,lx,ly=split_world(pos)
        # Pin before loading: if every older chunk is dirty, get() would
        # otherwise evict this new chunk before its mutation can be retained.
        self.cache.pin(key)
        try:
            chunk=self.cache.get(key)
            chunk.set(lx,ly,self.registry.terrain_index(terrain_id))
        except Exception:
            if not any(split_world(p)[0]==key for p in self.dirty_tiles):
                self.cache.clear_pin(key)
            raise
        self.revision+=1
        self.dirty_tiles[pos]=terrain_id
        self._dirty_tile_revisions[pos]=self.revision
    def is_passable(self,pos:WorldPos)->bool:return self.tile_at(pos).terrain.passable
    def environment_at(self, pos: WorldPos):
        """Read natural site potential without realizing terrain or populations."""
        return self.generator.environment_at(pos)

    def topography_at(self,pos:WorldPos):
        """Read authoritative v8 slope/relief fields without realizing terrain."""
        getter=getattr(self.generator,'topography_at',None)
        return getter(pos) if callable(getter) else None

    def climate_at(self,pos:WorldPos):
        """Read authoritative v8 physical climate without realizing terrain."""
        getter=getattr(self.generator,'climate_at',None)
        return getter(pos) if callable(getter) else None

    def coast_at(self,pos:WorldPos,*,prepared_only:bool=True):
        """Read Phase-5 coastal morphology without generating missing plans."""
        getter=getattr(self.generator,'coast_at',None)
        return getter(pos,prepared_only=prepared_only) if callable(getter) else None

    def hydrology_at(self,pos:WorldPos):
        getter=getattr(self.generator,'hydrology_at',None)
        return getter(pos) if callable(getter) else None
    def current_at(self,pos:WorldPos,*,prepared_only:bool=False):
        getter=getattr(self.generator,'current_at',None)
        return getter(pos,prepared_only=prepared_only) if callable(getter) else None
    def crossing_cost(self,pos:WorldPos)->int:
        surface=self.hydrology_at(pos)
        return int(getattr(surface,'crossing_cost',0) or 0) if surface is not None else 0
    def snapshot_dirty_tiles(self)->DirtyTileSnapshot:
        """Capture retry data without clearing edits or releasing chunk pins."""
        return DirtyTileSnapshot(MappingProxyType(dict(self.dirty_tiles)),
                                 MappingProxyType(dict(self._dirty_tile_revisions)))

    def acknowledge_dirty_tiles(self,snapshot:DirtyTileSnapshot)->None:
        """Release only revisions durably saved by this exact snapshot."""
        saved_chunks=set()
        for pos,revision in snapshot.revisions.items():
            if (self._dirty_tile_revisions.get(pos)==revision
                    and self.dirty_tiles.get(pos)==snapshot.tiles[pos]):
                del self.dirty_tiles[pos]
                del self._dirty_tile_revisions[pos]
                saved_chunks.add(split_world(pos)[0])
        pending_chunks={split_world(pos)[0] for pos in self.dirty_tiles}
        for key in saved_chunks-pending_chunks:
            self.cache.clear_pin(key)

    def drain_dirty_tiles(self)->dict[WorldPos,str]:
        """Legacy eager drain; checkpoint writers must snapshot/acknowledge."""
        snapshot=self.snapshot_dirty_tiles()
        self.acknowledge_dirty_tiles(snapshot)
        return dict(snapshot.tiles)
