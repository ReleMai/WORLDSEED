# Dev79 · Naked and Afraid

## Opening

Select **New World → Game mode → Naked and Afraid** using a scene card or the arrow controls. The terminal setup offers the same choice. Character creation previews a plain base layer without a tunic option. The survivor starts alone at 22:00 with empty equipment and inventory, a minor blunt injury and two night creatures approaching from the direction named in the event log. Movement advances the encounter. Break sight and get away before sunrise.

## Implementation and save behavior

- `app._load_context` selects woodland climate before world preparation. After local ecology and households exist, `night_start.begin` chooses a prepared forest clearing before initial discovery. It checks mature trees, isolation, passability and reachable approaches with an escape route opposite the hunters.
- The search examines up to 512 survey sites and 17 rings inside one active ecology cell. If no legal site exists, creation reports that another seed is needed. No terrain, tree or road is fabricated.
- The new `night-opening-flank` hash chooses a side. Existing `player-collision` wound resolution and `night_visitors.update` handle the injury, pursuit, sunrise and subsequent nights. Normal visitor rolls retain the `night-visitors` namespace.
- Existing `player_origin` stores `naked_and_afraid`. Wounds, creatures, inventory and `last_monster_night` use existing save fields. Reloading skips the opening. No schema or geography version changed.

## Targeted checks

- 43 tests passed across `test_dev79_night`, graphical startup navigation in `test_ui_rc2`, `test_title_screen`, `test_dev75_fieldcraft` and `test_wilderness_start`. Compilation passed. Checked three menu sizes, card fallback and loading with a single clock sample.
- All 300 climate probes found candidate woodland. Ten additional reduced-radius worlds passed creation, reload and movement checks. The combined run reached its deadline after nine, so the tenth ran separately.
- Full opening on seed `moon` prepared 289 chunks. At (−416, 357) there were seven trees within five tiles and no villagers within 32. The survivor reloaded at 116/118 HP with both hunters active. Eight eastward steps ended pursuit without further injury. The opening and escape saves passed `verify_save.py`. Ordinary wilderness on the same seed reloaded at 08:00 with full health and no hunters.
