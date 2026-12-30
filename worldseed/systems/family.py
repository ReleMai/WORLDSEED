"""Named residents only. Population and material ownership stay in the civic ledger."""
from __future__ import annotations

from collections import defaultdict

from worldseed.core.clock import DAYS_PER_SEASON, MINUTES_PER_DAY
from worldseed.core.rng import hash_u64, PCG32, derive_seed
from . import family_links as links
from .family_estates import EstateLedger, widowed
from .kin_support import help_relatives
from .family_rules import FOUNDERS, COURTSHIP, BIRTH, evaluate
from .history import HistorySystem
from .names import HUMAN_FIRST
from .remains import BODY_LIFETIME
from .state import LivingWorldState, NPCState, GraveState

SEASON = MINUTES_PER_DAY * DAYS_PER_SEASON
# Active capitals already represent up to 72 adults. Reserve room for a new
# generation. Ordinary population growth beyond this limit stays aggregate.
MAX_LIVING_RESIDENTS = 96
_AMBITIONS = {
    "farmer": "secure harvests", "herder": "grow the herd", "miner": "find a rich vein",
    "smith": "master the forge", "carpenter": "build lasting work", "healer": "keep people healthy",
    "merchant": "build a reliable trade", "guard": "keep the settlement safe",
    "scholar": "preserve useful knowledge", "priest": "serve the local faith",
    "hunter": "provide for the settlement", "child": "grow into a place in the household",
}
_WANTS = {
    "greedy": "greater wealth", "ambitious": "higher standing", "curious": "new knowledge",
    "traditional": "family continuity", "kind": "close relationships", "cautious": "security",
    "brave": "respect", "patient": "stable work", "suspicious": "trusted allies", "stoic": "self reliance",
}


