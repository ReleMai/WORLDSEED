"""Bind active settlement representatives to persistent physical plans.

The simulation ledger owns people and occupations. The settlement plan owns
physical homes, rooms, parcels and workplaces. This module only binds those
existing authorities together; it does not create a second population or a
second economy.
"""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.state import CreatureState
from worldseed.systems.npc_equipment import NPCEquipmentSystem
from worldseed.systems.workshops import supports_work_role


@dataclass(frozen=True, slots=True)
class SettlementBindingStats:
    settlement_id: str
    npcs: int = 0
    homes_bound: int = 0
    workplaces_bound: int = 0
    repositioned: int = 0
    homeless: int = 0


class SettlementPopulationBinder:
    """Deterministically bind realized NPC representatives to plan IDs."""

    WORK_FUNCTIONS = {
        "farmer": ("barn", "mill", "farm_field"),
        "herder": ("animal_pen", "barn"),
        "miner": ("mine_site", "smithy"),
        "smith": ("smithy",),
        "coal_man": ("smithy",),
        "lumberjack": ("logging_camp", "workshop"),
        "carpenter": ("workshop", "logging_camp", "shipyard"),
        "sailor": ("dock",),
        "dock_porter": ("dock",),
        "cook": ("inn", "residence", "bakery"),
        "miller": ("mill",),
        "baker": ("bakery",),
        "butcher": ("butcher",),
        "fisher": ("fishery",),
        "weaver": ("weavery",),
        "tanner": ("tannery",),
        "brewer": ("brewery",),
        "potter": ("pottery",),
        "mason": ("mason_yard",),
        "merchant": ("market",),
        "hunter": ("logging_camp", "butcher"),
        "healer": ("clinic",),
        "guard": ("watchhouse",),
        "scholar": ("archive", "school"),
        "priest": ("shrine",),
    }

    def __init__(self, state, registry, seed: bytes, physicalization):
        self.state = state
        self.registry = registry
        self.seed = seed or b""
        self.physicalization = physicalization
        self.equipment = NPCEquipmentSystem(state, registry)
        # Binding may move several residents at once. Keep the simulation's
        # transient locator current within the existing resident loop.
        self.npc_index = None
        self.outdoor_player = None
        self.active_pens = {}

    @staticmethod
    def _rooms_for(skeleton, structure_id: str):
        return sorted(
            (room for room in skeleton.rooms if room.structure_plan_id == structure_id),
            key=lambda room: (room.kind, room.uid),
        )

    @staticmethod
    def _parcel_for_structure(skeleton, structure_id: str):
        return next(
            (parcel for parcel in skeleton.parcels if structure_id in parcel.structure_ids),
            None,
        )

    def _home_room(self, skeleton, structure):
        rooms = self._rooms_for(skeleton, structure.uid)
        if not rooms:
            return None
        return next((room for room in rooms if room.kind == "bedroom"), rooms[0])

    @classmethod
    def work_room(cls, skeleton, structure):
        rooms = cls._rooms_for(skeleton, structure.uid)
        if not rooms:
            return None
        preferred = {
            "smithy": ("smithy", "workshop", "storage"),
            "workshop": ("workshop", "storage"),
            "mill": ("workshop", "storage"),
            "fishery": ("workshop", "storage"),
            "barn": ("storage", "workshop"),
            "bakery": ("workshop", "storage", "room"),
            "butcher": ("workshop", "storage", "room"),
            "weavery": ("workshop", "storage", "room"),
            "tannery": ("workshop", "storage", "room"),
            "pottery": ("workshop", "storage", "room"),
            "brewery": ("workshop", "storage", "room"),
            "mason_yard": ("workshop", "storage", "room"),
            "market": ("shop", "room"),
            "clinic": ("clinic", "storage", "room"),
            "watchhouse": ("watch", "room"),
            "shrine": ("sanctuary", "room"),
            "archive": ("study", "storage", "room"),
            "school": ("study", "room"),
        }.get(structure.function, ("workshop", "storage", "room"))
        for kind in preferred:
            found = next((room for room in rooms if room.kind == kind), None)
            if found is not None:
                return found
        return rooms[0]

    def _bed_fixture(self, placements, room) -> str:
        if room is None:
            return ""
        for fixture_id in sorted(room.fixture_ids):
            placement = placements.get(fixture_id)
            if placement is None:
                continue
            definition = self.registry.settlement_pieces.get(placement.piece_id)
            if definition is not None and "bed" in definition.tags:
                return placement.uid
        return ""

    def _ranked(self, npc_uid: str, candidates, domain: str):
        return sorted(
            candidates,
            key=lambda row: (
                -int(hash_u64(self.seed, domain, npc_uid, row.uid)),
                row.uid,
            ),
        )

    def _structure_has_role(self,site_pieces,structure_uid:str,occupation:str)->bool:
        for piece in site_pieces.get(str(structure_uid), ()):
            definition=self.registry.settlement_pieces.get(piece.piece_id)
            if definition is not None and supports_work_role(definition, occupation):
                return True
        return False

    def _spawn_in_room(self, npc_uid: str, room, occupied: set[tuple[int, int]], *, landings=None) -> tuple[int, int] | None:
        if room is None:
            return None
        frontage_lookup=getattr(self.physicalization,"frontage_for",None)
        frontage=frontage_lookup(room.structure_plan_id) if callable(frontage_lookup) else None
        if frontage is not None:
            # A household's room/bed IDs still bind its residents, but their
            # exterior bodies must wait outside the solid portal footprint.
            options=[frontage]+[frontage.moved(dx,dy) for dx,dy in ((-1,0),(1,0),(0,-1),(0,1))]
            # A resident waiting directly on the landing can trap another
            # household member indoors. Prefer an open, adjacent surveyed
            # street cell outside the neighboring doorways.
            if landings is not None:
                for p in options[1:]:
                    if ((p.x, p.y) not in occupied and (p.x, p.y) not in landings
                            and getattr(self.physicalization.cell_at(p), "road_ids", ())
                            and self.physicalization.passable(p, True)):
                        return p.x, p.y
            candidates=[(int((p.x,p.y) in occupied),abs(p.x-frontage.x)+abs(p.y-frontage.y),p.y,p.x)
                        for p in options if self.physicalization.passable(p,True)]
            if candidates:
                _,_,y,x=min(candidates)
                return x,y
        candidates = []
        for x, y in room.cells:
            pos = WorldPos(int(x), int(y), 0)
            if not self.physicalization.passable(pos, True):
                continue
            collision = 1 if (int(x), int(y)) in occupied else 0
            score = int(hash_u64(self.seed, "npc-home-cell", npc_uid, int(x), int(y)))
            candidates.append((collision, -score, int(y), int(x)))
        if not candidates:
            return None
        _, _, y, x = min(candidates)
        return x, y

    def _common_spawn(self, skeleton, npc_uid: str, occupied: set[tuple[int, int]]) -> tuple[int, int]:
        candidates = []
        for x, y in skeleton.plan.common_cells:
            pos = WorldPos(int(x), int(y), 0)
            if not self.physicalization.passable(pos, True):
                continue
            collision = 1 if (int(x), int(y)) in occupied else 0
            score = int(hash_u64(self.seed, "npc-common-cell", npc_uid, int(x), int(y)))
            candidates.append((collision, -score, int(y), int(x)))
        if candidates:
            _, _, y, x = min(candidates)
            return x, y
        return int(skeleton.plan.anchor_x), int(skeleton.plan.anchor_y)

    def bind_settlement(self, settlement, *, reposition_unbound: bool = True, activation=False) -> SettlementBindingStats:
        skeleton = self.physicalization.skeleton_for(settlement.uid)
        if skeleton is None:
            return SettlementBindingStats(str(settlement.uid))

        representatives = sorted(
            (
                npc for npc in self.state.npcs.values()
                if npc.alive and npc.settlement_id == settlement.uid and not npc.uid.startswith("office:")
            ),
            key=lambda npc: npc.uid,
        )
        if getattr(getattr(skeleton, "plan", None), "culture_style", "") == "dune_court":
            for person in representatives:
                if person.occupation in {"guard", "warden", "scout", "general"}:
                    person.backstory["dune_mail"] = "yes"
        from .inn_staff import hire
        hire(skeleton, representatives)
        from . import potters
        potters.staff(settlement, skeleton, representatives, self.seed)
        homes = sorted(
            (
                structure for structure in skeleton.structures
                if not structure.destroyed and structure.function in {"residence", "inn", "barracks", "outskirt_camp"}
            ),
            key=lambda structure: structure.uid,
        )
        structures = {structure.uid: structure for structure in skeleton.structures}
        valid_homes = {structure.uid for structure in homes}
        # A capital has thousands of placements. Index one active skeleton
        # once per binding pass instead of walking it for every resident.
        placements = {}
        site_pieces = {}
        for piece in skeleton.pieces:
            placements[piece.uid] = piece
            site_pieces.setdefault(piece.structure_plan_id, []).append(piece)
        district_jobs = {}
        if getattr(getattr(skeleton, "plan", None), "version", 0) >= 13:
            for site in structures.values():
                if not site.destroyed and site.entrance:
                    district_jobs.setdefault(site.function, site.entrance)

        # V21 streets give new arrivals room to wait beside the south door.
        # Older plans retain their exact spawn preference.
        landings = None
        if getattr(getattr(skeleton, "plan", None), "version", 0) >= 21:
            landings = {(s.entrance[0], s.entrance[1]+1) for s in structures.values()
                        if s.enclosed and not s.destroyed and s.entrance}

        # Preserve already-valid bindings from saves and reserve those homes.
        home_load = {uid: 0 for uid in valid_homes}
        for npc in representatives:
            if npc.home_id in home_load:
                home_load[npc.home_id] += 1

        # A dormitory is a shared property, not a separate bed for every
        # guard. Use vacant municipal homes before sharing its last fixture.
        # Keep active deliveries and player property attached to their address.
        rooms_by_home = dict.fromkeys(valid_homes)
        for room in sorted(skeleton.rooms, key=lambda r: (r.kind != "bedroom", r.kind, r.uid)):
            if room.structure_plan_id in rooms_by_home and rooms_by_home[room.structure_plan_id] is None:
                rooms_by_home[room.structure_plan_id] = room
        beds = {uid: self._bed_fixture(placements, room) for uid, room in rooms_by_home.items()}
        vacant = set()
        available = []
        for home in homes:
            prop = self.state.properties.get(home.uid)
            if prop and prop.leased_until > self.state.clock_minute:
                continue
            if "player" in (settlement.property_owners.get(home.uid), getattr(home, "owner_uid", ""),
                             getattr(prop, "owner_uid", "")):
                continue
            available.append(home)
            if home.function != "residence" or not beds[home.uid] or home_load[home.uid]:
                continue
            if (settlement.property_owners.get(home.uid, "") in {"", settlement.uid}
                    and getattr(home, "owner_uid", "") in {"", settlement.uid}
                    and (not prop or (prop.owner_uid in {"", settlement.uid}
                                     and not prop.occupants and prop.condition > 20))):
                vacant.add(home.uid)
        moves = {}
        for home in available:
            if not vacant or home.function not in {"barracks", "inn", "outskirt_camp"} or home_load[home.uid] <= 1:
                continue
            residents = [n for n in representatives if n.home_id == home.uid]
            def committed(n):
                # An unstarted walk for a meal reserves no food. It can be
                # replanned at the new address before any item changes hands.
                if (len(n.tasks) == 2 and n.tasks[0].get("kind") == "move"
                        and n.tasks[1].get("action") == "household_take_food"
                        and n.uid not in self.state.interior_actors):
                    return False
                return any(t.get(k) for t in n.tasks for k in
                           ("dock_ship", "storage_task", "delivery_uid", "shipment_uid", "container_uid", "door_answer_uid"))
            # Keep any resident with a transfer in progress, otherwise retain
            # the first regular sleeper. A rebind never teleports anyone.
            residents.sort(key=lambda n: (not committed(n), n.uid not in self.state.interior_actors, n.uid))
            for resident in residents[1:]:
                if not vacant or committed(resident):
                    continue
                job = structures.get(resident.workplace_id)
                anchor = getattr(job, "entrance", None) or home.entrance
                def distance(uid):
                    point = structures[uid].entrance
                    return abs(point[0]-anchor[0])+abs(point[1]-anchor[1]) if point and anchor else 0
                address = min(vacant, key=lambda uid: (distance(uid), uid))
                moves[resident.uid] = address
                vacant.remove(address)
                home_load[home.uid] -= 1
                home_load[address] += 1

        occupied = {
            (int(npc.x), int(npc.y))
            for npc in representatives
            if npc.uid not in getattr(self.state,"interior_actors",{})
        }
        player = self.outdoor_player() if self.outdoor_player else None
        if player and not player.z:
            occupied.add((player.x, player.y))
        seen_positions=set()
        homes_bound = workplaces_bound = repositioned = homeless = 0

        from worldseed.systems.party import reserved
        if activation and getattr(skeleton.plan, "version", 0) >= 18:
            from .guilds import appoint_founders, place_merchants
            appoint_founders(settlement, (n for n in representatives if not n.outfitted), self.seed)
            place_merchants(settlement, representatives, skeleton.structures)
        for npc in representatives:
            reposition = (reposition_unbound and not any(t.get("dock_ship") for t in npc.tasks)
                          and npc.uid not in getattr(self.state, "interior_actors", {})
                          and not reserved(self.state, npc.uid, self.state.clock_minute))
            had_valid_home = npc.home_id in valid_homes
            if npc.uid in moves:
                npc.home_id = moves[npc.uid]
                if len(npc.tasks) == 2 and npc.tasks[1].get("action") == "household_take_food":
                    npc.tasks.clear()
            home = structures.get(npc.home_id) if had_valid_home else None
            if home is None and available:
                preferred = (
                    [row for row in available if row.function == "barracks"] if npc.occupation == "guard"
                    else [row for row in available if row.function == "residence"]
                )
                ranked = self._ranked(npc.uid, preferred or available, "npc-home-structure")
                # Only new bindings favor homes near the trade's actual door.
                # The seeded order still breaks ties between similar commutes.
                preferences = self.WORK_FUNCTIONS.get(npc.occupation, ())
                job = next((district_jobs[f] for f in preferences if f in district_jobs), None)
                if job:
                    ranked.sort(key=lambda home: (
                        (abs(home.entrance[0]-job[0]) + abs(home.entrance[1]-job[1])) // 8
                        if home.entrance else 1000))
                # Prefer an unused physical home. If every home is occupied,
                # share the least-loaded one rather than inventing a fake ID.
                unused = [row for row in ranked if home_load.get(row.uid, 0) == 0]
                if not unused and vacant:
                    unused = [row for row in self._ranked(npc.uid, homes, "npc-home-structure") if row.uid in vacant]
                if unused:
                    home = unused[0]
                else:
                    home = min(
                        ranked,
                        key=lambda row: (
                            home_load.get(row.uid, 0),
                            -int(hash_u64(self.seed, "npc-home-share", npc.uid, row.uid)),
                            row.uid,
                        ),
                    )
                npc.home_id = home.uid
                vacant.discard(home.uid)
                home_load[home.uid] = home_load.get(home.uid, 0) + 1

            if home is not None:
                homes_bound += 1
                home_room = rooms_by_home[home.uid]
                npc.home_room_id = home_room.uid if home_room is not None else ""
                npc.bed_fixture_id = beds[home.uid]
                # A physical property claim uses the same stable structure ID
                # as the settlement plan. Parcel membership remains discoverable
                # from the skeleton and is not a second ownership identifier.
                # Inns, barracks and camps are shared lodging, not private
                # property silently granted to their occupants.
                if home.function == "residence":
                    npc.property_id = home.uid
                    settlement.property_owners.setdefault(home.uid, npc.uid)
                else:
                    npc.property_id = ""
                if reposition and not had_valid_home:
                    from worldseed.systems.town_arrivals import first_shift
                    # Only town activation stages an existing crew on duty.
                    # Ordinary binding gives a new resident a home landing.
                    post = first_shift(self,npc,settlement,occupied) if activation else None
                    target = post or self._spawn_in_room(
                        npc.uid, home_room, occupied, landings=landings)
                    if target is None and home.entrance is not None:
                        entrance=WorldPos(int(home.entrance[0]),int(home.entrance[1]),0)
                        if self.physicalization.passable(entrance,True):
                            target = (entrance.x,entrance.y)
                    if target is None:
                        target = self._common_spawn(skeleton, npc.uid, occupied)
                    npc.x, npc.y, npc.z = target[0], target[1], 0
                    npc.tasks = []
                    if activation and getattr(skeleton.plan, "version", 0) >= 19:
                        from .town_arrivals import settle_in
                        settle_in(npc, self.seed, self.state.clock_minute, len(representatives))
                    occupied.add(target)
                    repositioned += 1
                elif reposition:
                    # Legacy exterior anchors in a now-solid shell are moved
                    # only during activation, never by render or inspection.
                    current=WorldPos(int(npc.x),int(npc.y),int(npc.z))
                    shell_blocks=getattr(self.physicalization,"shell_blocks",None)
                    rescue=getattr(self.physicalization,"displace_shell_position",None)
                    board_at=getattr(self.physicalization,"board_at",None)
                    rail = getattr(self.physicalization,"yard_rail_at",None)
                    if ((callable(shell_blocks) and shell_blocks(current)) or (board_at and board_at(current))
                            or (rail and rail(current))) and callable(rescue):
                        target=rescue(current,lambda p:self.physicalization.passable(p,True) and (p.x,p.y) not in occupied,max_radius=12)
                        if target is not None:
                            occupied.discard((npc.x,npc.y))
                            npc.x,npc.y,npc.z=target.x,target.y,target.z
                            npc.fx=npc.fy=0.5
                            for task in npc.tasks:
                                task.pop("_local_path",None)
                                task.pop("_local_path_goal",None)
                            occupied.add((npc.x,npc.y))
                            repositioned+=1
            else:
                npc.home_id = ""
                npc.home_room_id = ""
                npc.bed_fixture_id = ""
                npc.property_id = ""
                homeless += 1
                if reposition:
                    target = self._common_spawn(skeleton, npc.uid, occupied)
                    npc.x, npc.y, npc.z = target[0], target[1], 0
                    npc.tasks = []
                    occupied.add(target)
                    repositioned += 1

            if reposition:
                # Old saves and initial settlement generation can contain
                # multiple actors on one exterior tile. Rehome only the later
                # conflicting actor onto an unoccupied prepared spawn, never
                # silently destroy or hide an NPC during rendering.
                current=(int(npc.x),int(npc.y))
                if current in seen_positions:
                    destination=self._common_spawn(skeleton,npc.uid,occupied)
                    if destination not in occupied:
                        npc.x,npc.y,npc.z=destination[0],destination[1],0
                        npc.fx=npc.fy=0.5
                        for task in npc.tasks:
                            task.pop("_local_path",None)
                            task.pop("_local_path_goal",None)
                        repositioned+=1
                        current=destination
                seen_positions.add(current)
                occupied.add(current)

            preferences = ("inn",) if npc.occupation == "innkeeper" else self.WORK_FUNCTIONS.get(npc.occupation, ())
            workplace_candidates = [
                structure for structure in skeleton.structures
                if not structure.destroyed and structure.function in preferences
            ]
            if npc.occupation == "cook":
                # Older saves could bind a cook to a water barrel. Keep a
                # working station where possible, otherwise use a real kitchen.
                kitchens = [row for row in workplace_candidates
                            if self._structure_has_role(site_pieces,row.uid,npc.occupation)]
                if kitchens and not any(t.get("reservation_uid") or t.get("storage_task")
                                        for t in npc.tasks):
                    workplace_candidates = kitchens
            if npc.occupation == "coal_man":
                workplace_candidates = [row for row in workplace_candidates
                                        if self._structure_has_role(site_pieces,row.uid,npc.occupation)]
            if npc.occupation == "carpenter":
                workplace_candidates = [row for row in workplace_candidates
                                        if row.function != "logging_camp"
                                        or self._structure_has_role(site_pieces,row.uid,npc.occupation)]
            if npc.occupation == "farmer" and any(row.function == "barn" for row in workplace_candidates):
                # Fields have no room-backed stores. Bind employment to the real
                # farm barn; the profession still works the plan's crop parcels.
                workplace_candidates = [row for row in workplace_candidates if row.function == "barn"]
            if npc.workplace_id not in {row.uid for row in workplace_candidates}:
                npc.workplace_id = ""
                npc.work_room_id = ""
            if not npc.workplace_id and workplace_candidates:
                # Preference order is semantic: exact physical extraction sites
                # precede legacy fallback workshops. Hashing breaks ties only
                # between equivalent structures.
                ranked=sorted(
                    workplace_candidates,
                    key=lambda row:(
                        preferences.index(row.function),
                        -int(hash_u64(self.seed,"npc-workplace-structure",npc.uid,row.uid)),
                        row.uid,
                    ),
                )
                role_ready=[row for row in ranked if self._structure_has_role(site_pieces,row.uid,npc.occupation)]
                workplace=(role_ready or ranked)[0]
                npc.workplace_id = workplace.uid
            workplace = structures.get(npc.workplace_id)
            if workplace is not None and workplace.function in preferences:
                work_room = self.work_room(skeleton, workplace)
                npc.work_room_id = work_room.uid if work_room is not None else ""
                workplaces_bound += 1
            elif not preferences:
                npc.workplace_id = ""
                npc.work_room_id = ""
            if self.npc_index is not None:
                self.npc_index(npc)

        new_merchants = []
        if activation and getattr(skeleton.plan, "version", 0) >= 18:
            new_merchants = [n for n in representatives if not n.outfitted
                             and n.occupation == "merchant" and n.age >= 16]
        self.equipment.provision_settlement(settlement, representatives, activation=activation)
        if new_merchants:
            from .merchant_counters import opening_pack
            for n in new_merchants:
                opening_pack(self.equipment.goods, settlement, n, self.seed)
        return SettlementBindingStats(
            str(settlement.uid),
            npcs=len(representatives),
            homes_bound=homes_bound,
            workplaces_bound=workplaces_bound,
            repositioned=repositioned,
            homeless=homeless,
        )

    def reconcile_active(self, settlements) -> None:
        """Derive compatibility summaries from authoritative physical plans."""
        self.active_pens.clear()
        self.physicalization.watch_posts = {}
        self.physicalization.drill_posts = {}
        active=set(self.physicalization.active_settlement_ids)
        for settlement in settlements:
            if settlement.uid not in active:continue
            skeleton=self.physicalization.skeleton_for(settlement.uid)
            if skeleton is None:continue
            if settlement.founding_population:
                from worldseed.systems.town_arrivals import watch_posts
                self.physicalization.watch_posts[settlement.uid] = watch_posts(skeleton)
                from .town_arrivals import drill_posts
                self.physicalization.drill_posts[settlement.uid] = drill_posts(skeleton)
            settlement.housing_capacity=int(skeleton.plan.housing_capacity)
            settlement.homeless=max(0,int(settlement.population)-settlement.housing_capacity)
            settlement.resource_specializations=list(skeleton.plan.resource_specializations[:2])
            settlement.crop_ids=list(skeleton.plan.crop_ids)
            settlement.livestock_species_ids=list(skeleton.plan.livestock_species_ids[:3])
            summary={}
            for structure in skeleton.structures:
                if structure.destroyed:continue
                key=str(structure.function or structure.building_type or "building")
                summary[key]=summary.get(key,0)+1
            farms=sum(1 for parcel in skeleton.parcels if parcel.kind=="farm")
            if farms:summary["farm"]=farms
            settlement.buildings=summary
            self._sync_livestock(settlement,skeleton)
            if skeleton.plan.version >= 15 and not settlement.founding_fields_sown:
                from worldseed.systems.farm_compounds import sow_first_rows
                sow_first_rows(self.state, settlement, skeleton, self.physicalization, self.registry)

    def _sync_livestock(self, settlement, skeleton) -> None:
        """Represent plan-owned pens with ordinary authoritative creatures."""
        pens=[p for p in skeleton.parcels if p.purpose=="animal_pen" and p.livestock_species_ids]
        for pen in pens:
            # Keep animals clear of the entrance and every fixture. Only
            # active plans retain this derived index, never another herd ledger.
            structures = set(pen.structure_ids)
            if not any(s.uid in structures and not s.destroyed for s in skeleton.structures):
                continue
            blocked = {(p.x,p.y) for p in skeleton.pieces if p.structure_plan_id in structures}
            cells = sorted(set(pen.cells)-blocked, key=lambda q:(q[1],q[0]))
            if not cells:continue
            slots = {
                f"livestock:{settlement.uid}:{pen.uid}:{species}:{ordinal}": species
                for species in pen.livestock_species_ids[:3] if species in self.registry.species
                for ordinal in range(2)
            }
            self.active_pens[pen.uid] = (frozenset(cells), list(slots))
            # Reserve returning workers' actual cells before filling any gaps.
            # A named animal can survive deactivation while its neighbours do not.
            occupied = {(a.x,a.y) for uid in slots if (a := self.state.creatures.get(uid))}
            for uid, species_id in slots.items():
                # A leased animal still owns its original pen slot.
                if uid in self.state.creatures or uid in getattr(self.state, "draft_animals", ()):
                    continue
                available = [p for p in cells if p not in occupied]
                if not available:
                    continue
                pick = int(hash_u64(self.seed,"settlement-livestock",uid)%len(available))
                x,y = available[pick]
                occupied.add((x,y))
                spec = self.registry.species[species_id]
                self.state.creatures[uid] = CreatureState(
                    uid,species_id,x,y,0,spec.max_hp,behavior="calm",stamina=spec.stamina,
                    domestic=True,settlement_id=settlement.uid,pen_id=pen.uid,
                )

    def bind_active(self, settlements) -> tuple[SettlementBindingStats, ...]:
        active = set(self.physicalization.active_settlement_ids)
        rows = []
        for settlement in sorted(settlements, key=lambda row: row.uid):
            if settlement.uid in active:
                rows.append(self.bind_settlement(settlement, activation=True))
        return tuple(rows)
