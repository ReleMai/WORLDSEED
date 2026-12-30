"""Daily wildlife demography and conservative dispersal between surveyed cells."""
from __future__ import annotations

from collections import Counter
from itertools import groupby
from operator import attrgetter
from typing import NamedTuple


class Survey(NamedTuple):
    cell: int
    diet: int
    count: int
    capacity: int
    reproduction: int
    mortality: int
    health: int
    energy: int
    disease: int
    birth_remainder: int
    death_remainder: int
    habitat: int
    protected: int
    present: int
    underground: int
    north: int
    west: int
    east: int
    south: int


_DIET = {"herbivore": 1, "omnivore": 2, "carnivore": 3}
_DIRECTIONS = ((0, -1), (-1, 0), (1, 0), (0, 1))


def needs_identity(creature, species):
    """An aggregate cannot own an individual's injury or the gear lodged in it."""
    return bool(creature.notable or creature.wounds or creature.embedded_projectiles
                or creature.hp < getattr(species, "max_hp", creature.hp))


def census(state, registry):
    present, protected = Counter(), Counter()
    for creature in state.creatures.values():
        if creature.cohort_key:
            present[creature.cohort_key] += 1
            if needs_identity(creature, registry.species.get(creature.species_id)):
                protected[creature.cohort_key] += 1
    # Legacy empty cells have no evidence of viable habitat. Do not generate
    # terrain to fill that gap or allow a migration into an unknown biome.
    members = sorted((c for c in state.cohorts.values() if c.count or c.habitat >= 12),
                     key=attrgetter("region_x", "region_y", "z", "species_id", "key"))
    index = {(c.region_x, c.region_y, c.z, c.species_id): i for i, c in enumerate(members)}
    rows = []
    for cell, (_, group) in enumerate(groupby(members, attrgetter("region_x", "region_y", "z"))):
        for c in group:
            sp = registry.species[c.species_id]
            neighbors = (index.get((c.region_x + dx, c.region_y + dy, c.z, c.species_id), -1)
                         for dx, dy in _DIRECTIONS)
            rows.append(Survey(cell, _DIET.get(sp.diet, 0), c.count, sp.carrying_capacity,
                               sp.reproduction, sp.mortality, c.mean_health, c.stored_energy, c.disease,
                               c.birth_remainder, c.death_remainder, 100 if c.habitat < 0 else c.habitat,
                               protected[c.key], present[c.key], int(c.z < 0), *neighbors))
    return members, rows


def local_capacity(species_limit, habitat):
    """Legacy surveys had no habitat score and used the unmodified species limit."""
    return max(1, species_limit * (100 if habitat < 0 else habitat) // 100)


def capacity(row):
    return local_capacity(row.capacity, row.habitat)


def _change(row, spring_to_winter, prey, omnivores, predators):
    n, k = row.count, capacity(row)
    if not n:
        return [0, row.health, row.energy, row.disease, 0, 0]
    season = 0 if row.underground else spring_to_winter
    breeding = 135 if row.underground else (170, 130, 90, 30)[season]
    load = n * 100 // k
    fed = load <= (65 if season == 3 else 95)
    if row.diet == 3:
        fed = prey + omnivores >= 3 * predators
    elif row.diet == 2:
        fed = fed or prey >= omnivores
    energy = min(100, row.energy + 5) if fed else max(0, row.energy - 8)
    disease = min(100, max(0, row.disease + (3 if load >= 90 else -2) + (2 if energy < 25 else 0)))
    health = max(20, row.health - 4) if energy < 25 or disease > 40 else min(100, row.health + 2)
    # Thousandths survive the day boundary. A small herd can grow or decline
    # even when no single day's expected number of births reaches one.
    births = row.birth_remainder
    if 2 <= n < k:
        if row.diet == 3 and fed:
            breeding += breeding // 5
        births += row.reproduction * n * (k - n) // k * min(health, energy) * breeding // 10000
    # Predators eat both groups. Sparse prey encounter fewer hunters and
    # omnivores share half the exposure of open-grazing herbivores.
    exposure = min(12, predators * 60 // max(1, 2 * prey + omnivores))
    threat = exposure * min(100, load) // (100 if row.diet == 1 else 200) if row.diet in (1, 2) else 0
    rate = min(1000, row.mortality + threat + max(0, 30 - energy) + disease // 3)
    deaths = row.death_remainder + rate * n
    count = max(min(row.protected, n), min(k * 2, n + births // 1000 - deaths // 1000))
    return [count, health, energy, disease, births % 1000 if count else 0, deaths % 1000 if count else 0]


def simulate(rows, season):
    result = []
    for _, group in groupby(rows, attrgetter("cell")):
        local = list(group)
        prey = sum(r.count for r in local if r.diet == 1)
        omnivores = sum(r.count for r in local if r.diet == 2)
        predators = sum(r.count for r in local if r.diet == 3)
        result.extend(_change(r, season, prey, omnivores, predators) for r in local)

    # Receivers finish below the emigration threshold. The same animals can
    # never travel multiple cells in a day, even across a dense chain of cells.
    for i, row in enumerate(rows):
        source = result[i]
        n = source[0]
        if n < 4 or n <= row.present or n * 100 <= 65 * capacity(row):
            continue
        space, destination = 0, -1
        for j in (row.north, row.west, row.east, row.south):
            if j < 0 or rows[j].habitat < 12:
                continue
            available = capacity(rows[j]) * 60 // 100 - result[j][0]
            if available > space:
                space, destination = available, j
        if space:
            moved = min(space, n - row.present, max(1, n // 12))
            receiver = result[destination]
            for field in (1, 2, 3):
                receiver[field] = (receiver[field] * receiver[0] + source[field] * moved) // (receiver[0] + moved)
            receiver[0] += moved
            source[0] -= moved
    return result


def commit(members, values):
    for cohort, row in zip(members, values, strict=True):
        (cohort.count, cohort.mean_health, cohort.stored_energy, cohort.disease,
         cohort.birth_remainder, cohort.death_remainder) = row
