from copy import deepcopy
from types import SimpleNamespace
import unittest

from worldseed.app import _inventory_ui_data
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.gear_slots import held_quality
from worldseed.systems.gear_traits import roll_gear, valid_record
from worldseed.systems.state import LivingWorldState
from worldseed.ui.item_inspection import description


class GearTraits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.art = ArtifactSystem(self.state, self.reg, b'gear')

    def make(self, iid, grade, material=None):
        return self.art.create(iid, 'player', 123, grade, material, origin='craft',
                               components_override={'crafting': {'quality_version': 1}})

    def test_plain_stacks_and_commodities_never_earn_titles(self):
        for iid in ('core:iron_sword', 'core:rook_mail', 'core:felling_axe'):
            piece = self.art.ensure_for_owner(iid, 'player', 100)
            self.assertEqual(piece.name, self.reg.items[iid].name)
            self.assertNotIn('gear', piece.components)
        self.assertNotIn('gear', self.make('core:wood', 100).components)
        self.assertEqual(self.make('core:iron_sword', 25).name, 'Iron Sword')

    def test_every_pattern_has_low_and_high_grades_but_only_exceptional_items_get_titles(self):
        for item in self.reg.items.values():
            if item.category not in ('weapon','tool','armor'):
                continue
            low, high = self.make(item.id, 20), self.make(item.id, 100)
            with self.subTest(iid=item.id):
                for x in (low, high):
                    self.assertTrue(valid_record(x.components['gear']))
                self.assertEqual(low.components['gear']['rarity'], 'Common')
                self.assertFalse(low.components['gear']['traits'])
                self.assertIn(' of ', high.name)
                self.assertGreaterEqual(len(high.components['gear']['traits']), 2)
                for field in ('durability_percent', 'value_percent'):
                    self.assertGreater(self.art.describe_effects(high)[field],
                                       self.art.describe_effects(low)[field])

    def test_rare_title_uses_real_affixes_and_survives_transfers(self):
        a = self.make('core:iron_sword', 100, 'core:steel')
        self.assertIn('Steel Sword', a.name)
        self.assertGreater(self.art.damage_percent(a.base_item), 200)
        mark = deepcopy(a.components['gear'])
        self.art.transfer_uid(a.uid, 'chest:1', 135, 'deposit')
        self.art.transfer_uid(a.uid, 'player', 156, 'retrieve')
        roll_gear(a, self.reg.items[a.base_item], b'different', 'body', 'other')
        self.art.wear(a.base_item, 'player', 4, 170)
        self.assertEqual(mark, a.components['gear'])
        restored = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(restored.artifacts[a.uid], a)
        self.assertEqual(validate_sim_state(restored.to_dict()), [])
        broken = restored.to_dict()
        broken['artifacts'][a.uid]['components']['gear']['bonuses']['value_percent'] = 999
        self.assertTrue(any('equipment attributes' in s for s in validate_sim_state(broken)))

    def test_working_tool_and_ui_follow_the_same_held_instance(self):
        iid = 'core:felling_axe'
        bag = Inventory({iid: 1})
        self.state.player_held_tool = iid
        base = held_quality(self.state, bag, self.reg, 'chop')
        self.assertGreater(base, 0)
        a = self.make(iid, 100, 'core:steel')
        self.assertGreater(held_quality(self.state, bag, self.reg, 'chop'), base)
        self.assertEqual(held_quality(self.state, bag, self.reg, 'mine'), 0)
        sim = SimpleNamespace(artifacts=self.art, state=self.state, _command_container=lambda _: None)
        before = deepcopy(self.state.to_dict())
        meta = _inventory_ui_data(self.reg, bag, sim)['items'][iid]
        self.assertEqual(meta['name'], a.name)
        text = str(description(meta, iid))
        self.assertIn(a.components['gear']['rarity'], text)
        for stat, amount in a.components['gear']['traits'].items():
            self.assertIn(f"+{amount}% {stat.removesuffix('_percent')}", text)
        self.assertEqual(before, self.state.to_dict())
