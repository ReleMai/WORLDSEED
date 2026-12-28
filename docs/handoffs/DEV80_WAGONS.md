# Dev80 roadside trade and caravan art

## Playing

Right-click a visible caravan member or wagon and choose the caravan action. A nearby train also appears in Enter → Interact. The leader shows known endpoints, escort size, cargo capacity and purses. Choose a direction of trade, an item and a quantity, then confirm the copper total. Escape returns to the previous row. The live window can lose contact when the train moves.

## Ownership and rendering

- `systems.caravan_trade` supplies current, discovery-filtered views, quotes and transfers. `sim.commands.CaravanTradeCommand` binds the leader's train ID, item, quantity, direction and quoted unit price. The engine rejects non-player and indoor requests. The exchange handler checks the current offer and transfers physical inventory and money.
- `ui.caravan_exchange` uses the shared navigation stack and paged widget. `ui.caravan_window` uses the existing floating frame. Browsing creates no trades, plans or discoveries.
- `presentation.caravan_art` projects the admitted road cells. Each team uses an ox, an axle and a tail cell. Porters and guards follow the carts. Their outfits are visual identifiers. They share a shipment's ledger and do not own duplicate loot or independent character records.
- `presentation.wagon_art` projects the cart, wheels, cargo and canvas in eight directions. The gameplay renderers use the same models and gait clock. The GPU captures current cells only and applies existing contact shadows, sight clipping and pointer targeting.
- No additional save fields, generation versions or random streams. A stable `caravan-livery` digest selects colors and features. Art caches hold at most 160 surfaces and 384 crew looks. Rendering consumes the remaining local actor budget.

## Checks and limits

`tests.test_dev80_wagons` covers both entry points, copper and goods conservation, stale commands, live contact loss, narrow paging, one-level Escape, partial sight, curved paths, actor caps and all art directions. Targeted scene, animation, navigation and context regressions passed. A copied capital save was sampled at its gateway and market using staged observer positions and clock values. An OpenGL purchase moved one hide and 56 copper. These spot checks do not replay a whole trip or replace release validation.

A train is a projection of one economic shipment. Crew cannot be recruited or fought individually. Only the visible contiguous portion behind a visible leader appears. Further transport behavior belongs to the freight and physical road systems.
