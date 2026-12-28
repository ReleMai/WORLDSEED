# Dev80 settlement plans

## Founding and growth

New settlements use plan version 13. The planner reads founding population, prosperity and capital status from the settlement ledger. Later changes in population and wealth do not redraw the town. A v13 generated skeleton records its original population for the existing development log so even settlements without founding records can replay infill after a cache rebuild. The save schema and geography versions are unchanged. Explicit v1–12 plans retain their generators. Missing settlement metadata still means v10. V12 workyard repairs remain deltas.

## Streets and public works

- `settlement_districts.py` fits avenues, side streets and alleys around the existing common, gateway roads, production areas and farm lanes. A failed projection onto inaccessible shore is rebound to a reachable dry street end while preserving the route identity.
- Trade and public services cluster near the square. Workshops and the drill yard favor different approaches. New home assignments favor a shorter commute. Existing home and workplace bindings remain valid. Large craft shops use real secondary workstations where available. The `settlement-masonry` hash breaks ties for masonry upgrades.
- `settlement_works.py` places palisades or stone ramparts, gates on actual roads, street lanterns, archery targets and practice dummies. Walls stop at natural barriers. Narrow or unsuitable sites can omit a fortification or workshop. Gates are open passages. Training grounds are public patrol destinations. They grant no skill or equipment.
- Public works do not create property, storage, loot, jobs or housing. `physicalization.py` projects wall and gate identities through structure pieces, lamps and targets through fixtures and paved roads through cobble ground. Shell and household binding passes index the active plan's pieces once.
- Planning stays in the original regional bounds. The inhabited core has a maximum radius of 84 cells, with up to 160 residential lots and 80 lights. Full yards require continuous rails and a clear gate. Cramped plots remain open.

## Verification

Compilation and 125 targeted tests passed in the bounded runner. An earlier concurrent run produced a Python interpreter error. The complete rerun used a fresh bytecode cache.

`tests/test_dev80_plans.py` checks construction, wealth, regional route binding, public access, cache deletion and an exact pre-change v12 fingerprint. A bounded sweep used `tools.audit_settlement_layouts.inspect_skeleton` on five synthetic landscapes with populations 4, 14, 28, 45, 61, 110, 175, 310 and 600. All 45 passed the geometry, access, capacity and production checks. The five 600-person plans provided 618–632 housing places in 1.69–2.00 seconds of synthetic base planning each. Terrain and preparation time vary on real maps.

On a disposable copy of the coastal village from seed `copper`, rebuilding region (1, 4) retained both route IDs. Gateways resolved to (894, 2322) and (878, 2308). All street cells were dry and passable. The checks concern settlement generation and integration. They do not establish long-term economic balance.
