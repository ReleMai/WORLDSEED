# Dev74 · Food, effort and recovery

The Health and Diet page now shows stomach capacity, food awaiting digestion, energy, hourly spending, body composition, available macronutrients and vitamin, mineral and electrolyte reserves. The meal review warns about raw meat or fish. A full stomach disables eating that serving. The command checks again before consuming stock or charging time.

## Design and boundaries

[SCUM's developer notes on digesting several foods](https://store.steampowered.com/news/posts/?appids=513710&enddate=1661789358&feed=steam_community_announcements) and [nutrient effects](https://store.steampowered.com/oldnews/?appgroupname=SCUM&appids=513710&enddate=1788246000&feed=steam_community_announcements), plus the [Cataclysm DDA consumption source](https://github.com/CleverRaven/Cataclysm-DDA/blob/master/src/consumption.cpp), informed the separation of a serving from absorption. WORLDSEED uses its own integer model, a fixed-size nutrient pool and existing gameplay clocks. All rates are game balance choices. Trace reserves are aggregate indices inferred from authored food groups and nutrients. They are not measurements of individual vitamins or a clinical physiology model.

- Hunger, hydration and established recipe effects apply when eating. A portion contributes exactly its share of the batch. One digestion pool transfers up to 90 ml per ten game minutes, including every final remainder. Fullness uses the serving's satiety and hydration. The 1,800 ml limit applies at command validation. Drinks remain available.
- Activity costs are recorded on completed tile crossings and committed work and combat. Hourly demand includes exertion, swimming and thermal exposure. Heat and exertion deplete salts and increase thirst. Deficits draw on fat and, when protein is low, lean tissue. A sustained surplus can rebuild lean mass and store fat. The game maintains bounds on both.
- Low energy, electrolytes and protein affect stamina, strength, carrying capacity, endurance, work duration and wound mending. Produce and mineral deficits can worsen responses to actual pathogens. Raw meat and fish may expose the player to an authored foodborne disease via the deterministic food-exposure namespace. Untreated water now selects a waterborne disease. The existing prepared-meal expiry rules remain in force. Ordinary stack items lack per-unit age.
- NPC food choices use household spending power, food groups, nutrition and existing physical stock. Meal receipts expose actual calories and macros. Household diet quality affects NPC wound recovery and outbreak risk. NPCs do not carry the detailed player digestion pool.
- LivingWorldState.player_metabolism is a fixed dictionary. Old saves and respawns start with neutral reserves. The verifier checks the shape, integer types, nonnegative pools, body bounds and empty-stomach invariant. SAFE offline advancement leaves this physiology alone. FULL follows the same ten-minute and hourly boundaries as play. No geography or schema version change.

## Verification

Run tests.test_dev74_metabolism through tools/run_ci_check.py. The combined targeted run passed 121 checks including household budgets, civic spending, commerce, physical food delivery, weather, vital cadence, meal UI, SQLite checkpoints and legacy save handling. Two unrelated tests from a wider historical run also failed at the untouched Dev73 baseline. The metallurgy test expects a higher forged sword quality, and the dismantling test expects a world without naturally generated stump containers.

The 30-day test gives two prepared players fixed supplies at mild temperature and 60 kcal of additional work each day. It calls actual eating, drinking and hourly vitals paths. Each day the varied menu uses bread, beans, turnip, cooked meat and berries. The grain menu uses 12 wheat. Both ended at full HP.

| Menu | kcal/day | Final energy | Vitamins /100 | Protein reserve | Strength | Wound healing | Flasks spent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Varied | 1,820 | 2,284 kcal | 96 | 144 g | 5 | 110% | 62 |
| Grain only | 1,728 | 100 kcal | 0 | 0 g | 4 | 65% | 73 |

The menus differ in composition and total calories. These results isolate mechanics under controlled conditions. They do not establish that the player can find those supplies during a campaign. The active-village trials measure household availability separately.
