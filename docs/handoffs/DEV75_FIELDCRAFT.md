# Dev75 · Hunting, processing and the night watch

## Bringing home a kill

1. Stand beside a fallen animal. Open **Enter → Craft, build & farm → Carry or process a carcass**. Check the weight and quality. Extract embedded gear now or recover it when you debone the frame.
2. Shoulder one body weighing up to 50 kg including embedded equipment. A larger animal can be butchered in the field so you can take its lighter frame. Pack load includes the body. Set it down on open ground outside or take it through the door. A body left outside cannot be processed from inside.
3. Bring a cutting tool and stand within reach of a workbench or butcher table. Use **Process carried carcass** inside. Skin or pluck first to protect the covering. Inspect organs before jointing if you need specific parts. Damage, lost time, tools and training all matter. The body starts losing quality after two hours, deteriorates faster after a day and becomes unusable at 10% or less. Dropped remains disappear after 48 hours and leave recoverable gear behind.
4. Butcher, then debone. A clean, fresh pronghorn at a bench can give a haunch and ribs in place of five bulk meat portions. A smaller yield can give a loin. A bench also replaces a bone with a marrow bone on frames from animals of at least 8 kg. Finishing the frame closes the work and frees the carry slot.
5. Grill the ribs, roast the haunch or mix marrow with greens. Combine dried meat, berries and either herb marrow or rendered tallow for trail food. Use the normal recipe discovery and crafting system. Check nearby town boards for buyers before spending ingredients.

| Animal | Where to look | Other uses |
| --- | --- | --- |
| Pronghorn, 44 kg | Grass and scrub | Horn laminate and buttons, sinew, hide |
| Raccoon, 9 kg | Woodland, grass and wet banks | Ringtail grips, felt or tanned leather |
| Lynx, 21 kg | Forest, tundra and scrub | Spotted pelts for felt, hide or leather |
| Mallard, 2 kg | Marshes, floodplains, banks and grass | Plucked feathers for vanes and quills, poultry |

**Enter → Craft, build & farm → Dry, tan & preserve** shows the actual inputs and times. Alongside the four established jobs, dry three loin strips for eight hours, render two fat for three hours, tan three ringtail pelts with two bark for 18 hours, or cure two spotted pelts with two bark for 22 hours. Each job occupies one outdoor station. Collect the result from that location. A removed station returns the batch inputs at completion. Only the latest 30 completed jobs stay in the ledger.

Field dressing improves through skinning and anatomical harvest. Butchery improves through jointing and deboning. Each successful stage gives ten practice points. Recipes using either skill give four per completed batch. Each level costs 30 plus 15 times the current level and training stops at ten. The 20 new craft recipes also support existing skills. Twelve of the processes are available to NPC butchers and cooks through existing work, stock and fixture rules. These extend occupations. They do not make villagers hunt wildlife autonomously.

## After sunset

In full darkness an Ash Hound and a Briar Wight can approach a player outside on the surface. They use ordinary combat and can interrupt real-time travel. A blocked campsite can be quiet. Each of the two slots checks at most 24 prepared candidates at a distance of 10–15 cardinal steps once per solar night. The monsters drop no meat. Sunrise burns away any remaining attackers and frees lodged ammunition even after a long absence. Visible burns use a brief visual effect without setting the village on fire.

## Engineering notes

- `systems/ecology.py` samples terrain and climate together. Wild residents use the existing `cohort` and `individual` domains. If the bounded search fails, the animal remains in the cohort. Slot reuse now fills vacancies without replacing a wounded survivor. `systems/night_visitors.py` uses the new `night-visitors` domain and two stable IDs independent of wild populations. An indoor or underground night can pass without an encounter.
- `systems/processing.py` moves a single CarcassState between the spatial store and the player. `systems/fieldcraft.py` owns practice, weight and joint substitutions. `data/preservation.json` plus registry checks replace the inline timed-job list. Older unqualified job names still resolve. The existing `anatomy-harvest` domain is unchanged.
- Optional `carried_carcass`, `player_processing_xp` and `last_monster_night` default to no load, no progress and no active encounter. The character drops the body at death. Save schema 3, world generation and existing terrain versions remain unchanged. The verifier rejects malformed records and a carcass held in both locations.
- `tests/test_dev75_fieldcraft.py` covers kill, load, save, travel, menus, table yields, cooking, spoilage, skill progression, processing jobs, deterministic ecology, combat and offline dawn. Visual checks cover huntable animals, night visitors and the board. The RC8 sprite test now checks the same two domestic variants and twenty adult NPC sprites as the specialized catalog tests. It still requires at least four variants per wild species and verifies distinct paths.
- Follow up by measuring encounter pressure across seasons and watching how often stocked kitchens can acquire game. The 33-day observer measures village economics. It does not measure player survival against waves of enemies.

The character sheet shows levels, practice and the next threshold. The GPU sunlight check uses a prepared camp with its spreading ground fires cleared and the two spawned enemies positioned in sight. The [minute before sunrise](../evidence/dev75/first-light.png), [first light](../evidence/dev75/burn.png) and [two minutes later](../evidence/dev75/ash.png) show the same camera. The camp's real fire remains. The transient flash uses a light mask and animated sparks in the atmosphere pass. It creates neither a campfire sprite nor a gameplay fire.

[Original artwork and generation records](../archive/docs/handoffs/DEV75_ART.md)
