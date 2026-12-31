# Working harbors, hands and cargo

[Settlement survey](HARBOR_DISTRICTS.md) · [Dock crews](DOCK_CREWS.md) · [Specialist contracts](SPECIALIST_CREWS.md) · [Engine inventory](BLOOD_INVENTORY.md) · [Replay data](../evidence/blood/working-harbors.json)

## First playthrough

Create a **new capital** with seed `worldseed-market-0`. Silverhaven's shipyard entrance is at **(−1093, 631)**. Follow the road to **(−1079, 633)** for the pier. Check the visited town's accounts for ship status and the crew roll. An open route still needs an affordable hull, a paying order and available labor. A newly generated port can be quiet. In a day of ordinary play the test world went from zero commissioned hulls to one underway, with no delivery yet.

For a paid shift, talk to the foreman or use **Enter → Interact → Job board**. The [contract guide](SPECIALIST_CREWS.md) explains the actual station, hours and materials for each post. A nearby miner can collect parts and fuel and walk out to a worn pump. The pump controls let you disable that service. Look for sparks, chips, steam, leaves and splashes at active tasks. Porters take shipyard orders from the exterior loading point to the quay. Prepaid ship cargo stays separate from the workshop chest.

## Haul a load

1. Stand on a clear outdoor cell and click either **R** or **L** at the end of the hotbar. Keyboard players use **Enter → Craft, build & farm → Hands & cargo**. The original eight gear shortcuts remain available.
2. Build a crate with two wood and one cordage, or a barrel with three wood and one iron bloom. Pack it on the ground. The quantity control reports how much fits and how much you can still lift. Unpack excess weight before lifting.
3. Stow your weapon or tool and shield. Lift with both hands. Right-click either occupied hand, aim the translucent preview at your cell or an orthogonally adjacent cell and click to lower it. Esc or right-click cancels. The terminal offers directions. The command checks visibility, occupation and land access again on confirmation.
4. To travel farther, build a cart from six wood, one iron bloom and two cordage. Load it, take the shafts and walk. Park before unloading. Unloading puts the actual container into your hands. Park and place the load outside before entering a building.
5. Bring a parked handcart to the market of a visited town raising cattle to hire a draft ox for 60 copper. The town receives the fee. Livestock availability comes from the town profile. The team has no individual herd record.
6. You can load personal freight onto a nearby visible wagon train and unload it while still in reach. A finished leg sends your loads to the destination market. A lost train sends personal freight back to its origin. Collect it through Hands & cargo at the market. Personal freight uses its own slot allowance and is never sold as part of a trade order.

| Load | Capacity | Travel |
| --- | --- | --- |
| Crate | 4.5 kg empty, 45 kg of goods, 52 L | Both hands |
| Barrel | 6.5 kg empty, 65 kg of goods, 80 L | Both hands |
| Handcart | Three containers | 62% walking speed |
| Ox cart | Six containers | 86% walking speed |
| Caravan | Eight personal slots per wagon | Travels on its existing route |

The lift ceiling in kilograms is **12 + 4 × effective strength** with strength bounded from 0 to 20. At strength five, a crate can carry up to 27.5 kg of contents and still be lifted. A full load can slow you to 25% of ordinary walking speed. NPCs use hauling skill, the strong trait, pain and fatigue. They can divide an order to fit a worker. A cart moves several liftable loads.

## Tools, hunting and harvests

- Ready an oak bucket in one hand. Draw five measures of clean water and pour them onto land or into a channel. A shield uses the other hand. Picks, felling axes, bows, the timber greataxe, greatsword and quarry sledgehammer require both hands. A legacy pick-and-shield combination leaves the pick in the pack.
- Carry a manageable kill with both hands. The selected knife is slung while moving. Lower the body onto a butcher table or process it at a bench. Existing spoilage, species, tool and skill rules determine the extra yield.
- Harvests of at least four wheat, barley or flax can leave a bundle on the plot. Seeds go directly to the pack. Transport the bundle or untie it on the ground.
- Eligible underground ore faces yielding three or more units can leave one loose unit plus a boulder. An equipped pick chips the boulder in 18 minutes. The sledge takes nine. A nearby built ore crusher takes five and recovers two additional units. The benefit is recovery and time. Ore grades remain unchanged.
- Bulky harvests fall back to loose output if a load already occupies the cell or the world freight limit has been reached. Raw bundles and boulders cannot be packed as ordinary stacks until processed.

![Directional gear and load poses](../evidence/blood/cargo-grips.png)

The sheet samples eight headings with a mixture of gait and work phases. Three PixelLab sheets supplied the cargo, carts and equipment. A shared moving skeleton positions the implements. The two renderers use the same ghost and landing effect.

## Simulation and save contracts

