# Tavern evenings and competing guests

Follow-up to [Tavern voyages](TAVERN_VOYAGES.md). Applies to prepared inns with a real keeper inside. See [village starts and staffing](DECKS_AND_TAVERNS.md).

## How to play

Visit the common room from 15:00 to 21:30. Watch residents approach the door, take places, talk, buy ale and play dice. Listen for the winning roll, speak to a familiar guest, or inspect someone in sight. The keeper reports how many other guests have rooms. Get there before 17:00 to book before evening bids start. A quote only holds until someone buys that stock or room. Use your rented bed upstairs. Checkout is at 10:00.

## Rules and authority

- `systems/tavern_visits.py` offers evenings only to adults in personal or leisure time. Urgent needs, reservations, chores with cargo, paid work, locks, closed doors and lack of reachable seating can prevent a visit. An hourly decision considers up to eight places per staffed floor. Walks expire after an hour. A visit lasts up to 135 minutes. The existing NPC tick owns movement on streets, through public entrances, to seats, along stairs and out again.
- `systems/tavern_rounds.py` settles one batch per occupied common room every half hour of game time. The current keeper and the actual barrel must be present for an ale sale. Shortages leave tables dry. Refills remove at most six portions from existing town stock. Real meal grades and household accounts follow consumption. Patrons protect five copper, and households reporting food shortage skip discretionary spending.
- Companions in the same room within 6.5 metres of walking distance on the coordinate grid improve familiarity, trust and affection. Two willing gamblers risk the smaller of their stakes, up to four copper. One d6 each, ties return the stake, and any payout moves from the loser to the winner. Spoken lines pass through normal hearing rules.
- Each paid ale adds 70 minutes of intoxication. A second mug after half an hour produces 110. At 105 or above the keeper refuses another drink. Drinking increases fatigue, willingness to gamble and the appeal of staying overnight. The effect decays with game time including offline elapsed time.
- From 17:00 a tired, intoxicated or distant guest can bid on one room. Larger budgets choose first, then stable identity breaks ties. Everyone pays the posted rate. `systems/taverns.py` shares the player and NPC bedroom inventory, protects residents, and splits room and drink payments between the keeper and town. Guests walk upstairs and recover at their bed. They normally leave from 06:00, retaining access until 10:00. No night is charged again at midnight.

## Integration and persistence

- Blood `ws_industry_v1` mode 6 and Python `Industry.tavern(count, rows)` convert nine integers per patron into drink, resulting intoxication, room budget, dice stake and social relief. The same Python settlement code applies both planners to real property, goods and cash. No worker is required on the Python path.
- `LivingWorldState.tavern_guests` is an optional NPC-to-lease map. The existing player lease remains separate. Old saves default to no NPC guests. A maximum of 256 NPC leases are retained, and dead or expired occupants are pruned hourly. The shared save verifier rejects missing rooms, bad dates, unknown guests and duplicate occupancy. The existing task dictionaries persist the visit timer, next round and sleep interval. Bounded NPC memories retain the visit and sobriety deadline.
- RNG namespaces are `inn-evening`, `inn-round` and `inn-dice`. No rendering or inspection path begins an activity. No settlement plan, item, production, or save schema version is introduced by the evening logic.
- Limits include local named adults, presence-dependent trade, abstract dice rolls and a single-night NPC stay. The player can observe dice games but cannot wager. There is no guarantee of ale in a town without production or imports. Guests do not wake to extend reservations automatically.

## Verification

- `tests.test_tavern_life` covers public entrances, minors and locks, stock and copper conservation, real stairs and beds, sobriety, household costs, social ties, occupancy conflicts in both directions, invalid saves, and observation without mutation. With the Windows DLL installed it verifies 7,776 boundary rows plus two real rounds and compares the complete resulting state.
- In the initial integration trace on an isolated copy of a v22 capital from 08:00 to 20:00, twelve one-hour waits produced 24 visits, four paid mugs from finite supplies, nine settled dice games and seven paid NPC stays. At 20:00 six guests were asleep and one was on the stairs. The room register passed validation. Python, isolated Blood industry mode and the full live Blood adapters all matched the complete gameplay authority digest `133e25c42ba554790e5e1d2e775868af073547ebca900f27e34cd50ea864267f`. All 19 tavern batches and one materials batch verified without fallback. This measures simulation correctness for that trace. It provides no rendering or sustained frame-rate result.

- On the later joint edits a separate run saved five active leases at 17:00. All five survived the SQLite checkpoint and reload. `tools/verify_save.py` reported integrity OK. From two identical copies of that checkpoint, three one-hour waits ended with 25 visits, seven paid rooms, three mugs and four settled dice games. Python and live Blood both reached `4b32fca5a6644680e7d155d8fa64e5820368f30f1065d1e512f482790138bfeb`, with 11 of 11 tavern batches verified and zero errors or fallback. The two traces test backend parity within each recording. They do not establish identical outcomes across different builds or between uninterrupted and reloaded sessions.

To reproduce the focused development checks on Windows, use the optional newly built DLL for the Blood matrix. A missing DLL skips only the native checks.

```powershell
py -3.14 -u tools/run_ci_check.py --name tavern-life --timeout 140 -- py -3.14 -u -m unittest -v tests.test_tavern_life tests.test_taverns tests.test_dev87_crowds tests.test_dev90_chat tests.test_blood_spatial.WalkBatchTests.test_native_street_respects_lru_and_live_changes
```

The city trace used fresh copies of the same generated checkpoint opened with `tools.market_fixture.load_market` and disabled offline elapsed time. Use `WaitCommand(sim.player_id, 60)` twelve times, then `tools.market_trace.authority(sim)`. Wrap a second copy in `tools.blood_terrain.play.live_simulation(sim, verify=True)`. Compare against the first digest for that particular checkpoint. The combined run hit a 165-second limit, so each comparison ran separately under the same limit. The actual city checkpoint belongs in disposable test storage.
