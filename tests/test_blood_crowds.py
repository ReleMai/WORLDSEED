"""Portable checks for synthetic crowd staging and replay evidence."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools import bench_blood_crowds as crowds
from worldseed.core.coords import WorldPos
from worldseed.systems import ai
from worldseed.systems.lod import LODSystem
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState


def _market():
    origin = WorldPos(-7, -21)
    town = SettlementState("town", "Market", -1, -1, -7, -21, 100, "culture", "religion", "faction")
    state = LivingWorldState()
    state.settlements[town.uid] = town
    starts = [start for start, _ in crowds._trips(origin)]
    occupied, blocked, private, unknown, locked = starts[:5]
    state.npcs["prior"] = NPCState("prior", "Prior", 30, "farmer", [],
                                  occupied.x, occupied.y, 0, town.uid, town.faction_id)
    tile = SimpleNamespace(terrain=SimpleNamespace(passable=True, tags=()))
    world = SimpleNamespace(prepared_tile_at=lambda p: None if p == unknown else tile)

    def cell(p):
        if p == private:
            return PhysicalizedSettlementCell(p.x, p.y, town.uid, parcel_id="yard")
        return PhysicalizedSettlementCell(p.x, p.y, town.uid, road_ids=("street",))

    plan = SimpleNamespace(market_points={town.uid: origin}, cell_at=cell, passable=lambda p: p != blocked)
    actors = ai.NPCSystem(state, b"test", None, world=world, lod=LODSystem(state))
    actors.attach_settlement_population(plan, Mock())
    actors.attach_property_security(SimpleNamespace(blocks_actor=lambda p, uid, minute: p == locked))
    actors.outdoor_player = lambda: origin
    return SimpleNamespace(state=state, npcs=actors, world=world, settlement_physicalization=plan,
                           player_pos=origin, lod=actors.lod, update_free_movement=Mock(),
                           clock=SimpleNamespace(minute=480)), set(starts[:5])


class CrowdTests(unittest.TestCase):
    def test_fresh_checkout_stages_once_and_deletes_only_its_temporary_fixture(self):
        paths = []

        def run(base, *args):
            self.assertEqual(base.read_bytes(), b"staged")
            paths.append(base)

        with (TemporaryDirectory() as folder,
              patch.object(crowds, "DEFAULT_MARKET", Path(folder) / "missing.db"),
              patch.object(crowds, "_prepare", side_effect=lambda p: p.write_bytes(b"staged")) as prepare,
              patch.object(crowds, "benchmark", side_effect=run),
              patch("sys.argv", ["crowds", "--counts", "0", "4"])):
            crowds.main()
            self.assertEqual(paths[0], paths[1])
            self.assertFalse(paths[0].exists())
            self.assertFalse(crowds.DEFAULT_MARKET.exists())
            prepare.assert_called_once()

    def test_exact_outdoor_walkers_have_stable_unique_legal_trips(self):
        small, forbidden = _market()
        large, _ = _market()
        walkers = crowds._stage(large, 32)
        self.assertEqual(crowds._stage(small, 8), walkers[:8])
        starts = {WorldPos(n.x, n.y, n.z) for n in walkers}
        goals = {WorldPos(t["x"], t["y"], t["z"]) for n in walkers for t in n.tasks}
        self.assertEqual((len(starts), len(goals)), (32, 32))
        self.assertTrue(starts.isdisjoint(goals))
        self.assertTrue(forbidden.isdisjoint(starts | goals))
        self.assertEqual(large.state.settlements["town"].population, 100)
        self.assertEqual(tuple(walkers), large.npcs.tick_managed_npcs(large.player_pos)[1:])
        for n in walkers:
            self.assertEqual(n.tasks[0]["kind"], "move")
            self.assertTrue(n.tasks[0]["exact"] and n.tasks[0]["physical_path"])
            self.assertNotIn("_local_path", n.tasks[0])
            self.assertTrue(large.npcs.movement_passable(n, WorldPos(n.x, n.y), 480))

    def test_reference_unchanged_and_unavailable_crowds_rejected(self):
        sim, _ = _market()
        self.assertEqual(crowds._stage(sim, 0), [])
        sim.npcs.settlement_population.bind_settlement.assert_not_called()
        with self.assertRaisesRegex(ValueError, "population"):
            crowds._stage(sim, 100)
        sim.settlement_physicalization.passable = lambda p: False
        with self.assertRaisesRegex(ValueError, "free market trips"):
            crowds._stage(sim, 1)
        self.assertEqual(list(sim.state.npcs), ["prior"])

    def test_probe_digests_change_even_when_path_is_unchanged(self):
        sim, _ = _market()
        events = dict(ticks=[], paths=[], frames=[])
        origin = sim.player_pos
        method = ai.local_path
        with ExitStack() as scope:
            scope.enter_context(patch.object(sim.npcs, "tick_update", return_value=None))
            scope.enter_context(patch.object(crowds, "authority", return_value="state"))
            crowds._capture(scope, sim, [], events)
            a = ai.local_path(origin, origin.moved(1, 0), lambda p: 1)
            b = ai.local_path(origin, origin.moved(1, 0), lambda p: 1 if p.y == origin.y else 2)
            sim.npcs.tick_update(481, origin)
        self.assertIs(method, ai.local_path)
        self.assertEqual(a, b)
        self.assertNotEqual(events["paths"][0], events["paths"][1])
        self.assertEqual(events["ticks"][0][:2], (481, "state"))
        with self.assertRaisesRegex(AssertionError, "paths"):
            crowds._compare(events, dict(events, paths=events["paths"][::-1]))

    def test_per_frame_motion_excludes_indoor_transitions_and_counts_subtile_motion(self):
        sim, _ = _market()
        added = crowds._stage(sim, 2)
        events = dict(ticks=[], paths=[], frames=[])

        def step():
            added[0].fx += 0.1
            if "prior" not in sim.state.interior_actors:
                sim.state.interior_actors["prior"] = object()
                sim.state.npcs["prior"].x += 1

        sim.update_free_movement = step
        with ExitStack() as scope:
            crowds._capture(scope, sim, added, events)
            sim.update_free_movement()
            sim.update_free_movement()
        self.assertEqual(events["distinct_movers"], 1)
        self.assertEqual(events["added_movers"], 1)
        self.assertEqual([f[:2] for f in events["frames"]], [(1, 1), (1, 1)])
        self.assertNotEqual(events["frames"][0][2], events["frames"][1][2])
        self.assertIs(sim.update_free_movement, step)

    def test_missing_native_checks_or_tick_evidence_fail(self):
        stats = dict(outdoor=dict(verified=1, batches=1, probes=2),
                     schedule=dict(verified=3, routines=2, boundaries=1, ticks=1),
                     activity=dict(queries=4, verified=4))
        run = dict(movement=dict(moving_frames=10), script_backlog_minutes=0, frames=10,
                   ai_local_path=dict(requests=1, candidate_cost_queries=2),
                   phases={"npcs.tick_update": dict(count=1)})
        events = dict(ticks=["clock"], paths=["route"], frames=[None] * (10 + crowds.WARMUP))
        crowds._validate(stats, run, events)
        for key, field in (("schedule", "ticks"), ("outdoor", "probes"),
                           ("activity", "verified"), ("outdoor", "verified")):
            with self.subTest(key=key, field=field), patch.dict(stats[key], {field: 0}):
                with self.assertRaises(AssertionError):
                    crowds._validate(stats, run, events)
        with self.assertRaises(AssertionError):
            crowds._validate(stats, run, dict(events, ticks=[]))
        with self.assertRaises(AssertionError):
            crowds._validate(stats, run, dict(events, frames=[]))
        with patch.dict(stats["outdoor"], probes=1), self.assertRaises(AssertionError):
            crowds._validate(stats, run, None)
        with patch.dict(stats["outdoor"], errors=1), self.assertRaises(AssertionError):
            crowds._validate(stats, run, None)
