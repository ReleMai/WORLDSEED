# Market wards and the working economy

## Start here

Use `RUN_WORLDSEED_BLOOD_PREVIEW.bat` on Windows with the current development DLL. The normal launcher uses the same rules in Python. Start a **new world** with seed `worldseed-market-0` and choose **Capital — city gates** for the layout below. The comparison tools move a disposable character to a public street beside the market. They do not open an installed character.

* Meet a merchant and ask about the town, work, shortages and family. Use **Ask a follow-up question** after an answer. As trust grows, ask a relative's name, then consult the family tree. Follow the [conversation walkthrough](DYNASTY_TALK.md) for disclosures, languages and deeds.
* Ask a local merchant or farmer about buying a field under **Trade**. Inspect the offer and the standing crops. Check field ownership in the farm menu or a visited town's record. The deed covers that parcel. Public lanes, fences and buildings keep their existing owners.
* Use **Enter** to open the farming actions. With a hoe or digging stick, dig an unbroken run of channels from dry soil next to freshwater to the side of a growing crop. Right-angle bends work. Diagonal contact does not. Check levels after advancing an hour. Backfill a link to interrupt the flow.
* Follow a worker during their own shift. Watch for a sale, look at the buyer's wares and consult the household and town accounts. Check the same shop after travel. Empty and closed counters are meaningful outcomes.
* For implementation details, see [farm and outdoor work](FIELDWORK.md), [merchant operations](MARKET_LIFE.md) and the [Blood inventory](BLOOD_INVENTORY.md).

![Four covered stalls, merchant tailoring in motion and two irrigation states](../../worldseed/assets/atlases/market_wards.png)

The PixelLab pixel-art workbench produced this single 192 × 160 sheet. The top strip holds four booth variants. Four cloth palettes have a second stride and back panels for the actor rig. The bottom strip supplies dry and wet channel tiles. Walking, reaching and job poses still use the resident's live body, equipment and facing. Both balance checks showed 63.50 generations remaining.

## What changed on the ground

The same Silverhaven seed and 509-person founding population produced **61 structures with plan 17 and 76 with plan 18**, up 24.6%. This includes outdoor worksites. The former capital had one shared exchange and no planted fields. The new one had three staffed enclosed shops, twelve separately staffed booths and four fields with sixteen planted beds. All fifteen trading places had individual merchant owners and physical storage. The audit found no broken entrances or disconnected streets. Of 87 named locals, two worked as farmers. The remaining population is represented in the town's demographic and labor accounts.

New towns start from the same geography, water, roads and resource potential. Rank and population set a larger survey area. Base dimensions rise by about a quarter plus two tiles for settlements above a homestead, capped before aspect adjustment. Housing goals rise by a third or three lots, whichever is larger, capped at 210. A goal can go unfilled when land, defenses or street access prevent construction. Housing capacity still comes from the finished plan. These changes expand the physical town without making population independently multiply.

| Place | Street and work pattern | Street stall ceiling |
| --- | --- | ---: |
| Homestead | Work and storage stay close to home | 0 |
| Hamlet | A cross street reaches small holdings. A prosperous hamlet can support a second enclosed market | 2 |
| Village | Market, primary workshops, outlying fields or specialist yards | 4 |
| Town | A second center near the charter's favored district and specialized trades | 7 |
| City | Three potential market centers, additional workshops, connected residential blocks and civic streets | 12 |

A founding faction favors a bastion, crossroads, terraces or spine layout in urban centers. It biases a smithy, weavery, general workshop or bakery block toward a garrison, market, working quarter or neighborhood. Terrain and culture still shape the result. A change in ruler preserves the original charter and street geometry. Booths need vacant 3 × 2 lots, a road entrance, a real counter and a clear approach. They cannot overlap another parcel or punch a gap through a wall.

Fertile gentle slopes have a better chance of supporting farming alongside another industry. The planner tries an estate, then a smaller compound. If neither fits it surveys fertile street-front gardens, a service building and, for a livestock economy, a pen. This last option made the difference on the tested hillside. A fishing or mining settlement still needs its corresponding natural resource.

## From work to sale

A job has three separate tests. Can this worker take the assignment? Can they get there, obtain the materials and use the station? After work, who can afford to take the result? A lucrative recipe can fail any of these tests.

