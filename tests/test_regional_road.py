"""Plan-v25 local crews, their paid jobs and range extensions."""
from copy import deepcopy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tools.blood_terrain.entities import entity_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import FrontierCommand
from worldseed.systems import (fence_trade, frontier_actions, frontier_state, night_visitors,
                               outlaws, road_companies, road_talk, stolen_goods)
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.state import FactionState, LivingWorldState, SettlementState


def camp(case, style, version=25, path=None):
    sim, db = prepared_engine(case, path=path)
    sim.world.settlement_plan_version = version
    town = SettlementState("home", "Ash", 0, 0, 9, 9, 24, "c", "f", "league")
    sim.state.settlements[town.uid] = town
    sim.state.factions["league"] = FactionState("league", "League", "c")
    sites = ("captain_pavilion", "loot_tent", "armory")
    buildings = [SimpleNamespace(uid="structure:"+site, function=site,
                                 entrance=(14, 10+index*2), destroyed=False)
                 for index, site in enumerate(sites)]
    skeleton = SimpleNamespace(plan=SimpleNamespace(version=version, culture_style=style),
                               structures=buildings, roads=())
    outlaws.activate(sim, town, skeleton)
    sim.settlement_physicalization._active_settlement_ids = (town.uid,)
    sim.npcs.rebuild_spatial_index()
    sim._ensure_nearby_world = lambda *args, **kwargs: None
    d = sim.state.frontier[town.uid]
    fence = next(n for n in sim.state.npcs.values() if n.occupation == "fence")
    sim.entities.get(sim.player_id, Position).value = WorldPos(fence.x, fence.y+1)
    sim.state.player_languages[d["cant"]] = 100
    return sim, d, fence, db


class CompanyTests(unittest.TestCase):
    def test_earlier_worlds_have_same_names_gear_and_state_across_styles(self):
        sim, d, _, _ = camp(self, "dune_court", 24)
        other, _, _, _ = camp(self, "pine_march", 24)
        self.assertNotIn("tradition", d)
        self.assertIn(d["name"], outlaws.COMPANIES)
        self.assertEqual(sim.state.to_dict(), other.state.to_dict())
        self.assertEqual(set(dict(fence_trade.requests(sim, d))), {"request:pike", "request:supplies"})

    def test_loadouts_and_regional_requests_use_the_founded_company(self):
        for style, charter in road_companies.REGIONAL.items():
            with self.subTest(style=style):
                sim, d, fence, _ = camp(self, style)
                self.assertIn(d["name"], charter.names)
                for role, kit in (("raider", charter.foot), ("outrider", charter.scout)):
                    n = next(n for n in sim.state.npcs.values() if n.occupation == role)
                    self.assertEqual(n.equipment["hand"], "core:" + kit[0])
                    self.assertGreater(n.inventory[n.equipment["hand"]], 0)
                    self.assertIn(kit[1], n.skills)
                    self.assertEqual(bool(n.backstory.get("dune_mail")), style == "dune_court")
                guard = next(n for n in sim.state.npcs.values() if n.occupation == "guard")
                self.assertEqual(bool(guard.backstory.get("dune_mail")), style == "dune_court")
                key = "request:" + charter.request
                self.assertNotIn(key, dict(frontier_actions.choices(sim, fence)))
                d.update(member=True, rank=1)
                self.assertEqual(road_talk.greeting(sim.state, fence), charter.greeting)
                self.assertIn(key, dict(frontier_actions.choices(sim, fence)))
                self.assertEqual(validate_sim_state(sim.state.to_dict()), [])

    def test_transactions_and_catch_proof_through_commands(self):
        for style, item in (("dune_court", "core:clean_water"), ("pine_march", "core:lynx_pelt"),
                            ("reed_coast", "core:brook_trout")):
            with self.subTest(style=style):
                sim, d, fence, _ = camp(self, style)
                charter = road_companies.charter(d)
                d.update(member=True, rank=1)
                inv = sim.entities.get(sim.player_id, Inventory)
                inv.add(item, charter.quantity)
                before = fence.inventory.get(item, 0)
                stolen_goods.mark(sim.state, item, 1, owner="home")
                funds = fence.wealth

                def talk():
                    sim.entities.get(sim.player_id, Position).value = WorldPos(fence.x, fence.y+1)
                    cmd = FrontierCommand(sim.player_id, fence.uid, "request:" + charter.request)
                    return sim.execute(cmd).chat_reply

                self.assertIn(charter.terms, talk())
                raw = sim.state.to_dict()
                self.assertEqual(validate_sim_state(raw), [])
                self.assertEqual(LivingWorldState.from_dict(raw).frontier, sim.state.frontier)
                bad = deepcopy(raw)
                bad["frontier"]["home"]["tradition"] = "unknown"
                self.assertFalse(frontier_state.valid(bad))
                self.assertIn(charter.terms, talk())
                self.assertEqual(fence.wealth, funds)
                inv.add(item, 1)
                if style == "reed_coast":
                    sim.state.player_fishing_log.append(dict(minute=d["catch_after"]-1, item_id=item))
                    self.assertIn(charter.terms, talk())
                    sim.state.player_fishing_log.append(dict(minute=sim.clock.minute, item_id=item))
                    sim.clock.minute += 5
                    sim.state.clock_minute = sim.clock.minute
                journal = []
                fence_trade.journal(sim, d, lambda *row: journal.append(row))
                self.assertIn("14, 12", journal[0][4])
                fence.wealth = 0
                self.assertIn("purse", talk())
                self.assertEqual(inv.count(item), charter.quantity + 1)
                fence.wealth = funds
                self.assertIn(str(charter.payment), talk())
                self.assertEqual(inv.count(item), 1)
                self.assertEqual(stolen_goods.count(sim.state, item), 1)
                self.assertEqual(fence.inventory[item], before + charter.quantity)
                self.assertEqual(fence.wealth, funds - charter.payment)
                self.assertEqual(inv.count(outlaws.COIN), charter.payment)
                self.assertNotIn("request:" + charter.request, dict(frontier_actions.choices(sim, fence)))
                self.assertNotIn("catch_after", d)
                self.assertEqual(validate_sim_state(sim.state.to_dict()), [])


