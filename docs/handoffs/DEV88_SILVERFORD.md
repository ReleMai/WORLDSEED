# Dev88 · Silverford waterfront

## Playing

- Build opens the shared designer. Choose a house style and attach rooms, select Exterior for ordinary outdoor work and tilling a farm plot, or select Ports & ships. A dock needs an explored water footprint and a clear entry facing land or a completed pier. Rotate the preview at the shoreline. Pay from your pack, then add further sections as supplies allow. A skiff must have a fixed berth. Walk aboard, move over water and step back onto shore or a deck to leave the vessel.
- Right-click a house for Owner, Work and Belongings. Ask a resident, investigate a bench or inspect accessible storage. Dates distinguish observations from live information. Walk out through a threshold. Right-click overlapping scenery to reach the other visible targets there.
- Open Journal for places, records, chronicle, knowledge, faith, magic and the ledger. World keeps local and society actions. Options includes Help and settings. Open a visited town from Map for Settlement Information. Only discovered cells and their labels appear. Housing, hunger and disease warnings belong to that town.
- In Crafting, Queue and Jobs sit in the right pane. In Discovery, try two clay samples within reach of a pottery wheel. A valid nearby station can now resolve a field trial even after an earlier hint. Materials, knowledge and actual access still matter.
- Sprinting costs two stamina per tile traveled, including partial steps. Standing still or pushing against a wall is free. Sneak keeps its own pace. Timed gathering reserves the resource immediately and awards items, discovery and order credit at completion.

## Engineering

- `systems/ports.py` validates designs and charges construction costs through the building system. The existing blueprint command carries the draft. Planks and fittings occupy ordinary structure cells. Crates use normal containers, nets use fishing access and racks use the drying station. Sailing relocates the same skiff only on accepted water steps. The new art is reproducible with `tools/draw_pier_art.py`. There is no background ship simulation or separate inventory.
- Drafts, fractional sprint debt and open UI state are transient. Saved ports reuse structure and inventory records. No new RNG stream for docks, world generation or schema changes. Only the prepared design footprint and local occupants are queried. The detached map projection is filtered at opening. It fails closed without a discovery source.
- For housing fields, privacy, item conservation and new deterministic namespaces see [Households](DEV88_HOMES.md). For the art catalog and Gear incident see [Gear](DEV88_GEAR.md). For the animated thresholds, weather and hit testing see [Scenes](DEV88_SCENES.md).
- The frozen game now keeps a bounded `logs/WORLDSEED_NATIVE.log` for fatal faults that bypass the normal exception report. The original native fault remains unexplained. Some unrelated local Windows tests also encountered sporadic Python faults. The affected groups passed separately. A repeated fault warrants checking the native log and Windows crash record.

## Development checks

- Bounded test groups passed, including 61 integrated feature checks, 91 building, water and gathering checks, 143 interface and launcher checks and 58 GPU and interaction checks. Groups overlap. The combined navigation run hit its 165 second deadline during repeated world setup and was split by test class.
- Checked all 242 station-based recipe signatures in the registry against eligible samples and the corresponding station. This verifies candidate coverage, with no blanket recipe unlock. The pottery test executes the trial with the wheel in reach.
- In a disposable copy of Silverford, supplied test materials and positioned the player at the shore. Built seven sections, walked across the new deck, boarded a skiff and sailed into open water. The saved checkpoint and a second copy with a learned shelf recipe both passed `tools/verify_save.py`.
- The skiff is a player-operated, single-cell craft. Larger fleets, NPC shipping and maritime trade remain separate work. Inspecting a house does not grant omniscient stock reports. This was targeted development validation. The full release and long economy gates remain outstanding.

## Integration follow-up

The first automated pass exposed three coverage gaps. The portal regression now reconciles first-entry goods to household transfers and checks for duplicate grants on return. The interior suite and household checks passed. The field-only crafting fixture now supplies an empty nearby-station lookup and retains all outcome and time assertions. Fatal stack recording wraps the existing entry point, keeping the complete load diagnostic and recovery path in `app.main`. The load, recovery, gathering, discovery and launcher group passed 98 checks. The packaging and discovery group passed 53 checks with some overlap. Both content and visual audits passed. The full navigation suite passed in groups of 45 and seven. The first candidate remained isolated from the installed build.
