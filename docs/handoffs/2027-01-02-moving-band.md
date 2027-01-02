# Tracking the moving wheel target

2 January 2027 · [How to play](../Updates/2027-01-02-Pottery.md) · [Gallery](../Gallery/throwing.md) · [Earlier fixed targets](2027-01-02-wheel-speed.md)

Built on `88fbda36`. The wheel keeps one speed gauge, Q to slow down and E to speed up. This first version paused the target when pressure stopped. The [smithing update](2027-01-02-smithing.md) supersedes that behavior. Once shaping starts, only pressure drag stops on release.

## Motion and scoring

The foot, wall and rim still have different base speeds. Each transition eases from the current base, including when the player changes direction partway through a transition. Three overlapping sweeps vary the live target around that base. The timing and starting direction come from the world seed, pattern and starting game minute in the `wheel.speed` namespace. Restarting the same piece in the same minute repeats the motion.

At Pottery 0 the swings can reach 14 rpm on either side of the base. Each skill level reduces their amplitude by four percentage points and lengthens the sweeps. The green window stays at ±5 rpm. Both the band and the marker use fractional speeds for drawing. The score uses the same rounded speeds as the labels.

Each live contact records elapsed milliseconds under pressure alongside the usual five values. The lift command reconstructs the target independently from those inputs. Commands with five values throughout retain the previous rules. Mixed formats and invalid or decreasing times are rejected before spending clay. The world clock, save format, kiln and Impressions are unchanged.

## Difficulty checks

Each scripted pull started at the foot speed and traced a ring every 200 ms. The controller checked the moving target at the intervals shown, pressing Q or E when off by at least 3 rpm. Entries are median steady rings out of 25 across eleven forms. The columns vary how often the controller checked the speed, independent of the rendering rate.

| Pottery | Every 100 ms | Every 200 ms | Every 300 ms | Every 400 ms |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 25 | 24 | 19 | 10 |
| 4 | 25 | 24 | 21 | 19 |
| 10 | 25 | 25 | 22 | 17 |

In a separate comparison with 25 ms checks at Pottery 0, aiming at the old three base speeds produced a median of 14 steady rings. Following the moving band produced 25. These are scripted comparisons. Human playtesting is still needed to judge the difficulty.

## Evidence and validation

The [Spiral Chalice recording](../evidence/throwing/sweep.mp4) uses scripted pointer and key events on a disposable Potter save. The wall target moved from a low of 49.35 rpm to a high of 71.60 rpm. Its largest step during the recorded pull was 0.604 rpm in one frame. The resulting chalice matched the preview with 25 steady rings, 78% profile accuracy and a finish of 70. All 886 frames decoded at 1440 × 900 and 45 fps.

The Blood kernel `ws_wheel_band_v1` matched Python in 57,200 samples across all patterns and Pottery levels 0–12. Median call times were 1.61 µs with native binding overhead and 1.09 µs in Python. An older library uses the Python reference. Warm input-to-render time on the RTX 4060 Ti measured 6.32 ms median and 10.15 ms at the 95th percentile, excluding capture, encoding and frame pacing.

Compilation, 49 targeted tests, a repeat of 33 pottery tests against the rebuilt library, eight Blood tests and a one-seed 120-day full-policy simulation passed. The checks used the documented [processor exclusion](../research/PROCESSOR_ISOLATION.md). This was development validation. No full release suite or executable packaging ran.
