# Windows Python investigation

[Research index](BLOOD_RESEARCH.md) · [Replay results](../handoffs/BLOOD_FREIGHT.md) · [Original observations](../handoffs/BLOOD_MARKET_WARDS.md)

**New evidence.** [The standalone grid and processor comparison](PROCESSOR_ISOLATION.md) reproduced incorrect results with no game imports. Read that report first. The earlier observations below are preserved for comparison.

**Open issue.** A clean repeat does not identify the cause of a native process exit. In the earlier Windows runs the Python exception immediately before an exit sometimes described an impossible value. That weakens the case for simply adding a conversion or catching the exception at that line.

| Prior local evidence | Observation | What it establishes |
| --- | --- | --- |
| `ward-economy-0.txt` | Exception 0xC0000374 in a route fixture during geological sampling. Exit 3221226356. | A failure can occur on the route generation path without launching a Blood worker. The stack marks where the process stopped. |
| `ward-v18.txt` | During a capital start a climate interpolation received a code object in place of a number. Access violation 0xC0000005 followed. | This occurrence was in the Python creation path. The call site alone cannot locate a corrupting write. |
| `ward-economy-all.txt` | Exit 3221226505 (0xC0000409) in a longer suite during property storage tests. | A fail-fast exit needs a debugger record to distinguish causes. |
| `ward-foundation-live.txt`, `ward-final-season.txt` | Unexpected iterator types in path cost arithmetic and station selection. | No repeatable source-level invalid value was identified. |
| Windows application events | Earlier packaged WORLDSEED_GPU failures named python313.dll and ucrtbase.dll. No matching fresh python.exe crash event was retrieved for these tests. | The packaged incidents have different contexts. Module names do not establish that they share a cause. |

## Controlled replay

The [isolated check](../../tools/check_python_startup.py) repeats the same gateway, route and materialization test with a new disposable database three times. The process loads the checkout explicitly, disables site packages and user paths, and checks for unexpected Blood, Pygame or ModernGL imports. This still uses CPython's standard native modules including SQLite. No installed game, system setting, driver or player save was changed.

| Interpreter | Isolated | Isolated with development checks |
| --- | ---: | ---: |
| CPython 3.13.5 x64 | 3 of 3 | 3 of 3 |
| CPython 3.14.2 x64 | 3 of 3 | 3 of 3 |

A separate fresh Silverhaven creation on Python 3.14.2 with development checks passed, including 323 planted cells, 87 residents and the layout audit. A fresh Python 3.13 wilderness with seed `worldseed` matched the Blood preview at creation, movement, waiting, saving, Python reload and continued play. Startup diagnostic readings were 39.693 seconds in Python and 9.134 seconds in the hybrid run. This was a single check, with other work active. It cannot establish typical generation time.

One early cross-season live replay raised a scheduled-state or generated-row mismatch despite matching trajectory and final state. Two detailed replays recorded all 71 checkpoints on both the original fixture and the version with staggered departures. Neither reproduced the difference. The comparison now reports the first differing index, operation, minute and state digest. Keep this separate from the native exits.

## Subsequent access violations

During broader checks two Windows processes exited with code 3221225477. These recurrences prevent closing the issue even though the verification runs below succeeded.

| Workload | Last Python frames | Follow-up |
| --- | --- | --- |
| 3.13.5, four seasons on a new capital | After day 30, `professions._station_ids` during `economy._shortage_score`. The first Python arm had not yet launched a worker. | Same closed fixture passed every checkpoint with the test child restricted to logical CPU 20. A separate unpinned run with `-X dev` passed and matched all five checkpoints, including the saved tables. |
| 3.14.2, combined regression | `arrival_landscape.blend` while painting the meal-menu background. | A separate development-mode run of the UI and trade subset passed 38 tests. The broad run repeated with the test child restricted to logical CPU 22 passed all 234 cases. A subsequent ordinary unpinned rerun also passed all 234 cases. |

A third test reported a transient iterator error in settlement-wall neighbors. Both its standalone rerun and the 232-test integration rerun passed. The processor experiment changed only temporary child processes, with no persistent affinity settings. The results do not identify a defective processor, a damaged runtime or any one extension. A repeatable failing input or a native crash dump is still missing. The Python-side failures and their stacks give no basis for treating the isolated Blood DLL as the only suspect.

## Reproduction and next evidence

Run in a checkout with the listed interpreters. Repeat with a fresh process if reproducing an intermittent failure. Each child has its own deadline.

```powershell
foreach ($v in "3.13","3.14") {
    python -u tools/run_ci_check.py --name "isolated-$v" --timeout 120 -- py "-$v" -I -S -B -X faulthandler -u tools/check_python_startup.py
    if ($LASTEXITCODE) { throw "Isolated replay failed" }
    python -u tools/run_ci_check.py --name "development-$v" --timeout 120 -- py "-$v" -I -S -B -X faulthandler -X dev -u tools/check_python_startup.py
    if ($LASTEXITCODE) { throw "Development replay failed" }
}
```

If it recurs, retain the complete stderr, fixture and seed, interpreter build, loaded extension list, failing process and exit code. With local debugging enabled for a disposable test child, capture the native stack and exception parameters at the first fault. Keep crash dumps private. Reproduce in the isolated check, then compare an ordinary Python run and a worker run separately. Do not discard saves or change generation rules based on a transient frame in the stack. A Windows release still needs a clean long regression and native package run.
