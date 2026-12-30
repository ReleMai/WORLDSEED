# Trading at the counter

## Player flow

* Approach a street stall, then use **Trade at market stall**. A known proprietor standing at their own booth within speaking distance opens their private counter. Otherwise the action reaches the public market in the selected settlement. It never withdraws private goods from an unattended stall.
* In **Conversation → Trade**, choose **What can you sell me?** or **Will you buy something?**. The window uses that person's actual stock, available workplace storage and purse. **Browse the public market** remains separate. Indoors, the normal conversation distance, walls and storage reach still apply.
* Town markets, individual traders, wagons and moored skiffs use the same two-pane graphical layout. Click the opposite pane to change sides, then select an item. Public markets retain barter, freight and stealth. Contracts, gifts, books and deeds retain their separate consent or copy-selection rules.
* Type the exact quantity, click the ±1 or ±10 buttons, or choose **Min** or **Max**. The arrows adjust one, Page Up and Page Down adjust ten, and Home and End select the limits. Check the total, then confirm. Backspace edits the amount. An invalid typed value disables confirmation. Escape returns one level. In the terminal, **Enter exact quantity** adds the requested lot to the quoted choices for review.

## Implementation

The old click path discarded the selected stall and looked up the town's first market. A second distance check rejected trades beyond 25 cells from the town center. `systems/market_access.py` now checks the prepared hall destination and each intact booth's surveyed footprint. `sim/engine.py` recognizes a visible booth within two cells during ordinary discovery and validates the same reach for buying, selling and barter. Legacy direct commands at the exact town center remain supported. No opening, hovering or paging operation discovers a town or runs a planner.

`ui/counter_trade.py` supplies `browse_counter` and `choose_quantity` for retained routes. `ui/town_windows.py` draws the two-pane market and quantity controls. `ui/widgets.py` interprets number input only in the editor. The graphical editor has constant row count and checks the live quote time and player position. The controller owns navigation, pricing and command dispatch.

`ConverseCommand` takes optional `amount` (default one) and `container_uid` (default unspecified for legacy callers). Copper is the quoted total. `systems/personal_trade.py` rechecks the current offer, source, needs, stock, funds and total before transferring coins and goods once. Prices account for mixed meal grades and artifact instances in withdrawal order. A bulk deal records one transaction for the entire lot. Gifts remain single items. A line draws from one source at a time, with carried stock preferred before reachable owned fixtures. Another source can become available after a sale.

The change uses existing inventory, property and metadata authorities. It adds no saved fields, migration, random streams, generation version or background scheduler. Discovery uses a fixed local radius. Affordability searches quantities by binary search. The retained editor and quotes are transient. Presentation and these interaction checks remain in Python.

## Verification and follow-up

`tests/test_counter_trade.py` covers a second market far outside the center, visible booth discovery, right-click and conversation routing, mixed-grade private sales, stale prices and sources, insufficient funds, a large terminal order, graphical quantity input, restoring selection on Escape and wagon cargo dispatch. Graphical tests exercise actual Pygame rendering and pointer hit regions at 640 × 480 with SDL dummy drivers. Inspect live GPU input and panel resizing during the next hardware playtest.

The bounded `counter-ce` run passed 203 targeted tests in 75.2 seconds including runner overhead on Python 3.14.2 with pygame-ce 2.5.8. This covered the counter suite, conversations, inventory, markets, trade and barter, theft, wagon orders, meal and artifact quality, commissions, exterior discovery memory and widget input. The same group on the local Python 3.13 installation passed 202 tests. Its older pygame package lacks the `pygame.transform.box_blur` method required by the exterior sight-mask test. Use the pygame-ce environment for graphical checks. Focused compilation and whitespace checks passed.
