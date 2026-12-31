# Working voyages and a night at the tavern

[Ship household accounts](SHIP_HOUSEHOLDS.md) · [Draft cattle](DRAFT_ANIMALS.md) · [Ore grades](ORE_GRADES.md) · [Where Blood runs](BLOOD_INVENTORY.md) · [Exact replay evidence](../evidence/blood/tavern-voyages.json)

## Spend a night in Silverhaven

Start a **capital** on seed `worldseed-market-0`. Walk to the Guild Tavern near **(−1101, 631)**, a few steps west of the shipyard. The second tavern is at **(−1161, 589)**. Both have two floors in the generated sample.

1. Go inside and speak to the innkeeper. Exchange names, then choose **Food and rooms for rent**. The Trade conversation also offers it. Service is scheduled from 07:00 to 21:30. Staff live elsewhere and walk to work, so the counter can open late.
2. Each food row shows the actual portion count and total copper. Choose a single serving or the offered batch. The pantry and barrel can sell out. Local surplus replaces sold portions, so low stocks reduce what the keeper can offer.
3. Choose a bedroom and one, three or seven nights. Confirm the price. Go upstairs, find that room and right-click its bed. **Sleep in your room** advances at most twelve hours, ending by 10:00 on checkout day. The ordinary rest command can choose a shorter interval. You need at least 30 minutes left.
4. The front doors close at 22:00. A current guest can re-enter overnight. A booking grants access to the building and use of the assigned bed. Storage locks and ownership remain in force. One player can hold one booking at a time.

A fresh Silverhaven test offered four rooms upstairs in the eastern tavern at 11 copper a night. Other floor plans and occupancies can differ. Follow [the waterfront route](HANDS_AND_HARBORS.md) to check returning ships. An existing save keeps its previous settlement layout and furnished rooms.

## What changes in the simulation

| Player question | Cause to inspect |
| --- | --- |
| Why is the ship slow or unable to launch? | Check the home port's crew, health, watches, provisions and unpaid wages. A charter takes real residents out of the available workforce. |
| Why did the cart stop? | Inspect its animal and total mass. Rest and feed the team, give it water, or unload freight. A hired animal leaves the available pen until it returns. |
| Why did two identical ore stacks make different metal? | Read the grade composition. Water, depth, worker skill and the local lode affect extraction. Crushing concentrates ore. The grade of the charge changes furnace purity and quality. |
| Why is an inn empty? | Check closing time, travel, injury, vacancies, household needs and supplies. A town with no suitable worker can leave a vacancy. A private resident's assigned bed is never offered. |

## Tavern implementation and compatibility

- `inn_staff.py` fills one job per standing enclosed inn. New staff begin through the real door. Existing residents keep their position. An established town can hire an unemployed adult, promote a member of the existing population within housing limits, or use a spare cook from a kitchen with multiple staff. A dedicated promotion has a stable identity per building, with the `innkeeper` seed domain. Repeated visits cannot repeatedly create staff.
- The keeper follows a fixed-tick commute and uses the interior pathfinder to reach a table and the pantry for a meal. The nearby simulation includes long trips across a capital. Busy wells now defer another attempt for an hour, freeing other needs and work. A dry town uses the existing 90-minute delay. Neither case grants free water.
- `interior_floors.py` and `taverns.py` fit stairs and guest furniture to legal space. Additional berths derive from the plan's existing lodging capacity and stable room IDs. They add no residential capacity. Legacy furnished rooms are preserved. A blocked or occupied room can reduce availability.
- `ui/tavern.py` and `ui/chat.py` present terms through the existing conversation stack. `ConverseCommand` rechecks the live speaker, language, price, quantity, ownership and room or food availability before taking payment. The keeper keeps a quarter of the price rounded down, with a one-copper minimum. The settlement receives the balance. The sale transfers the item's existing quality record.
- Optional `tavern_stay` holds one building, floor, room, bed and time interval. A missing field means no stay. Expired rights end immediately, with the old record replaced at the next booking or cleared on death. Saves keep their recorded schema and geography. The other handoffs document ship, animal and grade fields.

## What was verified

Blood 0.0.27 compiled all three extended exports into the local release DLL. All 105 compiler tests passed, including 87 cached results. No new export was needed.

| Comparison | Coverage |
| --- | ---: |
| Crew watches, fatigue, provisions and pay | 5,184 input rows |
| Draft condition, work and ration use | 4,096 input rows |
| Ore extraction, concentration and furnace calculations | 7,290 input rows |
| One day with four database tables | 25 checkpoints |
| Four season boundaries | 5 checkpoints |
| Market and season-end simulation traces | 105 and 76 checkpoints |

Python and Blood matched exactly across these checks. The generated seasonal replay exercised ship watches. Dedicated fixtures exercised loaded cattle and graded ore. The [evidence file](../evidence/blood/tavern-voyages.json) records the actual per-system counters. Trace cadence is simulation input, not a measured rendering rate.

The scripted tavern test used disposable copies with the player staged at the entrance, counter, stairs and bedside, with extra test copper. It bought smoked fish, booked the room, used the stairs and rested one hour. Both runs reopened with the same booking. A second replay crossed closing time, checked the locked door, slept 700 minutes to checkout and found both keepers back inside by noon. An older occupied capital assigned two spare cooks, who walked to their workplaces. The SQLite verifier passed. A separate 120-day, one-seed full-policy smoke run reported no invariant errors.

The development checks included 34 tests across the four new feature modules, a 300-test Blood integration run, all 68 primary UI tests in two bounded groups and targeted interior, household, water, logistics and economy coverage. The graphical chat regression checks cancellation and retained selection at 640×480. This work did not include a manual release matrix, rendered 1080p performance testing or a human playthrough.

## Remaining playtests

Measure paid voyages and household food security over several seasons. Check market prices and metal accumulation on repeated ore runs. Observe stall openings after long waits in smaller towns. Boarding is physical at the home pier, while passage uses the vessel as the sailors' location. Deck interiors and rescue missions remain future work. Cart teams currently use cattle. Room rental is for the player and does not yet simulate competing transient guests.
