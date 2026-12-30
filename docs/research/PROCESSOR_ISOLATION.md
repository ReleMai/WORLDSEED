# Windows crash isolation on the test desktop

[Simulation research](BLOOD_RESEARCH.md) · [Earlier failures](PYTHON_CRASHES.md) · [Individual outcomes](../evidence/blood/premises.json)

**A standalone calculation failed without importing WORLDSEED, Blood or any third-party libraries.** Treat this desktop's unrestricted results as suspect until it is stable. The failure can produce an incorrect answer without an exception. Preserve known-good backups and use disposable test worlds for diagnosis.

## What we isolated

The failing property suite stopped during repeated settlement construction on CPython 3.13.5, including an interpreter fatal error while converting a dataclass into a dictionary. CPython 3.14.2 also exited in the same test when isolated from installed packages. Other runs failed at different instructions, including the four-direction loop in the road planner. Replacing recursive serialization of flat piece records with direct scalar copies reduced unnecessary work. Subsequent exits elsewhere rule that change out as a general fix.

[check_python_routes.py](../../tools/check_python_routes.py) imports only Python's heap queue and interpreter modules. It independently checks every distance on 128 uniform 128 × 128 grids against the exact Manhattan cost. The test runs in a new isolated process with site packages disabled. All queues contain four-integer entries. One run reported an iterator in arithmetic. Another reported two values where four were queued. Other outcomes included access violations and a wrong grid on iteration seven. A wrong grid counts as a failure even if the interpreter continues.

| Scheduling on this one Windows host | CPython 3.13.5 | CPython 3.14.2 |
| --- | ---: | ---: |
| Grid, logical processor 12 only | 1 of 4 passed | 0 of 4 passed |
| Grid, other single logical processors | 33 of 33 passed | 15 of 15 passed |
| Isolated 17-test property suite, only processor 12 excluded | 2 of 2 passed | 2 of 2 passed |

The first sweep covered all 28 logical processors on 3.13 and ten on 3.14. Three follow-up rounds used indices 10, 12 and 13 on each interpreter. These counts include the sweep and follow-ups. The two unrestricted grid controls produced one failure on 3.13 and one pass on 3.14. Test order, load and core scheduling may affect how often this occurs. Each version also passed a four-season replay on a private plan 19 copy with and without development checks. A successful long replay cannot clear an intermittent failure.

## Practical implications

A repeatable association with one logical processor substantially changes the investigation. This is not enough to identify a faulty component or establish that every packaged exit had the same cause. Processor numbering is specific to this host. No firmware, voltages, Windows policy, power plan, system affinity or installed game changed.

The test system reported a Core i7-14700K and ASUS Z790 GAMING WIFI7 firmware 1656. Intel recommends default settings and current firmware including microcode 0x12F or later for this processor family. [Intel guidance](https://www.intel.com/content/www/us/en/support/articles/000102331/processors.html) The board vendor lists firmware 1656 in April 2024 and documents 0x12F in version 1820 dated May 2025. [ASUS board history](https://www.asus.com/motherboards-components/motherboards/others/z790-gaming-wifi7/helpdesk_bios?model2Name=Z790-GAMING-WIFI7) These are grounds for a vendor stability review. The installed BIOS date alone cannot establish the running microcode or diagnose the defect.

## Reproduction and temporary workaround

Run from the checkout in a disposable PowerShell console. These commands use isolated Python and close each test process. The example omits logical processor 12 on this desktop only. A child inherits the mask from its launch shell. The original mask is restored on exit. Keep valuable saves closed.

```powershell
$session = [System.Diagnostics.Process]::GetCurrentProcess()
$original = $session.ProcessorAffinity
try {
    $session.ProcessorAffinity = [IntPtr]($original.ToInt64() -band (-bnot [long]4096))
    python -u tools/run_ci_check.py --name grid --timeout 42 -- py -3.13 -I -S -B -X faulthandler tools/check_python_routes.py
    if ($LASTEXITCODE) { throw "Grid check failed" }
    python -u tools/run_ci_check.py --name properties --timeout 100 -- py -3.13 -I -S -B -X faulthandler tools/check_python_startup.py --properties
    if ($LASTEXITCODE) { throw "Property check failed" }
} finally {
    $session.ProcessorAffinity = $original
}
```

The local optional preview shortcut uses the same exclusion for a new launch. Its check mode passed 128 grids. With the same exclusion, a fresh Python 3.14 world also matched the preview through generation, movement, a wait, saving, Python reload and continued play. Normal game launchers do not apply this setting. The local shortcut is excluded from Git because the processor number is specific to this machine. After a stability review, repeat the unrestricted grid and property checks, verify fresh saves across multiple sessions and compare a second machine before using unrestricted timings for release decisions.
