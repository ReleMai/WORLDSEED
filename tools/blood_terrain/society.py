"""Scoped live society calculations. Python retains ownership of every mutation."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from copy import copy
from unittest.mock import patch

from tools.blood_terrain.society_body import bind_body
from tools.blood_terrain.society_work import bind_work
from tools.blood_terrain.society_public import bind_public
from worldseed.core.rng import hash_u64


_STAGES = ("energy", "attacks", "bleeding", "emergence", "outbreaks",
           "mortality", "factions", "crafting", "construction", "migration",
           "player_hits", "creature_hits", "materials", "finishes", "rooms",
           "watch", "charges", "dialogue", "standing", "intimidation", "legends", "archives")
_ENERGY = ("digestion", "survival", "residents")


@contextmanager
def society_batches(sim, client, verify=False):
    """A failed request returns control before any affected object is changed."""
    stats = dict.fromkeys((*_STAGES[1:], *_ENERGY, "batches", "verified", "fallback", "errors", "dll_ns"), 0)
    disabled = False

    def request(mode, header, rows, words, valid, reference, *, supported=True, project=None):
        nonlocal disabled
        if (disabled or not supported or not 1 <= len(rows) <= 240000 or not 1 <= words <= 240000
                or any(type(v) is not int or abs(v) > 1000000 for v in header)
                or any(type(v) is not int or abs(v) > 1000000 for v in rows)):
            stats["fallback"] += 1
            return None
        stage = _ENERGY[header[0]] if mode == 0 else _STAGES[mode]
        try:
            values, ns = client.simulation("ws_society_v1", array("i", (mode, *header)), array("i", rows), words)
            output = tuple(values)
            if len(output) != words or any(type(v) is not int for v in output) or not valid(output):
                raise ValueError(f"invalid {stage} result")
        except (OSError, EOFError, RuntimeError, ValueError, TypeError):
            disabled = True
            stats["errors"] += 1
            stats["fallback"] += 1
            if verify:
                raise
            return None
        if verify:
            observed = project(output) if project else output
            expected = reference() if project else tuple(reference())
            if observed != expected:
                raise AssertionError(f"Blood {stage} differs from Python")
            stats["verified"] += 1
        stats["batches"] += 1
        stats["dll_ns"] += ns
        stats[stage] += 1
        return output

    with ExitStack() as scope:
        bind_body(scope, sim, request)
        bind_work(scope, sim, request)
        bind_public(scope, sim, request)
        if getattr(sim, "disease", None):
            _health(scope, sim.disease, request)
        if getattr(sim, "family", None):
            _population(scope, sim.family, request)
        if getattr(sim, "migration", None):
            _migration(scope, sim.migration, request)
        if getattr(sim, "factions", None):
            _military(scope, sim.factions, request)
        try:
            yield stats
        finally:
            disabled = True
            client = None


def _health(scope, system, request):
    exposure = system._emergence_scores
    counts = system._outbreak_counts

    def scores(town, diseases, minute):
        if not diseases:
            return ()
        season = system._season(minute)
        flags = [int(season in d.season_bias) + 2 * ("waterborne" in d.transmissions) for d in diseases]
        header = town.population, town.homeless, town.food_stress, town.sanitation
        result = request(3, header, flags, len(flags), lambda v: min(v) >= 0,
                         lambda: exposure(town, diseases, minute), supported=min(header[:3]) >= 0)
        return exposure(town, diseases, minute) if result is None else result

    def outbreak_counts(town, outbreak, disease, minute, healers, medicine, roll):
        flags = int("waterborne" in disease.transmissions)
        if "vector" in disease.transmissions and system._season(minute) in ("summer", "autumn"):
            flags |= 2
        rows = (town.population, town.homeless, town.housing_capacity, town.sanitation, town.quarantine_level,
                outbreak.infected, outbreak.immune, outbreak.contagiousness, outbreak.severity, flags,
                disease.illness_hours, disease.mortality_permille, healers, medicine, roll)

        def reference():
            return counts(town, outbreak, disease, minute, healers, medicine, roll)

        def valid(v):
            return (min(v) >= 0 and v[0] <= max(0, town.population - outbreak.infected - outbreak.immune)
                    and v[1] + v[2] <= outbreak.infected)

        result = request(4, (), rows, 3, valid, reference,
                         supported=min(rows) >= 0 and rows[0] > 0 and max(rows[7], rows[8], rows[11]) <= 1000
                         and roll < 1000)
        return reference() if result is None else result

    scope.enter_context(patch.object(system, "_emergence_scores", scores))
    scope.enter_context(patch.object(system, "_outbreak_counts", outbreak_counts))


def _population(scope, system, request):
    mortality = system._mortality_rolls

    def rolls(month):
        state = system.state
        # Heirs, wealth, graves and historical events still resolve sequentially.
        # Only the hazard and already named deterministic rolls are independent.
        infected = {(d.region_x, d.region_y) for d in state.diseases.values() if d.infected > 0}
        people = []
        rows = []
        for npc in state.npcs.values():
            if not npc.alive or npc.migration_uid:
                continue
            town = state.settlements.get(npc.settlement_id)
            exposed = town is not None and (town.region_x, town.region_y) in infected
            roll = hash_u64(system.seed, "npc-death", npc.uid, month) % 1000
            rows.extend((npc.age, int(exposed), roll))
            people.append((npc, town))
            if len(rows) > 240000:
                # Let the shared packet guard count and delegate the whole pass.
                break
        if not people:
            return ()
        flags = request(5, (), rows, len(people), lambda v: set(v) <= {0, 1},
                        lambda: (int(died) for _, _, died in mortality(month)), supported=min(rows) >= 0)
        if flags is None:
            return mortality(month)
        return ((npc, town, bool(value)) for (npc, town), value in zip(people, flags))

    scope.enter_context(patch.object(system, "_mortality_rolls", rolls))


def _migration(scope, system, request):
    original = system._destination

    def choose(origin, towns):
        # Retain the constant-time gate for stable towns. Sending every town
        # as a potential destination here would turn a quiet month quadratic.
        if system._pressure(origin) < 45:
            return None
        # Departures reduce the population immediately. Re-read the remaining
        # beds for each origin so later destinations see that exact change.
        others = sorted((t for t in towns if t.uid != origin.uid), key=lambda t: t.uid)
        if not others:
            return None
        rows = []
        for t in (origin, *others):
            faction = system.state.factions.get(t.faction_id)
            rows.extend((t.food_stress + system._strain.get(t.uid, 0), int(bool(faction and faction.at_war)),
                         t.homeless, t.wealth, t.population, system._beds(t), system._distance(origin, t), 0))

        def reference():
            choice = original(origin, towns)
            if choice is None:
                return -1, 0, 0
            town, pressure, count = choice
            return others.index(town), pressure, count

        def valid(v):
            i, pressure, count = v
            if v == (-1, 0, 0):
                return True
            if not (0 <= i < len(others) and 45 <= pressure <= 100 and 1 <= count <= 12):
                return False
            beds = system._beds(others[i]) - others[i].population
            return beds > 2 and count <= min(origin.population, beds)

        reply = request(9, (), rows, 3, valid, reference, supported=min(rows[4::8]) >= 0)
        if reply is None:
            return original(origin, towns)
        if reply[0] == -1:
            return None
        return others[reply[0]], reply[1], reply[2]

    scope.enter_context(patch.object(system, "_destination", choose))


def _military(scope, system, request):
    original = system._fund_factions
    grain, iron = "core:wheat", "core:iron_bloom"

    def fund(factions, minute):
        if not factions:
            return
        state = system.state
        groups = {f.uid: [] for f in factions}
        posts = dict.fromkeys(groups, 0)
        for town in state.settlements.values():
            if town.faction_id in groups:
                groups[town.faction_id].append(town)
        for post in state.border_posts.values():
            if post.active and post.controlling_faction_id in posts:
                posts[post.controlling_faction_id] += 1
        rows = []
        words = 0
        supported = len(factions) == len(groups) <= 1024
        for f in factions:
            towns = groups[f.uid]
            rows.extend((f.manpower, f.military_supply, f.war_exhaustion, f.power,
                         len(f.at_war), posts[f.uid], len(towns)))
            words += 5 + 3 * len(towns)
            population = wealth = 0
            for town in towns:
                population += town.population
                wealth += town.wealth
                tax = town.law.get("tax", 5)
                supported &= tax <= 1000
                rows.extend((town.population, int(getattr(town, "frontier_status", "core") == "contested"),
                             town.stocks.get(grain, 0), town.stocks.get(iron, 0), town.wealth, tax))
            supported &= len(towns) <= 4096 and max(population, wealth) <= 100000000

        def reference():
            shadow = copy(system)
            shadow.state = copy(state)
            shadow.state.settlements = {key: copy(town) for key, town in state.settlements.items()}
            for town in shadow.state.settlements.values():
                town.stocks = town.stocks.copy()
            copies = [copy(f) for f in factions]
            original.__func__(shadow, copies, minute)
            for f, after in zip(factions, copies):
                yield from (after.manpower, after.military_supply, after.war_exhaustion, after.power,
                            after.treasury - f.treasury)
                for town in groups[f.uid]:
                    changed = shadow.state.settlements[town.uid]
                    yield from (town.stocks.get(grain, 0) - changed.stocks.get(grain, 0),
                                town.stocks.get(iron, 0) - changed.stocks.get(iron, 0),
                                town.wealth - changed.wealth)

        def valid(v):
            if min(v) < 0:
                return False
            k = 0
            for f in factions:
                men, supply, fatigue, power, revenue = v[k:k+5]
                if men < f.manpower or fatigue > 100 or not 1 <= power <= 200:
                    return False
                k += 5
                available = f.military_supply
                for town in groups[f.uid]:
                    food, metal, take = v[k:k+3]
                    if (food > min(3, town.stocks.get(grain, 0)) or
                            metal > min(1, town.stocks.get(iron, 0)) or take > town.wealth):
                        return False
                    available += food + metal * 3
                    revenue -= take
                    k += 3
                if revenue or supply != (max(0, available - max(1, men // 15)) if f.at_war else available):
                    return False
            return True

        reply = request(6, (len(factions),), rows, words, valid, reference,
                        supported=supported and min(rows) >= 0)
        if reply is None:
            return original(factions, minute)
        k = 0
        for f in factions:
            f.manpower, f.military_supply, f.war_exhaustion, f.power, revenue = reply[k:k+5]
            f.treasury += revenue
            k += 5
            for town in groups[f.uid]:
                food, metal, take = reply[k:k+3]
                if food:
                    town.stocks[grain] -= food
                if metal:
                    town.stocks[iron] -= metal
                town.wealth -= take
                k += 3

    scope.enter_context(patch.object(system, "_fund_factions", fund))
