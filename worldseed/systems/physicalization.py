"""Local projection of persistent settlement plans.

This is a bounded reconstruction layer. It never invents a second village,
mutates generated terrain, or copies planned walls into player-built structure
state. The authoritative SettlementSkeleton remains the source; this module
indexes only the currently relevant cells for simulation/render queries.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from worldseed.core.coords import WorldPos
from worldseed.systems.state import pos_key
from worldseed.systems.building_shells import shell_from_plan, frontage_candidates
from worldseed.profiling import measure_if_enabled


@dataclass(frozen=True, slots=True)
class PhysicalizedSettlementCell:
    x: int
    y: int
    settlement_id: str
    parcel_id: str = ""
    road_ids: tuple[str, ...] = ()
    structure_id: str = ""
    room_id: str = ""
    ground_piece_id: str = ""
    structure_piece_id: str = ""
    structure_piece_uid: str = ""
    structure_piece_role: str = ""
    fixture_piece_id: str = ""
    roof_piece_id: str = ""
    crossing_id: str = ""
    crossing_kind: str = ""
    crossing_condition: int = 100
    crossing_blocked: bool = False
    border_post_id: str = ""
    fixture_piece_uid: str = ""
    gate_span: int = 0
    market_style: int = 0

    @property
    def occupied(self) -> bool:
        return bool(self.structure_piece_id or self.fixture_piece_id)


class SettlementPhysicalizationSystem:
    """Materialize nearby settlement plans into a cheap local cell index."""

    ROAD_PIECES = {
        "path": "core:footpath_piece",
        "trail": "core:footpath_piece",
        "service_path": "core:footpath_piece",
        "road": "core:dirt_lane_piece",
        "maintained_road": "core:cobble_road_piece",
    }

    def __init__(self, world, registry, region_planner, skeleton_planner, route_planner=None):
        self.world = world
        self.registry = registry
        self.region_planner = region_planner
        self.skeleton_planner = skeleton_planner
        self.route_planner = route_planner
        self._cells: dict[tuple[int, int], PhysicalizedSettlementCell] = {}
        self._rooms: dict[str, object] = {}
        self._fields = {}
        self._structures: dict[str, object] = {}
        self._shells: dict[str, object] = {}
        self._skeletons: dict[str, object] = {}
        self._route_segments: dict[str, object] = {}
        self.watch_posts = {}
        self.caravan_roads = {}
        self._crossings: dict[str, object] = {}
        self._crossing_cells: dict[tuple[int, int], str] = {}
        self._active_settlement_ids: tuple[str, ...] = ()
        self._indoor_fixture_uids: set[str] = set()
        self.revision = 0
        self.market_points = {}
        self.board_points: dict[str, WorldPos] = {}
        self.bounty_points: dict[str, WorldPos] = {}
        self.ambush_paths: dict[str, tuple[tuple[int,int], ...]] = {}
        self.camp_tents: dict[str, tuple[WorldPos, ...]] = {}
        self._boards: dict[tuple[int, int], str] = {}
        self._state = None
        # Single-viewport readonly projections: bounds + authoritative
        # revision invalidate these immutable rows without retaining regions.
        self._viewport_cell_snapshot = None
        self._viewport_shell_snapshot = None

    def attach_interior_state(self,state) -> None:
        """Rebuild sparse fixture-space projection on load, never on inspection."""
        # Clearing the last interior fixture changes what is painted even
        # when there are no replacement plans to trigger register_interior.
        self._state = state
        if self._indoor_fixture_uids:
            self.revision += 1
        self._indoor_fixture_uids.clear()
        for plan in getattr(state,"interiors",{}).values():
            self.register_interior(plan)

    def register_interior(self,plan) -> None:
        # Workshop reservations still consume exterior use positions. Only
        # household fixtures have transferred to the new spatial authority.
        if plan.function not in {"residence","inn","barracks","outskirt_camp"}:return
        before=len(self._indoor_fixture_uids)
        self._indoor_fixture_uids.update(f.uid for f in plan.furniture)
        if len(self._indoor_fixture_uids)!=before:self.revision+=1

    def _project_cell(self,cell):
        if cell is not None and cell.structure_id in self._shells:
            entrance=cell.structure_piece_role=="entrance"
            return replace(cell,ground_piece_id="",fixture_piece_id="",fixture_piece_uid="",roof_piece_id="",
                structure_piece_id=cell.structure_piece_id if entrance else "",
                structure_piece_uid=cell.structure_piece_uid if entrance else "",
                structure_piece_role=cell.structure_piece_role if entrance else "",room_id="")
        if cell is not None and cell.fixture_piece_uid in self._indoor_fixture_uids:
            return replace(cell,fixture_piece_id="",fixture_piece_uid="")
        return cell

    @property
    def active_settlement_ids(self) -> tuple[str, ...]:
        return self._active_settlement_ids

    def clear(self) -> None:
        self._cells.clear()
        self._rooms.clear()
        self._fields = {}
        self._structures.clear()
        self._shells.clear()
        self._skeletons.clear()
        self._route_segments.clear()
        self.bounty_points.clear()
        self.ambush_paths.clear()
        self.camp_tents.clear()
        self.watch_posts = {}
        self.caravan_roads = {}
        self._crossings.clear()
        self._crossing_cells = {}
        self._active_settlement_ids = ()
        self.revision += 1

    def _road_piece(self, road_class: str) -> str:
        preferred = self.ROAD_PIECES.get(str(road_class), "core:dirt_lane_piece")
        if preferred in self.registry.settlement_pieces:
            return preferred
        rows = sorted(
            (p.id for p in self.registry.settlement_pieces.values() if p.category == "road")
        )
        return rows[0] if rows else ""

    _PAVING = {"core:footpath_piece":1, "core:dirt_lane_piece":2,
               "core:cobble_road_piece":3, "core:bridge_approach_piece":4,
               "core:plank_road_piece":5, "core:dock_walk_piece":6}

    @classmethod
    def _lay_surface(cls, old, material):
        """Keep the load-bearing course where several roads share a cell.

        A bridge, ford or ferry has independent crossing authority, including
        a deliberately empty water cell. A path ending here keeps its ID but
        cannot replace the stones below the junction with dirt.
        """
        if old is None:
            return material
        if old.crossing_id or old.ground_piece_id == 'core:dock_walk_piece':
            return old.ground_piece_id
        laid = old.ground_piece_id
        if old.road_ids and cls._PAVING.get(laid,0) > cls._PAVING.get(material,0):
            return laid
        return material

    @staticmethod
    def _merge_cell(existing: PhysicalizedSettlementCell | None, **changes) -> PhysicalizedSettlementCell:
        base = {
            "x": changes["x"], "y": changes["y"], "settlement_id": changes["settlement_id"],
            "parcel_id": "", "road_ids": (), "structure_id": "", "room_id": "",
            "ground_piece_id": "", "structure_piece_id": "", "structure_piece_uid": "", "structure_piece_role": "", "fixture_piece_id": "", "roof_piece_id": "",
            "crossing_id": "", "crossing_kind": "", "crossing_condition": 100, "crossing_blocked": False, "border_post_id": "", "fixture_piece_uid": "",
        }
        if existing is not None:
            base.update({
                "parcel_id": existing.parcel_id, "road_ids": existing.road_ids,
                "structure_id": existing.structure_id, "room_id": existing.room_id,
                "ground_piece_id": existing.ground_piece_id,
                "structure_piece_id": existing.structure_piece_id,
                "structure_piece_uid": existing.structure_piece_uid,
                "structure_piece_role": existing.structure_piece_role,
                "fixture_piece_id": existing.fixture_piece_id,
                "fixture_piece_uid": existing.fixture_piece_uid,
                "gate_span": existing.gate_span,
                "market_style": existing.market_style,
                "roof_piece_id": existing.roof_piece_id,
                "crossing_id": existing.crossing_id,
                "crossing_kind": existing.crossing_kind,
                "crossing_condition": existing.crossing_condition,
                "crossing_blocked": existing.crossing_blocked,
                "border_post_id": existing.border_post_id,
            })
        base.update({k: v for k, v in changes.items() if k not in ("x", "y", "settlement_id")})
        base["x"] = int(changes["x"]); base["y"] = int(changes["y"])
        base["settlement_id"] = str(changes["settlement_id"])
        return PhysicalizedSettlementCell(**base)

    def _index_skeleton(self, settlement_id: str, skeleton) -> None:
        from .settlement_regions import STYLES, tradition
        plan = getattr(skeleton, "plan", None)
        style = getattr(plan, "culture_style", "")
        # Older layouts stay fixed. A loaded town can still use the new
        # exterior art when its ground is already prepared.
        prepared = getattr(self.world, "prepared_tile_at", None)
        if style not in STYLES and prepared and hasattr(plan, "anchor_x"):
            tile = prepared(WorldPos(plan.anchor_x, plan.anchor_y, 0))
            style = tradition(tile.terrain.id, plan.archetype) if tile else ""
        for parcel in skeleton.parcels:
            if parcel.kind == "farm" and parcel.purpose == "field":
                self._fields[parcel.uid] = parcel
            for x, y in parcel.cells:
                key = (int(x), int(y)); old = self._cells.get(key)
                self._cells[key] = self._merge_cell(
                    old, x=x, y=y, settlement_id=settlement_id, parcel_id=parcel.uid
                )

        for road in skeleton.roads:
            if getattr(road, "surface", "") == "ambush_trail":
                self.ambush_paths[settlement_id] = tuple(map(tuple,road.polyline))
            paved = getattr(road, "surface", "") == "cobble"
            piece_id = self._road_piece("maintained_road" if paved else road.road_class)
            for x, y in road.polyline:
                key = (int(x), int(y)); old = self._cells.get(key)
                roads = tuple(sorted(set((old.road_ids if old else ()) + (road.uid,))))
                version = getattr(getattr(skeleton, "plan", None), "version", 0)
                laid = self._lay_surface(old,piece_id) if version >= 23 else piece_id
                if old and 13 <= version < 23 and old.ground_piece_id == "core:cobble_road_piece":
                    laid = old.ground_piece_id
                self._cells[key] = self._merge_cell(
                    old, x=x, y=y, settlement_id=settlement_id,
                    road_ids=roads, ground_piece_id=laid,
                )

        # Index door placements once. A capital has hundreds of shells and
        # thousands of pieces, but a shell reads only its own entrances.
        entrances = {}
        gates = set()
        for piece in skeleton.pieces:
            if piece.role == "town_gate":
                gates.add((piece.x, piece.y))
            if piece.role == "entrance":
                entrances.setdefault(piece.structure_plan_id, []).append(piece)
        for structure in skeleton.structures:
            self._structures[structure.uid] = structure
            shell=shell_from_plan(structure,settlement_id,entrances.get(structure.uid, ()))
            if shell is not None:
                if style in STYLES:
                    from dataclasses import replace
                    shell = replace(shell, regional_style=style)
                self._shells[structure.uid]=shell
            for x, y in structure.footprint:
                key = (int(x), int(y)); old = self._cells.get(key)
                self._cells[key] = self._merge_cell(
                    old, x=x, y=y, settlement_id=settlement_id, structure_id=structure.uid
                )

        for room in skeleton.rooms:
            self._rooms[room.uid] = room
            for x, y in room.cells:
                key = (int(x), int(y)); old = self._cells.get(key)
                self._cells[key] = self._merge_cell(
                    old, x=x, y=y, settlement_id=settlement_id, room_id=room.uid
                )

        for placement in skeleton.pieces:
            key = (int(placement.x), int(placement.y)); old = self._cells.get(key)
            piece = self.registry.settlement_pieces.get(placement.piece_id)
            if piece is None:
                continue
            changes = {}
            if placement.piece_id == "core:market_stall_piece" and style in STYLES:
                changes["market_style"] = STYLES.index(style) + 1
            if placement.role in {"wall", "partition", "entrance", "interior_door", "yard_fence", "yard_gate", "field_fence", "field_gate", "pen_fence", "pen_gate", "town_wall", "town_gate", "camp_wall", "camp_gate"}:
                changes["structure_piece_id"] = placement.piece_id
                changes["structure_piece_uid"] = placement.uid
                changes["structure_piece_role"] = placement.role
                if placement.role == "town_gate":
                    # Join the opening once, so the renderer never has to read
                    # hidden neighbouring tiles or split a span at a fog edge.
                    x, y = key
                    west, east = (x-1, y) in gates, (x+1, y) in gates
                    if (x, y-1) in gates or (x, y+1) in gates:
                        changes["gate_span"] = 4
                    elif west or east:
                        changes["gate_span"] = 2 if west and east else 1 if east else 3
            elif placement.role in {"fixture", "yard_fixture", "tile_decor", "worksite_fixture", "managed_tree_plot", "mine_connector_marker", "street_light", "training_fixture", "camp_fixture", "bounty_board"}:
                changes["fixture_piece_id"] = placement.piece_id
                changes["fixture_piece_uid"] = placement.uid
                if placement.role=="bounty_board":
                    self.bounty_points[settlement_id] = WorldPos(*key)
                if placement.piece_id=="core:camp_sleep_tent":
                    tents = self.camp_tents.get(settlement_id,())
                    self.camp_tents[settlement_id] = (*tents,WorldPos(*key))
            elif placement.role == "roof" or piece.category == "roof":
                changes["roof_piece_id"] = placement.piece_id
            elif placement.role == "floor" or piece.layer == "ground":
                # Outdoor yard/field material is a base beneath an actual
                # transport corridor, not a replacement road authority.
                # Keep enclosed room floors for the independent interior
                # projection; solid fixtures still own collision/glyphs.
                # The quay is itself a road surface up to the loading gate.
                if (placement.piece_id == "core:dock_walk_piece"
                        or not (old and old.road_ids and old.structure_id not in self._shells)):
                    changes["ground_piece_id"] = placement.piece_id
            self._cells[key] = self._merge_cell(
                old, x=placement.x, y=placement.y, settlement_id=settlement_id, **changes
            )

    def extend_active(self, skeleton, addition):
        """Index only the accepted lot. Preserve all existing entries and portals."""
        uid = skeleton.plan.settlement_id
        self._skeletons[uid] = skeleton
        self._index_skeleton(uid, addition)
        self.revision += 1

    def _index_regional_route(self, road, crossings) -> None:
        """Project one exact strategic road segment into the local cell index."""
        self._route_segments[road.uid]=road
        route_crossings=[c for c in crossings if c.route_id==road.route_id]
        crossing_cells={}
        landing_cells={}
        for crossing in route_crossings:
            self._crossings[crossing.uid]=crossing
            cells=list(getattr(crossing,"cells",()) or [(int(crossing.x),int(crossing.y))])
            for cell in cells:crossing_cells[tuple(map(int,cell))]=crossing
            for landing in (getattr(crossing,"landing_a",None),getattr(crossing,"landing_b",None)):
                if landing is not None:landing_cells[tuple(map(int,landing))]=crossing
            # Some spans and ferry landings extend beyond this road segment.
            # Preserve first-match order for those off-polyline cells.
            for cell in (*cells, getattr(crossing, "landing_a", None), getattr(crossing, "landing_b", None)):
                if cell is not None:
                    self._crossing_cells.setdefault(tuple(map(int, cell)), crossing.uid)

        piece_id=self._road_piece(road.road_class)
        # Build this once per route segment, not once per border post. Long
        # prepared corridors previously rebuilt the entire set per post.
        route_cell_keys={(int(x),int(y)) for x,y in road.polyline}
        for x,y in road.polyline:
            x=int(x);y=int(y);key=(x,y);old=self._cells.get(key)
            crossing=crossing_cells.get(key);landing=landing_cells.get(key)
            road_ids=tuple(sorted(set((old.road_ids if old else ())+(road.uid,road.route_id))))
            settlement_id=old.settlement_id if old else ""
            ground_piece = (self._lay_surface(old,piece_id)
                            if getattr(self.world, "settlement_plan_version", 0) >= 23 else piece_id)
            changes={}
            if crossing is not None:
                kind=str(crossing.kind)
                if kind=="bridge":
                    ground_piece="core:plank_road_piece" if "core:plank_road_piece" in self.registry.settlement_pieces else piece_id
                elif kind=="ferry":
                    # Water between ferry landings remains water; the local cell
                    # exists for interaction/hover but never receives a fake road.
                    env=self.world.environment_at(WorldPos(x,y,0))
                    if env is not None and env.open_water:ground_piece=""
                elif kind=="ford":
                    ground_piece="core:bridge_approach_piece" if "core:bridge_approach_piece" in self.registry.settlement_pieces else piece_id
                changes.update(
                    crossing_id=str(crossing.uid),crossing_kind=kind,
                    crossing_condition=int(crossing.condition),crossing_blocked=bool(crossing.blocked),
                )
            elif landing is not None:
                kind=str(landing.kind)
                if kind=="ferry":
                    ground_piece="core:dock_walk_piece" if "core:dock_walk_piece" in self.registry.settlement_pieces else piece_id
                elif kind=="bridge":
                    ground_piece="core:bridge_approach_piece" if "core:bridge_approach_piece" in self.registry.settlement_pieces else piece_id
                changes.update(
                    crossing_id=str(landing.uid),crossing_kind=kind,
                    crossing_condition=int(landing.condition),crossing_blocked=bool(landing.blocked),
                )
            self._cells[key]=self._merge_cell(
                old,x=x,y=y,settlement_id=settlement_id,
                road_ids=road_ids,ground_piece_id=ground_piece,**changes,
            )

        if self.route_planner is not None:
            for post in self.route_planner.border_posts_for_route(road.route_id):
                key=(int(post.x),int(post.y))
                # Only index a post in the region currently represented by this
                # segment. Posts remain simulation state even when not local.
                if key not in route_cell_keys:
                    continue
                old=self._cells.get(key);settlement_id=old.settlement_id if old else ""
                self._cells[key]=self._merge_cell(
                    old,x=key[0],y=key[1],settlement_id=settlement_id,
                    border_post_id=str(post.uid),
                )

    def sync(self, settlements: Iterable, center_region: tuple[int, int], radius: int = 0) -> int:
        """Rebuild the local index from settlements near one active region.

        Missing environmental preparation is treated as not-yet-materializable,
        never as permission to invent a fallback layout.
        """
        rx, ry = int(center_region[0]), int(center_region[1])
        selected = sorted(
            (
                s for s in settlements
                if abs(int(s.region_x) - rx) <= radius and abs(int(s.region_y) - ry) <= radius
            ),
            key=lambda s: s.uid,
        )
        new_cells = {}
        new_rooms = {}
        new_structures = {}
        new_shells = {}
        new_skeletons = {}
        new_route_segments={}
        new_crossings={}
        old_cells,old_rooms,old_structures,old_skeletons,old_route_segments,old_crossings=(
            self._cells,self._rooms,self._structures,self._skeletons,self._route_segments,self._crossings
        )
        old_fields, self._fields = self._fields, {}
        old_camps = self.bounty_points, self.ambush_paths, self.camp_tents
        self.bounty_points, self.ambush_paths, self.camp_tents = {},{},{}
        old_shells=self._shells
        old_crossing_cells = self._crossing_cells
        self._crossing_cells = {}
        self._cells,self._rooms,self._structures,self._skeletons,self._route_segments,self._crossings=(
            new_cells,new_rooms,new_structures,new_skeletons,new_route_segments,new_crossings
        )
        self._shells=new_shells
        active = []
        profiler=getattr(self,'profiler',None)
        try:
            for settlement in selected:
                try:
                    with measure_if_enabled(profiler,'preparation.physicalization.plan'):
                        region = self.region_planner.plan(settlement.region_x, settlement.region_y, persist=True)
                        route_links=(
                            self.route_planner.links_for_settlement(settlement.uid)
                            if self.route_planner is not None else ()
                        )
                        skeleton = self.skeleton_planner.plan(
                            region, settlement.uid, settlement.population,
                            culture_id=str(getattr(settlement,"culture_id","")),
                            faction_id=str(getattr(settlement,"faction_id","")),
                            route_links=route_links,persist=True
                        )
                    with measure_if_enabled(profiler,'preparation.physicalization.access'):
                        from worldseed.systems.settlement_access import prepare_access_repairs
                        skeleton = prepare_access_repairs(skeleton,self.world,self.registry)
                        from worldseed.systems.settlement_yards import prepare_yards
                        skeleton = prepare_yards(skeleton,self.world,self._state)
                except ValueError:
                    continue
                active.append(settlement.uid)
                self._skeletons[settlement.uid] = skeleton
                with measure_if_enabled(profiler,'preparation.physicalization.index'):
                    self._index_skeleton(settlement.uid, skeleton)
            if self.route_planner is not None:
                with measure_if_enabled(profiler,'preparation.physicalization.routes'):
                    route_roads,route_crossings=self.route_planner.materialize_region((rx,ry),self._skeletons)
                    for road in route_roads:self._index_regional_route(road,route_crossings)
        except Exception:
            self._fields=old_fields
            self.bounty_points, self.ambush_paths, self.camp_tents = old_camps
            self._shells=old_shells
            self._crossing_cells = old_crossing_cells
            self._cells,self._rooms,self._structures,self._skeletons,self._route_segments,self._crossings=(
                old_cells,old_rooms,old_structures,old_skeletons,old_route_segments,old_crossings
            )
            raise
        self._active_settlement_ids = tuple(active)
        # Keep foot traffic on the market frontage. Boards stand on the commons.
        from worldseed.systems.npc_commerce import market_frontage
        self.market_points = {town.uid: market_frontage(self, town)
                              for town in selected if town.uid in self._skeletons}
        self.board_points = {}
        self._boards = {}
        for uid, frontage in sorted(self.market_points.items()):
            point = self._board_site(self._skeletons[uid], frontage)
            if point is not None:
                self.board_points[uid] = point
                self._boards[point.x, point.y] = uid
        from .caravan_routes import bind_roads
        self.caravan_roads = bind_roads(self)
        self.revision += 1
        return len(active)

    def _board_site(self, skeleton, market: WorldPos) -> WorldPos | None:
        """Use only the plan's surveyed public land, independent of loaded chunks."""
        commons = set(skeleton.plan.common_cells)
        # A distant market may sit away from the square. Its surveyed apron
        # is also public and keeps trading and reading within the same trip.
        apron = self._cells.get((market.x, market.y))
        if apron and apron.parcel_id:
            commons.update((x,y) for parcel in skeleton.parcels if parcel.uid == apron.parcel_id
                           for x,y in parcel.cells if abs(x-market.x) + abs(y-market.y) <= 2)
        access = {p for st in skeleton.structures if not st.destroyed
                  if (p := self.frontage_for(st.uid)) is not None}
        access.add(market)
        options = []
        for x, y in commons:
            pos = WorldPos(x, y)
            cell = self._cells.get((x, y))
            if (pos in access or (x, y) in self._boards or self.shell_at(pos)
                    or (cell and (cell.occupied or cell.road_ids or cell.crossing_id or cell.border_post_id))):
                continue
            key = pos_key(x, y, 0)
            if key in getattr(self._state, 'structures', {}) or key in getattr(self._state, 'containers', {}):
                continue
            # A road or another commons cell must remain available to readers.
            if not any(((q.x, q.y) in commons or (adj := self._cells.get((q.x, q.y))) and adj.road_ids)
                       and self.passable(q)
                       for q in (pos.moved(1,0), pos.moved(-1,0), pos.moved(0,1), pos.moved(0,-1))):
                continue
            distance = abs(x-market.x) + abs(y-market.y)
            options.append((int(distance < 2), distance, int(x == market.x or y == market.y), y, x))
        if not options:
            return None
        *_, y, x = min(options)
        return WorldPos(x, y)

    def board_at(self, pos: WorldPos) -> str | None:
        """Return the town ID for this exact freestanding quest board."""
        return self._boards.get((pos.x, pos.y)) if pos.z == 0 else None

    def cells(self) -> tuple[PhysicalizedSettlementCell, ...]:
        return tuple(self._project_cell(self._cells[key]) for key in sorted(self._cells, key=lambda p: (p[1], p[0])))

    def cells_in_bounds(self,left:int,top:int,right:int,bottom:int) -> tuple[PhysicalizedSettlementCell, ...]:
        """Return only materialized settlement cells intersecting a local viewport."""
        left,top,right,bottom=map(int,(left,top,right,bottom))
        key=(self.revision,left,top,right,bottom)
        existing=getattr(self,'_viewport_cell_snapshot',None)
        if existing is not None and existing[0]==key:
            return existing[1]
        result=tuple(self._project_cell(cell) for (x,y),cell in self._cells.items()
                     if left<=x<=right and top<=y<=bottom)
        self._viewport_cell_snapshot=(key,result)
        return result

    def route_segments(self):
        return tuple(self._route_segments[key] for key in sorted(self._route_segments))

    def crossing_by_id(self,crossing_id:str):
        return self._crossings.get(str(crossing_id))

    def crossing_at(self,pos:WorldPos):
        if pos.z != 0:
            return None
        point = (int(pos.x), int(pos.y))
        cell=self._cells.get(point)
        if cell is not None and cell.crossing_id:
            return self._crossings.get(cell.crossing_id)
        return self._crossings.get(self._crossing_cells.get(point))

    def border_post_at(self,pos:WorldPos):
        cell=self._cells.get((int(pos.x),int(pos.y)))
        if cell is None or not cell.border_post_id:return None
        return self.route_planner.state.border_posts.get(cell.border_post_id) if self.route_planner is not None else None

    def skeleton_for(self, settlement_id: str):
        return self._skeletons.get(str(settlement_id))

    def structure_by_id(self, structure_id: str):
        return self._structures.get(str(structure_id))

    def shell_for_building(self, uid):
        return self._shells.get(uid)

    def shell_at(self,pos:WorldPos):
        if pos.z!=0:return None
        cell=self._cells.get((int(pos.x),int(pos.y)))
        return self._shells.get(cell.structure_id) if cell is not None else None

    def shell_blocks(self,pos:WorldPos) -> bool:
        return self.shell_at(pos) is not None

    def shells_in_bounds(self,left:int,top:int,right:int,bottom:int):
        key=(self.revision,int(left),int(top),int(right),int(bottom))
        existing=getattr(self,'_viewport_shell_snapshot',None)
        if existing is not None and existing[0]==key:
            return existing[1]
        result=tuple(s for _,s in sorted(self._shells.items())
            if s.bounds[0]<=right and s.bounds[2]>=left and s.bounds[1]<=bottom and s.bounds[3]>=top)
        self._viewport_shell_snapshot=(key,result)
        return result

    def field_at(self, pos: WorldPos):
        """A prepared, plantable plot, excluding fences, gates and access roads."""
        cell = self._cells.get((pos.x, pos.y)) if pos.z == 0 else None
        if (cell is None or cell.road_ids or cell.structure_piece_id or cell.fixture_piece_id
                or cell.ground_piece_id != "core:dev43_plowed_soil_piece"):
            return None
        return self._fields.get(cell.parcel_id)

    def frontage_for(self,structure_id:str,door_uid:str="") -> WorldPos | None:
        shell=self._shells.get(str(structure_id))
        if shell is None:return None
        candidates=[]
        for x,y in frontage_candidates(shell, door_uid):
            pos=WorldPos(x,y,0)
            if self.shell_blocks(pos):continue
            cell=self._cells.get((x,y))
            piece=self.registry.settlement_pieces.get(cell.structure_piece_id or cell.fixture_piece_id) if cell else None
            if piece is not None and not piece.passable:continue
            candidates.append((0 if cell is not None and cell.road_ids else 1,y,x,pos))
        return min(candidates,key=lambda r:r[:3])[3] if candidates else None

    def yard_rail_at(self, pos):
        return getattr(self.cell_at(pos), "structure_piece_role", "") == "yard_fence"

    def displace_shell_position(self,pos:WorldPos,is_safe,max_radius:int=12) -> WorldPos | None:
        """Load-only bounded relocation; the caller supplies prepared-cell safety."""
        shell=self.shell_at(pos)
        if shell is None and not self.board_at(pos) and not self.yard_rail_at(pos):return pos
        frontage=self.frontage_for(shell.uid) if shell is not None else None
        if frontage is not None and is_safe(frontage):return frontage
        radius=min(24,max(1,int(max_radius)))
        candidates=[]
        for dy in range(-radius,radius+1):
            for dx in range(-radius,radius+1):
                candidate=pos.moved(dx,dy)
                if not self.shell_blocks(candidate):candidates.append((abs(dx)+abs(dy),candidate.y,candidate.x,candidate))
        for _,_,_,candidate in sorted(candidates,key=lambda r:r[:3]):
            if is_safe(candidate):return candidate
        return None

    def room_by_id(self, room_id: str):
        return self._rooms.get(str(room_id))

    def destination_for(self, structure_id: str, room_id: str = "") -> WorldPos | None:
        """Return a stable passable destination inside one active planned structure."""
        structure = self._structures.get(str(structure_id))
        if structure is None:
            return None
        if str(structure_id) in self._shells:
            return self.frontage_for(structure_id)
        # An open booth has a work surface and a standing area, but no interior.
        stall = getattr(structure, "building_form", "") == "street_stall"
        room = self._rooms.get(str(room_id)) if room_id else None
        if room is None and not stall:
            room = next(
                (
                    row for row in sorted(self._rooms.values(), key=lambda value: value.uid)
                    if row.structure_plan_id == structure.uid
                ),
                None,
            )
        cells = structure.footprint if stall else room.cells if room is not None else ()
        if cells:
            xs=[int(p[0]) for p in cells];ys=[int(p[1]) for p in cells]
            cx=sum(xs)//len(xs);cy=sum(ys)//len(ys)
            candidates=[]
            for x,y in cells:
                pos=WorldPos(int(x),int(y),0)
                if self.passable(pos,True):
                    candidates.append((abs(int(x)-cx)+abs(int(y)-cy),int(y),int(x)))
            if candidates:
                _,y,x=min(candidates)
                return WorldPos(x,y,0)
        if structure.entrance is not None:
            return WorldPos(int(structure.entrance[0]),int(structure.entrance[1]),0)
        if structure.footprint:
            x,y=structure.footprint[0]
            return WorldPos(int(x),int(y),0)
        return None

    def destination_for_function(self, settlement_id: str, functions) -> WorldPos | None:
        skeleton=self._skeletons.get(str(settlement_id))
        if skeleton is None:return None
        from .npc_commerce import market_priority
        wanted=tuple(functions) if not isinstance(functions,str) else (functions,)
        candidates=sorted(
            (s for s in skeleton.structures if not s.destroyed and s.function in wanted),
            # Public exchange, pickup, conversation and theft all use the
            # same hall frontage as market_frontage(). A private booth keeps
            # its own direct destination and is a fallback in an open market.
            key=lambda s: (wanted.index(s.function),
                           market_priority(skeleton, s) if s.function == "market" else (False, s.uid)),
        )
        for structure in candidates:
            rooms=sorted(
                (r for r in skeleton.rooms if r.structure_plan_id==structure.uid),
                key=lambda r:(r.kind,r.uid),
            )
            target=self.destination_for(structure.uid,rooms[0].uid if rooms else "")
            if target is not None:return target
        return None


    def cell_at(self, pos: WorldPos) -> PhysicalizedSettlementCell | None:
        if pos.z != 0:
            return None
        return self._project_cell(self._cells.get((int(pos.x), int(pos.y))))

    def piece_def_at(self, pos: WorldPos):
        cell = self.cell_at(pos)
        if cell is None:
            return None
        piece_id = cell.structure_piece_id or cell.fixture_piece_id
        return self.registry.settlement_pieces.get(piece_id) if piece_id else None

    def door_at(self, pos: WorldPos):
        cell = self.cell_at(pos)
        if cell is None or cell.structure_piece_role not in {"entrance", "interior_door"}:
            return None
        return cell

    def passable(self, pos: WorldPos, world_passable: bool = True) -> bool:
        if self.board_at(pos) or self.shell_blocks(pos):return False
        piece = self.piece_def_at(pos)
        if not world_passable or piece is None:
            return bool(world_passable)
        if not piece.passable:
            return False
        # Raised props on legacy plans can be marked passable. Keep every
        # existing gate, landing and service route open even on such plans.
        if getattr(piece, "category", "") == "decoration" or "light" in getattr(piece, "tags", ()):
            cell = self.cell_at(pos)
            if not cell.road_ids and not any(
                    getattr(self._cells.get((pos.x+dx,pos.y+dy)), "structure_piece_role", "")
                    in {"entrance","yard_gate","field_gate","pen_gate"}
                    for dx,dy in ((0,1),(0,-1),(1,0),(-1,0))):
                return False
        return True

    def plan_piece_passable(self,pos:WorldPos,world_passable:bool=True) -> bool:
        """Legacy fixture placement query, not actor traversal through shells."""
        if self.board_at(pos):return False
        cell=self._cells.get((int(pos.x),int(pos.y))) if pos.z==0 else None
        piece_id=(cell.structure_piece_id or cell.fixture_piece_id) if cell else ""
        piece=self.registry.settlement_pieces.get(piece_id) if piece_id else None
        return bool(world_passable and (piece is None or piece.passable))

    def exposed_wall_faces(self, viewer, radius, observed, clear_face):
        """A grazing ray can see the near face even if it misses the tile centre.

        Only inspect the edge of the original circular sight. A solid cell
        cannot extend visibility to a second wall, a gate or its far side.
        """
        if viewer.z or not self._active_settlement_ids:
            return
        direct = {(x, y) for x, y, _ in observed}
        for y in range(viewer.y-radius, viewer.y+radius+1):
            for x in range(viewer.x-radius, viewer.x+radius+1):
                if (x,y) in direct:
                    continue
                cell = self._cells.get((x,y))
                if not cell or cell.structure_piece_role not in ("town_wall","camp_wall"):
                    continue
                dx, dy = x-viewer.x, y-viewer.y
                if dx*dx + dy*dy > radius*radius:
                    continue
                approaches = []
                if dx:
                    approaches.append((x - (1 if dx > 0 else -1), y))
                if dy:
                    approaches.append((x, y - (1 if dy > 0 else -1)))
                if any(face in direct and clear_face(*face) for face in approaches):
                    yield (x, y, 0)

    def blocks_sight(self, pos: WorldPos) -> bool:
        if self.shell_blocks(pos):return True
        piece = self.piece_def_at(pos)
        return bool(piece and piece.blocks_sight)

    def clears_natural_feature(self, pos: WorldPos) -> bool:
        """Return whether planned civilization owns this cell for nature placement.

        Roads, floors, walls and fixtures always win over deterministic natural
        overlays.  Buildings also reserve a one-cell exterior apron so trees,
        boulders and natural containers cannot seal a doorway, hug a wall, or
        make casing/walking around a property impossible.
        """
        if pos.z != 0:
            return False
        if self.board_at(pos):return True
        x, y = int(pos.x), int(pos.y)
        cell = self._cells.get((x, y))
        if cell is not None and (
            cell.road_ids or cell.ground_piece_id or cell.structure_id
            or cell.structure_piece_id or cell.fixture_piece_id
        ):
            return True
        # Keep only buildings buffered.  Roads already clear their occupied
        # cells; buffering every road would erase too much settlement-edge
        # vegetation.  A one-cell Chebyshev apron is enough for door approach,
        # perimeter movement and casing sightlines.
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nearby = self._cells.get((x + dx, y + dy))
                if nearby is not None and (nearby.structure_id or nearby.structure_piece_role == "yard_gate"):
                    return True
        return False

    def glyph_at(self, pos: WorldPos) -> str | None:
        shell=self.shell_at(pos)
        if shell is not None:return "+" if (pos.x,pos.y) in shell.entrances or (pos.x,pos.y)==shell.entrance else "#"
        cell = self.cell_at(pos)
        if cell is None:
            return None
        for piece_id in (cell.structure_piece_id, cell.fixture_piece_id, cell.ground_piece_id):
            piece = self.registry.settlement_pieces.get(piece_id)
            if piece is not None:
                return piece.glyph
        return None

    def room_at(self, pos: WorldPos) -> dict | None:
        cell = self.cell_at(pos)
        if cell is None or not cell.room_id:
            return None
        room = self._rooms.get(cell.room_id)
        if room is None:
            return None
        fixture_names = []
        for raw_cell in self._cells.values():
            c=self._project_cell(raw_cell)
            if c.room_id != room.uid or not c.fixture_piece_id:
                continue
            definition = self.registry.settlement_pieces.get(c.fixture_piece_id)
            if definition is not None:
                fixture_names.append(definition.name)
        return {
            "enclosed": bool(room.enclosed),
            "sheltered": bool(room.sheltered),
            "roof_percent": int(room.roof_percent),
            "area": int(room.area),
            "doors": len(room.doorway_cells),
            "beds": 1 if room.kind == "bedroom" else 0,
            "stations": sorted(set(fixture_names)),
            "classification": str(room.kind),
            "room_id": room.uid,
            "structure_id": room.structure_plan_id,
            "settlement_id": cell.settlement_id,
        }

    def structure_at(self, pos: WorldPos):
        cell = self.cell_at(pos)
        if cell is None or not cell.structure_id:
            return None
        return self._structures.get(cell.structure_id)
