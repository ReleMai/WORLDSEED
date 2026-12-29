from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from worldseed.systems.route_planner import RegionalRoutePlan, RoutePlanner
from worldseed.systems.ai import NPCSystem
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.state import ClaimMonumentState, FactionState, LivingWorldState, NPCState, SettlementState
from worldseed.systems.territory import TerritorySystem, monument_effective_control
from worldseed.ui.screens import faction_detail_screen, faction_screen


class StubWorld:
    def __init__(self, seed=b"territory-tests"):
        self.generator = SimpleNamespace(world_seed=seed)
        self.delta_source = SimpleNamespace()
        self.routegen_version = 3

    def is_passable(self, _pos):
        return True

    def environment_at(self, _pos):
        return SimpleNamespace(slope=0, flood_risk=0, open_water=False)


class StubRegionPlanner:
    def plan(self, rx, ry, persist=True):
        return SimpleNamespace(
            route_value=82, crossing_value=48 + (abs(rx) % 3) * 8,
            defensibility=55 + (abs(ry) % 3) * 7, relief=0,
            waters=(SimpleNamespace(direction="east", river_class=1, water_kind="river", offset=128),),
            control_potential="crossroads", settlement_present=False,
            dominant_biome="grassland",
        )


def town(uid, rx, ry, faction):
    return SettlementState(
        uid=uid, name=uid, region_x=rx, region_y=ry,
        x=rx * 512 + 256, y=ry * 512 + 256, population=160,
        culture_id=f"culture:{faction}", religion_id="religion:test",
        faction_id=faction,
    )


