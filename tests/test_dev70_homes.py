"""Prepared homes provide real seats, storage and a route back to the door."""
from types import SimpleNamespace
import unittest

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.building_variants import catalog
from worldseed.systems.interior_floors import prepare_floors
from worldseed.systems.interior_furnishing import furniture_base_piece, furnish_plan
from worldseed.systems.interior_templates import profile_for
from worldseed.systems.interiors import InteriorSystem, build_interior, exit_reachable, position_clear
from worldseed.systems.state import LivingWorldState
from worldseed.world.regional_plan import StructurePiecePlan


class HomeLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)
        cls.variants = [v['id'] for v in catalog() if v['function'] == 'residence']

    def home(self, variant, size=6):
        house = SimpleNamespace(uid='house:' + variant, function='residence', variant_id=variant,
                                footprint=[(x, y) for y in range(size) for x in range(size)])
        door = SimpleNamespace(uid=house.uid + ':door', property_id=house.uid, x=1, y=size-1,
                               z=0, owner_uid='npc')
        sources = ('single_bed', 'single_bed', 'house_chest', 'small_table')
        pieces = [StructurePiecePlan(f'fixture:{i}', house.uid, f'core:{name}_piece', 1, 1, role='fixture')
                  for i, name in enumerate(sources)]
        ground = build_interior(house, door, pieces=pieces)
        system = InteriorSystem(SimpleNamespace(state=LivingWorldState(), registry=self.registry))
        system.state.interiors[ground.uid] = ground
        floors = prepare_floors(system, ground, house, profile_for(house), new_ground=True)
        system._furnish_prepared(floors)
        return house, system, floors

    def test_two_storey_homes_keep_seating_and_real_fixture_access(self):
        self.assertGreaterEqual(len(self.variants), 10)
        tables = {'core:large_table_piece', 'core:small_table_piece'}
        for variant in self.variants:
            with self.subTest(variant=variant):
                _, system, (ground, upper) = self.home(variant)
                self.assertCountEqual([f.source_uid for plan in (ground, upper)
                                       for f in plan.furniture if f.source_uid],
                                      [f'fixture:{i}' for i in range(4)])
                self.assertIn('Landing passage', [r.name for r in upper.rooms])
                self.assertEqual(2, sum(furniture_base_piece(f.piece_id) == 'core:single_bed_piece'
                                        for f in upper.furniture))
                self.assertTrue(system.state.containers)
                self.assertFalse(any(c.items for c in system.state.containers.values()))
                for plan in (ground, upper):
                    self.assertTrue(position_clear(plan, plan.entry_x, plan.entry_y))
                    self.assertEqual(0, furnish_plan(plan, self.registry))
                    self.assertTrue(plan.stairs)
                    for stair in plan.stairs:
                        target = system.state.interiors[stair.target_space_id]
                        self.assertTrue(exit_reachable(target, stair.target_x, stair.target_y))
                    for fixture in plan.furniture:
                        if fixture.solid:
                            self.assertIsNotNone(system.fixture_use_position(plan, fixture), fixture.uid)
                    for room in plan.rooms:
                        pieces = [furniture_base_piece(f.piece_id) for f in plan.furniture
                                  if room.rect.contains(f.x + f.w // 2, f.y + f.h // 2)]
                        if tables.intersection(pieces):
                            self.assertIs(plan, ground)
                            self.assertEqual(1, sum(piece in tables for piece in pieces))
                            self.assertIn('core:chair_piece', pieces)

    def test_generation_order_and_existing_layouts_are_stable(self):
        def snapshots(variants):
            return {variant: [f.to_dict() for f in self.home(variant)[2]] for variant in variants}

        self.assertEqual(snapshots(self.variants), snapshots(reversed(self.variants)))
        house, system, (ground, upper, top) = self.home('core:merchant_villa', size=8)
        self.assertIn('Reading room', [r.name for r in top.rooms])
        # A previously prepared upper storey can have the old room names,
        # repositioned furniture and real stored items. Loading preserves all.
        upper.rooms[0].name = 'Family hall'
        upper.furniture[0].x += 10
        next(iter(system.state.containers.values())).items['core:wood'] = 1
        saved = system.state.to_dict()
        loaded = InteriorSystem(SimpleNamespace(state=LivingWorldState.from_dict(saved),
                                                registry=self.registry))
        floors = prepare_floors(loaded, loaded.state.interiors[ground.uid], house, profile_for(house))
        loaded._furnish_prepared(floors)
        self.assertEqual(saved, loaded.state.to_dict())
