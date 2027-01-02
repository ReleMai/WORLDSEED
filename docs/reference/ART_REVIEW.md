# The art ballot and the illustrated update log

2027-01-01   ·   [Open the checked ballot](ArtReview.html)   ·   [All original decisions](REDESIGN_CHOICES.md)   ·   [First Light](../Gallery/winter.md)

![Menu contact sheet](../evidence/gatehouse/menus.png)

The original [ballot](../evidence/gatehouse/review.html) and [ID table](../evidence/gatehouse/index.tsv) remain available. The original export contains 188 checked lines. All 158 distinct selections carry over by name and type. The new ballot has 44 screen captures, 211 art entries and 165 additional named routes. A route with no screenshot is labeled as such.

## Make another ballot

1. Run from the repository root on Windows with Pillow and pygame-ce available. Take a PNG from the actual game at each decision point. Keep the interface visible. Use the filename stems in the menu groups near the top of the generator in `tools/art_review.py`, for instance `home.png`, `inventory.png`, `town lots.png` and `trade.png`. Extend the groups to include new screens. The first pass used the local captures in `.task-work/bell/screens`. The HTML embeds its own preview images.
2. Choose a fresh output directory and run the command below. Omit the final option for an empty ballot. The script only reads the export as a table. It never treats its text as commands.
3. Compare the count with the export. Check a selected object at full zoom. The generator checks the fixture catalog and manifests and asks the game for a live frame. It groups matching names and prefers that frame. Rotations, related items and animation frames still have independent uses in the game.
4. Open `review.html` in a browser. Filter, zoom, check the names, then use **Save list**. Browser storage belongs to the current ballot. Preserve both the exported text and the exact `index.tsv` when comparing versions. New artwork can change numbers.
5. Copy the agreed review and supporting notes to the project vault. Keep raw sheets, saves and private captures out of the public playtest folder.

```powershell
python -m tools.art_review .task-work/bell/screens .task-work/next-review --choices "$env:USERPROFILE/Downloads/worldseed-redesign.txt"
```

The generator also writes printable `menus.png`, `furniture.png` and individual fixture previews. When an old-looking sprite appears, check its manifest key, resolved runtime frame, atlas packer and direct directional lookups before retiring it. Export the old files with hashes and verify the archive before removing any source.

## Publish the next illustrated log

![A quiet withdrawal](../evidence/winter/4-theft.png)

*The spoon has requested witness protection.*

Put original footage or a game capture in `docs/evidence/<update>/`. Number stills in reading order. Give the update an ISO calendar date, one plain-language sentence and one engineering note in `tools/update_media_notes.json`. Prefer short, specific captions. Name the situation in the frame and give the player a useful action. Put a small joke in the scene or its caption. Mark staged captures, previews, post-mixed audio and simulations accurately.

Add any per-image descriptions in `FEATURES` in `tools/update_media_gallery.py`. Lead with the image or movie. Put the player description immediately below it and use a collapsed **Technical notes** callout for behavior, constraints and measurements. Keep the source media in one place. The archive dates reflect the most recent Git change to media in each historical group.

Compare the vault notes and attachments with the working tree first. Preserve independent edits, regenerate with `python tools/update_media_gallery.py --write`, then run the command again without `--write` to check it. Mirror the changed files individually, verify their hashes and link the handoff from the [project index](../README.md).
