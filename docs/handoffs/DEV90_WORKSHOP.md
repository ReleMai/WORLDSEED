# Dev90 · Workshop origin

Select **New World → Workshop**. The fourth card changes with the map seed. The review screen shows the assigned trade and equipped work clothes. The text wizard offers the same start. Right-click the workstation to use it or open Crafting at spawn. **Examine building → Housing → Work** shows the trade, station, starting tool, local faction reputation and average trust among introduced members of each represented civic league.

| Map seed | Profession | Tested location | Station | First job |
|---|---|---|---|---|
| mint | Carpenter | Mistreach, capital | Sawbench | Wooden storage box |
| workshop | Fisherman | Oakford, village | Smoke rack | Smoke fresh fish |
| copper | Blacksmith | Ironmarch, capital | Hooded forge | Iron bloom |
| oak | Alchemist | Redmere, capital | Herbalist table | Apothecary tonic |
| wheat | Farmer | Silvergate, hamlet | Millstone | Flour |

## Generation and ownership

- `app.py` selects from the existing settlement candidates and rechecks rank after watershed preparation. `Simulation` invokes `workshop_start.begin` only on a new Workshop start. `workshop.trade.v1` selects the trade, `workshop.town.v1` picks a preferred town class and `workshop.neighbours.v1` orders introductions independently of NPC iteration.
- `workshop_home` checks prepared roads within 56 cells of the market, four rotations and up to five cells of setback. It rejects planned parcels, roads, blocked ground and unsafe exits. The starter shop is a paid-up modular homestead on vacant ground with a normal owned door. It has one workstation, one bed and one empty private chest. Existing residents retain their homes, assignments, stores and workstations.
- If all local frontage is occupied, startup tries up to three viable town sites in total. Each retry discards the previous incomplete world. Only a newly reserved file can be cleaned up on failure. Exhaustion asks for another seed.
- The household starts with leather vest and leggings, a pair of walking boots, a knife, food, water, 30 copper, trade tools and supplies for one job. Crafting starts at least at 3 and the associated skill at least at 4. Eight common recipes plus seven or eight trade recipes use the normal knowledge and discovery systems.
- At least three quarters of living named locals are introduced, including an adult from each represented league when available. Trust starts at 11 for acquaintances, 16 for league contacts and 22 for fellow practitioners. The local faction starts at +12. Guild standing follows those members’ actual relationships. No additional population, production, hourly tasks, reputation ledger or save fields were added. Existing characters receive no retroactive grant.

## Checks and limits

- `tests.test_dev90_workshop` covers deterministic choice, introductions, legal placement in all rotations, working equipment, chest transfers, station routing, actual crafting after SQLite reload, retries and save isolation. `tests.test_ui_rc2.GraphicalStartupNavigationTests` covers clicking the card, keyboard selection and back navigation.
- Bounded groups passed 31 Workshop, title, night and modular home checks, 50 housing, survival, HUD and workstation checks, and 13 additional input and navigation checks. Real worlds for all five seeds above plus `12345` passed first crafting, walking out and returning, save reload and `tools/verify_save.py`. Checked both small and large setup previews, plus native OpenGL interiors and streets.
- One supplemental combined UI process stopped with a native fault during a legacy navigation fixture's terrain generation. The affected navigation group passed in isolation. This is targeted validation. The Windows screenshot utility also leaves a GL error after readback, while the actual drawing and compositing checks returned no errors.
- A forced refusal of Oakford selected a real second village, Mistwatch. An initial long process exited during immediate reload, though the save verified and launched separately. After explicitly collecting the rejected world between attempts, the same trial passed end to end in 79.6 seconds including reload, first job, exit and re-entry. The original native failure was intermittent and its cause remains unconfirmed.
