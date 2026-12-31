# From mine to harbor

[Work buildings and measurements](../handoffs/PROFESSION_HOUSES.md) · [Simulation research](BLOOD_RESEARCH.md)

**Implementation update.** [The playable systems](../handoffs/MINE_TO_HARBOR.md) now include surveying, local flooding and drainage, ferry loads, and a skiff freight counter. [The fleet update](../handoffs/COASTAL_FLEETS.md) adds owner-funded shipping, [powered pumps](../handoffs/POWERED_DRAINAGE.md) and [permanent work](../handoffs/PLAYER_EMPLOYMENT.md). Generated civic piers, named deck crews, physical last-mile hauling and standing mine-specific supply contracts remain proposals.

**Original design direction.** The first playable goal is a contract for a shipment of iron from a flooded mine. A lumberjack has to supply braces, a crew has to make the underground route safe, and the mine has to choose between paying for drainage and abandoning a lower seam. The cheapest way to deliver the metal might be by water. Every delay should have a cause the player can find and change.

## 1. Improve existing simulation

| Foundation | Next change | Consequence the player can observe |
| --- | --- | --- |
| [Workplaces](../handoffs/PROFESSION_HOUSES.md) | Record shipment grade, apprenticeship and repair orders at the address, drawing from completed transactions. Let foresters and miners post standing orders for tools, food and lamp fuel. | A lost axe delays a timber shipment. The mine starts buying expensive braces elsewhere. |
| [NPC routing](../handoffs/BLOOD_NPC_TICKS.md) | Attribute every failed walk to a closed door, reservation, missing destination or moved obstacle. Offer a small number of approach positions at crowded chests, loading bays and hoists. | Crews can queue and carry loads in shifts. Record the oldest wait and prove that no worker loses a claim to an invisible actor. |
| [Freight](../handoffs/SHOP_FREIGHT.md) | Give a player or upstairs shop a pickup agreement with a named carrier. Require a key, an agreed handoff place, a visible walk and a receipt. | When a carrier misses departure the crate stays with its current custodian. A shop can pay for a second trip. |
| [Fishing](../../worldseed/systems/fishing.py) | Current fishing pressure reduces eligible species weights to a minimum of one. Add spawning habitat, juvenile cohorts, migration and temporary exhaustion. | A depleted inlet can recover during a seasonal closure. Costly fresh fish creates demand for smoked river fish. |
| [Existing irrigation](../../worldseed/systems/irrigation.py) | Track clean inflow, mineral load, downstream withdrawals, sluice condition and maintenance. Keep water on prepared channels and mapped catchments. | A mine can fund a settling pond or face compensation claims from downstream farm families. |

## 2. A working underground economy

### Surveyors and mineral rights

[Current miners](../../worldseed/systems/mining_profession.py) already select actual cave faces using distance, depth and unit value. Add two skills, prospecting and assaying. A prospector sells a map of an observed vein with a confidence range. An assay spends a sample and narrows that range. A civic claim names the existing entrance, known workings and royalty shares. Families can inherit the claim, lease extraction rights or pledge a share of output for equipment. Hidden ore remains hidden until a real survey. Reserve any change to generated geology for a separately versioned generator.

**First test.** Two miners bid for the last face. One gets the reservation. A player's earlier extraction leaves a depleted face, and the assay cannot turn the sample into a second ore unit.

### Shafts, timber and hauling

Current vertical trips validate the destination connector and charge time for depth. Use a shared, level-by-level graph over the cave entrances, ladders, player excavations and structure deltas. Mark damp spans, distance to support, lamp coverage and escape distance. Put a winding crew, timber braces, mine carts, rope wear and tool repair on existing job reservations. A crew unable to reserve a safe return must refuse the descent and explain which span is missing. No invisible underground travel through a blocked connector.

**First test.** Follow a log from a felled tree into the lodge, through a joinery batch and onto a mine support. Break one stair while a crew is below. The lost connection stops cart traffic and creates an actual rescue or repair opportunity.

### Flooded workings and buried districts

The [current cell flow](../../worldseed/systems/environment.py) descends only into an existing fluid cell, chooses a lateral neighbor by coordinate parity and caps received volume. First make transfers respect solid rock and available capacity. Keep a rejected transfer at the source. Then model seepage, pumps, cisterns, drained shafts and overflow to connected surface channels. Mining through a wall can expose an existing [ruin](../../worldseed/systems/dungeons.py). Drainage can reopen a flooded room containing one persistent inventory, inscriptions and evidence of earlier occupants.

**First test.** Seal a cistern and compare total water before and after a season, including transfers into soil, consumption and measured losses. Reopen it after save and reload. The same rooms should drain and the same looted chest must remain empty.

## 3. Rivers, coasts and open sea

### Harbors and coastal shipping

The [port system](../../worldseed/systems/ports.py) already supports a player pier, crate, lift net, drying rack and skiff. Add civic berths to prepared shore parcels and link them through navigable water edges in the strategic route planner. Use depth, currents, bridge clearance and vessel draft. A merchant household can share ownership of a barge. Shipwrights consume lodge timber and smithy fittings. A harbor master reserves a berth and records a cargo manifest using the existing freight note through wagon, warehouse and ship transfers.

**First test.** Route ore from a mountain town overland to a river port, sail it to a foundry and return with tools and preserved food. A low crossing should force unloading or rerouting. Compare total goods and copper before and after the voyage.

### Tidal flats, storms and settlements

Derive predictable tide windows from the world clock and prepared coastal mouths. Weather adds surge, visibility and safe harbor time. Expose mudflats with shellfish beds, salt pans and salvage. Estuary salinity affects reeds, freshwater intakes and irrigation. Settlements that lose dry dock access can finance dredging, switch cargo to a deeper rival port or move to repair work. The atlas may show only tide tables learned from a pilot or local observations.

### Shipwrecks, rescue and maritime law

A manifest lost to a storm can become a physical wreck with recoverable cargo. Survivor testimony, lighthouse logs and recovered maker marks establish claims. Add pilots, shipwrights, salvagers, coast guards, insurers and smugglers. A guild paying a loss gains the recovery right. Families may dispute that right. Pirates choose routes with profitable traffic and weak protection. A dangerous strait can lose traffic permanently if merchants find a safer passage.

**First test.** Save during a rescue, then recover one named sword. Exactly one party can hold it. Its owner, buyer and insurer must never each receive a copy.

## Recommended sequence and limits

1. Instrument congestion and stage immutable labor inputs. Deliver one mine office, survey claim, timber order and connected shaft journey on the current ledger.
2. Prove bounded water conservation on a small mine and field before adding pumps, drainage fees and buried ruins.
3. Add one barge route between two prepared ports. Test cargo handoff, travel delay, grounding and economic recovery.
4. Expand to tides, saline farming, fish migration and shipwreck rights only after those tests pass.

Blood is a good fit for batched route costs, support-distance checks, candidate flows, cohort updates and freight allocation. Keep ownership changes, exact reservations, discovery and user actions ordered in the authoritative simulation. Run matched Python replays at each boundary. Use a sparse graph for distant journeys, active water cells near the player and summaries for distant basins. Do not create the surrounding ocean or every underground level to answer a map query. Measure the busiest gameplay minute separately from long-run throughput.
