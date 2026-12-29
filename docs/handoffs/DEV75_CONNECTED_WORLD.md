# WORLDSEED Dev75 · Three roads, three markets

## Play

Use **PLAY_WORLDSEED_GPU.bat** in the Windows build or **python run_worldseed_gpu.py** from source. Choose a village start to find customers quickly. Keep a backup of older campaigns. Optional new records use schema 3 defaults and existing geography contracts.

- **Enter → Interact with this location → Town board & quests** leads to the nearest visited active board. Approach within two steps to take or hand in an order. An introduced villager can offer **Personal quests** in conversation. The Journal tracks deadlines. A sponsor reserves actual funds. Successful delivery transfers goods and can teach a technique, build trust or earn faction standing. [Guide and rules](DEV75_QUESTS.md) · [Blackhold market](../evidence/dev75/board-street-signed.png) · [Order](../evidence/dev75/board-street-active-5.png) · [Journal](../evidence/dev75/board-street-journal.png)
- **Enter → Craft, build & farm → Carry or process a carcass** lets you take a fresh kill home. Skin or pluck it, separate organs, joint at a bench, debone and preserve. Four huntable species, two nocturnal threats, two trainable skills, twelve items, twenty recipes, four additional timed processes and twelve new work orders for existing occupations share ordinary inventories. [Field guide](DEV75_FIELDCRAFT.md) · [Art register](../archive/docs/handoffs/DEV75_ART.md)
- **Trade** shows demand for helpers and arriving households. Inspect introduced workers in sight for pay, meals and physical condition. [Workshops, hiring and relocation](DEV75_EMPLOYMENT.md) · [Metabolism, meals and pricing](DEV75_NPC_METABOLISM.md) · [Inter-village orders](DEV75_EXCHANGE.md) · [Road calculation](DEV75_ROUTE_TIMING.md)

## Three consecutive 33-day experiments

Each run starts from a copy of the same generated seed `trade-test` at minute 480. The study prepares three sites and checks six directed links on the real road network before starting. It neither tops up purses nor injects shipments or spare housing. The observer switches instantly every three days. Stoneford and Ironhold receive twelve days each and Blackhold nine. Each day runs in 96 steps of 15 minutes with local fixed ticks. Other settlements continue at their normal reduced detail. Each checkpoint saves and verifies the world. The clock reaches 48,000 in all three runs.

These are automated simulation playtests. They exercise local life and regional exchange without a human walking the roads. The observer does not run errands. Local physiology counts only physically active resident-hours. Market and pay records cover the network. The independent gameplay checks below exercise player interaction.

| Measure | [First run](../evidence/dev75/connected_baseline.json) | [Revised diets and orders](../evidence/dev75/connected_interim.json) | [With food substitutes](../evidence/dev75/connected_final.json) |
| --- | ---: | ---: | ---: |
| Named survivors | 23/23 | 23/23 | 23/23 |
| Active resident-hours | 5,686 | 5,688 | 5,674 |
| Meals from packs and markets | 434 | 480 | 490 |
| kcal eaten / expended | 261,397 / 443,220 | 292,495 / 442,158 | 316,285 / 442,170 |
| Energy covered | 59.0% | 66.2% | **71.5%** |
| Hours with deficient reserves | 49.6% | 36.2% | 30.7% |
| Hours at hunger ≥80 | 638 | 1,544 | 1,182 |
| Hours at thirst ≥95 | 221 | 438 | 400 |
| Hires / contracts ended | 12 / 10 | 8 / 7 | 10 / 9 |
| Ordinary wages + market pay | 6,897c | 6,974c | 6,308c |
| Departures / sales / losses | 8 / 4 / 3 | 14 / 9 / 4 | 17 / 11 / 5 |
| Delivered units / gross trade | 44 / 326c | 41 / 464c | 74 / 531c |

The original fixed hunger increment underrepresented energy burn. Switching to burn-linked appetite and population-sensitive prices, alongside small funded cargo orders, improved intake but intensified late shortages. The third run lets other foods soften scarcity premiums at half their equivalent calorie value. The town still needs a real surplus of the quoted commodity to price it below base. The more responsive hunger rule changes how to interpret the first column. The second and third use the same rule.

### Final households and markets

| Town | Residents start → end | Named survivors | Energy covered during visit | Named copper start → end | Treasury start → end | Final stock kcal | Final basket |
| --- | --- | ---: | ---: | --- | --- | ---: | ---: |
| Stoneford | 46 → 47 | 4 | 81.1% | 166 → 15 | 1,436 → 1,536 | 9,360 | 48c |
| Ironhold | 98 → 98 | 9 | 76.1% | 371 → 9 | 1,426 → 1,735 | 11,964 | 90c |
| Blackhold | 108 → 109 | 10 | 61.6% | 403 → 115 | 1,091 → 1,386 | 34,327 | 7c |

**The poorest households still struggled.** The final 18 days covered 66.1% of energy, versus 78.5% in the first 15. Twelve named residents finished at high hunger. The lowest HP was 76. Ironhold's nine residents ended with nine copper together while a 1,800 kcal basket cost 90c. A half shift has a 48c ceiling. That gap matters even in a market with food. Closing stock is a snapshot and includes refills during distant days. A basket quotes available servings up to 1,800 kcal. Prices do not guarantee that a given household can afford, carry or reach those servings.

