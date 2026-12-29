# Dev91 · Languages and field skills

## Playing

Hold Ctrl over a visible tile, object, animal or person to inspect it. Right-click a target to act on it. Right-click yourself for the full set of personal categories and waiting. Skills & Attributes replaces the old action, world and look buttons. Enter and Tab are unbound during exploration. They still work in menus. Journal and Options retain their existing routes.

- [Languages](DEV91_LANGUAGES.md) describes graded books, known words, gestures, lessons, signs and speech.
- [Skills](DEV91_SKILLS.md) covers 145 disciplines, 12 attributes, rolls, rank rewards and the player journal.
- [Combat](DEV91_COMBAT.md) explains knockouts, interaction with the fallen and the lifetime of a body.

## Field changes

- The storage session owns opening and closing audio. Two short oak chest effects derived from an original Sound recording share a 580 ms cooldown. Storage redraws and transfers are silent.
- Passive land stamina recovery advances on two-minute boundaries. Tactical engagements retain the ten-minute rate. Swimming remains an expenditure. Drink now identifies a wetland source on the targeted cell. The reported wetland supports untreated drinking independently of rain.
- The weather model supplies the last 36 hours of local precipitation and temperature to systems/snowpack.py. At most 19 partial or full fronts determine the depth, capped at 60 cm. Depth is reconstructed from the saved seed, clock and weather version without a new map or persistent fields. Cold, walking speed and stamina costs reflect snow and worn protection. GPU shading uses a local depth and stable terrain noise with water, visibility and cover masks. It does not accumulate snow on individual objects.
- Freight samples the current strategic leg at regional resolution. A snowy storm or strong wind in at least 8 cm of snow can hold the same train. The existing checked time, held minutes and ETA preserve cargo and prevent double charging. Travel resumes at a clear check.
- tools/paint_wildlife.py bakes 33 articulated species into transparent 128 × 96 frames under assets/wildlife. Five authored bearings plus reflected left poses support eight directions. Each sheet includes resting, grazing, fallen, eight gait and twelve attack frames per bearing. Runtime caches are bounded to ten sheets and 256 poses. The draft ox retains its separate existing harness art.
- The inspection layer queries admitted frame data and clipped object hits. It never generates a cell. No new generation version or schema. See the linked notes for compatible persistent defaults and deterministic check namespaces.

## Validation

Content and visual audits passed. Bounded local checks covered the 54 shared UI tests split by class, Windows GPU menus, field inspection on a disposable save, weather, survival, freight, movement, crafting, character and creature art, combat, chat, books, skill progression and save round trips. The old stone axe test now resolves a real branch through its existing shaft tag. A damped station can display a warning alongside another valid field experiment.

The saved scene at 90, −394 produced 28 cm of snow. Native Windows GPU checks used a copied world and an additional forced storm. One optional EGL raster suite skipped. Combined Pygame test processes intermittently failed natively during unrelated fixtures. A large combined run also exceeded its 170-second budget. Split runs passed. Full release hardening, long-term balance and multi-season freight behavior remain unverified.

## Fast Gate follow-up

The first Fast Gate found two test fixtures that assumed the retired shortcuts or omitted keyboard state. The input check now asserts that both keys do nothing in the world and that commands still charge exactly once. The indoor refresh check now supplies modifier state and covers Ctrl press and release after testing idle and movement redraws. The affected group of 138 tests passed locally with one optional skip. The downstream UI and terrain groups passed with optional graphics skips. This follow-up changes tests and notes only. The installed Windows binary remains at 217c688f58eaaaa0b93aca4efcbb48d050d5e6b5. Its 2,195 archived files matched the export, and launcher Continue, opening Skills, and save verification passed on a copy.
