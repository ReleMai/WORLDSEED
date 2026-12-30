# Caravan orders, private sales and guild accounts

## Request and collect a delivery

Speak to a nearby caravan leader and choose **Can you find goods on your next run?** Pick a known market on that charter. If you have not heard of either endpoint, ask the leader for directions first. The local market also has a **Freight** tab or menu entry. Pick a product and an amount, then review the maximum price. The catalogue includes staples, seed varieties, known items and goods offered at the counter. A listing does not imply any supplier currently has the item.

The guild fronts the purchase. Your purse stays intact until collection. At the destination, open **Market → Freight** to cancel a waiting request or collect a ready parcel. Payment covers the supplier's actual charge plus ten percent rounded up, with a one-copper minimum fee. A supplier can fill part of the order. You pay only for the amount supplied. The town accounts show outstanding and ready orders. Requests expire after 14 days without a supplier. Delivery starts a separate 14-day pickup period. Unclaimed purchases enter the local market. Road loss closes the claim without charging the player.

## Where the goods and money go

| Stage | Goods | Copper |
| --- | --- | --- |
| Waiting | No goods reserved | No payment |
| Guild purchase | Supplier stock moves to a sealed, capacity-counted wagon parcel | Destination chapter pays the supplier |
| NPC delivery | Parcel enters the requesting town's market | The town reimburses the chapter up to available cash above its reserve |
| Local use | Workers withdraw or buy actual units through their usual routines | Ordinary purchases debit the buyer |
| Player delivery | The market holds a sealed parcel until pickup | The player's payment restores the chapter's funds and pays the fee |
| Private consignment | A merchant removes up to three spare units from a reachable booth bin and keeps one on display | No payment until sale |
| Sale to the city | The packet enters city stock if the price floor and budget still hold | The buyer pays the owner, less a tenth rounded down to the local trade chapter |
| Refused sale | The packet travels home and waits for an attended, reachable bin with room | No sale proceeds |

The Carters' Exchange funds player orders. The Granary Circle funds seed imports. The Fellowship of the Hammer funds workshop inputs. Each chapter has an independent balance. The charter grant draws at most one sixth of available municipal cash up to 600 copper, leaving two copper per resident untouched. Weekly grants draw at most one thirty-sixth of that surplus up to 90 copper. The food chapter's share increases from 35 to 55 percent when food stress reaches 40. The craft chapter receives a quarter. The trade chapter receives the balance. Grants stop filling a chapter at 600 copper. Sale commissions and pickup fees can raise its balance further. One exhausted chapter cannot charge another.

Private consignments require the owner to work at the actual booth with the right to access its stock. A porter can collect a pre-authorized packet at closing time without entering the locked bin. The booth must still have the same owner and connect to the prepared market apron within 32 walkable street steps. A city merchant can also sell a packet to a visiting wagon from the proceeds of its outward trade. Capital purchases require room, demand at home and sufficient cash after safeguarding the charter's advance. A refused packet left unclaimed for another 14 days releases to the public exchange. If an owner has died, the origin town receives the net sale proceeds.

## Seed shortages and production

An exact farmer with plantable space requests the parcel's actual seed item after checking carried, privately stored and local public supplies. The physical farm plan can request up to 24 units at a time. This is a shipment size. It places no upper bound on planted cells. The worker still needs a valid field, planting season, accessible supplies, purchase money and time to sow. A workshop representative can also file an input shortage against their assigned process during daily accounting.

A funded order gets wagon space before speculative exports. Charters check opportunities at origin, intermediate stops and the turnaround market, with orders bound to a destination market. An eligible neighboring supplier can send a small direct delivery on an open strategic trade edge. Requests can wait for a different train if the first one lacks goods, money or space. Physical route closures, hostility, quarantine, per-item reserves, local food stress and losses still apply. No order generates seed or guarantees the next particular captain will find it.

## Code and persistence

- `caravan_orders` owns requisitions and guild procurement. `caravan_consignments` owns private packets and settlements. `caravan_freight` integrates both with the charter itinerary. `caravan_routes` validates street access. `highway` and `caravan_trade` respect sealed cargo and physical capacity.
- `caravan_customer`, `FreightOrderCommand` and `ui/freight.py` separate inspection from confirmation. A stale quote or distant market cannot debit a purse. The menus use the existing navigation stack and widgets.
- Schema 3 gains optional `SettlementState.guild_funds`, `guild_day` and `LivingWorldState.freight_orders`. Old saves start with empty accounts and no orders. A waiting entry owns zero goods. Other entries own one sealed parcel and serve as its item metadata owner. The train reference changes at each leg. Open wagon cargo and municipal stock exclude that parcel. Loss or capture transfers its contents to the broken charter before resolving custody.
- The validator checks balances, quantities, duplicates, statuses, towns, live train references and combined carrying capacity. The order book allows 256 entries overall, 32 per town, six player orders, one packet per private seller per town and one shared NPC request per local product. Four local slots are protected for seed or player requests. No additional RNG stream or terrain generation is used.
- Blood mode 7 in `markets.blood` calculates affordable quantities and bid priority from supplier stock, protected supply, quantity wanted, quote, ceiling, chapter purse, free space, urgency and wait. `regional_markets.calculate` is the Python reference. Python rechecks shared budgets and stocks while applying the ranked results. Live decisions remain deterministic without the optional native worker.

## Development checks

The new regression module covers a farmer's purchase after delivery, private packet identity, commission and return, city stall purchases by a visiting train, road blockage and loss, price changes, player order and pickup, UI backtracking, expiry, old saves and invalid cargo. A live Blood comparison matched 1,500 sourcing rows and complete state after a two-leg seed order, with no fallbacks or errors.

On a disposable version 19 world, the city wheat seed stock was deliberately emptied. A real farmer's request for 24 seeds initially got two because speculative cargo filled most of the wagon. After the priority fix the same 28-unit train carried 24 seed units and four fiber. Supplier seed stock fell from 66 to 42. The city stayed at zero until arrival, then held 24. Seven native market batches matched the reference and state validation found no issues. This probe selected the shortage, requested amount and dispatch timing. It isolates procurement from the autonomous farm schedule. A second copy saved and reloaded an open farmer request and an in-transit player parcel and passed `tools/verify_save.py`.

Long-term price balance and parcel loss rates remain unmeasured. The first version settles successful outward sales as guild book transfers at the buyer's market. It does not simulate a separate courier carrying each seller's proceeds. The [shop freight follow-up](SHOP_FREIGHT.md) extends the original street business rules to enclosed markets, including indoor packing, physical exits and returns.
