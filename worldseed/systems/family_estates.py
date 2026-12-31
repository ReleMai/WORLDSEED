"""Succession of real purses and existing civic titles. Inventory stays physical."""
from collections import defaultdict, deque

from .family_rules import ESTATE, evaluate


def _heirs(state, person):
    """Surviving spouse, then first living descendant on each branch.

    A grandchild can represent a deceased parent without displacing a living
    aunt or uncle. Each heir gets one share even if two paths reach them.
    """
    result = []
    seen = {person.uid}
    queue = deque([person.spouse_uid, *sorted(person.children)])
    while queue:
        uid = queue.popleft()
        if uid in seen or uid not in state.npcs:
            continue
        seen.add(uid)
        relative = state.npcs[uid]
        if relative.alive:
            result.append(relative)
        elif uid != person.spouse_uid:
            queue.extend(sorted(relative.children))
    if result:
        return result
    parents = [state.npcs[u] for u in sorted(set(person.parents)) if u in state.npcs and u != person.uid]
    if any(p.alive for p in parents):
        return [p for p in parents if p.alive]
    siblings = {u for p in parents for u in p.children}
    return [state.npcs[u] for u in sorted(siblings) if u in state.npcs and state.npcs[u].alive]


def widowed(state, person):
    partner = state.npcs.get(person.spouse_uid)
    if not partner or partner.spouse_uid != person.uid:
        return
    # Record undated legacy unions before releasing the active spouse slots.
    for a, b in ((partner, person), (person, partner)):
        a.marriages.setdefault(b.uid, -1)
        a.kinship[b.uid] = "late_spouse" if not b.alive else "surviving_spouse"
        a.spouse_uid = ""


