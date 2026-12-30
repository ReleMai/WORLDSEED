# Python–Blood river flow experiment

**Keep the playable game on Python.** A warm Blood worker assigned downstream neighbors about 17–18 times faster on the two current-world grids. Across the full planning call the median paired saving was 9.7 ms for one domain and 31.0 ms for four. Starting a fresh worker took 141 ms in this run. It would cost more than either saving for a single call.

The next experiment should profile the terrain and climate calculations inside `_sample_grid`. They took 253 ms and 814 ms on the Python path, about 88–90% of these two planning calls. A faster flow calculation has limited room to improve startup. This experiment measured neither frame rate nor simulation ticks.

## Measurements

Windows 11 x64, i7-14700K, Python 3.14.2, Blood 0.0.27 release build targeting x86-64, WORLDSEED baseline `2282102b4193efbdec8e88fc47ca9a48111c2e89`. Each row excludes one warm-up pair, then alternates order over 12 measured pairs. Each side used a fresh generator and planner. All times are milliseconds.

| Worldgen / hydrology | Grid | Python flow | DLL call | Warm worker flow | Python total | Hybrid total | Median paired saving | Faster totals |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 7 / 1 | 80×80 | 9.464 | 0.081 | 0.667 | 112.22 | 103.33 | 8.11 | 10/12 |
| 8 / 2 | 80×80 | 9.599 | 0.066 | 0.675 | 257.27 | 249.35 | 4.95 | 7/12 |
| 9 / 2 | 80×80 | 9.847 | 0.064 | 0.580 | 282.62 | 273.08 | 9.72 | 11/12 |
| 9 / 2 | 144×144 | 32.335 | 0.189 | 1.755 | 925.37 | 881.43 | 30.98 | 11/12 |

- Standalone cases used `generate(0, 0)`. The joint case used `prepare_window(-1, 0, -1, 0, persist=False)`. The v7 seed was `blood`, all others `worldseed`.
- The DLL column includes the C call and immediate trap check. Warm worker flow includes that call plus packing, both pipe transfers, unpacking and index range checks. Totals include sampling through final domain construction. Setup, worker startup, parity checks and persistence are outside the timers.
- Timing columns are independent medians. Paired saving takes the median of the 12 within-pair differences in total time. Unchanged sampling work varies between runs, which explains why the paired saving can differ from subtracting column medians.
- All 48 measured pairs agreed on every downstream index before slicing and every resulting domain field, including fingerprints. The benchmark checks each warm-up plan with `audit_domain` and `audit_window_seams` and requires stable fingerprints throughout. The current single-domain fingerprint was `d6c5e1a5775fc81b06a0acb75fcce33e60650ec5`.

## Boundary

[The benchmark](../../tools/bench_blood_flow.py) subclasses the existing hydrology planner only inside the tool. Python still samples terrain, fills depressions, calculates flood parents, accumulates runoff and builds domains. [Blood](../../tools/blood_flow/flow.blood) chooses the lowest strictly lower neighbor, breaking ties by original elevation and then row-major index. A flat drains via the Python flood parent. A fixed origin preserves the same global row and column order.

[The worker](../../tools/blood_flow/worker.py) loads the locally built DLL in one child process. The `ws_assign_flow_v1` export accepts two unsigned 64-bit dimensions and four signed 32-bit slices, each with an explicit element count. Grids are limited to 65,536 cells. The parent exchanges detached buffers for one request at a time. Invalid lengths, overflow, worker failure or disagreement abort the benchmark so a fallback cannot inflate the results. The pipe waits five seconds for a reply to become available. The outer runner enforces the overall deadline.

No runtime imports, public gameplay APIs, persistent fields, version changes, RNG namespaces, controls or distribution dependencies were added. There is no live backend switch or production recovery path. This test only covers the Windows x64 build.

## Reproduce on Windows

Use the [Blood 0.0.27 Windows x86-64 ZIP](https://github.com/anomalyco/blood/releases/tag/v0.0.27) with the [Windows build prerequisites](https://github.com/anomalyco/blood/blob/v0.0.27/docs/windows-bootstrap.md). The release is pre-alpha. Verify the ZIP with `Get-FileHash -Algorithm SHA256` before extraction. The archive tested here had SHA-256 `38552892462cdf22eb3e1cf50a91ad9946105e298c2b87b2864ae0acc6eb0051`. Extract it under `.task-work\blood-0.0.27`. This directory and `build` are ignored by Git.

From the repository root in PowerShell, build from the checked-out sources. Only load a DLL you built yourself. The generated header documents the [Blood C interface](https://github.com/anomalyco/blood/blob/v0.0.27/docs/guide/ffi.md).

```powershell
$blood = (Resolve-Path .task-work\blood-0.0.27\bin\blood.exe).Path
$runner = (Resolve-Path tools\run_ci_check.py).Path
$env:BLOOD_OFFLINE = '1'
$env:BLOOD_CPU = 'x86-64'
$out = (New-Item -Force -ItemType Directory build\blood-flow).FullName
Copy-Item tools\blood_flow\*.blood -Destination $out
Push-Location -LiteralPath $out
try {
    python -u $runner --name blood-test --timeout 60 -- $blood test
    if ($LASTEXITCODE) { throw 'Blood tests failed' }
    python -u $runner --name blood-build --timeout 60 -- $blood build ws_flow --release --emit cdylib --emit-header ws_flow.h -o ws_flow.dll
    if ($LASTEXITCODE) { throw 'Blood build failed' }
} finally {
    Pop-Location
}
python -u tools/run_ci_check.py --name targeted --timeout 180 -- python -u -m unittest -v tests.test_blood_flow tests.test_rc14_hydrology
python -u tools/run_ci_check.py --name blood-benchmark --timeout 180 -- python -u tools/bench_blood_flow.py --pairs 12 --output logs/blood-flow.json
```

The JSON includes the DLL digest, startup time, individual samples, medians and all fingerprints. Local validation passed Python compilation, Blood check, one Blood test, the release DLL build and 32 Python tests with the DLL present. The two native Python tests skip when the DLL is absent. The remaining tests run without Blood. Full release and cross-platform validation are outside this prototype.
