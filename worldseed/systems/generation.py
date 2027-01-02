from __future__ import annotations
from worldseed.content.registry import ContentRegistry
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.core.coords import WorldPos
from worldseed.systems import civic_leagues
from worldseed.systems.farm_compounds import starting_farm_seeds, terrain_crop_ids
from worldseed.systems.npc_equipment import starting_equipment_stock
from worldseed.systems.names import culture_name, place_name, person_name, DEITIES
from worldseed.systems.state import CultureState, ReligionState, FactionState, SettlementState, NPCState, MagicLaw

VALUES=["stewardship","honor","trade","craft","scholarship","war","hospitality","ancestry","freedom","order"]
TABOOS=["oathbreaking","grave robbery","waste of food","killing sacred beasts","refusing hospitality","burning old trees","bloodshed in temples"]
DOMAINS=["harvest","storms","war","hearth","death","craft","rivers","knowledge","wilds","justice"]
RITUALS=["first-rain feast","ancestor vigil","forge blessing","river offering","winter lanterns","oath circle","harvest procession"]
OCCUPATIONS=["farmer","hunter","miner","smith","carpenter","healer","merchant","guard","scholar","herder","priest"]

def specialize_occupation(base:str,settlement_uid:str,index:int)->str:
    """Add Phase-4 specializations without changing the legacy RNG draw order."""
    base=str(base)
    token=int(hash_u64(b"worldseed-profession-v1",settlement_uid,int(index),base)%100)
    if base=="carpenter":
        if token<34:return "lumberjack"
        if token<47:return "mason"
        if token<60:return "potter"
        if token<73:return "weaver"
    if base=="farmer":
        if token<16:return "cook"
        if token<28:return "miller"
        if token<40:return "baker"
        if token<49:return "brewer"
    if base=="hunter":
        if token<20:return "butcher"
        if token<35:return "tanner"
        if token<50:return "fisher"
    return base

TRAITS=["patient","greedy","brave","cautious","curious","traditional","kind","ambitious","suspicious","stoic"]

