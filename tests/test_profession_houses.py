"""Physical work addresses, freight and the history seen inside a building."""
from dataclasses import asdict
from types import SimpleNamespace
import unittest

from tests import test_interiors as portals, test_settlement_profession_yards as yards
from worldseed.entities.components import Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.mining_profession import MiningProfessionSystem
from worldseed.systems.npc_home_storage import NPCStorageAccess
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem
from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.field_inspection import building_record


class ProfessionHouseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        portals.InteriorPortalTests.setUpClass()
        yards.ProfessionYardTests.setUpClass()

    def test_legacy_yards_and_scalar_piece_serialization(self):
        source = yards.ProfessionYardTests()
        for kind, role, pid in (("forest", "logging_camp", "core:logging_hut_piece"),
                                ("mining", "mine_site", "core:mine_shed_piece")):
            _, _, old = source.skeleton(kind, "old:" + kind, version=19)
            site = next(s for s in old.structures if s.function == role)
            self.assertFalse(site.enclosed)
            self.assertIn(pid, {p.piece_id for p in old.pieces if p.structure_plan_id == site.uid})
            self.assertEqual(old.to_dict()["pieces"], [asdict(p) for p in old.pieces])

    def test_locked_workplace_receives_its_own_workers_cargo(self):
        for kind, role, occupation, cargo in (("forest", "logging_camp", "lumberjack", "core:wood"),
                                              ("mining", "mine_site", "miner", "core:iron_ore")):
            with self.subTest(kind=kind):
                sim, _, _ = portals.InteriorPortalTests().fixture(kind)
                physical = sim.settlement_physicalization
                town = next(iter(sim.state.settlements.values()))
                plan = physical.skeleton_for(town.uid)
                site = next(s for s in plan.structures if s.function == role)
                worker = sim.state.npcs["npc:owner"]
                worker.workplace_id, worker.occupation = site.uid, occupation
                worker.inventory = {cargo: 2}
                self.assertTrue(site.enclosed and site.room_ids)
                door = next(d for d in sim.property_security.doors_for_property(site.uid) if d.role == "entrance")
                sim.property_security.update_scheduled_locks(22 * 60)
                self.assertEqual(door.access, "work")
                self.assertTrue(door.locked)
                self.assertTrue(sim.property_security.authorized_actor(door, worker.uid))
                sim.entities.get(sim.player_id, Position).value = physical.frontage_for(site.uid, door.uid)
                self.assertIn("locked", sim.interiors.enter(door.uid))
                sim.property_security.grant_guest_access(site.uid, "player", 1440)
                self.assertIn("You enter", sim.interiors.enter(door.uid))
                interior = sim.interiors.current_plan()
                self.assertEqual(interior.building_id, site.uid)
                self.assertNotEqual(interior.layout_id, "core:generic_enclosed")
                self.assertIn("outside", sim.interiors.exit())
                goods = SettlementPhysicalGoodsSystem(sim.state, sim.registry)
                access = NPCStorageAccess(sim.state, sim.world, physical, sim.interiors, goods)
                args = (sim.state, sim.registry, sim.seed, sim.world, physical, None, goods)
                if occupation == "miner":
                    jobs = MiningProfessionSystem(*args)
                    jobs.storage_access = access
                    tasks = jobs.plan_work(worker, town, 600)
                else:
                    jobs = SettlementProfessionSystem(*args, sim.resources)
                    jobs.storage_access = access
                    worker.assigned_process_id = "core:logging"
                    tasks = jobs._logging_plan(worker, town, 600, sim.registry.settlement_processes["core:logging"])
                self.assertEqual(tasks[0]["interior_storage_door_uid"], interior.door_uid)
                store = next(c for c in sim.state.containers.values() if c.uid == tasks[-1]["container_uid"])
                self.assertEqual(store.interior_space_id, interior.uid)
                self.assertIn(store.interior_furniture_uid, {f.uid for f in interior.furniture})
                start = store.items.get(cargo, 0)
                goods.deposit(worker, store, 650)
                self.assertEqual(store.items[cargo], start + 2)
                self.assertNotIn(cargo, worker.inventory)
                before = sim.state.to_dict()
                self.assertTrue(any("Goods delivered" in s for s in building_record(sim, site.uid, inside=True)))
                self.assertEqual(len(building_record(sim, site.uid)), 1)
                self.assertEqual(before, sim.state.to_dict())
                loaded = LivingWorldState.from_dict(before)
                self.assertEqual(loaded.properties[site.uid].premises_events[-1], [650, "deposit"])
                self.assertEqual(loaded.interiors[interior.uid].building_id, site.uid)

    def test_history_stays_small_and_old_records_load_without_inventing_dates(self):
        from worldseed.systems.state import PropertyState
        state = LivingWorldState()
        prop = PropertyState("house", "town", "workshop", "town", 20, 1, 1, registered_minute=100)
        state.properties[prop.uid] = prop
        for i in range(50):
            prop.note(100+i, "repair")
        self.assertEqual(prop.premises_events, [[minute, "repair"] for minute in range(146, 150)])
        raw = state.to_dict()
        row = raw["properties"][prop.uid]
        row["premises_events"].append([150, "bad"])
        self.assertTrue(any("invalid property activity" in m for m in validate_sim_state(raw)))
        del row["premises_events"], row["registered_minute"]
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(building_record(SimpleNamespace(state=restored), prop.uid, inside=True), ())
