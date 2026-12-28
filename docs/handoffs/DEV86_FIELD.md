# Dev86 · A place to call home

[Building and furnishing](DEV86_DESIGN.md) · [Settlement interiors](DEV86_ROOMS.md) · [Surrender and intervention](DEV86_RESPONSES.md)

## Field controls

The stance bar now has Normal, Sneak and Aggro. Sneak combines quiet steps and reduced visibility with the existing observer overlay and theft actions. Movement uses 66% of the usual pace. The internal stalk key remains valid for saves and commands. Old crouch state loads as Sneak, including the stealth flag. No additional key binding, schema, geography or random domain was introduced.

Click Build outside to plan a house, or inside your own home to install a fixture. The native placement overlay shows the rotated footprint, door, actual block reason and connection between rooms. Right-click cancels. Site stakes, foundations, frames and roofs use only visible cells of the pending order, including extensions. Completed shell clicks go through the existing building route with the stable home ID. Large cabin exteriors are painted in local sections.

## Rendering

The ground-floor camera holds steady when the house fits. Oversized wings scroll. Observation and drawing share bounded caches keyed by geometry, lighting and sight. The renderer coalesces adjacent floor patches within the same room, material and lighting band. The exact sight scissors and furniture hit regions remain independent of cosmetic feathering. Repeated frames retain the static remembered exterior while the camera and observation stay the same. A matte drawn from remembered yard material fills one-tile notches between eaves without querying hidden terrain.

At 1280 × 720 on a GeForce RTX 4060 Ti, a 90-frame repeated movement test in a copy of Ashstead's outskirt camp measured 119.65 ms median and 224.17 ms p95 before these changes. The original geometry measured 24.78 ms median and 30.34 ms p95 after the changes. The refitted camp measured 27.79 ms median and 39.46 ms p95. These timings include a movement update and a native redraw. They exclude startup and vary with system load. High-refresh play and extended sessions in very large houses remain unmeasured.

## Verification

Targeted development validation includes compilation, simulated input, inventory and geometry checks, SQLite reloads, disposable save verification and native GPU captures. The combined UI sweep reached the 180-second limit while setting up unrelated inventory navigation. Focused stance, HUD, mouse and GPU routing checks were run separately. The regression cases in `tests/test_dev86_field.py` cover stance migration, exact floor coverage, large room visibility, detached segment stages, cabin pointer admission and integer cursor coordinates. See the linked notes for simulation boundaries and migration exceptions. The final combined check ran 237 tests with 235 passes and two optional EGL skips. Windows native rendering was tested with WGL. This is a development build. Full release and long-world testing remain separate.

The Linux village check exposed duplicate NPC posture scaling and an outdated expectation of a separate GPU texture per half metre. Ordinary human recognition now applies Sneak once, preserving hood, skill and fence effects. Wildlife still uses the lower movement noise and concealment profile. The floor regression checks actual half-metre painting samples, exact three-metre UV alignment, clip containment and threshold lighting. All 126 village, cover, stance, encounter and floor checks in the corrective run passed.

The former four-button graphics assertion now checks all three stance commands and display names at three viewport sizes, including cached icon reuse. The local HUD and GPU suite ran 88 tests with six optional EGL skips. Native launcher Continue loaded an isolated Ashstead checkpoint and the saved copy passed verification.
