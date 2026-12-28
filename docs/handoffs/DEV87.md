# Dev87 · Town life, work queues and performance

## What to try

- In Crafting, add a recipe batch, switch to Salvaging, add Quick recovery and press Run. The window stays open and shows elapsed time. Escape or damage pauses at the next safe boundary. See [orders and warnings](DEV87_QUEUE.md) for precise timing, save rules and controls.
- Walk into the outskirt camp, cross the narrow opening and select the top of the scroll shelves. The street retains its scale while the occupied floor expands. See [rooms](DEV87_INTERIOR.md) for the animation, collision checks, selection and sight limits.
- Watch both doors of the market or archive and follow a worker home. See [town traffic](DEV87_CROWDS.md) for assignment, access and service tests.
- Compare Health with Gear. Both start from the examination illustration. Gear draws fitted clothes, armor and held items over it. The health view keeps injury locations readable. Rear and side doors use overhead landings with animated leaves, steps and trim aligned with each physical threshold.
- Listen at a doorway in a storm. Indoor wind, rain and thunder use filtered variants of the existing effects at 46% of the outdoor gain. Outdoor animal and stream loops stop. The weather sample remains live even though the room is sheltered. Rebuild the three files with `tools/muffle_weather.py`.

[Systems review and prioritized improvements](DEV87_SYSTEMS_REVIEW.md)

## Loading, rendering and authority

- Startup prepares the same watershed envelope. The initial near-field bake covers 49 chunks instead of 289 at default settings. Terrain and resource generation farther out is deferred. Watch first exploration beyond that radius separately. Property access checks use the already bound settlement during bulk synchronization.
- Local strategic-road geometry can be recovered from the optional SQLite table `generated_local_paths`. One replaceable row per region and endpoint pair, keyed by the exact projection, seed and exclusions. Only complete and validated geometry is reused. A missing row, detour or damaged payload triggers the normal search. Individual solves reuse per-cell costs. Live infrastructure and crossing state remain authoritative.
- The GPU renderer submits one geometry upload per pass and draws ranges from it. The room can reuse one unchanged street framebuffer with fresh interior draws. Material sources have a 128 MiB pixel budget and entry bound. Large HUDs compare one prior RGBA frame in 32-row bands, trim unchanged columns and fall back to a full upload beyond eight changed bands. Menu, pointer and size changes invalidate the comparison. No GPU readback or simulation update is needed for comparison.
- New saved queue entries and optional NPC task keys have missing-field defaults. Schema 3 and geography versions are unchanged. No new RNG streams, item definitions or native dependencies.

## Evidence and limits

Windows, Python 3.13, RTX 4060 Ti. Same capital seed and spawn for new games. Single world-setup measurements exclude the launcher and first visible frame. Creating the new capital took 154.18 seconds in Dev86 and 54.84 in Dev87. The copied older save took 7.72 seconds on first preparation and 0.53 on a warm repeat in the same process.

Native 2560 × 1392 runs used copies of the same starting save with offline catch-up suppressed. Six movement warmups, one capture, then 48 alternating movement frames per scene in separate processes. Duration includes input integration, scene preparation, display and frame limiting. The profiler ran afterward.

| Scene | Dev86 median | Dev87 median | Dev86 p95 | Dev87 p95 |
|---|---:|---:|---:|---:|
| Market street | 438.8 ms | 79.3 ms | 478.1 ms | 118.3 ms |
| Covered bazaar | 321.6 ms | 32.8 ms | 360.8 ms | 35.7 ms |

These numbers describe a consecutive comparison under variable desktop load. Presentation wait varied widely. An earlier Dev86 run measured 75.9 and 29.4 ms medians respectively. The paired results show reduced stalls under load, with no evidence for a universal speedup or sustained 60 FPS. CPU costs remain in façade preparation, floor clipping and wall visibility. A city with more active residents or a simultaneous autosave needs a longer trace.

## Research applied

- Ubisoft describes separating nearby full AI from less expensive crowd representations. [GDC talk on AI recycling](https://www.gdcvault.com/play/1022411/massive-crowd-on-assassin-s) WORLDSEED keeps its existing persistent citizens. Expensive door arbitration uses only nearby traffic, and the renderer retains static street memory independently of active characters.
- Factorio's developers describe bounded reuse of earlier searches. [Path Finder Optimisation II](https://www.factorio.com/blog/post/fff-121) Here strategic roads require exact keys so a previously open crossing can never bypass a closure through an approximate match.

## Validation for development

Compileall passed. The combined rendering, route, audio, queue, traffic, UI and native tests ran 115 cases with two skips. Another 26 passed for pre-generation, old geography, property storage and crime. The representative save passed verification. The three linked integration notes detail additional overlapping checks, controlled trials, limits and isolated retries. Earlier grouped Windows runs hit intermittent native errors and a combined UI run reached its deadline. Separate reruns passed. Root cause of the process errors is unresolved. Full release hardening and a long economy soak remain separate.

## Indoor weather follow-up

The live-scene privacy test in the first Fast Gate run caught exterior weather in a room snapshot. LocalSound now reads the same weather service only on the ambient cadence inside a surface building. The original GPU snapshot contract stays intact. The audio regression supplies a storm to an otherwise weatherless indoor view.

The separate building-variant stock check exposed adapters that only implement the original public `owner_for_structure` interface. Both storage and door synchronization select the prepared bulk lookup when available and retain that public fallback. No extra stock authority or change to the regression fixtures.
