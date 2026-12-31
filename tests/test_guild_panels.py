"""Exercise all station skins and the carried medicine path without a display."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from worldseed import app
from worldseed.entities.components import Inventory, Vitals
from worldseed.systems.workshops import WORKSHOP_PROFILES, profile_dict
from worldseed.ui import guild_art
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.trade_signs import SIGNS
from worldseed.ui.widgets import MenuRow


class CarriedMedicineTests(unittest.TestCase):
    def test_illness_action_requires_symptoms_and_consumes_one_tonic(self):
        from tests.test_v100 import V100Tests
        td, db, reg, _, entities, pid, sim = V100Tests().make_sim(b'epi-player')
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        ctx = SimpleNamespace(sim=sim, registry=reg, entities=entities, player_id=pid)
        bag = entities.get(pid, Inventory)
        tonic = 'core:herbal_tonic'
        bag.items.clear()
        bag.add(tonic, 2)
        uid = sim.disease.expose_player("core:red_fever", 0, "test")
        infection = sim.state.infections[uid]

        def use():
            term = SimpleNamespace(mouse_ui=True, present_feature_menu=Mock(),
                size=lambda: (100, 34), read_key=iter(('UI_ACTION:use', 'ESC')).__next__)
            app._inventory_menu(ctx, term)

        self.assertFalse(app._inventory_ui_data(reg, bag, sim)['items'][tonic]['can_use'])
        use()
        self.assertEqual(bag.count(tonic), 2)
        infection.exposed_minute = -(reg.diseases['core:red_fever'].incubation_hours+2)*60
        sim.disease.tick_player(60, entities.get(pid, Vitals))
        self.assertEqual(app._inventory_ui_data(reg, bag, sim)['items'][tonic]['use_label'], 'Treat illness')
        use()
        self.assertTrue(infection.treated)
        self.assertEqual(bag.count(tonic), 1)


@unittest.skipUnless(PygameTerminal.available(), "requires pygame-ce")
class GuildArtTests(unittest.TestCase):
    def setUp(self):
        self.term = PygameTerminal(1280, 800)
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.term.pg.event.clear()

    def test_transparent_unique_pixel_lab_cells_and_resizable_frame(self):
        pg = self.term.pg
        images = set()
        for key in guild_art._CELLS:
            stamp = guild_art.icon(pg, key, 48)
            self.assertEqual(stamp.get_size(), (48,48))
            self.assertGreater(pg.mask.from_surface(stamp).count(), 100, key)
            self.assertLess(pg.mask.from_surface(stamp).count(), 48*48, key)
            images.add(pg.image.tobytes(stamp, 'RGBA'))
        self.assertEqual(len(images), 30)
        for width, height in ((640,440), (1150,740)):
            dest = pg.Surface((width+8,height+8), pg.SRCALPHA)
            guild_art.frame(pg, dest, (4,4,width,height))
            self.assertEqual(dest.get_at((0,0)).a, 0)
            self.assertEqual(dest.get_at(dest.get_rect().center).a, 255)

    def test_distinct_workstations_and_bounded_actions_in_both_sizes(self):
        from tests.test_workbench_panels import WorkbenchPanelTests
        self.assertEqual(set(SIGNS), set(WORKSHOP_PROFILES))
        term = self.term
        for width, height in ((740,500), (1090,730)):
            signs = set()
            for sid, profile in WORKSHOP_PROFILES.items():
                rows, data = WorkbenchPanelTests().workshop_data(1)
                data.update(profile=profile_dict(profile), station_id=sid,
                            stations=[profile_dict(profile)])
                before = deepcopy(data)
                term._floating_panels['crafting'] = dict(x=10,y=10,w=width,h=height)
                term.present_feature_menu('workshop_station', 'Workshop', rows, 0, data=data)
                self.assertEqual(before, data)
                actions = {token: rect for rect, token in term._pointer_targets}
                for token in ('workshop:'+sid,'workshop_ready','workshop_craft','tab:workshops'):
                    self.assertTrue(term._live_bounds.contains(actions['UI_ACTION:'+token]))
                self.assertFalse(actions['UI_ACTION:workshop:'+sid].colliderect(actions['UI_ACTION:workshop_ready']))
                sign = term.screen.subsurface(31, 105, 70, 70)
                signs.add(term.pg.image.tobytes(sign, 'RGB'))
            self.assertEqual(len(signs), len(WORKSHOP_PROFILES))

    def test_pack_controls_do_not_overlap_or_depend_on_full_size(self):
        from tests.test_dev37_floating_interaction_ui import FloatingInteractionPygameTests
        term = self.term
        data = FloatingInteractionPygameTests()._inventory_data()
        rows = [MenuRow(iid, item['name']) for iid, item in data['items'].items()]
        before = deepcopy(data)
        for width, height in ((640,440), (1060,720)):
            term._floating_panels['inventory_unified'] = dict(x=20,y=20,w=width,h=height)
            term.present_feature_menu('inventory_unified', 'Pack', rows, 0, data=data)
            controls = [r for r, token in term._pointer_targets if token in
                        ('UI_ACTION:sort','UI_ACTION:search','UI_REDRAW','UI_ACTION:gear','ESC')]
            self.assertEqual(len(controls), 5)
            for rect in controls:
                self.assertTrue(term._live_bounds.contains(rect))
                self.assertEqual(sum(r.colliderect(rect) for r in controls), 1)
            self.assertEqual(data, before)