1. The regional economy looks at existing stores, incoming freight, recipe dependencies, knowledge and the labor pool. It commissions whole crews and assigns named workers where available. A represented job reduces the anonymous allocation. A work animation never pays a second wage or creates output.
2. Each nearby resident follows their own timetable and physical plan. A shift can be interrupted by meals, locked doors, missing inputs, bad weather, crowding or the end of the day. Carried stock, home supplies, accessible workplace storage and public stock have separate owners.
3. A worker reserves or reaches a valid target, performs the task for its duration, then carries the result to storage or the market. Only a committed action changes the resource. Needs and production reserves reduce the quantity available for sale.
4. Workers may buy inputs from a merchant or the town. Retailers compete on quantity, price and ability to pay. A nearby retailer can outbid the ordinary market for a missing line. An order is checked again on arrival. An owned counter is usable only through reachable physical stock. An equipped garment and a personal meal are protected.
5. A household spends actual money. Food reserves and calories influence the next purchase. A paid delivery leaves public stock immediately and becomes usable in the pantry only after delivery. Trade receipts update household income or expenses without paying the same amount again.
6. Distant towns advance through labor, resource and stock aggregates. They retain named residents and significant events without replaying every footstep. Inspection never loads a new settlement or advances its economy.

### Production coverage

The content registry contains 704 item definitions and 334 settlement processes across 19 production occupations. The general profession system accepts 331 process identities. Quarrying, iron and coal trips go to the cave mining system. This counts routing coverage. It does not establish that every process finished naturally in a single campaign. Additional service and government jobs use their own duties and schedules.

| Workers | Inputs and actions | Where value goes |
| --- | --- | --- |
| Farmers, herders | Sow, draw water, tend, weed, clear vermin, harvest, save seed, gather fiber, care for livestock and collect wool or feathers | Stores and replacement seeds first, then available produce for sale |
| Lumberjacks, miners | Cut a real stand, work a cave face or find an accessible clay bank | Fuel, timber, bark, stone, clay, ores and coal |
| Fishers, hunters, healers | Fish local waters, target eligible small game, gather herbs, process fish and make remedies | Kitchens, households, tanneries and medicine cupboards |
| Millers, bakers, cooks, butchers, brewers | Process grain, cuts, vegetables, meat and other recipe inputs | Food, rations, ale and byproducts |
| Smiths, carpenters, masons, potters | Smelt, refine, shape and assemble materials at appropriate stations | Replacement tools, gear, containers, household ceramics and construction inputs |
| Weavers, tanners, scholars | Work fibers, hides and learned recipes including parchment | Cloth, clothing, leather and writing supplies |

The enlarged stock selection uses existing catalog items and their dedicated sprites. Initial endowments occur once. A capital receives a modest store of workshop materials so production can start before the first wagon arrives. Shop samples, merchant outfits, displays and domestic goods use the appropriate founding and transfer paths. A wealthy house can have more finished possessions in a wardrobe, tool chest or armory. Visiting a shop cannot refill it.

### Three production chains

**Wheat to traveling food.** A controlled caravan test began with 400 wheat in the village. A two-wagon shipment delivered 54 to the city. Sixteen runs each of milling, baking and drying turned 32 wheat into 32 flour, then 32 bread and 48 rusks. The next charter brought 12 rusks back. Across the two towns the count was 368 wheat and 48 rusks. The test selected the three real processes explicitly and checked money conservation. In ordinary play a shortage of fuel, labor, money or work time can leave flour unsold or bread consumed before the next departure.

**Ore to an heirloom.** Two iron ore and one coal make a bloom. One bloom and two more coal make a steel billet. A billet and hide can become a steel helmet. The sword recipe also checks its tagged ingredients. Career level, tool and station support, founding prosperity, guild strength, food stress and a deterministic production roll affect quality. Only a rank-nine or rank-ten maker can exceed 89. At 90 the object gets a distinctive name and history entry. Its identity follows it through storage and sale. A maker can leave eight marked examples, keeping a slot for an exceptional piece. A rural specialist can qualify. Older founders have a one or two percent mastery chance outside capitals, twelve percentage points higher in capitals. Geography never grants an automatic perfect item.

**Field to supper.** A turnip and a cabbage make hearth root stew. A wealthy kitchen with an experienced cook and sufficient supplies favors more complex dishes. Hunger and low cash remove that preference. Quality for meals currently comes from the chosen recipe and its actual nutrition. There is no independent per-serving chef score. A controlled field run advanced the crop to maturity, then let the farmer perform the work. Two harvests stored nine beans and four seeds. Six beans sold in two transactions and the purse rose from 15 to 21 copper. Small-game and vermin actions have different targets. Beds track pest pressure separately from individual wildlife.

## Prices, freight and hardship

The Granary Circle, Fellowship of the Hammer and Carters' Exchange draw on existing trades, civic influence and real purses. A richer merchant has greater access to capital but recent winners incur a penalty. A contender's skill, influence and hardship also affect the bid. A trader can afford a street booth sooner than a permanent shop. A new 6-cell stand costs 30 copper and requires working capital after purchase. The town keeps the title if nobody qualifies.