class EstateLedger:
    """Index only on a death. Reuse during mass mortality, including onward transfers."""

    def __init__(self, state, history, decide=evaluate):
        self.state = state
        self.history = history
        self.decide = decide
        self.claims = None

    def _index(self):
        self.claims = defaultdict(set)
        self.fittings = defaultdict(list)
        self.residences = defaultdict(list)
        for prop in self.state.properties.values():
            town = self.state.settlements.get(prop.settlement_id)
            owner = town.property_owners.get(prop.uid, prop.owner_uid) if town else prop.owner_uid
            self.claims[owner].add((prop.settlement_id, prop.uid))
            for uid in prop.occupants:
                self.residences[uid].append(prop)
        # Unmaterialized town claims have no local property projection yet.
        for town in self.state.settlements.values():
            for key, owner in town.property_owners.items():
                self.claims[owner].add((town.uid, key))
        for door in self.state.door_security.values():
            self.fittings[door.property_id].append((door, "owner_uid"))
        for store in self.state.containers.values():
            if store.kind == "property":
                self.fittings[store.property_id].append((store, "owner"))
        for plan in self.state.interiors.values():
            self.fittings[plan.building_id].append((plan, "owner_uid"))
            for fixture in plan.furniture:
                self.fittings[plan.building_id].append((fixture, "owner_uid"))
        # Transfer the decedent's keys for the inherited property only. Never
        # duplicate a lock or invalidate copies in another person's possession.
        locks = {fixture.lock_uid: key for key, entries in self.fittings.items()
                 for fixture, _ in entries if getattr(fixture, "lock_uid", "")}
        for physical_key in self.state.physical_keys.values():
            if physical_key.lock_uid in locks:
                self.fittings[locks[physical_key.lock_uid]].append((physical_key, "owner_uid"))

    def retitle(self, town, prop, buyer):
        """Sell the existing structure and its fittings. No relocation or new keys."""
        if self.claims is None:
            self._index()
        from .real_estate import storage_holder
        seller = prop.owner_uid
        prop.owner_uid = town.property_owners[prop.uid] = buyer
        if seller != buyer:
            prop.note(self.state.clock_minute, "sale")
        keeper = storage_holder(prop)
        for fixture, attr in self.fittings.get(prop.uid, ()):
            # The tenant's provisions and workshop stocks do not go with the deed.
            if attr == "owner":
                if getattr(fixture, attr) in (seller, town.uid):
                    setattr(fixture, attr, keeper)
            elif getattr(fixture, attr) == seller:
                if hasattr(fixture, "copied_from_uid") and keeper != buyer:
                    continue
                setattr(fixture, attr, buyer)
        self.claims[seller].discard((town.uid, prop.uid))
        self.claims[buyer].add((town.uid, prop.uid))

    def _transfer(self, person, heirs, minute):
        if self.claims is None:
            self._index()
        for residence in self.residences.pop(person.uid, ()):
            residence.occupants.remove(person.uid)
        titles = defaultdict(int)
        for index, (sid, key) in enumerate(sorted(self.claims.pop(person.uid, ()))):
            town = self.state.settlements.get(sid)
            prop = self.state.properties.get(key)
            # Ownership never teleports an heir, evicts a tenant or changes locks.
            residents = [h for h in heirs if h.home_id == key]
            candidates = residents or heirs
            owner = candidates[index % len(candidates)].uid if candidates else sid
            if town:
                town.property_owners[key] = owner
            if prop:
                prop.owner_uid = owner
                prop.note(minute, "succession")
            for fixture, attr in self.fittings.get(key, ()):
                if getattr(fixture, attr) == person.uid:
                    setattr(fixture, attr, owner)
            self.claims[owner].add((sid, key))
            titles[owner] += 1
        for index, ship in enumerate(sorted((s for s in self.state.merchant_ships.values()
                                             if s.owner_uid == person.uid), key=lambda s: s.uid)):
            # Cargo and the buyer's escrow are never part of the owner's estate.
            ship.owner_uid = heirs[index % len(heirs)].uid if heirs else ship.home
            titles[ship.owner_uid] += 1
        return titles

    def settle(self, person, minute):
        if person.alive or person.estate_minute >= 0:
            return
        heirs = _heirs(self.state, person)
        town = self.state.settlements.get(person.settlement_id)
        copper = person.wealth
        shares = self.decide(ESTATE, range(len(heirs)), copper) if heirs else ()
        titles = self._transfer(person, heirs, minute)
        widowed(self.state, person)
        person.estate_minute = minute
        home = self.state.households.get(person.family_uid)
        if home and person.uid in home.member_uids:
            home.member_uids.remove(person.uid)
        if heirs or town:
            person.wealth = 0
        if not heirs and town:
            town.wealth += copper
            if copper:
                self._flow(person, minute, copper, outgoing=True)
        for heir, amount in zip(heirs, shares):
            heir.wealth += amount
            if amount or titles[heir.uid]:
                heir.memories.append(dict(type="inheritance", subject=person.uid, minute=minute,
                                          copper=amount, titles=titles[heir.uid], salience=35, valence=0))
                del heir.memories[:-40]
            if amount and person.family_uid != heir.family_uid:
                self._flow(person, minute, amount, outgoing=True)
                self._flow(heir, minute, amount, outgoing=False)
        if (heirs or town) and (copper or sum(titles.values())):
            recipients = ", ".join(h.name for h in heirs) if heirs else town.name
            self.history.record("inheritance",
                                f"{person.name} left {copper} copper and {sum(titles.values())} "
                                f"property titles to {recipients}.",
                                minute, town.region_x if town else 0, town.region_y if town else 0,
                                [person.uid, *(h.uid for h in heirs)], salience=24)

    def _flow(self, person, minute, amount, *, outgoing):
        home = self.state.households.get(person.family_uid)
        if home is None:
            return
        if outgoing:
            home.total_spent += amount
        else:
            home.total_income += amount
        home.ledger.append(dict(minute=minute, kind="bequest" if outgoing else "inheritance",
                                member=person.uid, amount=amount, items={}))
        del home.ledger[:-80]
