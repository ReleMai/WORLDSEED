# Individual draft animals

## Hiring a team

Stand next to your parked cart within one tile of a visited livestock market. Open **Enter → Hands & cargo**. Each offer names a fit animal present in a local pen and shows its current pulling limit and fee. The keeper checks availability, load and price again before taking unmarked copper. The settlement receives that payment. A depleted herd or an animal already working for someone else cannot supply a team.

| Team | Hire in copper | Maximum gross load | Empty pace at full fitness | Hourly hunger / thirst | Work points per stamina |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ox | 60 | 365 kg | 94% | 2 / 3 | 12 |
| Draft horse | 95 | 310 kg | 111% | 3 / 4 | 12 |
| Mule | 75 | 280 kg | 91% | 2 / 2 | 16 |
| Donkey | 35 | 175 kg | 76% | 1 / 2 | 18 |

Pace is relative to walking unencumbered. A handcart holds three containers. Hitching any of these animals raises that to six, subject to the combined weight of the goods and their containers. Injury, hunger, thirst and fatigue reduce the safe load. An exhausted or overloaded animal stops.

- Inspect the team beside you for name, species, gross weight, current load limit, pace, condition and distance hauled.
- Park to offer barley, wheat or corn and clean water. Watering from a readied bucket returns the empty pail. Rest restores stamina if hunger and thirst are each below 75.
- Return a parked team at the home market. Leave at most three containers on the cart. If the home pen has no clear cell, the keeper cannot take the animal back yet.

## Supply and ownership

New settlement plans from v22 retain the two food species at livestock holdings and add two working animals to the existing pen where space permits. Dry sites (wetness below 36) raise donkeys. Steeper terrain (slope at least 32) or timber scores of at least 70 favor mules elsewhere. Other sites raise horses. The missing-environment fallback is donkey. Settlements without livestock specialization do not receive a free herd. Plans through v21 keep their original species and geography. A pre-v22 world does not gain new equids just by being loaded.

`settlement_population._sync_livestock` materializes stable pen slots using the existing `settlement-livestock` namespace. The keeper transfers the actual `CreatureState` between `state.creatures` and `state.draft_animals`. A hire keeps its pen, health, name and product history, with one `Cart.draft_uid` owning the harness. Named returned animals keep their identity and condition when the player leaves. Their cells are reserved before any missing pen slots refill. The far-creature cleanup can still discard ordinary unnamed livestock. The Python and Blood survey paths skip species whose only habitat is `domestic_pen`, avoiding wild copies and empty per-cell cohorts. Existing cohort records are preserved.

`draft_profiles.PROFILES` owns the Python tuning and stable species codes. `draft_teams` manages names, custody and work. `draft_care` supplies local offers, reports and commands. The existing `draft-cattle` / `draft-ox-name` hash uses the animal UID. The player command `CargoCommand(...,"team",cart_uid,target=animal_uid,count=quoted_copper)` binds both the individual and price. A legacy targetless command still requests an ox. Existing paid cattle without identities convert to `draft-legacy:<cart>` on load and return to an outside drover.

No save schema change. The existing 256-cart cap bounds the harness table. Additional persistent animals are bounded by the original slots in visited pens. Loading and `tools/verify_save.py` reject mismatched species, duplicate ownership and missing identities.

## Work and Blood

Market and dock crews draw from the same local stock. They prefer the greatest current load capacity and can use a handcart if no fit animal is available. A town cart parked empty for eight idle hours returns its team when the pen is active and has room. Town teams within 256 cells of home reserve grain and clean water in cart UID order. The player supplies personal teams. Actual steps add load-dependent work, while a long jump folds elapsed hours into one calculation per team.

`ws_husbandry_v1` operation 8 accepts stamina, hunger, thirst, pain, elapsed hours, accumulated work, reserved grain, reserved water and a species code. Codes 0 through 3 correspond to the table above. Operation 7 remains the eight-word cattle contract. Both return stamina, hunger, thirst and two consumed amounts. The host validates the batch before committing any changes. `draft_teams.condition` provides the Python reference and fallback.

## Art and verification

`worldseed/presentation/work_equids.py` draws the articulated legs, neck, tail, breed markings and harness. Run `py -3.14 tools/paint_wildlife.py horse mule donkey` to rebuild only these portrait pairs, reference studies and 24-frame × five-bearing sheets. Leftward bearings mirror the opposing gait. The same rig draws harnessed carts in the software and GPU actor paths. No generation credits were used.

- The bounded Windows Python 3.14 run with the joint DLL passed 136 tests across 20 modules in 56.7 seconds. It covered cargo, animal care, wild cohorts, settlement planning, hauling, field work, movement and sprite content.
- `tests/test_equids.py` checks six cases covering versioned herd selection, capacity, work, market offers, stale quotes, payment, custody, NPC yard use, rendering and parity. The joint DLL matched all 8,192 mixed rows and four full-state boundaries through a 5,000,000-minute jump with scarce rations. All five batches verified with zero fallbacks and errors.
- `tests/test_blood_entities.py` checks the shared wild-species filter. `tests/test_dev43_settlement_diversity.py` checks six-member pen materialization, repeat activation and a named animal returning to a different stall. The existing cattle tests cover the legacy load path, care and a separate 4,096-row comparison.
- A disposable v22 `worldseed-market-0` fixture produced Blackhaven with 285 residents. The test positioned a player with a cart and 100 copper at the market (-1597, 1779). Two oxen and two donkeys were offered. Hiring Brackentrail for 35 copper survived pen reconciliation, SQLite save, verification and reload. Returning the same UID restored Brackentrail at (-1629, 1766). The earlier v21 test hired and returned Junipermane for 60 copper.

The keeper handoff is abstract. Harnessed animals share the cart's path, suspend pasture output and have no separate combat AI. Long-distance caravan trains keep their existing ox teams. Breeding and independently walked deliveries between pen and market remain outside this update. These checks do not measure frame rate or confirm live play feel.
