# Indoor sight

The playable GPU view and software fallback now follow the sight lines from the player's precise position to floor patches. Walls and missing floor block sight. Through an open doorway the view widens or narrows as the player moves past the jamb. Light still shades rooms and affects actor detection. The game keeps explored floor data but hides remembered rooms during indoor play. Empty floor clicks use live visibility too.

## Implementation and limits

- `systems/interior_visibility.py` shares floor patches between observation and presentation. It tests the full fan to each patch and refines edges down to 125 mm. Very narrow openings may hide a sliver of visible floor.
- `presentation/gpu_interiors.py`, `ui/gpu_terminal.py` and `ui/interior_view.py` consume this geometry. Rendering and hover are read-only. No save migration, RNG changes or new persistent fields.
- Standard plans use the whole floor up to 4,096 half-metre cells. The live patch cap is 4,096. Oversized modular buildings use a bounded five-by-five area of four-metre bays around the player's current bay.

## Verification

`tests/test_room_sight.py` covers distant corners, doorway angles, closed partitions, pointer filtering and software label and prop visibility. A local automated walk through a copied roadside inn rendered 25 frames at 1920 x 1080 on the RTX 4060 Ti. This is a rendering smoke check. Sustained frame rate was not measured.
