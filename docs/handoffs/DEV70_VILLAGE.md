# Dev70 — Working villages

## Try it

* Start a village game with seed `mill-road`. In Mistbrook, visit the fields
  and clinic during work hours. Introduce yourself, then inspect the visible
  resident. The activity display can show the current crop, product,
  carried cargo and time remaining. Leaving sight hides live details.
* In a newly furnished home, look for seating by tables, usable corners
  and a sitting area with clear access to the stairs. Previously saved
  furnishings and careers stay where the player left them.
* Right-click a visible tree, reed bed or mineable cave face to check the
  yield, time and tool. A walk to the resource costs additional travel time.
  In Farming, inspect moisture, health, soil nutrients, previous crop,
  seasons, seed sources and estimated yield. Use a hoe or digging stick to
  till. Water from a nearby freshwater source or well, or use carried
  clean water. Bone meal feeds the soil. Ripe crops return produce and seed.
* Stand beside an available fixture and open Crafting → Workshops. Search
  learned techniques by ingredient, station or output. Try **Ready only**.
  Adjust batches with **−** and **+**. Check total output, tools, material
  choice, shortages and work time before committing. A household hearth
  exposes learned campfire recipes. A busy, distant or obstructed fixture
  cannot be used. Timed process jobs and the separate meal menu remain outdoors.

![Two batches of cooked meat in the hearth workshop](../evidence/dev70/workshop.png)

This SDL capture uses a test hearth and a stocked pack. Two pieces of meat
make two cooked portions in 32 minutes at this character's skill level.

## What changed

* `settlement_roles.py`, `generation.py` and the region activation path
  place newly generated adults in missing trades where the plan supports
  them. Only duplicate or unsupported roles can be reassigned. Starting
  gear follows the final occupation. No new building or population ledger.
* `ai.py` and `interiors.py` keep guards near their posts, let residents
  finish leaving home after eating or resting and give work priority over
  optional recreation during a shift. Urgent needs still interrupt.
  Social partners come from the local neighborhood. A conversation changes
  both participants once when they actually meet. Inspection uses
  `npc_activity.py`. Home placement uses the existing furnishing data and
  floor plan, with alternate positions for cramped rooms and wall-side seats.
* `economy.py`, `professions.py` and `npc_commerce.py` assign available
  general labor when rounding left an equipped specialist short. Named
  workers fill existing labor slots. Purchases, physical station use, cargo,
  deposits and sales remain separate steps. Failed purchases release
  reservations. Farmers prioritize standing crops before surplus errands
  and start rows near the field gate.
* `cultivation.py` shares sowing and reaping rules. The v8 hourly and
  offline crop paths now compare temperature on the same 0–100 scale as
  regional farmland suitability. Older climate sampling is unchanged.
  Player tilling and irrigation use commands. The Farming menu reads
  existing soil and crop state. Gathering previews use the same calculation
  as harvesting, restricted to prepared and visible targets.
* `CraftCommand.batches` defaults to one. Both workbench tabs use the
  same quote and command. The terminal lists affordable quantities.
  Up to ten batches share a single material allocation, so a multi-unit
  ingredient can cover several pieces. Reusable catalysts are held once.
  Tagged materials retain their preference and the lot shares its material
  grade. Insufficient inventory cannot yield a partial batch. Tracked metal
  processes remain one at a time. Time uses starting equipment, skill and
  work conditions for the order.
* No new persistent fields, schema, geography or generation version.
  `player-crop-yield` uses cell and sowing time. Existing NPC crop and
  social namespaces remain in use. Filters and quantities are transient.
  Work remains tied to existing local reservations and aggregate labor.
  No global population scan in the new presentation paths.

## Evidence

| Check | Result |
| --- | --- |
| Generated Mistbrook, 37 residents, four named representatives | A fresh village gained a farmer and a supplied clinic worker. The earlier seed had no named farmer despite a field and barn. |
| 14-day town observation | 13 completed plantings, 60 tending actions, 11 harvests. Eleven storage transfers removed 36 beans and 16 seeds from the farmer's pack. Two ripe plots remained. The saved simulation reopened at minute 20,640 with the same four representatives and two plots. |
| Routine regression | In a two-day replay a guard who spent zero minutes on duty reached the post and logged 855 duty minutes after the home-exit fix. The longer test also exposed social needs displacing whole shifts. Before the priority fix the farmer left all three mature plots unpicked over 14 days. |
| Other settlements | Copied Frosthaven and Highford games showed smithing, mining, planting, brewing, clinic work, storage trips and sales. Availability still depends on inputs, labor and travel. |
| Controlled scenarios | The 720-minute timber chain produced nine bowls. The workshop scenario completed 127 batches across 13 processes. Five two-worker scenarios passed a full day of goods and cash conservation, including blocked access and contention. |
| Focused farmer test | The isolated farmer exercise deposited 40 beans, 44 cabbages and 34 seeds over 14 days. It omitted competing schedules and town economics. Use the town observation above for gameplay expectations. |

The town test used an observer at the settlement center on copied databases.
Each game minute included six free-movement updates at 1/12 s and the
ordinary minute advance. This was a simulation test, without player
survival decisions. The screenshot and pointer checks used SDL surfaces.

## Validation and next work

Local targeted groups passed with 169 village, economy and farming checks,
182 home, activity and harvest checks, 72 workbench and clock checks and
93 crafting, quality and item checks. The new regressions are in
`tests/test_dev70_*.py` and `tests/test_workbench_panels.py`.
Compilation, content and visual audits, representative save verification,
launcher import check and a 120-day single-seed smoke soak passed. The
launcher check did not create a GPU context.

Two older RC7 assertions also fail on the unmodified Dev69 baseline. One
expects attacks for all livestock, including pigs. One requires a stout
branch as an exact stone axe input despite the material tag system.
The larger mixed legacy run hit a Windows interpreter access violation.
Targeted reruns used CPU affinity or Python 3.13. The optional eight-worker
stress run exceeded 160 seconds. Full release validation remains open.

Next, trace a logging town's carpenter through buyer delivery, travel and
reload. Investigate late-shift idle time, ripe crops in declining condition
and the cost of crowded workshops. NPC watering still represents care time
without a vessel trip. Some occupations still use aggregate work. The
controlled timber result does not establish that every town has that chain.
