# WORLDSEED simulation research

Start with [the latest build](../handoffs/DECKS_AND_TAVERNS.md) for what to try. The [engine inventory](../handoffs/BLOOD_INVENTORY.md) separates Python ownership from the calculations sent to Blood. Open this repository's `docs` folder as the Obsidian vault. All the links below work relative to the vault.

## Current questions

| Question | Where to look |
| --- | --- |
| How can I board a ship or call for help? | [Deck duties, distress and towing](../handoffs/SHIP_RESCUE.md) |
| Who took the last bedroom? | [Shared room stock, ale, social visits and dice](../handoffs/TAVERN_LIFE.md) |
| What did the latest tests establish? | [Village arrival and broader checks](../handoffs/DECKS_AND_TAVERNS.md) and [pinned replays](../evidence/blood/decks-and-taverns.json) |
| Who is at sea and who gets paid? | [Ship households, watches, rations and wage arrears](../handoffs/SHIP_HOUSEHOLDS.md) |
| Why did my cart stop moving? | [Check the animal, its provisions and the loaded weight](../handoffs/DRAFT_ANIMALS.md) |
| Should I chip or crush a boulder? | [Assays, recovery and furnace charges](../handoffs/ORE_GRADES.md) |
| Where can I buy a meal and sleep? | [Walk to the Silverhaven tavern](../handoffs/TAVERN_VOYAGES.md#spend-a-night-in-silverhaven) |
| What matched across the new Blood calculations? | [Native comparisons and replay evidence](../evidence/blood/tavern-voyages.json) |
| Why is the harbor quiet? | [District and road survey](../handoffs/HARBOR_DISTRICTS.md) and [staffing, fitting and loading](../handoffs/DOCK_CREWS.md) |
| How much can I lift and how does an ox help? | [Hands and cargo](../handoffs/HANDS_AND_HARBORS.md) and [exact comparisons](../evidence/blood/working-harbors.json) |
| Who can fix my pump or hire me for specialist work? | [Mine crew and specialist jobs](../handoffs/SPECIALIST_CREWS.md) |
| What makes a merchant buy a ship and how do they get paid? | [Fleet accounts](../handoffs/COASTAL_FLEETS.md) and [route planning](../handoffs/OCEAN_ROUTES.md) |
| Can a coal pump feed my fields? | [Shaft controls and water accounting](../handoffs/POWERED_DRAINAGE.md) |
| How do I earn a regular wage? | [Permanent posts and promotions](../handoffs/PLAYER_EMPLOYMENT.md) |
| Can I follow ore from a flooded shaft to the market? | [Mine to harbor](../handoffs/MINE_TO_HARBOR.md) and [surveying and drainage](../handoffs/DEEP_WORKINGS.md) |
| How do I hire on, sell a stack or trade at a distant booth? | [Workplace boards](../handoffs/WORKPLACE_HIRING.md) and [counter controls](../handoffs/COUNTER_TRADE.md) |
| What did the new replay compare? | [Ocean fleet checks](../evidence/blood/ocean-fleets.json) and [earlier mine-to-harbor digests](../evidence/blood/mine-to-harbor.json) |
| Can I enter the logging lodge and see its history? | [Profession houses and plan 20](../handoffs/PROFESSION_HOUSES.md) |
| What moved into Blood? | [Job allocation](../handoffs/BLOOD_LABOR.md) and [NPC routing](../handoffs/BLOOD_NPC_TICKS.md) |
| Can a merchant ship from a locked shop? | [Enclosed shop freight](../handoffs/SHOP_FREIGHT.md) |
| Why did a Python-only grid fail? | [Isolated processor comparison](PROCESSOR_ISOLATION.md) |
| What could mining and ocean gameplay become? | [From mine to harbor](MINES_AND_WATER.md) |
| Why were only sixteen crops planted? How many are supported now? | [Seed budgets, working fields and livestock](../handoffs/FIELD_SCALE.md) |
| Who pays for a delivery, and who owns a private wagon parcel? | [Player requests, trade chapters and consignments](../handoffs/CARAVAN_ORDERS.md) |
| Can a farm family keep its pantry if someone buys the house? Which serving is fine? | [Property and meal grades](../handoffs/PROPERTY_AND_MEALS.md) |
| Did the Windows crashes repeat? | [Isolated tests, failures and reproduction](PYTHON_CRASHES.md) |
| Is 60 FPS sustained? | [Pending display measurements and earlier timings](FRAME_VALIDATION.md) |
| Where did Python and the native worker agree? | [Exact replay evidence](../evidence/blood/freight.json) |

## Research trail

1. [Scaling review](SCALING_REVIEW.md), [original integration proposal](BLOOD_PROPOSAL.md), [market baseline](../handoffs/ENGINE_BASELINE.md) and [territory and forestry measurements](../handoffs/ENGINE_PHASE1.md). These records predate the current preview. Proposed capacities have to be demonstrated individually.
2. [Flow routing](../handoffs/BLOOD_FLOW.md), [climate and terrain](../handoffs/BLOOD_TERRAIN.md), [living-world initialization](../handoffs/BLOOD_LIVING.md), [region plans and resources](../handoffs/BLOOD_REGIONAL.md), [terrain and spawn](../handoffs/BLOOD_SURFACE.md), [settlements](../handoffs/BLOOD_SETTLEMENTS.md) and [buildings and worksites](../handoffs/BLOOD_BUILDINGS.md).
3. [First simulation preview](../handoffs/BLOOD_ENGINE.md), [live simulation rewrite](../handoffs/BLOOD_SIMULATION.md), [pathfinding and rendering](../handoffs/BLOOD_PATH_RENDER.md), [system coverage](../handoffs/BLOOD_SYSTEMS.md) and [NPC execution](../handoffs/BLOOD_EXECUTION.md).
4. [Connected economy and civilization](../handoffs/BLOOD_CIVILIZATION.md), [husbandry and ecology](../handoffs/BLOOD_HUSBANDRY.md), [industry and careers](../handoffs/BLOOD_INDUSTRY.md) and [kinship](../handoffs/BLOOD_KINSHIP.md).
5. [Market wards](../handoffs/BLOOD_MARKET_WARDS.md), [outdoor professions](../handoffs/FIELDWORK.md), [merchant operations](../handoffs/MARKET_LIFE.md), [family and local conversation](../handoffs/DYNASTY_TALK.md), then [freight and farm scale](../handoffs/BLOOD_FREIGHT.md).

## Measurement archive

The JSON files below preserve the underlying numbers for 119 earlier runs, including pilot traces. Each original filename is a top-level key, so search the archive for the filename in a report. Use the corresponding handoff to identify the seed, versions, hardware, method and accepted result. Old trials include development experiments and busy desktops. Their measurements are historical. Raw game saves, machine-specific debug dumps and private player data are excluded.

| Evidence | Records | Coverage |
| --- | ---: | --- |
| [Creation](../evidence/blood/creation.json) | 24 | Terrain, hydrology, regions, plans, entry points and construction |
| [Live simulation](../evidence/blood/engine.json) | 42 | Native startup and play, path and rendering experiments, crowd shifts |
| [Frame times](../evidence/blood/frame-time.json) | 16 | Paired clock, CPU and display trials |
| [Civilization](../evidence/blood/civilization.json) | 16 | Multi-season checks and connected systems |
| [Markets](../evidence/blood/market-wards.json) | 21 | Plan 18, seasonal movement, merchant districts and daytime play |
| [Plan 20](../evidence/blood/premises.json) | Current | Checkpoints, full simulation tick durations, property entries, Windows grid checks, layout audit and soak |
| [Labor](../evidence/blood/labor.json) and [NPCs](../evidence/blood/npc-ticks.json) | Current | Isolated before and after timings on a common plan 19 save |
| [Plan 19](../evidence/blood/freight.json) | Prior | Hourly and seasonal state, untimed gameplay checks, profiler samples, layout and soak results |

The oldest market evidence is also available for [Dev92](../evidence/dev92-market.json) and [Phase 1](../evidence/dev92-market-phase1.json). For comparison, check that both replays used identical initial state, scripted inputs and terrain versions. An elapsed worker time omits Python preparation, transfers, presentation and stalls. A high simulated throughput alone cannot answer a display-performance question.