class FamilySystem:
    _decide = staticmethod(evaluate)

    def __init__(self, state: LivingWorldState, seed: bytes, history: HistorySystem):
        self.state = state
        self.seed = seed
        self.history = history
        self.npc_index = None
        self.equipment = None

    def _background(self, npc, town):
        if not npc.family_uid:
            npc.family_uid = npc.lineage_uid + ":household"
        if not npc.backstory:
            upbringings = ("farm household", "craft household", "market household", "religious household",
                           "frontier household")
            events = ("hard winter", "successful harvest", "local feud", "long caravan visit",
                      "serious illness", "new workshop opening")
            npc.backstory = {
                "birthplace": town.name,
                "upbringing": upbringings[hash_u64(self.seed, "upbringing", npc.uid) % len(upbringings)],
                "formative_event": events[hash_u64(self.seed, "formative-event", npc.uid) % len(events)],
                "ambition": _AMBITIONS.get(npc.occupation, "make a stable life"),
            }
        if not npc.wants:
            wants = [_AMBITIONS.get(npc.occupation, "stability")]
            for trait in npc.traits:
                want = _WANTS.get(trait)
                if want and want not in wants:
                    wants.append(want)
            npc.wants = wants[:3]
        defaults = dict(social=20, safety=15, health=max(0, 100 - npc.hp), faith=10, learning=10, purpose=20)
        for key, value in defaults.items():
            npc.needs.setdefault(key, value)

    def ensure_settlement_identity(self, settlement_id: str) -> None:
        town = self.state.settlements.get(settlement_id)
        if not town:
            return
        residents = sorted(
            (n for n in self.state.npcs.values() if n.alive and n.settlement_id == settlement_id
             and not n.migration_uid and not n.uid.startswith(("bandit:", "office:"))),
            key=lambda n: (-n.age, n.uid),
        )
        known = set(self.state.discovered_npcs)
        count = max(2, (len(residents) + 2) // 3)
        founders = []
        lines = defaultdict(list)
        for order, npc in enumerate(residents):
            # Never invent a parent or re-roll a spouse during reactivation.
            if not npc.lineage_uid:
                links.found_lineage(self.seed, town, npc, order % count, known)
                if not (npc.parents or npc.children or npc.spouse_uid or npc.marriages):
                    founders.append(npc)
                    elders = lines[npc.lineage_uid]
                    candidates = [p for p in elders if 18 <= p.age - npc.age <= 45 and len(p.children) < 4]
                    if candidates:
                        parent = min(candidates, key=lambda p: (abs(p.age - npc.age - 26), p.uid))
                        links.parent_link(self.state.npcs, parent, npc)
                    elders.append(npc)
            self._background(npc, town)
            if npc.spouse_uid and npc.uid < npc.spouse_uid:
                other = self.state.npcs.get(npc.spouse_uid)
                if other and other.alive and other.spouse_uid == npc.uid:
                    links.family_by_marriage(self.state, npc, other)
        self._match(town, founders, -1)

    def _pair(self, stage, town, a, b, ancestry, minute):
        left = a.relationships.get(b.uid, {})
        right = b.relationships.get(a.uid, {})
        hardship = min(100, max(0, town.food_stress, 100 * town.homeless // max(1, town.population)))
        for person in (a, b):
            home = self.state.households.get(person.family_uid)
            if home:
                hardship = max(hardship, min(100, home.hardship_score))
        interval = 4
        if stage == BIRTH:
            for uid in (*a.children, *b.children):
                child = self.state.npcs.get(uid)
                if child and child.birth_minute >= 0:
                    interval = min(interval, max(0, (minute - child.birth_minute) // SEASON))
            # Older versions coupled some unrelated founders in one lineage.
            related = not ancestry[a.uid].isdisjoint(ancestry[b.uid])
        else:
            related = links.related(a, b, ancestry)
        domain = ("existing-spouse", "marriage", "birth")[stage]
        roll = hash_u64(self.seed, domain, a.uid, b.uid, minute // SEASON) % 100
        return (a.age, b.age, int(related), min(left.get("trust", 0), right.get("trust", 0)),
                min(left.get("affection", 0), right.get("affection", 0)),
                max(left.get("fear", 0), right.get("fear", 0)),
                min(4, len(set(a.traits).intersection(b.traits)) + int(a.occupation == b.occupation)),
                hardship, max(0, min(100, a.hp, b.hp)), max(len(a.children), len(b.children)), interval, roll)

    def _match(self, town, people, minute):
        stage = FOUNDERS if minute == -1 else COURTSHIP
        singles = sorted((n for n in people if 18 <= n.age <= 75 and not n.spouse_uid),
                         key=lambda n: (-n.age, n.uid))
        if len(singles) < 2:
            return
        ancestry = {n.uid: links.recent_ancestry(self.state.npcs, n) for n in singles}
        rows = []
        pairs = []
        for i, a in enumerate(singles):
            # A neighborhood in age order bounds work even in a capital.
            for b in singles[i + 1:i + 4]:
                rows.extend(self._pair(stage, town, a, b, ancestry, minute))
                pairs.append((a, b))
        scores = self._decide(stage, rows)
        courted = set()
        for score, (a, b) in sorted(zip(scores, pairs), key=lambda row: -row[0]):
            if not score or a.spouse_uid or b.spouse_uid or links.related(a, b, ancestry):
                continue
            if score < 0:
                if a.uid not in courted and b.uid not in courted:
                    links.court(a, b, minute)
                    courted.update((a.uid, b.uid))
                continue
            links.marry(self.state, a, b, minute)
            if stage == COURTSHIP:
                self.history.record("marriage", f"{a.name} and {b.name} married in {town.name}.",
                                    minute, town.region_x, town.region_y, [a.uid, b.uid], salience=18)

    def _births(self, town, adults, minute, represented):
        places = min(MAX_LIVING_RESIDENTS, town.housing_capacity or MAX_LIVING_RESIDENTS) - represented
        if places <= 0:
            return
        residents = {a.uid: a for a in adults if a.age <= 75}
        pairs = []
        rows = []
        for uid in sorted(residents):
            a = residents[uid]
            b = residents.get(a.spouse_uid)
            if not b or b.spouse_uid != uid or uid >= b.uid or a.marriages.get(b.uid) == minute:
                continue
            ancestry = {n.uid: links.recent_ancestry(self.state.npcs, n) for n in (a, b)}
            rows.extend(self._pair(BIRTH, town, a, b, ancestry, minute))
            pairs.append((a, b))
        if pairs:
            for born, (a, b) in zip(self._decide(BIRTH, rows), pairs):
                if born:
                    self._child(town, a, b, minute)
                    places -= 1
                    if places == 0:
                        break

    def _child(self, town, a, b, minute):
        rng = PCG32(derive_seed(self.seed, "child", a.uid, b.uid, minute // SEASON))
        uid = self.state.uid("npc")
        anchor = a if a.family_uid or not b.family_uid else b
        lineage = anchor.lineage_uid or f"lineage:{town.uid}:{anchor.uid}"
        family = anchor.family_uid or lineage + ":household"
        name = anchor.name.partition(" ")[2] or links.surname(self.seed, town, lineage)
        taken = {self.state.npcs[c].name.split(" ")[0] for c in (*a.children, *b.children) if c in self.state.npcs}
        given = rng.choice([s for s in HUMAN_FIRST if s not in taken] or HUMAN_FIRST)
        # Until the regular binder assigns a physical bed, the settlement's
        # own anchor is safe. Random offsets can fall inside walls or water.
        child = NPCState(uid, f"{given} {name}", 0, "child", [], town.x, town.y, 0, town.uid, town.faction_id,
                         wealth=0, family_uid=family, lineage_uid=lineage, birth_minute=minute,
                         culture_id=anchor.culture_id or town.culture_id,
                         religion_id=anchor.religion_id or town.religion_id,
                         backstory=dict(birthplace=town.name, upbringing="family household",
                                        formative_event="none yet", ambition=_AMBITIONS["child"]),
                         needs=dict(social=5, safety=5, health=0, faith=5, learning=5, purpose=5),
                         wants=["family security"])
        self.state.npcs[uid] = child
        for parent in (a, b):
            links.parent_link(self.state.npcs, parent, child)
        for house in self.state.dynasties.values():
            if a.uid in house.members or b.uid in house.members:
                house.members.append(child.uid)
        for parent in (anchor, b if anchor is a else a):
            home = self.state.properties.get(parent.home_id)
            if (home and home.kind == "home" and home.settlement_id == town.uid
                    and home.condition > 20 and parent.uid in home.occupants
                    and len(home.occupants) < home.capacity):
                child.home_id = home.uid
                home.occupants.append(uid)
                break
        budget = self.state.households.get(family)
        if budget:
            budget.member_uids.append(uid)
            budget.member_uids.sort()
        town.population += 1
        if self.equipment is not None:
            self.equipment.settle_kit(child, town)
        if self.npc_index is not None:
            self.npc_index(child)
        self.history.record("birth", f"{child.name} was born in {town.name}.", minute,
                            town.region_x, town.region_y, [uid, a.uid, b.uid], salience=10)

    def monthly_update(self, minute: int) -> None:
        month = minute // SEASON
        estates = EstateLedger(self.state, self.history, self._decide)
        towns = defaultdict(list)
        represented = defaultdict(int)
        pending = []
        # One pass over represented people replaces a town-by-world scan.
        for n in self.state.npcs.values():
            if not n.alive:
                if n.estate_minute < 0:
                    grave = self.state.graves.get("grave:" + n.uid)
                    # Loot retains priority on the body. Only the remaining
                    # purse is distributed at the following eligible boundary.
                    if grave and grave.grave_type == "body" and minute - grave.death_minute >= BODY_LIFETIME:
                        pending.append((grave.death_minute, n.uid))
                    elif not grave or grave.grave_type != "body":
                        # Legacy natural deaths may have paid heirs already.
                        widowed(self.state, n)
                continue
            if n.birth_minute >= 0:
                n.age = max(0, (minute - n.birth_minute) // (SEASON * 4))
            elif month % 4 == 0:
                n.age += 1
            represented[n.settlement_id] += 1
            if (n.age >= 18 and not n.migration_uid and n.settlement_id in self.state.settlements
                    and not n.uid.startswith(("bandit:", "office:"))):
                towns[n.settlement_id].append(n)
        for _, uid in sorted(pending):
            estates.settle(self.state.npcs[uid], minute)
        help_relatives(self.state, towns, minute, self._decide)
        for sid in sorted(towns):
            town = self.state.settlements[sid]
            self._match(town, towns[sid], minute)
            self._births(town, towns[sid], minute, represented[sid])
        self._mortality(minute)

    def _mortality_rolls(self, month):
        infected = {(d.region_x, d.region_y) for d in self.state.diseases.values() if d.infected > 0}
        for n in self.state.npcs.values():
            if not n.alive or n.migration_uid:
                continue
            town = self.state.settlements.get(n.settlement_id)
            risk = max(0, n.age - 65) * 2
            if town and (town.region_x, town.region_y) in infected:
                risk += 10
            yield n, town, hash_u64(self.seed, "npc-death", n.uid, month) % 1000 < risk

    def _mortality(self, minute: int) -> None:
        estates = EstateLedger(self.state, self.history, self._decide)
        deaths = [(n, town) for n, town, died in self._mortality_rolls(minute // SEASON) if died]
        # Deaths on one boundary can pass the same estate onward. Save key
        # ordering must not influence the resulting title holder.
        for n, town in sorted(deaths, key=lambda row: row[0].uid):
            n.alive = False
            if self.npc_index is not None:
                self.npc_index(n)
            if town:
                town.population = max(1, town.population - 1)
            gid = "grave:" + n.uid
            if gid not in self.state.graves:
                gx = (town.x if town else n.x) + hash_u64(self.seed, "grave-x", n.uid) % 9 - 4
                gy = (town.y if town else n.y) + hash_u64(self.seed, "grave-y", n.uid) % 9 - 4
                notable = any(o.holder_uid == n.uid or n.uid in o.previous_holders for o in self.state.offices.values())
                epitaph = f"{n.name}, {n.occupation}, died aged {n.age}"
                self.state.graves[gid] = GraveState(gid, n.uid, n.name, gx, gy, 0, minute,
                                                    "tomb" if notable else "grave", epitaph)
            salience = 50 if any(o.holder_uid == n.uid for o in self.state.offices.values()) else (
                30 if n.occupation == "scholar" else 16)
            self.history.record("death", f"{n.name} died at age {n.age}.", minute,
                                town.region_x if town else 0, town.region_y if town else 0,
                                [n.uid], salience=salience)
            estates.settle(n, minute)
