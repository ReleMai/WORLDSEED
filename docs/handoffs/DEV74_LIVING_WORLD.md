# Dev74 · Living world field report

**Development build from main `190c15f`.** Run `python run_worldseed_gpu.py` from the source checkout. Use a copy of a campaign for comparison. This work keeps save schema 3 and all recorded geography versions. The [roadmap](../ROADMAP.md) lists the remaining development and release checks.

## Try it in a village

1. Introduce yourself to a resident. Look under **Belongings** for their equipment, carried cargo, household cash, midnight food plan, shortage and seven-day workshop result. Compare a cook and a buyer in a different household. The family shares its members' purses. A market delivery remains cargo until a carrier puts it away.
2. Ask about **Food prices and paid work**. Check the market's cheapest available food and handling backlog. Watch a resident collect an order. Open a workshop operator's profile again after a sale. Finishing production changes inventory. Revenue only appears when a buyer actually pays.
3. Open the pack, merchant or storage browser. Use **/** for words from the name, material, category, slot, use or tags. Clear the query to restore the list. **O** cycles catalog, name, stack weight, volume and count. Storage applies the same ranking and query to both panes and to the first 12 transferable stacks. Shift-click moves a whole stack. Half, All, + and − change amounts. Private access, stealing, capacity and payment still go through the original commands.
4. Inspect a compatible item to compare it with readied or worn gear. Watch the pack load and try a trip with stone. The comfortable weight is 12 kg plus 2 kg per effective strength. Pack volume is 36 L. Worn items add weight and a readied stack counts once. Each started half-load over the tighter limit costs one extra stamina per tile, up to four. The player can always walk back to storage. Condition and quality come from tracked artifacts and components. Prepared meals keep their expiry. Untracked stacks have no invented age or per-unit durability.
5. Open **Equipment / Health** to check a wounded side, inspect treatment requirements and see how exertion and food affect recovery. **Enter → Talk** opens questions, linked subjects and topic search. Try a guard and a merchant, then check **Tab → Map, places & wildlife → Journal** and the map. A purchased destination chart costs five copper and never explores the surrounding tiles.

## Simulation changes

| System | Ownership and constraints |
| --- | --- |
| [Households](DEV74_HOUSEHOLDS.md) | A rolling seven-day budget distinguishes cash shortfall from local availability and tracks paid work and change in savings. Members select actual food, protect necessities and can sell surplus during hardship. |
| Market work | Each paid goods exchange adds at most its real quantities to a shared backlog capped at 24. Theft, accounting entries and wages create no work. A strained, unassigned or idle worker can travel to the market. An hour adjacent to it clears two units, subject to availability and a four-hour limit on the worker's day. The usual payroll settles completed hours once. An unpaid approach can be interrupted. |
| [Workshops and merchants](DEV74_WORKSHOPS.md) | Paid inputs, fees, labor, replacement costs, completed batches and actual receipts determine shorter shifts, extra shifts, closure or reopening. Merchant dispatch budgets for other incoming cargo. Return shipments carry real unsold stock over the same road. |
| [Navigation](DEV74_NAVIGATION.md) | Weighted local search, yielding, route rechecks and bounded retries support active movement. Distant trade uses the existing strategic network. |
| [Health](DEV74_TRAUMA.md) and [nutrition](DEV74_NUTRITION.md) | Twelve body regions, wound progression, shock and impairment interact with movement, work, combat and treatment. The player has timed digestion and finite energy and nutrient reserves. NPC meals, health and occupational risks use carried goods and household diet quality at the appropriate simulation tier. |
| [Growth](DEV74_GROWTH.md) | Monthly projects consume supplies, money, land and labor. Up to four additions attach to an active v12 plan. Founders take their provisions from the parent. On activation, private purses split at most half the destination treasury, and both initial food and salvage grants are suppressed. |
| [Geographic knowledge](DEV74_KNOWLEDGE.md) | Speakers can share dated testimony based on occupation, routes, trust and knowledge. Rumors, directions, exact chart positions and visits have separate precision. Old leads can go stale. |

The [FAO affordability method](https://www.fao.org/in-action/coahd/methods/en) motivated pricing a finite basket against available cash. The game uses local meal targets and replacement quotes. The [World Bank Gini definition](https://databank.worldbank.org/metadataglossary/gender-statistics/series/SI.POV.GINI) informs the distribution measure in the audit. With just two represented families per town, it describes their purse balances only. [OpenTTD town growth](https://wiki.openttd.org/en/Manual/Towns) inspired the existing-road frontage check. The other design comparisons, including six games for navigation and the Landfall 1620 source review, are in the linked subsystem notes.

## Presentation and inventory design

[Factorio's search work](https://www.factorio.com/blog/post/fff-400) and [Xbox accessibility guidance on navigation](https://learn.microsoft.com/en-us/gaming/accessibility/xbox-accessibility-guidelines/112) informed the common search and preserved parent focus. `ui/stock_browser.py` produces read-only rankings. `systems/pack_load.py` computes the load used by both the pack and movement. The existing item details scroll independently of quantity and action controls.

The native GPU client uses 27 original mono WAV effects generated with Sound and trimmed and leveled for this project. No music or runtime service is needed. Set `WORLDSEED_VOLUME` from 0 to 1 before launch, default 0.55. Zero mutes the effects. The existing [pygame-ce mixer](https://pyga.me/docs/ref/mixer.html) handles playback. The [Godot audio guide](https://docs.godotengine.org/en/4.6/tutorials/audio/audio_streams.html) informed the choice to vary short sounds and manage repeated starts.

- `presentation/local_sound.py` alternates surface footsteps, attenuates nearby work and birds, and manages wind, rain and audible running water. Container, pack, interior, food, combat, gathering and crafting cues read visible activity or presentation transitions. The mix stops environmental loops on focus loss. Missing audio hardware is optional.
- `presentation/local_motion.py` keeps short-lived positions for admitted sprites, adds an idle lift, movement and work motion, hit feedback and flickering fires with up to 12 smoke sprites inside the existing frame budget. It reuses sight clips and leaves remembered sprites alone. Existing water, plant sway and weather rendering continue to use the prepared scene. Game state owns all weather, injuries and work. The mixer and animation clock write no simulation data.

## Village trials

The [machine-readable measurements](../evidence/dev74/villages.json) cover the third full pass. Each new village started at 08:00 with four named workers in two households. Other residents remained aggregate. A stationary observer stayed at the settlement center. The harness performed six free-movement updates and one minute of simulation per game minute. It sampled walks every ten minutes, checked cash and inventories hourly and recorded daily outcomes at 08:00. It also checked the continuity of all household snapshots on reload. No food, pay, stocks or workers were injected into these villages.

| Settlement and starting industries | Population | Meals served | Resident-days with no meal recorded | Days with a shortage | Paid market hours completed¹ | Batches at workshops | NPC sales | Wages / household purchases (copper) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Greenmarch · farms, logging | 26 → 27 | 201 | 5 | 3 | 35 | 49 | 72 | 512 / 3,061 |
| Mistbrook · farms, livestock | 37 → 38 | 207 | 3 | 1 | 0 | 12 | 21 | 920 / 1,378 |
| Froststead · farms, logging | 28 → 29 | 202 | 4 | 8 | 44 | 26 | 39 | 775 / 2,110 |

¹ Completed hours qualify for normal payroll. Payment depends on the treasury. Sales count transactions, including non-workshop goods. Purchases include supplies beyond food. A shortage is a daily household flag in either home. A missing meal is a different observation. Day one includes only 16 hours before the first midnight.

**Findings.** All six household cash changes reconciled to cumulative income less spending at each daily sample. All twelve residents survived. The audit found no negative sampled inventories or balances. It logged 369 household orders and 361 deliveries. The difference alone cannot establish a loss. Orders may still be in transit. Workshop counts include only completed profession processes, excluding transport, logging and other activities. Greenmarch finished 17 cooking batches, 8 woodworking batches and 24 soap batches. A separate [controlled three-market trial](DEV74_WORKSHOPS.md) reconciled 210 loaves and 3,002 copper including nine in tolls. The three local saves had no inter-town traffic.

Wages alone fell short of all household purchases in every town. Receipts from trading mattered. One Froststead family went from 74 to 4 copper while the other went from 88 to 240. The cheapest available staple there ranged from 4 to 11 copper. In Mistbrook one family ended at zero. A cash gap, an empty pantry and a delayed carrier can each produce different outcomes. These samples give no basis for a blanket price cut.

The first pass exposed paired residents stepping aside together. The second recorded six shortage days across 99 village-days. The third, after access and civic changes, recorded twelve. Changing the paths also changes later orders and prices. Treat the differences as diagnostic evidence. Median elapsed seconds per simulated day for the first and last seven days were 12.38 → 8.74, 11.79 → 8.99 and 10.60 → 8.90 respectively, with concurrent checks on the same host. No end-of-run slowdown was visible in these samples. These are headless simulation timings.

### Follow-up after the third pass

Greenmarch's cook reached thirst 100 on day 33. Extending that save another three days exposed a blocked riverbank. A resident waiting for food occupied its only dry approach. The existing well rule now applies to banks. A waiting resident can take a legal courtesy step. Paid cargo stays with its carrier. In a direct replay from day 33 the number of ten-minute samples with retry flags fell from 71 to zero, and the longest stationary movement fell from 260 minutes to 40. Two residents still reached hunger 100 on day 34. See [replay details](DEV74_NAVIGATION.md).

We also excluded theft from paid handling demand, allowed an interrupted walk to casual work and guarded against double credit. The [final six-day replays](../evidence/dev74/access-replays.json) resume the same day-30 balances. They overlap the third pass. Each checkpoint and end save passed verification.

| Settlement | Days 31–36 meals | Resident-days without a meal | Longest stationary walk, minutes | Ten-minute samples with retries | Days reporting a shortage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Greenmarch | 36 | 1 | 40 | 0 | 1 |
| Mistbrook | 35 | 0 | 60 | 0 | 0 |
| Froststead | 36 | 0 | 30 | 2 | 2 |

The [48-month full-policy study](DEV74_GROWTH.md) used separate saves from the three openings. Greenmarch exhausted its wood, Mistbrook built two homes and Froststead built four. A forced cache miss on a grown Mistbrook preserved all 91 containers and contents. A [30-day controlled food comparison](DEV74_NUTRITION.md) measured lower strength and slower healing on a grain-only diet. The menus also differed in calories.

## Reproduction and handoff

Start outdoor village saves with seeds `forest-village`, `mill-road`, `rainford` and initial chunk radius two. The original opening copies were made during development. For each seed, pass a copy through five six-day segments followed by three days. Use a new output directory each time. Pass the previous output's `village.db` as the next input. Checkpoints end on days 6, 12, 18, 24, 30 and 33. The harness holds offline catch-up at zero between consecutive segments and verifies each saved database. Per-segment reports retain hourly records.

```text
python -u tools/run_ci_check.py --name village-6 --timeout 180 -- python -u tools/audit_village_life.py opening.db --days 6 --output logs/study/forest-village/6
python tools/verify_save.py logs/study/forest-village/33/village.db
python tools/summarize_village_trials.py logs/study --days 33 --output logs/results.json
```

The summarizer rejects mismatched checkpoints, missing days and unreconciled purse movements. It assumes the same named cohort throughout. For population turnover, analyze entry, departure and inheritance transfers before applying it to new cohorts.

**Compatibility.** New fields default empty or neutral. Household budgets and workshop days keep seven observations, market work caps at 24, development at four lots, conversation notes at 48, and caravans default to outbound. Body state accepts legacy torso health. Player metabolism uses fixed integer pools. Place memory retains source and age. See subsystem notes for verifier rules and deterministic namespaces. No new item definitions, dependencies, global controls, procedural geography or save schema.

### Fast Gate follow-up

The first publication at `dcd4ec9` exposed three integration failures. Faction summaries now filter towns directly through recorded visits, including in read-only reports with no simulation methods. A resident aims for the actual walkable destination. Only an obstructed, nonexclusive destination permits an adjacent stop. A reserved exact spot still requires legal access. Indoor residents continue wound care without consulting outdoor fire cells. The version strings now identify Dev74 in both the engine and the Python package.

After those corrections, the full settlement and economy job passed locally (134 tests), as did the full interior group (57 tests), all 82 Dev74 tests and compilation. The original locked-door, territory and indoor scheduling assertions are unchanged. The earlier field tables and replays predate this doorway correction. Exact daily counts can change when movement changes.

### Final doorway trial and village startup

The [repeat on the corrected movement code](../evidence/dev74/doorway-trial.json) ran all three openings another 33 days each. Greenmarch served 204 meals, Mistbrook 204 and Froststead 203. All twelve named workers survived. There were 8 resident-days without a recorded meal across 396 resident-days and 10 village-days with at least one household shortage. Froststead accounted for 8 of those shortage days. Its two families finished with 9 and 234 copper. Across the cohort all six family balances reconciled at every daily sample and all checkpoint saves verified. The longest sampled stationary movement was 70 minutes. The trial completed 94 timed workshop batches and 55 market shifts.

The local Windows executable test then exposed an edge case in the separate synthetic village scene. A route probe tried to load a neighboring terrain chunk to determine whether a nonblocking shoreline reed existed. Collision now asks the normal resource authority to skip only that optional check when the reed definition cannot block. Trees, boulders, custom solid reeds, depletion and harvesting keep their usual semantics. A first attempt to bypass the resource authority failed three obstacle tests and was discarded. With the revised change, 119 resource, movement, GPU and context tests passed. The source village scene completed 300 summer rain frames and 400 winter snow frames. This fix came after the 33-day doorway trial.

**Validation tier.** Compilation and the final 157-test group passed, including 80 Dev74 regressions. Separate groups passed 97 inventory, navigation, livelihood and presentation checks and seven native GPU main-window tests, including observational rendering. Counts overlap. Other targeted checks are in the linked reports. A full-policy one-seed, 120-day smoke passed. The household, growth and medical studies include SQLite integrity checks. Windows tests used restricted process affinity after instability with unrestricted runs. An initial broad UI run exceeded 180 seconds. Targeted navigation and window groups were used. A native redraw was also corrected to preserve prepared commands between actual animation ticks. Two historical V041 assertions also fail on the unchanged baseline, covering forged sword quality and an assumption that no natural stump containers exist. Neither assertion was weakened.

**Remaining scope.** Workshop growth adds operating shifts in existing premises. Independent staff recruitment, private equipment investment and family relocation tied to job offers remain open. Villages can add residences or a bakery on existing roads. Bakery and daughter settlement tests used controlled conditions. Only housing appeared in the long natural trials. NPC nutrition remains coarser than player digestion. No dropped chart items or deliberate deception model were added. The speaker mix, Windows packaging, full release regression and a multi-market campaign with concurrent local households remain unverified.
