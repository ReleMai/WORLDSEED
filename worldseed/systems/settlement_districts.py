"""Founding streets and land allocation for settlement plans v13 and later.

A district is a preference for a set of adjacent frontages. The actual sites,
paths and jobs belong exclusively to the accepted parcels and buildings.
"""
from __future__ import annotations

from math import isqrt

from worldseed.core.coords import WorldPos
from worldseed.systems import settlement_quarters as quarters
from worldseed.world.regional_plan import RoadSegmentPlan, stable_plan_uid


class Districts:
    def __init__(self, planner, plan, population, center, bounds):
        self.planner = planner
        self.plan = plan
        self.center = center
        self.bounds = bounds
        self.population = population
        town = planner.settlements.get(plan.settlement_id)
        self.capital = bool(getattr(town, "is_capital", False))
        wealth = town.founding_prosperity if getattr(town, "founding_population", 0) else None
        self.wealth = min(100, max(0, wealth if wealth is not None else 24 + population // 3))
        self.urban = plan.rank in {"town", "city"}
        self.city = plan.rank == "city"
        self.radius = min(84, 14 + isqrt(10 * max(1, population)))
        self.paved = self.city or (self.urban and self.wealth >= 58)
        self.fortified = (self.urban or (plan.rank == "village" and
                          (self.wealth >= 60 or plan.culture_style == "fortified_lane")))
        self.stone = self.city or (self.urban and self.wealth >= 70)
        self.wall = set()
        self.varied = planner.version >= 14
        if self.varied:
            quarters.configure(self)

    def axis(self, u, v):
        """Use the settlement's existing orientation to face the trade road."""
        for _ in range(self.plan.orientation):
            u, v = -v, u
        return self.center[0] + u, self.center[1] + v

    def streets(self, roads, network, exclusions):
        """Connect straight avenues and narrow back streets to curved regional roads.

        Clip a line at steep ground, water and production reserves. Keep a run
        only where it actually joins the connected network.
        """
        if self.plan.rank == "homestead":
            return
        left, top, right, bottom = self.bounds
        cx, cy = self.center

        def connect(run, slot, kind, width):
            if (len(run) < 3 or not any(p in network or p == self.center for p in run)
                    or all(p in network for p in run)):
                return
            uid = stable_plan_uid("road", self.plan.uid, slot, run)
            roads.append(RoadSegmentPlan(uid, settlement_plan_id=self.plan.uid,
                road_class=kind, polyline=run, width=width,
                surface="cobble" if self.paved and kind != "alley" else "packed_earth"))
            network.update(run)

        def line(horizontal, offset, span, kind, width=1, *, start=None):
            run = []
            slot = f"ward:{int(horizontal)}:{offset}"
            for n in range(-span if start is None else start, span + 1):
                x, y = (cx+n, cy+offset) if horizontal else (cx+offset, cy+n)
                if (left <= x <= right and top <= y <= bottom
                        and (x,y) not in exclusions and self.planner._legal(x,y)):
                    run.append((x,y))
                else:
                    connect(run, slot, kind, width)
                    run = []
            connect(run, slot, kind, width)

        avenue = "maintained_road" if self.paved else "road"
        if self.paved:
            for road in roads:
                if road.road_class != "service_path":
                    road.surface = "cobble"
        if self.varied:
            quarters.lanes(self, line)
            if self.plan.version >= 21 and self.urban and len(network) < 4*self.population:
                # On a headland the first pass can reveal the neck after a
                # cross street was clipped. Rejoin only newly reachable runs.
                quarters.lanes(self, line)
            return
        # The main axes extend beyond the curtain. Each lane is a real path.
        span = self.radius + 5 if self.fortified else self.radius - 4
        line(True, 0, span, avenue, 2 if self.city else 1)
        if self.plan.rank != "hamlet":
            line(False, 0, span, avenue, 2 if self.city else 1)
        if self.plan.rank == "village":
            # Local lanes carry the residential fronts around the common.
            line(True, -15, self.radius-5, "path")
            line(True, 15, self.radius-5, "path")
        if not self.urban:
            return
        if self.city:
            line(True, 1, span, avenue)
            line(False, 1, span, avenue)
        # Two 7-cell plots per block with a little room for a stoop.
        inside = self.radius - 4
        for start in range(16, inside + 1, 16):
            for sign in (-1, 1):
                line(True, start * sign, inside, "road")
                line(False, start * sign, inside, "alley")

    def bind_gateways(self, roads, specs):
        """An isolated beach or island must never become the town's gateway."""
        world = self.planner.world
        terrain_at = getattr(world.generator, "terrain_at", None)

        def dry(point):
            if not self.planner._legal(*point):
                return False
            if terrain_at is None:
                return True
            terrain = world.registry.terrains.get(terrain_at(WorldPos(*point)))
            return bool(terrain and terrain.passable and "water" not in terrain.tags)

        # Every segment accepted by streets touches the common's component.
        # Preserve successful route links. Rebind only the failed projections
        # to existing street ends on the closest accessible side of town.
        ends = [road for road in roads if road.road_class != "service_path"
                and road.polyline and dry(road.polyline[-1])]
        ready = {r.polyline[-1] for r in ends}
        gateways = []
        for spec in specs:
            target = spec["target"]
            route = spec.get("route_id")
            if target in ready and (not route or any(r.route_id == route for r in ends)):
                gateways.append(target)
                continue
            if route:
                for road in roads:
                    if road.route_id == route:
                        road.route_id = ""
                        road.crossing_ids.clear()
            options = [r for r in ends if not r.route_id and r.polyline[-1] not in gateways]
            if not options:
                continue
            x,y = target
            best = min(options,key=lambda r: (abs(r.polyline[-1][0]-x)+abs(r.polyline[-1][1]-y), r.uid))
            best.route_id = route or ""
            if spec.get("crossing_id"):
                best.crossing_ids = [spec["crossing_id"]]
            gateways.append(best.polyline[-1])
        self.plan.gateway_cells = list(dict.fromkeys(gateways))
        self.plan.crossing_ids = sorted({uid for r in roads for uid in r.crossing_ids})

    def lots(self, roads, network, parcels, occupied, reserved, *, has_estate=False):
        """Phase civic services and craft capacity in as the community can fund them."""
        left, top, right, bottom = self.bounds
        cx, cy = self.center
        available = set(occupied) | reserved | self.wall
        points = {}
        # Every proposed plot has a real road on one side. Prefer a southern
        # street, which gives a direct approach to the south-facing doorway.
        for road in roads:
            if road.road_class == "service_path":
                continue
            for i, (x, y) in enumerate(road.polyline):
                if not i or max(abs(x-cx), abs(y-cy)) > self.radius + 12:
                    continue
                horizontal = road.polyline[i-1][1] == y
                directions = ((0,-1),(0,1)) if horizontal else ((1,0),(-1,0))
                for dx, dy in directions:
                    u,v = x + dx*4, y + dy*4
                    if (left+3 <= u <= right-3 and top+3 <= v <= bottom-3
                            and (u,v) not in available and (u,v) not in network):
                        points.setdefault((u,v), (road.uid, dx, dy))

        # A busy middle for trade, noisy workshops on one edge, and a drill
        # ground near a different gate. Houses fill the quieter frontage.
        d = self.radius // 2
        market = self.center
        military = self.axis(d, -d)
        work = self.axis(-d, -d)
        homes = self.axis(0, d)
        if self.varied:
            sx, sy = self.extents
            east = 1 if self.pattern & 8 else -1
            north = 1 if self.pattern & 16 else -1
            market = (cx + east * (sx//5), cy + north * (sy//6))
            military = (cx - east * (sx*3//5), cy - north * (sy//2))
            work = (cx + east * (sx*3//5), cy - north * (sy//2))
            homes = (cx - east * (sx//3), cy + north * (sy//2))
            inside = getattr(self, "inner_cells", None)
        if self.plan.version >= 23:
            market = self.exchange
            # Reserve the garrison near an actual approach. Keep quieter civic
            # uses on higher ground and choose opposite sides for heavy work.
            if self.plan.gateway_cells:
                gate = min(self.plan.gateway_cells, key=lambda p:
                    (abs(p[0]-military[0])+abs(p[1]-military[1]),p))
                military = tuple((a+b)//2 for a,b in zip(market,gate))
        limit = self.radius - 1
        sites = []
        for (x,y), (uid,dx,dy) in points.items():
            if not self.planner._legal(x,y):
                continue
            env = self.planner._env(x,y)
            score = env.slope + env.flood_risk * 2 + (0 if dy < 0 else 3)
            if self.varied:
                exterior = ((x,y) not in inside if inside else
                            abs(x-cx) >= sx or abs(y-cy) >= sy)
                if exterior:
                    score += self.radius * 12
                elif self.urban:
                    # A gentle preference for infill across developed streets.
                    score //= 2
            elif max(abs(x-cx),abs(y-cy)) > limit:
                score += self.radius * 3
            sites.append((score, y, x, uid, dx, dy))

        def order(focus):
            fx, fy = focus
            return sorted(sites, key=lambda row: (
                row[0] + 2*(abs(row[1]-fy)+abs(row[2]-fx)), row[1], row[2]))

        constrained = (self.plan.version >= 21 and self.urban
                       and len(network) < self.population * 4)

        def place(kind, purpose, focus, sizes=(7,), count=1):
            made = []
            candidates = order(focus)
            batches = [(size, candidates) for size in sizes]
            if self.varied and count >= 3 and purpose == "home_lot":
                # Try compact houses inside the curtain before suburban lots.
                boundary = self.radius * 12
                # Front-to-street row houses use just 25 cells. Favour them
                # where a shoreline or field leaves too little room for two
                # conventional plots on opposite sides of a street.
                compact = constrained or (self.city and inside and
                           len(inside - network - available) < count * 90)
                batches = []
                for outer in (False, True):
                    rows = [r for r in candidates if (r[0] >= boundary) == outer]
                    if not outer:
                        rows = list(quarters.round_robin(self, rows))
                    for size in (reversed(sizes) if compact else sizes):
                        batches.append((size, rows))
            for size, batch in batches:
                for _, sy, sx, uid, dx, dy in batch:
                    # A compact infill cottage has no space for a side path.
                    # Its south-facing threshold must open onto the road.
                    if size == 5 and dy != -1:
                        continue
                    offset = size//2 - 3
                    x, y = sx+dx*offset, sy+dy*offset
                    if (not left+size//2 <= x <= right-size//2
                            or not top+size//2 <= y <= bottom-size//2
                            or (x,y) in available or (x,y) in network):
                        continue
                    cells = self.planner._rect((x,y),size,size)
                    if cells & available or cells & network:
                        continue
                    parcel = self.planner._parcel(self.plan.uid, f"district:{purpose}:{len(made)}",
                        kind, purpose, (x,y), size, size, forbidden=available, road_cells=network,
                        access_road_id=uid, min_legal_ratio=100)
                    if parcel is None:
                        continue
                    if purpose == "field" and parcel.fertility < 22:
                        continue
                    parcels.append(parcel)
                    occupied.update(parcel.cells)
                    available.update(parcel.cells)
                    made.append(parcel)
                    if len(made) == count:
                        return made
            return made

        rank = self.plan.rank
        if (self.plan.version >= 18 and not has_estate and self.plan.crop_ids
                and "farming" in self.plan.resource_specializations):
            # Shorelines and broken slopes may have no contiguous estate.
            # Survey smaller fenced gardens on the road to the hinterland.
            edge = self.axis(0, self.radius - 6)
            plots = place("farm", "field", edge, (11,9,7), min(4, len(self.plan.crop_ids)))
            for index, plot in enumerate(plots):
                plot.crop_id = self.plan.crop_ids[index]
                plot.resource_deposit = "farming"
            if plots:
                place("industrial", "farm_service", plots[0].cells[len(plots[0].cells)//2], (9,7))
        if self.plan.version >= 18 and not has_estate and "livestock" in self.plan.resource_specializations:
            for pen in place("farm", "animal_pen", self.axis(0, self.radius - 6), (13,11,9)):
                pen.resource_deposit = "livestock"
                pen.livestock_species_ids = list(self.plan.livestock_species_ids[:3])
        if rank != "homestead":
            place("civic", "market", market, (9,7) if self.paved else (7,))
            place("residential", "inn", market, (7, 5) if self.plan.version >= 22 else (7,))
            if self.plan.version >= 18:
                # A permanent exchange needs enough purchasing power. The
                # guild, gate, craft and domestic wards draw different trades.
                focus = (military, market, work, homes)[getattr(self, "charter", 1)]
                if self.urban or (rank == "hamlet" and self.wealth >= 55):
                    # A quay or a dry bank on an existing street can support
                    # a second exchange. Keep the inn beside the central one.
                    landing = getattr(self, "bank", None)
                    place("civic", "market", landing or focus, (9,7))
                if self.city:
                    place("civic", "market", homes, (9,7))
                    place("industrial", ("smithy", "weavery", "workshop", "bakery")[getattr(self, "charter", 1)], focus)
                    place("residential", "home_lot", focus, count=3)
        if rank in {"village","town","city"}:
            yard = place("defense", "training_yard", military, (9,7))
            if yard:
                military = yard[0].cells[len(yard[0].cells)//2]
            place("civic", "watchhouse", military)
            place("residential", "barracks", military)
            for service in ("clinic", "shrine"):
                place("civic", service, market)
        # A few homes face the public square. Shops and their residents
        # should not be separated by an entire city of empty frontage.
        if self.urban:
            place("residential", "home_lot", market, count=4)
        if self.urban or self.wealth >= 75 and rank == "village":
            place("civic", "archive", market)
        if self.city or self.urban and self.wealth >= 60:
            place("civic", "school", homes)
        trades = [] if rank == "homestead" else ["bakery"]
        if rank in {"village","town","city"}:
            trades.extend(("butcher","weavery"))
        if self.urban or rank == "village" and self.wealth >= 55:
            trades.extend(("tannery","pottery","brewery","mason_yard"))
        if self.urban or self.plan.archetype == "mining" or self.wealth >= 55 and rank == "village":
            trades.insert(0,"smithy")
        if self.urban or self.plan.archetype == "forest":
            trades.append("workshop")
        if self.urban or "farming" in self.plan.resource_specializations:
            trades.append("mill")
        # A fishery already has a terrain-selected production lot when fishing
        # is a primary industry. A shop in town cannot fabricate a fishing site.
        for trade in trades:
            focus = market if trade in {"bakery","butcher","brewery"} else work
            if self.plan.version >= 23:
                source = self.sources.get({
                    "smithy":"mining", "mason_yard":"mining", "workshop":"logging",
                    "mill":"farming", "butcher":"farming", "tannery":"farming",
                    "weavery":"farming", "pottery":"mining",
                }.get(trade))
                if source:
                    # Put processors along the haul from the surveyed worksite.
                    focus = tuple((2*a+b)//3 for a,b in zip(source,market))
            if trade == "smithy" or (self.city and trade in {"workshop","mill"}):
                sizes = (13,11,9,7)
            else:
                sizes = (9,7) if self.paved else (7,)
            place("industrial", trade, focus, sizes)
        if self.varied and self.city:
            # A second centre for daily trade, drawing on the same stock ledger.
            place("residential", "inn", homes)
            place("industrial", "bakery", homes)
            if self.wealth >= 65:
                place("industrial", "weavery", homes)
                place("industrial", "workshop", work)
        if self.plan.version >= 21 and rank != "homestead" and not constrained:
            # Give the new neighborhoods their own supply and workshop doors.
            for index, (u,v) in enumerate(((d,d), (-d,d), (d,-d), (-d,-d))):
                if index >= {"hamlet":1, "village":2, "town":3, "city":4}[rank]:
                    break
                hub = self.axis(u, v)
                if self.urban or index:
                    place("civic", "market", hub)
                place("industrial", ("workshop", "bakery", "smithy", "weavery")[index], hub)
                if self.urban:
                    place("industrial", ("pottery", "mill", "butcher", "brewery")[index], hub)
                    place("residential", "inn", hub)
        if self.capital:
            place("residential", "barracks", self.axis(-d,d))
        # Reserve visitor lodging at the edge, then fill two sides of the
        # residential streets. Capacity is computed from the resulting rooms.
        if rank != "homestead":
            edge = self.axis(0,self.radius)
            if self.varied:
                edge = (cx, cy + north * (sy - 5))
            place("residential", "outskirt_camp", edge)
        goal = min(160, max(2, (self.population + 3)//4 - (3 if rank in {"town","village","city"} else 1)))
        if self.plan.version >= 18 and rank != "homestead":
            goal = min(210, goal + max(3, goal // 3))
            if self.plan.version >= 21:
                goal = min(360, max(goal, (self.population + 2) // 3))
        if self.urban:
            for gate in sorted(self.wall & network, key=lambda p:(p[1],p[0])):
                if abs(gate[0]-cx) <= 1 and gate[1] < cy:
                    place("residential", "home_lot", gate, count=2)
                    break
        needed = goal - sum(lot.purpose == "home_lot" for lot in parcels)
        if needed > 0:
            place("residential", "home_lot", homes, (7,5), needed)
