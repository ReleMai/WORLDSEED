"""Hand and foot fittings occupy physical units, including older paired sets."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import EquipCommand, UnequipCommand
from worldseed.systems.gear_slots import fits, storage_key


HANDS = ("left_hand", "right_hand")
FEET = ("left_foot", "right_foot")
GLOVE = "core:leather_glove"
BOOT = "core:walking_boot"
SHOE = "core:hide_shoe"


class SidedEquipment(TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        self.pid = self.sim.player_id
        self.inv = self.sim.entities.get(self.pid, Inventory)
        self.inv.items.clear()

    def issue(self, command):
        # No need to generate adjacent regions to dress a stationary actor.
        with patch.object(self.sim, "_ensure_nearby_world"):
            self.sim.execute(command)

    def equip(self, iid, side=""):
        self.issue(EquipCommand(self.pid, iid, side))

    def remove(self, side):
        self.issue(UnequipCommand(self.pid, side))

    def stock(self):
        return Counter(self.inv.items) + Counter(self.sim.state.player_equipment.values())

    def armor(self, side):
        return self.sim.combat._player_armor(side)[0]

    def test_every_hand_and_foot_item_fits_from_either_side(self):
        slots = self.sim.state.player_equipment
        tested = set()
        for item in self.sim.registry.items.values():
            if item.equip_slot not in (*HANDS, *FEET, "hands"):
                continue
            tested.add(item.id)
            sides = FEET if item.equip_slot in FEET else HANDS
            self.assertEqual(set(fits(item)), set(sides))
            for side, other in (sides, sides[::-1]):
                with self.subTest(item=item.id, side=side):
                    self.inv.add(item.id, 1)
                    self.equip(item.id, side)
                    paired = item.equip_slot == "hands"
                    self.assertEqual(slots, {"hands" if paired else side: item.id})
                    self.assertEqual(self.inv.count(item.id), 0)
                    self.assertEqual(self.armor(side) > 0, item.armor > 0)
                    self.assertEqual(self.armor(other), self.armor(side) if paired else 0)
                    self.remove(other if paired else side)
                    self.assertFalse(slots)
                    # A second request against the other half cannot mint a copy.
                    self.remove(side)
                    self.assertEqual(self.inv.items, {item.id: 1})
                    self.inv.remove(item.id, 1)
        self.assertLessEqual({GLOVE, BOOT, SHOE, "core:riveted_work_gloves",
                              "core:plated_mining_gauntlets", "core:wool_lined_mitts",
                              "core:leather_bracers", "core:layered_hunter_bracers"}, tested)

    def test_mixed_shoes_keep_other_side_protected_through_swaps_and_removal(self):
        slots = self.sim.state.player_equipment
        self.inv.items = {BOOT: 2, SHOE: 1}
        initial = self.stock()
        self.equip(BOOT, "right_foot")
        self.equip(SHOE)
        self.assertEqual(slots, {"right_foot": BOOT, "left_foot": SHOE})
        self.assertEqual(self.armor("left_foot"), 0)
        protected = self.armor("right_foot")
        self.assertGreater(protected, 0)
        self.assertEqual(self.armor("right_leg"), 0)
        self.equip(BOOT, "left_hand")
        self.assertNotIn("left_hand", slots)
        self.equip(BOOT, "left_foot")
        self.assertEqual(self.inv.items, {SHOE: 1})
        self.assertEqual(self.armor("left_foot"), protected)
        self.remove("left_foot")
        self.assertEqual(slots, {"right_foot": BOOT})
        self.assertEqual(self.armor("right_foot"), protected)
        self.assertEqual(self.armor("left_foot"), 0)
        self.assertEqual(self.stock(), initial)

    def test_two_glove_instances_take_separate_wear_and_survive_pair_displacement(self):
        sim = self.sim
        pair = "core:riveted_work_gloves"
        self.inv.items = {GLOVE: 2, pair: 1}
        initial = self.stock()
        for grade in (50, 95):
            sim.artifacts.create(GLOVE, "tanner", 0, quality_hint=grade)
        gloves = sim.artifacts.trade_candidates(GLOVE, "player")
        joined = sim.artifacts.create(pair, "smith", 0)
        self.equip(GLOVE, "right_hand")
        self.equip(GLOVE)
        worn = sim.state.player_equipped_artifacts
        self.assertEqual(worn, {"right_hand": gloves[0].uid, "left_hand": gloves[1].uid})
        self.assertGreater(self.armor("left_hand"), self.armor("right_hand"))
        sim.combat.resolve_player_hit(sim.entities.get(self.pid, Vitals), "right_hand",
                                      12, "cut", "melee", sim.turn)
        self.assertLess(gloves[0].condition, 100)
        self.assertEqual(gloves[1].condition, 100)
        self.remove("left_hand")
        self.assertEqual(worn, {"right_hand": gloves[0].uid})
        self.assertEqual(sim.artifacts.trade_candidates(GLOVE, "player"), [gloves[1]])
        self.equip(GLOVE, "left_hand")
        self.equip(pair, "right_hand")
        self.assertEqual(worn, {"hands": joined.uid})
        self.assertEqual(sim.artifacts.trade_candidates(GLOVE, "player"), gloves)
        self.assertEqual(self.stock(), initial)
        self.equip(GLOVE, "left_hand")
        self.assertEqual(worn, {"left_hand": gloves[0].uid})
        self.assertEqual(sim.state.player_equipment, {"left_hand": GLOVE})
        self.assertEqual(sim.artifacts.trade_candidates(pair, "player"), [joined])
        self.assertEqual(self.stock(), initial)

    def test_legacy_pair_and_separate_boots_round_trip_without_duplicating_artifacts(self):
        pair = "core:plated_mining_gauntlets"
        piece = self.sim.artifacts.create(pair, "smith", 0)
        self.sim.state.player_equipment = {"hands": pair, "left_foot": SHOE, "right_foot": BOOT}
        self.sim.state.player_equipped_artifacts = {"hands": piece.uid}
        initial = self.stock()
        self.sim, self.db = reload_engine(self, self.sim, self.db)
        self.inv = self.sim.entities.get(self.pid, Inventory)
        state = self.sim.state
        for side in HANDS:
            self.assertEqual(storage_key(state.player_equipment, side), "hands")
            self.assertGreater(self.armor(side), 0)
        self.remove("right_hand")
        self.remove("left_hand")
        self.assertEqual(self.inv.items, {pair: 1})
        self.assertFalse(state.player_equipped_artifacts)
        self.assertEqual(state.player_equipment, {"left_foot": SHOE, "right_foot": BOOT})
        self.assertEqual([a.uid for a in self.sim.artifacts.trade_candidates(pair, "player")], [piece.uid])
        self.assertEqual(self.stock(), initial)
