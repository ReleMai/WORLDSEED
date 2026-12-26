"""Seeded land search for new v8+ worlds, before drainage is prepared."""
from heapq import heappop, heappush

from worldseed.core.coords import WorldPos


def land_sites(generator):
    """Yield the same ordered shortlist as a full climate scan, nearest first.

    Site penalties are nonnegative. A site cheaper than the next square
    ring cannot be displaced by any later sample, so a successful spawn
    need never evaluate distant mountains or oceans.
    """
    for limit, step in ((6144, 192), (12288, 384)):
        pending = []
        found = False
        for radius in range(0, limit + 1, step):
            for y in range(-radius, radius + 1, step):
                xs = range(-radius, radius + 1, step) if abs(y) == radius else (-radius, radius)
                for x in xs:
                    fields = generator.sample_fields(WorldPos(x, y))
                    if not 26500 <= fields.elevation <= 51500:
                        continue
                    found = True
                    score = radius + abs(fields.elevation - 35000) // 180
                    if fields.moisture < 22000:
                        score += 220
                    if not 17000 <= fields.temperature <= 56500:
                        score += 220
                    heappush(pending, (score, abs(x) + abs(y), x, y))
            while pending and pending[0][0] < radius + step:
                yield heappop(pending)
        if found:
            yield from sorted(pending)
            return
