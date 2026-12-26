# Dev74 workshop accounts

Meet a named artisan, inspect Belongings while they are visible and compare today's capacity with the last seven days. A cook can bring in wages at a kitchen even when the oven has no profitable orders. The workshop line isolates commercial activity from household receipts.

## Decisions and acceptance

The [Widelands bakery program](https://github.com/widelands/widelands/blob/master/data/tribes/buildings/productionsites/barbarians/bakery/init.lua) checks demand before consuming scarce inputs. [OpenStax on variable costs and suspension](https://openstax.org/books/principles-economics-3e/pages/8-2-how-perfectly-competitive-firms-make-output-decisions) informed the distinction between immediate cash costs and the cost of replacing stock. WORLDSEED already has a market, labor reservations and timed fixtures. A second marketplace or optimization library would introduce a second set of prices. The existing NPC Job Lab can exercise contention and conservation with no extra dependency.

Acceptance requires actual sales to precede receipts, balanced cash in both family and town, no input loss on a rejected bid, successful selective resumption after losses, and an unchanged aggregate labor claim. One- and eight-worker supplied trials must still produce every intended good.

* `professions.py` ranks feasible work using resolved ingredients, location, town bids, labor time and output targets. Recheck before reserving and again on arrival for a paid batch. A basic craft can run its first shift using owned stock or breaking even. An assigned domestic worker with owned ingredients can fill an empty pantry. Named commercial kitchen orders cannot claim that exception. A butcher retains meat needed for the next batch.
* `npc_commerce.py` records settled input costs, including acquired tools. A sale at the market matches quantities against recent completed output in chronological order. Merged stacks lose provenance. This caps attributed sales without guessing that all home stock was recently produced. Unmatched receipts, receipts outside the window and emergency household sales remain household income only.
* `workshop_accounts.py` stores at most seven dated rows per named operator in `NPCState.workshop_days`, scoped to their current workplace. Missing fields load empty. No geography, save schema or random stream changed. Quantities in the book restrict receipt attribution only. Stock, carried goods, household cash, labor and reservations stay in their existing owners.
* Cash flow subtracts paid inputs and fees. Estimated operating margin instead subtracts replacement cost of consumed materials, the value of worker time at the trade's usual rate and fees. The estimate includes unsold production costs. Add neither estimate to cash. Wages remain a separate town-to-family transfer. Successful extra fixture periods cost one copper each from the operator's existing budget, paid to the town.
* A normal operator can schedule two batches daily. Two profitable days and positive recent cash flow permit four. A loss cuts capacity to one. Three days without a positive margin close regular orders. A fresh order covering replacement and twice the estimated labor can reopen with one trial batch. Timing, stock, labor and real buyers still constrain each batch. Scale changes apply to shifts in the existing building. These books do not hire staff or construct new sites.

## Checks

The bounded 100-test economic and profession group passed. `tests.test_dev74_workshops` covers the actual oven cycle, a separate meal debit, paid expansion periods, changing bids, rejected orders, attribution, closure, recovery, legacy load, bounded records, corruption and observational reads. The supplied Job Lab trials passed with one and eight workers per job after the pantry and shared-input fixes. Navigation diagnostics and the longer village audit are tracked separately.

## Market traffic and shortages

The one-year full-policy smoke on `matrix-0` passed after the trade changes. It crossed 604 clock boundaries in 120 days, including four months, with nine realized regions, 35 cohorts and no invariant errors. Its one settlement had no trade partners. A separate deterministic test exercises generated trade.

`tests.test_dev74_merchant_trade` uses seed `trade-test`, three actual regional sites, generated settlements and faction treasuries, and the existing route planner's three physical roads. The test deliberately isolates bread from other goods. It gives Riverstead 210 loaves and leaves Oakreach and Ironford empty. Six days of market dispatch and arrival exercise pricing, road capacity, risk, tolls and restocking. It excludes daily production, consumption and local AI.

An initial run uncovered a free delivery of 38 loaves after Oakreach exhausted its treasury. The dispatcher now limits each order by the buyer's funds, including other inbound quotes. Arrival checks whole units against available cash, in arrival-time and shipment-ID order. Unsold cargo travels back on the reverse edge with the usual travel time and risk. It cannot be sold or consumed before reaching home. The return uses the existing arrival scheduler, route traffic, disease transport and 30-day pruning. The optional `CaravanState.returning` flag defaults to false on old saves. No additional random stream or stock ledger is needed.

| Market | Bread before | Bread after | Price before | Price after | Copper before | Copper after |
|---|---:|---:|---:|---:|---:|---:|
| Oakreach | 0 | 13 | 44 | 23 | 578 | 6 |
| Ironford | 0 | 33 | 44 | 9 | 1,453 | 1 |
| Riverstead | 210 | 164 | 2 | 2 | 971 | 2,986 |

Two deliveries used two different roads. The towns held 2,993 copper afterward and faction treasuries collected 9 copper. All 210 loaves and 3,002 copper reconciled. A second test gives two suppliers the same buyer. Its purchasing power drops before both arrivals. Two of eleven loaves sell, nine travel home, a save reload preserves the returns, and a repeated arrival call adds nothing.

Both directions wait when a road closes. The same cargo and risk roll survive until the next scheduling check after repairs. Deletion of the assigned route records a loss. Legacy shipments without a route ID retain their prior abstract travel rules. On an offline advance an arrival counts once even when all the goods immediately start back.

## Regression details

The initial combined merchant run reached its 180-second limit during V090's sparse graph test. The unchanged sparse graph case passed by itself in 169.2 seconds with the same limit. The unchanged V100 caravan outbreak case also passed. Two old fixed-seed setups no longer produced the markets they assumed. The offline delivery seed produced zero towns and the quarantine seed produced zero routes. Both now use two real generated regional sites in `tests/market_fixture.py`. Their original assertions remain, with extra checks for stock debits, payment, a complete load and a nonempty route graph.

The final bounded trade group passed all 16 tests in 19.7 seconds. It includes four `test_dev74_merchant_trade` cases, six V041 economy cases, the phase 2 infrastructure and economy case, three phase 3 route tests, V090 mid-jump delivery and V100 quarantine. The final one-year smoke also passed after the offline scheduling change. These are targeted checks. Wider balance across multiple regional markets with households and growth active for a full year remains unmeasured.
