# Display and pointer handoff

## Player controls

New profiles start in **Fullscreen** at the primary monitor's desktop resolution. Open **Options** on the title screen or **Options → Settings** in play. Use the title arrows to step through choices or select an in-game setting to cycle it. Display changes take effect immediately.

- **Fullscreen** uses SDL fullscreen and lists modes reported by the display driver up to the desktop size.
- **Windowed fullscreen** keeps the desktop mode and uses a borderless window. A smaller resolution sets the internal rendering area while preserving the desktop aspect ratio.
- **Windowed** opens a resizable window. Auto uses 80% of the desktop, subject to room for the menus.
- **GUI scale** ranges from 75% to 200%. The effective scale respects the 800 × 520 menu layout where available and the 3840 × 2160 internal framebuffer budget. Title artwork and controls fit the current viewport together. Camera zoom remains independently adjustable within the existing visible-cell budget.
- **Cursor size** offers 36, 48 and 60 pixels. The default is 48. A system pointer is used when SDL cannot install a colour cursor.

Display preferences live in the existing local `saves/display.json` file. The keys `mode`, `resolution`, `gui_scale` and `cursor` are optional. Invalid or obsolete modes fall back to compatible settings on startup. The explicit GPU argument `--size 1280x720` opens a diagnostic window without applying saved display geometry. Smoke and prepared-scene commands retain their prior dimensions. No gameplay save migration, world generation, RNG or progression changes are involved.

## Implementation

The previous menu path hid the native pointer, painted a software needle every 80 ms and restored a saved rectangle. Static and retained screens could miss that repaint. The window now owns a single supersampled native cursor with a tip hotspot. Hover changes button styling without swapping cursors. Generic menu rows and common buttons share the title's brass-edged shape.

`ui/display_settings.py` owns the native viewport, mode selection and input conversion. A live switch uses the existing SDL window so GPU resources stay bound to one OpenGL context. World and UI rendering use logical pixels. The final viewport scales to native pixels and the event adapter transforms pointer coordinates before hit testing, including relative motion. At 100% both paths avoid resampling. At other scales the software backend resamples the composed frame, which can cost more on large displays. GPU inspection overlays use the same viewport transform. In-game display changes refresh the retained world with a pure draw callback that bypasses autosave.

## Verification and limits

- Run bounded tests for `tests.test_release_display`, `tests.test_dev21_mouse_ui`, `tests.test_presentation_style`, `tests.test_title_screen`, `tests.test_rc14_pygame_behavior`, `tests.test_gl_ui_surface`, `tests.test_gpu_hud` and `tests.test_ui_rc2`.
- Run `tests.test_gpu_main_game` on an OpenGL 3.3 host. Its scale regression projects physical clicks onto the Journal control at different scales and checks the world fingerprint and window count.
- The Windows smoke used a hidden WGL window on an RTX 4060 Ti and scratch preferences. It exercised 2560 × 1440 native fullscreen, borderless and resizable window transitions, 1600 × 900 and 1280 × 720 window sizes and 90%, 100% and 125% scales. The software backend also passed a Windows resize and pointer smoke. Native cursor movement is outside the captured framebuffer.
- Multi-monitor migration, refresh-rate changes and live user Alt-Tab behavior remain manual checks. These are targeted checks, separate from full release validation.
