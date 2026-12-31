# Health panel

## Player flow

Health has four pages with PixelLab icons from the shared care sheet. External Wounds keeps the same clinical illustration under the cursor. Hovering outlines a body region. Internal Wounds shows bone and organ injuries. Nutrition includes the seven-day breakdown and opens Meal history. Illness & Recovery shows active infections, symptoms, immunity count, exposure and the actual conditions that prevent healing during rest. The full character record stays out of Health. Use **Treat illness** on a carried herbal tonic in Inventory.

Right-click a mark on the body, a wounded region row or the selected wound's detail strip. A row initially targets its most urgent wound. Select the region and use the arrows or wheel to inspect additional wounds. The chart displays up to three marks per region. Paging exposes every underlying record, including overlapping marks. Press Enter on a displayed injury to open care, then use Up, Down and Enter. Escape backs out one level and preserves the selected injury.

The menu lists only supplies that can help this wound and are currently carried. It says **No viable actions** when none are available. Bandages can dress an untreated cut or slash with remaining severity even after bleeding has stopped. Soap and splints retain the existing wound cleaning and fracture rules.

## Implementation

- `ui/health_pages.py` draws the tabs, summary metrics, diet and recovery panels using `ui/guild_art.py`. The body diagrams remain the existing character-specific plates.
- `ui/body_chart.py` and `presentation/injury_marks.py` share mark positions, priorities and a stable inspection pose. `ui/health_chart.py` associates displayed targets with live records. `ui/pygame_terminal.py` handles contextual clicks only for these targets.
- `ui/character_sheet.py` pushes a transient wound action route on the existing navigation stack. Inventory and wound identity are checked again at selection. A reordered wound resolves to its new index. A removed or replaced wound cancels the action. The existing `TreatWoundCommand` and combat system own stock consumption, time and consequences. Eligibility is shared in `systems/trauma.py`. Named NPC first aid uses this rule too and still spends each actor's own supplies. The text Health menu in `ui/health_menu.py` also drops its dedicated tonic action.
- No new save fields, migrations, world versions or RNG namespaces. Reads scale with the player's records and local rest conditions. Character wounds already have a cap of 80. The popup stores only transient references. The shared art loader bounds its cached surfaces.

## Verification

`tests/test_health_panel.py` covers SDL right-click events, treatment spending, missing stock, reordered and replaced records, hidden wounds, keyboard access, nested Escape, stable hover, illness paging and observational rendering at 640×480 and 1920×1080. The bounded SDL run passed 60 tests across this module and the Dev74 trauma, Dev78 windows, Dev83 character, Dev85 illustration, Dev87 rendering, Dev88 gear and RC14 Pygame behavior suites.

The visual check used a prepared test character with simulated wounds and infections under the SDL dummy driver. A physical mouse and live GPU playthrough remain a separate release check. No user save is needed.
