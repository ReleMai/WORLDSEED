# Dev85 workbench and field tools

## Player experience

- Crafting returns to the HUD beside Gear through the existing C command. The GPU backpack reads all positive carried stacks at each redraw. It fits extra rows in the available height, then uses arrow buttons and the wheel over the pack. A wheel event there does not zoom the world. Inventory remains accessible at every window size, even when the sidebar cannot fit the strip.
- Salvaging shares the workbench position, resize handle, tabs, search, and Pack button with Recipes. Its selection, filter and results survive switching tabs. The existing salvage commands still own all reservations, progress and outputs.
- One sample teaches all eligible single-sample recipes for the current discovery station. In the field, a workshop requirement gives a clue. The journal groups repeated clues by material and station. A clue-only attempt keeps the sample. A successful attempt consumes one sample and makes the trial prototype for just one recipe. Multi-sample trials continue to select one recipe.
- Hand crafting uses a new eight-frame binding gesture with a braced piece and a cord pulled by the other hand. Station hammer work retains its own cycle. The progress label identifies hand work, and reduced motion keeps the existing fixed pose.

## Authority and compatibility

`CraftingSystem.combine_in_pot` checks knowledge and station eligibility through the existing candidate query. The chosen prototype still uses `crafting.discovery_pot.v1`. A trial counts once. The 80-entry crafting log accepts an optional `also_learned` list, bounded by the recipe catalog and checked against known IDs by save validation. Existing entries and legacy catalog saves require no conversion. Hints remain capped at 200. The HUD examines only the carried inventory and draws only visible cells.

`assembly_minutes` lowers player recipe and component assembly base times to 60% rounded up, with a 42-minute base ceiling. Public quotes retain skill, weather, tool and minimum action rules. Successful experiments now cost 9 + 3 minutes per difficulty level, with a 10-minute minimum before modifiers. NPC production, thermal processing requirements, salvage stages and construction are unchanged.

## Verification

- Bounded local development checks covered crafting, recipe orders, discovery, workbench navigation, salvage, inventory, HUD and gestures. The broad run passed 281 tests. New cases in `tests/test_dev85_crafting.py` cover field and workshop learning, journal validation, timing, gesture selection, live stack counts, shrinking and scrolling.
- A native Windows OpenGL smoke run exercised the HUD and tab changes on a copied save with 22 carried stacks. One stone taught three recipes. The resulting checkpoint passed `tools/verify_save.py`.
- The native captures and eight-pose contact sheet are local scratch evidence. No worldgen changes or new runtime dependencies. Full release testing and long economy balance studies remain separate.
