from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
import heapq
from typing import Iterable, Mapping

from worldseed.config import SETTLEMENT_PLAN_VERSION
from worldseed.core.canonical import canonical_hash
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.farm_compounds import FarmCompound, farm_compound, terrain_crop_ids
from worldseed.systems.settlement_layouts import choose_layout, resource_definition
from worldseed.world.regional_plan import (
    LandUseParcel,
    RoadSegmentPlan,
    RoomPlanState,
    SettlementPlanState,
    StructurePiecePlan,
    StructurePlanState,
    stable_plan_uid,
)

CARDINALS = ((1, 0), (-1, 0), (0, 1), (0, -1))

SETTLEMENT_RANKS: dict[str, tuple[int, int]] = {
    "homestead": (1, 5),
    "hamlet": (5, 20),
    "village": (15, 60),
    "town": (50, 180),
    "city": (150, 800),
}


@dataclass(frozen=True, slots=True)
class BuildingAnalysis:
    structure_uid: str
    enclosed: bool
    footprint_area: int
    interior_area: int
    roof_percent: int
    building_type: str
    rooms: tuple[RoomPlanState, ...]
    exterior_doorways: tuple[tuple[int, int], ...]


def _bounds(cells: set[tuple[int, int]], margin: int = 1) -> tuple[int, int, int, int]:
    if not cells:
        return 0, 0, 0, 0
    xs = [p[0] for p in cells]
    ys = [p[1] for p in cells]
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def _flood(
    starts: Iterable[tuple[int, int]],
    *,
    blocked: set[tuple[int, int]],
    bounds: tuple[int, int, int, int],
    allowed: set[tuple[int, int]] | None = None,
) -> set[tuple[int, int]]:
    left, top, right, bottom = bounds
    seen: set[tuple[int, int]] = set()
    queue = deque()
    for start in starts:
        if start in blocked:
            continue
        x, y = start
        if not (left <= x <= right and top <= y <= bottom):
            continue
        if allowed is not None and start not in allowed:
            continue
        if start not in seen:
            seen.add(start)
            queue.append(start)
    while queue:
        x, y = queue.popleft()
        for dx, dy in CARDINALS:
            p = (x + dx, y + dy)
            if p in seen or p in blocked:
                continue
            px, py = p
            if not (left <= px <= right and top <= py <= bottom):
                continue
            if allowed is not None and p not in allowed:
                continue
            seen.add(p)
            queue.append(p)
    return seen


def _room_kind(tags: set[str]) -> str:
    if tags & {"forge", "smithy", "anvil", "bellows"}:
        return "smithy"
    if tags & {"oven", "hearth", "kitchen", "cooking"}:
        return "kitchen"
    if tags & {"bed", "sleep"}:
        return "bedroom"
    if tags & {"merchant", "shop", "market"}:
        return "shop"
    if tags & {"healing", "clinic", "medicine", "apothecary"}:
        return "clinic"
    if tags & {"guard", "defense", "watch"}:
        return "watch"
    if tags & {"writing", "archive", "school", "study"}:
        return "study"
    if tags & {"storage", "stockpile", "granary"}:
        return "storage"
    if tags & {"workshop", "station", "crafting", "loom", "carpentry", "tanning"}:
        return "workshop"
    if tags & {"worship", "shrine", "ritual"}:
        return "sanctuary"
    return "room"


def _building_type(room_kinds: list[str], all_tags: set[str]) -> str:
    kinds = set(room_kinds)
    if "smithy" in kinds:
        return "smithy"
    if "shop" in kinds:
        return "market"
    if "clinic" in kinds:
        return "clinic"
    if "watch" in kinds:
        return "watchhouse"
    if "study" in kinds:
        return "archive"
    if "sanctuary" in kinds:
        return "shrine"
    if "workshop" in kinds:
        return "workshop"
    if "bedroom" in kinds:
        return "residence"
    if all_tags & {"stable", "livestock"}:
        return "stable"
    if "storage" in kinds and len(kinds) == 1:
        return "storehouse"
    return "building"


def analyze_building(
    structure_uid: str,
    *,
    wall_cells: Iterable[tuple[int, int]],
    door_cells: Iterable[tuple[int, int]] = (),
    roof_cells: Iterable[tuple[int, int]] = (),
    floor_cells: Iterable[tuple[int, int]] = (),
    fixture_tags: Mapping[tuple[int, int], Iterable[str]] | None = None,
) -> BuildingAnalysis:
    """Detect enclosure, rooms and functional type from physical building cells.

    Exterior detection treats walls and doors as the shell. Room segmentation
    also treats doors as boundaries, so larger buildings with interior partitions
    retain distinct rooms while doorway cells keep their adjacency explicit.
    """
    walls = {tuple(map(int, p)) for p in wall_cells}
    doors = {tuple(map(int, p)) for p in door_cells}
    roofs = {tuple(map(int, p)) for p in roof_cells}
    floors = {tuple(map(int, p)) for p in floor_cells}
    fixtures = {
        tuple(map(int, p)): {str(tag) for tag in tags}
        for p, tags in (fixture_tags or {}).items()
    }
    architecture = walls | doors | floors | set(fixtures)
    if not architecture:
        return BuildingAnalysis(str(structure_uid), False, 0, 0, 0, "open_site", (), ())

    geometry = _room_geometry(architecture, walls | doors, floors, fixtures)
    return _describe_building(structure_uid, architecture, doors, roofs, fixtures, geometry)


def _room_geometry(architecture, shell, floors, fixtures):
    bounds = _bounds(architecture, margin=1)
    left, top, right, bottom = bounds
    perimeter = {
        (x, y)
        for x in range(left, right + 1)
        for y in range(top, bottom + 1)
        if x in (left, right) or y in (top, bottom)
    }
    exterior = _flood(perimeter, blocked=shell, bounds=bounds)
    bounded = {
        (x, y)
        for x in range(left + 1, right)
        for y in range(top + 1, bottom)
        if (x, y) not in shell and (x, y) not in exterior
    }
    interior = bounded & floors if floors else bounded
    if floors:
        interior |= {p for p in fixtures if p in bounded}

    room_cells_remaining = set(interior)
    components: list[set[tuple[int, int]]] = []
    while room_cells_remaining:
        start = min(room_cells_remaining)
        component = _flood([start], blocked=shell, bounds=bounds, allowed=room_cells_remaining)
        if not component:
            component = {start}
        room_cells_remaining -= component
        components.append(component)
    return exterior, interior, components


def _describe_building(structure_uid, architecture, doors, roofs, fixtures, geometry):
    exterior, interior, components = geometry
    enclosed = bool(interior)
    room_rows = []
    exterior_doorways: set[tuple[int, int]] = set()
    for component in components:
        doorway_cells: set[tuple[int, int]] = set()
        tags: set[str] = set()
        for cell in component:
            tags.update(fixtures.get(cell, ()))
            x, y = cell
            for dx, dy in CARDINALS:
                door = (x + dx, y + dy)
                if door not in doors:
                    continue
                doorway_cells.add(door)
                if (door[0] + dx, door[1] + dy) in exterior:
                    exterior_doorways.add(door)
        room_rows.append((min(component), component, doorway_cells, tags))

    room_rows.sort(key=lambda row: (row[0][1], row[0][0], len(row[1])))
    rooms: list[RoomPlanState] = []
    all_tags: set[str] = set()
    for _, component, doorway_cells, tags in room_rows:
        all_tags.update(tags)
        ordered_cells = sorted(component, key=lambda p: (p[1], p[0]))
        ordered_doors = sorted(doorway_cells, key=lambda p: (p[1], p[0]))
        roofed = sum(1 for p in component if p in roofs)
        roof_percent = 0 if not component else roofed * 100 // len(component)
        kind = _room_kind(tags)
        rooms.append(RoomPlanState(
            uid=stable_plan_uid("room", str(structure_uid), kind, ordered_cells),
            structure_plan_id=str(structure_uid),
            kind=kind,
            cells=ordered_cells,
            doorway_cells=ordered_doors,
            area=len(component),
            enclosed=True,
            sheltered=roof_percent >= 60,
            roof_percent=roof_percent,
        ))

    interior_roofed = sum(1 for p in interior if p in roofs)
    roof_percent = 0 if not interior else interior_roofed * 100 // len(interior)
    return BuildingAnalysis(
        structure_uid=str(structure_uid),
        enclosed=enclosed,
        footprint_area=len(architecture | interior),
        interior_area=len(interior),
        roof_percent=roof_percent,
        building_type=_building_type([room.kind for room in rooms], all_tags) if enclosed else "open_site",
        rooms=tuple(rooms),
        exterior_doorways=tuple(sorted(exterior_doorways, key=lambda p: (p[1], p[0]))),
    )


@dataclass(slots=True)
class _ConstructionLayout:
    walls: list[tuple[tuple[int, int], str]]
    footprint: list[tuple[int, int]]
    interior: list[tuple[int, int]]
    clearance: set[tuple[int, int]]
    fixtures: list[tuple[str, tuple[int, int]]]
    rooms: tuple[set, set, list[set]]


def settlement_piece_groups(registry) -> dict[str, tuple]:
    """Return deterministic category buckets consumed by settlement generation."""
    groups: dict[str, list] = {}
    for piece in registry.settlement_pieces.values():
        groups.setdefault(piece.category, []).append(piece)
    return {
        category: tuple(sorted(values, key=lambda piece: piece.id))
        for category, values in sorted(groups.items())
    }


@dataclass(slots=True)
class SettlementSkeleton:
    """Persistent, reconstructable Phase-8 settlement skeleton.

    The skeleton owns spatial planning only: streets, gateways, commons and
    land-use parcels. Population/economy remain in the simulation ledger.
    """
    plan: SettlementPlanState
    roads: list[RoadSegmentPlan] = field(default_factory=list)
    parcels: list[LandUseParcel] = field(default_factory=list)
    structures: list[StructurePlanState] = field(default_factory=list)
    rooms: list[RoomPlanState] = field(default_factory=list)
    pieces: list[StructurePiecePlan] = field(default_factory=list)
    fingerprint: str = ""
    # v13 growth replays the exact founding size even in unchartered fixtures.
    founding_population: int = 0

    def to_dict(self) -> dict:
        payload = {
            "plan": asdict(self.plan),
            "roads": [asdict(row) for row in self.roads],
            "parcels": [asdict(row) for row in self.parcels],
            "structures": [asdict(row) for row in self.structures],
            "rooms": [asdict(row) for row in self.rooms],
            # The largest table is flat and scalar. Avoid recursively copying
            # thousands of immutable coordinates, IDs and labels on every save.
            "pieces": [{"uid": p.uid, "structure_plan_id": p.structure_plan_id,
                        "piece_id": p.piece_id, "x": p.x, "y": p.y,
                        "layer": p.layer, "role": p.role} for p in self.pieces],
        }
        if self.founding_population > 0:
            payload["founding_population"] = self.founding_population
        payload["fingerprint"] = self.fingerprint or canonical_hash(payload)
        return payload

    @classmethod
    def from_dict(cls, raw: dict) -> "SettlementSkeleton":
        plan_raw = dict(raw["plan"])
        if plan_raw.get("atlas_bounds") is not None:
            plan_raw["atlas_bounds"] = tuple(int(v) for v in plan_raw["atlas_bounds"])
        plan_raw["common_cells"] = [tuple(map(int, p)) for p in plan_raw.get("common_cells", ())]
        plan_raw["gateway_cells"] = [tuple(map(int, p)) for p in plan_raw.get("gateway_cells", ())]
        plan = SettlementPlanState(**plan_raw)
        roads = []
        for item in raw.get("roads", ()):
            row = dict(item)
            row["polyline"] = [tuple(map(int, p)) for p in row.get("polyline", ())]
            row["chunk_corridor"] = [tuple(map(int, p)) for p in row.get("chunk_corridor", ())]
            roads.append(RoadSegmentPlan(**row))
        parcels = []
        for item in raw.get("parcels", ()):
            row = dict(item)
            row["cells"] = [tuple(map(int, p)) for p in row.get("cells", ())]
            parcels.append(LandUseParcel(**row))
        structures = []
        for item in raw.get("structures", ()):
            row = dict(item)
            row["footprint"] = [tuple(map(int, p)) for p in row.get("footprint", ())]
            if row.get("entrance") is not None:
                row["entrance"] = tuple(map(int, row["entrance"]))
            structures.append(StructurePlanState(**row))
        rooms = []
        for item in raw.get("rooms", ()):
            row = dict(item)
            row["cells"] = [tuple(map(int, p)) for p in row.get("cells", ())]
            row["doorway_cells"] = [tuple(map(int, p)) for p in row.get("doorway_cells", ())]
            rooms.append(RoomPlanState(**row))
        pieces = [StructurePiecePlan(**dict(item)) for item in raw.get("pieces", ())]
        return cls(plan, roads, parcels, structures, rooms, pieces, str(raw.get("fingerprint", "")),
                   int(raw.get("founding_population", 0)))


