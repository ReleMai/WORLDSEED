# Ship crews and household livelihoods

This updates the earlier [dock crew handoff](DOCK_CREWS.md). New home-port charters on settlement plan 21 and later bind actual people to captain, mate and boatswain posts. A small port can still launch with a single hand. Existing voyages retain their prior contract until the next charter at home.

## From a household to the watch

- A charter draws on the same general workforce budget used by other employers. A port first considers eligible adult sailors and unemployed residents. Protected work, other contracts, migration, passenger duty, interiors, carts and carried freight prevent recruitment. Veterans receive preference on their former vessel.
- If a town has workers represented only in aggregate, a berth may promote one to a persistent person. The identifier and name then refer to one resident, with a household and an initially empty purse and inventory. The settlement population does not grow. Existing households, spouses, kin, skills and cash stay with recruits. New households obtain homes through ordinary property binding when the settlement is active.
- At a staffed physical port, workers walk to the actual pier. The ship waits for sign-on and for its paid shipment to reach the dock. Enlisted sailors leave the local actor index when they board, stay with their vessel through the foreign call, and return to the index on disembarkation at home. Remote ports use the same residents, payroll, provisions and watch schedule with coarse embarkation.
- Port stores provision each sailor with up to four staple units and four clean waters, subject to availability, current pack contents and physical carrying capacity. Meal grades follow the units. There is no automatic resupply while under way. Provisions are a port contribution. The vessel owner pays wages.
- The captain earns two copper at sign-on and deck hands earn one each. Duty on a four-hour watch boundary earns the role rate plus a seamanship premium. The owner settles real earnings at port calls. Both household budgets record payment. Unfunded balances survive and prevent the next charter at home until paid. A sailor who inherits the hull cannot collect a wage from their own purse.
- Sailors advance the common NPC metabolism. They eat and drink from their own inventory, gain seamanship through duty, rest off watch and contribute to the existing sailing calculation. Storms call every fit hand to duty. A ship with no living sailor at 15 HP or above holds passage. Food and labor records prevent duplicate household or municipal charges.

## State and presentation

`ship_crews.HiringPool` builds one roster lookup during dispatch. `dock_work` retains physical action ownership. `crew_watch.progress` batches living sailors once per hourly transport boundary. Python remains responsible for identities, inventory transfers, household transactions and the authoritative clock. Blood market mode 12 (`SEAWATCH`) computes the watch assignment, fatigue, meal and water decisions, steering contribution and wage accrual. The transport clock bounds repeated calls in the same hour. Each batch is bounded by three berths per hull and the existing 128-hull cap.

`MerchantShip.enlisted` maps roles to NPC IDs. `wages` stores unpaid copper per sailor, capped at one million per person. `watch_minute` prevents duplicate watch processing. Old records default to empty mappings and a clock of -1. The existing fleet validator checks role uniqueness, actor and household references, aboard tasks, custody and arrears. This uses the current save schema with no geography changes. Name selection reuses `merchant-pilot` and `merchant-crew` and no new random stream.

Visited home-port accounts report each sailor's status, unmet needs and unpaid wages. Discovered and introduced people also show their names, skill and household size. The screen is read-only. At sea the ship represents the crew's location. There is no playable deck interior or rescue voyage for a crew lost at sea.

## Validation

The bounded Python 3.14 run passed 102 tests in the ship household, dock, fleet, market, household food, employment, kinship, property, meal, ocean route and market haul modules. `tests/test_ship_households.py` includes 5,184 Blood/Python boundary rows, complete sailing and payroll replay, real boarding, loss of all fit hands, ownership inheritance, household accounting, discovery filtering and invalid save cases. Targeted compilation passed.

Two independent copies of the prepared plan 21 Silverhaven fixture ran 100 advances of five minutes, beginning at minute 480. The charter was triggered by the daily market update without extra goods or workers. The home ship enrolled an existing sailor and two promoted residents with physical home bindings. Distant Ashridge reserved one worker with a household. All 25 recorded authority digests matched across Python and Blood. Both SQLite checkpoints passed `tools/verify_save.py`. Reloading each corresponding save and advancing eleven more hourly steps across midnight matched all 11 additional digests. Together the runs covered 1,160 game minutes, 51 verified market batches and 76 individual watch rows without native errors or fallbacks. The fixture observed departure and sailing. A controlled round trip separately verified arrival, payroll, return and release.

Follow-up testing should exercise crew loss and rescue, and long-term wage defaults across several seasons. The generated trial measured deterministic simulation behavior only.
