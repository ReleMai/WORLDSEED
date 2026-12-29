# Dev96 • Camps, road encounters and journal

## Settlement plans

New games pin settlement plans at v17. World geography, route generation, hydrology and save schema stay pinned independently. V16 retains its old survey and crew size. V15 and earlier have no generated road-company district. There is no bulk migration or relocation of existing residents.

- `frontier_sites.extend` places civic lots and the prison curb board. `frontier_camp.extend` selects a separate legal clearing and commits the complete site only after planning all four buildings. Camps require a 25 by 23 legal footprint, a buffer from other lots and a bounded, contiguous path to a prepared street. Planning favors trade approaches. Center setbacks range from 72 cells at homesteads to 128 at cities. A constrained coastline or slope can still preclude a camp. An unbound settlement has only local roads and cannot guarantee passing freight.
- `camp_yard` owns the connected cardinal palisade, one open gate, six sleeping tents, two fires, two outdoor cage props and scattered debris. Wall suffixes name the two connected neighboring directions. Bonfires light nearby cells. Operational prisoner custody still uses the existing secure indoor stockade. Litter uses passable fixtures over the original ground. No new terrain layer is generated.
- `SettlementPhysicalizationSystem` rebuilds `bounty_points`, `camp_tents` and `ambush_paths` from indexed plans. The latter starts at the road and ends at the gate. Regional travel avoids the entire yard and its seven-tile margin. Market routing excludes the ambush trail. All office and camp doors have real frontage. The startup camera and actor landing use the final prepared camp, including changes to the provisional gateway.
- `outlaws.activate` assigns six additional ordinary raiders to actual canvas tents with string `backstory["bunk"]`. Two form the roadside watch, two patrol, two rest. They rotate every eight game hours. Arrivals spread across prepared fire, tent and trail positions. The existing bounded company roster remains authoritative. New deterministic namespaces are `camp-scraps` for debris and `camp-post` for directions of sentries.

## Road encounters

- `frontier_raids` tests current projected head and wagon cells through the actor's prepared line of sight. Only adjacent raiders stop a passing train for five game minutes. Nearby available fighters improve the odds against actual crew guards. A failed attack can injure the attacker. A successful attack moves one unit from freight to the carrier, updates value and provenance, and credits the tent only on delivery to its door or keeper. The shared company cooldown is one hour for wagon attacks and eight hours for market stock. These encounters run on local simulation ticks only.
- `AskCaravanCommand` with topic `hail` revalidates the nearby leader before interaction. The discussion pauses real-time advancement and the train waits ten game minutes on the road. Inspection remains read-only. `CaravanState.halt_until` defaults to zero on legacy saves. `caravan_routes.travel_elapsed` prevents backward jumps and charging overlapping halts twice. The existing arrival delay and held time include that stop. Verification rejects negative deadlines and deadlines past arrival.

## Journal

The parchment binding uses a right-hand illustrated index and left-hand detail leaf. Personal contains Conversations grouped by speaker UID, plus Notoriety with current local and regional warrants, watch search and pursuit, and worn colors. People shows a met speaker's portrait, attitude, relationship values, last remembered exchange, known faction standing and specialty. World → Knowledge → Languages opens one vocabulary per language. Conversation and vocabulary indices use NavigationStack children, preserving parent selection and leaf position. Full text remains pageable.

The existing 48 recorded exchanges remain bounded. The chronological Journey pages and keys remain available to old bookmarks. Camp and prisoner story answers are recorded for introduced speakers. Browsing creates no facts. Portrait composition is restricted to visible journal entries with a known introduction. Unknown towns are withheld even when the player owes copper.

## Evidence

- The bounded 100-test selection covered camp generation, patrols, freight, dialogue, walls, travel, release pins, journal navigation, privacy, theft, listening and legacy fingerprints. `tests.test_frontier_camp` covers repeated generation, cardinal wall directions, passable approaches, regional road diversion, staffed bunks and round-trip persistence.
- After spreading arrivals, 36 focused camp, company, patrol, weather and caravan staging checks passed. `compileall` passed and `tools/verify_save.py` accepted copies of both fresh campaigns.
- A bounded 25-case v17 terrain matrix passed layout inspection. An additional check found every frontier office, camp and prison board across the five synthetic archetypes and five population sizes.
- The second `company-river` start had 12 outside company members on separate prepared, passable cells. Four recruits started beside their own tents, two at the ambush, and two specialists at fires. In a campaign copy, a controlled freight contract on the actual regional trace stopped for five minutes. Five ore became four aboard plus one in the loot tent after the carrier walked home. The nearest regional road remained eight cells from the camp plot. Manual renders used the game's journal at narrow and desktop sizes.
- These are targeted development checks. Full release hardening is separate.
