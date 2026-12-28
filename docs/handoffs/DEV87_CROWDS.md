# Dev87 • Door traffic and household routines

## Access and activity

- The population binder keeps valid homes and jobs. It offers surplus residents of crowded barracks, inns and camps vacant municipal homes with actual beds, preferring short commutes. No goods move during reassignment. A storage delivery or other committed transfer preserves its address. New assignments exclude player homes.
- NPC walks in `ai`, `free_movement` and `npc_portals` select an authorized, passable entrance to the intended property. Nearby arrivals get priority by arrival minute and stable ID. Later arrivals seek separate passable waiting places away from the threshold. Ordinary timed waits can move aside without losing their timer.
- `interiors` and `npc_visits` handle actual crossings, unoccupied destinations, household routines and public visits. Visitors walk to service points before the existing activity clock runs. Commerce, meals and market work check the correct market building and actual arrival. Existing inventory, storage and job systems retain custody and payment authority.
- The visible result is residents moving through doors, studying, working, trading and resting in their rooms. No new controls.

## State and cost

Queue ticket, selected door, waiting point and visit destination are optional fields of the existing NPC task. They expire with it. Existing saves can upgrade active walks and scheduled doorstep waits on their next local ticks. Public visits require the modern shell contract (settlement plans 14+). No schema, world generation, or random namespace changes.

The local scheduler uses nearby spatial buckets and a bounded waiting radius. Interior routes reuse their destination and stop searching when the target is discovered. In one copied-city probe, 180 profiled NPC ticks averaged 18.2 ms with a 146 ms peak. These measurements exclude rendering, interpolation and other simulation systems.

## Verification and limits

- `tests/test_dev87_crowds.py` exercises priority, queue round-trip, two-door use, lock permissions, timed effects, idle clearance, market arrival, assignment safety and segment geometry. Bounded related runs passed 204 tests and six frontage tests. A further 45 tests passed after the newcomer property check.
- A city save copy produced 72 residents with 72 distinct addresses and bed IDs across 18 workplaces. Over 180 NPC minutes with walking interpolation, 55 residents entered buildings in 90 crossings. Archive doors recorded nine and seven entries, market doors six and four. Both sampled exterior clusters were empty at minutes 120, 150 and 180.
- A separate 150-minute evening probe raised fatigue and requested rest for available residents. Fifty residents were observed resting at home. At the end 53 were inside their assigned home. Both resulting checkpoints passed `verify_save.py`.
- Probes ticked NPCs and scheduled locks directly. They do not cover full economic catch-up. Crowds can still form where no legal alternate routes, waiting places or vacant homes exist. Some routes needed retries. Two earlier Windows processes exited with native errors during grouped tests and an initial load. Separate reruns passed. Root cause unconfirmed.
