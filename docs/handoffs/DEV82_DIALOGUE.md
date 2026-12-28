# Dev82 caravan conversations

## Player interaction

Click an admitted wagon or crew member to speak to its named leader. The world context menu and Enter → Interact reach the same conversation. Distant clicks require confirming a visible approach. Movement and loss of sight can end an exchange. The graphical window stays open after a sale and shows a receipt with updated balances. The terminal returns the receipt to the world log.

The leader answers questions about cargo, patron, directions and local conditions. Asking for directions records approximate testimony for the charter endpoints and current stops. This preserves better charts and grants no terrain, visits or unrelated roads. Asking about a named sponsor grants a name without a personal introduction. A council-backed leader reports treasury funding. Stock, local prices, current purse and wagon capacity limit each order. Players can choose every affordable whole quantity and review its effect on both purses and the pack before confirming.

## Contracts

- `app.py`, `ui/scene_targets.py` and `ui/pygame_terminal.py` connect admitted silhouettes to a revalidated caravan identity. The GPU checks clipping, opacity and drawing order. Software rendering uses the visible actor’s foot.
- `ui/caravan_exchange.py` and `ui/caravan_window.py` retain menu routes, selection and paging. The portrait and world sprite share the leader’s appearance. Empty and unaffordable offers have an explicit way back.
- `AskCaravanCommand(actor, uid, topic)` runs through `sim/engine.py` and `systems/caravan_questions.py`. Visibility, reach, actor and outdoor checks run again before testimony. `CaravanTradeCommand` remains the only transfer path. Queries use current prepared roads and visible parties.
- No schema or random-domain changes. Existing place reports, discovered routes and known names store newly acquired information. Conversation pages, receipts and pointer targets remain temporary.

## Checks

`tests/test_dev82_dialogue.py` exercises privacy, directions and save round trips, stale commands, precise hit testing, narrow layouts, navigation, arbitrary quantities and repeated purchases and sales. `tests/test_ui_rc2.py` covers left clicks through opaque, transparent and clipped wagon pixels. A native OpenGL check positioned the player beside a stopped caravan on a disposable copy of Ironmarch. A wagon hit opened Bryn Flint’s dialogue. Asking for directions revealed Ashmere. One hide changed hands for 56 copper. The player went from 200 to 144 copper, the caravan from 400 to 456 and its load from 36 to 35. This was a targeted interaction check, with time and position staged on the copy.
