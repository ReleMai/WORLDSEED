# Dev94 · Talent constellations and settlement starts

## Player changes

- Open Skills, choose a skill, then choose Talents. The player selected C in the [interactive mockups](../development/talent-studies.html). [Controls, costs and saves](PROGRESSION.md) explain the chart. The mockups use the game's own item art. The references were [Blizzard's talent links](https://worldofwarcraft.blizzard.com/en-us/news/23797209), [ArenaNet's specialization paths](https://www.guildwars2.com/en/news/specializations-part-one-a-primer/) and [PlayStation's weapon-specific upgrades](https://blog.playstation.com/2022/11/08/10-gameplay-tips-for-god-of-war-ragnarok-power-levels-skill-labors-armor-set-bonuses-and-more/).
- Each of 145 skills has four paths, 20 abilities and 12 ranks per ability. That makes 240 point purchases per skill. Ranks improve the same technique. Related trades can share a pattern or a mechanic. Each skill has its own combinations of abilities and prerequisite links.
- New capital and village characters speak the language at their actual landing. Trade Tongue remains universal. Wilderness starts and existing characters keep their language rules.
- Normal stamina recovery doubles to one per game minute and one per five minutes against a tactical foe. Existing swimming exhaustion, sprint costs and food bonuses still apply.

## Ownership and effects

- Combat has 17 trees. `combat_perks`, `combat_reactions` and `combat_techniques` feed tactical attacks, defense, animal attacks and previews. The 22 new weapon moves use the tactical move selector. A wrist lock can disarm, and pinning shots spend ammunition. NPCs retain profession perks and their own combat forms.
- The 16 [field disciplines](FIELD_PERKS.md) include hand plucking, joint cutting, construction bracing and additional carrying capacity. The field dressing menu shows the same limit as the simulation. Empty backpack categories now distinguish a category with no items from a failed search.
- Social and Study have 14 trees. `social_perks`, `social_actions`, `study_perks` and `trade_perks` connect meetings, negotiations, lessons, reading and rituals to their owners. `ritual_site` restores the missing shrine checks and ritual effects for Arcana. Town trade prices use whole copper limits. The relationship record uses a bounded two-bit `story_attempts` value for unlocked changes in tactics within `last_bluff_day`. Older records without this marker keep the prior daily limit.
- The other 98 trades use `data/workshop_talents.json` and `systems/workshop_perks.py`. Each path teaches a specific recipe. Examples include building a wooden box away from a bench, substituting branches for missing wood, recovering scrap from an iron bloom, increasing copper purity, and extracting stamina from root broth. Adjusted bills of materials and time quotes use the original order. Tools and catalysts remain reserved. Live metal processes retain their single-batch requirement. Equipment care can store a bounded fractional wear remainder in the artifact's component metadata.

## Stability and verification

The save schema and geography versions are unchanged. Talent data version 2 refunds the old Dev93 masks on import. Do not reorder stars or change prerequisite links without a migration. The new random streams use `combat.disarm.v1`, `talent.workshop.v1` and the domains in the field handoff. Queries use equipped items, local actors, per-recipe indexes or active skill masks. The chart is read-only until a purchase is confirmed.

Compilation and the content audit passed. The 201-case integration run covered the new discipline modules, existing skills, character progression, crafting, movement, navigation, vitality and fieldcraft. The earlier combined UI run timed out while repeatedly preparing a world for terminal tests. All 20 remaining and overlapping navigation cases passed separately. All 22 moves were reachable through the tactical selector. Representative old and new SQLite saves passed verification. Checks also covered both settlement starts, fresh loads, the 640×480 and 1280×720 chart, prerequisites, point conservation, actual craft costs and long-term save IDs.

This is a development build. Endgame balance, every combination of high ranks, and the full release suite remain unverified. Some percentage improvements round to whole minutes or units. Rank and branch order are part of the public save contract.

### Verification follow-up

The final local integration run completed 224 cases. An isolated character purchased all 34,800 ranks, generated details for all 376 recipes and retained all 145 allocations across SQLite reload and verification. A separate one-seed simulation completed 120 days without reported errors.

The first remote desktop run caught a visibility preview which supplies lighting and player stats without a full simulation state. In that case `Simulation.visibility_radius` now reads zero survival perks. With a live character the skill can still increase daylight sight. The original surface-mist assertions, a live/preview regression and the rest of the desktop and field group passed together in 79 cases.

The old resident profile check looked for the retired universal Experience perk. It now verifies all three farming names on the example farmer and still checks that inspecting them leaves the state untouched. All 145 tests in the combined profession, combat, furniture, fishing and storage check passed. A further 154 checks of dialogue, movement, combat, crafting and salvage passed separately. These suites overlap.