A charter requires a usable outbound and return path on the strategic graph, up to four legs each way. A shortage, capacity, crew availability, affordability, outstanding orders and the local reserve constrain the load. The four funding tiers allow 12, 28, 32 or 36 units per wagon, with at most two wagons. The weakest road still limits the train. Outbound freight leaves space for operations. The crew is unavailable for home labor while traveling.

The capital pays at arrival. Unsold units can travel back. The driver protects the float and spends at most three quarters of available proceeds on the return load. Emergency food competes with tools and finished goods. Snow, danger, tolls and closed crossings can make a profitable contract fail. At the final home stop the porter can sell a missing line directly to an owner attending a street booth. The road must be open and no longer than 32 steps, the owner has to be able to pay, and the goods need to fit the reachable bin. The sponsor and their household are excluded. Unclaimed goods settle at the municipal market. A test followed the same named pick through arrival, a private booth, resale and a save round trip. Outbound loading and processing-town purchases still use public stock. The [market report](MARKET_LIFE.md) details financing, custody and retail transfers.

A town at food stress 40 stops shipping food. At 60 it seeks relief through open roads. Nearby shortages increase urgency, existing deliveries reduce demand and a supplier must retain two days of food. A faction may fund up to one eighth of its treasury across that day's appeals. Food still has to be purchased and delivered. A persistent shortage can reduce workmanship, strain family budgets and increase pressure to move. Once a season a sufficiently secure relative may send a limited transfer. One household can participate only once at the boundary.

## Ownership and long worlds

Player and NPC title changes use the same stable parcel identity, including estate transfers. A field deed is separate from ownership of a shop or house. A player can resell an unplanted field to a solvent market agent. NPC-owned plots permit local communal labor. Unprepared geometry stays inactive. Named families retain biological links, marriage connections, stepfamilies and household histories. Succession in hereditary offices considers eligible descendants first. Commercial chapters do not create a second population, stock ledger or purse.

Plan version 18 applies to new worlds. The geography and save schema remain at 9 and 3 respectively. Old saves retain their recorded geography and town layouts. New optional fields include the original charter faction, channel records, weeds and vermin. Missing rows default safely. A dug channel stores position, surveyed bed level, intake directions and water, and disappears on backfill. Hourly work scales with dug cells and adjacent crops. Rendering uses recorded water levels. Long time skips apply detailed channel flow for the final 24 hours and use coarse growth for older intervals. Water has finite channel depth, head differences, evaporation and neighbor transfers. This is a shallow irrigation model. It does not erode terrain, dam a river or simulate arbitrary flood volumes.

The new street pattern uses the deterministic `charter-streets` domain. Merchant, family and field implementation notes list the other domains. Each named household retains 80 ledger records, chat retains 48 notes, charter searches are bounded by route hops and marker growth is limited by maker. Persistent state follows realized people, physical changes and named items.

## What moved into Blood

The Windows preview has three expanded calculation groups. The ordinary Python game remains the reference. Python validates commands, controls time, supplies stable ordering and identities and commits transfers. Successful native calculations are checked against the Python version during verification. They are not run twice during timed play.

| Blood entry | Additional work | Direct evidence |
| --- | --- | --- |
| [Husbandry](../../tools/blood_terrain/husbandry.blood) | Channel head and finite transfers, crop health, weed and vermin pressure | Branched irrigation over 192 hours, complete crop comparisons and tests for dry segments, gaps and uphill flow |
| [Markets](../../tools/blood_terrain/markets.blood) | Workmanship, emergency supply and merchant charter bids | 1,500 boundary rows and a complete marked-item forging case |
| [Kinship](../../tools/blood_terrain/kinship.blood) | Donor reserves and offers to family in hardship | 225 boundary rows and actual transfers including relationships and budget records |

The expanded worker was built locally from source. A missing worker or unsupported origin can leave creation in Python. Live acceleration supports unmodded version 9 worlds on plan 17 or 18. The development DLL is built separately from the source checkout.

### Where stalls occur

Profiled traces found a common work boundary with 60 NPC plans, 6,782 path cost queries and a forestry search inspecting 4,700 cells. At midnight three towns allocated labor. Hundreds of cold seasonal resource probes and repeated ingredient and storage checks coincided with the first movement after the boundary.

