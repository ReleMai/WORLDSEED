# Conversations and lantern light

[Play the 16-second street scene](../evidence/afterglow/market-street.mp4) · [Open this update in the gallery](../Gallery/afterglow.md) · [All updates](../Gallery/README.md)

## A conversation on the road

![Three townspeople discuss the ferry](../evidence/afterglow/voices-close.gif)

Read from top to bottom. New lines slide in below the previous speaker. Markers on the bubbles match the people in the street. Names appear only after an introduction. If someone leaves sight, their bubble goes away. Reduced motion displays the finished stack immediately.

[Watch the full HUD](../evidence/afterglow/voices.gif) or compare the [open](../evidence/afterglow/conversation.png) and [closed](../evidence/afterglow/hidden-log.png) log. Click the arrow on the log’s right edge or drag it left. The remaining handle brings back the same tab. Hiding the log frees the ground underneath for clicks and keeps the message history. The choice lasts for the current session.

## What the pickaxe improves

![Steel and iron mining ratings in a workshop chest](../evidence/afterglow/pickaxe.png)

The Precise trait adds 26 percentage points to tool power. On this particular steel pick, the combined multiplier is 161%. The base mining power of 6 becomes 9.66, which rounds to **10**. The equipped iron pick rates **4**. Mining checks the rounded rating against requirements and extra-yield thresholds. The additional six points do not promise six extra ore or a fixed reduction in work time.

## One street through the day

![Fog lifting, roofs casting moving shadows and a lantern lighting the road](../evidence/afterglow/sundial.gif)

[06:50 fog](../evidence/afterglow/0650-fog.png) · [08:05 clear](../evidence/afterglow/0805-sun.png) · [12:00](../evidence/afterglow/1200-noon.png) · [16:32](../evidence/afterglow/1632-evening.png) · [21:00](../evidence/afterglow/2100-lantern.png)

The screenshots were read from the GPU before the display swap. The silent movie uses a prepared game street, three scripted lines, a clearing fog front and accelerated clock samples. The lamp follows the settlement’s existing 18:00–06:00 schedule. Morning light follows seasonal sunrise. Still, humid mornings and damp ground can produce low mist. Rain, snow and wind suppress the extra layer. Existing weather fog remains independent.

### Rendering and verification

The presentation clock blends the previous and current Blood ray endpoints over one game minute. A pause freezes the blend and a large time jump resets it. Every intermediate projection uses current admitted ground. Each roof wing uses the facade artist’s footprint, with soft edges towards the ridge. An R8 GPU mask takes the strongest shadow per pixel so overlapping roofs cannot dim the same sun twice. The mask is allocated on demand and released on resize. Projected heights are estimates in a 2.5D scene. Lamp glow uses the glass position and the existing five-by-five street light stencil.

On the RTX 4060 Ti at 1280×720, 70 changing-clock redraws took 12.34 ms median and 13.26 ms p95. Ninety intermediate frames with 20 moving projections took 3.70 ms median and 4.58 ms p95. These timings describe the prepared scene with a GPU finish after each frame.

Compilation and the targeted menu, equipment, speech, navigation and OpenGL checks passed. The combined navigation run reached its time limit, so test classes were run in bounded groups. Windows WGL exercised the shader tests that normally request EGL. No save schema, geography, sight authority or item-balance rules changed. The full release suite and a long soak remain outside this presentation check.

### Adding the next playtest

Keep each update’s media together under `docs/evidence/<update>/`. Reconcile vault edits first. Add a title or captions to `tools/update_media_gallery.py` when helpful. Run `python tools/update_media_gallery.py --write`, review the pages, then run the same command without `--write` to check them. Sync the changed gallery notes, original files and handoff together. Links and embeds reference the original attachments.
