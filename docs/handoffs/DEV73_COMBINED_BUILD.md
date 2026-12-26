# Dev73 · Crafting, weather and village life

Start the persistent game with **PLAY_WORLDSEED_GPU.bat** in the Windows package.
Keep the executable and its `_internal` directory together. From source, run
`python run_worldseed_gpu.py`. The executable uses `%LOCALAPPDATA%\WORLDSEED\saves`.
Source runs keep their working directory's saves. Packaging leaves existing games alone.

## One game

The [workbench](CRAFTING_WORKBENCH.md) at `87622fe` was already the parent of
[Dev72](DEV72_WEATHER_AND_VILLAGES.md) at `aa0ea39`. The earlier material-quality
change `7efab65` is also in that history. Dev73 builds on this shared code.
The build identity in `GPU_BUILD.json` records the exact source commit.

1. Press **Enter** and open Crafting. Stage a sample in Discovery. A successful
   lesson spends the sample. A workshop clue lets you keep it.
2. Use **View recipe** to see time, whole materials and retained tools. In Recipes,
   **M** compares material priorities. **Esc** returns to the previous view.
3. Back in the world, **M** opens the map. Try **Topo** and **Weather**.
   Ground wetness is separate from personal exposure on the HUD.

| A learned prototype | The regular order |
| --- | --- |
| ![Discovery after one stone](../evidence/dev73/discovered.png) | ![Reviewing a two-flake order](../evidence/dev73/order.png) |

## Integration changes

- Cooking, known recipe quotes and the relevant saved Discovery clue use
  `Simulation.station_weather_warning`. A fresh command checks the station
  again. If rain disabled the fire, no turn, time or supplies are spent.
  A roof restores access. Other valid experiments with the same sample remain
  available. Indoor access and reservations still belong to the interior system.
- Recipe lists reuse the weather explanation for a station during that one
  projection. No persistent cache, save fields, migration, random streams or
  changes to world generation were needed.
- The Windows bundle validator requires the Discovery artwork and the player
  and settlement recipe catalogs. The packaged instructions cover both uses of M.

## Evidence and limits

Two scripted native Windows GPU runs used temporary camp fixtures at 960 × 720.
Each picked up five stones, staged, undid, staged again, experimented, reviewed
the recipe, completed an order and opened the [weather and topo map](../evidence/dev73/survey.png)
in the same window. The map left time and state unchanged. SQLite reload preserved
the inventory, learned recipe, journal and time.

| Fixture seed | Outcome after the prototype and one order |
| --- | --- |
| `cabin-safety` | Three stones and three flakes. The order used one stone for two flakes. |
| `worldseed-reference-v1` | Three stones and 21 mineral grit. A supplied stone hammer met the crushing requirement and stayed in the pack. |

These are prepared source-game checks. The executable smoke test separately
exercises dependency loading, the persistent main menu and an autumn rain scene.
The distribution carries its results in `SMOKE_RESULT.json`. Neither test is
an unaided campaign or sustained performance measurement.

Local checks covered workbench navigation, crafting materials, village activity,
weather, maps, interiors, saved-world loading, GPU rendering and packaging.
The realtime regression fixture now supplies dry weather and real Vitals at the
ten-minute boundary. The original hunger assertion and a dry-clothing assertion
both pass. Compilation, the content and visual audits and NPC recipe parity passed.
Full release hardening remains separate.

**Next** · Follow the [refinement order](../ROADMAP.md#refinement-order),
starting with late-month workshop demand, food deliveries and purchasing power.
