"""The clock owns firing. Only a local player action can withdraw a piece."""
from copy import deepcopy
from unittest import TestCase, mock

from tests.test_dev85_party import training_ground
from tests.test_homestead_safety import prepared_engine
from tests.test_wheel import trace, workshop
from worldseed.core import daylight
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import UseInteriorFurnitureCommand as Use
from worldseed.systems import kilns, pottery
from worldseed.systems.interior_state import InteriorFurniture
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import LivingWorldState


def load_piece(sim, uid="kiln", iid="core:wheel_reed_cup"):
    sim.execute(Use(1, "wheel", "throw", iid, tuple(trace(sim, iid).contacts)))
    sim.execute(Use(1, uid, "fire"))


class KilnTests(TestCase):
    def test_outside_and_inside_use_the_same_planned_kiln(self):
        sim, *_ = training_ground(self)
        inv = workshop(sim)
        iid = "core:wheel_reed_cup"
        sim.execute(Use(1, "wheel", "throw", iid, tuple(trace(sim, iid).contacts)))
        actor = sim.state.interior_actors.pop("player")
        cell = PhysicalizedSettlementCell(9, 10, "town", structure_id="test",
                                         fixture_piece_id=pottery.KILN, fixture_piece_uid="kiln")
        with mock.patch.object(sim.building.settlement_overlay, "cells_in_bounds", return_value=(cell,)):
            uid = pottery.fixture_uid(cell, pottery.KILN)
            self.assertEqual(uid, "kiln")
            sim.execute(Use(1, uid, "fire"))
        self.assertFalse(sim.state.unfired_vessel)
        sim.advance_offline(kilns.CYCLE)
        sim.state.interior_actors["player"] = actor
        sim.execute(Use(1, "kiln", "collect", "0"))
        self.assertFalse(sim.state.kiln_loads)
        self.assertEqual(inv.count(iid)+inv.count("core:ceramic_shards"), 1)

    def test_independent_clocks_capacity_and_local_retrieval(self):
        sim, *_ = training_ground(self)
        inv = workshop(sim)
        inv.add(pottery.CLAY, 3)
        for _ in range(6):
            load_piece(sim)
        start = sim.clock.minute
        rack = kilns.slots(sim, "kiln")
        self.assertEqual(len(rack), 6)
        self.assertEqual([j["remaining"] for j in rack], [33, 50, 67, 84, 101, 118])
        self.assertEqual(rack[0]["stage"], "Cooling")
        self.assertEqual(rack[-1]["stage"], "Firing")
        load_piece(sim)
        self.assertEqual(sim.clock.minute, start+15)
        self.assertTrue(sim.state.unfired_vessel)
        self.assertEqual(inv.count(pottery.CLAY), 0)
        plan = sim.interiors.current_plan()
        plan.furniture.append(InteriorFurniture("other", pottery.KILN, 2700, 3980, 1000, 1000))
        sim.execute(Use(1, "other", "fire"))
        self.assertFalse(sim.state.unfired_vessel)
        self.assertEqual(sum(bool(j) for j in kilns.slots(sim, "other")), 1)
        sim._advance_time(16)
        self.assertIn(kilns.slots(sim, "kiln")[0]["stage"], ("Ready", "Cracked"))
        self.assertEqual(kilns.slots(sim, "kiln")[1]["stage"], "Cooling")
        before = sim.clock.minute
        for index in ("1", "-1", "", "6", "02", 0):
            sim.execute(Use(1, "kiln", "collect", index))
        sim.execute(Use(1, "other", "collect", "0"))
        sim.execute(Use(1, "wheel", "collect", "0"))
        actor = sim.state.interior_actors.pop("player")
        sim.execute(Use(1, "kiln", "collect", "0"))
        self.assertEqual(sim.clock.minute, before)
        self.assertTrue(all(kilns.slots(sim, "kiln")))
        sim.state.interior_actors["player"] = actor
        sim.execute(Use(1, "kiln", "collect", "0"))
        self.assertIsNone(kilns.slots(sim, "kiln")[0])
        self.assertTrue(kilns.slots(sim, "other")[0])
        self.assertEqual(inv.count("core:wheel_reed_cup")+inv.count("core:ceramic_shards"), 1)

    def test_no_roll_on_render_or_reload_and_same_outcome_after_a_long_absence(self):
        sim, _, _, db = training_ground(self)
        inv = workshop(sim)
        with mock.patch.object(kilns, "hash_u64", wraps=kilns.hash_u64) as roll:
            load_piece(sim)
            load_piece(sim)
            sim._advance_time(kilns.FIRING-2*kilns.LOAD-15)
            raw = sim.state.to_dict()
            snapshot = kilns.slots(sim, "kiln")
            self.assertEqual(snapshot[0]["remaining"], kilns.COOLING)
            self.assertEqual(snapshot[0]["stage"], "Cooling")
            self.assertEqual(snapshot[1]["stage"], "Firing")
            snapshot[0]["profile"][0] = 0
            self.assertEqual(sim.state.to_dict(), raw)
            db.save_state(turn=sim.turn, tile_deltas={}, player_id=1, position=sim.player_pos,
                          inventory=inv.items, sim_state=raw)
            self.assertFalse(db.verify())
            saved = LivingWorldState.from_dict(db.load_sim_state())
            self.assertEqual(saved.kiln_loads, sim.state.kiln_loads)
            roll.assert_not_called()
            sim._advance_time(kilns.COOLING)
            self.assertEqual(roll.call_count, 1)
            sim._advance_time(24*60, coarse=True)
            self.assertEqual(roll.call_count, 2)
            self.assertNotEqual(roll.call_args_list[0], roll.call_args_list[1])
            self.assertEqual(inv.count("core:wheel_reed_cup")+inv.count("core:ceramic_shards"), 0)
            restored, _ = prepared_engine(self, state=saved)
            restored.advance_offline(2*24*60)
            self.assertEqual(roll.call_count, 4)
            self.assertEqual(kilns.slots(sim, "kiln"), kilns.slots(restored, "kiln"))
            finished = LivingWorldState.from_dict(restored.state.to_dict())
            after, _ = prepared_engine(self, state=finished)
            after._advance_time(1)
            self.assertEqual(roll.call_count, 4)
            self.assertEqual(kilns.slots(sim, "kiln"), kilns.slots(after, "kiln"))

    def test_legacy_and_invalid_records(self):
        sim, *_ = training_ground(self)
        workshop(sim)
        load_piece(sim)
        raw = sim.state.to_dict()
        old = dict(raw)
        old.pop("kiln_loads")
        self.assertEqual(LivingWorldState.from_dict(old).kiln_loads, {})
        for mutate in (lambda r: r.pop(), lambda r: r.append(None), lambda r: r.clear(),
                       lambda r: r[0].update(risk=105), lambda r: r[0].update(cracked=False),
                       lambda r: r[0].update(start=sim.clock.minute+1),
                       lambda r: r[0]["piece"].update(profile=[]),
                       lambda r: r[0]["piece"].update(id="core:iron_sword")):
            broken = deepcopy(raw)
            mutate(broken["kiln_loads"]["kiln"])
            self.assertIn("invalid kiln loads", validate_sim_state(broken))
            with self.assertRaises(ValueError):
                LivingWorldState.from_dict(broken)

    def test_kernel_reference_on_transitions_and_all_risks(self):
        for risk in range(101):
            rows = ((0,risk,0), (74,risk,0), (75,risk,0), (119,risk,0),
                    (120,risk,max(0,risk-1)), (120,risk,min(risk,99)))
            phases = daylight.kiln_phases(75,120,rows)
            self.assertEqual(phases, daylight.kiln_reference(75,120,rows))
            self.assertEqual(phases, (0, 0, 1, 1, 2+int(risk>0), 2+int(risk==100)))
