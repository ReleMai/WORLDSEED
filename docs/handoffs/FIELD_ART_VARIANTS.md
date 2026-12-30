# Harvestable field art

## Content and UI

PixelLab Pro used the previous sprite for each type as a style reference. Three transparent PNGs ship for each of 71 wild resources and 10 ripe crops, totalling 243. This covers the berry bushes, terrestrial and aquatic plants, fungi, 48 forage patches, loose stone and surface boulder. Existing crop stages 0 and 1 remain. Wild forage gets dedicated world art under `sprites/resources/forage`, leaving inventory icons untouched. The old 1254 × 1254 morel reference now ships as 96 × 96. All other source canvas dimensions carry forward.

Both renderers resolve the new lists in `worldseed/assets/visuals.json` through `VisualRegistry.field_path`. Wild lists have three entries. Crop lists place the three ripe forms after two growing stages. Tree art retains its own selection and seasonal layers. The salvage generator preserves authored lists. PNGs take precedence over generated ground props. Clicks on overhanging painted resource pixels resolve to the visible root. The root tile remains a valid target. Ripe plots offer right-click harvest with walk-up, visibility and readiness checks and the ordinary HarvestCommand.

## Simulation

`systems/field_forms.py` selects a form by content ID and cell using the stable `field-form-v1` namespace. The cache is limited to 8192 entries and software image scaling to 512. The three boulder contact rectangles share this selector with rendering. Boulders require a pick and lose collision on depletion. Other field forms stay passable. Existing resource definitions, commands and harvest state own yields, time, tools, depletion and regrowth. No extra drops, new persistent fields, migration or world generation changes.

## Checks and limits

Compilation and content and visual audits passed. Targeted run across 33 modules or classes included 250 passes and one optional EGL raster skip. `test_field_forms` checks every wild form for yield, depletion, collision, renderer pixels and targeting, plus crop artwork and stage resolution. `test_world_context_actions` covers harvest timing, pick gating, receipts, all ripe crops, walking and stale selections. Tree targeting regression follows the shared hit list.

The scope excludes nonplant resources such as loose branches, containers including rock crevices, cave terrain and ores. Existing tree art remains in place. Full release testing and human playtesting remain separate. The [player and equipment guide](../reference/PIXELLAB_PLAYER_GUIDE.md) includes a measured item catalog for planning a future rig art pass. Player art has not changed.
