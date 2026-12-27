# Dev75 merchant orders for workshop supplies

## Why a shop could go without

In the first connected trial the three markets had all six directed road links. By day 15 Stoneford had held 24 iron ore and 27 coal for fifteen days. Blackhold had no ore and two coal. The bulk rule required more than ten units above a stock target of thirty. Only cabbage seed cleared that volume threshold, at identical prices across the markets. The roads worked. A shop trying to buy a few inputs had to wait for an unrelated bulk surplus.

## What changed

`EconomySystem._create_caravans` still gives bulk cargo first use of the roads. `worldseed/systems/market_exchange.py` then matches unsupplied workshops to a merchant who has no other outbound journey. Both use the same `_dispatch`, inventory debit, travel time, toll, risk, treasury settlement and timed return of unpurchased units. Bids have no stored balances or inventory. Dispatch creates only the normal caravan and history entry. Existing Trade and history views show their consequences.

- Estimate non-food input requirements from the latest active reservation for each process in the last three days. Use the actual reserved batch count and exact ingredients. Zero-worker entries, food, seeds and interchangeable ingredient tags do not create these orders.
- Buy up to two shifts of inputs with a ceiling of one third of the stock target, rounded up. Skip buyers facing food stress of 40 or more, quarantine limits, closed roads and buyers with an inbound order. Limit each purchase at quoted prices to one fifth of treasury cash. A price movement in transit can change the final payment.
- Require three recent market samples with stock above the operating reserve. Leave at least two local shifts or two thirds of the target, whichever is greater. A local merchant must be available. Compare estimated receipts after delivery with replacement cost after dispatch, discount for route danger and subtract the toll. Longer journeys require more expected gain.
- Highest expected proceeds after costs get priority, with stable route and item IDs breaking ties. Reserve each origin and receiving market once in this pass. The daily search visits existing labor records and sparse routes only. No new save fields, random streams, generation work or dependency.

## Matched check

The earlier `trade-test` three-village checkpoint at minute 22080, eight hours into day 15 by the game clock, supplied both branches. Both used that trial’s original food pricing and appetite throughout the comparison. The intervention used only the small-order matching and shared dispatch changes. The same observer spent days 16–18 at Blackhold and days 19–21 at Stoneford, replaying local ticks in 15-minute steps. No stock, assignment, route, toll or risk roll was supplied by the test. This comparison is separate from the final calibrated playtest.

Reports were identical through day 18. Smelting orders had no assigned hands on the first days. On day 19 Blackhold again allocated two workers to smelting. Stoneford dispatched three ore on the existing 880-minute road and one more the next day. Blackhold paid 168c and 56c on arrival. One coal was still in transit at the end.

| Days 16–21 | Bulk alone | Bulk and workshop orders |
| --- | ---: | ---: |
| Departures / paid arrivals / losses | 0 / 0 / 0 | 3 / 2 / 0 |
| Delivered ore / paid copper | 0 / 0 | 4 / 224 |
| Stoneford ore / coal remaining | 24 / 27 | 20 / 26 |
| Blackhold iron helmets | 0 | 1 |
| Combined town, resident and faction cash | 7,704c | 7,704c |
| Active residents’ hungry / thirsty hours | 224 / 114 | 224 / 114 |
| Energy eaten / named deaths | 39,625 kcal / 0 | 39,625 kcal / 0 |

The end inventories reconcile across markets, residents, containers, ground and traveling cargo. Relative to the control, the intervention used two ore and one coal to make a bloom. The next day's offcut process converts one bloom to 20 metal scraps. Five further scraps and one hide account for a helmet requiring 25 metal units and lining. The remaining two transferred ore were in Blackhold’s market and storage. Stoneford gained exactly what Blackhold spent. This is evidence for a working supply chain. Hunger and thirst remained an issue in both branches.

## Verification and limits

- Four new tests in `tests.test_dev75_exchange` cover actual smelting after a save reload, competing offers, local reserves, treasury exposure, stale samples, expired work, risk, tolls, roads, food stress and protection of grain and seeds. The 48-test bounded merchant, employment, growth, economy and NPC metabolism group passed. Recheck with `python -u tools/run_ci_check.py --name exchange --timeout 128 -- python -u -m unittest -v tests.test_dev75_exchange tests.test_dev74_merchant_trade tests.test_v041.EconomyHardeningTests tests.test_dev75_job_roads tests.test_dev75_employment tests.test_dev75_npc_metabolism tests.test_dev74_growth`.
- The independent day-18 control and both intervention checkpoints at days 18 and 21 passed `tools/verify_save.py`. Report continuity was checked against the original control through day 21. The main study used its own files.
- The matcher cannot anticipate a job that never secured a funded labor slot, or decide which of several interchangeable materials a future recipe will choose. These are useful follow-up measures if a workshop repeatedly goes idle under the current pricing. Existing journeys can still suffer normal road losses.
