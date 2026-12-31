# Permanent player employment

A town can hire the player as a steward at a staffed workplace. This is one ongoing, hourly post. The player can still take prepaid orders from the [job board](WORKPLACE_HIRING.md) and travel between shifts.

## Taking a job

1. Introduce yourself to the workplace foreman. Ask about work in conversation, or stand within two tiles of the visible workplace entrance or open work surface and use **Enter → Interact → Job board**.
2. Select **Permanent steward post** to review the rate. Signing requires a current foreman and enough town money for an hour.
3. Return to that address and choose **Enter → Interact → My permanent job** outside. Inside, use **Enter → My permanent job** on the ground floor. The job board also leads to the same page.
4. Start a one-hour shift between 08:00 and 16:00 inclusive. The post shows the next duty, wages, paid hours today, seniority and earnings. Six paid hours per day are available across all employers.
5. To leave, choose **Resign** and confirm. A new appointment starts at junior grade. The daily limit still counts earlier shifts.

Travel, sleeping and offline time earn no wages. The player keeps the post through staff changes and quiet periods. A closed workplace, lost property or deserted town ends the post. A successor starts without a job. The appointment grants no extra keys or storage rights.

## What the town gets

The steward tackles a real local need. The first eligible row wins, checked both when signing in and after the hour of world time. Other workers can clear the backlog during that hour. A new eligible duty can take its place. If the shift is interrupted, no duties remain, or funds run out, the player receives no pay. No completed service is applied without pay.

| Priority | Duty | Effect |
| --- | --- | --- |
| 1 | Sort market freight | A market clears two units of outstanding handling work from the same queue as local workers. |
| 2 | Prepare a workshop | A working operator gains one hour towards a shorter fixture reservation, subject to the existing daily cap. A pending unused preparation blocks another. The recipe still consumes its own materials. |
| 3 | Cover a tired worker | A crew member who worked today and is present at the site recovers 12 points of rest need if it reached 16. |
| 4 | Clean the workplace | Adds one point to town sanitation up to 100. Disease simulation continues to adjust it with crowding, wealth and soap. |

The starting wage is the foreman's occupational daily base divided by eight and rounded up to whole copper. Completing 12 hours adds one copper to subsequent hourly wages. Completing 36 hours adds another. The town pays the player's pack directly and records a `player_wage` transaction. A 42-hour trial at a 1c starting rate pays 78c and takes 78c from the town. The appointment neither consumes a resident production seat nor produces a second batch.

## Implementation and save contract

- `worldseed/systems/player_employment.py` validates sign-up, in-person attendance, funding, settlement and resignation. `PlayerJobCommand` routes these through the existing command clock. `ui/workplace_board.py` previews the result without changing simulation state.
- `ws_industry_v1` mode 3 in `tools/blood_terrain/industry.blood` selects the duty, hourly wage, grade and refusal code. Blood-enabled play binds it through `industry_batches`. `worldseed/systems/industry.py` supplies the reference for previews, fallback and verification. Python owns the world, inventory, transaction, history and save mutations.
- The optional `LivingWorldState.player_employment` record holds the stable property ID and town, title, hire minute, opening rate, total hours and pay, today's attendance and last shift end. After leaving a post, only same-day attendance survives until the day changes. Older saves load an empty record. The verifier checks address references, time bounds, counters and cumulative wages. No save schema, geography or RNG change is required.
- Review uses constant-time property, town and already prepared structure lookups. Only interacting with a board or reporting in needs a local crew query. No per-day employment journal or offline shift replay is stored. Hiring, raises and departures use bounded world history. Wages share the existing market transaction history.

## Verification

`tests.test_player_employment` compares 1,500 combinations of schedule, attendance, seniority, funds and duty inputs with the native DLL. A separate 60-minute paid command compares the complete serialized world state and carried inventory across Python and Blood. The matrix and both command decisions matched with zero errors or fallbacks. Tests also cover indoor and exterior navigation, cancellation, late payment failure, attendance across employers, exhaustion, workshop assistance, freight handling, active save round-trip and missing old fields.

A synthetic logging camp appointment survived an 08:00–09:00 paid hour and passed `tools/verify_save.py` on the saved SQLite database. Original player saves were untouched. The trials establish behavior for these cases. They do not establish long-run labor balance, manual game feel or frame rate.

## Current boundary

Permanent work currently offers one general steward role with flexible attendance. A future specialist contract for a named profession should reserve an existing crew seat and substitute its physical output for the corresponding aggregate batch. The present service role leaves those seats with residents.
