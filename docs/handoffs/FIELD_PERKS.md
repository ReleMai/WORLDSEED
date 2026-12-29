# Field disciplines

## Scope

The skill book reads the 16 field disciplines through `worldseed.systems.field_perks.TREES`. Each discipline has four paths and 20 abilities. Each ability has 12 ranks, for 240 purchases per discipline. Order within each tree determines its saved bit positions. Changes to those positions require a migration in the shared talent system.

* `harvest_perks` applies woodcutting, mining, foraging and naturalism to the real plant or rock face. A stable roll at a cell means a quote and the subsequent harvest agree. Tools, depletion and ownership checks still apply.
* `wild_perks` covers fishing gear, animal senses, aimed shots and carcass processing. Field carving unlocks joint cuts without a table. Hand plucking mallards works without a blade. Carving trades ordinary meat portions for cuts and marrow uses actual bones.
* `field_perks` defines construction, farming and salvaging. Player walls and beams can help hold up roofs, active hearths can warm shelters and new storage can hold more. Soil, seed and irrigation changes go through player farming commands. Salvage bonuses apply to the current project or paid quick recovery.
* `body_perks` describes medicine, swimming, survival, athletics and stealth. Examples include faster recovery for splinted bones, lower current-dependent stroke cost, better shelter drying, reduced trap injury, and reduced recognition in cover. Player medicine ranks are excluded from NPC wound recovery.

## State and timing

No additional save fields, world generation changes or persistent lookup tables. Queries read ranks from the shared player talent bits. All perk checks use the existing local candidate or current action. Some percentage changes round to a whole minute, point or cell. Time reductions have floors, and existing minimum damage and sight budgets apply. The balance of multiple maximized branches has not been tested in a long campaign.

The deterministic namespaces are `harvest.perk.v1`, `field.recovery.v1`, `swim.perk.v1`, `fish.bait.v1`, `fish.pressure.v1`, `dress.patch.v1`, `butchery.open.v1` and `butchery.marrow.v1`. Recovery after dismantling is capped by the material cost.

## Verification

`tests.test_field_perks` checks all catalog slots and harvest sources, samples effects across all disciplines, and covers conservation and one-use boundaries. Targeted fieldcraft, fishing, salvage, construction, movement, recovery and stealth regressions ran locally.