* Unprepared seasonal collision tests now reject impossible blockers before generating loose resources. The native spatial adapter retains a bounded 8,192-entry cache of seed-based rejection tests. Prepared placement, mutable terrain, doors, wet costs, depletion and occupancy remain live.
* Nearby actors are filtered inside existing buckets. A one-door building skips scoring competing doors. Queueing and actual access checks stay in place.
* Daily procurement and equipment distribution index live property stores for one pass. The household meal calculation uses consumed receipts and available foods. Recipes check exact requirements and catalysts before filtering substitutions. These changes keep the order of economic decisions intact.

### Matched replays

Single paired development runs on Windows with an RTX 4060 Ti. A replay uses ten warmup frames, fixed 60 Hz movement inputs, a copied database and a separate one-hour wait. Input time is independent of wall time. The frame budget is 16.67 ms. The last column counts frames above that budget. Timing includes the play loop. Verification is separate.

| Trial | Backend | Mean ms | p95 ms | p99 ms | Worst ms | Over budget |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Market simulation, 3,600 frames | Python | 1.959 | 2.176 | 24.393 | 704.22 | 39 |
| Market simulation, 3,600 frames | Blood preview | 1.127 | 1.836 | 10.609 | 216.49 | 22 |
| Seasonal simulation, 480 frames | Python | 4.874 | 3.765 | 14.422 | 520.73 | 5 |
| Seasonal simulation, 480 frames | Blood preview | 2.617 | 3.488 | 8.713 | 182.26 | 5 |
| 1920 × 1080 market, 480 frames | Python | 120.107 | 589.049 | 1582.178 | 6838.25 | 370 |
| 1920 × 1080 market, 480 frames | Blood preview | 29.529 | 61.937 | 214.943 | 366.54 | 445 |

**Sustained 60 FPS remains unverified and the measured run missed it.** The displayed run averaged 8.33 FPS in Python and 33.86 FPS in the preview. Enshrouded was running and reported GPU utilization was around 98%. The two runs experienced very different contention. Display flips alone averaged 94.17 ms and 7.14 ms respectively. The higher average in the preview coexisted with more frames above budget. These numbers cannot isolate the rendering benefit of the DLL. A separate, shorter 240-frame run under load averaged only 14.59 FPS in the preview. Longer displayed attempts exceeded a worker deadline. A clean GPU run is still needed.

The simulation-only runs show 42.5% less mean frame time in the market and 46.3% less across the season with Blood. The actual minute crossing the season fell from 445.7 ms to 182.3 ms. The first daytime work boundary still took 216.5 ms. These comparisons are between backends on the same rules, with concurrent development load. They cannot separate the effect of each optimization from the cost of extra residents and content. **Simulation stalls remain.** Neither a low average nor a low p95 removes them.

### Three alternating repeats

After the other test suites finished, three more pairs alternated the order of the Python and Blood runs. The GPU was still occupied, so these are simulation-only medians. The same on-screen workload remains to be tested with the GPU available.

| Measure | Python | Blood preview |
| --- | ---: | ---: |
| Average market frame | 1.413 ms | 0.809 ms |
| First daytime NPC minute | 545.6 ms | 195.3 ms |
| Market frames over budget per 3,600 | 37 | 10 |
| Average season-end frame | 3.344 ms | 2.295 ms |
| Minute crossing the season | 318.4 ms | 184.5 ms |
| Season-end frames over budget per 480 | 5 | 4 |

The reduction in average CPU frame time was 42.8% in the market and 31.4% during the change of season. Both comparisons passed the full checkpoint checks.

### Public and private counters

The initial Fast Gate found a village where the ID of a private booth sorted before the public market hall. Household deliveries, conversation and theft were targeting a point 13 tiles from the meeting place. The correction in `SettlementPhysicalizationSystem.destination_for_function` keeps the hall first for shared commerce. A booth remains addressable by its plan ID and can still serve an open market without a hall. A new village test checks both destinations alongside the existing witness, skill, quantity and theft checks. Silverhaven's market point was identical before and after this correction.

The settlement foundation audit also caught a room attached to an outdoor booth. Fresh booths now use only a lot, structure, standing cells and counter fixture. The seller targets the passable footprint directly and the store binds to the property without an interior or room. Repeated activation preserves the same bin. Existing plan caches with a previously recorded room can still resolve the same worksite. The crime regression identifies the actual public hall and verifies its frontage before checking the theft record.

A freshly generated capital after both corrections retained 76 structures, 15 merchant owners and the four fields. The 24-hour Python and verified Blood replays matched on every hour and database comparison. Observed activity included 65 input purchases, 48 output sales, 11 workshop charges and 56 household purchases. Nine output sales went directly to private merchants. Up to nine sellers had reachable storage at the hourly observations. The last freight snapshot had 26 bark on one outbound train, 25 flour and two clay pots returning on another. State validation and economic invariants reported no issues. The timing tables above use the preceding version 18 checkpoint. The 140 settlement and economy checks passed in three local groups, and all 25 layout audits passed again. Windows Python processes intermittently exited during combined tests. There is no confirmed cause yet.