class TerritoryClaimTests(unittest.TestCase):
    def make_state(self):
        state = LivingWorldState()
        state.factions["faction:a"] = FactionState("faction:a", "River League", "culture:a", prominence=75)
        state.factions["faction:b"] = FactionState("faction:b", "Iron March", "culture:b", prominence=70)
        a = town("settlement:a", 0, 0, "faction:a")
        b = town("settlement:b", 6, 0, "faction:b")
        state.settlements = {a.uid: a, b.uid: b}
        return state

    def plans(self):
        return [RegionalRoutePlan(
            "route:test", 3, "settlement:a", "settlement:b",
            region_path=[(x, 0) for x in range(7)], route_class="road",
        )]

    def test_generated_sites_are_deterministic_spaced_and_order_independent(self):
        world = StubWorld()
        first = TerritorySystem(world, self.make_state(), StubRegionPlanner())
        second = TerritorySystem(world, self.make_state(), StubRegionPlanner())
        rows_a = first.prepare_sites(self.plans())
        rows_b = second.prepare_sites(list(reversed(self.plans())))
        fingerprint_a = [(m.uid, m.region_x, m.region_y, m.x, m.y, m.monument_type) for m in rows_a]
        fingerprint_b = [(m.uid, m.region_x, m.region_y, m.x, m.y, m.monument_type) for m in rows_b]
        self.assertEqual(fingerprint_a, fingerprint_b)
        self.assertGreater(len(rows_a), 1)
        for i, left in enumerate(rows_a):
            for right in rows_a[i + 1:]:
                self.assertGreaterEqual(max(abs(left.region_x-right.region_x), abs(left.region_y-right.region_y)), 2)

    def test_network_defers_exact_cells_until_region_activation_even_without_new_roads(self):
        world, state, regions = StubWorld(), self.make_state(), StubRegionPlanner()
        territory = TerritorySystem(world, state, regions)
        planner = RoutePlanner(world, state, regions, version=4)
        planner.attach_territory(territory)
        world.is_passable = Mock(side_effect=AssertionError("distant terrain read"))
        plans = planner.sync_network(state.settlements.values())
        self.assertTrue(plans)
        sites = list(state.claim_monuments.values())
        self.assertGreater(len(sites), 1)
        self.assertTrue(all(m.placement_pending for m in sites))
        self.assertFalse(state.discovered_sites)
        self.assertIsNone(planner.territory_target_for_settlement("settlement:a"))

        # An old claim still needs a usable cell when this refresh selects no roads.
        first = min(sites, key=lambda site: abs(site.region_x) + abs(site.region_y))
        world.is_passable = Mock(return_value=True)
        planner.sync([], (first.region_x, first.region_y))
        world.is_passable.assert_called_once()
        self.assertFalse(first.placement_pending)
        self.assertTrue(all(m.placement_pending for m in sites if m is not first))
        self.assertIs(planner.territory_target_for_settlement("settlement:a"), first)
        world.is_passable = Mock(side_effect=AssertionError("already bound or distant"))
        planner.sync_network(reversed(list(state.settlements.values())))
        self.assertIs(state.claim_monuments[first.uid], first)
        self.assertFalse(state.discovered_sites)

    def test_deferred_binding_matches_eager_search_after_reload_in_reverse_order(self):
        world, state, regions = StubWorld(), self.make_state(), StubRegionPlanner()
        territory = TerritorySystem(world, state, regions)
        sites = territory.prepare_sites(self.plans(), regional_only=True)
        anchors = {(m.x, m.y) for m in sites}
        world.is_passable = lambda p: (p.x, p.y) not in anchors
        reference = TerritorySystem(world, self.make_state(), regions)
        expected = reference.prepare_sites(self.plans())
        self.assertTrue(all((m.x, m.y) not in anchors for m in expected))
        for system in (territory, reference):
            system.damage(sites[0].uid, 23, 540, "flood")
            system.state.claim_monuments[sites[0].uid].controller_faction_id = "faction:a"

        loaded = LivingWorldState.from_dict(state.to_dict())
        self.assertEqual(loaded.claim_monuments, state.claim_monuments)
        self.assertEqual(validate_sim_state(loaded.to_dict()), [])
        resumed = TerritorySystem(world, loaded, regions)
        for site in reversed(sites):
            resumed.materialize_region(site.region_x, site.region_y)
        self.assertEqual(loaded.claim_monuments, reference.state.claim_monuments)
        self.assertEqual(LivingWorldState.from_dict(loaded.to_dict()).claim_monuments, loaded.claim_monuments)

    def test_fully_blocked_claim_stays_pending_until_there_is_a_legal_cell(self):
        world, state = StubWorld(), self.make_state()
        territory = TerritorySystem(world, state, StubRegionPlanner())
        site = territory.prepare_sites(self.plans(), regional_only=True)[0]
        anchor = site.x, site.y
        world.is_passable = Mock(return_value=False)
        territory.materialize_region(site.region_x, site.region_y)
        self.assertTrue(site.placement_pending)
        self.assertEqual((site.x, site.y), anchor)
        self.assertGreater(world.is_passable.call_count, 0)
        self.assertLessEqual(world.is_passable.call_count, 25 * 25)
        dry = site.x + 1, site.y - 1
        world.is_passable = lambda p: (p.x, p.y) == dry
        territory.materialize_region(site.region_x, site.region_y)
        self.assertFalse(site.placement_pending)
        self.assertEqual((site.x, site.y), dry)

    def test_unprepared_watershed_cannot_trigger_a_drainage_solve(self):
        world = StubWorld()
        world.generator.hydrology = SimpleNamespace(
            domain_for_world=lambda x, y: (x // 1024, y // 1024), cached_domain=Mock(return_value=None))
        territory = TerritorySystem(world, self.make_state(), StubRegionPlanner())
        site = territory.prepare_sites(self.plans(), regional_only=True)[0]
        world.is_passable = Mock(return_value=True)
        territory.materialize_region(site.region_x, site.region_y)
        world.is_passable.assert_not_called()
        self.assertTrue(site.placement_pending)
        world.generator.hydrology.cached_domain.return_value = object()
        territory.materialize_region(site.region_x, site.region_y)
        world.is_passable.assert_called_once()
        self.assertFalse(site.placement_pending)

    def test_surfacing_retries_binding_once_without_rebuilding_routes(self):
        from tests.test_homestead_safety import prepared_engine

        sim, _ = prepared_engine(self)
        sim._nearby_region_key = (0, 0)
        sim._nearby_ecology_key = (0, 0, -1)
        with (patch.object(sim.route_planner, "sync", side_effect=AssertionError("region already active")),
              patch.object(sim.ecology, "materialize_near"),
              patch.object(sim.ecology, "dematerialize_far"),
              patch.object(sim.territory, "materialize_region") as bind):
            sim._ensure_nearby_world(sim.player_pos)
            sim._ensure_nearby_world(sim.player_pos.moved(1, 0))
        bind.assert_called_once_with(0, 0)

    def test_legacy_cells_stay_fixed_and_pending_flag_must_be_boolean(self):
        world, state = StubWorld(), self.make_state()
        site = TerritorySystem(world, state, StubRegionPlanner()).prepare_sites(self.plans())[0]
        raw = state.to_dict()
        row = raw["claim_monuments"][site.uid]
        del row["placement_pending"]
        self.assertEqual(validate_sim_state(raw), [])
        loaded = LivingWorldState.from_dict(raw)
        world.is_passable = Mock(side_effect=AssertionError("legacy cell was rerolled"))
        TerritorySystem(world, loaded, StubRegionPlanner()).materialize_region(site.region_x, site.region_y)
        self.assertEqual(loaded.claim_monuments[site.uid], site)
        self.assertFalse(loaded.claim_monuments[site.uid].placement_pending)
        for invalid in (0, 1, "false", None):
            with self.subTest(value=invalid):
                row["placement_pending"] = invalid
                self.assertIn(f"invalid claim monument placement_pending: {site.uid}", validate_sim_state(raw))
        row["placement_pending"] = True
        row["discovered_by"] = ["player"]
        self.assertIn(f"unplaced claim monument already discovered: {site.uid}", validate_sim_state(raw))
        row["discovered_by"] = []
        raw["discovered_sites"] = [site.uid]
        self.assertIn(f"unplaced claim monument already discovered: {site.uid}", validate_sim_state(raw))

    def test_capture_requires_sustained_presence_and_round_trips(self):
        state = self.make_state()
        territory = TerritorySystem(StubWorld(), state, StubRegionPlanner())
        monument = territory.prepare_sites(self.plans())[0]
        for day in range(4):
            territory.record_presence(monument.uid, "faction:a", 40)
            territory.daily_update((day + 1) * 1440)
            self.assertEqual(monument.controller_faction_id, "")
        territory.record_presence(monument.uid, "faction:a", 40)
        territory.daily_update(5 * 1440)
        self.assertEqual(monument.controller_faction_id, "faction:a")
        self.assertGreater(monument.supply_level, 0)
        restored = LivingWorldState.from_dict(state.to_dict())
        self.assertEqual(restored.claim_monuments[monument.uid], monument)
        self.assertEqual(validate_sim_state(restored.to_dict()), [])
        broken = restored.to_dict()
        broken["claim_monuments"][monument.uid]["controller_faction_id"] = "faction:missing"
        self.assertIn(
            f"orphan claim monument controller: {monument.uid}->faction:missing",
            validate_sim_state(broken),
        )

    def test_monument_power_feeds_route_cost_control_and_damage_removes_it(self):
        state = self.make_state()
        world = StubWorld()
        region_planner = StubRegionPlanner()
        territory = TerritorySystem(world, state, region_planner)
        monument = territory.prepare_sites(self.plans())[0]
        monument.controller_faction_id = "faction:a"
        monument.supply_level = 100
        monument.garrison_strength = 100
        planner = RoutePlanner(world, state, region_planner, version=3)
        planner.attach_territory(territory)
        planner._active_plans = {self.plans()[0].uid: self.plans()[0]}
        planner.refresh_territory_control()
        token = f"{monument.region_x},{monument.region_y}"
        powered = state.factions["faction:a"].influence_regions[token]
        self.assertGreater(monument_effective_control(monument), 0)
        self.assertEqual(state.territory_control[token].controller_faction_id, "faction:a")
        territory.damage(monument.uid, 100, 10, "sabotage")
        planner.refresh_territory_control()
        self.assertEqual(monument_effective_control(monument), 0)
        self.assertLessEqual(state.factions["faction:a"].influence_regions.get(token, 0), powered)

    def test_guard_physically_travels_then_contributes_capture_presence(self):
        state = self.make_state()
        town_a = state.settlements["settlement:a"]
        monument = ClaimMonumentState("monument:near", "claim_stone", 0, 0, 1, 0, 90, 36, 1)
        state.claim_monuments[monument.uid] = monument
        guard = NPCState(
            "npc:guard", "Mara", 31, "guard", [], 0, 0, 0,
            settlement_id=town_a.uid, faction_id="faction:a", home_id="home", workplace_id="watch",
        )
        state.npcs[guard.uid] = guard
        territory = TerritorySystem(StubWorld(), state, StubRegionPlanner())
        # Physical guard movement requires the same passability authority as gameplay.
        ai = NPCSystem(state, b"guard-territory", SimpleNamespace(record=lambda *args, **kwargs: None), world=StubWorld())
        ai.attach_territory(territory)
        ai.attach_route_planner(SimpleNamespace(
            territory_target_for_settlement=lambda _uid: monument,
            patrol_destination_for_settlement=lambda _uid: None,
        ))
        ai.generate_plan(guard, town_a, 0, "guard")
        self.assertEqual(guard.tasks[-1]["action"], "territory_guard")
        ai.tick_update(5, SimpleNamespace(x=0, y=0, z=0))
        self.assertEqual((guard.x, guard.y), (1, 0))
        # Dev55 guard duty has a full hour of physical presence, starting on
        # the next fixed tick after arrival; an hourly decision is not a
        # shortcut through that duration.
        player_pos = SimpleNamespace(x=0, y=0, z=0)
        for minute in range(10, 70, 5):
            ai.tick_update(minute, player_pos)
            if minute == 60:
                ai.decision_update(minute, player_pos)
        self.assertEqual(guard.tasks[0]["action"], "territory_guard")
        self.assertEqual(guard.tasks[0]["complete_minute"], 70)
        territory.daily_update(65)
        self.assertEqual(monument.capture_progress, 0)
        ai.tick_update(70, player_pos)
        self.assertFalse(guard.tasks)
        territory.daily_update(1440)
        self.assertGreater(monument.capture_progress, 0)

    def test_faction_ui_is_observational_and_hides_undiscovered_monuments(self):
        state = self.make_state()
        known = ClaimMonumentState(
            "monument:known", "watch_monument", 1, 0, 600, 200, 110, 52, 2,
            controller_faction_id="faction:a", supply_level=70, garrison_strength=25,
        )
        hidden = ClaimMonumentState(
            "monument:hidden", "regional_stronghold", 2, 0, 1100, 200, 190, 90, 4,
            controller_faction_id="faction:a", supply_level=90, garrison_strength=80,
        )
        state.claim_monuments = {known.uid: known, hidden.uid: hidden}
        state.discovered_factions = ["faction:a"]
        state.discovered_sites = [known.uid]
        sim = SimpleNamespace(
            state=state,
            known_faction_ids=lambda: {"faction:a"},
            known_npc_ids=lambda: set(),
            known_site_ids=lambda: {known.uid},
            known_factions=lambda: [state.factions["faction:a"]],
            known_settlements=lambda: [],
            known_npcs=lambda: [],
        )
        before = state.to_dict()
        summary = faction_screen(sim)
        detail = faction_detail_screen(sim, "faction:a")
        self.assertIn("known claim monuments: 1", summary)
        self.assertIn("watch monument", detail)
        self.assertNotIn("regional stronghold", detail)
        self.assertEqual(state.to_dict(), before)


if __name__ == "__main__":
    unittest.main()
