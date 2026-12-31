from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.entities import entity_batches
from tools.blood_terrain.worker import LIBRARY, TerrainClient, terrain_worker
from worldseed.core.coords import WorldPos
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.state import LivingWorldState


def _species(name, habitats, limit=65535):
    return SimpleNamespace(id=name, habitats=habitats, min_temp=5000, max_temp=limit,
                           min_moisture=6000, max_moisture=65535, carrying_capacity=100,
                           group_max=3, max_hp=30, stamina=45)


def _system(client):
    rows = (
        _species("core:woodland", ("forest",), 5000),
        _species("core:dry", ("sand",), 5000),
        _species("core:berries", ("berry_thicket",)),
        _species("core:both", ("forest", "berry_thicket", "sand")),
        _species("core:burrowing", ("underground",)),
        _species("core:hunter", ("night",)),
        _species("core:mule", ("domestic_pen",)),
    )
    registry = SimpleNamespace(species={sp.id: sp for sp in rows})
    reads = []

    def tile(pos):
        reads.append(pos)
        tid = "mod:berry_thicket" if pos.x % 256 < 128 else "core:sand"
        return SimpleNamespace(terrain_id=tid, terrain=SimpleNamespace(passable=True))

    def fields(pos):
        return SimpleNamespace(temperature=5000 if pos.x % 256 < 128 else 5001, moisture=6000)

    gen = SimpleNamespace(sample_batch=client, sample_fields=fields)
    world = SimpleNamespace(generator=gen, tile_at=tile, reads=reads)
    return EcologySystem(LivingWorldState(), registry, b"habitat-parity", world)


class EntityAdapterTests(unittest.TestCase):
    def test_one_survey_per_new_surface_cell_preserves_cohort_rng(self):
        client = Mock()
        client.entities.return_value = ([49, 0, 62, 100], 123)
        system, control = _system(client), _system(None)
        control.ensure_cell(-1, 2)
        control.ensure_cell(-1, 2, -1)
        with entity_batches(system.world.generator) as stats:
            system.ensure_cell(-1, 2, 4)
            system.ensure_cell(-1, 2)
            system.ensure_cell(-1, 2, -1)
        self.assertEqual(system.state.cohorts, control.state.cohorts)
        self.assertEqual(system.world.reads, [WorldPos(x, y) for y in (544, 608, 672, 736)
                                             for x in (-224, -160, -96, -32)])
        client.entities.assert_called_once()
        samples, species = client.entities.call_args.args
        self.assertEqual(list(samples[:9]), [1, 5000, 6000, 1, 5000, 6000, 2, 5001, 6000])
        self.assertEqual(list(species[::5]), [1, 2, 1, 3])
        self.assertEqual((stats["batches"], stats["samples"], stats["species"], stats["dll_ns"]),
                         (1, 16, 4, 123))

    def test_only_missing_species_are_scored_and_existing_counts_survive(self):
        client = Mock()
        client.entities.return_value = ([0], 8)
        system = _system(client)
        system.ensure_cell(0, 0)
        system.state.cohorts["0,0,0:core:woodland"].count = 7
        del system.state.cohorts["0,0,0:core:dry"]
        with entity_batches(system.world.generator, verify=True) as stats:
            system.ensure_cell(0, 0)
        self.assertEqual(stats["verified"], 1)
        self.assertEqual(system.state.cohorts["0,0,0:core:woodland"].count, 7)
        self.assertEqual(system.state.cohorts["0,0,0:core:dry"].count, 0)
        self.assertNotIn("0,0,0:core:hunter", system.state.cohorts)
        self.assertNotIn("0,0,0:core:mule", system.state.cohorts)

    def test_pen_animals_do_not_create_wild_cohorts_without_terrain(self):
        system = _system(None)
        system.world = None
        for z in (-1, 0):
            system.ensure_cell(0, 0, z)
            self.assertNotIn(f"0,0,{z}:core:mule", system.state.cohorts)
        self.assertIn("0,0,0:core:woodland", system.state.cohorts)

    def test_mismatch_rejected_before_any_cohort_write_and_hooks_restored(self):
        client = Mock()
        client.entities.return_value = ([49, 0, 62, 99], 5)
        system = _system(client)
        original = system.ensure_cell, system._surface_suitability
        with self.assertRaisesRegex(AssertionError, "core:both"), entity_batches(system.world.generator, True):
            system.ensure_cell(3, -4)
        self.assertEqual(system.state.cohorts, {})
        self.assertEqual((system.ensure_cell, system._surface_suitability), original)

    def test_unrepresentable_mod_and_unrelated_generator_use_python(self):
        client = Mock()
        system, other = _system(client), _system(None)
        system.registry.species["core:dry"].max_temp = 2**32
        with entity_batches(system.world.generator) as stats:
            system.ensure_cell(1, 0)
            other.ensure_cell(1, 0)
        self.assertEqual(stats["fallback"], 1)
        self.assertTrue(system.state.cohorts)
        self.assertTrue(other.state.cohorts)
        client.entities.assert_not_called()

    def test_wrong_record_sizes_and_types_never_reach_pipe(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for n, m in ((47, 5), (49, 5), (48, 0), (48, 6), (48, 5125)):
            with self.subTest(samples=n, species=m), self.assertRaises(ValueError):
                client.entities(array("i", [1]) * n, array("i", [1]) * m)
        for a, b in (("q", "i"), ("i", "q")):
            with self.assertRaises(ValueError):
                client.entities(array(a, [1]) * 48, array(b, [1]) * 5)
        pipe.send_bytes.assert_not_called()


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodEntityTests(unittest.TestCase):
    def test_native_materialization_matches_individual_ids_positions_and_counts(self):
        control = _system(None)
        positions = (WorldPos(-257, 17), WorldPos(512, -3), WorldPos(0, 0), WorldPos(0, 0, -1))
        for pos in positions:
            control.materialize_near(pos)
        with terrain_worker() as client:
            system = _system(client)
            with entity_batches(system.world.generator, verify=True) as stats:
                for pos in positions:
                    system.materialize_near(pos)
        self.assertEqual((stats["batches"], stats["verified"]), (3, 12))
        self.assertTrue(control.state.creatures)
        self.assertEqual(system.state.creatures, control.state.creatures)
        self.assertEqual(system.state.cohorts, control.state.cohorts)
        # Verification repeats the 16 probes. First-touch order must still
        # match, including every individual placement attempted in Python.
        self.assertEqual(list(dict.fromkeys(system.world.reads)), list(dict.fromkeys(control.world.reads)))

    def test_native_maximum_batch_distinguishes_all_sixteen_habitat_bits(self):
        samples = array("i", (v for i in range(16) for v in (1 << i, i, 65535 - i)))
        species = array("i", (v for i in range(1024)
                              for v in (1 << (i % 16), i % 32, i % 32, 0, 65535)))
        with terrain_worker() as client:
            result, _ = client.entities(samples, species)
        self.assertEqual(list(result), ([5] * 16 + [0] * 16) * 32)
