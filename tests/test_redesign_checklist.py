"""The offline review bundle should work without the game or an asset server."""
from base64 import b64decode
from collections import Counter
import csv
from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.build_redesign_checklist import ITEMS, OLD_INDEX, SPRITES, build


class Checklist(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.codes = []
        self.reading_code = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == 'section':
            self.category = fields['data-category']
        elif tag == 'input' and fields['type'] == 'checkbox':
            self.item = fields['value']
        elif tag == 'code':
            self.reading_code = True
        elif tag == 'img':
            self.rows.append((self.item, self.category, fields['src']))

    def handle_data(self, data):
        if self.reading_code:
            self.codes.append((self.item, data))

    def handle_endtag(self, tag):
        if tag == 'code':
            self.reading_code = False


class RedesignChecklistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = json.loads(ITEMS.read_text(encoding='utf-8'))
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'redesign.html'
            build(path)
            with ZipFile(path.with_suffix('.zip')) as archive:
                cls.files = archive.namelist()
                cls.page = archive.read('redesign.html')
            cls.original = path.read_bytes()
        cls.catalog = Checklist()
        cls.catalog.feed(cls.page.decode('utf-8'))

    def test_archive_stands_alone_with_each_original_sprite_once(self):
        self.assertEqual(self.files, ['redesign.html'])
        self.assertTrue(self.page == self.original)
        self.assertEqual(Counter(row[0] for row in self.catalog.rows), Counter(i['id'] for i in self.items))
        by_id = {i['id']: i for i in self.items}
        for key, category, image in self.catalog.rows:
            item = by_id[key]
            self.assertEqual(category == 'Shields', item.get('equip_slot') == 'offhand', key)
            self.assertTrue(image.startswith('data:image/png;base64,'), key)
            expected = (SPRITES / (item['asset'] + '.png')).read_bytes()
            self.assertEqual(b64decode(image.split(',')[1], validate=True), expected, key)

    def test_reference_codes_are_unique_and_keep_the_original_gear_sheet_ids(self):
        refs = dict(self.catalog.codes)
        self.assertEqual(set(refs), {item['id'] for item in self.items})
        self.assertEqual(len(set(refs.values())), len(self.items))
        self.assertEqual(refs['core:bark_lined_forester_hood'], 'I430')
        self.assertEqual(refs['core:egg'], 'I114')
        self.assertEqual(refs['core:marshal_plate'], 'I465')
        with OLD_INDEX.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                self.assertEqual(refs[row['Item ID']], row['Code'])
