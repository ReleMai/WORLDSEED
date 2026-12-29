# Dev93 · Notices, reading, residents and character growth

The player selected A across the [nine mockup sets](../development/board-book-designs.html). The gallery also contains four contrasting art studies for boards, books and progression. See [asset credits and final prompts](../archive/docs/development/DEV93_ART.md). Future UI reviews require four distinct illustrated options for each screen before implementation.

## Playing

- Approach the market board and open it to find jobs among local talk, market prices, lore and visiting-language papers. Read the pinned sheet to claim work. The chest beside the sign and the drop-off control use the same board location and existing town stock ledger. Take personal deliveries to the issuer.
- Item orders count available items in the pack, including purchases and earlier stock. An actual hand-in still checks location, deadline and quantity, transfers goods and pays from escrow once. Only gather and craft orders are generated today. Other objective kinds retain the progress requirement. This update adds no kill or transport generators.
- Right-click residents inside or outside. Neutral Confront permits conversation. Existing hostility and access rules remain. A witness can turn, call out and remember sneaking, with a 15-minute cooldown per observer. The same checks apply indoors and outdoors, using the appropriate walls, light and actor positions.
- Read starts a timed action covering the remaining text. On completion the simulation checks access again, awards knowledge and marks the edition Fully Read. Existing literacy and language requirements apply. Known editions can be reviewed without another reward. The journal has grouped tabs above the pages, an index on the left, and ink and watercolor illustrations.
- The bottom bar tracks XP. Open Skills to choose talents, Attributes to spend attribute points, and People to review known residents. [Progression rules, costs and controls](PROGRESSION.md) explain the six shared effects, 40 contexts, 240 nodes per skill, uncapped levels and increasing point grants. Standalone practice is retired.

## Implementation and saves

- `quest_board`, `notice_paper`, `town_windows` and `language_signs` share one notice flow. Chronicle entries stay within one row. The paper, tear and payout cues follow page changes and successful transactions. `weather_sound` varies offsets and crossfades local audio layers according to simulation rain, wind, storm strength and shelter. Long takes are reused. There is no short repeating mixer loop.
- `reading.plan_read` computes duration. `reading.study` runs after the clock reaches the end. Reading memory reuses `player_read_texts` with edition keys. `free_movement` and the engine use simulation time during actions. Long advances retain coarse scheduling. `room_targets` uses the visible actor position and `stealth_response` writes bounded resident memories.
- Schema 3 has optional `player_experience`, `player_talent_tree` and `player_attribute_spending`. Old saves retain skills and start at level 1 with zero character XP. NPC levels and perks derive from existing records. No new world generation version, simulation RNG stream or unbounded tick history. UI browsing never purchases a node or completes a lesson.

## Development verification

- Targeted checks cover real pointer hand-in with previously owned stock, repeated attempts, mixed notices, sound transitions, timed learning, interrupted reading, motion, targeting, witnesses, advancement, migration, navigation and narrow screens. The combined 180-second run reached the navigation fixtures, which each build a test world. The remaining 16 navigation cases passed separately. All 89 field integration cases passed under the Windows build interpreter.
- Separate overlapping suites covered progression and skills (178 tests), resident and HUD integration (123), reading and action paths (81), and book navigation (38). Dummy SDL skipped nine native OpenGL checks. GPU pixel checks ran separately. The 120-day one-seed simulation passed, along with compilation, visual and content audits and a verified SQLite fixture with a complete skill tree and an attribute purchase.
- Four vitality cadence failures also reproduced on the unmodified base e96085d. Python 3.14.2 also produced intermittent terrain sampling errors and a native crash in a repeat pathfinding run. The same cases passed in other runs. The Windows build uses Python 3.12.10. Recheck those in dedicated simulation work. This is development validation. Full release hardening, extended audio playtesting and high-level point balance remain open.

## Visibility regression follow-up

The Windows candidate was built from 2e8fb15. Its first Fast Gate found an outdated five-argument test spy for the indoor renderer. The test now forwards the actual draw arguments, records just the actor IDs and checks that a hidden resident has no pointer target. An intermediate mock that retained draw arguments saw a native scaling crash during the following exterior test. The independent suites passed. The final lightweight spy passed the combined 52-test job and 21 targeted HUD and interaction tests on Python 3.12. No game files changed in this follow-up.
