# Property, rents and meal quality

## Try it in a settlement

1. Meet a merchant or steward, ask where you are and open **Trade → Fields, buildings and rent**. A local owner can also sell their own address. You need enough of the local language for this conversation.
2. Review the entrance coordinates, price and occupancy before accepting. A vacant residence can be rented for 30 days or bought outright. An occupied home keeps its tenants. A workshop keeps its employees and operating stock.
3. Check the property notebook or the visited town's record. To receive rent, talk to a local merchant or steward and select **Collect**. Collect the balance and empty any storage you own before selling back to the town.
4. Look for a graded dish in personal trade or the market. **Eat** shows the next serving, grade and satiety effect. A prepared pot still has a separate expiry and portion count.

## What passes with a deed

[Land titles](../../worldseed/systems/land_titles.py) and [real estate](../../worldseed/systems/real_estate.py) use the prepared settlement plan and civic property projection. A title applies to a single structure or farm parcel. Public roads, communal facilities and neighboring lots keep their own owners. Dormitories, inns, civic sites and merchant counters stay under their existing management. Commercial deeds cover smithies, bakeries, mills, fisheries, workshops and barns.

Sales use the existing confirmation route. The command checks the counterparty, known settlement, current claim, damage, funds and price again. A change in residential occupancy count invalidates a purchase offer. Damaged sites at 20% condition or less leave the listings. The purchase price is civic value scaled by condition. The town pays three quarters of that price on resale, rounded down with a one-copper minimum. A seller receives the actual coins. Occupants do not move when ownership changes.

[Estate transfers](../../worldseed/systems/family_estates.py) update the existing title, doors, fittings and applicable keys. Picked locks, unrelated key copies and inventory quantities survive. A vacant home grants the buyer access to its fixtures and storage. A residential lease grants timed door access and leaves storage private. Residents keep access to their occupied home, retain their provisions and prevent a landlord from rearranging the furniture. Workshop production bins remain under local control. The housing allocator skips a leased address while its term is active. NPC inheritance uses the established family succession rules.

## Money and schedule

[Civics](../../worldseed/systems/civics.py) uses the existing seasonal boundary. Each household tenant owes at most the posted rent or one quarter of their purse. An adult worker pays on one assigned commercial address, unless they own it. Rents scale with building condition, halve under food stress of at least 40 and protect twelve copper plus three quarters of the worker's remaining cash. The owner's household, the town or the property's player balance receives the payment once. The civic budget separates flow through the town from rent the treasury keeps.

After rent, a town facing less than 40 food stress can sell one municipal property per season to a resident or operator. The buyer must have no household food shortage and keep at least 24 copper or a third of the price, whichever is higher. The richest eligible tenant bids first, with stable address and actor IDs breaking ties. No distant settlement needs to build a plan to take part in its existing aggregate housing system.

[Blood kinship stage 5](../../tools/blood_terrain/kinship.blood) evaluates a town's four-integer commercial rent rows together. [The reference](../../worldseed/systems/family_rules.py) uses the same integer arithmetic. Python gathers tenants and posts the accepted transfers. The adapter rejects malformed or unaffordable results before posting. Commercial rent adds no per-frame work. An estate index is built lazily when a title changes hands and reused for seasonal sales.

## Quality follows actual food

An exact cook, baker, fish smoker or brewer grades a completed nutritious batch through the existing Blood workmanship calculation. Skill, tools, workplace bonus, local craft support, prosperity and food stress affect the result. The existing deterministic makers-mark variation is reused. A prosperous city improves the odds, while a skilled village cook can still make a fine meal. Player recipes use skill, ingredient diversity and applicable work bonuses. A camp pot uses cooking skill and the number of distinct ingredients.

| Grade | Score | Satisfaction per serving | Price factor |
| --- | --- | --- | --- |
| Rough | 0–39 | −2 | 80% |
| Plain | 40–69 | unchanged | 100% |
| Fine | 70–89 | +3 | 120% |
| Masterwork | 90–100 | +6 | 150% |

The grade changes satisfaction without creating calories, altering stomach volume or extending shelf life. A resident consuming several small items at once receives one effect based on the weighted average, with ordinary units valued at 50. The household meal record retains this grade. Player trades, worker sales and private merchant offers use the marked portions' prices. Bulk freight contracts and anonymous provisioning still use regional commodity prices.

[Meal grades](../../worldseed/systems/meal_quality.py) store only counts by holder, item and score. The physical inventory remains authoritative. The next withdrawal takes the best marked portion first, then lower marked grades and finally unmarked stock. Partial purchases preserve the remainder. A 10-copper sale price on a masterwork loaf, a rough loaf and an ordinary loaf yields 15, 8 and 10 copper respectively. With 24 copper, the town can buy the first two. The third remains with the seller.

Physical goods, market trades, private sales, freight, household deliveries, projects, ground piles and storage move the applicable marks. A paid household delivery keeps its grade on the delivery identity until unpacked. A merchant's ready-to-eat serving cannot consume a better portion already in the customer's pack. Consumption, recipe inputs and losses retire their marks. Empty rows disappear. There are at most 101 possible grades per stack. Lost caravans drop any residual marks when their existing records expire.

## Saves and limits

Schema 3 gains optional fields. Older properties default to zero for both `rent_balance` and `leased_until`. Older prepared meals default to quality 50. Older inventories start with an empty `meal_grades` table. No generation versions, new item identities or RNG domains are needed.

Verification checks quality ranges, positive counts, valid rent balances and known physical quantities in settlements, NPC packs, containers, drops, projects and shipment records. The database verifier reads the separately saved player inventory. A standalone simulation dictionary cannot establish the player's carried quantities. Unknown mod holders and special stores outside those inventories receive structural checks only. Any new transfer or loss path must move or retire its marks. Counting alone cannot detect a substituted item of the same kind and quantity.

This pass does not add eviction, lending, remote collection, player ownership of active guild stalls or individually graded anonymous food production. Private loose portions from a camp pot still use their original prepared-meal inventory. They cannot be sold as stackable items. Campaign balance, total settlement throughput and GPU performance need separate measurements.

## Verification

[Focused tests](../../tests/test_property_and_meals.py) exercise purchase, stale offers, lease expiry, occupied storage, lock preservation, rent collection, resale, NPC purchase, inheritance, mixed grades, affordability, serving, save defaults and overcount rejection. Native checks compare 300 boundary quotes, posted civic accounts and a completed kitchen batch with Python, including full post-action state. A representative SQLite checkpoint containing graded bread, a prepared pot and accrued rent passed `tools/verify_save.py`.

```powershell
python -u tools/run_ci_check.py --name property-meals --timeout 120 -- python -u -m unittest -v tests.test_property_and_meals tests.test_dynasty_talk tests.test_market_life tests.test_meal_portions tests.test_meal_ui
```