class ProceduralSocietyGenerator:
    def __init__(self,world_seed:bytes,registry:ContentRegistry,region_planner=None,*,defer_equipment=False):
        self.seed=world_seed; self.registry=registry; self.region_planner=region_planner
        self.defer_equipment=defer_equipment
    def culture_for_region(self,rx:int,ry:int)->CultureState:
        rng=PCG32(derive_seed(self.seed,"culture",rx//3,ry//3))
        uid=f"culture:{rx//3}:{ry//3}"; vals=[]
        while len(vals)<3:
            v=rng.choice(VALUES)
            if v not in vals: vals.append(v)
        
        cname=culture_name(rng); syll=["ka","ve","or","en","thal","mir","sa","dor","ul","ra","ni","esh"]
        lex={concept:"".join(rng.choice(syll) for _ in range(2+rng.randbelow(2))) for concept in ("water","fire","king","home","death","iron","sun","river")}
        # Preserve the pre-v4 RNG draw order for existing culture fields;
        # flavor fields consume only subsequent draws.
        naming_style=rng.choice(["short","compound","ancestral"])
        taboo=rng.choice(TABOOS)
        craft=rng.choice(["wood","stone","metal","fiber"])
        architecture={"wood":"timber_courtyard","stone":"stone_lane","metal":"fortified_workyard","fiber":"wattle_common"}[craft]
        morphology=rng.choice(["organic","crossroads","courtyard","linear"])
        public_space=rng.choice(["common","market_green","shrine_square","meeting_hall"])
        colors=[]
        while len(colors)<2:
            color=rng.choice(["ochre","river-blue","pine-green","ash-grey","iron-red","cream","charcoal"])
            if color not in colors:colors.append(color)
        return CultureState(uid,cname,vals,naming_style,[taboo],craft,lex,
                            architecture,morphology,public_space,colors)
    def religion_for_region(self,rx:int,ry:int,culture_id:str)->ReligionState:
        regional = getattr(self.region_planner, "version", 0) >= 25
        if regional:
            # Culture boundaries are three regions wide, faiths four. Use the
            # culture at the district centre even when visiting the edge first.
            culture_id = f"culture:{(rx//4*4+2)//3}:{(ry//4*4+2)//3}"
        rng=PCG32(derive_seed(self.seed,"religion",rx//4,ry//4,culture_id)); domains=[]
        while len(domains)<2:
            d=rng.choice(DOMAINS)
            if d not in domains:domains.append(d)
        deity=rng.choice(DEITIES); uid=f"religion:{rx//4}:{ry//4}"
        if regional:
            from .settlement_regions import district_tradition, STYLES, FAITHS
            style = district_tradition(self.region_planner.world, rx, ry)
            if style:
                name, ritual, domain, animal = FAITHS[STYLES.index(style)]
                if domain not in domains:
                    domains[0] = domain
                return ReligionState(uid, f"{deity}’s {name}", deity, domains, rng.choice(TABOOS), ritual, animal)
        return ReligionState(uid,f"Way of {deity}",deity,domains,rng.choice(TABOOS),rng.choice(RITUALS),rng.choice(["hawk","wolf","stag","raven","boar","serpent"]))
    def faction_for_region(self,rx:int,ry:int,culture:CultureState)->FactionState:
        fx,fy=rx//2,ry//2
        rng=PCG32(derive_seed(self.seed,"faction",fx,fy)); uid=f"faction:{fx}:{fy}"
        candidates=[]
        if self.region_planner is not None:
            for cy in range(fy*2,fy*2+2):
                for cx in range(fx*2,fx*2+2):
                    plan=self.region_planner.plan(cx,cy,persist=True)
                    candidates.append((int(plan.settlement_score),int(getattr(plan,"route_value",0)),cy,cx,plan))
        seat_plan=max(candidates,key=lambda row:(row[0],row[1],-row[2],-row[3]))[-1] if candidates else None
        charter = int(getattr(self.region_planner, "version", 0)) >= 13
        if charter:
            occupied = [row[-1] for row in candidates if row[-1].settlement_present]
            if occupied:
                seat_plan = max(occupied, key=civic_leagues.seat_priority)
                # The seat sets the faction's name, regardless of which border
                # the player reached first. Local languages can still differ.
                culture = self.culture_for_region(seat_plan.region_x, seat_plan.region_y)
        archetype={
            "river_market":"river_league","mining":"iron_march","forest":"greenward",
            "fishing":"tide_freeholds","agrarian":"granary_compact","frontier":"border_march",
        }.get(getattr(seat_plan,"settlement_archetype",""),"regional_power")
        suffix={
            "river_league":"League","iron_march":"March","greenward":"Wardens",
            "tide_freeholds":"Freeholds","granary_compact":"Compact","border_march":"March",
            "regional_power":"Dominion",
        }[archetype]
        laws={"theft":rng.randbelow(80)+20,"assault":rng.randbelow(80)+20,"trespass":rng.randbelow(60)+10,"tax":rng.randbelow(15)+5}
        if archetype=="river_league":laws["tax"]=max(5,laws["tax"]-3)
        elif archetype=="iron_march":laws["assault"]=min(100,laws["assault"]+12)
        elif archetype=="greenward":laws["trespass"]=min(100,laws["trespass"]+14)
        seat_region=f"{seat_plan.region_x},{seat_plan.region_y}" if seat_plan is not None else f"{fx*2},{fy*2}"
        prominence=min(100,35+(int(seat_plan.settlement_score) if seat_plan else 30)//2+(int(getattr(seat_plan,"route_value",0)) if seat_plan else 20)//3)
        if charter:
            # A lone outpost cannot sustain a metropolitan hinterland.
            prominence = max(65, prominence) if len(occupied) > 1 else min(64, prominence)
        banner=rng.choice(["split-field","river-chevron","sun-disc","tower-and-road","tree-knot","hammer-stripe"])
        doctrine={
            "river_league":"protect crossings and keep trade moving",
            "iron_march":"control ore, roads and fortified uplands",
            "greenward":"hold timberlands and guarded commons",
            "tide_freeholds":"bind waterfront settlements through exchange",
            "granary_compact":"secure farmland, stores and market roads",
            "border_march":"fortify frontier routes and daughter settlements",
            "regional_power":"bind nearby settlements through roads and law",
        }[archetype]
        from .settlement_regions import charter as seat_style, TITLES, STYLES
        style = seat_style(self.region_planner, seat_plan)
        if style:
            suffix = TITLES[STYLES.index(style)]
        return FactionState(uid,f"{culture.name} {suffix}",culture.uid,1000+rng.randbelow(2500),40+rng.randbelow(60),{},[],laws,
                            archetype=archetype,seat_region=seat_region,banner_style=banner,doctrine=doctrine,prominence=prominence)
    def settlement_for_cell(self,rx:int,ry:int)->tuple[SettlementState,list[NPCState],CultureState,ReligionState,FactionState] | None:
        plan=None
        if self.region_planner is not None:
            plan=self.region_planner.plan(rx,ry,persist=True)
            if not plan.settlement_present:return None
        elif derive_seed(self.seed,"settlement-presence",rx,ry)%100 >= 42:
            # Legacy/fallback callers without the regional physical planner keep
            # the historical contract; active v4 worlds never use this branch.
            return None
        c=self.culture_for_region(rx,ry); r=self.religion_for_region(rx,ry,c.uid); f=self.faction_for_region(rx,ry,c)
        rng=PCG32(derive_seed(self.seed,"settlement",rx,ry))
        anchor=plan.settlement_anchor if plan is not None else None
        if anchor is None:
            x=rx*512+64+rng.randbelow(384); y=ry*512+64+rng.randbelow(384)
        else:
            x,y=anchor
        uid=f"settlement:{rx}:{ry}"; pop=25+rng.randbelow(110)
        stocks={"core:wheat":60+rng.randbelow(160),"core:turnip":30+rng.randbelow(100),"core:wood":30+rng.randbelow(80),"core:stone":25+rng.randbelow(70),"core:iron_ore":rng.randbelow(35),"core:coal":rng.randbelow(30),"core:wheat_seed":15+rng.randbelow(25),"core:turnip_seed":10+rng.randbelow(20),"core:medicinal_herb":2+rng.randbelow(9),"core:herbal_tonic":rng.randbelow(5),"core:soap":2+rng.randbelow(8)}
        if int(getattr(self.region_planner,"version",0)) >= 10:
            world = getattr(self.region_planner,"world",None)
            env = None
            if world is not None:
                env = world.environment_at(WorldPos(x,y,0))
                starting_farm_seeds(stocks,terrain_crop_ids(env,self.registry),self.registry)
        # Physical settlement plans own buildings/capacity. This dictionary is
        # derived after physical planning and starts empty.
        s=SettlementState(uid,place_name(rng),rx,ry,x,y,pop,c.uid,r.uid,f.uid,500+rng.randbelow(1000),stocks,{}, {},0,dict(f.laws),["craft:stoneworking","craft:leatherwork"])
        if int(getattr(self.region_planner, "version", 0)) >= 13:
            from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
            planner = SettlementSkeletonPlanner(self.region_planner.world, self.region_planner.version)
            specialties = planner._resource_profile((x, y), plan.settlement_archetype)
            civic_leagues.endow(s, plan, f, self.seed, specialties, version=self.region_planner.version)
            if self.region_planner.version >= 25:
                from .settlement_regions import local_stock, charter
                local_stock(s, self.registry, charter(self.region_planner, plan), specialties)
            if self.region_planner.version >= 19 and "farming" in specialties and env is not None:
                from .farm_compounds import endow_farm
                endow_farm(s, env, self.registry)
            if self.region_planner.version >= 18:
                from .merchant_counters import founding_stock
                founding_stock(s, self.registry, self.seed)
                s.charter_faction_id = s.faction_id
            pop = s.population
        npcs=[]
        for i in range(min(12,max(4,pop//10))):
            nr=PCG32(derive_seed(self.seed,"npc",uid,i)); traits=[]
            while len(traits)<2:
                t=nr.choice(TRAITS)
                if t not in traits:traits.append(t)
            # Local positions are assigned from the authoritative physical plan
            # once the settlement is active. Until then representatives stay at
            # the settlement anchor instead of being scattered into arbitrary
            # walls, water, or resource cells.
            base_occ=nr.choice(OCCUPATIONS);occ=specialize_occupation(base_occ,uid,i)
            npcs.append(NPCState(f"npc:{uid}:{i}",person_name(nr),18+nr.randbelow(48),occ,traits,x,y,0,uid,f.uid,wealth=10+nr.randbelow(60)))
        if s.founding_population:
            self._split_purses(s, npcs, s.wealth // 4)
        if not self.defer_equipment:
            self.supply_starting_equipment(s,npcs)
        return s,npcs,c,r,f

    def prepare_hinterland(self, state, town):
        """Prepare at most three peer markets, without houses or named actors."""
        if not town.founding_population:
            return
        gx, gy = town.region_x // 2 * 2, town.region_y // 2 * 2
        for y in (gy, gy + 1):
            for x in (gx, gx + 1):
                if f"settlement:{x}:{y}" in state.settlements:
                    continue
                row = self.settlement_for_cell(x, y)
                if not row:
                    continue
                peer, people, culture, religion, faction = row
                # Until promotion all private purses remain in the same ledger.
                peer.wealth += sum(n.wealth for n in people)
                if self.defer_equipment:
                    self.supply_starting_equipment(peer, people)
                state.cultures.setdefault(culture.uid, culture)
                state.religions.setdefault(religion.uid, religion)
                state.factions.setdefault(faction.uid, faction)
                state.settlements[peer.uid] = peer

    def supply_starting_equipment(self, town, npcs):
        for iid, qty in starting_equipment_stock(npcs, self.registry).items():
            town.stocks[iid] = town.stocks.get(iid, 0) + qty

    def representatives_for_settlement(self,s:SettlementState,count:int|None=None)->list[NPCState]:
        count=count or min(12,max(4,s.population//10))
        out=[]
        for i in range(count):
            nr=PCG32(derive_seed(self.seed,"npc-representative",s.uid,i));traits=[]
            while len(traits)<2:
                t=nr.choice(TRAITS)
                if t not in traits:traits.append(t)
            base_occ=nr.choice(OCCUPATIONS);occ=specialize_occupation(base_occ,s.uid,i)
            out.append(NPCState(f"npc:{s.uid}:r{i}",person_name(nr),18+nr.randbelow(48),occ,traits,s.x,s.y,0,s.uid,s.faction_id,wealth=10+nr.randbelow(60)))
        return out

    def active_households(self, state, town, skeleton):
        """Give a bounded share of the existing population physical identities.

        Core representatives, children and arrivals count toward the ceiling.
        An old resident's identity stays spent after death or migration. No new
        equipment, stores, population, or aggregate labor slots are granted.
        """
        from worldseed.systems.settlement_roles import staff_local_vacancies
        if not skeleton:
            return []
        limit = 16
        if town.founding_population:
            limit = 72 if town.is_capital else min(40, 10 + town.founding_population // 5)
            if getattr(skeleton.plan, "version", 0) >= 21:
                limit = min(180, 18 + town.founding_population // 5)
        target = min(limit, town.population, skeleton.plan.housing_capacity)
        residents = [n for n in state.npcs.values() if n.settlement_id == town.uid]
        count = target - len(residents)
        if count <= 0:
            from .inn_staff import upgrade_staff
            newcomers = upgrade_staff(self.seed, state, town, skeleton, residents)
            from .clinic import staff_clinics
            staff_clinics(skeleton, residents, newcomers)
            self._field_crew(state, town, skeleton, residents, newcomers)
            return newcomers
        # The first 12 r-slots are reserved for founded settlements. A
        # dedicated finite range makes reactivation idempotent after a move.
        slots = self.representatives_for_settlement(town, 12 + target)[12:]
        spent = sum(n.uid in state.npcs and state.npcs[n.uid].settlement_id != town.uid
                    for n in slots)
        newcomers = [n for n in slots if n.uid not in state.npcs][:max(0, count-spent)]
        staff_local_vacancies(town, skeleton, residents, newcomers, self.registry, self.seed)
        civic_leagues.staff_watch(town, residents, newcomers, self.seed)
        if getattr(skeleton.plan, "version", 0) >= 21:
            from .harbor_district import hire_shore_workers
            hire_shore_workers(skeleton, residents, newcomers)
        from .inn_staff import hire
        hire(skeleton, residents, newcomers)
        from .clinic import staff_clinics
        staff_clinics(skeleton, residents, newcomers)
        from . import potters
        potters.staff(town, skeleton, residents, self.seed, newcomers)
        self._field_crew(state, town, skeleton, residents, newcomers)
        self._split_purses(town, newcomers, town.wealth // 3)
        return newcomers

    def _field_crew(self, state, town, skeleton, residents, newcomers):
        """Promote existing anonymous residents, subject to real housing and field size."""
        if getattr(skeleton.plan, "version", 0) < 19 or not any(
                site.function == "barn" and not site.destroyed for site in skeleton.structures):
            return
        beds = sum(len(field.cells) for field in skeleton.parcels
                   if field.kind == "farm" and field.purpose == "field"
                   and (town.property_owners.get(field.uid) or field.owner_uid) != "player")
        target = min(6, (beds+239)//240, town.population//10)
        available = min(town.population, skeleton.plan.housing_capacity) - len(residents) - len(newcomers)
        present = sum(n.alive and n.age >= 16 and n.occupation == "farmer"
                      for n in (*residents, *newcomers))
        # A death or move spends that slot. Reloading cannot resurrect a former hand.
        ordinary = sum(n.alive and n.age >= 16 and n.occupation == "farmer"
                       and not n.uid.startswith("npc:field-hand:") for n in (*residents, *newcomers))
        for i in range(target - ordinary):
            if available <= 0 or present >= target:
                break
            uid = f"npc:field-hand:{town.uid}:{i}"
            if uid in state.npcs:
                continue
            rng = PCG32(derive_seed(self.seed, "field-hand", town.uid, i))
            newcomers.append(NPCState(uid, person_name(rng), 18+rng.randbelow(42), "farmer",
                                      ["kind"], town.x, town.y, 0, town.uid, town.faction_id, wealth=0))
            present += 1
            available -= 1

    @staticmethod
    def _split_purses(town, people, budget):
        if town.founding_population:
            # Merchant working capital comes from the same founding pool as
            # every other purse. Established houses can afford a second cart.
            for npc in people:
                if npc.occupation == "merchant":
                    npc.wealth += town.founding_prosperity ** 2 // 23
        desired = sum(n.wealth for n in people)
        available = min(desired, max(0, budget))
        for npc in people:
            npc.wealth = available * npc.wealth // max(1, desired)
            town.wealth -= npc.wealth

    def promote_residents(self, state, town):
        """Split private purses out of existing wealth when activating a founded town."""
        if town.population <= 0:
            return []
        people = self.representatives_for_settlement(town, min(town.population, 12, max(4, town.population//10)))
        # Hold at least half for public services. Retain the relative shares
        # drawn by the existing deterministic representative generator.
        self._split_purses(town, people, town.wealth // 2)
        if town.founding_population:
            return people
        # The expedition already paid for all its provisions. Skip both
        # initial grants while still allowing physical stock allocation.
        for prefix in ("household-food-origin:", "salvage-village-stock:"):
            state.resource_depletion.setdefault(prefix+town.uid, state.clock_minute)
        return people

class MagicGenerator:
    SOURCES=("ember","tide","stone","gale","bloom","shade","star","blood")
    FORMS=("project","bind","mend","reveal","ward","shape")
    CATALYSTS=("core:coal","core:stone","core:berries","core:bone","core:iron_bloom","core:relic")
    def __init__(self,seed:bytes):self.seed=seed
    def laws(self)->dict[str,MagicLaw]:
        out={}
        for s in self.SOURCES:
            for f in self.FORMS:
                rng=PCG32(derive_seed(self.seed,"magic-law",s,f))
                if rng.randbelow(100)<42:
                    uid=f"magic:{s}:{f}"
                    time_constraint=rng.choice(("any","any","day","night","dawn","dusk"))
                    terrain_constraint=rng.choice(("","","surface","underground","water","forest"))
                    instability=5+rng.randbelow(61)
                    out[uid]=MagicLaw(uid,s,f,rng.choice(self.CATALYSTS),10+rng.randbelow(25),1+rng.randbelow(5),True,time_constraint,terrain_constraint,instability,s,rng.randbelow(100)<35)
        return out
