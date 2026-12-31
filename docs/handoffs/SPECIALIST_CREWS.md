# Specialist contracts and mine maintenance

[Permanent employment](PLAYER_EMPLOYMENT.md) · [Workplace boards](WORKPLACE_HIRING.md) · [Powered drainage](POWERED_DRAINAGE.md)

## How to work a contract

Meet the foreman. Ask about jobs or open **Enter → Interact → Job board** at the workplace. Choose the contract for that workplace. A specialist starts one copper per hour above the steward rate. The player can hold one appointment and work up to six paid hours across all employers each day. Start between 08:00 and 16:00 inclusive. Raises come after 12 and 36 completed hours.

Return to the board or the ground floor of the workplace and choose **My permanent job**. For field and pump duties, stand on the actual target and use **Enter → Interact → My permanent job**. A shift takes one game hour. The town pays if the order is still available, the player is present and alive, and the town can afford the work. Another worker resolving the problem or a ship departing during that hour can leave the player unpaid.

| Contract | Employer | What the hour changes |
| --- | --- | --- |
| Shipwright | Shipyard | Repairs a moored hull at 92% condition or lower. The owner funds the existing refit quote. The town supplies two wood and one cordage or suitable rope ingredients. Ships underway or handling freight are unavailable. |
| Pump engineer | Mine site | Stand at a low or worn, unclaimed pump within 96 tiles of the mine entrance. Supply unmarked parts or fuel. The town reimburses the local sale value in addition to the wage. |
| Field hand | Barn | Stand on a planted common field belonging to this town. Remove vermin first or pull weeds on an unreserved bed. Private fields are excluded. |
| Freight handler | Market | Sort four units of actual market backlog. The job can run out when other porters clear the queue. |
| Artisan | Craft workplace | Complete a local production batch at a compatible workplace with a free fixture and enough storage. The result stays in the workplace store and can enter normal market shipments. |

An artisan order can first appear in the daily labor allocation after hiring. The town may reserve one unrepresented crew batch from a supplied process, reducing anonymous production by that amount. Named workers keep their seats. Production requires an intact workplace, the existing foreman, recipe prerequisites, actual inputs, a compatible unreserved station and space for the output. An unworked order expires with the day. A staffed workplace can have no spare order for several days.

## Watching the mine crew

Use **Enter → Craft, build & farm → Install or tend a coal pump at a shaft mouth**. The crew row shows manual care, local crew availability or a worker en route and counts completed crew and engineer visits. Use that row to opt out of local maintenance. The player still installs and redirects the pipe.

An adult miner on a local work shift can take a service run from a mine site or smithy within 96 tiles by Manhattan distance. Each eligible pump has at most one active miner assigned. A miner can carry one coal to add 360 steam at 120 steam or below, a bloom and cordage to restore a pump at 20% condition or below, or both sets. The service takes 10, 30 or 40 minutes in addition to travel. The miner must reach the workplace store or market, have enough capacity, and physically reach the shaft with the issued goods. Repair checks the opening and landing before consuming goods. An interrupted trip after pickup leaves unspent items with the worker. Worksite activity contributes to hours and cavecraft experience.

## Integration and persistence

- `PlayerJobCommand` accepts the new `specialist` action. `player_employment` keeps the existing attendance, grade and payroll contract. Optional `specialty` selects the local duty. Artisan rows also hold `order_day`, `process` and `finished`. Existing appointments remain stewards.
- `specialist_work` quotes benefits against existing fleet, pump, crop, market and workshop objects. `contract_batches` removes the reserved crew unit from both the labor reservation and the assignment before production. The workplace ledger stores the result. Inspections use reference calculations and never book work.
- `MinePumpCommand` accepts `crew`. `MinePump` adds optional `automatic` (defaults on), `crew_uid`, `crew_until` and `visits`. The existing pump verifier checks types, ranges and links. The lease expires after 360 game minutes, or earlier when the worker or route disappears. The existing NPC task list carries the pickup and service steps. No save schema bump, new geography or RNG stream.
- `mine_crews` enters through the nearby NPC work planner. It checks at most 64 installed pumps, up to four eligible workplace stores and the local market for each job. Existing extraction trips continue. Distant regions receive no invented replacement crews. Failure to reach the site, a blocked shaft, lack of fuel or insufficient labor can stop maintenance.
- `ws_industry_v1` mode 4 in `tools/blood_terrain/industry.blood` computes pump and hull job eligibility, priority and minutes. `worldseed.systems.industry.maintenance` is the Python reference. Native sessions also reuse mode 3 for attendance, raises and wages. Python owns navigation, physical transfers, ownership, plant and hull changes, and settlement of the order. No DLL is required to load the save.

## Validation and boundaries

`tests.test_specialist_crews` exercises all five contracts, daily production displacement, funding and attendance, interrupted trips, capacity, pickup and service, board navigation, save defaults and malformed data. On Windows the DLL tests compare 3,072 boundary combinations against Python and compare the complete resulting simulation state for an autonomous visit and a shipwright shift, including pay. A disposable market save with an 08:00–09:00 paid freight shift and pump settings passed `tools/verify_save.py`.

The combined run on Windows using Python 3.14 passed all 60 tests in 78.679 seconds, including the 12 new tests. The two new DLL comparisons reported zero fallback calls and zero errors. The test duration is a regression check, separate from any gameplay benchmark.

```powershell
python -u tools/run_ci_check.py --name crew-combined-final --timeout 142 -- py -3.14 -X faulthandler -u -m unittest -v tests.test_powered_drainage tests.test_specialist_crews tests.test_phase4_miners tests.test_player_employment tests.test_blood_industry tests.test_workplace_hiring tests.test_workplace_logistics
```

The tests use prepared and synthetic local fixtures. Actual frequency of spare artisan orders, crew arrival in dense settlements, and pay balance still need a longer playtest. If interrupted trips leave miners overloaded in practice, add a return-to-store task using the current carried inventory and transfer ledger.
