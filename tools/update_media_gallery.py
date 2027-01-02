"""Build Obsidian gallery notes referencing the original playtest media."""
import argparse
import json
from datetime import date
from pathlib import Path
from urllib.parse import quote

DOCS = Path(__file__).resolve().parents[1] / 'docs'
NOTES = json.loads(Path(__file__).with_name("update_media_notes.json").read_text(encoding="utf8"))
FEATURES = {
    "winter/1-loading.png": ("A survey under the northern lights",
        "The cartographers are still negotiating with the hills.",
        "The game draws a compass while it waits for the terrain worker. Once the map arrives, small hatching marks, waves and trees distinguish terrain. This test village sits on a remarkably flat meadow."),
    "winter/2-sheet.png": ("Well fed, poorly washed",
        "Click the portrait to find out what is helping or hurting. Mara won a fight and lost an argument with a bar of soap.",
        "The sheet lists sources, remaining minutes and capped Vigor and Charm. The first release reads current needs and remembers short events. [Read the design study](../research/MOODLETS.md) or [browse 540 conditions](../research/MOODLET_ATLAS.md)."),
    "winter/3-ties.png": ("Ask Tomas first",
        "Tomas likes you. That still leaves a few things to ask about.",
        "Each relationship uses ten pips and a signed value. Personal answers unlock journal fields separately. A greeting alone leaves the details blank."),
    "winter/4-theft.png": ("A quiet withdrawal",
        "Drag a real item slowly past the clutter into the green strip. The cutlery has strong opinions about sudden movement.",
        "The pull speed sets a clatter risk. A home amplifies that risk. Hearing draws attention, while identification and the charge go through the existing crime checks."),
    "winter/5-music.png": ("A smaller orchestra",
        "Open Music below the clock to browse tracks or let the music play while the game is minimized.",
        "The player reads the active track length from the mixer, exposes previous, pause and next, and saves the volume and background setting. Three original church pieces join the score."),
    "winter/6-badges.png": ("Guilds and their marks",
        "Even the bakers have a banner. Nobody wants to cross a guild with that much dough.",
        "Eighteen motifs each have twelve variants. A stable faction identity and archetype select a cell in the 12 × 18 sheet. Each cell measures 40 × 44 pixels."),
}
TITLES = {
    'winter': 'First Light · A day in the life of Mara',
    'gatehouse': 'The night watch and the inn',
    'hearthlight': 'Hearthlight and night hunters',
    'night-watch': 'Home after dark',
    'afterglow': 'Street conversations and lantern light',
    'daylight': 'Gathering and the town watch',
    'pickups': 'Crafting and loot notifications',
    'trailer': 'A Day in the Wilds',
    'wanderer-contact': 'Combat, fishing and workshop contact',
    'wanderer-playtest': 'Wanderer gameplay',
    'gpu-playtest-recovery': 'Windows GPU playtest',
    'w4-landscape': 'Landscape studies',
    'indoor-darkzone': 'Interiors and visibility',
    'indoor-shadow-pass2': 'Interior shadows',
    'skydive2': 'Second Skydive playtest',
    'blood': 'Freight and trade',
    'dev69': 'Dev69 · Rivers and wilderness',
    'dev70': 'Dev70 · Workshops',
    'dev71': 'Dev71 · Sun and water',
    'dev72': 'Dev72 · Weather and exposure',
    'dev73': 'Dev73 · Surveying',
    'dev75': 'Dev75 · The notice board',
}
# The first capture run read the preceding frame after the display swap.
CAPTIONS = {
    'gatehouse/watch.mp4': 'The Rime Tusk at the door · game capture with a post-mixed soundtrack',
    'gatehouse/watch.gif': 'Two neighbors take shelter while the watch fights',
    'gatehouse/deeds.png': 'Residence offers and the village plan',
    'gatehouse/rooms.png': 'Upstairs rooms, price and length of stay',
    'gatehouse/menus.png': 'Menu review sheet and route index',
    'gatehouse/furniture.png': 'Fixtures, workstations, yards and storage',
    'gatehouse/inn.png': 'After dark in the kitchen',
    'gatehouse/scenarios.png': 'Five starting situations and five workshops',
    'gatehouse/setup.png': 'Selecting a village start',
    'gatehouse/training.png': 'A weaver with points to redistribute',
    'gatehouse/work.png': 'Forging a shield with the clock visible',
    'hearthlight/nightfall.mp4': 'The returning resident, torch run, campfire, loom and night hunters',
    'hearthlight/windows.gif': 'Window light, moving shadows and a door closing',
    'hearthlight/sprint.gif': 'Sprinting through the village with a hand torch',
    'hearthlight/monsters.gif': 'Ash Hound, Briar Wight, Rime Tusk and Lantern Widow',
    'hearthlight/fire.gif': 'Fuel, fading embers and relighting with wood',
    'hearthlight/weave.gif': 'Weaving cloth at a working loom',
    'hearthlight/hunters.png': 'Frost-blue and green eyes in the clearing',
    'night-watch/watch.mp4': 'A resident comes home and the watch passes',
    'night-watch/arrival.gif': 'A light in the windows',
    'night-watch/torch.gif': 'The passing torch and the campfire',
    'night-watch/empty.png': 'Before the resident arrives',
    'night-watch/street.png': 'After the resident enters',
    'night-watch/0805.png': '08:05 · Morning roof shadows',
    'night-watch/1632.png': '16:32 · Afternoon roof shadows',
    'daylight/village485.png': '08:15',
    'daylight/village720.png': '08:05',
    'daylight/village992.png': '12:00',
    'daylight/village1260.png': '16:32',
    'afterglow/0650-fog.png': '06:50 · Morning fog',
    'afterglow/0805-sun.png': '08:05 · Clear morning',
    'afterglow/1200-noon.png': '12:00 · Noon',
    'afterglow/1632-evening.png': '16:32 · Late afternoon',
    'afterglow/2100-lantern.png': '21:00 · Lantern light',
    'afterglow/sundial.gif': 'Morning mist through nightfall',
    'afterglow/voices.gif': 'Speech and sliding event log',
    'afterglow/voices-close.gif': 'Conversation close-up',
}
TYPES = {'.mp4': 'Films', '.gif': 'Animations', '.png': 'Screenshots and artwork'}


