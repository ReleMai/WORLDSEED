# Home after dark

[Watch the nine-second street scene](../evidence/night-watch/watch.mp4) · [Open the update gallery](../Gallery/night-watch.md)

## When someone comes home

Watch the center house. The resident reaches the door at about two seconds. The house on the right is already occupied.

![A resident comes home and the windows light up](../evidence/night-watch/arrival.gif)

Between 18:00 and 06:00 a visible house checks its existing interior occupancy index, including upper floors. A living resident inside turns on the windows. A visitor, an expected return or an empty house leaves them dark. Assigned residents in inns and barracks count too. The exterior receives a single flag. It never opens the room or adds anyone to a household.

Glass follows the drawn panes and dormers. Regional artwork uses coordinates on the trimmed plates. Masks share the facade cache and use only observed cells. Characters walking past the windows obscure the glow. A window lights the glass and surrounding trim. It does not grant sight into a building or add a street light.

## The watch

![A passing torch moves shadows past the player and the fire](../evidence/night-watch/torch.gif)

Each street lantern, watch torch and active fire has its own pool. The torch tracks the animated hand. A small variation in flame position changes the projection while standing still. As the guard passes, look at the player’s feet and the chest below the fire. Another light can fill part of a shadow.

The OpenGL pass uses eight 256×256 single-channel tiles and up to 48 nearby silhouettes per source. It retains the five-by-five visibility and wall checks. In a crowded view the nearest sources take priority after existing dawn effects. Excess fire sprites remain visible. The window layer uses at most 1920×1080 single-channel pixels. These are 2.5D projections of admitted sprites. No change to AI detection, time, save format, weather or world generation.

## Roof corners

[Morning, 08:05](../evidence/night-watch/0805.png) · [Afternoon, 16:32](../evidence/night-watch/1632.png) · [Previous morning](../evidence/afterglow/0805-sun.png)

The rear wall used to extend into the sloping part of the painted roof. It left dark wedges above the eaves. Each wing now starts its ground projection down at the wall, rounds the back corners and tapers toward the ridge. The same Blood sun rays and interpolated game clock drive the movement.

## Playtest and limits

The movie is a silent capture of the Windows GPU game at 1280×720. A temporary village fixture staged the walking paths, occupations and props at 21:00. The resident entered through the normal NPC door command. Every captured frame checked the middle house’s occupancy flag. The two GIFs crop the street from the 225-frame recording. The two daytime stills use the same street with actors repositioned to expose the shadows.

The RTX 4060 Ti reported 99% utilization even with the game closed. In that shared workload, 70 full redraws measured 39.57 ms median and 66.90 ms p95. Ninety intermediate frames measured 36.96 ms median and 71.32 ms p95 with a GPU finish per frame. For the new light maps alone, 12 batches of eight warmed draws with three sources and two homes measured 0.31 ms median CPU submission and 0.018 ms median GPU query time per draw. These isolated numbers exclude scene drawing, composition and display.

Targeted checks cover occupancy, regional masks, visibility, torch anchors, independent GPU shadows, overlapping lights, removal of stale glow, roof geometry, actors, lighting, packaging and gameplay. The shader tests used Windows OpenGL. The full release suite and long simulation soak remain separate.
