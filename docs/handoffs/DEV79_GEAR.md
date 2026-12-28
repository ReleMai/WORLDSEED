# Dev79 · Fitted equipment

## Rendering

The character rig fits all 34 core wearables and shields and all 26 weapons the player can ready to the male and female models in eight directions. `character_head`, `character_tailoring`, `character_shields` and `character_weapons` draw from the projected joints. Sleeves, knee bands and bracers turn with the limbs. Shields show straps on the reverse. Long items rise during a crouch to preserve foot contact. Five additional non-weapon tools issued to named workers have fitted idle art.

`CharacterLook.base_layer`, `custom_look` and `character_surface` support the Naked and Afraid origin. Empty slots show a plain undershirt, shorts and bare feet. Other origins retain their chosen tunic. The creation preview, Pack, HUD and game use the same appearance. Work actions temporarily replace held implements on the presentation copy.

## Authority and limits

Equipment and readied weapon IDs remain authoritative. The base layer confers no items or protection. No persistence, migration, RNG, collision or combat changes. The existing actor caches remain bounded and shield faces use a 96-entry cache. Large shields can obscure parts of a limb. Modded weapons outside the catalog retain the generic item-art fallback.

## Checks

- `tests/test_dev79_gear.py` checks catalog coverage, 1,920 individual fits across both body and base styles, 960 swaps with other compatible slots filled, 512 crouch frames, worker tools and real equip, ready, clear and unequip commands.
- The bounded Python 3.13 integration run passed 96 tests covering gear, character models, animation, night start, inventory, NPC equipment, shields and interiors. Compilation and copied-save verification passed.
- Inspected the 60-item catalog and movement sheets. On Windows OpenGL, a disposable Ravenhaven copy showed the full armor, shield and sword in the scene and HUD. Removing them restored the exact original actor texture. Integrated build and release validation remain separate.
