# One wheel-speed gauge

2 January 2027 · [Play the update](../Updates/2027-01-02-Pottery.md) · [Watch the throw](../Gallery/throwing.md) · [Earlier workshop handoff](2027-01-02-throwing.md)

The [moving band revision](2027-01-02-moving-band.md) replaces the fixed targets and updates the timing checks below.

This revision follows `581f6f83` on main. It changes the pottery wheel and the potter’s advice. The kiln, Impressions, field of view and save format stay the same.

## Playing a piece

The wheel starts at 36 rpm. Tap **Q** to slow it or **E** to speed it up. The initial step is 2 rpm and holding adds 24 rpm per second in the same direction. Speed stays within 0–100 rpm. A stopped wheel cannot shape clay. Release the mouse to lift the rib and stop the drag.

The highlighted target follows the tool. Aim within 5 rpm of the displayed foot, wall or rim speed. A letter beside the rib suggests a correction. Revisit an orange diamond in the green band to steady that ring. The shape, previous strain and digs still contribute to the finish. The player can lift after working at least 13 of the 25 rings.

## Implementation

- The modal wheel handles key presses and releases alongside pointer movement. Held keys ignore repeated key-down events. Restarting or changing forms clears the grip and key state. Other screens retain their usual shortcuts.
- The Blood function `ws_pull_v2` and Python reference compute resistance once per throw. At Pottery 0 the wheel loses 1.3 rpm per ring entered and 4 rpm per second under pressure. At Pottery 9 and above it loses only 1 rpm per second under pressure. Crossing a ring costs the same even when several crossings arrive in one mouse event.
- The controller tracks thousandths of an rpm. Each contact records the displayed whole rpm and the correct rib angle and moisture for that ring. The existing lift command replays those contacts. Opening, drawing and cancelling do not spend clay or advance the world. Existing DLLs without the new export fall back to Python.

## Input comparison

Both scripted passes began at the ideal foot speed and followed the same target profile, stepping one ring every 200 ms. The second pass checked speed every 25 ms and used Q or E when it drifted by at least 3 rpm. The table gives medians across all eleven forms.

| Pottery | Steady rings with initial speed only | Steady rings with Q and E | Finish with initial speed only | Finish with Q and E | Key presses during pull |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 3 | 25 | 61 | 80 | 12 |
| 4 | 9 | 25 | 74 | 84 | 8 |
| 10 | 19 | 25 | 88 | 91 | 2 |

In the separate [Petal Vase recording](../evidence/throwing/speed.mp4), the first pass left one orange mark. Retracing it gave 25 steady rings, 83% shape accuracy and a finish of 74. Lifting advanced the clock from 08:00 to 08:15 and committed that finish. The 1440 × 900 recording used scripted keyboard and pointer events in a disposable Potter save at 24 frames per second. All 526 frames decoded. The Gallery and Updates pages share the video and three new stills.

## Development checks

Compilation, 45 targeted Python tests, a repeat of 29 pottery cases against the new native build, seven Blood tests and a one-seed 120-day full-policy smoke simulation passed. All 143 form and skill combinations matched the Python reference. The checks used the documented [processor exclusion](../research/PROCESSOR_ISOLATION.md).

The median settings call took 1.49 µs including native binding overhead and 0.12 µs in Python. Warm input-to-render time on the RTX 4060 Ti measured 5.60 ms median and 9.65 ms at the 95th percentile, excluding capture, encoding and frame pacing. Input timing was scripted. Human difficulty and release packaging remain untested.