def title(value):
    return value.replace('-', ' ').replace('_', ' ').capitalize()


def gallery(folder):
    summaries, pages = [], {}
    for group in sorted(folder.iterdir()):
        if not group.is_dir():
            continue
        assets = sorted(p.relative_to(folder) for p in group.rglob('*')
                        if p.suffix.lower() in TYPES and p.is_file())
        if not assets:
            continue
        name = TITLES.get(group.name, title(group.name))
        page = group.name+'.md'
        when,short,technical = NOTES[group.name]
        date.fromisoformat(when)
        lines = ['# '+name, when+'   ·   [All updates](README.md)']
        first = True
        counts = []
        for suffix, label in TYPES.items():
            media = [p for p in assets if p.suffix.lower()==suffix]
            counts.append(len(media))
            if not media:
                continue
            lines.append('## '+label)
            for p in media:
                feature = FEATURES.get(p.as_posix())
                caption = feature[0] if feature else CAPTIONS.get(p.as_posix(),title(p.stem))
                url = '../evidence/'+quote(p.as_posix())
                if suffix=='.mp4':
                    lines += [f'[{caption} · MP4]({url})', f'![[evidence/{p.as_posix()}]]']
                else:
                    lines += [f'### {caption}', f'![{caption}]({url})']
                if first or feature:
                    easy, detail = feature[1:] if feature else (short,technical)
                    lines += [easy, '> [!info]- Technical notes\n> '+detail]
                first = False
        pages[page] = '\n\n'.join(lines)+'\n'
        summaries.append((when,group.name=="winter",f'| {when} · [{name}]({quote(page)}) | '+ ' | '.join(map(str,counts))+' |'))
    index = ['# WORLDSEED gallery', '',
             '[![First Light](../evidence/winter/1-loading.png)](winter.md)', '',
             '**[First Light](winter.md)**   ·   A day with Mara, from a good breakfast to a questionable visit to the market.', '',
             'Open an update for clips and stills. Expand technical notes for implementation details. Archive dates use the latest recorded media change for each update.', '',
             '[Project notes](../README.md) · [Watch the trailer](../evidence/trailer/worldseed.mp4)', '',
             '| Update | Films | GIFs | Images |', '| --- | ---: | ---: | ---: |']
    pages['README.md'] = '\n'.join(index+[row for _,_,row in sorted(summaries,reverse=True)])+'\n'
    return pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Refresh generated pages after reconciling vault edits')
    args = parser.parse_args()
    root = DOCS/'Gallery'
    pages = gallery(DOCS/'evidence')
    if args.write:
        root.mkdir(exist_ok=True)
    for page, content in pages.items():
        path = root/page
        if path.exists() and path.read_text(encoding='utf8') == content:
            continue
        if not args.write:
            raise SystemExit(f'Gallery needs refresh at {path}')
        path.write_text(content, encoding='utf8')
    print(f'Gallery verified for {len(pages)-1} updates')


if __name__ == '__main__':
    main()
