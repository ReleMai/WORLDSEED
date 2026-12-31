"""Executable farm ownership and named staffing contracts."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.sim.commands import HarvestCommand, PlantCommand
from worldseed.systems import harvest_rights, stolen_goods
from worldseed.systems.cultivation import sow
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState, pos_key


class FieldTests(unittest.TestCase):
    def setUp(self):
        sim, _ = prepared_engine(self)
        self.sim = sim
        self.town = town = SettlementState("town:a", "Orchard", 0, 0, 9, 9, 72, "", "", "")
        self.farmer = farmer = NPCState("npc:a", "May", 25, "farmer", [], 9, 10, 0, town.uid, "")
        farmer.workplace_id = "barn"
        farmer.assigned_process_id = "core:field_wheat"
        farmer.work_assignment_day = 0
        sim.state.settlements[town.uid] = town
        sim.state.npcs[farmer.uid] = farmer
        sim.clock.minute = 600
        self.field = field = NS(uid="field:1", kind="farm", purpose="field", cells=[(9, 9)],
                                owner_uid=farmer.uid, crop_id="core:wheat", fertility=65, wetness=60)
        self.barn = NS(uid="barn", function="barn", condition=100, destroyed=False)
        self.plan = NS(parcels=[field], structures=[self.barn], plan=NS(version=19, housing_capacity=100))
        sim.settlement_physicalization = NS(field_at=lambda p: field, cell_at=lambda p: NS(settlement_id=town.uid),
                                           structure_by_id=lambda uid: self.barn if uid == "barn" else None,
                                           skeleton_for=lambda uid: self.plan)
        self.crop = sim.registry.crops[field.crop_id]
        self.plot = sow(sim.state, self.crop, sim.player_pos, 100, field=field)
        self.plot.mature = True
        self.key = pos_key(9, 9, 0)
        self.inv = sim.entities.get(sim.player_id, Inventory)

    def test_theft_witness_evidence_and_surrender(self):
        sim = self.sim
        self.assertIn("Theft", harvest_rights.notice(sim, self.plot))
        with patch.object(sim.stealth, "witnesses", return_value=[self.farmer.uid]), \
             patch.object(sim, "player_skill", return_value=24):
            self.assertTrue(sim._harvest(HarvestCommand(sim.player_id)))
        self.assertEqual(sim.state.watch[self.town.uid]["speaker"], self.farmer.uid)
        theft, = sim.state.theft_records.values()
        self.assertEqual(theft.property_id, self.field.uid)
        self.assertTrue(theft.witnessed)
        bundle, = sim.state.cargo.values()
        self.assertEqual(stolen_goods.count(sim.state, "core:wheat", holder=bundle.uid), theft.quantity)
        self.assertTrue(stolen_goods.return_claim(sim, "core:wheat", self.farmer.uid))
        self.assertEqual(self.farmer.inventory["core:wheat"], theft.quantity)
        self.assertFalse(sim.state.cargo or sim.state.player_stolen_goods)

    def test_unseen_common_field_harvest_still_marks_goods(self):
        sim = self.sim
        self.field.owner_uid = ""
        with patch.object(sim.stealth, "witnesses", return_value=[]), \
             patch("worldseed.systems.hauling.bulky_yield", return_value=False):
            self.assertTrue(sim._harvest(HarvestCommand(sim.player_id)))
        self.assertFalse(sim.state.watch)
        theft, = sim.state.theft_records.values()
        self.assertFalse(theft.witnessed)
        self.assertEqual(stolen_goods.count(sim.state, "core:wheat", owner=self.town.uid), theft.quantity)

    def test_personal_plant_and_title(self):
        sim = self.sim
        self.town.property_owners[self.field.uid] = "player"
        self.assertEqual(harvest_rights.permission(sim, self.plot)[0], "own")
        del sim.state.crops[self.key]
        self.inv.add("core:wheat_seed", 1)
        self.assertTrue(sim._plant(PlantCommand(sim.player_id, "core:wheat")))
        self.town.property_owners.clear()
        plot = LivingWorldState.from_dict(sim.state.to_dict()).crops[self.key]
        self.assertEqual(harvest_rights.permission(sim, plot)[0], "planter")

    def test_workplace_must_match_and_survive(self):
        sim = self.sim
        sim.state.player_employment = dict(site="barn", town=self.town.uid, specialty="field hand")
        sim.state.properties["barn"] = NS(settlement_id=self.town.uid, condition=100)
        self.assertEqual(harvest_rights.permission(sim, self.plot)[0], "staff")
        self.farmer.workplace_id = "other"
        self.assertEqual(harvest_rights.permission(sim, self.plot)[0], "theft")
        self.field.owner_uid = ""
        self.assertEqual(harvest_rights.permission(sim, self.plot)[0], "staff")
        self.barn.destroyed = True
        self.assertEqual(harvest_rights.permission(sim, self.plot)[0], "theft")

    def test_offer_read_only_single_plot_expiry_reload_and_replant(self):
        sim, farmer = self.sim, self.farmer
        before = sim.state.to_dict()
        self.assertIn("9, 9", harvest_rights.offer(sim, farmer))
        self.assertEqual(before, sim.state.to_dict())
        harvest_rights.accept(sim, farmer)
        other = sow(sim.state, self.crop, type(sim.player_pos)(10, 9, 0), 100)
        other.mature = True
        self.assertEqual(harvest_rights.permission(sim, other)[0], "theft")
        plot = LivingWorldState.from_dict(sim.state.to_dict()).crops[self.key]
        self.assertEqual(harvest_rights.permission(sim, plot)[0], "order")
        sim.clock.minute = plot.harvest_until
        self.assertEqual(harvest_rights.permission(sim, plot)[0], "theft")
        harvest_rights.accept(sim, farmer)
        self.town.property_owners[self.field.uid] = "npc:other"
        self.assertEqual(harvest_rights.permission(sim, plot)[0], "theft")
        self.assertFalse(harvest_rights.offer(sim, farmer))
        self.town.property_owners.clear()
        self.assertTrue(sim._harvest(HarvestCommand(sim.player_id)))
        replacement = sim.state.crops[self.key]
        self.assertFalse(replacement.mature or replacement.player_sown or replacement.harvest_issuer)
        self.assertFalse(sim.state.theft_records)

    def test_crew_spends_real_population_and_stable_slots(self):
        sim = self.sim
        gen = ProceduralSocietyGenerator(sim.seed, sim.registry)
        self.field.cells = [(i, 9) for i in range(1300)]
        people = []
        gen._field_crew(sim.state, self.town, self.plan, [self.farmer], people)
        self.assertEqual(len(people), 5)
        self.assertEqual(self.town.population, 72)
        self.assertFalse(sum(n.wealth for n in people))
        sim.state.npcs.update((n.uid, n) for n in people)
        people[-1].alive = False
        more = []
        gen._field_crew(sim.state, self.town, self.plan, list(sim.state.npcs.values()), more)
        self.assertFalse(more)
