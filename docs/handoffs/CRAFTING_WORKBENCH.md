# From found material to finished craft

2026-12-26 · WORLDSEED RC14 · Based on Dev71 `2d1a860` after integrating the upstream village and lighting changes. This handoff records the workbench change and how to verify it.

## Play it

1. Run `RUN_WORLDSEED.bat` from the checkout. It starts `--window` with pygame-ce. Open the workbench through the Action Hub and choose **Discovery**. Carry a few loose stones so you have stock for a later order.
2. Click a name or use the arrows to inspect. Click **+** or press Enter to stage one. Click a filled slot or press **1–5** to take it back. **X** clears the tray. Staging spends nothing.
3. Choose **Try mix** or **C** when enabled. A lesson spends the samples. A field clue keeps them. Revisit a clue near its workshop, choose the site with **T**, stage the samples again and try there. **U** lists learned uses for the focused material. Scroll notes with the wheel or **[ ]**.
4. Press **V** or click **View recipe**. Check the output, cost, retained tools and time. Adjust batches with **+ / −** and compare stock with **M** or click a priority. Use **C** to make the order. **Esc** returns to Discovery. **F** changes the recipe availability filter and **/** searches learned recipes.
5. For instant discovery feedback, launch with `WORLDSEED_REDUCED_MOTION=1`. In `--terminal`, choose the experiment entry, inspect a material, stage, try, view the learned recipe and confirm your reviewed order with Enter. Use Page Up/Down for longer details.

### What to look for

- In the deterministic stone journey, a ground pile supplies five stones. Inspection, stage, undo and restage leave the save and clock alone. One trial gives one flake. [View recipe](../evidence/crafting/learned.png) opens [Strike Stone Flake](../evidence/crafting/first-order.png) even when the old filter excludes it. One regular order spends one more stone for two flakes. The pack ends with three stones and three flakes. Other seeds and knowledge can yield different discoveries.
- [Two knives](../evidence/crafting/two-knives.png) take 40 minutes in the fixture. Auto and Refined first spend one whole hardwood blank, using 4 of 10 units, and leave both handles. Recovered first spends both handles, using 4 of 4 units, and saves both blanks. Each order also spends two flakes and two cordage. Resulting grades are 83 and 64 respectively. The fallback line identifies materials outside the preferred source.
- The stone screenshots use scripted input in a hidden native Windows SDL window on a prepared simulation with regional generation suppressed. The keyboard capture uses instant feedback. The crowded panels, knife order and timed frames are controlled pygame fixtures. None of these images are a recording of an unscripted campaign.

## Compact layout decision

Both sketches use the same pack with 100 useful rows, two brush samples, 38 learned techniques and the long Articulated Spinner Lure order. Each column represents one side of the floating panel.

```text
A   2 × 2 item cards       | five slots, status, Mix
    inventory pager        | latest, journal below fold
    Articulated Spinner…   | skill, station, output, costs ↓

B   5 rows, free/staged, + | five slots, spend rule, Try mix
    inspect with focus     | prototype, batch, View, notes ↓
    Articulated Spinner…   | output, first blocker, costs ↓
                           | pinned count, time, action
```

B keeps the next decision visible. A used a whole band for Field and placed samples on inspection. Its 116 px journal reserved 123 px and clamped reading space to 1 px. B moves the site selector into the tray, leaving 91 px for notes at 740 × 500. The last three of 180 records are checked for actual ink and full hit bounds at 740 × 500, 900 × 620 and 1080 × 680.

| Identical inputs, 740 × 500 | Dev71 | This change |
|---|---|---|
| Brush and field notes | [Before](../evidence/crafting/discovery-before.png) | [After](../evidence/crafting/discovery-after.png) |
| Articulated Spinner Lure | [Before](../evidence/crafting/recipes-before.png) | [After](../evidence/crafting/recipes-after.png) |

The paired renders feed the same serialized rows and data from the updated preview fixtures to both checkouts, including the old pool count for the Dev71 renderer. The recipe fixture mixes categories to stress long labels. The controller tests separately exercise actual filters.

### Design evidence

- Make material inspection a way into learned uses. Keep the tactile experiment and exclude unknown recipe trees and automatic lab unlocks. Checked shared signatures, catalysts and secret names in search, trial and history views. [Factorio item navigation](https://www.factorio.com/blog/post/fff-397) and [Grounded material analysis](https://grounded.obsidian.net/news/grounded/time-for-the-backyard-to-get-hotter-and-hazier).
- Keep the active tab legible and the primary action stationary. Reject hover selection and hidden click targets. Tested scrolling away from focus, keyboard Back and the crowded captures above. [Factorio layout study](https://www.factorio.com/blog/post/fff-289) and [Xbox navigation](https://docs.xbox.com/build/game-principles/accessibility/xag-deep-dives/xag-112-ui-navigation).
- Replace the 520 ms nested animation and 300 ms wait with a 120 ms placement accent and 260 ms route from the actual slots to the visible result. Input wins over frame deadlines. Checked rapid input, key repeat, Escape, focus loss, resize, close and instant mode. [Xbox motion guidance](https://docs.xbox.com/build/game-principles/accessibility/xag-deep-dives/xag-117-visual-distractions-motion), [pygame-ce events](https://pyga.me/docs/ref/event.html) and [timing](https://pyga.me/docs/ref/time.html).
- Use measured lines, live text and clipped targets. Cache line breaks and four small UI glyphs. Avoid baking dynamic quantities into art. Checked narrow widths and font changes. [pygame-ce fonts](https://pyga.me/docs/ref/font.html) and [surfaces](https://pyga.me/docs/ref/surface.html). See the [original sheet and prompt record](../archive/artifacts/source-art/crafting-symbols.md).

[Placement](../evidence/crafting-motion/place-000ms.png) · Reveal at [0](../evidence/crafting-motion/reveal-000ms.png), [52](../evidence/crafting-motion/reveal-052ms.png), [156](../evidence/crafting-motion/reveal-156ms.png), [220](../evidence/crafting-motion/reveal-220ms.png) and [260 ms](../evidence/crafting-motion/reveal-260ms.png). Reproduce with `tools/preview_workbench_motion.py`. The result is present from the first frame.

## Engineering and review

- `systems/crafting.py` owns grouped trial and learned-use queries and the matcher shared by hints and command candidates. The existing `crafting.discovery_pot.v1` namespace, sorted choice order, journal limit of 80, hint cap of 200, legacy full catalog and save/world versions are unchanged. No persistent fields or migrations. Successful production acknowledges the new badge. Reading a recipe has no persistent effect.
- `sim/engine.py` records indoor pickups and permits player experiments at reachable fixtures. Commands recheck reach, reservations and supply. Discovery charges elapsed time once through the normal simulation path. The retained menu suspends passive real-time updates. Player movement and confirmed actions still use commands.
- `app.py`, `ui/discovery.py` and `ui/terminal_crafting.py` manage the transient tray and linked routes. The normal entry points and movement keys are unchanged. `ui/material_choices.py` compares the actual scaled allocation, tracked artifacts, output quality and fallback sources. There is no extra stock ledger. The existing batch limit and single-process rules still apply. Layout, widget hit testing and timing live in the UI modules.
- The ponytail review caught terminal Back skipping the parent, repeated numeric input reaching confirmation, retained catalysts missing from learned uses, an obscured View action and single-batch counts confused with selected-order readiness. Fixed these and checked route restoration, explicit confirmation, clue rollover, busy fixtures, clipped links and narrow text.

## Performance

Run the same [benchmark](../../tools/bench_crafting.py) from each checkout, supplying the absolute path of the new script on Dev71. Use the repository runner with a 90-second timeout. Each interval is wall time from controller input through the next dummy display flip. The benchmark replaces the rate limiter only. Three warmups precede 30 samples per action. A separate profile measures one extra sequence. [Python timer](https://docs.python.org/3.11/library/time.html) and [profiling](https://docs.python.org/3.14/library/profile.html).

Windows AMD64, Python 3.14.2, pygame-ce 2.5.8, SDL dummy, 900 × 620 panel, 101 inventory stacks and 174 of 347 learned. All measurements are milliseconds.

| Action | Dev71 median | New median | Dev71 p95 | New p95 |
|---|---:|---:|---:|---:|
| Open Recipes | 16.807 | 3.441 | 17.588 | 3.871 |
| Scroll three rows | 1.808 | 1.793 | 2.000 | 1.986 |
| Unchanged redraw | 1.745 | 1.739 | 2.064 | 1.959 |
| Add one batch | 16.757 | 3.592 | 17.386 | 3.993 |
| Filter blocked | 12.793 | 3.416 | 15.609 | 4.145 |
| Open Discovery | 28.859 | 3.074 | 30.820 | 3.767 |
| Place one sample | 29.095 | 3.533 | 32.057 | 4.392 |

The profile fell from 1,074,641 calls to 92,432. Two Discovery projections previously made 202 individual pool queries. They now use four grouped passes across the catalog. Readiness calls fell from 1,028 to 523. Only the focused recipe builds full detail. Projections, tool quality and comparisons are rebuilt on relevant input, so changes to stock, tags, skills, preference, knowledge, access or reservations do not require persistent cache invalidation. The line-break cache keeps at most 1,024 short labels keyed by text and width, and resets on font replacement. Unchanged redraws are effectively flat. Drawing and readiness checks remain major costs. These measurements exclude cold image loads, real GPU time and whole-world simulation.

## Verification and limits

- Compilation, visual audit and save verification passed. A prepared indoor mill save retained three flour after one prototype and a normal batch. The journal survived reload. No user save was used.
- Bounded local UI checks passed 150/150. Integration checks passed 156/158 with two optional Dev71 lighting tests skipped because EGL was unavailable. An isolated pygame-ce 2.5.3 minimum-version run passed 36/36 on Python 3.13.5. Checked the APIs against the pygame-ce and CPython references via Context7. Python 3.11 was not installed locally.
- Additional existing camera test `tests.test_rc14_pygame_behavior.PygameBehaviorTests.test_render_at_all_zoom_limits_is_observational_and_centered` failed at a one-pixel offset, followed by a Windows SQLite cleanup error. Reproduced separately on unchanged Dev71. Camera geometry is outside this change.
- Development validation only. No full release suite, GPU playthrough or human campaign session. Next check is a longer playthrough with a crowded late-game pack, real workshop traffic and display scaling.

### Reproduction

```sh
python -m compileall -q worldseed tools tests
python -u tools/run_ci_check.py --name crafting-ui --timeout 180 -- python -u -m unittest -v tests.test_crafting_browser tests.test_workbench_panels tests.test_crafting_pot_ui tests.test_crafting_journal tests.test_workbench_progression tests.test_dev70_workbench tests.test_workbench_journey tests.test_workbench_motion tests.test_crafting_queries tests.test_material_choices tests.test_ui_rc2.UIRC4InputTests tests.test_ui_rc2.GPUPrimaryNavigationTests tests.test_inventory_browser tests.test_dev37_floating_interaction_ui tests.test_item_panel_widgets tests.test_salvage_panel tests.test_action_progress tests.test_gpu_interior_smoothing tests.test_dev16_caves_crafting.Dev16CraftDiscoveryTests
python -u tools/run_ci_check.py --name crafting-integration --timeout 180 -- python -u -m unittest -v tests.test_tagged_crafting tests.test_crafting_quality_progression tests.test_crafting_material_progression tests.test_material_quality_ui tests.test_material_crafting_content tests.test_artifact_material_quality tests.test_crafted_item_lifecycle tests.test_crafting_expansion tests.test_crafting_water tests.test_interior_engine tests.test_interior_workstation_ui tests.test_dev70_workshops tests.test_world_context_actions.IndoorPickupTests tests.test_item_asset_catalog tests.test_craftable_sprite_coverage tests.test_dev71_households tests.test_dev71_water tests.test_dev71_timber tests.test_dev71_lighting
python -u tools/run_ci_check.py --name visuals --timeout 90 -- python tools/audit_visuals.py
python -u tools/run_ci_check.py --name crafting-bench --timeout 90 -- python tools/bench_crafting.py --samples 30 --profile
python -u tools/run_ci_check.py --name workbench --timeout 45 -- python tools/preview_workbench_panels.py --output scratch/workbench
python -u tools/run_ci_check.py --name items --timeout 45 -- python tools/preview_item_browsers.py --output scratch/items
python -u tools/run_ci_check.py --name motion --timeout 45 -- python tools/preview_workbench_motion.py --output scratch/motion
```
