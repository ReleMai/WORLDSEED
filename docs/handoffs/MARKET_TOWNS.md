# Market towns

## Playing this update

Run RUN_WORLDSEED_BLOOD_PREVIEW.bat from the source checkout. Create a village world for the new plan. The village builder runs in Python, then the live Blood worker handles supported simulation operations. The Windows package from an earlier release will still contain its old code.

A new settlement can have several rows of stalls along a connected street circuit. Visit during working hours, follow the clear frontage to each counter and talk to the merchant. A settlement may have space for more stalls than it has merchants on duty.

- [Local conversations](LOCAL_CONVERSATION.md) covers public directions and claims, language, household privacy and seven contextual remarks. Use **Get to know each other → Improve relationship**.
- [Field crews and rights](FIELD_RIGHTS.md) covers ownership, employment, planting, harvest orders and theft. Ask an eligible farmer under **Trade**. Their offer is for one ripe plant, with coordinates and an expiry. Older plants have no recorded planter, so title decides until they are replanted.
- [Indoor sight](INTERIOR_SIGHT.md) covers wall occlusion, doorways and click targets. Light still affects recognition.

## Design research and application

Historic England describes narrow plots oriented across the street, with buildings at the front and work behind. River frontage and routes also shape informal settlements. [Historic landscape characterisation](https://historicengland.org.uk/research/methods/characterisation/historic-landscape-characterisation/london-thesaurus/) The Church Street study shows how market and river access shaped a particular town. [Tewkesbury building investigation](https://historicengland.org.uk/research/results/reports/8966/10ChurchStreetTewkesburyGloucestershireHistoricBuildingInvestigation#page=8)

Microsoft describes how Minecraft villages use an earlier form of jigsaw generation. Modern jigsaws illustrate matched attachment points and terrain constraints. [Jigsaw overview](https://learn.microsoft.com/en-us/minecraft/creator/documents/structures/introductiontojigsawstructures?view=minecraft-bedrock-experimental) [Placement rules](https://learn.microsoft.com/en-us/minecraft/creator/reference/content/worldgenreference/examples/jigsawjigsawstructurejson?view=minecraft-bedrock-stable) OpenTTD separates town layout choices from checks for road and dwelling construction. [Layout options](https://docs.openttd.org/ai-api/classAITown) [Town growth source](https://docs.openttd.org/source/d6/da0/town__cmd_8cpp)

For WORLDSEED the connecting point is a passable approach on the settlement street plan. A stall reserves a three-cell frontage and two cells of depth. The counter and storage stay off the road. Real terrain and worksite locations determine where the district can expand. The design uses existing WORLDSEED structures, art and planning rules.

## Implementation and compatibility

Settlement plan v23 applies to new worlds. The base world, river, coast, route, resource and save schema versions are unchanged. Old plans keep their pins, including after regeneration. There is no retroactive road surgery. The Blood preview and bounded construction adapters accept the new charter. Earlier supported versions remain playable.

1. After production and quay surveys, market_court examines short dead ends and tests straight and elbow links on legal ground. Gateway cells, walls and reserved lots constrain the search. No new crossing is fabricated. A lane can still end at a destination or an obstacle.
2. Rank central through junctions by distance, slope, flood risk and access to gates, resources and a surveyed landing or nearby street on a dry bank. Try up to twelve sites at three rank-dependent sizes. Two spaced connections and legal cells around the entire circuit are required. A narrow bank can retain a linear market.
3. Walk the real network up to 30 steps to reserve grouped pitches before residential infill. Preserve the public approach during trimming, then recheck the plots against the finished plan. Suitable larger settlements can direct a second exchange toward the quay or shore. The main inn follows the market, defense follows a gateway and processors favor the haul from the relevant source. A smithy can be closer to a mine and a mill closer to the farm. This does not create new resource deposits or change ownership.
4. Each link is a cardinal RoadSegmentPlan with an ID derived from the plan and geometry. The renderer rounds two-way bends from admitted neighbors. Broad paved intersections retain their full corners. No extra route graph or UI generation pass is involved.

The new planning rules have deterministic ties and no additional RNG. Farm crew identity and first-shift positions use the field-hand and first-field-row domains. The three optional crop fields, validation and upgrade defaults are detailed in the field handoff. No new save table is required.

## Verification

On Windows, local bounded suites covered 525 distinct test cases. 524 passed and one optional EGL raster test skipped. The native Windows GPU used WGL on an RTX 4060 Ti. Python compilation passed. This was targeted development validation, without a release soak or sustained FPS benchmark.

- The original planted-field error reproduced on a disposable SQLite backup. At the reported location, 709 sight cells yielded 1,046 objects including 361 crops. Each planted bed can emit both soil and growth art. Admission now scales with the bounded cell budget. The small sprite cache remains independent. Very dense remembered detail prioritizes nearby complete stacks without deleting discovery. Four frames rendered at 2560 × 1440. A regression submits 640 crops and 640 beds.
- The same village seed generated a 62-structure settlement with 96 road segments and seven stalls on two sides of one market. All four spawn directions were clear. The geometry audit and save verifier passed. A copy advanced two game hours under the live worker with verification enabled and passed its database check. The preview entry point also opened a fresh copy at 1920 × 1080 for eight rendered frames with no worker errors.
- Six synthetic sites covered agriculture, mining, forest, fishing at two scales, and frontier. Both v22 and v23 had a single connected street component and no layout audit failures at each site. All six unconstrained v23 sites formed a circuit. The narrow-bank fixture kept a street. Shore, harbor, gateway, plan rebuild, legacy layout, navigation and visibility tests ran locally.
- A job migration test had expected a family to pay at its own faction's post on both old and new plans. The fixture now checks payment from the foreign side and exemption in reverse, including money conservation and persistence. Toll rules are unchanged.

Follow-up playtesting should cover irregular island settlements and activity over multiple market days. The local screenshots and save used for the checks are outside source control.
