# Merchant fleets, mine drainage and permanent work

[Simulation research](../research/BLOOD_RESEARCH.md) · [Blood inventory](BLOOD_INVENTORY.md) · [Replay evidence](../evidence/blood/ocean-fleets.json)

An NPC merchant can pay a neighboring port to build a ship, earn a fee for bringing supplies home and pass the hull to an heir. A shipment can give the player a paid hour of sorting work. A coal pump can clear a miner's route and feed the farm ditch above the same mine.

## Try it in WORLDSEED

Use the [Windows Blood preview](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) with the matching [release DLL](BLOOD_TERRAIN.md#reproduce-on-windows). The preview uses its own saves under `.blood-preview/saves`. The regular game runs these rules in Python. No player save needs conversion.

| Goal | Where to go | What to watch |
| --- | --- | --- |
| Follow a merchant vessel | Visit a coastal town. In **Places**, open the town's **Affairs** entry and look for **Merchant fleet**. | Home vessels show hull condition, voyage status, cargo, escrow, completed deliveries and lifetime fees. Introductions reveal owners. Unknown ports remain anonymous. |
| Clear a flooded mine | Stand on a surface shaft. Select **Enter → Craft, build & farm → Install or tend a coal pump**. Bring 4 wood, 2 iron blooms, 2 cordage and 1 coal. | Choose a clear outlet or adjacent ditch. The [pump](POWERED_DRAINAGE.md) can unblock a miner's route and irrigate crops. Refuel and repair it at the shaft. |
| Secure a permanent job | Meet a foreman. Ask about work or read the **Job board** via **Enter → Interact**. Accept a **Permanent steward post**. | Report to the same workplace under **My permanent job**. Start between 08:00 and 16:00. Up to six paid hours a day count across employers. Pay rises after 12 and 36 completed hours. See [duties and payroll](PLAYER_EMPLOYMENT.md). |

A port can have no ships. Check that another town lies within reach across prepared open water, that both approaches are accessible and that at least one shore has an adult merchant with money. The yard also needs timber, bindings and a free worker. A buyer must have cash and a shortage worth the voyage.

## One voyage from order to wages

1. **Choose a lane.** The [route planner](OCEAN_ROUTES.md) charts a sparse set of water corridors between realized towns. The same water tiles and street damage that affect a player affect passage. An inland town stays on the ground network.
2. **Choose a cargo.** At the daily market, the [shipping service](../../worldseed/systems/ocean_trade.py) protects local target stocks, workshop inputs and food reserves. Incoming wagons and merchant ships count against demand. A shallow lane, bad weather, a heavy item or a worn hull reduces the 48-slot hold. Quotes compete on the price spread, quantity, urgency and travel time.
3. **Finance the hull.** A merchant on either shore can pay for a ship at the exporting yard. First-time owners get priority, then trading skill, capital and stable ID break ties. The [shipwright](../../worldseed/systems/shipyard.py) consumes the skiff's authored materials, twisting missing cord from local recipe inputs when possible. The owner pays the yard's local material prices plus 12 copper and keeps at least 5 copper. One available worker becomes a sailor. The owner remains ashore.
4. **Load and sail.** The buyer prepays the full order from its treasury. Cargo leaves the seller once, with meal grades and item history. The vessel carries one commodity per leg. Hourly progress depends on weather at the ship, hull wear, load and the owner's trading skill. Storm intensity of 55 or more, quarantine of 90 or more, a lost passage or a blocked approach holds the voyage. Money and goods stay aboard until the same route reopens.
5. **Settle once.** Suppose a town orders ten units at 18 copper each from a seller asking 3. The buyer sets aside 180 copper. Upon arrival the shipowner gets one third of the 150-copper spread, or 50 copper. The exporting town gets the remaining 130. The buyer receives ten units. The import can add ten units to the destination's existing sorting queue, capped at 24. A paid steward or local porter can clear two units per hour.
6. **Return and refit.** The crew seeks a paying load home at the next daily dispatch. It returns empty if necessary. Each passage costs four hull points. At home, a hull at 50 or below needs two wood, one binding and a repair payment before it can leave again. Heirs inherit the vessel. Cargo and escrow stay with their contract. With no heirs the home town holds title.

## Engine and persistence

| Blood operation | Python responsibility |
| --- | --- |
| `ws_roads_v1` and `ws_sparse_v1` solve the water grid and sample candidate elevations. | Choose eligible ports, check shoreline deposits, streets, changed tiles and obstructions. |
| `ws_markets_v1` modes 8–10 calculate freight limits, funded export bids and sailing work. | Hire crews, place orders, move actual goods, distribute money and record title transfers. |
| `ws_nature_v1` mode 20 calculates lift, fuel, wear and shared discharge space. | Check shaft continuity, land rights, available water and outlet type. Apply water before irrigation. |
| `ws_industry_v1` mode 3 chooses a duty, grade, wage or refusal. | Validate presence and funding again after an hour, perform one service and transfer pay. |

The optional [fleet records](../../worldseed/systems/fleet_state.py), `mine_pumps` and `player_employment` default to empty. Load and save verification reject malformed records. Geography, save schema and RNG namespaces are unchanged. The fleet is capped at 128 vessels and at most three per home port, with one new launch per yard per day. Pumps are capped at 64. Ship totals replace voyage logs. Town transactions and family ledgers retain their existing limits.

The GPU and software views use the existing skiff art and a transient position index updated at departure and sailing checks. A ship appears only in current sight. After reloading, the register is available immediately and the position index repopulates on a shipping tick. The view never charts a route or creates a player-owned skiff.

## Verification

On independent copies of the plan-20 market fixture, **all 259 replay checkpoints matched Python**. No worker errors or fallback were recorded. [Evidence](../evidence/blood/ocean-fleets.json) includes state digests, worker counters, the ship timeline and the soak result. The comparison excludes the wall clock timestamp written at load or save. The tests used individual logical processors, avoiding the previously isolated [processor 12 issue](../research/PROCESSOR_ISOLATION.md).

| Exercise | Result |
| --- | --- |
| Three active days at hourly boundaries | 73 checks including the starting state. Generated terrain, resources, physical plan deltas and tile changes matched in four database tables. |
| Four-season civilization replay | Five checks including the starting state. The market worker evaluated 2,553 sea bids and 421 sailing rows. |
| Market and season-end frame traces | 105 and 76 checks. The seasonal fixture had 88 NPCs, 23 households and 373 crop plots. These traces measured correctness only. |
| Isolated decision tests | 4,096 export bids, 4,096 sailing cases, 4,096 pump cases and 1,500 duty choices. A complete paid shift matched world state and inventory. Twelve hourly drainage snapshots and a coarse advance to day 30 matched. |
| Creation and persistence | New wilderness creation, movement, waiting, Python reload and continued play matched. Separate saves with ships at sea, a working pump and a paid steward passed the save verifier. A 120-day one-seed full-policy soak reported no invariant violations. |

In the active replay, the first hull launched at hour 16. Deliveries at hours 36 and 60 earned 95 and 126 copper. The ship departed again at hour 64. In a separate seven-day economy-only run, two vessels initially traded flour and fiber. Later loads included smoked fish and timber. The daily economy states and all 168 hourly fleet snapshots matched. Other systems continued to compete for labor and materials in the active replay, so the two runs had different fleet sizes.

The Silverhaven–Ashridge chart traversed 1,175 water tiles. Across five disposable copies per mode, median initial chart preparation took **49.70 ms in Python and 16.94 ms in Blood**. Warm access checks took about 0.08 ms in both. [Method and limits](OCEAN_ROUTES.md) explain what the timing includes. The [rendered 1080p trial](../research/FRAME_VALIDATION.md) remains deferred.

The release worker passed Blood check and all 101 kernel tests, including 82 cached results. The Windows run passed 293 Blood integration tests, 34 focused tests for the four systems, and the full UI navigation module split into bounded groups. Groups overlap. This is targeted development validation. The manual release suite remains separate.

### Reproduce

Use a fresh output path for each replay. The day tool can prepare a new market when the optional closed fixture is omitted. For like-for-like replay use the same base for both backends.

```powershell
python -u tools/run_ci_check.py --name fleets --timeout 160 -- python -u -m unittest -v tests.test_blood_fleets tests.test_ocean_routes tests.test_powered_drainage tests.test_player_employment
python -u tools/run_ci_check.py --name voyages --timeout 220 -- python -u tools/check_blood_day.py --hours 72 --output logs/voyages.json
```

## Current limits and next checks

The fleet uses aggregate crews, hourly positions and shore transfers. A route can remain suspended indefinitely during a prolonged closure. Ships cannot be boarded. Narrow straits can fall outside the bounded chart search. The next physical step is a plan-bound pier with named porters and a delivery receipt. The pump reaches six connected landings and depends on player maintenance. The current permanent role is a flexible steward appointment. It grants no passive wages, property keys or specialist production slot. A future specialist contract should replace an existing crew reservation before producing goods.
