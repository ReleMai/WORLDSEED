# Larger fields, freight and property

[Research index](../research/BLOOD_RESEARCH.md) · [Verification data](../evidence/blood/freight.json) · [Pending gameplay benchmarks](../research/FRAME_VALIDATION.md) · [Crash investigation](../research/PYTHON_CRASHES.md)

## Where the sixteen crops came from

The starting seed rules explain the sixteen planted crops. The engine supports hundreds of plots. Plan 18 assigned only 25–68 starting seeds across crop species. Each parcel could plant at most eight beds and at most a third of the seed then on hand. Four fields could therefore open well below their physical capacity. The archived Silverhaven checkpoint confirms the town had money and seed left. It held 26,729 copper, nine seed units each of beans, cabbage and pumpkin in public stock, and eight wheat seeds in physical containers. It had planted four beds of each crop. The new opening has 81 plots each of beans, cabbage and pumpkin and 80 of wheat.

| Fresh plan | Silverhaven | Mistfield |
| --- | ---: | ---: |
| 18 | 16 | 16 |
| 19 | 323 | 230 |

Start a new **Capital — city gates** world using `worldseed-market-0` for Silverhaven. Its 509 residents, 87 named locals, 76 planned structures and four fields supported 323 initial plantings. The field count measures the settlement total. Each successful planting withdrew one matching seed. Existing saves keep the recorded plan and initial planting rules. No existing fields are automatically reseeded.

[Farm scale and livestock](FIELD_SCALE.md) explains the environmental survey, seed reserve, replanting, soil water, harvest trips, eggs and milk. Mistfield had 58 ripe crops after 72 hours of offline growth. A nine-hour working-day replay observed eight harvests, two deposits totaling 17 beans and eight seeds, and one sale. A farmer's purse rose from 15 to 30 copper. That result is evidence of a working chain. It also shows how quickly acreage can exceed the labor available to harvest it.

## Try the connected systems

* Speak to a nearby caravan leader and choose **Can you find goods on your next run?** Choose a discovered destination, goods and a maximum quantity. Use **Freight** at that market to check, cancel or collect. Pay on collection. An unfilled order and an unclaimed delivery each have a 14-day window. An open road, inventory, wagon space and a funded guild chapter are all necessary.
* Farmers check carried, private and public seed stocks. A working farmer with empty beds and no local supply can request a shipment. Other workers can request missing inputs for assigned work. A controlled shortage sent 24 wheat seeds on a 28-unit train. The supplier went from 66 to 42 and the buyer from zero to 24 on arrival. This test deliberately selected the shortage and dispatch timing.
* [Guilds and private cargo](CARAVAN_ORDERS.md) describes separate trade, craft and commons balances. A merchant can seal surplus at an attended street stall and receive proceeds after sale. A packet occupies wagon capacity and leaves the display. Enclosed-shop outbound consignments and individual porter journeys remain outside this pass.
* [Property and meals](PROPERTY_AND_MEALS.md) describes buying and reselling homes and workshops, 30-day residential leases and collecting rent. An occupied sale preserves the household's possessions. Cooked portions retain their grades through supported transfers. Grades influence price and satiety. Anonymous commodity production stays ordinary. Active market booths stay with their trading operators.

## Performance and ownership

Python owns transactions, route permissions, simulation ordering and saves. The [optional Blood preview](BLOOD_INVENTORY.md) adds funded sourcing, commercial rent, subsoil water and public recipe checks. Public checks reserve catalysts and exact quantities before counting single-tag replacements. Multi-tag overlap goes through the existing allocation solver. No new export, compiler dependency for ordinary play or save conversion is required.

At first home binding in large new settlements, eligible residents take short individual waits spread over at most nine minutes. On-duty guards and emergencies retain priority. The deadline is a saved task generated from `first-home-departure`. It uses the game clock. A reload cannot renew the wait. Established work, loaded property assignments and offline boundaries keep their existing authorities. Subsequent route checks reject impossible blockers before sampling full climate and rare plant candidates. The labor pass reuses read-only ingredients and chest weights only within a reservation. Field weather groups cells with the same rounded climate and front coordinates.

