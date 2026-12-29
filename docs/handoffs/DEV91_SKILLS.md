# Dev91 · Skills and attributes

## Player controls

Open Skills on the HUD for the player journal. The brass compass is original procedural art, drawn with polygons and concentric shaded rings, then downsampled to 128 × 128 RGBA. The journal reuses the existing binding, tabs, retained navigation and text layout. Click tabs and entries or use Left / Right and Up / Down. Page Up and Page Down turn the index or the detail under the pointer. Brackets turn detail pages. Escape cancels a pending drill, then closes the journal. The Recent tab retains the last 18 training checks. Languages shows the player's own words.

## Simulation

- `systems/skill_catalog.py` defines 145 disciplines in 11 groups and 12 attributes. Character creation retains its existing point budget. All 376 bundled recipes map to specialties. Each of the 96 skills with patterns teaches up to three recipes at ranks 1, 4 and 7 through existing knowledge and discovery. Other ways to learn a recipe still work.
- `systems/skills.py` owns practice, teaching, checks and the time bonuses. The deterministic `skill.check.v1` namespace incorporates the seed, skill, attempt, game minute and context. A d20 plus rank plus effective attribute minus five tests against 12 plus rank. Success and a natural 20 each add one XP. Advancement costs 18 plus eight per rank. Each linked rank contributes one point toward the attribute’s next level, up to ten. Swimming, fishing, salvaging, butchery and field dressing retain their old XP awards, thresholds and perk systems.
- `PracticeSkillCommand` costs 30 game minutes and six stamina. It supports beginner ranks below two outside combat. The command creates no goods. In the field, work, combat, social choices, books, lessons and language practice contribute through simulation events. The sheet itself is observational.
- Craft quotes and execution use the best secondary specialty once, up to 30% faster. Language study gets up to 60% extra progress. Tactical forecasts use the matching weapon and stance. Personal bargaining modifies actual prices. Bluffing or flattery can gain or cost trust once per resident per day.
- Existing skill and attribute keys persist. Four optional fields hold sparse XP and checks (`player_skill_xp`, `player_skill_checks`, `player_attribute_xp`) and bounded `player_skill_log`. Missing attributes default to five. Verifier checks counts, ranks and roll records. A relationship can carry `last_bluff_day`. No geography or save version change. Queries depend on fixed player data and the selected page.

## Checks and limits

114 focused tests passed including eight new cases in `tests/test_dev91_skills.py`, languages, combat, arena, workshop, crafting, startup, HUD art and dialogue. A disposable copy of an existing save loaded, rendered journal pages at 800 × 500, 1280 × 720 and 2560 × 1369, recorded a paid Knives drill and passed `tools/verify_save.py`. No long-term progression or economy balance run. New recipes from mods can use their existing base skill but need a specialty association to participate in rank lessons.
