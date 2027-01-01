# Stories and directions

## Authoring

[Inkle's Ink](https://www.inklestudios.com/ink/) supports branching dialogue. The [InkJS compiler and runtime](https://github.com/y-lohse/inkjs) run locally. No save or project text was submitted to a hosted service. The authored source is `tools/town_stories.ink`. The exporter exercises the branches and writes the game's JSON. The game needs neither Node nor a story server.

```powershell
npm.cmd install --prefix .task-work/narrative --ignore-scripts --no-audit --no-fund inkjs@2.4.1
$env:NODE_PATH=(Resolve-Path .task-work/narrative/node_modules).Path
node tools/chart_stories.cjs
node tools/chart_stories.cjs --check
```

The 35 original book IDs, illustrations and rewards survive with rewritten stories. The same source covers 14 destinations and five responses to a person's needs. Recipe books gained missing notes. Language primers show known meanings. A fluent speaker knows the full course and numerals, including on old saves. Separately copied terms still have their own learning history.

## Playing

Ask an introduced local who understands you for directions. Replies use prepared doors and board coordinates for their town. A successful response places a map pin and distance indicator. Clear it on the map. It gives a bearing, so obstacles still matter. The session pin and the remembered landmark are separate. The latter lives in bounded conversation notes. Looking at a discovered facade shows its marker without discovering the rest of a region. Empty and unreachable bounty boards now explain their state.

Topic links name the next question. Offers depend on actual needs, pack contents, access and cooldowns. A successful change reports its size. Guild answers and overheard exchanges use the settlement's people and current circumstances.

## Road companies and wildlife

For plans from v25, a company keeps its local tradition at founding. Dune patrols have pikes and bows, mountain foresters carry hatchets and hunting spears, and the reed coast favors tridents and hooked blades. Dune guards and outlaws use the regional armor layer. Earlier companies keep their equipment, names and contracts.

Join a company or earn at least eight points of standing, then speak to its fence in a shared trading language. The ordinary theft jobs remain. Each regional fence also offers one paid order.

| Tradition | Order | Payment |
| --- | --- | ---: |
| Dune court | Bring four water flasks together | 24 copper |
| Pine march | Supply one fresh hide, ringtail pelt or spotted lynx pelt | 26 copper |
| Reed coast | Catch a fish after accepting and supply a whole raw fish of that kind | 44 copper |

The fence pays from their purse and takes goods into their inventory. Marked stolen units stay in the player's pack for these orders. The fishing order checks species against the existing 240-entry catch log. A matching fish from a stack can satisfy it. It cannot distinguish individual fish of the same species. The optional district fields and bounded job statuses are checked by save validation.

Ten existing wild species can use additional habitats under v25. Blood and Python use the same habitat names for the climate survey. Individuals still require suitable temperature, moisture and passable terrain. Ordinary night encounters favor ash hounds on dry ground and briar wights in woods and wetlands when the player and legal spawn site share that habitat. The opening pair and encounters across different habitat types stay mixed. The nightly cap remains two. This uses the existing bestiary and creature art.

## Founding checks

The first survey of 200 provisional sites returned no reed towns. A founding anchor needs to be buildable land, so the v25 check now also samples the four cardinal points 24 cells from a sandy anchor for the coast. It only reads base terrain. Earlier generation versions keep the original selection path. Faith now uses a consistent district seed across culture boundaries and votes from the 16 region centres. This also covers districts whose geographic centre is deep water. Regional faction titles follow the faction seat.

With seed `region-block-dev5` and prepared hydrology, Lowmarch at region (0, -2), Lowhaven at (-4, 2) and Sungate at (5, 6) used dune, pine and reed architecture respectively. All three persisted and reloaded their original plan fingerprints. The test checks market and facade variants, resident guard bindings, and database integrity. The 11 tests across `tests.test_regional_towns` and `tests.test_dev80_capitals` passed, including stock conservation, shared faith, seat choice, and the v24 boundary.

## Verification

Ink export and repeat check passed. A bounded run of 277 dialogue, hearing, language, book, journal, atlas, justice, HUD, street, company, wildlife and combat tests passed. That includes actual Blood DLL comparisons on sand, tundra, salt marsh and shore. Fresh SQLite saves with directions and an active fishing order passed round trips and `tools/verify_save.py`. These were automated checks. A human playthrough of tone and pacing and a load from the player's personal save remain unverified.