| Single instrumented Windows profile | Earlier plan 18 | Plan 19 |
| --- | ---: | ---: |
| Goal plans on first tick | 72 | 14 |
| Outdoor searches on first tick | 49 | 12 |
| Interior preparations on first tick | 56 | 8 |
| First minute, profiler included | 340.7 ms | 167.3 ms |
| Season boundary, profiler included | 338.9 ms | 297.9 ms |

These are diagnostic samples on a busy desktop with different crop loads. They do not estimate a frame rate or isolate the effect of any single change. The new seasonal profile still spent about 122 ms in daily economy including 95 ms reserving labor across three settlements. Another 66 ms went to nearby NPC execution. Both are visible stall risks. At 230 crops the weather pass improved from 13.52 to 1.22 ms p95. The Blood growth step including transfers still averaged 0.60 ms against 0.40 ms in direct Python. Profile the shared reservation and material selection pass next, before moving smaller calls across the worker boundary.

## Item catalog and protocol follow-up

![Milk jug and egg, original two-cell sheet](../archive/worldseed/assets/source_items/dev64/pixellab_dairy.png)

The initial automatic gate identified stale derived catalogs and a missing-service error in a reduced workplace adapter. The item-only atlas build now indexes the two new sprites in the same order as the database. The existing PixelLab source sheet supplies the provenance for both, with no new generation. The crafting economy builder places the two dairy processes with the authored recipes. All 336 process definitions compare equal by ID before and after that ordering change. A workplace with no cargo service can still share work affordances and skips the optional chest-weight cache.

The complete icon reproduction check verified 706 distinct source pixel hashes from 28 sheets. Local checks passed 52 catalog and diagnostic tests, 268 Blood protocol and native tests, and 148 affected crafting, farming, trading, property and labor tests. They overlap. After adding items, run both builders, then verify the source ledger and process order before publishing.

```powershell
python -u tools/run_ci_check.py --name item-atlas --timeout 70 -- python tools/build_sprite_atlases.py --items-only
python -u tools/run_ci_check.py --name icon-ledger --timeout 115 -- python tools/import_generated_item_icons.py --verify --require-complete
python -u tools/run_ci_check.py --name recipe-order --timeout 45 -- python tools/build_crafting_economy.py --check
```

## Checks and handoff

* Blood 0.0.27 release build for x86-64 passed all 91 native tests. Two disposable plan 19 game traces compared 105 market and 76 season checkpoints. The season test crossed midnight with 373 plots including 50 planted by the test setup. The scene and clock advance are distinct from a natural harvest study.
* Python and Blood matched at the initial state and each of 24 hourly boundaries, including four SQLite tables. A separate 120-day full-policy replay matched after each season, with the same five checkpoints in two independent runs. The recorded traces reported zero worker errors or fallback counts. This evidence covers the exercised cases.
* The 25-case layout audit, one-seed 120-day smoke soak, compilation, plan 18 and 19 save checks and 234 focused tests passed. Additional suites overlap. Read the [Windows investigation](../research/PYTHON_CRASHES.md) before treating this as release validation. Native access violations remain unresolved. The full release and long-horizon performance suites have not run.
* Schema 3 retains defaults for old saves. Optional data includes deep soil water, separate chapter funds, freight orders, grade counts, rental deadlines and outstanding balances. See the three subsystem reports for quantity checks, lifecycle and compaction. New settlements use plan 19. Worldgen 9, hydrology 2 and route generation 4 are unchanged.
* Use the [display test plan](../research/FRAME_VALIDATION.md) after GPU contention clears. No plan 19 display rate has been measured. Sustained 60 FPS remains unverified.
