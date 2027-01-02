"""Exact, bounded cartographic read model. Never generates or realizes the world.

Source precedence is identical to local tiles: loaded chunk > persisted base
plus saved deltas. Dirty edits win. Missing base remains unknown, not a guessed
biome. Only discovered cells admit terrain and weather samples.
"""
from dataclasses import dataclass, field
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey, WorldPos, split_world
from worldseed.systems.state import pos_key
from worldseed.world.region_blocks import REGION_SIZE, region_coords
from .atlas_frontier import field_reports, political_survey


@dataclass(frozen=True)
class AtlasMarker:
    uid: str
    kind: str
    name: str
    x: int
    y: int
    z: int = 0
    detail: str = ''


@dataclass
class AtlasSnapshot:
    left: int
    top: int
    span: int
    chunks: dict = field(default_factory=dict)
    markers: tuple = ()
    height: int = 0
    features: dict = field(default_factory=dict)
    influence: dict = field(default_factory=dict)
    search_areas: list = field(default_factory=list)

    def influence_at(self, x, y):
        if self.terrain_at(x,y) is not None:
            return self.influence.get(region_coords(x,y))

    def features_at(self, x, y, detailed=False):
        rows = self.features.get((x,y), ())
        return rows if detailed else tuple(
            r for r in rows if r.kind not in ('tree','resource','animal'))

    def __post_init__(self):
        if not self.height:
            self.height = self.span

    def cells(self):
        """Yield only admitted, prepared surface cells in this rectangle."""
        for key, values in self.chunks.items():
            for i, tid in enumerate(values):
                if tid is None:
                    continue
                x = key.x * CHUNK_SIZE + i % CHUNK_SIZE
                y = key.y * CHUNK_SIZE + i // CHUNK_SIZE
                if self.contains(x,y):
                    yield x,y,tid

    def contains(self, x, y):
        return self.left <= x < self.left+self.span and self.top <= y < self.top+self.height

    def terrain_at(self, x, y):
        if not self.contains(x, y):
            return None
        key, lx, ly = split_world(WorldPos(x, y, 0))
        values = self.chunks.get(key)
        return values[ly*CHUNK_SIZE+lx] if values else None


def _discovered_cells_in_view(sim, view: AtlasSnapshot):
    """Group only actually discovered surface cells by chunk.

    Simulation keeps a runtime per-chunk discovery index, so atlas panning cost
    grows with chunks in the requested view rather than with the entire lifetime
    exploration history.
    """
    grouped={}
    indexed=getattr(sim,'discovered_surface_cells_by_chunk',None)
    if indexed is not None:
        min_cx,max_cx=view.left//CHUNK_SIZE,(view.left+view.span-1)//CHUNK_SIZE
        min_cy,max_cy=view.top//CHUNK_SIZE,(view.top+view.height-1)//CHUNK_SIZE
        for cy in range(min_cy,max_cy+1):
            for cx in range(min_cx,max_cx+1):
                indices=indexed.get((cx,cy))
                if indices:
                    grouped[ChunkKey(cx,cy,0)]=set(indices)
    else:
        for token in sim.discovered_tiles_set:
            try:x,y,z=map(int,token.split(','))
            except (ValueError,TypeError,AttributeError):continue
            if z!=0 or not view.contains(x,y):continue
            key,lx,ly=split_world(WorldPos(x,y,0))
            grouped.setdefault(key,set()).add(ly*CHUNK_SIZE+lx)
    p=sim.player_pos
    if p.z==0 and view.contains(p.x,p.y):
        key,lx,ly=split_world(p);grouped.setdefault(key,set()).add(ly*CHUNK_SIZE+lx)
    return grouped


def _stored_surface_chunk(world, key):
    """Read the persisted base under the same version contract as local terrain."""
    chunk = world.cache.peek(key)
    if chunk is not None:
        return [world.registry.terrain_id(i) for i in chunk.terrain]

    contract = getattr(world, '_surface_cache_contract', lambda _k: None)(key)
    if contract is not None:
        loader = getattr(world.delta_source, 'load_generated_surface_chunk', None)
        base = loader(key, *contract) if callable(loader) else None
        if base is not None:
            return list(base)

    loader = getattr(world.delta_source, 'load_generated_chunk', None)
    base = loader(key, world.generator.version) if callable(loader) else None
    return list(base) if base is not None else None