Settlement survey 21 applies to new worlds. Existing saves keep their stored plans and geography. See the [survey results](HARBOR_DISTRICTS.md) for the difference between 416 structures on a spacious forest capital profile and 90 on the island. Physical housing and a ceiling of 180 named representatives per settlement bound the local roster. The regional ledger owns the remaining population.

`CargoCommand` validates reach and grip at commit. `cargo_state`, `cargo_rules`, `hauling` and `water_pails` handle custody, limits, transfers and water. The defaulted maps `LivingWorldState.cargo` and `carts` use the existing save schema. Each load references exactly one holder. Vehicle contents are read through that reference. Inventory metadata moves with the stack. The validator checks holder links, unique pullers, slot counts and valid quantities. Bounds are 1,024 loads and 256 carts per world. Empty crates and barrels can be dismantled. Vehicles persist. The presentation scans these bounded tables and filters on current sight. Heavy freight is exterior or underground only. Processing a carried kill indoors remains available.

The standard launcher uses Python. The Windows Blood preview adds `HANDLING` to `ws_markets_v1` and maintenance to `ws_industry_v1`. The first quotes how many units fit and how fast the carrier can move. The second selects service tasks, urgency and duration for pumps and hulls. Additional deck watches affect sailing progress. Python commits actions, payroll, physical transfers, visibility and save data. The new deterministic domains include `ore-boulder`, `merchant-crew` and `merchant-pilot`.

## What was checked

- Blood 0.0.27 checked and built the release DLL. All 103 Blood tests passed, including 92 cached results. The compiled source copies matched the shipped Blood sources. The adapters matched 4,096 handling rows and 3,072 maintenance rows, plus complete cargo, pump and paid shipwright scenarios.
- The creation check matched through movement, wait, Python reload and continuation. The final v21 replay matched initial state and 24 hourly snapshots, four database tables, initial state and four seasonal boundaries, 105 market snapshots and 76 season-end snapshots. The replay counters reported zero errors or fallbacks. The 120-day single-seed full-policy smoke soak reported no invariant errors.
- The [staffed trial](DOCK_CREWS.md) supplied an iron bloom, two cordage and cattle eligibility. It matched all 16 sampled states. Two porters moved 19 flour in two parcels, one by hand and one by ox cart, and a named captain boarded. The mate and boatswain use labor slots and persistent names without separate personal inventories or household NPCs.
- The v20 and v21 save checks passed. A separate copy saved a barrel containing two iron ore on a cart, passed the verifier, reloaded, and put that same barrel into the player's hands. Tests cover the actual mined vein, shield conflicts, water transfer, cart capacity, a simulated nearby wagon, ESC navigation and a headless mouse press on both hand slots. The item source check covered 711 icons.
- Reproduce with `tools/check_blood_preview.py`, `tools/check_blood_day.py`, `tools/check_blood_civilization.py --seasons 4` and `tools/bench_blood_frames.py --verify-only --hz 60` on disposable copies. The [saved results](../evidence/blood/working-harbors.json) retain the checkpoint hashes, call counts and fleet timeline.

This was targeted development validation. A rendered 1080p frame-time test is still deferred. For that test, compare a quiet market and a loaded quay during a seasonal transition. Watch p95 and p99 frame times, longest stall and the cost of the larger local roster. Also test long blockages, death of a crew member in transit and a personal wagon delivery across several legs.


## Catalog and command regression follow-up

The first automatic run exposed a generator overwriting grip metadata and a storage command harness with no active player. The source recipes in `tools/build_salvage_content.py` now keep the two-handed felling axe and heavy quarry pick. The regenerated salvage data also includes metal recovery for the quarry sledgehammer, timber greataxe and steel greatsword. The command guard applies only to a matching player actor. Property access checks still run for isolated storage commands.

The local rerun passed 64 crafting, icon and salvage checks including exact catalog regeneration, 29 household and interior storage checks, and 10 hand, pointer and freight checks. The Blood integration run passed 300 tests. The older gameplay module passed 16 tests with one seed-dependent NPC introduction skip. The tree movement test now demonstrates both the failed unarmed attempt and the successful equipped harvest.


## Doorway traffic and movement

Newly bound residents on plan 21 prefer a clear adjacent street to an occupied threshold. Existing bindings and old surveys retain their original positions. The interior system can also use its attached NPC controller to check street traffic and ask an idle actor to step aside. Both a knock during the night and the scheduled morning departure now work in the same two-story fixture. Neither case bypasses occupancy or collision. The movement loop caps ordinary cached paths at three cells per coarse tick. A freight penalty can only reduce that distance. See the [second Silverhaven loading run](DOCK_CREWS.md) for a fresh copy after this change.

The targeted rerun passed 82 checks spanning household exits, storage, material generation, cached movement and cargo controls. The separate seven-case shift and shared-landing check passed after the meal test double was connected to the fixture's meal-grade ledger. That missing field was reproducible on the prior baseline. No meal rule changed in the correction.
