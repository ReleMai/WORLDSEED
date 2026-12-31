from dataclasses import dataclass
from worldseed.config import CHUNK_SIZE, REGION_CHUNKS


@dataclass(frozen=True, slots=True)
class WorldPos:
    x: int
    y: int
    z: int = 0

    def moved(self, dx: int, dy: int, dz: int = 0) -> "WorldPos":
        return WorldPos(self.x + dx, self.y + dy, self.z + dz)


@dataclass(frozen=True, slots=True)
class ChunkKey:
    x: int
    y: int
    z: int = 0


@dataclass(frozen=True, slots=True)
class RegionKey:
    x: int
    y: int
    z: int = 0


def split_world(pos: WorldPos) -> tuple[ChunkKey, int, int]:
    cx = pos.x // CHUNK_SIZE
    cy = pos.y // CHUNK_SIZE
    lx = pos.x % CHUNK_SIZE
    ly = pos.y % CHUNK_SIZE
    return ChunkKey(cx, cy, pos.z), lx, ly


def chunk_origin(key: ChunkKey) -> WorldPos:
    return WorldPos(key.x * CHUNK_SIZE, key.y * CHUNK_SIZE, key.z)


def region_for_chunk(key: ChunkKey) -> RegionKey:
    return RegionKey(key.x // REGION_CHUNKS, key.y // REGION_CHUNKS, key.z)


def pregen_bounds(center:WorldPos,radius_chunks:int)->tuple[int,int,int,int]:
    key,_,_=split_world(center);r=max(0,int(radius_chunks))
    x0=(key.x-r)*CHUNK_SIZE;y0=(key.y-r)*CHUNK_SIZE
    x1=(key.x+r+1)*CHUNK_SIZE-1;y1=(key.y+r+1)*CHUNK_SIZE-1
    return x0,y0,x1,y1
