"""One physical item drives the hand, artwork, effectiveness, wear and save."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.character_models import player_look
from worldseed.sim.commands import ClearReadyWeaponCommand, DropCommand, PickupCommand, RangedAttackCommand, ReadyWeaponCommand
from worldseed.systems import gear_appearance
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.combat import CombatSystem
from worldseed.systems.gear_slots import held_quality
from worldseed.systems.state import CreatureState, LivingWorldState


SWORD = 'core:iron_sword'
AXE = 'core:felling_axe'
SPEAR = 'core:wooden_spear'


def pair(art, inv, iid):
    inv.add(iid, 2)
    return tuple(art.create(iid, 'smith', 100, q, 'core:'+material, origin='craft')
                 for q, material in ((25, 'copper'), (95, 'steel')))


class HandSelection(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.art = ArtifactSystem(self.state, self.reg, b'stack')
        self.combat = CombatSystem(self.state, self.reg, b'stack', self.art)
        self.inv = Inventory()
        self.low, self.high = pair(self.art, self.inv, SWORD)

    def test_lower_ranked_sword_stays_selected_and_takes_wear_until_broken(self):
        before = deepcopy(self.state.to_dict())
        self.assertEqual(gear_appearance.hand_pieces(self.state, SWORD), [self.high, self.low])
        self.assertEqual(before, self.state.to_dict())
        self.combat.ready_weapon(SWORD, self.inv, self.low.uid)
        self.assertEqual(player_look(self.state).material(), self.low.material)
        self.assertEqual(self.art.damage_percent(SWORD), self.art.describe_effects(self.low)['damage_percent'])
        self.assertIs(self.art.wear(SWORD, 'player', 25, 101), self.low)
        self.assertLess(self.low.condition, self.high.condition)
        self.assertIs(self.art.best_owned(SWORD), self.low)
        self.art.wear(SWORD, 'player', 1000, 102)
        self.inv.remove(SWORD, 1)
        self.assertEqual(self.low.owner, 'destroyed')
        self.assertEqual(self.state.player_hand_artifact, '')
        self.assertIs(self.art.best_owned(SWORD), self.high)
        self.assertEqual(player_look(self.state).material(), self.high.material)

    def test_tool_power_and_same_material_copies_follow_uid(self):
        low, high = pair(self.art, self.inv, AXE)
        high.material = low.material
        self.combat.ready_weapon(AXE, self.inv, high.uid)
        power = held_quality(self.state, self.inv, self.reg, 'chop')
        self.combat.ready_weapon(AXE, self.inv, low.uid)
        self.assertLess(held_quality(self.state, self.inv, self.reg, 'chop'), power)
        self.assertIs(gear_appearance.piece_for(self.state, AXE, carried=True), low)
        self.assertIs(self.art.best_owned(SWORD), self.high)
        self.combat.ready_weapon(AXE, self.inv)
        self.assertIs(self.art.best_owned(AXE), high)

    def test_stale_foreign_or_broken_selection_cannot_replace_a_valid_hand(self):
        self.combat.ready_weapon(SWORD, self.inv, self.low.uid)
        other, broken = pair(self.art, self.inv, AXE)
        broken.condition = 0
        self.art.transfer_uid(self.high.uid, 'chest:1', 101, 'Stored')
        for iid, uid in ((SWORD, self.high.uid), (SWORD, other.uid), (AXE, broken.uid),
                         (AXE, 'artifact:missing'), (AXE, None), (AXE, [])):
            self.combat.ready_weapon(iid, self.inv, uid)
            self.assertEqual(self.state.player_hand_artifact, self.low.uid)
        self.state.player_equipped_artifacts['hand'] = other.uid
        self.assertNotIn(other, gear_appearance.hand_pieces(self.state, AXE))
        self.combat.ready_weapon(AXE, self.inv, other.uid)
        self.assertEqual(self.state.player_hand_artifact, self.low.uid)
        self.art.transfer_uid(self.low.uid, 'chest:1', 102, 'Stored')
        self.assertFalse(self.state.player_hand_artifact)
        self.assertIsNone(self.art.best_owned(SWORD))

    def test_unmarked_unit_cannot_borrow_stats_or_be_selected_without_stock(self):
        self.combat.ready_weapon(SWORD, self.inv, self.low.uid)
        self.combat.ready_weapon(SWORD, self.inv, gear_appearance.UNMARKED)
        self.assertIs(self.art.best_owned(SWORD), self.low)
        self.inv.add(SWORD, 1)
        self.combat.ready_weapon(SWORD, self.inv, gear_appearance.UNMARKED)
        self.assertIsNone(self.art.best_owned(SWORD))
        self.assertEqual(self.art.damage_percent(SWORD), 100)
        self.assertFalse(player_look(self.state).material())
        self.assertIsNone(self.art.wear(SWORD, 'player', 50, 102))
        raw = self.state.to_dict()
        self.assertEqual(validate_sim_state(raw, player_inventory=self.inv.items), [])
        self.assertIn('invalid hand equipment instance', validate_sim_state(raw, player_inventory={SWORD:2}))
        self.inv.remove(SWORD, 1)
        gear_appearance.reconcile_hand(self.state, self.inv)
        self.assertIs(self.art.best_owned(SWORD), self.high)

    def test_invalid_save_rejected_and_legacy_hand_works(self):
        self.combat.ready_weapon(SWORD, self.inv, self.low.uid)
        raw = self.state.to_dict()
        self.assertIn('invalid hand equipment instance', validate_sim_state(raw, player_inventory={}))
        for updates in ({'player_hand_artifact':None}, {'player_hand_artifact':'artifact:unknown'},
                        {'player_readied_weapon':AXE}, {'player_equipped_artifacts':{'hand':self.low.uid}}):
            changed = dict(raw, **updates)
            self.assertIn('invalid hand equipment instance', validate_sim_state(changed))
            with self.assertRaisesRegex(ValueError, 'hand equipment'):
                LivingWorldState.from_dict(changed)
        raw.pop('player_hand_artifact')
        legacy = LivingWorldState.from_dict(raw)
        self.assertFalse(legacy.player_hand_artifact)
        self.assertEqual(ArtifactSystem(legacy, self.reg, b'stack').best_owned(SWORD), self.high)

    def test_command_swap_transfer_and_database_round_trip(self):
        sim, db = prepared_engine(self)
        sim._ensure_nearby_world = lambda *a, **kw: None
        inv = sim.entities.get(sim.player_id, Inventory)
        low, high = pair(sim.artifacts, inv, SWORD)
        sim.execute(ReadyWeaponCommand(sim.player_id, SWORD, high.uid))
        sim.execute(ReadyWeaponCommand(sim.player_id, SWORD, low.uid))
        self.assertEqual(sim.state.player_hand_artifact, low.uid)
        self.assertEqual(inv.count(SWORD), 2)
        app._save(app.GameContext(db, sim.registry, sim.world, sim.entities, sim, sim.player_id), backup=False)
        self.assertEqual(db.verify(), [])
        restored = LivingWorldState.from_dict(db.load_sim_state())
        self.assertEqual(gear_appearance.piece_for(restored, SWORD), low)
        # Check the separate persisted inventory, even without a meal ledger.
        db.connection.execute("""UPDATE components SET payload_json='{"items":{}}' WHERE kind='Inventory'""")
        self.assertIn('invalid hand equipment instance', db.verify())
        db.connection.rollback()
        sim.execute(DropCommand(sim.player_id, SWORD, 1))
        self.assertEqual(inv.count(SWORD), 1)
        self.assertEqual(low.owner, 'player')
        self.assertTrue(high.owner.startswith('ground:'))
        # A stale confirmation must not switch pieces or spend another turn.
        turn = sim.turn
        sim.execute(ReadyWeaponCommand(sim.player_id, SWORD, high.uid))
        self.assertEqual(sim.turn, turn)
        self.assertEqual(sim.state.player_hand_artifact, low.uid)
        sim.execute(ClearReadyWeaponCommand(sim.player_id))
        self.assertFalse(sim.state.player_hand_artifact)

    def test_blocked_throw_and_pickup_move_the_selected_spear(self):
        sim, _ = prepared_engine(self)
        inv = sim.entities.get(sim.player_id, Inventory)
        low, high = pair(sim.artifacts, inv, SPEAR)
        sim.combat.ready_weapon(SPEAR, inv, low.uid)
        deer = CreatureState('deer:1', 'core:deer', 12, 9, 0, 65)
        sim.state.creatures[deer.uid] = deer
        flight = SimpleNamespace(stopped_at=sim.player_pos.moved(1, 0), cover_notes=[])
        with patch.object(sim.projectiles, 'resolve', return_value=flight):
            sim._ranged_attack(RangedAttackCommand(sim.player_id, deer.uid))
        self.assertEqual(low.owner, 'ground:10,9,0')
        self.assertEqual(high.owner, 'player')
        self.assertEqual(inv.count(SPEAR), 1)
        self.assertIs(sim.artifacts.best_owned(SPEAR), high)
        sim._pickup(PickupCommand(sim.player_id, 1, 0, SPEAR))
        self.assertEqual(low.owner, 'player')
        self.assertEqual(inv.count(SPEAR), 2)

    def test_thrown_instance_follows_embedded_projectile_to_carcass_and_back(self):
        sim, _ = prepared_engine(self)
        inv = sim.entities.get(sim.player_id, Inventory)
        low, high = pair(sim.artifacts, inv, SPEAR)
        sim.combat.ready_weapon(SPEAR, inv, low.uid)
        deer = CreatureState('deer:1', 'core:deer', 9, 9, 0, 0)
        inv.remove(SPEAR, 1)
        deer.embedded_projectiles.append({'item_id':SPEAR})
        sim.artifacts.release_thrown(SPEAR, inv, sim.player_pos, deer.uid)
        self.assertIs(sim.artifacts.best_owned(SPEAR), high)
        self.assertFalse(sim.state.player_hand_artifact)
        sim.combat._make_carcass(deer, sim.registry.species[deer.species_id])
        uid = next(iter(sim.state.carcasses))
        ok, msg, _ = sim.processing.process_carcass(uid, 'recover', inv, 0, sim.clock.minute, stations=set())
        self.assertTrue(ok, msg)
        self.assertEqual(inv.count(SPEAR), 2)
        self.assertEqual(gear_appearance.hand_pieces(sim.state, SPEAR), [high, low])