**Work followed demand.** Nine market hires and one workshop hire occurred. Orin Mere accepted a Stoneford workshop offer for 3c per hour on minute 11,520. The offer ended a day later as funds or orders ran short. No workshop pay or household relocation occurred naturally. Households earned 4,903c in 187 ordinary payments and 1,405c over 158 paid market entries. Workshops made 21 input purchases worth 381c, recorded 81 output sales worth 2,964c and paid 10c in station fees. The figures describe transactions, not net profit. One caravan remained on the road.

**Accounting checks.** Hourly checks found no negative checked inventory, stock, purse or treasury. Meal receipts reconcile with intake. [Balances and employment events](../evidence/dev75/final_accounts.json) show 7,704c initially and 7,610c at the end across named residents, towns, factions and migrating groups. Civic budgets document 44c in maintenance. A single route records maintenance at minute 43,200, consistent with 50c for a damaged crossing. The specific repair debit was not independently logged. These checks cannot prove conservation of every good or transaction.

## Controlled checks and limits

- A profitable oven operator funded a helper after two batches in the work fixture. A separate generated road test supplied housing, hardship and a vacancy. An adult and a child moved from Oakreach to Ironford over 540 game minutes. Their toll was 3c. Four hours of market handling paid 8c. All three saves verified. One part-time helper per site, one direct road and shared family lodging are current limits.
- A controlled gathering order paid 28c, taught smelting and granted two faction points. In a generated Blackhold copy with campfire materials and ribs supplied, a prototype yielded no work credit. Two normal batches paid 62c and two faction points under the earlier price model. Live GPU captures used scripted keys on an isolated copy. Distant trees can clip where sight ends. [Dawn captures](DEV75_FIELDCRAFT.md) use a synthetic camp.
- The final network run took 249 seconds on this machine. Day 29 took 43.32 seconds. Road memoization reduced a separate day-17 outlier, and cold loading and certain weather days can still be costly. The initial run required a restart at a verified checkpoint after a Windows process failure. Both later runs completed without a restart. See the metabolism notes for CPU affinity and the earlier failures.
- Validation included compilation, 299 integrated tests, content and visual audits, a 120-day full-policy one-seed smoke, and independent verification of the study saves. The follow-up GPU and fieldcraft group reported 42 tests and three skips for unavailable EGL checks on Windows. Native OpenGL captures used an RTX 4060 Ti. An earlier broad UI run timed out during repeated world setup. The focused navigation checks passed. These are development checks. Long release soaks and full release hardening remain separate.

## Follow-up verification

The first automatic gate on `a9cd583` caught outdated item catalogs and two partial simulation cases. The [atlas publication](../archive/docs/handoffs/DEV75_ART.md) now covers the item database, source hashes, species index and biome guides. A lightweight regional settlement uses its existing physical plan anchor when it lacks exact town coordinates and a market frontage. Empty-handed death no longer requires a processing service. A new test also checks that a carried kill and arrow stay at the death location. These corrections leave normal study economics unchanged.

The 134-test settlement and economy step passed locally, as did 95 asset and interaction checks, 256 resident and fieldcraft checks and the 21-test stance and respawn step. A combined exploratory run hit Windows libpng loading problems and exposed the stale biome guide. After regeneration, every affected test group passed in the separate processes used by CI. The verification tool reproduced all 658 distinct icon pixel hashes, including the three legacy native sources.

The later catalog parity step on `b7bc835` detected the twelve authored fieldcraft jobs after the generated recipe block. Rebuilding with `tools/build_crafting_economy.py` places them with the authored jobs. All 327 definitions compare equal by ID. Only those twelve moved. The generator's `--check` mode, content audit and 193 related tests passed. The independent 120-day smoke reproduced its prior state hash. For future recipe edits, run the generator check even when content validation succeeds.

The confirmation replay on `0115a99` matched the complete 33-day report byte for byte, including all eleven verified checkpoints. The only changed simulation field was the offline wall-clock timestamp. Player inventory, position and vitals matched. The unattended observer has zero HP in the final audit checkpoint. The named survivor counts refer to villagers. Use the initial checkpoint for play and the last checkpoint to inspect the economy before the next player action.

Windows' default code page changed the apostrophe in the hunter's sausage recipe during salvage regeneration. `tools/build_salvage_content.py` and `tools/build_crafting_economy.py` now read and write the shared JSON catalogs explicitly as UTF-8. Reproduction with `PYTHONUTF8=0` failed before that correction and passed afterward, including the recipe parity check. These generator changes do not alter game data or runtime code.

## Reproduce a fresh final study

Use new empty output paths. The archived baseline and interim logs represent earlier pricing logic and should not be appended to a fresh final run.

```powershell
python -u tools/run_ci_check.py --name prepare --timeout 300 -- python -u tools/audit_connected_villages.py --prepare --output logs/three-roads/start
python -u tools/run_ci_check.py --name connected --timeout 1200 -- python -u tools/audit_connected_villages.py --source logs/three-roads/start/village.db --output logs/three-roads/study --extended --days 33
python tools/verify_save.py logs/three-roads/study/village.db
```

Next, compare a second connected seed, measure paid hours lost to unmet needs and water queues, and separate missing vacancies from full lodging in the migration decision. Preserve natural failures and independent records of road spending.