### Correctness and reproducibility

* The final timed replays matched Python at 105 market, 71 season and 70 displayed-replay verification checkpoints including scheduled states and database rows. Rendered arms also matched visible actor counts, movement and state after the wait. A previous daytime pair straddled an edit to the job handlers and diverged. Its figures were discarded. A same-process three-way replay and the fresh paired benchmark both passed after the change.
* A separate capital replay matched initial state, each of 24 hours and four database tables. Four 30-day offline advances matched at all four seasonal endpoints. The latter verified 299 market, 543 industry, 604 husbandry and eight kinship batches without fallback or errors in those groups. The long replay did not naturally hit every specialist decision. Targeted tests cover those separately.
* The paired wilderness smoke on seed `worldseed` took 47.575 s in Python and 9.632 s in the preview through creation. State, movement, waiting, ordinary reload and continued play matched. This is one Windows Python 3.13 pair under load. Capital creation follows the ordinary startup path.
* Local development gates passed compilation, a focused 188-test run, 26 GPU and pointer checks including a real OpenGL window, 61 plan and compatibility checks, 25 deterministic layout audits, representative save verification and a one-seed 120-day full-policy smoke soak. Related agent suites overlap. The HUD hover test now checks both covered and exposed objects. The ordinary HUD correctly occludes objects under its hit regions.
* An earlier Windows Python 3.14 generation attempt exited natively while sampling climate. Other development runs intermittently reported unexpected iterator errors. Replays and reruns succeeded, including on Python 3.13. Their cause remains unresolved. This is development verification. It does not certify a release build, every seed or a century of play.

From the repository root, use a clean log directory and the matching DLL. Omit the display option to exercise the actual 1080p window. Each invocation requires a fresh output filename.

```powershell
$env:PYTHONHASHSEED = '42'
New-Item -ItemType Directory -Path logs/wards
python -u tools/run_ci_check.py --name fixture --timeout 150 -- python -c "from pathlib import Path; from tools.bench_market import _prepare; _prepare(Path('logs/wards/market.db').resolve())"
$base = 'logs/wards/market.db'
python -u tools/run_ci_check.py --name market --timeout 390 -- python tools/bench_blood_frames.py --base $base --seconds 60 --hz 60 --rounds 1 --display simulation --verify --output logs/wards/day.json
python -u tools/run_ci_check.py --name season --timeout 390 -- python tools/bench_blood_frames.py --base $base --season-end --hz 60 --rounds 1 --display simulation --verify --output logs/wards/season.json
python -u tools/run_ci_check.py --name display --timeout 390 -- python tools/bench_blood_frames.py --base $base --seconds 8 --hz 60 --rounds 1 --verify --output logs/wards/display.json
python -u tools/run_ci_check.py --name hourly --timeout 210 -- python tools/check_blood_day.py --base $base --output logs/wards/hourly.json
python -u tools/run_ci_check.py --name year --timeout 185 -- python tools/check_blood_civilization.py --base $base --seasons 4 --output logs/wards/year.json
```

## Next experiments

1. **Smooth the first shift and midnight.** Prepare immutable workstation, recipe and route candidates over the preceding frames. Recheck stamped world, stock and occupancy revisions on the original tick before committing in the existing order. Measure the slowest simulated minute and the number of missed frames as well as p95. A longer idle-GPU run should include daytime crowds, an actual season change and a crossing.
2. **Let a private trader commission a specific load.** Reserve a real bin lot, hire a porter and issue a receipt for the sponsor. Release payment only for quantities loaded or returned. Cancel the reservation if a bridge closes or the owner dies. Use a separate test for the player buying the stock first.
3. **Give craftspeople reasons to migrate.** Track filled orders and price premiums by maker and destination. A village master could attract a city apprentice or decline an offer because a family plot and lower rent make staying more valuable. Pay for training from the same household budget.
4. **Test successive bad harvests.** Compare two equally fertile valleys with different road access. Record pantry days, unpaid orders, wagon utilization, public relief, private support and departures across several seasons. A relief route should change outcomes through food, funds and travel time.
5. **Compare meals without creating thousands of unique objects.** Keep a small number of freshness and cooking-grade batches per recipe in physical stores. Move a batch's existing count and age during trade. Test spoilage and affordability against a poor household before raising consumption bonuses.
