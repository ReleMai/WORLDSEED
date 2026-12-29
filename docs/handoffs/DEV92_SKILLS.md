# Dev92 · Skills and Attributes

## Player navigation

The exterior and interior HUD now have separate Skills and Attributes controls. Inventory still includes Gear. The controls share the existing router and the help window lists both. Both destinations also appear in World Console under Local surroundings.

- Skills opens a two-page index under six top tabs. Combat, Crafting, Materials, Outdoors, Hearth and Society arrange all 145 existing disciplines by subject. Picking a name jumps directly to its chapter. Each tab retains its position during the visit.
- Left and Right switch tabs from the index. Up and Down select entries and Enter opens the selected one. Short windows have additional index spreads accessible through Previous, Next, the wheel or Page Up and Page Down.
- In a chapter, turn pages with the corner links, Left and Right, the wheel or Page Up and Page Down. Long notes use their own paging links, Up and Down or brackets. Reduced motion skips the page turn. The index footer also opens the practice log and learned vocabulary.
- Escape cancels a pending drill, returns from a chapter to its index, or leaves the index. The wax seal closes the book. Beginner practice still requires a second confirmation before dispatching PracticeSkillCommand.
- Attributes has a separate brass chart with the equipped player, current scores, base scores, training progress, roll effects and linked skills. Click a spoke or a row, or use arrows to change the selected attribute. Longer detail pages support mouse paging and Page Up and Page Down.

## Implementation

The two entry points are worldseed.ui.skill_journal.show and worldseed.ui.attribute_sheet.show. The new skill_pages module maps the original skill keys into a pair of facing sections for each index. skill_binding draws and caches one textured spread per terminal. The optional 270 ms turn holds one previous spread and bends narrow strips of each face around the gutter. Animation runs on the existing event loop. Direct jumps skip it. The Attributes HUD icon is a new 128 × 128 transparent brass and enamel figure drawn procedurally at four times the target resolution.

Both views use NavigationStack and were checked for read-only behavior. No new simulation values, RNG domains, save fields or gameplay rules. UI grain is fixed and visual only. New skills in a new domain should be assigned a section in skill_pages and included in the reachability test. Text terminals use the existing menu and text reader widgets.

## Validation

68 focused tests passed across Dev91 and Dev92 skills, GPU HUD and art, field interfaces, navigation, interior buttons and mouse input. An earlier broader group reached its 60-second limit while repeatedly initializing test worlds. The last active layout case passed independently. The final extra World Console regression also passed in the seven-test Dev92 skills module. These were targeted checks.

On disposable copies of a previous save the native OpenGL build accepted actual SDL pointer events through both HUD buttons. The check opened Swords from the Combat index, turned to Axes, returned, opened Carpentry and inspected Dexterity on the separate character chart. Captures were taken at 1280 × 720 and 2560 × 1369. Automated reachability covers all chapters at 640 × 480 and 1600 × 900.
