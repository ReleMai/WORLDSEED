# Deep workings and mine water

[Mine to harbor design](../research/MINES_AND_WATER.md) · [Profession buildings](PROFESSION_HOUSES.md) · [Blood preview and build](BLOOD_TERRAIN.md)

## Playing the update

Open **Enter → Work**. A survey takes ten game minutes. On bare ground it sounds the next layer for rock or a hollow. At a cave mouth it examines the first landing. Underground it reports the closest reachable seam and any exposed aquifer in range. Follow the first bearing, then survey again around corners. A buried room's contents stay hidden.

Sink a shaft with a readied pick and two wood. At the lowest landing the same action extends the ladder. A broken aquifer releases water even when mined sideways. A landing at 220 out of 255 blocks descent. From one level above, use **Bail the shaft** with a waterskin, bowl or pot. Each 15-minute lift moves up to 64 units. A neighboring open irrigation channel takes uncontaminated water first, up to its actual free capacity. Otherwise water goes onto a neighboring open tile. There is no drain into an invented storage pool.

## Worker and freight handoff

The mine looks at nearby natural entrances and player-dug mouths up to 32 tiles from the settlement. Workers check each intervening ladder, skip impassable faces, take account of wet footing and favor the output of their assigned production process. If another miner already reserved a face, a worker tries the next available candidate. Distant labor uses the existing named-worker replacement rule.

An extraction requires the actual worker on the reserved stand beside the live face. A flooded stand or an already depleted vein produces nothing. Ore leaves the terrain through a world delta and enters carried inventory. The worker returns to real storage. A partial unload leaves the rest on the worker and the trip open. Only accepted goods reach the existing surplus sale planner. Market sales and downstream shipping must debit their own actual stock. A deposit never credits aggregate stock a second time.

## Implementation and parity

The playable Python implementation uses [mine_survey](../../worldseed/systems/mine_survey.py), [mine_water](../../worldseed/systems/mine_water.py) and [mining_profession](../../worldseed/systems/mining_profession.py). The optional Blood preview dispatches [workings.blood](../../tools/blood_terrain/workings.blood) through the existing isolated nature worker. Python still owns terrain reads, reservations, inventory, clocks and all writes.

| ws_nature_v1 mode | Blood decision | Bound |
| --- | --- | --- |
| 17 | Gravity, lateral equalization, capacity and retained water | Existing wet cells and at most five immediate neighbors each. Gravity moves at most 64. Each lateral transfer moves at most 16. New inflow cannot move twice. |
| 18 | Face price, desirability, time and carry-limited quantity | Up to 128 candidates per planning pass. A second check at completion uses live carrying capacity and water. |
| 19 | Shortest walking distance and initial direction around rock and flooded tiles | Up to six surveyed levels per planning pass, radius 12 for miners and 10 for players. |

The new sparse underground reader honors pinned edits, saved deltas, cached chunks and historical site overlays. The nearby shaft query reads at most nine local surface delta sets. Neither changes world generation. The existing fluid, irrigation, terrain, mining trip and transfer records persist as before. There is no schema change, new persistent index or new random stream. Existing miner skill and target tie domains remain in use.

## Verification and limits

[Deep workings tests](../../tests/test_deep_workings.py) compare the actual DLL and Python across square cave windows from 3 to 37 cells, 256 face quotes including every standing-water depth, a two-stage ore deposit and twelve fluid boundaries. The flood starts with 769 units and preserves every unit despite reversed insertion order. The test checks complete state dictionaries, tasks and terrain edits, with fallback and worker errors required to be zero. Other checks cover a real player command sequence, hidden loot, competing workers, blocked paths, site geometry, pending excavation and channel capacity. [Menu tests](../../tests/test_ui_rc2.py) exercise selection and Escape.

This is local finite water. Incompatible fluids remain separate. Natural rivers, the sea and channel intake still use their existing systems. For automatic lifting, see [powered mine drainage](POWERED_DRAINAGE.md). Persistent aquifer recharge, support decay and underground carts remain open work. The worker search budget can leave a deeper or more distant seam for a later expedition. A flooded landing can delay a trip until it drains. Follow-up work should measure planning latency in a busy mining settlement, then exercise interrupted trips and onward freight in a long live save. These checks make no frame-rate claim.
