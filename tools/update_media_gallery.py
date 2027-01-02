"""Build Obsidian gallery notes referencing the original playtest media."""
import argparse
from pathlib import Path
from urllib.parse import quote

DOCS = Path(__file__).resolve().parents[1] / 'docs'
TITLES = {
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
        lines = ['# '+name, '[All updates](README.md)']
        counts = []
        for suffix, label in TYPES.items():
            media = [p for p in assets if p.suffix.lower()==suffix]
            counts.append(len(media))
            if not media:
                continue
            lines.append('## '+label)
            for p in media:
                caption = CAPTIONS.get(p.as_posix(),title(p.stem))
                url = '../evidence/'+quote(p.as_posix())
                if suffix=='.mp4':
                    lines += [f'[{caption} · MP4]({url})', f'![[evidence/{p.as_posix()}]]']
                else:
                    lines += [f'### {caption}', f'![{caption}]({url})']
        pages[page] = '\n\n'.join(lines)+'\n'
        summaries.append(f'| [{name}]({quote(page)}) | '+ ' | '.join(map(str,counts))+' |')
    index = ['# WORLDSEED gallery', '',
             'Open an update to browse its clips and stills. Each preview uses the original file in the update folder.', '',
             '[Project notes](../README.md) · [Watch the trailer](../evidence/trailer/worldseed.mp4)', '',
             '| Update | Films | GIFs | Images |', '| --- | ---: | ---: | ---: |']
    pages['README.md'] = '\n'.join(index+summaries)+'\n'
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