def lodging_capacity(structure, rooms):
    """One shared occupancy rule for generation, expansion and property ledgers."""
    if structure.destroyed:
        return 0
    beds = sum(room.kind == "bedroom" for room in rooms)
    if structure.function == "residence":
        return max(4, beds * 4, structure.interior_area // 3)
    if structure.function in {"inn", "barracks", "outskirt_camp"}:
        return max(8, beds * 8, (structure.interior_area * 2) // 3)
    return 0


def settlement_rank_for_population(population: int) -> str:
    population = max(0, int(population))
    if population < 6:
        return "homestead"
    if population < 21:
        return "hamlet"
    if population < 61:
        return "village"
    if population < 181:
        return "town"
    return "city"


class SettlementSkeletonPlanner:
    """Terrain-aware bounded settlement planner for RC14 Phase 8.

    Roads are chosen before parcels. The planner reads prepared environmental
    fields only and never realizes terrain/NPCs. It persists one stable physical
    plan that later local materialization and RC17 schedules can consume.
    """

    _RADIUS = {"homestead": 25, "hamlet": 35, "village": 49, "town": 66, "city": 86}
    _RESIDENTIAL_TARGET = {"homestead": 2, "hamlet": 6, "village": 14, "town": 28, "city": 52}
    _FARM_TARGET = {"homestead": 1, "hamlet": 2, "village": 4, "town": 7, "city": 10}
    _LOCAL_STREETS = {"homestead": 0, "hamlet": 1, "village": 2, "town": 4, "city": 6}

    def __init__(self, world, version: int | None = None):
        self.world = world
        self.seed = world.generator.world_seed
        if version is None:
            version = getattr(world, "settlement_plan_version", SETTLEMENT_PLAN_VERSION)
        self.version = int(version)
        self.cache_source = world.delta_source
        self._cache: dict[str, SettlementSkeleton] = {}
        self._env_cache: dict[tuple[int, int], object | None] = {}
        self._access_reserved: set[tuple[int,int]] = set()
        self.settlements = {}

    def _env(self, x: int, y: int):
        key = (int(x), int(y))
        if key not in self._env_cache:
            self._env_cache[key] = self.world.environment_at(WorldPos(key[0], key[1], 0))
        return self._env_cache[key]

    def _legal(self, x: int, y: int) -> bool:
        env = self._env(x, y)
        return bool(env is not None and not env.open_water and env.slope <= 78 and env.flood_risk <= 88)

    def _road_cost(self, x: int, y: int, existing: set[tuple[int, int]]) -> int | None:
        env = self._env(x, y)
        if env is None or env.open_water or env.slope > 88 or env.flood_risk > 95:
            return None
        if (x, y) in existing:
            return 3
        return 10 + env.slope * 2 + env.flood_risk * 3 + max(0, env.wetness - 60) * 2 + env.farmland // 6

    def _bounds(self, region_plan, rank: str) -> tuple[int, int, int, int]:
        radius = self._RADIUS[rank]
        if self.version >= 10:
            radius += 36
        if self.version >= 18 and rank != "homestead":
            radius += 22
        if self.version >= 21 and rank != "homestead":
            radius += {"hamlet": 24, "village": 42, "town": 57, "city": 67}[rank]
        ax, ay = region_plan.settlement_anchor
        region_size = 512
        x0, y0 = region_plan.region_x * region_size, region_plan.region_y * region_size
        return (
            max(x0 + 8, ax - radius), max(y0 + 8, ay - radius),
            min(x0 + region_size - 9, ax + radius), min(y0 + region_size - 9, ay + radius),
        )

    def _nearest_legal(self, target: tuple[int, int], bounds: tuple[int, int, int, int], radius: int = 8) -> tuple[int, int] | None:
        left, top, right, bottom = bounds
        tx, ty = target
        rows = []
        for d in range(radius + 1):
            for dy in range(-d, d + 1):
                dx = d - abs(dy)
                for sx in ({-1, 1} if dx else {1}):
                    x, y = tx + sx * dx, ty + dy
                    if left <= x <= right and top <= y <= bottom and self._legal(x, y):
                        env = self._env(x, y)
                        rows.append((d, env.slope + env.flood_risk * 2, y, x))
            if rows:
                row = min(rows)
                return row[3], row[2]
        return None

    def _common_center(self, anchor: tuple[int, int], bounds: tuple[int, int, int, int]) -> tuple[int, int]:
        ax, ay = anchor
        candidates = []
        for y in range(ay - 5, ay + 6):
            for x in range(ax - 5, ax + 6):
                if not (bounds[0] <= x <= bounds[2] and bounds[1] <= y <= bounds[3]):
                    continue
                env = self._env(x, y)
                if env is None or env.open_water:
                    continue
                distance = abs(x - ax) + abs(y - ay)
                score = env.slope * 3 + env.flood_risk * 4 + max(0, env.wetness - 70) * 2 + distance * 4
                candidates.append((score, y, x))
        if not candidates:
            # The old fallback only searched 12 cells while village/town/city
            # planning bounds extend 42/58/76 cells. A hydrology-resolved lake or
            # broad floodplain could therefore produce a false "no legal site"
            # even when dry legal ground existed elsewhere inside the bounds.
            left,top,right,bottom=bounds
            radius=max(abs(ax-left),abs(ax-right),abs(ay-top),abs(ay-bottom))
            legal = self._nearest_legal(anchor, bounds, radius=radius)
            if legal is None:
                raise ValueError("Settlement anchor has no legal common site inside planning bounds")
            return legal
        _, y, x = min(candidates)
        return x, y

    @staticmethod
    def _square(center: tuple[int, int], half: int) -> set[tuple[int, int]]:
        cx, cy = center
        return {(x, y) for y in range(cy - half, cy + half + 1) for x in range(cx - half, cx + half + 1)}

    def _gateway_targets(self, region_plan, common: tuple[int, int], bounds: tuple[int, int, int, int], rank: str) -> list[tuple[int, int]]:
        left, top, right, bottom = bounds
        if self.version >= 12:
            # A regional exit is only potential until the strategic graph binds
            # a real route. Do not pave an empty tail to the planning boundary.
            radius = {"homestead":18,"hamlet":26,"village":36,"town":46,"city":58}[rank]
            left=max(left,common[0]-radius);right=min(right,common[0]+radius)
            top=max(top,common[1]-radius);bottom=min(bottom,common[1]+radius)
            bounds=(left,top,right,bottom)
        region_x0, region_y0 = region_plan.region_x * 512, region_plan.region_y * 512
        targets = []
        for road in sorted(region_plan.roads, key=lambda row: (row.direction, row.offset, row.road_class)):
            if road.direction == "north":
                raw = (region_x0 + int(road.offset), top)
            elif road.direction == "south":
                raw = (region_x0 + int(road.offset), bottom)
            elif road.direction == "west":
                raw = (left, region_y0 + int(road.offset))
            else:
                raw = (right, region_y0 + int(road.offset))
            raw = (max(left, min(right, raw[0])), max(top, min(bottom, raw[1])))
            target = self._nearest_legal(raw, bounds, radius=10)
            if target and target not in targets:
                targets.append(target)

        if targets:
            return targets[:4]

        # Isolated settlements still need an outward-facing access lane. Select
        # the best legal edge sites from terrain rather than random directions.
        edge = []
        samples = (1, 2, 3)
        for n in samples:
            x = left + (right - left) * n // 4
            y = top + (bottom - top) * n // 4
            for raw in ((x, top), (x, bottom), (left, y), (right, y)):
                target = self._nearest_legal(raw, bounds, radius=6)
                if target is None:
                    continue
                env = self._env(*target)
                edge.append((env.slope * 2 + env.flood_risk * 3 + abs(target[0]-common[0])//4 + abs(target[1]-common[1])//4, target[1], target[0]))
        wanted = 1 if rank in {"homestead", "hamlet"} else 2
        out = []
        for _, y, x in sorted(edge):
            p = (x, y)
            if p not in out:
                out.append(p)
            if len(out) >= wanted:
                break
        return out

    def _route_gateway_targets(
        self,
        route_links,
        bounds: tuple[int,int,int,int],
    ) -> list[dict]:
        """Project selected strategic-route portals onto settlement-plan edges."""
        left,top,right,bottom=bounds
        out=[]
        for link in sorted(route_links or (),key=lambda row:(str(row.get("route_id","")),str(row.get("direction","")))):
            direction=str(link.get("direction",""))
            portal=tuple(map(int,link.get("portal_cell",(0,0))))
            if direction=="north":raw=(portal[0],top)
            elif direction=="south":raw=(portal[0],bottom)
            elif direction=="west":raw=(left,portal[1])
            elif direction=="east":raw=(right,portal[1])
            else:continue
            raw=(max(left,min(right,raw[0])),max(top,min(bottom,raw[1])))
            target=self._nearest_legal(raw,bounds,radius=12)
            if target is None and self.version < 13:continue
            out.append({
                "target":target or raw,
                "unreachable":target is None,
                "route_id":str(link.get("route_id","")),
                "road_class":str(link.get("road_class","road")),
                "crossing_id":str(link.get("crossing_id","")),
            })
            if len(out)>=4:break
        return out

    def _path(
        self,
        start: tuple[int, int],
        goal: tuple[int, int],
        bounds: tuple[int, int, int, int],
        existing: set[tuple[int, int]],
        blocked: set[tuple[int, int]] | frozenset = frozenset(),
    ) -> list[tuple[int, int]]:
        if start == goal:
            return [start]
        left, top, right, bottom = bounds
        queue = [(0, 0, start[1], start[0])]
        best = {start: 0}
        came: dict[tuple[int, int], tuple[int, int]] = {}
        while queue:
            _, cost, y, x = heapq.heappop(queue)
            node = (x, y)
            if cost != best.get(node):
                continue
            if node == goal:
                path = [node]
                while node in came:
                    node = came[node]
                    path.append(node)
                path.reverse()
                return path
            for dx, dy in CARDINALS:
                nx, ny = x + dx, y + dy
                if not (left <= nx <= right and top <= ny <= bottom):
                    continue
                if (nx, ny) in blocked:
                    continue
                step = self._road_cost(nx, ny, existing)
                if step is None:
                    continue
                ncost = cost + step
                nxt = (nx, ny)
                if ncost >= best.get(nxt, 10**18):
                    continue
                best[nxt] = ncost
                came[nxt] = node
                heuristic = (abs(goal[0]-nx) + abs(goal[1]-ny)) * 8
                heapq.heappush(queue, (ncost + heuristic, ncost, ny, nx))
        return []

    def _best_functional_site(
        self,
        common: tuple[int, int],
        bounds: tuple[int, int, int, int],
        *,
        kind: str,
        archetype: str,
        occupied: set[tuple[int, int]],
    ) -> tuple[int, int] | None:
        left, top, right, bottom = bounds
        rows = []
        for y in range(top + 5, bottom - 4, 4):
            for x in range(left + 5, right - 4, 4):
                if (x, y) in occupied:
                    continue
                env = self._env(x, y)
                if env is None or env.open_water or env.slope > 72 or env.flood_risk > 82:
                    continue
                distance = abs(x-common[0]) + abs(y-common[1])
                if kind == "farm":
                    score = env.farmland * 5 + env.soil_fertility * 2 - env.slope * 3 - env.flood_risk * 3 + min(distance, 50)
                else:
                    if archetype == "mining":
                        resource = env.resources.stone * 6
                    elif archetype == "forest":
                        resource = env.resources.timber * 6
                    elif archetype in {"fishing", "river_market"}:
                        resource = env.resources.freshwater * 5 + env.resources.stone
                    else:
                        resource = env.resource_opportunity * 4
                    score = resource - env.flood_risk * 2 - env.slope + min(distance, 45)
                tie = int((x * 73856093 ^ y * 19349663) & 0xFFFF)
                rows.append((-score, tie, y, x))
        if not rows:
            return None
        _, _, y, x = min(rows)
        return x, y

    def _resource_profile(self, common: tuple[int, int], archetype: str) -> list[str]:
        """Choose exactly two causal, terrain-backed primary resource systems."""
        samples=[]
        cx,cy=common
        for oy in (-12,-6,0,6,12):
            for ox in (-12,-6,0,6,12):
                env=self._env(cx+ox,cy+oy)
                if env is not None and not env.open_water:samples.append(env)
        if not samples:
            return ["farming","logging"]
        # Older deterministic test fixtures and legacy environment readers do not
        # expose every newer terrain diagnostic.  Resource selection must remain
        # compatible with their shared physical fields instead of making planning
        # depend on an optional presentation metric.
        avg=lambda name,default=0:sum(int(getattr(row,name,default)) for row in samples)//len(samples)
        timber=sum(row.resources.timber for row in samples)//len(samples)
        stone=sum(row.resources.stone for row in samples)//len(samples)
        fresh=sum(row.resources.freshwater for row in samples)//len(samples)
        farmland=avg("farmland");fertility=avg("soil_fertility");wetness=avg("wetness")
        scores={
            "mining":stone*5+avg("slope")*2,
            "logging":timber*6+max(0,70-farmland),
            "farming":farmland*5+fertility*3-max(0,wetness-78)*3,
            "livestock":farmland*3+max(0,75-wetness)*2+max(0,70-avg("slope")),
            "fishing":fresh*5+wetness*2,
        }
        preferred={
            "mining":"mining","forest":"logging","agrarian":"farming",
            "fishing":"fishing","river_market":"fishing","frontier":"livestock",
        }.get(archetype)
        if preferred:scores[preferred]+=240
        if self.version >= 18 and farmland >= 48 and fertility >= 42 and avg("slope") <= 34:
            # Arable land near a port or woodland can sustain a mixed economy.
            scores["farming"] += min(125, farmland + fertility // 2)
        ordered=sorted(scores,key=lambda key:(-scores[key],key))
        return ordered[:2]

    def _production_site(self, common, bounds, resource, occupied, sector, weights=None, preferred_sites=()):
        """Choose one bounded, buildable district from its actual resource fields.

        Districts reserve their whole footprint before housing, rather than
        offsetting a second industry from the first regardless of terrain.
        Cheap samples rank candidates; only the best twelve get exact checks.
        """
        definition = resource_definition(resource)
        width, height = definition.size
        left, top, right, bottom = bounds
        rows = []
        preferred = set(preferred_sites)
        candidates = {(x,y) for y in range(top + height//2 + 1,bottom - height//2,6)
                      for x in range(left + width//2 + 1,right - width//2,6)} | preferred
        for x,y in sorted(candidates,key=lambda p:(p[1],p[0])):
            if not (left+width//2 < x < right-width//2 and top+height//2 < y < bottom-height//2):
                continue
            distance = abs(x-common[0]) + abs(y-common[1])
            if distance < 18:
                continue
            footprint = self._rect((x,y), width, height)
            if footprint & occupied:
                continue
            samples = ((x,y), (x-width//2,y-height//2),
                       (x+width//2,y-height//2), (x-width//2,y+height//2),
                       (x+width//2,y+height//2))
            if not all(self._legal(*cell) for cell in samples):
                continue
            score = sum(definition.score(self._env(*cell),weights) for cell in samples)//len(samples)
            # Production pulls a district outward, while a mild sector
            # preference separates compounds without overriding terrain.
            alignment = sector[0]*(x-common[0]) + sector[1]*(y-common[1])
            score += min(45,distance) + max(-35,min(35,alignment))
            if (x,y) in preferred:
                score += 60  # Real cave access, not an invented ore deposit.
            rows.append((-score,y,x))
        for _, y, x in sorted(rows)[:12]:
            if all(self._legal(*cell) for cell in sorted(self._rect((x,y),width,height))):
                return x,y
        return None

    def _crop_profile(self, common: tuple[int,int], specializations: list[str]) -> list[str]:
        if "farming" not in specializations:return []
        env=self._env(*common)
        if env is None and self.version < 10:return ["core:turnip","core:barley"]
        return terrain_crop_ids(env,getattr(self.world,"registry",None))

    def _livestock_profile(self, common: tuple[int,int], specializations: list[str]) -> list[str]:
        if "livestock" not in specializations:return []
        env=self._env(*common)
        if env is None or env.wetness>=60 or env.resources.timber>=70:
            herd = ["core:pig", "core:chicken"]
        elif env.slope>=45:
            herd = ["core:sheep", "core:chicken"]
        else:
            herd = ["core:cow", "core:sheep"]
        if self.version >= 25 and env and env.wetness < 36:
            herd = ["core:sheep", "core:chicken"]
        if self.version >= 22:
            # Retain both food animals. A working pair uses the same pen
            # and trough, with species chosen for local haulage conditions.
            if env is None or env.wetness < 36:
                herd.append("core:donkey")
            elif env.slope >= 32 or env.resources.timber >= 70:
                herd.append("core:mule")
            else:
                herd.append("core:horse")
        return herd

    def _curved_path(
        self,
        start: tuple[int,int],
        goal: tuple[int,int],
        bounds: tuple[int,int,int,int],
        existing: set[tuple[int,int]],
        slot: str,
        blocked: set[tuple[int, int]] | frozenset = frozenset(),
    ) -> list[tuple[int,int]]:
        """Route through a stable off-axis control point to avoid ruler roads."""
        dx=goal[0]-start[0];dy=goal[1]-start[1]
        length=abs(dx)+abs(dy)
        # V15 follows terrain and existing streets directly. A fabricated
        # bend can send both halves back along the same blind spur.
        if self.version >= 15 or length<10:return self._path(start,goal,bounds,existing,blocked)
        sign=-1 if hash_u64(
            self.seed,"settlement-road-bend",slot,
            start[0],start[1],goal[0],goal[1],
        )&1 else 1
        bend=max(2,min(9,length//5))
        scale=max(1,max(abs(dx),abs(dy)))
        mx=(start[0]+goal[0])//2 + sign*(-dy)*bend//scale
        my=(start[1]+goal[1])//2 + sign*dx*bend//scale
        raw=(max(bounds[0],min(bounds[2],mx)),max(bounds[1],min(bounds[3],my)))
        control=self._nearest_legal(raw,bounds,radius=7)
        if control is None or control in blocked:return self._path(start,goal,bounds,existing,blocked)
        first=self._path(start,control,bounds,existing,blocked)
        if not first:return self._path(start,goal,bounds,existing,blocked)
        second=self._path(control,goal,bounds,existing|set(first),blocked)
        return first+second[1:] if second else self._path(start,goal,bounds,existing,blocked)

    @staticmethod
    def _rect(center: tuple[int, int], width: int, height: int) -> set[tuple[int, int]]:
        cx, cy = center
        left = cx - width // 2
        top = cy - height // 2
        return {(x, y) for y in range(top, top + height) for x in range(left, left + width)}

    @staticmethod
    def _approach_point(center: tuple[int,int], width: int, height: int, origin: tuple[int,int]) -> tuple[int,int]:
        """Place a road endpoint just outside a functional parcel, facing town."""
        cx,cy=center; ox,oy=origin
        dx,dy=ox-cx,oy-cy
        if abs(dx)>=abs(dy):
            step=width//2+1
            return (cx+(step if dx>=0 else -step),cy)
        step=height//2+1
        return (cx,cy+(step if dy>=0 else -step))

    def _parcel(
        self,
        plan_uid: str,
        slot: str,
        kind: str,
        purpose: str,
        center: tuple[int, int],
        width: int,
        height: int,
        *,
        forbidden: set[tuple[int, int]],
        road_cells: set[tuple[int, int]],
        access_road_id: str = "",
        min_legal_ratio: int = 82,
    ) -> LandUseParcel | None:
        raw = self._rect(center, width, height)
        if raw & forbidden:
            return None
        legal = {p for p in raw if self._legal(*p)}
        if len(legal) * 100 < len(raw) * min_legal_ratio:
            return None
        cells = legal - road_cells
        if self.version >= 20 and purpose in {"mine_approach", "logging_yard"}:
            # A real cave mouth stays outside the buildable parcel. Mining
            # routes still use the cave generator's entrance, never a prop.
            caves = getattr(self.world.generator, "caves", None)
            if caves:
                cells = {p for p in sorted(cells) if caves.entrance(*p) is None}
        if len(cells) * 100 < len(raw) * 65:
            return None
        values = [self._env(*p) for p in cells]
        fertility = sum(v.soil_fertility for v in values) // len(values)
        wetness = sum(v.wetness for v in values) // len(values)
        terrain_score = sum(max(0, 100-v.slope-v.flood_risk//2) for v in values) // len(values)
        ordered = sorted(cells, key=lambda p: (p[1], p[0]))
        parcel = LandUseParcel(
            uid=stable_plan_uid("parcel", plan_uid, slot, ordered),
            settlement_plan_id=plan_uid,
            cells=ordered,
            kind=kind,
            fertility=fertility,
            wetness=wetness,
            purpose=purpose,
            access_road_id=access_road_id,
            terrain_score=terrain_score,
        )
        if self.version >= 10 and kind in {"residential","civic","industrial"} and (
                self.version >= 20 or purpose not in {"mine_approach","logging_yard"}):
            # A curved street can split a nominal 7x7 lot into two unusable
            # slivers. Reject that lot now so services/lodging try another site.
            if self._building_rect(parcel,large=True) is None:
                return None
        return parcel

    @staticmethod
    def _parcel_bbox(parcel: LandUseParcel) -> tuple[int, int, int, int]:
        xs=[p[0] for p in parcel.cells]; ys=[p[1] for p in parcel.cells]
        return min(xs),min(ys),max(xs),max(ys)

    @staticmethod
    def _piece_choice(registry, category: str, *, tags: tuple[str, ...] = (), contains: str = ""):
        if registry is None:
            return None
        rows=[]
        for piece in registry.settlement_pieces.values():
            if piece.category!=category:
                continue
            if tags and not all(tag in piece.tags or tag in piece.room_tags for tag in tags):
                continue
            if contains and contains not in piece.id:
                continue
            rows.append(piece)
        return min(rows,key=lambda p:p.id,default=None)

    def _wall_piece_for(self, archetype: str, shape: str):
        registry=getattr(self.world,"registry",None)
        material="stone" if archetype=="mining" else "timber"
        return (
            self._piece_choice(registry,"wall",contains=f"{material}_{shape}")
            or self._piece_choice(registry,"wall",contains=f"{material}_straight")
            or self._piece_choice(registry,"wall",contains=material)
            or self._piece_choice(registry,"wall")
        )

    def _material_choices(self, archetype: str):
        registry=getattr(self.world,"registry",None)
        wall=self._wall_piece_for(archetype,"straight")
        floor_contains="stone_plain" if archetype=="mining" else "plank_plain"
        floor=self._piece_choice(registry,"floor",contains=floor_contains) or self._piece_choice(registry,"floor",contains="stone" if archetype=="mining" else "plank") or self._piece_choice(registry,"floor")
        roof_contains="stone" if archetype=="mining" else ("timber" if archetype in {"forest","frontier"} else "thatch")
        roof=self._piece_choice(registry,"roof",contains=roof_contains) or self._piece_choice(registry,"roof")
        door_contains="stone_arch" if archetype=="mining" else "wood_door"
        door=self._piece_choice(registry,"opening",contains=door_contains) or self._piece_choice(registry,"opening",tags=("door",)) or self._piece_choice(registry,"opening")
        return wall,floor,roof,door

    @staticmethod
    def _road_cell_set(roads: Iterable[RoadSegmentPlan]) -> set[tuple[int,int]]:
        return {tuple(p) for road in roads for p in road.polyline}

    def _select_entrance(
        self,
        shell: set[tuple[int,int]],
        interior: set[tuple[int,int]],
        road_cells: set[tuple[int,int]],
        footprint: set[tuple[int,int]],
    ) -> tuple[tuple[int,int],tuple[int,int],tuple[int,int]]:
        """Choose a cardinally usable, non-corner doorway facing the street."""
        edges=[]
        for cell in sorted(shell,key=lambda p:(p[1],p[0])):
            x,y=cell
            for dx,dy in CARDINALS:
                outside=(x+dx,y+dy);inside=(x-dx,y-dy)
                if outside not in footprint and inside in interior and (self.version < 12 or (dx,dy)==(0,1)):
                    edges.append((cell,outside,inside))
        candidates=[]
        for cell,outside,inside in edges:
            if cell not in shell or inside not in interior:
                continue
            road_dist=min(abs(outside[0]-rx)+abs(outside[1]-ry) for rx,ry in road_cells)
            candidates.append((0 if outside in road_cells else 1,road_dist,cell[1],cell[0],cell,outside,inside))
        if not candidates:
            raise ValueError("Building shell has no cardinally accessible entrance cell")
        *_,cell,outside,inside=min(candidates,key=lambda row:row[:4])
        return cell,outside,inside

    def _facade_frontages(self, starts, road_cells, parcel_cells, footprint):
        """Parcel-only searches. Terrain-aware detours still belong to the planner."""
        for outside in starts:
            yield outside, self._frontage_path(outside, road_cells, parcel_cells, footprint)

    def _access_obstacles(self, footprint, parcel_cells):
        return footprint | (self._access_reserved - parcel_cells)

    def _facade_access(self, shell, interior, road_cells, footprint, parcel_cells):
        """Choose a genuinely reachable south-facing door, not a roof marker."""
        blocked = self._access_obstacles(footprint, parcel_cells)
        center_x = (min(x for x,_ in footprint)+max(x for x,_ in footprint))//2
        candidates = []
        def starts():
            for x,y in sorted(shell,key=lambda p:(p[1],p[0])):
                outside=(x,y+1)
                if outside not in footprint and (x,y-1) in interior and outside not in blocked and self._legal(*outside):
                    yield outside

        for outside, frontage in self._facade_frontages(starts(), road_cells, parcel_cells, footprint):
            x,y=outside[0],outside[1]-1
            inside=(x,y-1)
            if not any(cell in road_cells for cell in frontage):
                frontage=self._service_path(outside,road_cells,blocked)
            if any(cell in road_cells for cell in frontage):
                candidates.append((len(frontage),abs(x-center_x),y,x,(x,y),outside,inside,frontage))
        if not candidates:
            raise ValueError("Building has no reachable south-facing facade")
        *_,cell,outside,inside,frontage=min(candidates,key=lambda row:row[:4])
        return cell,outside,inside,frontage

    @staticmethod
    def _frontage_path(
        start: tuple[int,int],
        road_cells: set[tuple[int,int]],
        parcel_cells: set[tuple[int,int]],
        blocked: set[tuple[int,int]],
        *,
        limit: int = 18,
    ) -> list[tuple[int,int]]:
        """Find a short parcel-contained threshold path from the door to a road."""
        if start in road_cells:
            return [start]
        allowed=(set(parcel_cells)-set(blocked))|set(road_cells)|{start}
        queue=[start];came={start:None}
        target=None
        for cell in queue:
            if cell in road_cells:
                target=cell;break
            if len(came)>512:
                break
            x,y=cell
            for nxt in ((x,y-1),(x+1,y),(x,y+1),(x-1,y)):
                if nxt in came or nxt not in allowed:
                    continue
                if abs(nxt[0]-start[0])+abs(nxt[1]-start[1])>limit:
                    continue
                came[nxt]=cell;queue.append(nxt)
        if target is None:
            return [start]
        out=[];cur=target
        while cur is not None:
            out.append(cur);cur=came[cur]
        out.reverse()
        return out

    @staticmethod
    def _service_targets(start, road_cells, limit):
        ranked=sorted(
            road_cells,
            key=lambda p:(abs(p[0]-start[0])+abs(p[1]-start[1]),p[1],p[0]),
        )
        return [p for p in ranked[:12] if abs(p[0]-start[0])+abs(p[1]-start[1])<=limit]

    def _service_path(
        self,
        start: tuple[int,int],
        road_cells: set[tuple[int,int]],
        blocked: set[tuple[int,int]],
        *,
        limit: int = 32,
    ) -> list[tuple[int,int]]:
        """Terrain-aware fallback from a doorway apron to the nearest real street."""
        if not road_cells:
            return [start]
        targets=self._service_targets(start,road_cells,limit)
        if not targets:
            return [start]
        target_set=set(targets)
        minx=min([start[0]]+[p[0] for p in targets])-5
        maxx=max([start[0]]+[p[0] for p in targets])+5
        miny=min([start[1]]+[p[1] for p in targets])-5
        maxy=max([start[1]]+[p[1] for p in targets])+5
        queue=[(0,0,start[1],start[0],start)]
        came={start:None};cost={start:0}
        found=None
        while queue:
            _,g,_,_,cell=heapq.heappop(queue)
            if cell in target_set:
                found=cell;break
            x,y=cell
            for nxt in ((x,y-1),(x+1,y),(x,y+1),(x-1,y)):
                if nxt in blocked or nxt in came:
                    continue
                if not (minx<=nxt[0]<=maxx and miny<=nxt[1]<=maxy):
                    continue
                if abs(nxt[0]-start[0])+abs(nxt[1]-start[1])>limit:
                    continue
                if nxt not in road_cells and not self._legal(*nxt):
                    continue
                env=self._env(*nxt)
                step=1 if nxt in road_cells else 2+(0 if env is None else env.slope//18+env.flood_risk//25)
                ng=g+step
                came[nxt]=cell;cost[nxt]=ng
                h=min(abs(nxt[0]-tx)+abs(nxt[1]-ty) for tx,ty in targets)
                heapq.heappush(queue,(ng+h,ng,nxt[1],nxt[0],nxt))
        if found is None:
            return [start]
        out=[];cur=found
        while cur is not None:
            out.append(cur);cur=came[cur]
        out.reverse()
        return out

    def _building_rect(self, parcel: LandUseParcel, *, large: bool) -> tuple[int,int,int,int] | None:
        left,top,right,bottom=self._parcel_bbox(parcel)
        available_w=right-left+1; available_h=bottom-top+1
        target_w=7 if large and available_w>=7 else 5 if available_w>=5 else available_w
        target_h=5 if available_h>=5 else available_h
        if target_w<4 or target_h<4:
            return None
        cx=(left+right)//2; cy=(top+bottom)//2
        parcel_cells=set(parcel.cells)
        sizes=[]
        for size in (
            (target_w,target_h),(min(5,target_w),target_h),
            (target_w,4),(min(5,target_w),4),(4,target_h),(4,4),
        ):
            if size not in sizes and size[0]>=4 and size[1]>=4:sizes.append(size)
        for width,height in sizes:
            x0=cx-width//2;y0=cy-height//2
            rect={(x,y) for y in range(y0,y0+height) for x in range(x0,x0+width)}
            if rect.issubset(parcel_cells):
                return x0,y0,width,height
            candidates=[]
            for sy in range(top,bottom-height+2):
                for sx in range(left,right-width+2):
                    cells={(x,y) for y in range(sy,sy+height) for x in range(sx,sx+width)}
                    if cells.issubset(parcel_cells):
                        candidates.append((abs((sx+width//2)-cx)+abs((sy+height//2)-cy),sy,sx))
            if candidates:
                _,y0,x0=min(candidates)
                return x0,y0,width,height
        return None

    def _building_cells(
        self, parcel: LandUseParcel, *, large: bool, function: str, slot: str,
    ) -> tuple[set[tuple[int,int]],str] | None:
        rect=self._building_rect(parcel,large=large)
        if rect is None:return None
        x0,y0,width,height=rect
        footprint={(x,y) for y in range(y0,y0+height) for x in range(x0,x0+width)}
        if function not in {"residence","inn","barracks","outskirt_camp"}:
            if self.version >= 13 and large and len(parcel.cells) >= 81 and width >= 7:
                return footprint,"workshop_block"
            # Leave a one-cell authored yard around large profession buildings.
            # The lot, not the wall rectangle, owns signs, materials and gates.
            if width>=7:
                x0+=1;width-=2
                footprint={(x,y) for y in range(y0,y0+height) for x in range(x0,x0+width)}
            return footprint,"workshop_block"
        variant=int(hash_u64(self.seed,"settlement-building-form",parcel.uid,slot)%4)
        if variant==1:
            # Chamfered cottages break the repeated square silhouette while
            # retaining a robust tile-enclosed interior on small lots.
            corners={(x0,y0),(x0+width-1,y0),(x0,y0+height-1),(x0+width-1,y0+height-1)}
            footprint-=corners
            return footprint,"chamfered_cottage"
        if variant==2 and width>=7:
            for y in range(y0,y0+2):
                for x in range(x0+width-2,x0+width):footprint.discard((x,y))
            return footprint,"l_house"
        if variant==3:
            return footprint,"longhouse"
        return footprint,"cottage"

    def _fixture_piece(self, function: str, room_side: str):
        registry=getattr(self.world,"registry",None)
        if function in {"logging_camp", "mine_site"}:
            primary = "core:carpenter_bench_piece" if function == "logging_camp" else "core:ore_bin_piece"
            return registry.settlement_pieces.get(primary if room_side == "primary" else "core:house_chest_piece")
        if self.version>=16 and room_side=="primary":
            from .frontier_sites import SITES
            if function in SITES and function!="meeting_hall":
                kind="bunk" if function in ("command_post","guardhouse","raider_tent") else "single"
                return registry.settlement_pieces.get("core:"+kind+"_bed_piece")
        if function=="residence":
            if room_side=="primary":
                return self._piece_choice(registry,"furniture",tags=("bed",))
            return self._piece_choice(registry,"furniture",contains="house_hearth")
        if function in {"inn","outskirt_camp"}:
            return self._piece_choice(registry,"furniture",tags=("bed",)) if room_side=="primary" else self._piece_choice(registry,"furniture",contains="large_table")
        if function=="barracks":
            return self._piece_choice(registry,"furniture",tags=("bed",)) if room_side=="primary" else self._piece_choice(registry,"civic",contains="guard_post")
        if function=="smithy":
            return self._piece_choice(registry,"workshop",contains="forge") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="house_chest")
        if function in {"workshop","shipyard"}:
            return self._piece_choice(registry,"workshop",contains="carpenter_bench") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="house_chest")
        if function=="mill":
            return self._piece_choice(registry,"workshop",contains="millstone") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="house_chest")
        if function=="fishery":
            return self._piece_choice(registry,"workshop",contains="fish_cleaning_table") if room_side=="primary" else self._piece_choice(registry,"workshop",contains="fish_smoker")
        if function=="bakery":
            return self._piece_choice(registry,"workshop",contains="bakery_oven") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="large_table")
        if function=="butcher":
            return self._piece_choice(registry,"workshop",contains="butcher_table") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="house_chest")
        if function=="weavery":
            return self._piece_choice(registry,"workshop",contains="loom_piece") if room_side=="primary" else self._piece_choice(registry,"workshop",contains="spinning_wheel")
        if function=="tannery":
            return self._piece_choice(registry,"workshop",contains="tanning_rack") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="house_chest")
        if function=="pottery":
            return self._piece_choice(registry,"workshop",contains="pottery_wheel") if room_side=="primary" else self._piece_choice(registry,"workshop",contains="kiln")
        if function=="brewery":
            return self._piece_choice(registry,"workshop",contains="brewery_vat") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="house_chest")
        if function=="mason_yard":
            return self._piece_choice(registry,"workshop",contains="masonry_bench") if room_side=="primary" else self._piece_choice(registry,"mine",contains="stone_cutting_yard")
        if function=="barn":
            return self._piece_choice(registry,"agriculture",contains="barn_stall") if room_side=="primary" else self._piece_choice(registry,"agriculture",contains="hay_rack")
        if function=="market":
            return self._piece_choice(registry,"civic",contains="market_stall") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="large_table")
        if function=="clinic":
            return self._piece_choice(registry,"workshop",contains="herbalist_table") if room_side=="primary" else self._piece_choice(registry,"workshop",contains="apothecary_shelf")
        if function=="watchhouse":
            return self._piece_choice(registry,"civic",contains="guard_post") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="bench")
        if function=="shrine":
            return self._piece_choice(registry,"decoration",contains="wayside_shrine") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="bench")
        if function in {"archive","school"}:
            return self._piece_choice(registry,"workshop",contains="scribe_desk") if room_side=="primary" else self._piece_choice(registry,"furniture",contains="wall_shelf")
        return self._piece_choice(registry,"furniture",contains="small_table")

    @staticmethod
    def _yard_profile(function: str) -> tuple[tuple[str, ...], bool]:
        """Authored exterior identity for the current profession buildings."""
        profiles = {
            "logging_camp": (
                ("core:profession_sign_piece", "core:logging_tool_rack_piece",
                 "core:dev43_timber_stack_piece", "core:chopping_block_piece"), False,
            ),
            "shipyard": (
                ("core:profession_sign_piece", "core:dev43_timber_stack_piece",
                 "core:logging_tool_rack_piece", "core:water_barrel_piece"), False,
            ),
            "mine_site": (
                ("core:profession_sign_piece", "core:mine_hoist_piece",
                 "core:dev43_iron_ore_pile_piece", "core:mine_lamp_post_piece"), False,
            ),
            "smithy": (
                ("core:profession_sign_piece","core:ore_pile_piece","core:coal_bin_piece","core:stone_well_piece"),
                True,
            ),
            "workshop": (
                ("core:profession_sign_piece","core:woodpile_piece","core:chopping_block_piece"),
                True,
            ),
            "mill": (
                ("core:profession_sign_piece","core:grain_sacks_piece","core:stone_well_piece"),
                True,
            ),
            "barn": (
                ("core:profession_sign_piece","core:haystack_piece","core:grain_sacks_piece","core:stone_well_piece"),
                True,
            ),
            "fishery": (
                ("core:profession_sign_piece","core:water_barrel_piece","core:smoke_rack_piece"),
                True,
            ),
            "residence": (
                ("core:water_barrel_piece",),
                False,
            ),
        }
        return profiles.get(str(function), ((), False))

    @staticmethod
    def _clutter_profile(function: str) -> tuple[str, ...]:
        """Passable tile decorations that visually explain household/workshop use."""
        profiles={
            "residence":("core:domestic_crockery_piece","core:laundry_basket_piece","core:pantry_crate_piece","core:hearth_wood_piece"),
            "smithy":("core:smith_tool_rack_piece","core:metal_scrap_piece"),
            "workshop":("core:carpenter_offcuts_piece","core:wood_shavings_piece"),
            "mill":("core:flour_sacks_piece","core:grain_baskets_piece"),
            "bakery":("core:flour_sacks_piece","core:bread_rack_piece"),
            "butcher":("core:butcher_hooks_piece","core:cutting_board_piece"),
            "weavery":("core:yarn_basket_piece","core:cloth_roll_piece"),
            "tannery":("core:hide_stack_piece","core:bark_tub_piece"),
            "pottery":("core:clay_jars_piece","core:potter_shelf_piece"),
            "brewery":("core:keg_stack_piece","core:brew_bucket_piece"),
            "clinic":("core:herb_bundle_piece","core:bottle_shelf_piece"),
            "mason_yard":("core:stone_chips_piece","core:mason_tools_piece"),
            "fishery":("core:net_rack_piece","core:fish_basket_piece"),
            "barn":("core:grain_baskets_piece","core:hearth_wood_piece"),
        }
        return profiles.get(str(function),())

    @staticmethod
    def _yard_ring(
        x0: int, y0: int, width: int, height: int,
        parcel_cells: set[tuple[int,int]],
    ) -> list[tuple[int,int]]:
        """One-cell exterior apron inside the authored parcel."""
        left=x0-1;right=x0+width;top=y0-1;bottom=y0+height
        rows=[]
        for x in range(left,right+1):
            rows.append((x,top));rows.append((x,bottom))
        for y in range(top+1,bottom):
            rows.append((left,y));rows.append((right,y))
        return sorted({p for p in rows if p in parcel_cells},key=lambda p:(p[1],p[0]))

    def _construction_layout(self, walls, doors, interior, exterior, landings, entrance_inside, split):
        """Resolve physical geometry before material selection and stable piece IDs."""
        network = walls | doors
        footprint = network | interior
        wall_rows = []
        for x, y in sorted(walls, key=lambda p: (p[1], p[0])):
            vertical = ((x, y-1) in network) + ((x, y+1) in network)
            horizontal = ((x-1, y) in network) + ((x+1, y) in network)
            if vertical + horizontal >= 3:
                shape = "reinforced"
            elif vertical and horizontal:
                shape = "corner"
            else:
                shape = "straight"
            wall_rows.append(((x, y), shape))

        # Keep a circulation corridor beside each landing and interior door.
        ordered = sorted(interior, key=lambda p: (p[1], p[0]))
        anchors = landings | (doors - exterior) if self.version >= 15 else {entrance_inside}
        clearance = {p for p in ordered if any(abs(p[0]-x) + abs(p[1]-y) <= 1 for x, y in anchors)}
        if self.version >= 15:
            clearance.update(interior & network)
        safe = [p for p in ordered if p not in clearance]
        if not safe:
            safe = [p for p in ordered if p not in network and p not in landings] if self.version >= 15 else ordered

        def distance(p):
            return abs(p[0] - entrance_inside[0]) + abs(p[1] - entrance_inside[1])

        slots = []
        if safe:
            left = [p for p in safe if p[0] < split] if split is not None else []
            slots.append(("primary", max(left or safe, key=lambda p: (distance(p), -p[1], -p[0]))))
            if split is not None:
                right = [p for p in safe if p[0] > split]
                slots.append(("secondary", max(right or safe, key=lambda p: (distance(p), p[1], p[0]))))
        # Generated fixtures can only occupy interior floor cells.
        rooms = _room_geometry(footprint, network, interior, ())
        return _ConstructionLayout(wall_rows, sorted(footprint, key=lambda p: (p[1], p[0])),
                                   ordered, clearance, slots, rooms)

    def _plan_building(
        self,
        parcel: LandUseParcel,
        roads: list[RoadSegmentPlan],
        *,
        slot: str,
        function: str,
        archetype: str,
        large: bool,
    ) -> tuple[StructurePlanState,list[RoomPlanState],list[StructurePiecePlan]] | None:
        registry=getattr(self.world,"registry",None)
        if registry is None:
            return None
        shaped=self._building_cells(parcel,large=large,function=function,slot=slot)
        if shaped is None:
            return None
        footprint,building_form=shaped
        xs=[p[0] for p in footprint];ys=[p[1] for p in footprint]
        x0,y0=min(xs),min(ys);width=max(xs)-x0+1;height=max(ys)-y0+1
        shell={
            (x,y) for x,y in footprint
            if any((x+dx,y+dy) not in footprint for dx,dy in CARDINALS)
        }
        interior=set(footprint)-shell
        if not interior:return None
        road_cells=self._road_cell_set(roads)
        if not road_cells:
            return None
        try:
            if self.version >= 12:
                entrance,entrance_outside,entrance_inside,primary_path = self._facade_access(
                    shell,interior,road_cells,footprint,set(parcel.cells))
            else:
                entrance,entrance_outside,entrance_inside=self._select_entrance(
                    shell,interior,road_cells,footprint
                )
        except ValueError:
            # One unsuitable lot must not invalidate the entire settlement plan.
            # Route-bound gateway geometry can change frontage opportunities; a
            # parcel with no cardinal legal entrance is simply left undeveloped.
            return None
        walls=set(shell); walls.discard(entrance)
        doors={entrance}
        partition_cells=set()
        if large and building_form in {"workshop_block","longhouse","cottage"} and width>=7 and len(interior)>=9:
            px=x0+width//2
            partition_cells={(px,y) for y in range(y0+1,y0+height-1)}
            internal_door=(px,y0+height//2)
            partition_cells.discard(internal_door)
            doors.add(internal_door)
            walls|=partition_cells

        exterior = {entrance}
        landings = {entrance_inside}
        second_path, court = [], []
        if self.version >= 15:
            # The partition under a central south door would block the first
            # step inside. Keep a through aisle to the internal doorway.
            partition_cells.discard(entrance_inside)
            walls.discard(entrance_inside)
        if self.version >= 26 and self._yard_profile(function)[1]:
            from worldseed.systems.settlement_frontages import work_court
            court, second_path = work_court(self, footprint, set(parcel.cells), primary_path, road_cells)
        elif 15 <= self.version < 26:
            from worldseed.systems.settlement_frontages import additional_entrance
            extra = additional_entrance(self, function, set(parcel.cells), footprint, shell,
                interior - partition_cells - doors, entrance, primary_path, road_cells,
                self._yard_profile(function)[1])
            if extra:
                door, landing, second_path, court = extra
                exterior.add(door)
                landings.add(landing)
                doors.add(door)
                walls.remove(door)

        structure_uid=stable_plan_uid("structure",parcel.uid,slot,sorted(shell|interior))
        wall_piece,floor_piece,roof_piece,door_piece=self._material_choices(archetype)
        approach_piece=self._piece_choice(registry,"road",contains="cobble") if archetype=="mining" else self._piece_choice(registry,"road",contains="footpath")
        approach_piece=approach_piece or self._piece_choice(registry,"road")
        if not all((wall_piece,floor_piece,roof_piece,door_piece,approach_piece)):
            return None
        placements=[]
        def place(piece,cell,role):
            uid=stable_plan_uid("piece",structure_uid,f"{piece.id}:{role}:{cell[0]}:{cell[1]}",[cell])
            placements.append(StructurePiecePlan(uid,structure_uid,piece.id,cell[0],cell[1],piece.layer,role))
            return uid
        split = x0 + width//2 if large and partition_cells else None
        layout = self._construction_layout(walls, doors, interior, exterior, landings, entrance_inside, split)
        for cell, shape in layout.walls:
            selected_wall=self._wall_piece_for(archetype,shape) or wall_piece
            place(selected_wall,cell,"partition" if cell in partition_cells else "wall")
        for cell in sorted(doors,key=lambda p:(self.version>=15 and p!=entrance,p[1],p[0])):
            place(door_piece,cell,"entrance" if cell in exterior else "interior_door")
            # Exterior thresholds need a floor under the shell opening. Interior
            # doors already receive their floor from the interior-cell pass.
            if cell in exterior:
                place(floor_piece,cell,"threshold")
        frontage=self._frontage_path(
            entrance_outside,road_cells,set(parcel.cells),shell|interior,
        )
        if not any(cell in road_cells for cell in frontage):
            blocked = shell | interior
            if self.version >= 11:
                blocked = self._access_obstacles(blocked, set(parcel.cells))
            frontage=self._service_path(entrance_outside,road_cells,blocked)
        if self.version >= 11 and not any(cell in road_cells for cell in frontage):
            return None
        # Promote every building approach into the authoritative settlement road
        # graph. NPC/player routing, atlas presentation and the local renderer now
        # agree that the door is connected to a real service path rather than a
        # decorative strip owned only by the structure.
        if len(frontage)>=2:
            service_uid=stable_plan_uid("road",parcel.settlement_plan_id,f"service:{structure_uid}",frontage)
            if not any(row.uid==service_uid for row in roads):
                roads.append(RoadSegmentPlan(
                    uid=service_uid,settlement_plan_id=parcel.settlement_plan_id,
                    road_class="service_path",polyline=list(frontage),width=1,
                    surface="packed_earth",
                ))
            road_cells.update(frontage)
            parcel.access_road_id=service_uid

        if len(second_path) >= 2:
            uid = stable_plan_uid("road",parcel.settlement_plan_id,"service-exit:"+structure_uid,second_path)
            roads.append(RoadSegmentPlan(uid,settlement_plan_id=parcel.settlement_plan_id,
                road_class="service_path",polyline=second_path,width=1,surface="packed_earth"))
            road_cells.update(second_path)
        for i, cell in enumerate(court):
            pid = "core:split_rail_fence_piece" if i else "core:yard_gate_piece"
            place(registry.settlement_pieces[pid], cell, "yard_fence" if i else "yard_gate")

        yard_ids,use_fence=self._yard_profile(function)
        if self.version >= 25 and function == "residence":
            # Household water comes from the street well or a work yard.
            yard_ids = ()
        if 10 <= self.version < 20 and function == "barn" and parcel.purpose == "farm_service":
            yard_ids=yard_ids+("core:farm_shed_piece",)
        yard_ring=self._yard_ring(x0,y0,width,height,set(parcel.cells))
        yard_blocked=(shell|interior|set(frontage)|road_cells|set(court))
        yard_open=[p for p in yard_ring if p not in yard_blocked and self._legal(*p)]
        if yard_open:
            # Trade sign nearest the door; bulky work materials farther away.
            available=list(yard_open)
            sign_id="core:profession_sign_piece" if "core:profession_sign_piece" in yard_ids else ""
            if sign_id and sign_id in registry.settlement_pieces:
                sign_cell=min(available,key=lambda p:(abs(p[0]-entrance_outside[0])+abs(p[1]-entrance_outside[1]),p[1],p[0]))
                place(registry.settlement_pieces[sign_id],sign_cell,"yard_fixture")
                available.remove(sign_cell)

            for piece_id in [pid for pid in yard_ids if pid!=sign_id]:
                piece=registry.settlement_pieces.get(piece_id)
                if piece is None or not available:
                    continue
                cell=max(
                    available,
                    key=lambda p:(
                        min(abs(p[0]-q[0])+abs(p[1]-q[1]) for q in frontage),
                        abs(p[0]-entrance_outside[0])+abs(p[1]-entrance_outside[1]),
                        -p[1],-p[0],
                    ),
                )
                place(piece,cell,"yard_fixture")
                available.remove(cell)

            if use_fence and self.version < 13:
                fence=registry.settlement_pieces.get("core:split_rail_fence_piece")
                gate=registry.settlement_pieces.get("core:yard_gate_piece")
                # The gate sits on the apron closest to the service path. Yard
                # fixtures get first choice of useful corners, so select the gate
                # only from still-free apron cells instead of silently dropping it
                # when a sign or work pile happened to take the closest cell.
                used_yard=set(yard_open)-set(available)
                gate_cell=None
                fence_cells=[
                    p for p in yard_ring
                    if p not in road_cells and p not in shell and p not in used_yard and self._legal(*p)
                ]
                if fence_cells:
                    gate_cell=min(
                        fence_cells,
                        key=lambda p:(
                            min(abs(p[0]-q[0])+abs(p[1]-q[1]) for q in frontage),
                            abs(p[0]-entrance_outside[0])+abs(p[1]-entrance_outside[1]),
                            p[1],p[0],
                        ),
                    )
                    if gate is not None:
                        place(gate,gate_cell,"yard_gate")
                    if fence is not None:
                        candidates=[p for p in fence_cells if p!=gate_cell]
                        for index,cell in enumerate(candidates):
                            if index%2==0:
                                place(fence,cell,"yard_fence")

        if function == "logging_camp":
            free = set(parcel.cells) - yard_blocked - {(p.x, p.y) for p in placements}
            # Leave open rows for a worker to approach each planted tree.
            trees = sorted((x, y) for x, y in free if (x+y) % 2 == 0)
            for index, cell in enumerate(trees[:10]):
                pid = "core:logging_managed_tree_piece" if index % 3 == 0 else "core:logging_sapling_piece"
                place(registry.settlement_pieces[pid], cell, "managed_tree_plot")

        # Floors and roofs visually fill the entire footprint, including the
        # wall shell. Collision still comes from the wall/door pieces, but the
        # ground no longer shows a one-tile moat around walls and exterior roofs
        # now read as continuous eaves instead of stopping inside the shell.
        for cell in layout.footprint:
            if cell not in exterior:
                place(floor_piece,cell,"floor")
            place(roof_piece,cell,"roof")
        # Entrance already received a threshold floor above.
        
        fixture_tags={}
        interior_sorted=layout.interior
        door_clearance=layout.clearance
        if interior_sorted:
            if not layout.fixtures:
                return None
            used_fixture_cells=set()
            for side,cell in layout.fixtures:
                if cell in used_fixture_cells:continue
                used_fixture_cells.add(cell)
                fixture=self._fixture_piece(function,side)
                if fixture is None:
                    continue
                place(fixture,cell,"fixture")
                fixture_tags.setdefault(cell,set()).update(fixture.room_tags or fixture.tags)

        # Decorative clutter is persistent plan content, but remains passable so
        # homes/workshops read as occupied without turning their interiors into
        # pathfinding mazes. Keep the doorway, partition door and work fixtures clear.
        occupied_decor={(p.x,p.y) for p in placements if p.role in {"fixture","entrance","interior_door","partition"}}
        decor_cells=[
            cell for cell in interior_sorted
            if cell not in occupied_decor
            and (self.version < 15 or cell not in door_clearance)
            and abs(cell[0]-entrance_inside[0])+abs(cell[1]-entrance_inside[1])>1
        ]
        clutter_ids=list(self._clutter_profile(function))
        for index,piece_id in enumerate(clutter_ids):
            piece=registry.settlement_pieces.get(piece_id)
            if piece is None or not decor_cells:
                continue
            # Stable hash spreads repeated home clutter without consuming RNG state.
            pick_index=hash_u64(self.seed,"settlement-tile-clutter",structure_uid,piece_id,index)%len(decor_cells)
            cell=decor_cells.pop(int(pick_index))
            place(piece,cell,"tile_decor")

        analysis=_describe_building(structure_uid, walls|doors|interior, doors, interior,
                                    fixture_tags, layout.rooms)
        if not analysis.enclosed or analysis.roof_percent<60:
            return None
        rooms=[RoomPlanState(**asdict(room)) for room in analysis.rooms]
        fixture_placements=[p for p in placements if p.role=="fixture"]
        for room in rooms:
            room.fixture_ids=[p.uid for p in fixture_placements if (p.x,p.y) in set(room.cells)]
        structure=StructurePlanState(
            uid=structure_uid,settlement_plan_id=parcel.settlement_plan_id,
            content_id=f"core:generated_{function}",function=function,
            footprint=layout.footprint,
            entrance=entrance,building_type=analysis.building_type,enclosed=analysis.enclosed,
            interior_area=analysis.interior_area,room_ids=[r.uid for r in rooms],
            piece_ids=[p.uid for p in placements],roof_percent=analysis.roof_percent,
            building_form=building_form,
            workplace_role=({
                "logging_camp":"lumberjack","mine_site":"miner",
                "smithy":"smith","workshop":"carpenter","shipyard":"carpenter","mill":"miller","fishery":"fisher",
                "bakery":"baker","butcher":"butcher","weavery":"weaver","tannery":"tanner",
                "pottery":"potter","brewery":"brewer","mason_yard":"mason",
                "barn":"farmer","market":"merchant","inn":"cook","clinic":"healer","watchhouse":"guard","barracks":"guard",
                "shrine":"priest","archive":"scholar","school":"scholar",
            }.get(function,"")),
        )
        if 13 <= self.version < 15 and use_fence:
            # The v12 repair geometry is now part of the generated base.
            from worldseed.systems.settlement_yards import _court
            fixtures = {(p.x,p.y) for p in placements if p.role == "yard_fixture"}
            yard = _court(structure,set(parcel.cells),fixtures | road_cells | footprint,
                          fixtures,self._legal)
            for i,cell in enumerate(yard):
                role = "yard_fence" if i else "yard_gate"
                pid = "core:split_rail_fence_piece" if i else "core:yard_gate_piece"
                structure.piece_ids.append(place(registry.settlement_pieces[pid],cell,role))
        return structure,rooms,placements

    def _large_farm_layout(self, common, preferred, bounds, rank, occupied, crop_count):
        """Search a bounded set of dry compounds, not infinite free terrain.

        Forest/brush may be cleared by the plan's ground projection. Open water,
        cliffs and flood danger remain physical placement constraints.
        """
        distance = max(26, self._RADIUS[rank]//2)
        directions = sorted(CARDINALS, key=lambda d: (
            -(d[0]*(preferred[0]-common[0])+d[1]*(preferred[1]-common[1])), d,
        ))
        preferred_distance = {"city": 70, "town": 49, "village": 37}.get(rank, distance)
        distances = (preferred_distance, distance) if self.version >= 14 and preferred_distance > distance else (distance,)
        ranks = (rank,)
        if self.version >= 18:
            # A short, dry terrace can support a smaller enclosed field even
            # when the full estate would reach a river or a steep hillside.
            ranks = tuple(dict.fromkeys((rank, "homestead")))
        for size, distance, away in ((s, d, a) for s in ranks for d in distances for a in directions):
            side = (-away[1], away[0])
            for offset in (0, 22, -22):
                gate = (common[0]+away[0]*distance+side[0]*offset,
                        common[1]+away[1]*distance+side[1]*offset)
                layout = farm_compound(gate, away, size, crop_count, connected=self.version >= 15)
                reserved = layout.reserved | set(layout.lane)
                if reserved & occupied or any(
                    not (bounds[0] <= x <= bounds[2] and bounds[1] <= y <= bounds[3])
                    for x, y in reserved
                ):
                    continue
                if not all(self._legal(x, y) for x, y in sorted(reserved)):
                    continue
                values = [self._env(*cell) for cell in layout.extent]
                if sum(row.soil_fertility for row in values)//len(values) >= 22:
                    return layout
        return None

    def _plan_farm_compound(self, plan, parcels, layout):
        registry = getattr(self.world, "registry", None)
        if registry is None:
            return None
        cells = set(layout.extent)
        boundary = {p for p in cells if any((p[0]+dx, p[1]+dy) not in cells for dx, dy in CARDINALS)}
        uid = stable_plan_uid("structure", plan.uid, "farm-compound", sorted(cells))
        pieces = []
        lane = set(layout.lane)
        for cell in sorted(cells, key=lambda p: (p[1], p[0])):
            if cell in boundary:
                role = "field_gate" if cell == layout.gate else "field_fence"
                piece_id = "core:dev43_field_gate_piece" if cell == layout.gate else "core:dev43_field_fence_piece"
            elif cell not in lane:
                role, piece_id = "field_ground", "core:dev43_plowed_soil_piece"
            else:
                continue
            piece = registry.settlement_pieces[piece_id]
            pieces.append(StructurePiecePlan(
                stable_plan_uid("piece", uid, f"{role}:{cell[0]}:{cell[1]}", [cell]),
                uid, piece_id, cell[0], cell[1], piece.layer, role,
            ))
        for parcel in parcels:
            if parcel.purpose == "field":
                parcel.structure_ids.append(uid)
        return StructurePlanState(
            uid=uid, settlement_plan_id=plan.uid, content_id="core:generated_farm_field",
            function="farm_field", footprint=sorted(cells, key=lambda p: (p[1], p[0])),
            entrance=layout.gate, building_type="outdoor_worksite", enclosed=False,
            interior_area=len(cells-boundary-lane), piece_ids=[p.uid for p in pieces],
            roof_percent=0, workplace_role="farmer", building_form="farm_compound",
        ), pieces

    @staticmethod
    def _worksite_geometry(cells, road_cells):
        boundary={
            p for p in cells
            if any((p[0]+dx,p[1]+dy) not in cells for dx,dy in CARDINALS)
        }
        center=min(cells,key=lambda p:(sum(abs(p[0]-q[0])+abs(p[1]-q[1]) for q in cells),p[1],p[0]))
        gate=min(boundary,key=lambda p:(min((abs(p[0]-r[0])+abs(p[1]-r[1]) for r in road_cells),default=0),p[1],p[0]))
        far=max(cells,key=lambda p:(min((abs(p[0]-r[0])+abs(p[1]-r[1]) for r in road_cells),default=0),-p[1],-p[0]))
        return boundary,center,gate,far

    def _plan_open_worksite(
        self, parcel: LandUseParcel, roads: list[RoadSegmentPlan], *, slot: str,
    ) -> tuple[StructurePlanState,list[StructurePiecePlan]] | None:
        """Materialize a persistent outdoor profession site from one parcel."""
        registry=getattr(self.world,"registry",None)
        if registry is None or not parcel.cells:return None
        cells=set(parcel.cells);road_cells=self._road_cell_set(roads)
        boundary,center,gate,far=self._worksite_geometry(cells,road_cells)
        if self.version >= 12:
            # Corner gates meet two fence arms and have no cardinal step into
            # the pen. Require an unobstructed inside/outside pair instead.
            options=[]
            for x,y in sorted(boundary,key=lambda p:(p[1],p[0])):
                for dx,dy in CARDINALS:
                    outside=(x+dx,y+dy);inside=(x-dx,y-dy)
                    if outside in cells or inside not in cells-boundary or outside in self._access_reserved-cells or not self._legal(*outside):
                        continue
                    blocked=(cells-{(x,y)})|(self._access_reserved-cells)
                    path=self._service_path((x,y),road_cells,blocked,limit=48)
                    if any(cell in road_cells for cell in path):
                        options.append((len(path),abs(x-center[0])+abs(y-center[1]),y,x,(x,y)))
            if not options:return None
            gate=min(options,key=lambda row:row[:4])[-1]
        purpose=str(parcel.purpose)
        function={"field":"farm_field","animal_pen":"animal_pen","mine_approach":"mine_site","logging_yard":"logging_camp"}.get(purpose,purpose)
        role={"farm_field":"farmer","animal_pen":"herder","mine_site":"miner","logging_camp":"lumberjack"}.get(function,"")
        structure_uid=stable_plan_uid("structure",parcel.uid,slot,sorted(cells))
        placements=[]
        def place(piece_id,cell,piece_role):
            piece=registry.settlement_pieces.get(piece_id)
            if piece is None:return
            uid=stable_plan_uid("piece",structure_uid,f"{piece.id}:{piece_role}:{cell[0]}:{cell[1]}",[cell])
            placements.append(StructurePiecePlan(uid,structure_uid,piece.id,cell[0],cell[1],piece.layer,piece_role))
        if function=="farm_field":
            for cell in sorted(cells,key=lambda p:(p[1],p[0])):place("core:dev43_plowed_soil_piece",cell,"field_ground")
            for index,cell in enumerate(sorted(boundary,key=lambda p:(p[1],p[0]))):
                place("core:dev43_field_gate_piece" if cell==gate else "core:dev43_field_fence_piece",cell,"field_gate" if cell==gate else "field_fence")
            place("core:farm_shed_piece",far,"worksite_fixture")
        elif function=="animal_pen":
            for cell in sorted(boundary,key=lambda p:(p[1],p[0])):
                place("core:animal_pen_gate_piece" if cell==gate else "core:animal_pen_fence_piece",cell,"pen_gate" if cell==gate else "pen_fence")
            if self.version >= 14 and abs(center[0]-gate[0])+abs(center[1]-gate[1]) <= 1:
                # On clipped pens the geometric center can be the only step
                # inside the gate. Preserve that approach for animals and staff.
                clear = (cells-boundary) - {(gate[0]+dx, gate[1]+dy) for dx,dy in CARDINALS}
                if not clear:
                    return None
                center = min(clear, key=lambda p: (abs(center[0]-p[0])+abs(center[1]-p[1]), p))
            place("core:dev43_livestock_trough_piece",center,"worksite_fixture")
            hay=max(cells-{center,gate},key=lambda p:(abs(p[0]-center[0])+abs(p[1]-center[1]),-p[1],-p[0]))
            place("core:dev43_hay_rack_piece",hay,"worksite_fixture")
        elif function=="mine_site":
            for cell in sorted(cells,key=lambda p:(p[1],p[0])):place("core:quarry_ground_piece",cell,"quarry_ground")
            caves=getattr(self.world.generator,"caves",None)
            connector=next((p for p in sorted(cells,key=lambda p:(p[1],p[0])) if caves is not None and caves.entrance(p[0],p[1]) is not None),far)
            place("core:mine_entrance_piece",connector,"mine_connector_marker")
            clear = {gate} | road_cells if self.version >= 11 else set()
            near=sorted(cells-{connector}-clear,key=lambda p:(abs(p[0]-connector[0])+abs(p[1]-connector[1]),p[1],p[0]))
            if near:place("core:dev43_iron_ore_pile_piece",near[-1],"worksite_fixture")
            if len(near)>1:place("core:mine_shed_piece",near[len(near)//2],"worksite_fixture")
        elif function=="logging_camp":
            place("core:logging_hut_piece",far,"worksite_fixture")
            clear = {gate} | road_cells if self.version >= 11 else set()
            remaining=sorted(cells-{far}-clear,key=lambda p:(abs(p[0]-far[0])+abs(p[1]-far[1]),p[1],p[0]))
            if remaining:place("core:logging_tool_rack_piece",remaining[0],"worksite_fixture")
            if len(remaining)>1:place("core:dev43_timber_stack_piece",remaining[-1],"worksite_fixture")
            fixture_cells={far}
            if remaining:fixture_cells.add(remaining[0])
            if len(remaining)>1:fixture_cells.add(remaining[-1])
            planting=[p for p in sorted(cells-boundary-fixture_cells,key=lambda p:(p[1],p[0])) if (p[0]+p[1])%2==0]
            for index,cell in enumerate(planting[:10]):
                piece_id="core:logging_managed_tree_piece" if index%3==0 else "core:logging_sapling_piece"
                place(piece_id,cell,"managed_tree_plot")
        else:return None

        # Outdoor workplaces participate in the same authoritative access graph
        # as enclosed buildings.  Keep the interior blocked so the connector
        # leaves through the selected gate instead of cutting across a field or
        # animal pen.
        blocked = cells - {gate}
        if self.version >= 11:
            blocked |= self._access_reserved - set(parcel.cells)
        frontage=self._service_path(gate,road_cells,blocked,limit=48)
        if self.version >= 11 and not any(cell in road_cells for cell in frontage):
            return None
        if len(frontage)>=2:
            service_uid=stable_plan_uid("road",parcel.settlement_plan_id,f"service:{structure_uid}",frontage)
            if not any(row.uid==service_uid for row in roads):
                roads.append(RoadSegmentPlan(
                    uid=service_uid,settlement_plan_id=parcel.settlement_plan_id,
                    road_class="service_path",polyline=list(frontage),width=1,
                    surface="packed_earth",
                ))
            parcel.access_road_id=service_uid
        structure=StructurePlanState(
            uid=structure_uid,settlement_plan_id=parcel.settlement_plan_id,
            content_id=f"core:generated_{function}",function=function,
            footprint=sorted(cells,key=lambda p:(p[1],p[0])),entrance=gate,
            building_type="outdoor_worksite",enclosed=False,interior_area=len(cells),
            piece_ids=[p.uid for p in placements],roof_percent=0,
            workplace_role=role,building_form="open_worksite",
        )
        return structure,placements

    def _generate_buildings(
        self,
        plan: SettlementPlanState,
        roads: list[RoadSegmentPlan],
        parcels: list[LandUseParcel],
        farm_layout: FarmCompound | None = None,
        districts=None,
    ) -> tuple[list[StructurePlanState],list[RoomPlanState],list[StructurePiecePlan]]:
        structures=[]; rooms=[]; pieces=[]

        def materials(parcel):
            if not districts or plan.archetype == "mining":
                return plan.archetype
            if parcel.purpose == "outskirt_camp":
                return "frontier"
            # Stone is costly. Civic buildings and fire-prone trades get it
            # first, followed by the households that can afford masonry.
            score = districts.wealth
            if parcel.kind == "civic" or parcel.purpose in {"smithy", "pottery", "bakery"}:
                score += 20
            if plan.culture_style == "stone_lane" or "mining" in plan.resource_specializations:
                score += 10
            threshold = 45 + hash_u64(self.seed, "settlement-masonry", parcel.uid) % 55
            return "mining" if score >= threshold else ("forest" if score >= 45 else "agrarian")

        if farm_layout is not None:
            result = self._plan_farm_compound(plan, parcels, farm_layout)
            if result:
                structure, new_pieces = result
                structures.append(structure); pieces.extend(new_pieces)
        for index,parcel in enumerate(p for p in parcels if p.purpose in {"field","animal_pen","mine_approach","logging_yard"}):
            if farm_layout is not None and parcel.purpose == "field":
                continue
            if self.version >= 20 and parcel.purpose in {"logging_yard", "mine_approach"}:
                # A single structure owns the enclosed workplace and exterior
                # equipment. Never count a parallel open site as extra labor.
                function = "logging_camp" if parcel.purpose == "logging_yard" else "mine_site"
                for large in (True, False):
                    built = self._plan_building(parcel, roads, slot=f"worksite:{function}",
                                                function=function, archetype=materials(parcel), large=large)
                    if built:
                        structure, new_rooms, new_pieces = built
                        structures.append(structure)
                        rooms.extend(new_rooms)
                        pieces.extend(new_pieces)
                        parcel.structure_ids.append(structure.uid)
                        break
                continue
            result=self._plan_open_worksite(parcel,roads,slot=f"worksite:{index}:{parcel.purpose}")
            if result:
                structure,new_pieces=result
                structures.append(structure);pieces.extend(new_pieces);parcel.structure_ids.append(structure.uid)
        lodging_priority={"outskirt_camp":0,"barracks":1,"inn":2,"home_lot":3}
        residential=sorted((p for p in parcels if p.kind=="residential"),key=lambda p:(lodging_priority.get(p.purpose,3),p.uid))
        needs_inn = self.version >= 22 and plan.rank != "homestead"
        if needs_inn:
            # Try purpose-built inns first. A constrained site can use its
            # first legal residential frontage if all those footprints fail.
            residential.sort(key=lambda p: p.purpose != "inn")
        for index,parcel in enumerate(residential):
            large=plan.rank in {"town","city"} and index%3==0
            function=parcel.purpose if parcel.purpose in {"inn","barracks","outskirt_camp"} else "residence"
            if needs_inn:
                function = "inn"
            result=self._plan_building(parcel,roads,slot=f"home:{index}:{function}",function=function,archetype=materials(parcel),large=large)
            if result is None and function in {"inn","barracks","outskirt_camp"}:
                result=self._plan_building(parcel,roads,slot=f"home:{index}:{function}",function=function,archetype=materials(parcel),large=False)
            if result:
                if needs_inn:
                    parcel.purpose = "inn"
                    needs_inn = False
                structure,new_rooms,new_pieces=result
                structures.append(structure);rooms.extend(new_rooms);pieces.extend(new_pieces)
                parcel.structure_ids.append(structure.uid)

        industrial=[p for p in parcels if p.kind=="industrial" and p.purpose not in {"mine_approach","logging_yard","farm_service"}]
        workshop_functions={"smithy","bakery","butcher","weavery","tannery","pottery","brewery","mason_yard","mill","fishery"}
        if districts:
            workshop_functions.update(("workshop", "shipyard"))
        primary_function={"mining":"smithy","forest":"workshop","agrarian":"mill","fishing":"fishery","river_market":"workshop"}.get(plan.archetype,"workshop")
        for index,parcel in enumerate(industrial):
            function=parcel.purpose if parcel.purpose in workshop_functions else primary_function
            slot=f"industry:{index}:{function}"
            result=self._plan_building(parcel,roads,slot=slot,function=function,archetype=materials(parcel),large=True)
            if result is None and function in workshop_functions:
                # Road cells may clip an otherwise valid 7x7 craft lot enough that
                # no 7x5 rectangular shell fits. Preserve the real street-fronting
                # parcel and fall back to a compact 5x5 shop instead of silently
                # dropping the profession from the settlement.
                result=self._plan_building(parcel,roads,slot=slot,function=function,archetype=materials(parcel),large=False)
            if result:
                structure,new_rooms,new_pieces=result
                structures.append(structure);rooms.extend(new_rooms);pieces.extend(new_pieces)
                parcel.structure_ids.append(structure.uid)

        civic=[p for p in parcels if p.kind=="civic" and p.purpose not in {"","common"}]
        for index,parcel in enumerate(civic):
            function=parcel.purpose
            result=self._plan_building(parcel,roads,slot=f"civic:{index}:{function}",function=function,archetype=materials(parcel),large=plan.rank in {"town","city"})
            if result:
                structure,new_rooms,new_pieces=result
                structures.append(structure);rooms.extend(new_rooms);pieces.extend(new_pieces)
                parcel.structure_ids.append(structure.uid)

        farms=[p for p in parcels if p.purpose=="farm_service"] if self.version >= 10 else [p for p in parcels if p.kind=="farm" and p.purpose=="field"]
        if farms:
            result=self._plan_building(farms[0],roads,slot="farm:0",function="barn",archetype=plan.archetype,large=True)
            if result:
                structure,new_rooms,new_pieces=result
                structures.append(structure);rooms.extend(new_rooms);pieces.extend(new_pieces)
                farms[0].structure_ids.append(structure.uid)
        return structures,rooms,pieces

    def _clear_final_access(self, roads, parcels, structures, pieces):
        """Reserve the *final* road network before accepting outdoor clutter.

        A later neighbor's doorway may join an earlier workshop's apron. Move
        generated props inside their own parcel, never the street or a shell.
        This runs only during v11 base planning; saved/player props are untouched.
        """
        registry = getattr(self.world,"registry",None)
        if registry is None:
            return
        road_cells = self._road_cell_set(roads)
        closed = {p for row in structures if row.enclosed for p in row.footprint}
        by_structure = {row.uid: row for row in structures}
        parcel_cells = {uid: set(parcel.cells) for parcel in parcels for uid in parcel.structure_ids}
        occupied = {(p.x,p.y) for p in pieces if not registry.settlement_pieces[p.piece_id].passable}
        for piece in sorted(pieces,key=lambda p:p.uid):
            if (piece.x,piece.y) not in road_cells or registry.settlement_pieces[piece.piece_id].passable:
                continue
            if piece.role not in {"yard_fixture","yard_fence","worksite_fixture","managed_tree_plot"}:
                raise ValueError(f"Solid planned piece obstructs a road: {piece.uid}")
            free = parcel_cells.get(piece.structure_plan_id,set()) - road_cells - closed - occupied
            if not free:
                raise ValueError(f"No safe parcel location for access-side prop: {piece.uid}")
            cell = min(free,key=lambda p:(abs(p[0]-piece.x)+abs(p[1]-piece.y),p[1],p[0]))
            old_uid = piece.uid
            occupied.discard((piece.x,piece.y))
            piece.x,piece.y = cell
            piece.uid = stable_plan_uid("piece",piece.structure_plan_id,
                                       f"{piece.piece_id}:{piece.role}:{cell[0]}:{cell[1]}",[cell])
            occupied.add(cell)
            structure = by_structure[piece.structure_plan_id]
            structure.piece_ids = [piece.uid if uid == old_uid else uid for uid in structure.piece_ids]

    def _legacy_lots(self, plan, roads, road_cells, parcels, occupied, functional_reserve,
                     common_center, bounds, layout):
        """Pinned v1–12 frontage and civic layout."""
        rank = plan.rank
        # Residential lots are street-fronting by construction. Candidate lots
        # are projected to either side of the actual curved road polyline.
        residential_goal = self._RESIDENTIAL_TARGET[rank]
        candidates = []
        for road in roads:
            path = road.polyline
            for idx in range(3, max(3, len(path)-2), layout.frontage_spacing if layout is not None else 5):
                x, y = path[idx]
                prev = path[max(0, idx-1)]
                nxt = path[min(len(path)-1, idx+1)]
                dx = nxt[0] - prev[0]
                dy = nxt[1] - prev[1]
                if abs(dx) >= abs(dy):
                    normals = ((0, 5), (0, -5))
                else:
                    normals = ((5, 0), (-5, 0))
                for nx, ny in normals:
                    center = (x + nx, y + ny)
                    if layout is not None and not (bounds[0]+4 <= center[0] <= bounds[2]-4 and bounds[1]+4 <= center[1] <= bounds[3]-4):
                        continue
                    env = self._env(*center)
                    if env is None:
                        continue
                    candidates.append((env.slope*3 + env.flood_risk*4 + abs(center[0]-common_center[0])//2 + abs(center[1]-common_center[1])//2, center[1], center[0], road.uid))
        service_by_rank={
            "homestead":(),
            "hamlet":("market",),
            "village":("market","clinic","watchhouse","shrine"),
            "town":("market","clinic","watchhouse","shrine","archive"),
            "city":("market","clinic","watchhouse","shrine","archive","school"),
        }
        remaining_candidates=list(sorted(candidates))
        for service in service_by_rank[rank]:
            placed=None
            service_candidates=list(reversed(remaining_candidates)) if service=="outskirt_camp" else list(remaining_candidates)
            for _,sy,sx,access_id in service_candidates:
                size=7 if rank in {"town","city"} else 5
                parcel=self._parcel(
                    plan.uid,f"civic:{service}","civic",service,(sx,sy),size,size,
                    forbidden=occupied | functional_reserve,road_cells=road_cells,access_road_id=access_id,
                )
                if parcel is None:continue
                parcels.append(parcel);occupied.update(parcel.cells);placed=(sx,sy,access_id)
                remaining_candidates=[row for row in remaining_candidates if (row[2],row[1])!=(sx,sy)]
                break

        # Purpose-built craft districts consume street-fronting lots before
        # ordinary housing. Ranks phase in specialist trades; clinics already
        # provide the healer/apothecary station and archetype-primary industry
        # supplies smithy/carpentry/milling/fishery as appropriate.
        workshops_by_rank={
            "homestead":(),
            "hamlet":("bakery",),
            "village":("bakery","butcher","weavery"),
            "town":("bakery","butcher","weavery","tannery","pottery","brewery","mason_yard","smithy"),
            "city":("bakery","butcher","weavery","tannery","pottery","brewery","mason_yard","mill","smithy"),
        }
        primary_for_archetype={
            "mining":"smithy","forest":"workshop","agrarian":"mill",
            "fishing":"fishery","river_market":"workshop",
        }.get(plan.archetype,"workshop")
        desired=list(workshops_by_rank[rank])
        if plan.archetype in {"fishing","river_market"} and "fishery" not in desired:
            desired.append("fishery")
        desired=[name for name in desired if name!=primary_for_archetype]
        for function in desired:
            for _,sy,sx,access_id in list(remaining_candidates):
                # A profession building needs an owned exterior apron for its
                # sign, materials, gate and yard fixtures. Roads can clip the
                # street-facing edge, so these lots are deliberately larger
                # than residential lots.
                size=7 if rank in {"town","city"} else 5
                parcel=self._parcel(
                    plan.uid,f"workshop:{function}","industrial",function,(sx,sy),size,size,
                    forbidden=occupied|functional_reserve,road_cells=road_cells,access_road_id=access_id,
                )
                if parcel is None:
                    continue
                parcels.append(parcel);occupied.update(parcel.cells)
                remaining_candidates=[row for row in remaining_candidates if (row[2],row[1])!=(sx,sy)]
                break

        # Larger towns keep one guaranteed street-fronting smithy lot even
        # when their terrain-selected primary industry parcel proves too
        # clipped for an enclosed forge footprint.
        if rank in {"town","city"} and not any(p.kind=="industrial" and p.purpose=="smithy" for p in parcels):
            for _,sy,sx,access_id in list(remaining_candidates):
                parcel=self._parcel(
                    plan.uid,"workshop:smithy-fallback","industrial","smithy",(sx,sy),7,7,
                    forbidden=occupied|functional_reserve,road_cells=road_cells,access_road_id=access_id,
                )
                if parcel is None:continue
                parcels.append(parcel);occupied.update(parcel.cells)
                remaining_candidates=[row for row in remaining_candidates if (row[2],row[1])!=(sx,sy)]
                break

        for _, y, x, access_id in remaining_candidates:
            parcel = self._parcel(
                plan.uid, f"residential:{len([p for p in parcels if p.kind=='residential'])}",
                "residential", "home_lot", (x, y),
                7 if rank in {"town","city"} else 5,
                7 if rank in {"town","city"} else 5,
                forbidden=occupied | functional_reserve, road_cells=road_cells, access_road_id=access_id,
            )
            if parcel is None:
                continue
            parcels.append(parcel)
            occupied.update(parcel.cells)
            if len([p for p in parcels if p.kind == "residential"]) >= residential_goal:
                break

        lodging_parcels=[p for p in parcels if p.kind=="residential"]
        def parcel_distance(parcel):
            return min((abs(x-common_center[0])+abs(y-common_center[1]) for x,y in parcel.cells),default=0)
        lodging_parcels.sort(key=lambda p:(parcel_distance(p),p.uid))
        assigned=set()
        if rank!="homestead" and lodging_parcels:
            lodging_parcels[0].purpose="inn";assigned.add(lodging_parcels[0].uid)
        if rank in {"village","town","city"}:
            barracks=next((p for p in lodging_parcels if p.uid not in assigned),None)
            if barracks is not None:barracks.purpose="barracks";assigned.add(barracks.uid)
        camp=next((p for p in reversed(lodging_parcels) if p.uid not in assigned),None)
        if camp is not None:camp.purpose="outskirt_camp"

    def _generate(self, region_plan, settlement_id: str, population: int, culture_id: str = "", faction_id: str = "", route_links=()) -> SettlementSkeleton:
        if not region_plan.settlement_present or region_plan.settlement_anchor is None:
            raise ValueError("Cannot generate settlement skeleton for a region without a settlement anchor")
        from .civic_leagues import founding_scale
        town = self.settlements.get(str(settlement_id))
        scale = 1
        if getattr(town, "founding_population", 0) and getattr(town, "charter_faction_id", ""):
            scale = founding_scale(town.is_capital, self.version)
        rank = settlement_rank_for_population(population // scale)
        bounds = self._bounds(region_plan, rank)
        common_center = self._common_center(region_plan.settlement_anchor, bounds)
        common_half = 1 if rank in {"homestead", "hamlet"} else 2 if rank in {"village", "town"} else 3
        common_cells = {p for p in self._square(common_center, common_half) if self._legal(*p)}
        if not common_cells:
            common_cells = {common_center}

        plan_uid = stable_plan_uid("settlement-plan", str(settlement_id), self.version, [region_plan.settlement_anchor])
        culture_styles=("timber_courtyard","stone_lane","wattle_common","market_green","fortified_lane","riverfront")
        culture_style=culture_styles[hash_u64(self.seed,"settlement-culture-style",culture_id or settlement_id)%len(culture_styles)]
        if self.version >= 25:
            from .settlement_regions import survey
            culture_style = survey(self.world, region_plan.settlement_anchor, region_plan.settlement_archetype) or culture_style
        morphology=str(getattr(region_plan,"settlement_morphology","") or "") or {
            "agrarian":"field_cluster","river_market":"river_spine","mining":"compact_workyard",
            "forest":"clearing_web","fishing":"waterfront","frontier":"crossroads",
        }.get(region_plan.settlement_archetype,"organic")
        plan = SettlementPlanState(
            uid=plan_uid, settlement_id=str(settlement_id), version=self.version,
            anchor_x=region_plan.settlement_anchor[0], anchor_y=region_plan.settlement_anchor[1],
            archetype=region_plan.settlement_archetype, rank=rank,
            common_cells=sorted(common_cells, key=lambda p: (p[1], p[0])),
            morphology=morphology,culture_style=culture_style,
            faction_influence=str(faction_id or ""),
            orientation=int(hash_u64(self.seed,"settlement-orientation",settlement_id,culture_id)%4),
        )
        plan.resource_specializations=self._resource_profile(common_center,plan.archetype)
        plan.crop_ids=self._crop_profile(common_center,plan.resource_specializations)
        plan.livestock_species_ids=self._livestock_profile(common_center,plan.resource_specializations)
        layout = None
        if self.version >= 11:
            layout = choose_layout(self.seed, settlement_id, plan.resource_specializations,
                                   culture_style, self._env(*common_center))
            plan.morphology = layout.morphology

        roads: list[RoadSegmentPlan] = []
        road_cells: set[tuple[int, int]] = set()
        road_exclusions: set[tuple[int, int]] = set()
        route_gateways=self._route_gateway_targets(route_links,bounds) if self.version>=5 else []
        if route_gateways:
            gateway_specs=route_gateways
        else:
            gateway_specs=[
                {"target":target,"route_id":"","road_class":"","crossing_id":""}
                for target in self._gateway_targets(region_plan, common_center, bounds, rank)
            ]
        plan.gateway_cells=[tuple(spec["target"]) for spec in gateway_specs]
        gateways=set(plan.gateway_cells)
        plan.crossing_ids=sorted({str(spec["crossing_id"]) for spec in gateway_specs if spec.get("crossing_id")})

        def add_road(
            slot: str,
            target: tuple[int, int],
            road_class: str,
            width: int = 1,
            *,
            route_id: str = "",
            crossing_ids=(),
            start: tuple[int,int] | None = None,
        ) -> str:
            path = self._curved_path(common_center if start is None else start,
                                     target,bounds,road_cells,slot,road_exclusions)
            if len(path) < 2:
                return ""
            uid = stable_plan_uid("road", plan.uid, slot, path)
            roads.append(RoadSegmentPlan(
                uid=uid, route_id=str(route_id), settlement_plan_id=plan.uid, road_class=road_class,
                polyline=path, width=width, surface="earth",
                crossing_ids=[str(x) for x in crossing_ids if x],
            ))
            road_cells.update(path)
            return uid

        main_class = "maintained_road" if rank in {"town", "city"} else "road"
        main_width = 2 if rank in {"town", "city"} else 1
        for i,spec in enumerate(gateway_specs):
            if spec.get("unreachable"):
                continue
            route_id=str(spec.get("route_id",""))
            road_class=str(spec.get("road_class","")) or main_class
            crossing_id=str(spec.get("crossing_id",""))
            add_road(
                f"gateway:{route_id or i}",tuple(spec["target"]),road_class,
                2 if road_class=="maintained_road" else main_width,
                route_id=route_id,crossing_ids=(crossing_id,) if crossing_id else (),
            )

        # Grow bounded local streets around the common. These are street seeds,
        # not arbitrary house coordinates, and provide frontage for later lots.
        local_count = self._LOCAL_STREETS[rank]
        radius = min(22, max(10, self._RADIUS[rank] // 2))
        if plan.morphology in {"river_spine","waterfront","linear"}:
            local_offsets=[
                (radius,0),(-radius,0),(radius//2,radius//3),
                (-radius//2,-radius//3),(0,radius//2),(0,-radius//2),
            ]
        elif plan.morphology in {"compact_workyard","courtyard"}:
            r=max(7,radius//2)
            local_offsets=[
                (r,0),(-r,0),(0,r),(0,-r),(r,r),(-r,-r),
            ]
        elif plan.morphology in {"field_cluster","clearing_web","organic"}:
            local_offsets=[
                (radius,radius//4),(-radius//2,radius),(radius//3,-radius),
                (-radius,-radius//3),(radius*2//3,radius*2//3),(-radius*2//3,-radius*2//3),
            ]
        else:
            local_offsets=[
                (radius,0),(-radius,0),(0,radius),(0,-radius),
                (radius//2,radius//2),(-radius//2,-radius//2),
            ]
        if layout is not None:
            radius = {"homestead":18,"hamlet":26,"village":36,"town":46,"city":58}[rank]
            local_offsets = [(x*radius//100,y*radius//100) for x,y in layout.street_offsets(rank)]
            local_count = min(len(local_offsets), {"homestead":2,"hamlet":3,"village":4,"town":6,"city":8}[rank])
        def orient(offset):
            x,y=offset
            for _ in range(plan.orientation%4):x,y=-y,x
            return common_center[0]+x,common_center[1]+y
        local_targets=[orient(offset) for offset in local_offsets]
        def seed_local_streets():
            added = 0
            street_targets = []
            for raw in local_targets:
                target = self._nearest_legal(raw, bounds, radius=7)
                if target is None or target in gateways:
                    continue
                if add_road(f"street:{added}", target, "road" if rank in {"town","city"} else "path"):
                    added += 1
                    street_targets.append(target)
                if added >= local_count:
                    break
            if layout is not None:
                for index, (a,b) in enumerate(layout.street_links):
                    if a < len(street_targets) and b < len(street_targets):
                        add_road(f"district-link:{index}", street_targets[b], "path", start=street_targets[a])
        if layout is None:
            seed_local_streets()

        # Functional land-use anchors pull roads outward toward the land that
        # explains the settlement's economy.
        occupied = set(common_cells) | road_cells
        farm_target = self._best_functional_site(
            common_center, bounds, kind="farm", archetype=plan.archetype, occupied=occupied
        ) if "farming" in plan.resource_specializations or "livestock" in plan.resource_specializations else None
        farm_layout = None
        if self.version >= 10 and farm_target and "farming" in plan.resource_specializations:
            farm_layout = self._large_farm_layout(
                common_center, farm_target, bounds, rank, occupied, len(plan.crop_ids),
            )
            # Do not fall back to the old overlapping collection of tiny fields.
            farm_target = farm_layout.gate if farm_layout is not None else None
            if farm_layout is not None:
                road_exclusions.update(farm_layout.reserved)
        if layout is not None:
            # Broad farm/pasture compounds must pull the street graph, not be
            # squeezed out after a decorative neighborhood web fills the site.
            if farm_layout is not None and "livestock" in plan.resource_specializations:
                away = (farm_layout.lane[1][0]-farm_layout.lane[0][0],farm_layout.lane[1][1]-farm_layout.lane[0][1])
                side = (-away[1],away[0])
                for u,v in ((-14,-9),(-23,-9)):
                    center = (farm_target[0]+side[0]*u+away[0]*v,farm_target[1]+side[1]*u+away[1]*v)
                    road_exclusions.update(self._rect(center,17,13))
            seed_local_streets()
            occupied.update(road_cells)
        # Agricultural and industrial anchors must be physically distinct even
        # when a uniformly good test/plain gives both scorers the same optimum.
        industry_occupied=set(occupied)
        if farm_target:
            industry_occupied |= farm_layout.reserved if farm_layout is not None else self._rect(farm_target,11,9)
        industry_target = self._best_functional_site(
            common_center, bounds, kind="industry", archetype=plan.archetype, occupied=industry_occupied
        ) if layout is None and any(kind in plan.resource_specializations for kind in ("mining","logging","fishing")) else None
        if layout is None and "mining" in plan.resource_specializations:
            caves=getattr(self.world.generator,"caves",None)
            if caves is not None:
                entrances=[
                    row for row in caves.entrances_near(common_center[0],common_center[1],self._RADIUS[rank])
                    if bounds[0]<=row.x<=bounds[2] and bounds[1]<=row.y<=bounds[3]
                ]
                if entrances:
                    entrance=min(entrances,key=lambda row:(abs(row.x-common_center[0])+abs(row.y-common_center[1]),row.y,row.x))
                    industry_target=(int(entrance.x),int(entrance.y))
        production_targets = {}
        if layout is not None:
            reserved = set(industry_occupied)
            kinds = [kind for kind in plan.resource_specializations if kind in {"mining","logging","fishing"}]
            for index, kind in enumerate(kinds):
                sector = CARDINALS[(plan.orientation + index*2) % len(CARDINALS)]
                caves = getattr(self.world.generator,"caves",None)
                mouths = [(int(row.x),int(row.y)) for row in caves.entrances_near(
                    common_center[0],common_center[1],self._RADIUS[rank]
                )] if kind == "mining" and caves is not None else ()
                target = self._production_site(common_center,bounds,kind,reserved,sector,
                                               layout.district_weights[kind],mouths)
                if target is not None:
                    definition = resource_definition(kind)
                    production_targets[kind] = target
                    reserved.update(self._rect(target,*definition.size))
                    road_exclusions.update(self._rect(target,*definition.size))
            industry_target = None  # v11 uses independently scored districts.
        farm_road = add_road(
            "farm-access", farm_layout.lane[0] if farm_layout is not None else self._approach_point(farm_target,9,7,common_center), "path"
        ) if farm_target else ""
        if layout is not None and farm_layout is not None and not farm_road:
            road_exclusions.difference_update(farm_layout.reserved)
            farm_layout = None
            farm_target = None
        if farm_layout is not None:
            lane_uid = stable_plan_uid("road", plan.uid, "farm-lane", farm_layout.lane)
            roads.append(RoadSegmentPlan(
                uid=lane_uid, settlement_plan_id=plan.uid, road_class="service_path",
                polyline=list(farm_layout.lane), width=1, surface="packed_earth",
            ))
            road_cells.update(farm_layout.lane)
        industry_road = add_road(
            "industry-access", self._approach_point(industry_target,7,7,common_center), "road"
        ) if industry_target else ""
        production_roads = {}
        for kind, target in production_targets.items():
            definition = resource_definition(kind)
            production_roads[kind] = add_road(
                f"industry-access:{kind}", self._approach_point(target,*definition.size,common_center), "road"
            )

        parcels: list[LandUseParcel] = []
        common_ordered = sorted(common_cells, key=lambda p: (p[1], p[0]))
        common_parcel = LandUseParcel(
            stable_plan_uid("parcel", plan.uid, "common", common_ordered), plan.uid,
            cells=common_ordered, kind="civic", current_use_state="common",
            purpose="common", terrain_score=100,
        )
        parcels.append(common_parcel)
        occupied = set(common_cells)
        # Functional anchors are selected before housing and must remain
        # physically available. Reserve their intended work/field footprints so
        # street-fronting homes cannot consume the very land that explains why
        # the settlement exists.
        functional_reserve=set()
        if farm_target:
            functional_reserve |= farm_layout.reserved if farm_layout is not None else self._rect(farm_target,25,19)
            if farm_layout is not None and "livestock" in plan.resource_specializations:
                away=(farm_layout.lane[1][0]-farm_layout.lane[0][0],farm_layout.lane[1][1]-farm_layout.lane[0][1])
                side=(-away[1],away[0])
                for u,v in ((-14,-9),(-23,-9)):
                    center=(farm_target[0]+side[0]*u+away[0]*v,farm_target[1]+side[1]*u+away[1]*v)
                    functional_reserve.update(self._rect(center,17,13))
        if industry_target:
            functional_reserve |= self._rect(industry_target,21,19)
        for kind, target in production_targets.items():
            functional_reserve.update(self._rect(target,*resource_definition(kind).size))

        districts = None
        if self.version >= 13:
            from worldseed.systems import settlement_works
            from worldseed.systems.settlement_districts import Districts
            districts = Districts(self, plan, population, common_center, bounds)
            districts.streets(roads, road_cells, functional_reserve)
            if self.version >= 14:
                from worldseed.systems.settlement_walls import survey
                reserve = functional_reserve | (set(farm_layout.lane) if farm_layout else set())
                changes = survey(districts, roads, road_cells, reserve)
                farm_road = changes.get(farm_road, farm_road)
                production_roads = {k: changes.get(v, v) for k, v in production_roads.items()}
            districts.bind_gateways(roads, gateway_specs)
            if self.version == 13:
                districts.wall = settlement_works.curtain(districts, road_cells, functional_reserve)
            if self.version >= 21:
                from .harbor_district import reserve_waterfront
                reserve_waterfront(districts, roads, road_cells, parcels, occupied, functional_reserve)
            if self.version >= 23:
                from .market_court import survey as survey_market
                survey_market(districts, roads, road_cells, occupied, functional_reserve,
                              production_targets, farm_target, parcels)
            districts.lots(roads, road_cells, parcels, occupied, functional_reserve,
                           has_estate=farm_target is not None)
            occupied.update(districts.wall)
        else:
            self._legacy_lots(plan, roads, road_cells, parcels, occupied, functional_reserve,
                              common_center, bounds, layout)

        if farm_layout is not None:
            for index, cells in enumerate(farm_layout.fields):
                values = [self._env(*cell) for cell in cells]
                parcel = LandUseParcel(
                    uid=stable_plan_uid("parcel", plan.uid, f"farm-block:{index}", cells),
                    settlement_plan_id=plan.uid, cells=list(cells), kind="farm", purpose="field",
                    fertility=sum(v.soil_fertility for v in values)//len(values),
                    wetness=sum(v.wetness for v in values)//len(values),
                    terrain_score=sum(max(0,100-v.slope-v.flood_risk//2) for v in values)//len(values),
                    access_road_id=lane_uid, resource_deposit="farming",
                    crop_id=plan.crop_ids[index%len(plan.crop_ids)] if plan.crop_ids else "",
                )
                parcels.append(parcel); occupied.update(cells)
            court = sorted(farm_layout.court, key=lambda p: (p[1], p[0]))
            service = LandUseParcel(
                uid=stable_plan_uid("parcel", plan.uid, "farm-service", court),
                settlement_plan_id=plan.uid, cells=court, kind="industrial", purpose="farm_service",
                access_road_id=farm_road,
            )
            parcels.append(service); occupied.update(service.cells)
        elif farm_target and "farming" in plan.resource_specializations and self.version < 10:
            farm_goal = self._FARM_TARGET[rank]
            offsets = ((0,0),(10,0),(-10,0),(0,8),(0,-8),(10,8),(-10,8),(10,-8),(-10,-8),(20,0),(-20,0))
            made = 0
            for ox, oy in offsets:
                parcel = self._parcel(
                    plan.uid, f"farm:{made}", "farm", "field",
                    (farm_target[0]+ox, farm_target[1]+oy), 9, 7,
                    forbidden=occupied, road_cells=road_cells, access_road_id=farm_road,
                    min_legal_ratio=75,
                )
                if parcel is None or parcel.fertility < 22:
                    continue
                parcel.crop_id=plan.crop_ids[made%len(plan.crop_ids)] if plan.crop_ids else ""
                parcel.resource_deposit="farming"
                parcels.append(parcel); occupied.update(parcel.cells); made += 1
                if made >= farm_goal:
                    break

        if farm_target and "livestock" in plan.resource_specializations:
            parcel=None
            pen_offsets=((12,8),(12,-8),(-12,8),(-12,-8),(0,12),(0,-12),(16,0),(-16,0))
            if farm_layout is not None:
                away=(farm_layout.lane[1][0]-farm_layout.lane[0][0],farm_layout.lane[1][1]-farm_layout.lane[0][1])
                side=(-away[1],away[0])
                pen_offsets=tuple((side[0]*u+away[0]*v,side[1]*u+away[1]*v) for u,v in ((-14,-9),(-23,-9),(-14,-20),(-23,-20)))
            for ox,oy in pen_offsets:
                parcel=self._parcel(
                    plan.uid,"livestock:0","farm","animal_pen",
                    (farm_target[0]+ox,farm_target[1]+oy),17 if farm_layout is not None else 11,13 if farm_layout is not None else 9,
                    forbidden=occupied,road_cells=road_cells,access_road_id=farm_road,min_legal_ratio=72,
                )
                if parcel is not None:break
            if parcel is not None:
                parcel.resource_deposit="livestock"
                parcel.livestock_species_ids=list(plan.livestock_species_ids[:3])
                parcels.append(parcel);occupied.update(parcel.cells)

        industry_specs=[kind for kind in plan.resource_specializations if kind in {"mining","logging","fishing"}]
        for index,resource_kind in enumerate(industry_specs):
            target=production_targets.get(resource_kind) if layout is not None else industry_target
            if target is not None and index and layout is None:
                target=self._nearest_legal((target[0]+10,target[1]+8),bounds,radius=10)
            if target is None:continue
            definition = resource_definition(resource_kind) if layout is not None else None
            purpose=definition.purpose if definition is not None else {"mining":"mine_approach","logging":"logging_yard","fishing":"fishery"}[resource_kind]
            access_id=production_roads.get(resource_kind,"") if layout is not None else industry_road
            if not access_id and layout is not None:
                continue
            if index and layout is None:
                access_id=add_road(
                    f"industry-access:{resource_kind}",self._approach_point(target,9,9,common_center),"path"
                )
            parcel=self._parcel(
                plan.uid,f"industrial:{resource_kind}","industrial",purpose,target,
                *(definition.size if definition is not None else (9,9)),
                forbidden=occupied,road_cells=road_cells,access_road_id=access_id,min_legal_ratio=70,
            )
            if parcel is not None:
                parcel.resource_deposit=resource_kind
                first_industrial=next((i for i,row in enumerate(parcels) if row.kind=="industrial"),len(parcels))
                parcels.insert(first_industrial+index,parcel);occupied.update(parcel.cells)

        # Connectors may cross undeveloped ground, never another reserved lot.
        # This scratch set belongs to this preparation pass only, not the save.
        self._access_reserved = {p for parcel in parcels for p in parcel.cells}
        if districts:
            self._access_reserved.update(districts.wall - road_cells)
            for _, lease in getattr(districts, "booths", ()):
                self._access_reserved.update(lease)
        try:
            structures,rooms,pieces=self._generate_buildings(plan,roads,parcels,farm_layout,districts)
        finally:
            self._access_reserved = set()
        if layout is not None:
            if districts and self.version >= 21:
                from .harbor_district import fit_pier
                fit_pier(districts, parcels, structures, pieces)
            self._clear_final_access(roads,parcels,structures,pieces)
        if districts:
            if self.version >= 15:
                from worldseed.systems.settlement_streets import finish
                finish(districts, roads, parcels, structures, pieces)
                road_cells.clear()
            settlement_works.build(districts, roads, parcels, structures, pieces)
            if self.version >= 18:
                from .market_wards import place_stalls
                place_stalls(districts, roads, parcels, structures, pieces)
            road_cells.update(self._road_cell_set(roads))
        if self.version >= 16:
            from .frontier_sites import extend
            extend(self,plan,roads,parcels,structures,rooms,pieces,bounds)
            road_cells.update(self._road_cell_set(roads))
        plan.road_segment_ids = [row.uid for row in roads]
        plan.parcel_ids = [row.uid for row in parcels]
        summary: dict[str, int] = {}
        for parcel in parcels:
            summary[parcel.kind] = summary.get(parcel.kind, 0) + len(parcel.cells)
        plan.land_use_summary = summary
        all_points = set(common_cells) | road_cells | {p for parcel in parcels for p in parcel.cells}
        if all_points:
            xs = [p[0] for p in all_points]; ys = [p[1] for p in all_points]
            plan.atlas_bounds = (min(xs), min(ys), max(xs), max(ys))

        plan.structure_site_ids=[row.uid for row in structures]
        room_by_structure={}
        for room in rooms:room_by_structure.setdefault(room.structure_plan_id,[]).append(room)
        housing=0;workplaces={}
        for structure in structures:
            if structure.destroyed:continue
            structure_rooms=room_by_structure.get(structure.uid,[])
            if structure.function in {"residence","inn","barracks","outskirt_camp"}:
                housing+=lodging_capacity(structure, structure_rooms)
            elif structure.function == "dock":
                # A surveyed deck has a clear gangway and at least three
                # working cells for two handlers and one crew member.
                workplaces["dock_porter"] = workplaces.get("dock_porter", 0) + 2
                workplaces["sailor"] = workplaces.get("sailor", 0) + 1
            elif structure.workplace_role:
                workplaces[structure.workplace_role]=workplaces.get(structure.workplace_role,0)+max(1,structure.interior_area//5)
        plan.housing_capacity=housing
        plan.workplace_capacity=workplaces
        skeleton = SettlementSkeleton(plan, roads, parcels, structures, rooms, pieces)
        if districts:
            skeleton.founding_population = population
        skeleton.fingerprint = skeleton.to_dict()["fingerprint"]
        return skeleton

    def _project(self, skeleton):
        from worldseed.systems.settlement_access import apply_access_delta
        from worldseed.systems.settlement_growth import apply_development
        from worldseed.systems.settlement_yards import apply_yard_delta
        repaired = apply_access_delta(skeleton, self.cache_source)
        return apply_development(apply_yard_delta(repaired, self.cache_source),
                                 self.settlements.get(skeleton.plan.settlement_id))

    def read_prepared(self, settlement_id: str) -> SettlementSkeleton | None:
        settlement_id = str(settlement_id)
        if settlement_id in self._cache:
            return self._project(self._cache[settlement_id])
        loader = getattr(self.cache_source, "load_generated_settlement_plan", None)
        if not callable(loader):
            return None
        raw = loader(settlement_id, self.version)
        if not raw:
            return None
        try:
            fingerprint = str(raw.get("fingerprint", ""))
            check = dict(raw); check.pop("fingerprint", None)
            if fingerprint != canonical_hash(check):
                return None
            skeleton = SettlementSkeleton.from_dict(raw)
            if skeleton.plan.settlement_id != settlement_id or skeleton.plan.version != self.version:
                return None
            self._cache[settlement_id] = skeleton
            return self._project(skeleton)
        except (KeyError, TypeError, ValueError):
            return None

    def plan(self, region_plan, settlement_id: str, population: int, *, culture_id: str = "", faction_id: str = "", route_links=(), persist: bool = True, refresh: bool = False) -> SettlementSkeleton:
        prepared = None if refresh else self.read_prepared(settlement_id)
        if prepared is not None:
            return prepared
        self._env_cache.clear()
        town = self.settlements.get(str(settlement_id))
        if self.version >= 13 and getattr(town, "founding_population", 0) > 0:
            population = town.founding_population
            if self.version >= 18:
                faction_id = getattr(town, "charter_faction_id", "") or faction_id
        elif town and town.development:
            # Rebuild the same original rank after population crosses a threshold.
            population = town.development[0]["base_population"]
        skeleton = self._generate(region_plan, settlement_id, population, culture_id, faction_id, route_links)
        self._cache[str(settlement_id)] = skeleton
        if persist:
            storer = getattr(self.cache_source, "store_generated_settlement_plan", None)
            if callable(storer):
                storer(str(settlement_id), self.version, skeleton.to_dict())
                commit = getattr(self.cache_source, "commit_generated", None)
                if callable(commit):
                    commit()
        return self._project(skeleton)
