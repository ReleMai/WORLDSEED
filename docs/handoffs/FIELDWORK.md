# Fieldwork, livestock and surface trades

## Player farming

Use the Enter Action Hub's farm actions on open surface soil. Take a digging stick or hoe and dig a channel beside freshwater, then dig connected strips alongside planted beds. Water advances hourly. A channel can also receive rain, a manual fill from a nearby source or one carried clean water. Backfill a channel before building or planting there. Farm inspection shows the water level and whether a bank was surveyed. Pull weeds or clear vermin from an affected bed before pressure reduces growth and yield.

The field title is checked again when committing player work. NPCs share town fields and exclude player-owned parcels from both planning and completion. A sale while a worker is walking cannot consume that worker's seed or the buyer's crop. Crop and title checks occur outside the derived geometry cache.

## Water and crop authority

* `systems/irrigation.py` owns finite open-channel routing. The bed is sampled from physical elevation during digging. Each hour a surveyed freshwater bank adds 32 units while a loaded bank still qualifies. An unloaded bank retains the prior survey. A unit of exposed liquid rain contributes three, evaporation removes one and cell capacity is 100. Manual filling adds up to 35.
* Each four-way link transfers at most 24 units down the water surface gradient. Each adjacent living, unripe planted bed takes at most seven units up to 65% moisture. Stable north-to-south, west-to-east cell order and east/south/west/north edge order resolve competing requests. Each channel spends only its opening balance. Received water cannot cross a second link that hour. Branches can run dry. Overflow and backfilled water drain away.
* `systems/environment.py` applies water before hourly growth. Long advances resolve at most the last 24 hourly channel steps. Older time uses the existing coarse crop model. A multi-day jump can therefore differ from watching every hour. Simulation cost follows dug cells and their four neighbors, never a world-sized flood fill.
* `field_cycle.py` grows weeds in moist, seasonally viable beds every six hours. Developed crops attract vermin, faster in heavy weeds. These counters affect health and final yield through `cultivation.py`. Trapping clears crop pressure without introducing loot, a second wildlife population or a new physical enemy.
* `tools/blood_terrain/husbandry.blood` adds water transport (operation 4) and growth including pest pressure (operation 5) under the existing entry point. Python gathers weather, loaded neighbors and real beds, validates and applies outputs. The Python reference accepts the same integer rows. This does not replace regional hydrology or simulate river discharge, flooding, ocean intrusion or excavation depth.

## Physical labor and goods

1. Daily economic assignment selects an order. Individual work windows, movement, hunger, lunch, rest and travel time still govern attendance. The named worker replaces the corresponding aggregate reservation. Distant households and unobserved labor keep the existing aggregate simulation.
2. The worker obtains real supplies from carried inventory, authorized home/work stores or paid trade. Farmers can collect up to four seeds for open cells, buying extras only within half their purse. They prioritize harvest, then dry or damaged crops, pest control and planting. A well trip brings actual water. The destination bed is rechecked when the timed reservation finishes.
3. After cutting a ripe crop the worker carries both harvest and replanting seed. Over-capacity goods use the normal physical overflow path. Successful storage triggers an offer through `NPCCommerceSystem.after_deposit`. A worker walks a surplus load to a buyer. Household reserves, access, market demand and available cash can prevent a sale. Transfer records describe these movements and never own additional inventory.
4. These inputs can flow through the same market to millers, bakers and cooks, or from clay gatherers to potters and from miners to smiths. Seed saving consumes four wheat for two seeds at a shed, grain store or cellar. Literacy-gated parchment consumes one hide for three sheets at an appropriate desk. Both use existing workshop reservations, input recovery, fees and maker marks.

The current registry contains 334 settlement orders. `SettlementProfessionSystem` recognizes 331. `MiningProfessionSystem` owns the remaining quarrying, coal and iron extraction orders and prioritizes accessible physical faces. A miner can return a different exposed ore, including copper. Mineral preparation recipes continue through workshop orders. This is handler coverage. It does not establish that all orders are profitable, reachable, staffed or observed in one world.