def habitat(registry, terrain, version=25, client=None):
    tile = SimpleNamespace(terrain_id="core:"+terrain, terrain=SimpleNamespace(passable=True))
    fields = SimpleNamespace(temperature=26000, moisture=44000)
    gen = SimpleNamespace(sample_batch=client, sample_fields=lambda p: fields)
    world = SimpleNamespace(settlement_plan_version=version, generator=gen, tile_at=lambda p: tile)
    return EcologySystem(LivingWorldState(), registry, b"regional-wild", world)


class RangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_actual_landing_and_cohort_require_same_terrain_and_climate(self):
        for terrain, species in (("sand", "pronghorn"), ("tundra", "grouse"),
                                 ("salt_marsh", "marsh_boar"), ("shore", "river_otter")):
            animal = self.registry.species["core:" + species]
            legacy = habitat(self.registry, terrain, 24)
            modern = habitat(self.registry, terrain)
            self.assertEqual(legacy._surface_suitability(0, 0, animal), 0)
            self.assertIsNone(legacy._spawn_position(0, 0, 0, animal, 0))
            self.assertEqual(modern._surface_suitability(0, 0, animal), 100)
            self.assertIsNotNone(modern._spawn_position(0, 0, 0, animal, 0))
            modern.world.generator.sample_fields(None).temperature = animal.max_temp + 1
            self.assertEqual(modern._surface_suitability(0, 0, animal), 0)
            self.assertIsNone(modern._spawn_position(0, 0, 0, animal, 0))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_real_blood_survey_agrees_on_new_terrain(self):
        with terrain_worker() as client:
            for terrain in ("sand", "tundra", "salt_marsh", "shore"):
                modern = habitat(self.registry, terrain, client=client)
                reference = habitat(self.registry, terrain)
                reference.materialize_near(WorldPos(3, 5))
                with entity_batches(modern.world.generator, verify=True) as stats:
                    modern.materialize_near(WorldPos(3, 5))
                self.assertGreater(stats["verified"], 0)
                self.assertEqual(reference.state.cohorts, modern.state.cohorts)
                self.assertEqual(reference.state.creatures, modern.state.creatures)

    def test_night_visitors_use_prepared_landing_and_keep_wave_budget(self):
        for version, ground, expected in ((24, "sand", set(night_visitors.KINDS)),
                                          (25, "sand", {"core:ash_hound"}),
                                          (25, "salt_marsh", {"core:briar_wight"})):
            sim, _ = prepared_engine(self)
            sim.world.settlement_plan_version = version
            sim.clock.minute = sim.state.clock_minute = 1380
            tile = SimpleNamespace(terrain_id="core:"+ground, terrain=SimpleNamespace(passable=True, tags=()))
            with patch.object(sim.world, "prepared_tile_at", return_value=tile), \
                    patch.object(sim.resources, "blocks_movement", return_value=False), \
                    patch.object(night_visitors, "_offsets", side_effect=lambda _, day, slot: ((10, slot),)):
                night_visitors.update(sim)
                night_visitors.update(sim)
            wave = [c for c in sim.state.creatures.values() if c.uid.startswith("night:")]
            self.assertEqual(len(wave), 2)
            self.assertEqual({c.species_id for c in wave}, expected)
            self.assertTrue(all(c.hp == sim.registry.species[c.species_id].max_hp for c in wave))
