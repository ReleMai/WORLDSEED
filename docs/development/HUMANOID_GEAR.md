# Shadows & Steel · Humanoid equipment

## Ownership and persistence

- `appearance.starting_gear(origin)` owns the creation preview and fresh clothing issue. Workshop and outlaw starts issue once when their special setup succeeds. Naked and Afraid starts empty. Saving a bare foot or an empty shirt slot preserves it. Loading old inventories grants no free items.
- The player wears a linen shirt beneath outerwear. Canvas trousers remain one pair. Each foot consumes one shoe or boot. A neutral singlet and shorts are the modest base, with no defense or item value. The four new item sprites come from `tools/field_gear/tailor.py`.
- `npc_equipment` issues from existing supply and founder endowments. Equipment references carried units, including two shoes. Noncombat occupations may reserve a knife as a sidearm while holding a work implement. Guard and field roles receive job equipment. The sidearm and shirt use the existing equipment map. Validation accepts both and counts physical units. No schema change.
- Frontier actors carry individual gear in their personal inventory. Captives start disarmed. Caravan crew use `road_gear` and the deterministic `caravan-livery` and portrait namespaces both before and after promotion to combatants. A broken charter gives its leader the actual remaining freight and purse.
- Knockout plunder and corpse looting validate every selected lot before any transfer. One exchange removes only selected personal goods and their worn references. Reserved freight stays committed. Surrender remains a single concession. Dead and recovering characters cannot immediately draw a replacement kit.

## Presentation

The articulated male and female figures drive Gear, field portraits, travel, combat, indoor and outdoor actors. Clothing attaches to the projected joints. A grounded Gear pose is cached independently of movement. Scars and hair follow the pinned face. The hook curls away from the wearer, with the guard and grip underneath the fingers. Timed work reads the chosen axe, pick or fishing implement once per command. Work cycles share poses within each tool family. The pose and tool cache are presentation data and never enter a save.

The legacy twenty bandit preview files and their package dependency were retired. Generic historical gallery assets remain available for catalog compatibility. Neither live actor path selects a profession image. Packaging verifies the actual wearable icons.

## Checks and limits

The bounded 21-module suite ran 172 tests in 70 seconds with zero failures and one skip. Python compilation passed.

Focused coverage includes `test_humanoid_equipment`, NPC inventory and save verification, real disarm and loot commands, every catalog wearable and weapon across eight headings, caravan identity, GPU material equivalence, both window sizes and packaging. A separate cold company-river start timed out after 100 seconds in generation before simulation setup. The prepared frontier fixture exercises the starting-kit and save path. A copied existing campaign passed `tools/verify_save.py`. The separate release pass covers frozen startup and a prepared scene.
