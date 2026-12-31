# Ship decks, rescue watches and the evening inn

[Research](../research/BLOOD_RESEARCH.md) · [Blood inventory](BLOOD_INVENTORY.md) · [Replay records](../evidence/blood/decks-and-taverns.json)

## Try the update

Launch the [Blood preview](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) from this checkout. Choose **Village** for a new settlement with a staffed inn. **Space** toggles manual pause. The field clock shows how to resume while paused.

| Where | What to try | What can change the outcome |
| --- | --- | --- |
| Town street | Enter the tavern from 15:00 to 21:30. Ask the keeper for a room before 17:00, then check vacancies later. | [Guests](TAVERN_LIFE.md) pay out of their own purses. Hungry households protect their money. Ale can sell out. Visitors talk, become tipsy or drunk and play for copper. Guests take the same rooms the player can rent. |
| Livestock market | Bring a parked cart, stand next to the market and use **Enter → Hands & cargo**. | [Horses, mules, donkeys and oxen](DRAFT_ANIMALS.md) have individual fitness, weight limits, pace, care needs and hire prices. Only available local animals can work. |
| Working quay | Within three cells choose **Enter → Interact → Merchant ship → Board**. Walk around the mast to the helm and inspect the hatch and bunks. | [Deck duties and rescue](SHIP_RESCUE.md) depend on a ship in port, its signed crew, condition, supplies and an open shipping lane. A rescue boat needs a crew and a usable passage. |

The player can steer for a watch on a chartered route. First-time disembarkation may pause while the destination region prepares. Only NPCs wager at dice. Long-distance caravan trains still use oxen.

## Starting in the right place

The start picker previously chose a provisional gateway. Route binding could move the finished town outside the cached chunks. An unsuccessful search could hand back that first coordinate even in open wilderness. A second source of confusion was the choice of meeting point in a town with several market halls. A sorted building ID could point at a secondary exchange.

* `worldseed/app.py` uses the common for initial terrain preparation and requires an enclosed inn on a proposed town start. New village and capital slots retry a bounded set of candidates. Failure reports that no street was available. Existing slots are excluded from new-file cleanup.
* `systems/town_arrivals.py` checks the selected region and ruling seat after activation. It prepares the local area around the final inn or market when cold. It checks public road ownership, buildings, occupants, resources, creatures and swept movement. Four open directions are preferred, with a minimum of two. Ordinary walking and UI inspection never invoke this search.
* Plan 22 checks the first planned exchange before secondary markets. New non-homestead towns try a dedicated inn, compact street frontage and then a legal residential parcel. Existing ownership, home capacity, staffing and work schedules still apply. A new start rechecks the opening shift after warming the street. Replay tests found the keepers inside in both tested village worlds. See [layout audit](../../tools/audit_settlement_layouts.py) and [arrival regressions](../../tests/test_town_arrivals.py).
* The plan change is independently pinned. Existing saves keep their older lots, terrain and recorded positions. There is no automatic retrofit of missing legacy inns, new equid pens or relocation of existing characters. No universal guarantee of continuous staffing follows from a building being present. Destruction, death and off-shift hours still matter.

## Simulation boundary and persistence

The DLL uses three additional operations on existing exports. Market operation 13 resolves relief passage work and holds. Husbandry operation 8 advances individual team condition and provisions. Industry operation 6 calculates drink, intoxication, lodging and wagering choices. Python retains the authoritative actors, inventories, currency, physical plans and locks. [The inventory](BLOOD_INVENTORY.md) lists the eligible launch paths. Village and capital creation use Python. The preview can enable native calculations when play begins.

The save schema is unchanged. New optional ship and stay fields have empty defaults. Decks reuse the interior model. Bookings end at checkout. Named working animals retain pen identity on return. Pen-only species are excluded from new wild cohorts. Existing wild records remain intact. No new terrain or route generation version was introduced. The three subsystem notes describe their data owners, deterministic choices and recovery rules.

## Verification

* Blood 0.0.27 passed 108 of 108 tests. The released DLL matched the checked sources. Direct comparisons covered 9,072 rescue cases, 8,192 team rows and 7,776 guest rows. The [raw report](../evidence/blood/decks-and-taverns.json) records the selected checks and simulation hashes.
* Python and verified Blood matched at 25 hourly checkpoints including the starting state, five seasonal checkpoints including the starting state, 105 market checkpoints and 76 season-change checkpoints. The day test also compared four database tables. No reported native errors or fallbacks occurred in these traces. Rescue and draft coverage comes from dedicated scenarios.
* The deck and controlled tow each matched seven hashes. The latter started with 19 flour on a damaged hull and brought the player safely back. Five paid stays survived a SQLite reload. Three further hours in both backends ended with seven paid rooms, 25 visits, three ales and four settled dice games. All 11 tavern batches verified.
* Three seeds across five economic profiles and five population ranks passed 75 layout audits. All 60 hamlets through cities had an enclosed inn. Homesteads are exempt. The one-year smoke run advanced 120 game days with no reported invariant errors.
* The bounded development groups recorded 972 passing Python test executions including 302 Blood adapter and simulation tests. They cover startup, movement, rendering, trade, combat, dialogue, household budgets, travel, saves and the new systems. Save checks included three copied prior checkpoints, three newly generated slots and an independently verified recovery copy. Held movement and manual pause were replayed through the game loop with a dummy SDL display.
* A previously reported exterior iterator failure did not reproduce over 540 prepared 1920 × 1080 frames at three locations, including the reported camera area. Tests used processor affinity consistent with [prior Windows diagnostics](../research/PROCESSOR_ISOLATION.md). The underlying cause remains open. No user machine settings changed.

This is development validation. The frame traces compare simulation state. Live frame pacing, a naturally occurring full rescue, extended foreign-port arrivals and full release hardening remain separate checks.


## Integration follow-up

The first automated gate identified two assumptions that changed with settlement plan 22. A theft report now uses the same hall ordering as trade and pathfinding, including where two sites share a frontage. The property regression checks the primary planned hall and the previous version's lowest-ID hall independently. A smith's workshop chest supplied the ore and coal, while household storage received the bloom. The indoor work test now requires a gain of one at home, a single transfer into that container, unchanged workshop bloom stock and an empty carry slot for that item.

After the initial scene preparation checks, the Windows OpenGL client ran at 1920 × 1080 on a GeForce RTX 4060 Ti. Held W/A/S/D after a deliberate pause and resume worked on a recovery copy and two new village starts. Rendering the occupied taproom, the merchant deck and the previously reported crash location preserved gameplay state. These were short automated smoke checks with a hidden game window.
