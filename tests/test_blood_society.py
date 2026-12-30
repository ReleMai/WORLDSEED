"""Parity at live simulation boundaries, including service failure before mutation."""
from array import array
from copy import deepcopy
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

from tools.blood_terrain.society import society_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry, DiseaseDef
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32
from worldseed.entities.components import Inventory, Vitals
from worldseed.systems import crafting_ingredients, crafting_quality, metabolism, npc_metabolism
from worldseed.systems.building import BuildingSystem
from worldseed.systems.combat import CombatSystem
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.disease import EpidemiologySystem
from worldseed.systems.factions import FactionSystem
from worldseed.systems.family import FamilySystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.migration import MigrationSystem
from worldseed.systems.state import (CreatureState, DiseaseState, FactionState, LivingWorldState, NPCState, RoofState,
                                     SettlementState, StructureInstance, pos_key)


def _session():
    state = LivingWorldState()
    registry = SimpleNamespace(
        structures={"support": SimpleNamespace(tags={"wall", "support"}, support_strength=12),
                    "roof": SimpleNamespace(load=9)},
        diseases={"fever": DiseaseDef("fever", "Fever", ("waterborne", "vector"), 12, 60,
                                      12, 80, 270, 40, 24, season_bias=("summer",))})
    history = HistorySystem(state)
    seed = b"society"
    town = state.settlements["t"] = SettlementState("t", "Town", 1, -3, 0, 0, 100, "c", "r", "f",
                                                     wealth=13000, stocks={"core:wheat": 12, "core:iron_bloom": 1},
                                                     sanitation=32, homeless=10, law={"tax": 15})
    town.frontier_status = "contested"
    state.factions["f"] = FactionState("f", "First", "c", manpower=2, war_exhaustion=48)
    state.factions["g"] = FactionState("g", "Second", "c", at_war=["f"], war_exhaustion=99)
    state.npcs["n"] = NPCState("n", "Resident", 35, "farmer", [], 0, 0, 0, "t", "f")
    state.roofs["a"] = RoofState("roof", -1, -1, 0, condition=98)
    state.roofs["b"] = RoofState("roof", -1, -1, 1, condition=1)
    state.structures["s"] = StructureInstance("support", -1, -1, 0)
    state.player_wounds = [dict(bleeding=17, severity=69, part="arm"),
                           dict(bleeding=13, severity=70, part="leg")]
    return SimpleNamespace(state=state, combat=CombatSystem(state, registry, seed),
                           building=BuildingSystem(state, registry), crafting=CraftingSystem(state, registry),
                           migration=MigrationSystem(state, seed, history),
                           disease=EpidemiologySystem(state, registry, seed, history),
                           factions=FactionSystem(state, seed, history), family=FamilySystem(state, seed, history))


def _reply(*values):
    return memoryview(array("i", values)), 7


