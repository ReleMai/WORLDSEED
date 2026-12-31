# Merchant decks and rescue voyages

## Playing a voyage

Stand within three cells of a working quay. Choose **Enter → Interact → Merchant ship → Board**. Right-clicking the actual pier also offers its gangways. Ships accept passengers in port, including during loading and unloading. A cart must be unhitched first.

Walk with the ordinary movement controls. The helm is at the bow. Pass the mast on either side. The bunks are to port, and the freight hatch is aft on the same side. Right-click the deck or use **Enter → Interact** to open its duties. The ship log displays the actual freight manifest and crew health. Crew names respect discovery and introductions.

| Duty | Physical requirement | Effect |
| --- | --- | --- |
| Wait for a watch | On board | Advance to the next hourly sailing check |
| Take the helm | Reach the wheel while underway | Spend the rest of the watch steering, add up to three helm points and cover an unfit watch |
| Patch the hull | Reach the hatch with two wood and one plant cordage | Spend 15 minutes to restore 25 hull points, capped at 80 |
| Tend a sailor | Reach the bunks with one herbal tonic | Spend 10 minutes treating the most wounded living crew member under 50 HP |
| Signal for a rescue | Disabled at sea without assigned relief | Ask the home port to mobilize a vessel immediately |
| Disembark | Return aft to the gangway in port | Land on a checked, dry and unoccupied cell |

A closed passage or dangerous weather can delay either ship. A ship underway follows its commercial charter. The player's position aboard is continuous, with collision, floor drops and ordinary discovery. Sailing skill affects progress along the surveyed lane. The player cannot steer off that lane. The ship log is available everywhere on deck.

## Simulation and authority

- `systems/ocean_trade.py` advances watches. Gales of intensity 90 and above damage crewed freight hulls. A hull at 20 or less, or a ship with no healthy hand, can request assistance. Daily dispatch checks casualties before ordinary commercial charters. A player can also signal from the casualty.
- `systems/sea_rescue.py` reserves at most one response per casualty. It reuses an eligible idle home hull or commissions one from local shipbuilding inputs. Money, labor, actual crew, the fleet cap, departure weather and a real return lane all constrain a launch. A newly commissioned hull at a materialized port requires 60 minutes of yard work, and its crew must reach the quay. Sailors use existing household, provision and wage records.
- The response sails out to the disabled ship's position and tows it back along the same lane. Tow drag includes the casualty's damage and load. Storm intensity 55 holds the approach and 45 holds a tow. An aborted export refunds escrow and returns the exact graded goods. A paid cargo already bound for the home port settles with its buyer through ordinary unloading. Neither path creates replacement goods.
- Blood market mode `RESCUE` (13) calculates integer passage work and a hold flag in batches. `systems/regional_markets.py` carries the Python reference. The worker bridge in `tools/blood_terrain/markets.py` validates shape and bounds. Python owns the relationships between ships, real crew, player actions, docking, inventory, payment, history and travel.
- `systems/ship_deck.py` owns the hull layout, duty checks and disembarkation. `ShipCommand` uses normal command and wait processing. `ui/ship_deck.py`, `ui/town_accounts.py` and the interior renderers present those records. The deck projects signed crew at duty positions from their existing aboard tasks. `presentation/deck_art.py` supplies cached water, mast and wheel artwork. No new RNG namespace or terrain version is needed.

## Saves and limits

`MerchantShip` adds optional `rescue_for`, `towing`, `rescues` and `helm_until` fields with empty or zero defaults. A visited hull owns a single standard interior keyed by its ship ID. This keeps player presence, exploration and loose piles in existing save tables. The validator checks the deck binding and rejects orphaned, repeated or cross-lane rescue links. No schema migration is required. Physical ports and signed crews use settlement plan v21 or later. Older geography stays pinned.

Active voyages use hourly ticks. Relief dispatch uses the existing bounded fleet (128 world, three per home) and at most one new response per home in a dispatch pass. There is no separate rescue journal to grow. No ocean chunks are prepared for sailing or display. First arrival at a distant port can pause while its actual region is prepared. An obstructed landing leaves the player aboard. Without sufficient crew, stock, a usable lane or an available ship, assistance may have to wait.

## Verification

The focused suite covered 133 deck, rescue, crew, harbor, fleet, ocean, GPU, pointer and interior tests. New cases cover command reach, retained navigation and escape, collision, deck save round trip, safe landing, crew rendering, repair costs, storm holds, disabled crews, damaged hulls, malformed links, outbound refunds and paid return settlement. A no-DLL run passed the eight Python cases with one optional native test skipped. The native rescue kernel matched Python on 9,072 boundary rows and through a full simulated rescue with repeated time-boundary calls.

Disposable v21 checkpoints exercised these additional cases.

1. A real working quay loaded 19 flour and signed three sailors. The player boarded, walked and waited until sea passage, then saved and reloaded aboard. Seven authority hashes matched between Python and verified Blood.
2. The same checkpoint was copied with hull condition set to 15 for a controlled casualty. A signal at minute 780 commissioned a working two-person relief vessel. It cleared the yard by 900, attached the tow by 960 and arrived home by 1080. The player stepped off at (-1079, 633). Seven authority hashes matched, with all 13 market batches verified, 30 sailor rows, three rescue rows, no fallbacks and no errors.
3. A second copy was advanced to one unit short of its foreign destination to isolate arrival. The next normal watch reached Ashridge. Its actual pier at (-1922, 314) remained the player location after save and reload.
4. `tools/verify_save.py` accepted the at-sea, rescued and foreign-landing checkpoints.

These checks exercise prepared GPU commands at 1920×1080. They do not measure sustained frame rate or cover a manually played full-length crossing. The next useful playtest is a long natural voyage through changing weather with a fresh foreign-port activation.
