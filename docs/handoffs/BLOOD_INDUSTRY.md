# Blood manufacturing and household careers

## What runs

`tools/blood_terrain/industry.blood` exports `ws_industry_v1`. The adapter in
`tools/blood_terrain/industry.py` scopes the export to one economy. The three
decisions are material requirements, grouped earnings and skill progression,
and apprenticeship choice. Verification compares complete integer results
with `worldseed/systems/industry.py` and `careers.py` before applying them.
An unavailable worker or unsupported packet falls back to Python.

The catalog now has 334 settlement processes. Seven additional jobs use
existing items, crafting definitions, workstations and actor animations.

* A smith turns ore and coal into blooms, carburizes steel billets, then
  forges helmets from billets and hide. Smelting and steelmaking have
  separate knowledge requirements. Existing steel tools also use billets.
* Carpenters use a workbench to crush bones into fertilizer or carve
  needles. They can also make rawhide bucklers, storage boxes and fishing
  rods when the corresponding cordage, line, hide, timber and tools exist.

The planner compiles fixed inputs into a consumer-first graph. One stable
producer forecasts each good. Finished orders compete by stock gap, available
ingredients and food stress. Up to eight orders per occupation qualify,
limited by staffing once the town has a labor pool. The planning horizon
ranges from one to eight hands with population. Each component pools orders,
deducts local inventory once, and rounds up to full batches. The regional
market reads gross requirements through `input_requirements(economy, town)`.

Pressure changes the ranking of eligible jobs. Aggregate suppliers execute
before customers. Real stock, assignment, access, station, tool, fee, input
and named-worker exclusions still apply. A missing ingredient can defer a
job until a later day. Tagged substitutions, cyclic recovery and private
orders retain the existing inventory-aware execution path. The forecast
has no goods of its own and cannot guarantee a finished order.

## Careers and cash

At age 16 an unassigned child can take an available trade, weighting local
need, spare labor, food pressure, own skills and family teachers. Active
plans filter jobs by surviving workplace type. A worker without a suitable
vacancy can try again later. Existing physical binding still owns the
workplace and all reservations.

The daily review takes opening skill ranks and completed hours. A household
specializes when a trade holds a strict majority of its adult rank points
(one per practitioner plus rank) and has at least six points. A more
experienced practitioner can accelerate a junior member's training.
Specialized workshops may pool real purses for inputs, risking at most half
the household surplus above two staple meals per member in shared funding.
The worker can still spend their own money. Missing staples block new pooled
workshop financing. Existing meal and medicine purchasing rules remain.

| Career | Rank | Extra copper for eight hours | Workshop handling time saved |
| --- | --- | --- | --- |
| Apprentice | 0–2 | 0 | 0% |
| Journeyman | 3–5 | 1 | 5% |
| Expert | 6–8 | 2 | 10% |
| Master | 9–10 | 4 | 15% |

Payment remains capped by the town purse. A master can bid on one additional
period at an open or expanding shop. They still need a fresh lease, a
profitable order, materials and a fixture fee. Reduced and closed shops
keep their existing limits. In the oven fixture a rank-one cook sold two
batches, used two wood and paid one fee. A rank-nine cook sold three, used
three wood and paid two fees. Combined cash stayed at 10,200 copper in both
runs. Full eight-hour smith shifts earned 10, 11, 12 and 14 copper at the
four career grades when the town could afford them.

Ranks, XP, occupation, household income, actor purses and workshop days use
existing save fields. No migration, world-generation version or RNG namespace
was introduced. The forecast is rebuilt from content and current state.
Only existing households and realized towns participate. The NPC profile,
introduced resident's budget and visited town's accounts expose career, family
trade and leading shortages without generating terrain or moving assets.

## Checks and timing

The isolated Blood build passed three kernel tests. The targeted Python run
passed 220 checks including `tests.test_blood_industry`. Native differential
coverage includes a live apprenticeship and payroll, complete state equality,
ten catalog stock scenarios and 1,000 grouped shift records. Additional
checks cover replay after reload, cycles, scarce funds, custody of goods and
the completed oven transactions. The crafting catalog parity check passed.

The following development microbenchmarks used 200 calls per case per backend
on Windows. Timings include worker transport and reply validation. The
forecast includes Python preparation and projection. The shift test starts
with packed records and excludes applying results to the save.

| Work | Python median / p95 | Blood median / p95 |
| --- | --- | --- |
| One 320-resident town forecast | 0.323 / 0.383 ms | 0.301 / 0.389 ms |
| 1,000 adult shift reviews | 0.678 / 0.748 ms | 0.502 / 0.569 ms |

These 400 worker calls had zero errors and zero fallbacks. The forecast
tail remained close to Python. To reproduce the inputs, use the full-catalog
fixture in `tests.test_blood_industry`, set stock for registry item index
`i` to `(17*i) % 13`, then build the labor pool. The shift rows follow
`test_all_content_and_rank_boundaries`. These measurements describe daily
decisions only. Gameplay frame timing requires the integrated renderer run.
The next tuning step is to compare forecast orders with realized shipments
and workshop utilization over long campaigns.
