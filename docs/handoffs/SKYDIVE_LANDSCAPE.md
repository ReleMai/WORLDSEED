# Skydive field, street and workyard playtest

## How to try this update

* Right-click a visible plant, select **Weed all plants** or **Harvest all plants**, then drag with the left mouse button. The preview counts eligible and skipped plots. Release inside the world to commit. Escape or a right-click dismisses selection. Escape during work interrupts the queue at a safe boundary. The player walks from plant to plant and spends the usual game minutes. Movement and work presentation run at 8× and the previous rate returns on exit.
* The queue contains at most 512 eligible plants inside 32 × 32 visible cells. Hidden crops, unauthorized harvests and newly replaced plants are excluded. Single-plant interactions retain the existing legal consequences. Work stops on combat, blocked paths, lost focus or a failed command. Completed work remains in the world.
* Inspect a visible chopping block from a distance or approach it to split wood. Splitting uses the existing Split Sound Wood recipe with the usual knowledge, tools and inputs. Adjacent blocks contribute eight points to the normal recipe speed calculation, subject to its floor and rounding. A timber stack or woodpile accepts a permanent contribution of one carried wood to local stocks. Water barrels draw one serving from the settlement's clean water for a thirsty player or an NPC who physically reaches a reserved drinking position. An empty town cannot supply a drink. Wells still supply irrigation and refills.
* Newly provisioned workyard crates prioritize the building's trade goods. Existing crates retain their items. Street traders continue to receive their rotating market assortment. Check the displayed lock state before trying to open a stall box.

## What the copied save showed

Hollowfield had 398 planted cells out of 1,303 cultivated cells at minute 3,329. Beans occupied 102 of 334 cells, cabbage 99 of 317, pumpkins 99 of 334 and wheat 98 of 318. Of these plants, 395 dated to minute 480. The town still held seed and had six farmers. Initial coverage depends on land and local resources. The initial sowing pass reserves part of each seed stock. The empty space was present in the simulation and was not a rendering cutoff. This snapshot cannot establish which field tasks delayed later planting.

Each of seven street stalls had its own wood storage box. A swept movement probe beside the clipped cottage north wall formerly stopped after 1.36 cells on a six-cell route at three grazing offsets. All three ran the full six cells after the fix. Exposed walls respect the player's foot radius while entrances and party walls stay solid. Standalone outdoor boxes use their base footprint. The GPU right-click path checks painted box pixels.

## Implementation and limits

* The shared surface_margins, road_edges, field_art, yard_art and fence_view components use actual neighboring pieces and the four 64 px PixelLab tiles. The GPU shader blends ground materials. Soft field margins preserve full furrows in adjoining plots. Road junctions share compacted aggregate. Plan version 23 and later keep the stronger paved course when local segments overlap. Crossing and dock identity takes priority. A diagonal fence rail can span a diagonal pair without cutting across an existing right angle. Rendering adds no road, gate or field cells.
* systems/field_orders exposes rank, select and execute. The Blood adapter replaces only integer visit ranking. The existing walk, weed and harvest commands retain movement, storage, bundles, permissions and clock authority. Selection uses the current view and never reveals unexplored cells. The queue is transient. Every destination is checked again before work. Ranking scans the remaining bounded selection at each step.
* systems/yard_work, npc_water, property_intrusion and the command dispatcher use existing settlement stocks, activity reservations and container IDs. Barrel and pile goods are town inventory, with no private pile ledger or individual barrel capacity. The update does not add a new NPC chopping animation or autonomous woodpile delivery route. There are no save schema, generation version or random namespace changes.
* New tests cover field orders, surface margins and yard work. The existing right-click harvest check now recognizes the exclusive heavy-bundle drop path.

## Verification

The final bounded run passed all 39 tests across yard_work, dev63_salvage_loot, field_orders, surface_margins, dev71_water and dev72_livelihoods. Earlier overlapping runs passed 51 presentation and field checks and 58 movement and interaction checks. A separate property schedule test flagged the changed inn hours for the justice workstream.

On a disposable copy, the Windows 1920 × 1080 GPU client rendered the market and field. Injected SDL mouse events selected and weeded three actual plants in 3.12 seconds, traveling two cells and spending 45 game minutes. This single-core diagnostic included Blood verification overhead. It is not a sustained frame-rate measurement. A staged yard trial confirmed both wood transfers and a barrel drink at five game minutes each, and an adjacent chopping bonus of eight. No source save was modified. A longer field-season trial and hands-on cancellation under load remain useful follow-ups.