def read_atlas(sim, center=None, span=512, *, height=None):
    """Exact bounded map of discovered cells only; never generates terrain.

    Local tiles and atlas pixels now share the same versioned surface-cache
    authority. Panning cost scales with explored cells in view rather than with
    every chunk of an entire discovered 512-cell region.
    """
    span = max(16, min(2048, int(span)))
    height = span if height is None else max(1, min(2048, int(height)))
    cx, cy = center or (sim.player_pos.x, sim.player_pos.y)
    view = AtlasSnapshot(int(cx)-span//2, int(cy)-height//2, span, height=height)
    world = sim.world
    discovered = _discovered_cells_in_view(sim, view)

    for key, indices in discovered.items():
        base = _stored_surface_chunk(world, key)
        if base is None or len(base) != CHUNK_SIZE*CHUNK_SIZE:
            continue
        values = [None]*(CHUNK_SIZE*CHUNK_SIZE)
        for i in indices:
            values[i]=base[i]
        deltas=world.delta_source.load_chunk_deltas(key)
        for (lx,ly),tid in deltas.items():
            idx=ly*CHUNK_SIZE+lx
            if idx in indices:
                values[idx]=tid
        view.chunks[key]=values

    for pos, tid in world.dirty_tiles.items():
        key, lx, ly = split_world(pos)
        if pos.z == 0 and key in view.chunks:
            idx=ly*CHUNK_SIZE+lx
            if idx in discovered.get(key,()):
                view.chunks[key][idx] = tid

    from worldseed.systems.place_knowledge import describe, reported_point
    view.influence = political_survey(sim, view)
    markers = list(field_reports(sim, view))
    reports = getattr(sim.state, "place_reports", {})
    visited = set(getattr(sim.state, "visited_settlements", ()))
    known_towns = set(getattr(sim.state, "discovered_settlements", ()))
    minute = getattr(sim.state, "clock_minute", 0)
    for uid, row in reports.items():
        if row["kind"] != "rumor" or uid in visited or uid in known_towns:
            continue
        if view.contains(row["x"], row["y"]) and uid in sim.state.settlements:
            markers.append(AtlasMarker(uid, "rumor", sim.state.settlements[uid].name,
                                       row["x"], row["y"], detail=describe(row, minute)))
    for town in sim.known_settlements():
        if town.uid in known_towns and town.uid not in visited:
            # Earlier saves have names without a source or precision. Retain
            # the name and a coarse location. A sighting supersedes the report.
            row = reports.get(town.uid)
            x, y = (row["x"], row["y"]) if row else reported_point(town, "directions")
            if view.contains(x, y):
                kind = row["kind"] if row else "directions"
                detail = describe(row, minute) if row else "Known by report · Approximate location"
                markers.append(AtlasMarker(town.uid, kind, town.name, x, y, detail=detail))
            continue
        if view.contains(town.x, town.y):
            # Presentation size class, not a new settlement authority.
            kind = 'city' if town.population >= 1000 else 'village'
            town_rx=int(getattr(town,'region_x',town.x//REGION_SIZE));town_ry=int(getattr(town,'region_y',town.y//REGION_SIZE))
            intel=getattr(sim.state,'learned_regions',{}).get(f'{town_rx},{town_ry}',{})
            faction=sim.state.factions.get(str(intel.get('faction_id',''))) if intel else None
            detail=f'Visited · {kind.title()} | population {town.population}'
            if intel:
                detail+=f' | faction {faction.name if faction else "unclaimed"}'
                resources=', '.join(str(v) for v in intel.get('resources',())[:4])
                if resources:detail+=f' | regional goods {resources}'
            else:detail+=' | faction and regional resources not learned'
            markers.append(AtlasMarker(town.uid, kind, town.name, town.x, town.y,detail=detail))
    learned_regions=getattr(sim.state,'learned_regions',{})
    known_monuments={uid for row in learned_regions.values() for uid in row.get('monument_uids',())}
    for monument in getattr(sim.state,'claim_monuments',{}).values():
        if monument.placement_pending:continue
        if 'player' not in monument.discovered_by and monument.uid not in known_monuments:continue
        if not view.contains(monument.x,monument.y):continue
        token=f'{monument.region_x},{monument.region_y}';intel=learned_regions.get(token,{})
        faction=sim.state.factions.get(monument.controller_faction_id) if intel else None
        resources=', '.join(str(v) for v in intel.get('resources',())[:5]) or 'not learned'
        capture=('Remain near the monument with greater faction strength than its defenders; daily control progress reaches 100%.' if monument.integrity>0 else 'Repair the ruined monument before it can be captured.')
        owner=faction.name if faction else ('unclaimed' if intel else 'not learned')
        detail=(f'Claim region {token} | owner {owner} | '
                f'resources {resources} | integrity {monument.integrity}% | capture: {capture}')
        markers.append(AtlasMarker(monument.uid,monument.monument_type,monument.monument_type.replace('_',' ').title(),monument.x,monument.y,detail=detail))
    for uid in sorted(sim.known_site_ids()):
        site = sim.state.dungeon_sites.get(uid)
        if site is None:
            continue
        x, y = site.chunk_x*CHUNK_SIZE+CHUNK_SIZE//2, site.chunk_y*CHUNK_SIZE+CHUNK_SIZE//2
        if view.contains(x, y):
            info = world.generator.sites.info(ChunkKey(site.chunk_x, site.chunk_y, site.z))
            kind = info.site_type if info else 'fortress'
            markers.append(AtlasMarker(uid, kind, site.name, x, y, site.z,
                f'Known site | depth {site.z} | approximate chunk center'))
    # Owned structures remain known. Other camps are only a last-seen
    # impression, including on a previously explored but now unseen cell.
    camp_cells = set()
    structures = sim.state.structures
    if hasattr(structures, 'near_rect'):
        local = structures.near_rect(view.left,view.top,view.left+span-1,view.top+height-1,0)
        candidates = ((pos_key(s.x,s.y,s.z),s) for s in local)
    else:
        candidates = structures.items()
    for key, structure in sorted(candidates,key=lambda row:row[0]):
        if (structure.owner != 'player' or structure.z != 0
                or structure.condition <= 0 or not view.contains(structure.x, structure.y)):
            continue
        definition = world.registry.structures.get(structure.structure_id)
        if not definition or not (structure.structure_id == 'core:campfire' or 'shelter' in definition.tags):
            continue
        cluster = (structure.x//8, structure.y//8)
        if cluster in camp_cells:
            continue
        camp_cells.add(cluster)
        markers.append(AtlasMarker('camp:'+str(key), 'camp', definition.name, structure.x, structure.y,
                                   detail='Known camp structure'))
    for key, indices in discovered.items():
        for index in indices:
            x, y = key.x*CHUNK_SIZE+index%CHUNK_SIZE, key.y*CHUNK_SIZE+index//CHUNK_SIZE
            if view.terrain_at(x, y) == 'core:cave_mouth':
                token=f'{x},{y},0'
                markers.append(AtlasMarker('cave:'+token, 'cave', 'Cave entrance', x, y, detail='Observed surface entrance'))
    from .atlas_features import read_features
    read_features(sim, view)
    buildings = {}
    boards = {}
    postings = {}
    physical = getattr(sim,"settlement_physicalization",None)
    lookup = getattr(physical,"cell_at",None)
    from worldseed.systems.workplace_hiring import posted
    for points,title in (("board_points","Mission board"),("bounty_points","Bounty board")):
        for point in getattr(physical,points,{}).values():
            if view.terrain_at(point.x,point.y) is not None:
                boards[point.x,point.y] = title
    for (x,y),features in view.features.items():
        for item in features:
            if item.kind == "board":
                if item.group:
                    postings.setdefault(item.group, (x,y,item.label))
                else:
                    boards.setdefault((x,y), item.label)
            if item.kind == "door" and lookup and not any(f.kind=='board' for f in features):
                cell = lookup(WorldPos(x,y,0))
                if (cell and cell.structure_id and (site:=physical.structure_by_id(cell.structure_id))
                        and site.entrance == (x,y) and posted(sim.state,site)):
                    boards[x,y] = "Job board · "+item.label
            if item.kind in ("house", "door") and item.group:
                # Never use a live entrance for an unseen door. Prefer the
                # observed door to an observed wall of the same building.
                rank = (item.kind != "door", y, x, item.label)
                buildings[item.group] = min(buildings.get(item.group, rank), rank)
        camp = next((item for item in features if item.kind=='camp'), None)
        cluster = (x//8,y//8)
        if camp and cluster not in camp_cells:
            camp_cells.add(cluster)
            markers.append(AtlasMarker(f'camp:{x},{y},0','camp',camp.label,x,y,detail='Last observed camp'))
    for group,(x,y,name) in postings.items():
        markers.append(AtlasMarker(group, "board", name, x,y, detail="Observed job board"))
    for (x,y),name in boards.items():
        markers.append(AtlasMarker(f"board:{x},{y}", "board", name, x,y, detail="Observed notice board"))
    reported = set()
    for record in reversed(getattr(sim.state, "conversation_notes", ())):
        if pin := record.get("landmark"):
            title,x,y = pin
            if view.contains(x,y) and (x,y) not in reported:
                reported.add((x,y))
                markers.append(AtlasMarker(f"report:{x},{y}", "landmark", title, x,y,
                               detail=f"Directions from {record['name']} · Day {record['minute']//1440+1}"))
    for group, (wall, y, x, title) in buildings.items():
        if (x,y) not in reported:
            markers.append(AtlasMarker("building:"+group, "landmark", title, x,y,
                           detail="Observed building" if wall else "Observed entrance"))
    journal = getattr(sim.state, 'field_journal', None)
    for note in journal.notes if journal else ():
        point = note['point']
        if point and view.terrain_at(*point) is not None:
            markers.append(AtlasMarker(note['uid'], 'note', note['title'], *point, detail=note['text']))
    view.markers = tuple(sorted(markers, key=lambda m: (m.kind, m.name, m.uid)))
    return view
