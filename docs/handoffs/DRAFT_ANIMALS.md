# Individual draft cattle

## Playing

Use **Enter → Hands & cargo** next to a parked cart at a discovered cattle market. Hire costs 60 unmarked copper, transferred to the town. A fit, unleased animal must exist in a local pen. The keeper brings it to the market. An empty pen cannot supply a team.

- Inspect a visible team beside you to see its name, gross load, current pulling limit, speed, stamina, hunger, thirst and distance hauled. Its coat follows its identity when parked or in motion.
- A handcart carries three containers. Hitching a cow raises the slot count to six. Weight includes the containers. A healthy, rested and fully provisioned animal can pull up to 365 kg. Heavier freight costs more stamina per step. Injuries and unmet needs reduce capacity. A spent or overloaded team stops.
- Park before tending the animal. Give barley, wheat or corn, use clean water, or ready a filled bucket to water it and recover the empty pail. Idle hours restore stamina if hunger and thirst are below 75.
- Return the animal at its home market. Leave at most three containers aboard. If the pen is full, the keeper cannot accept the return.

## Authority and persistence

`systems/draft_teams.py` owns selection, custody transfer, load, work, recovery and release. `systems/draft_care.py` handles the player commands and read-only reports. A cart in `systems/cargo_state.py` retains its species flag and adds `draft_uid`, `home_x`, `home_y`, `work`, `distance` and `idle_hours`. The harnessed `CreatureState` transfers from the pasture index into `LivingWorldState.draft_animals`. Its pen, product history, health and name stay with it. Pen reconciliation reserves that member's identity while away. Returning restores that individual to a clear pen cell. The name uses the existing UID with the deterministic `draft-cattle` / `draft-ox-name` namespace.

The optional table has at most one row per cart and the existing 256-cart limit applies. The save verifier and load path reject duplicates, missing references and invalid condition values. Existing species-only hires get a stable `draft-legacy:<cart>` identity during load. They can be returned at a market to an outside drover since they have no source herd. No geography, route, settlement-plan or save schema version changes.

## Simulation and Blood

Dock crews and market haulers use the same pool of real cattle as the player. A crew can use a handcart when no ox is available. Fixed-tick and continuous movement account for tow speed and record work on successful cell crossings. An idle, empty town cart returns its animal after eight hours when the pen is active. Town teams within 256 cells draw feed and clean water from town stores, reserved in cart UID order. Player teams require player provisions.

`ws_husbandry_v1` operation 7 implements the hourly condition calculation in `tools/blood_terrain/husbandry.blood`. The Python reference is `draft_teams.condition`. Each input row contains energy, hunger, thirst, pain, elapsed hours, work and two reserved ration counts. Each output gives the three new condition values and two consumed quantities. The existing worker bridge checks the batch before changing animals or inventories and falls back to Python if unavailable. Long gaps fold into one calculation per team per simulation boundary. No UI path advances needs.

## Evidence and limits

- `tests/test_draft_teams.py` covers exclusive custody, upgrade and round-trip behavior, work, rest, ration conservation, malformed native responses and exact Python/Blood state comparisons through a five-million-minute jump. A separate 4,096-row comparison includes the maximum supported inputs. All five native batches matched with zero fallbacks and zero errors.
- `tests/test_blood_cargo.py` exercises market payment, depleted herds, nearby inspection, feeding, bucket recovery, blocked and successful movement, parking, visibility and return with freight. Dock, market and workplace tests cover NPC integration.
- The eight focused suites passed 56 tests across draft teams, cargo, dock crews, market haulage, workplace logistics, husbandry, settlement diversity and free movement. The expanded draft comparison also passed when rerun with the joint Blood DLL.
- A disposable copy of the v21 `worldseed-market-0` fixture generated Blackhaven with 285 residents and two cattle. After positioning the player at its market (-1597, 1779) with a cart and 60 copper, hiring Junipermane debited the fee and survived pen reconciliation, SQLite save, `tools/verify_save.py` and reload. The same UID returned to the pen at (-1640, 1772).

The keeper handoff is abstract. While harnessed, a cow shares the yoke's movement and does not roam, produce milk or run independent combat AI. Breeding, separate animal pathfinding and other draft species remain future work. A future livestock transport system could animate the keeper's trip to the pen. The checks above do not establish live frame rates.
