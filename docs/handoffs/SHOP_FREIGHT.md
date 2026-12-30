# Freight from enclosed shops

[Caravan orders and guild accounts](CARAVAN_ORDERS.md) · [Simulation research](../research/BLOOD_RESEARCH.md) · [Windows crash investigation](../research/PYTHON_CRASHES.md)

In a visited town, look for **Shop and stall parcels** in the trade outlook when merchants have freight. The four counts distinguish goods inside the shop, parcels waiting outside, shipments on wagons and returns. The report discloses no names, holdings or unfamiliar destinations.

## Following a parcel

1. An adult merchant finishes a shift at a market they own. A ground-floor chest may be in a different room from the counter. If there is surplus, the merchant follows an indoor path to the fixture. The goods remain available for retail until the merchant reaches it.
2. The owner checks the current title, workplace, storage, condition, reach and surplus. One private lot holds up to three non-food, non-seed units and leaves at least one behind. Its freight note owns the goods and any artifact identity. An obstructed fixture cannot start the transfer.
3. The owner carries the parcel to a public exit. A failed exit leaves it indoors. A successful exit records the actual door. This matters in markets with several entrances. A porter collecting for a midnight departure can take the parcel outside the closed building without touching its locks.
4. The wagon needs a porter, available capacity and a prepared route to the exact landing within 32 walkable street steps. A destroyed shop, a change in title or a blocked road prevents collection. A city merchant can also supply a visiting train from what the train earned on its outward trip.
5. Existing charter rules govern payment and losses. A refused shipment rides home. A shop owner needs a street connection to the exchange, a reachable owned fixture and sufficient space to put it away. If the owner cannot reclaim the lot during the 14-day return window, the market takes it. An uncollected outbound packet has a separate 14-day expiry.

## Evidence

An isolated shift in two disposable copies of Silverhaven per plan compared Python with the Blood preview. The test placed the operator at the shop entrance with an assigned counter shift and advanced only that worker's indoor tasks. The initial offline wall clock was fixed across copies. This exercises the indoor handoff under controlled conditions. It does not estimate the frequency of natural sales.

| Check | Plan 19 | Plan 20 |
| --- | --- | --- |
| Stock at the primary chest | 3 iron helmets | 2 clay pots |
| Owner packed at minute 597 | 2 helmets | 1 pot |
| Public exit reached | Minute 627 | Minute 627 |
| Street distance from each of two wagon stops | 6 steps | 6 steps |
| Matched movement records and full state snapshots | 148 and 7 | 148 and 7 |
| Verified native path and movement batches | 8 and 89 | 8 and 89 |

Both cases had zero reported worker errors or fallbacks. SQLite reload retained the exact exit, the sealed order and one remaining retail unit. Both save files passed `tools/verify_save.py`. A separate two-town regression compared the full state after a paid sale using native movement, interior paths and market calculations. It checks conservation of goods and copper. The other shop tests cover delayed collection, competing access, a blocked return, expiry and legacy notes.

The nine-module integration check ran 90 tests. Two ordinary Windows Python 3.13 runs stopped with access violations in the settlement road planner during other tests. The failing smith fixture passed in isolation. The suite passed with Python development checks and again with a child pinned to logical processor 20. See the crash investigation before using this evidence for a release.

```powershell
python -u tools/run_ci_check.py --name shop-freight --timeout 160 -- python -u -m unittest -v tests.test_caravan_orders tests.test_dev80_freight tests.test_dev74_merchant_trade tests.test_market_life tests.test_blood_markets tests.test_blood_interior_paths tests.test_npc_production_economy tests.test_property_and_meals tests.test_market_wards
```

## Implementation and limits

* [Consignments](../../worldseed/systems/caravan_consignments.py) use the existing counter shift, [indoor mover](../../worldseed/systems/interiors.py), [NPC commerce](../../worldseed/systems/npc_commerce.py), [merchant stores](../../worldseed/systems/merchant_counters.py) and [porter streets](../../worldseed/systems/caravan_routes.py). Python retains transaction ordering and ownership. Blood can calculate fixture approaches, routes, steps and market decisions.
* [Schema 3 notes](../../worldseed/systems/caravan_order_state.py) gain an indoor `packed` status and optional `door_uid`. Older notes receive an empty door reference. The live bounds remain one parcel per seller per town, 32 orders per town and 256 overall. No generator changes, additional random draws or duplicate inventories are needed.
* Exact shop work requires an active local market. No remote town is generated to fill a request. The existing porter trip uses bounded street reach. Individual porter animations, upstairs stock retrieval and player-owned outbound sales remain future work.
