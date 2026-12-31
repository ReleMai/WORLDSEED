# Workplace hiring

## Play

Stand within two tiles of a visible workplace entrance or open stall. Use Enter → Interact → Job board, or right-click the workplace and choose the board. A staffed location names its foreman once introduced. Ask them about work to see the same notice. Known foremen can post paid requests for missing inputs and working tools. Claim a request at the board or in person, then deliver the actual goods in conversation. The Journal retains the order, deadline and payment.

Residents fill local crew positions. The player takes supply contracts with prepaid rewards. Local wages depend on completed hours, skill and available funds. Empty premises can recruit residents before a foreman is available. Shortages of materials, workers, capacity or coin can leave a board empty.

Supply contracts retain their original prepaid terms and leave the player free to travel. Foremen also offer a separate [[PLAYER_EMPLOYMENT|permanent steward post]] with hourly wages for attendance and local service. Resident production seats still go to NPCs. A production opening can disappear when another worker fills the seat or demand changes.

## What changed

New arrivals without a matching trade could remain unemployed indefinitely. Even if hired for market or workshop assistance, their occupation still produced a leisure timetable. The Python schedule and the Blood timetable cache now distinguish employment from an unassigned profession. Conversation and people lists show the current paid role. Ending the contract restores the regular schedule.

`systems/workplace_hiring.py` derives boards from active physical plans, property capacity, condition and actual local workers. The most skilled eligible employee leads each crew, with age and stable ID breaking ties. The sign is a contextual action on the existing entrance or open workplace, with no new footprint or building authority.

After the incumbent allocation, `EconomySystem._bind_representative_labor` offers unused funded public crew positions to eligible local adults before aggregate production. Applicants from households in hardship have priority. The existing `ws_industry_v1` career choice considers available seats, shortage, experience, family mentors and food pressure. Private materials, station requirements and crew sizes still gate placement. The ordinary representative reservation, exact worker claim, scheduled profession and household payroll own the consequences. Hiring alone moves no goods or money.

Job seekers prefer nearby workers for social meetings. A successful face-to-face meeting with a foreman can assign a trade and workplace against a remaining vacancy. It does not award today's work hours or replay production. Long shifts and follow-up assignments still depend on the ordinary daily review. Distant settlements without an active plan retain aggregate handling.

## Contracts and checks

No new save fields, generation versions or random namespaces. The saved occupation, workplace, workroom, skill, existing 40-entry memory, reservations and commission ledger carry the result. No persistent applicant list. Inputs and the issuer are checked again when claiming work. The foreman still has to be present to receive the delivery.

Run `tests.test_workplace_hiring` and `tests.test_blood_schedule` through the bounded runner. They exercise a walk and paid hour, release, unavailable and reserved workers, physical production exclusion, face-to-face hiring, save round-trip, board navigation, stale proximity, escrow, delivery and optional native differential checks. The reference-village trial deliberately sets all 24 representatives to unemployed and supplies wheat, seed, wood and stone. It compares complete serialized states after allocation on both backends. It measures assignment only. Actual field travel, interrupted shifts and long-term retention need longer gameplay observation.

The allocation trial placed all 24 applicants, including three in wheat fields and three on logging crews. All 19 labor batches and 25 industry batches matched the Python reference with zero fallback or errors. Seven hiring tests and 93 related schedule, employment, commission, chat, industry, labor and village tests passed across focused runs. Combining these suites with the full UI RC2 module exceeded the 180-second limit. UI RC2 passed separately in the integration run.
