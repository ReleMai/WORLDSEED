"""Bundle the live item catalog and its original PNGs for offline sprite review."""
from __future__ import annotations

from base64 import b64encode
from collections import defaultdict
import csv
from html import escape
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from worldseed.content.item_catalog import ITEM_SUBCATEGORY_LABELS, ITEM_TYPE_LABELS, ordered_items


ITEMS = ROOT / 'worldseed/data/items.json'
SPRITES = ROOT / 'worldseed/assets/sprites/items'
OLD_INDEX = ROOT / 'docs/evidence/gear-review/index.csv'
ITEM_INDEX = Path(__file__).with_name('redesign_codes.csv')
OUTPUT = ROOT / 'docs/evidence/armory/redesign.html'
TEMPLATE = Path(__file__).with_name('redesign_checklist.html')
EQUIPMENT = ('armor', 'shield', 'weapon', 'tool', 'ammo')


def source(asset):
    return 'data:image/png;base64,' + b64encode((SPRITES / f'{asset}.png').read_bytes()).decode('ascii')


def catalog():
    """Keep published references stable when an item sorts ahead of older items."""
    codes = {}
    for index in (OLD_INDEX, ITEM_INDEX):
        with index.open(encoding='utf-8-sig', newline='') as stream:
            codes.update((row['Item ID'], row['Code']) for row in csv.DictReader(stream))
    number = max(int(code[1:]) for code in codes.values() if code.startswith('I'))
    groups = defaultdict(lambda: defaultdict(list))
    used = set()
    for item in ordered_items(json.loads(ITEMS.read_text(encoding='utf-8'))):
        key = item['id']
        if key not in codes:
            number += 1
            codes[key] = f'I{number:03d}'
        code = codes[key]
        if code in used or item['sprite_tag'] != item['asset']:
            raise ValueError(f'Check sprite identity and reference for {key}')
        used.add(code)
        category = item['category']
        if category == 'armor' and item.get('equip_slot') == 'offhand':
            category = 'shield'
        sub = ITEM_SUBCATEGORY_LABELS.get((category, item.get('subcategory')), '')
        groups[category][sub].append((code, item))
    return groups


def render():
    groups = catalog()
    titles = dict(ITEM_TYPE_LABELS, shield='Shields')
    parts = []
    for category in dict.fromkeys((*EQUIPMENT, *groups)):
        if category not in groups:
            continue
        title = escape(titles[category])
        parts.append(f'<section data-category="{title}"><header><h2>{title}</h2>'
                     '<span class="subtotal"></span><button></button></header>')
        for subtitle, items in groups[category].items():
            if subtitle:
                parts.append(f'<div class="subgroup"><header><h3>{escape(subtitle)}</h3>'
                             '<span class="subtotal"></span><button></button></header>')
            parts.append('<div class="cards">')
            for code, item in items:
                key, name = escape(item['id']), escape(item['name'])
                png = source(item['asset'])
                parts.append(f'<label title="{key}"><input type="checkbox" value="{key}">'
                             f'<code>{escape(code)}</code><img loading="lazy" alt="" src="{png}">'
                             f'<span>{name}</span></label>')
            parts.append('</div></div>' if subtitle else '</div>')
        parts.append('</section>')
    return TEMPLATE.read_text(encoding='utf-8').replace('<!--CATALOG-->', '\n'.join(parts))


def build(path=OUTPUT):
    page = render().encode('utf-8')
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(page)
    # A single entry with a fixed timestamp makes repeated builds reproducible.
    with ZipFile(path.with_suffix('.zip'), 'w') as archive:
        archive.writestr(ZipInfo(path.name), page, compress_type=ZIP_DEFLATED)


if __name__ == '__main__':
    build()