| Work | Required authority | Actual result or constraint |
| --- | --- | --- |
| Farmer or herder | Occupied trough and adjacent, living domestic animal in its own planned pen | Feed costs one wheat. Hunger and thirst fall. Once daily a sufficiently fed sheep yields wool, doubled with hand shears, or poultry yields a feather. Other stock can be fed. There are no new milk or egg items. Farmers help after field work and surplus errands. |
| Fisher | Prepared shore, eligible fishing method and valid local species | The catch increases shared fishing pressure. Gear and habitat constrain success. The NPC gets the fish and practice, without player rewards. |
| Hunter | Actual nearby small wild animal with more than four in its cohort | A successful timed attempt removes one animal and decrements its cohort once. Domestic, wounded, notable, carnivorous and large animals are excluded. This is small-game hunting, without ranged combat or pursuit of moving prey. |
| Healer, fiber gatherer, clay gatherer | A mature and accessible natural resource | A shared depletion record removes the real patch. Herb bundling converts matching medicinal herbs. Fiber stripping uses the normal recipe when enough material exists. Clay gathering uses surface clay banks and never initiates a cave trip. |
| Woodcutter and underground miner | Existing tree overlay or cave terrain | The current extraction and transport paths remain authoritative. Exhaustion can leave a worker waiting for an accessible resource. |

Surface trades use resident sites within 16 steps of the workplace. Hunting queries a local 30-cell rectangle radius. A timed worker must occupy the correct approach at completion. Failed searches do not generate terrain. The derived field layout stores up to 16 plan/revision entries. No mutable crop or title decision is cached. Occupational services such as guard duty or religious attendance continue to use their own schedules and do not create commercial batches.

## Persistence and presentation

Save schema and generated geography are unchanged by these systems. `LivingWorldState.channels` stores x, y, bed, intake bits and water only for excavated cells. Backfilling removes the entry. Missing channels load empty. `CropPlot.weeds` and `vermin` default to zero. `CreatureState.last_product_day` defaults to -1. Validation checks bounds, keys and conflicting crops. Existing reservations and cargo preserve trips across saves. The new deterministic namespaces are `npc-fishing`, `npc-small-game` and `npc-resource-yield`.

GPU and software views orient the shared dry/wet furrow sprites from neighboring branches. Remembered terrain retains the last observed variant. New work labels and action poses use existing animation mechanisms. Inspection never schedules work or advances water.

## Verification

* 153 focused tests passed in the combined farm, conservation, profession, settlement, Blood and presentation pass. After adding clay, seed saving and parchment, an overlapping 89-test pass succeeded. An earlier run of that pass reported an intermittent tuple iterator error in `settlement_planner._path` during the specialist workshop city test. That test passed in the 153-test run and on rerun with the workshop suite first. The underlying cause remains unconfirmed.
* New suites are `tests.test_irrigation_channels` and `tests.test_outdoor_trades`. Direct farm fixtures now assert that both arrival and timed reservation completion are required. The optional Windows DLL test compared 192 channel batches, including a branching network and full crop state, against Python with zero fallback and error counts. Compilation and representative save verification passed.
* Eight in-game hours starting at 08:00 were replayed on private v18 save copies in Python and verified Blood mode. The player stood near the barn to keep work local. Authority comparisons matched at all eight hourly checkpoints per scenario. These are simulation replays, not rendered frame-rate measurements.
* Mistfield, population 34, began with four fields and 16 crops. Its farmer bought seed, planted two beds and sold surplus. A separate controlled replay set only existing crop maturity flags to true before the same shift. The worker harvested nine beans and four seed, deposited them and sold six beans in two transactions. The purse rose from 15 to 21. Natural ripening over a full season was not measured.
* Silverhaven, population 509, began with four fields and 16 crops. After secondary workshop support, one farmer gathered four wheat for seed saving and the other made three purchases and planted six bean beds. One sale posted. The seed-saving batch had not finished by 16:00. The 15 field job lookups averaged 0.296 ms in Python and 0.449 ms with native verification, including comparison overhead. No native errors or fallbacks were reported. These small samples do not establish a frame-time improvement.

Next checks should track failed approach paths, choose alternate reachable stations after repeated refusals and measure a full crop-to-caravan-to-city-to-village cycle under seasonal demand changes.