class SocietyAdapterTests(unittest.TestCase):
    def test_invalid_and_missing_replies_fall_back_before_writing_once(self):
        for broken in (TimeoutError(), _reply(98), _reply(-200, 80)):
            sim, expected = _session(), _session()
            client = Mock()
            client.simulation.side_effect = [broken]
            with society_batches(sim, client) as stats:
                self.assertEqual(sim.building.hourly_update(), expected.building.hourly_update())
                sim.factions._fund_factions(list(sim.state.factions.values()), 43200)
                expected.factions._fund_factions(list(expected.state.factions.values()), 43200)
                self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
                self.assertEqual((stats["errors"], stats["fallback"], stats["batches"]), (1, 2, 0))
                self.assertEqual(client.simulation.call_count, 1)

    def test_verify_rejects_plausible_but_wrong_damage_before_commit(self):
        sim = _session()
        client = Mock()
        client.simulation.return_value = _reply(100, 100, 0, 14, 13)
        before, vitals = deepcopy(sim.state.player_wounds), Vitals()
        callback = sim.combat.damage_callback = Mock()
        with society_batches(sim, client, verify=True) as stats:
            with self.assertRaisesRegex(AssertionError, "bleeding"):
                sim.combat.tick_player_wounds(vitals, 3)
        self.assertEqual(sim.state.player_wounds, before)
        self.assertEqual(vitals, Vitals())
        callback.assert_not_called()
        self.assertEqual(stats["verified"], 0)

    def test_scope_identity_restoration_and_unsupported_ranges(self):
        sim, other = _session(), _session()
        client = Mock()
        old = (metabolism.digest, npc_metabolism._hourly_balance, crafting_ingredients._allocate_units)
        with society_batches(sim, client, verify=True) as stats:
            metabolism.spend_hour(other.state.player_metabolism, Vitals(), 60, 0)
            npc_metabolism.advance_hour(other.state.npcs["n"], 60)
            self.assertEqual(sim.combat.melee_hit_chance(None, 10**12, 5, 4, 100), 18)
            self.assertEqual(stats["fallback"], 1)
        client.simulation.assert_not_called()
        self.assertEqual(old, (metabolism.digest, npc_metabolism._hourly_balance, crafting_ingredients._allocate_units))
        self.assertNotIn("_outbreak_counts", vars(sim.disease))
        self.assertNotIn("_fund_factions", vars(sim.factions))
        self.assertNotIn("_advance_bleeding", vars(sim.combat))

    def test_faction_transfer_rejects_minted_revenue_and_reuses_original_state(self):
        sim, expected = _session(), _session()
        client = Mock()
        client.simulation.return_value = _reply(3, 4, 43, 50, 196, 3, 1, 195, 1, 0, 100, 47, 0)
        with society_batches(sim, client) as stats:
            sim.factions._fund_factions(list(sim.state.factions.values()), 43200)
        expected.factions._fund_factions(list(expected.state.factions.values()), 43200)
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class SocietyNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())

    def check_stats(self, stats, *domains):
        self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))
        self.assertEqual(stats["verified"], stats["batches"])
        for domain in domains:
            self.assertGreater(stats[domain], 0, domain)

    def test_digestion_effort_deficit_and_resident_hour(self):
        sim, expected = _session(), _session()

        def run(session):
            body = session.state.player_metabolism
            vitals = Vitals(thirst=76, stamina=60)
            body.update(energy=3190, lean_g=54978, effort=250)
            metabolism.ingest(body, 14, 22, 303, 3, 2, 16, 7, {"fruit": 5})
            while body["stomach_ml"]:
                metabolism.digest(body)
            metabolism.spend_hour(body, vitals, 120, 4)
            body.update(energy=0, protein=0, fat_g=2030, effort=280, fat=14)
            metabolism.spend_hour(body, vitals, 180, -8)
            npc = session.state.npcs["n"]
            npc.thirst = 80
            npc.tasks = [{"kind": "move"}]
            npc.work_hours_today = 3
            metabolism.ingest(npc_metabolism.body_for(npc), 71, 20, 460, 19, 49, 10, 6, {})
            for minute in (60, 60, 120, 360):
                npc_metabolism.advance_hour(npc, minute)
            return vitals

        reference = run(expected)
        with society_batches(sim, self.client, verify=True) as stats:
            self.assertEqual(run(sim), reference)
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertEqual(stats["residents"], 3)
        self.check_stats(stats, "digestion", "survival", "residents")

    def test_hit_chances_clotting_and_one_damage_event(self):
        sim = _session()
        vitals = Vitals()
        callback = sim.combat.damage_callback = Mock()
        weapon = SimpleNamespace(accuracy=4, damage_type="pierce", weapon_class="spear")
        mods = dict(aim=2, focus=4, feint=3)
        with society_batches(sim, self.client, verify=True) as stats:
            for behavior in ("flee", "staggered", "charge", "defend", "display", "regroup", "calm"):
                for mode in ("power", "thrust", "quick", "standard"):
                    sim.combat.melee_hit_chance(weapon, 2, 5, 8, 25, behavior, mode, mods=mods)
                for zone in ("center", "vitals", "legs", "head", "unknown"):
                    sim.combat.ranged_hit_chance(weapon, 6, 6, 4, zone, 16, 19, behavior, mods=mods)
            sim.combat.tick_player_wounds(vitals, 43200, minute=43200)
        callback.assert_called_once()
        self.assertEqual((vitals.hp, vitals.blood, vitals.pain), (0, 0, 100))
        self.assertEqual([w["bleeding"] for w in sim.state.player_wounds], [0, 13])
        self.check_stats(stats, "attacks", "bleeding")

    def test_armor_and_creature_wounds_preserve_organ_rolls_and_callbacks(self):
        sim, expected = _session(), _session()

        def resolve(session):
            combat = session.combat
            combat.registry.species = {"beast": SimpleNamespace(name="Beast", organs={
                "heart": dict(zone="torso", vitality=75, bleed=48),
                "lung": dict(zone="torso", vitality=40, bleed=36)})}
            combat._player_armor = lambda part: (12, ["Mail"])
            session.state.player_wounds.clear()
            events = []
            combat.damage_callback = lambda *args, **kwargs: events.append((args, kwargs))
            vitals = Vitals()
            animal = CreatureState("a", "beast", 0, 0, 0, 250)
            rng = PCG32(95)
            messages = []
            for turn, (damage, kind, mode, controlled) in enumerate((
                    (4, "cut", "standard", False), (9, "blunt", "power", False),
                    (23, "pierce", "thrust", False), (32, "bite", "standard", True))):
                messages.append(combat.resolve_player_hit(vitals, "chest", damage, kind, "melee",
                                                          turn, fracture_chance=27, controlled=controlled))
                messages.append(combat.wound_creature(animal, None, turn, "torso", None, damage, kind,
                                                       mode, rng, 1, controlled=controlled))
            return messages, events, animal, vitals, rng.state

        baseline = resolve(expected)
        with society_batches(sim, self.client, verify=True) as stats:
            result = resolve(sim)
        self.assertEqual(result, baseline)
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertTrue(result[2].wounds[2]["organ"])
        self.assertEqual(result[2].wounds[3]["bleeding"], 0)
        self.check_stats(stats, "player_hits", "creature_hits")

    def test_migration_lexical_ties_war_pressure_and_changing_housing(self):
        sim = _session()
        origin = sim.state.settlements["t"]
        origin.food_stress = 25
        origin.faction_id = "g"
        towns = [origin]
        for uid, dx in (("z", -3), ("a", 3)):
            towns.append(SettlementState(uid, uid, 1 + dx, -3, 0, 0, 30, "c", "r", "f", housing_capacity=34))
        with society_batches(sim, self.client, verify=True) as stats:
            self.assertEqual(sim.migration._destination(origin, towns), (towns[2], 90, 4))
            towns[2].population += 1
            self.assertEqual(sim.migration._destination(origin, towns), (towns[2], 90, 3))
            towns[2].population += 1
            self.assertEqual(sim.migration._destination(origin, towns), (towns[1], 90, 4))
            origin.food_stress = origin.homeless = 0
            self.assertIsNone(sim.migration._destination(origin, towns))
        self.check_stats(stats, "migration")

    def test_illness_deaths_and_military_accounting(self):
        sim, expected = _session(), _session()

        def run(session):
            state = session.state
            town = state.settlements["t"]
            state.settlements["d"] = SettlementState("d", "Deserted", 1, -3, 0, 0, 0, "c", "r", "f",
                                                     stocks={"core:wheat": 12})
            state.npcs["elder"] = NPCState("elder", "Elder", 566, "retired", [], 1, 0, 0, "t", "f", children=["n"])
            state.diseases["illness"] = illness = DiseaseState("fever", 1, -3, 46, 81, 21, settlement_id="t")
            minute = 43200
            disease = session.disease
            scores = tuple(disease._emergence_scores(town, list(disease.registry.diseases.values()), minute))
            disease._aggregate_outbreak(town, illness, minute)
            session.family._mortality(minute)
            session.factions.monthly_update(minute)
            return scores

        reference = run(expected)
        with society_batches(sim, self.client, verify=True) as stats:
            self.assertEqual(run(sim), reference)
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertFalse(sim.state.npcs["elder"].alive)
        self.assertEqual(sim.state.settlements["d"].stocks["core:wheat"], 12)
        self.check_stats(stats, "emergence", "mortality", "outbreaks", "factions")

    def test_craft_residual_assignment_actual_recipes_and_roof_collapse(self):
        sim = _session()
        registry = sim.crafting.registry = ContentRegistry.load(DATA_DIR)
        inv = Inventory({"core:plant_scraps": 3, "core:beachgrass": 1, "core:sinew_cord": 1, "core:stone": 1})
        with society_batches(sim, self.client, verify=True) as stats:
            assign = crafting_ingredients._allocate_units
            supplies = [("flex", 5, ["a", "b"]), ("fixed", 3, ["a"])]
            result = assign(registry, ["a", "b"], supplies, {"a": 3, "b": 5})
            self.assertEqual(result, {"a": {"fixed": 3}, "b": {"flex": 5}})
            rows = [dict(id=name, quality=q, mass_g=500000, qty=500000)
                    for name, q in (("a", 60), ("z", 30), ("z", 70))]
            grade, dominant = crafting_quality._material_grade(registry, rows)
            self.assertEqual(grade, 53)
            self.assertIs(dominant, rows[1])
            self.assertEqual(crafting_quality._finish_grade(registry, grade, 4, 9), 69)
            for rid in ("core:reclaim_plant_fiber", "core:plant_cordage", "core:twist_mixed_cord_line"):
                success, message, _ = sim.crafting.craft(rid, inv, set())
                self.assertTrue(success, message)
            self.assertEqual(inv.items, {"core:stone": 1, "core:fiber_line": 1})
            self.assertEqual(sim.building.hourly_update(), [WorldPos(-1, -1, 1)])
            self.assertEqual(sim.state.roofs["a"].condition, 99)
            sim.state.structures.clear()
            self.assertFalse(sim.building.hourly_update())
            self.assertEqual(sim.state.roofs["a"].condition, 97)
        self.check_stats(stats, "crafting", "construction", "materials", "finishes")

    def test_built_room_escape_roof_threshold_and_prepared_plan_precedence(self):
        sim = _session()
        state, system = sim.state, sim.building
        state.structures.clear()
        state.roofs.clear()
        for name, passable, tags in (("wall", False, ()), ("door", False, ("door",)),
                                     ("Forge", False, ("station",)), ("bed", True, ("bed",))):
            system.registry.structures[name] = SimpleNamespace(passable=passable, tags=tags, name=name)
        pos = WorldPos(-42, 56, -1)

        def key(x, y):
            return pos_key(pos.x + x, pos.y + y, pos.z)

        def place(x, y, name):
            state.structures[key(x, y)] = StructureInstance(name, pos.x+x, pos.y+y, pos.z)

        with society_batches(sim, self.client, verify=True) as stats:
            for limit in (1, 5, 40, 100, 600, 1500):
                self.assertEqual(system.room_at(pos, limit)["classification"], "outdoors")
            for y in range(-2, 3):
                for x in range(-2, 3):
                    if max(abs(x), abs(y)) == 2:
                        place(x, y, "wall")
            place(1, 2, "door")
            place(-2, 1, "Forge")
            self.assertEqual(system.room_at(pos)["classification"], "courtyard")
            for y in (0, 1):
                for x in (-1, 0, 1):
                    state.roofs[key(x, y)] = RoofState("roof", pos.x+x, pos.y+y, pos.z)
            room = system.room_at(pos)
            self.assertEqual((room["classification"], room["stations"], room["roof_percent"]),
                             ("smithy", ["Forge"], 66))
            place(0, 0, "bed")
            self.assertEqual(system.room_at(pos)["classification"], "bedroom")
            del state.structures[key(1, 2)]
            self.assertFalse(system.room_at(pos)["enclosed"])
            before = stats["batches"]
            planned = {"classification": "planned"}
            system.settlement_overlay = SimpleNamespace(room_at=lambda q: planned)
            self.assertIs(system.room_at(pos), planned)
            self.assertEqual(stats["batches"], before)
        self.check_stats(stats, "rooms")
