"""Arrow crafting, selection, combat and recovery share the same stack ID."""
from copy import deepcopy
from unittest import TestCase

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import RangedAttackCommand, ReadyWeaponCommand, TacticalCommand
from worldseed.systems import arrows, combat_perks, crafting_variants, encounter, fighting
from worldseed.systems.state import CreatureState, LivingWorldState, NPCState, pos_key
from worldseed.ui import screens, unfinished


class ArrowStacks(TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        self.sim._ensure_nearby_world = lambda *a, **kw: None
        self.inv = self.sim.entities.get(1, Inventory)
        self.state = self.sim.state
        self.bow = self.sim.registry.items["core:short_bow"]
        self.inv.add(self.bow.id, 1)
        self.inv.add(arrows.STANDARD, 2)
        self.sim.execute(ReadyWeaponCommand(1, self.bow.id))

    def select(self, iid):
        self.inv.add(iid, 1)
        self.sim.execute(ReadyWeaponCommand(1, iid))
        self.assertEqual(self.sim.combat.readied_weapon(self.inv).ammo_item, iid)
        self.assertEqual(self.state.player_readied_weapon, self.bow.id)

    def test_all_materials_match_the_workbench_and_batch_bill(self):
        reg, craft = self.sim.registry, self.sim.crafting
        self.state.player_readied_weapon = "core:stone_knife"
        self.assertEqual(len(arrows.STACKS), 36)
        made = set()
        prices = {
            "auto": {"core:stone_flake": 1},
            "crude_metal": {"core:metal_scraps": 3},
            "copper": {"core:copper_ingot": 1},
            "iron": {"core:iron_bloom": 1},
            "bronze": {"core:copper_ingot": 1, "core:metal_scraps": 2},
            "steel": {"core:steel_billet": 1},
        }
        for base, head in arrows.BASES.items():
            recipe = reg.recipes[base]
            for tier in ("auto", *crafting_variants.METALS):
                with self.subTest(head=head, tier=tier):
                    iid = arrows.product(base, tier)
                    made.add(iid)
                    order = crafting_variants.select(recipe, reg, tier)
                    unchanged = {key: n for key, n in recipe.inputs.items() if key != "core:stone_flake"}
                    self.assertEqual(order.inputs, {**unchanged, **prices[tier]})
                    stock = {item: 2*n for item, n in order.inputs.items()}
                    bag = Inventory({"core:stone_knife": 1, **stock})
                    before = deepcopy(bag.items), deepcopy(self.state.to_dict())
                    ui = app._recipe_ui_data(reg, self.sim, bag, [recipe], material_preference=tier)
                    quote = ui["recipes"][base]
                    self.assertEqual(before, (bag.items, self.state.to_dict()))
                    self.assertEqual(quote["max_batches"], 2)
                    self.assertEqual(quote["outputs"][0]["id"], iid)
                    self.assertEqual(quote["outputs"][0]["material"], reg.items[iid].material)
                    ok, note, _ = craft.craft(base, bag, set(), preference=tier, batches=2)
                    self.assertTrue(ok, note)
                    self.assertEqual(bag.items, {"core:stone_knife": 1, iid: 8})
        self.assertEqual(made, set(arrows.STACKS))
        self.assertFalse(self.state.artifacts)

    def test_discovery_teaches_each_pattern_without_permanent_ammunition_artifacts(self):
        self.state.player_crafting_discovery_enabled = True
        for rid in arrows.BASES:
            recipe = self.sim.registry.recipes[rid]
            pack = Inventory(dict(recipe.inputs))
            trial = self.sim.crafting.discovery_signature(recipe)
            ok, note, _ = self.sim.crafting.combine_in_pot(trial, pack, self.sim.seed)
            self.assertTrue(ok, note)
            self.assertIn(rid, self.state.player_discovered_recipes)
            self.assertEqual(pack.items, recipe.inputs)
        self.assertFalse(self.state.artifacts)

    def test_reserved_heads_and_selected_stack_round_trip(self):
        sim = self.sim
        for iid in ("stone_knife", "shaft_bundle", "feather_fletching", "stone_flake",
                    "resin_lumps", "copper_ingot"):
            self.inv.add("core:" + iid, 1)
        self.inv.add("core:metal_scraps", 2)
        sim.execute(ReadyWeaponCommand(1, "core:stone_knife"))
        rid = "core:flame_arrow"
        ok, note, _ = sim.crafting.craft(rid, self.inv, set(), preference="bronze", reserve_minutes=10)
        self.assertTrue(ok, note)
        self.assertEqual(self.inv.count("core:stone_flake"), 1)
        self.assertEqual(self.inv.count("core:copper_ingot"), 0)
        self.assertEqual(self.inv.count("core:metal_scraps"), 0)
        _, slot = next(unfinished.pack(sim.registry, self.inv))
        self.assertEqual(slot["iid"], "core:bronze_flame_arrow")
        sim.crafting.state = LivingWorldState.from_dict(self.state.to_dict())
        sim.crafting.state.player_unfinished_crafts[rid]["spent"] = 10
        self.assertTrue(sim.crafting.finish_project(rid, self.inv, 10)[0])
        self.assertEqual(self.inv.count("core:bronze_flame_arrow"), 4)

    def test_pack_and_save_keep_choice_without_equipping_or_granting_a_unit(self):
        sim, iid = self.sim, "core:iron_poisoned_arrow"
        self.inv.add(iid, 3)
        before = deepcopy(self.state.to_dict())
        pack = app._inventory_ui_data(sim.registry, self.inv, sim)
        self.assertEqual(pack["items"][iid]["use_label"], "Select arrows")
        self.assertEqual(self.state.to_dict(), before)
        self.select(iid)
        self.assertEqual(self.inv.count(iid), 4)
        self.assertEqual(self.bow.ammo_item, arrows.STANDARD)
        sim.execute(ReadyWeaponCommand(1, "core:steel_flame_arrow"))
        self.assertEqual(self.state.player_arrow, iid)
        raw = self.state.to_dict()
        self.db.save_state(turn=sim.turn, tile_deltas={}, player_id=1, position=sim.player_pos,
                           inventory=self.inv.items, sim_state=raw)
        self.assertEqual(self.db.verify(), [])
        self.assertEqual(LivingWorldState.from_dict(self.db.load_sim_state()).player_arrow, iid)
        raw["player_arrow"] = "core:sling_stone"
        self.assertIn("invalid arrow selection", validate_sim_state(raw))
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)
        del raw["player_arrow"]
        self.assertEqual(LivingWorldState.from_dict(raw).player_arrow, "")
        sling = sim.registry.items["core:sling"]
        self.assertIs(arrows.loaded(self.state, sling), sling)
        self.assertEqual(arrows.loaded(self.state, sim.registry.items["core:brigand_bow"]).ammo_item, iid)

    def test_npc_has_its_own_moves_and_cannot_use_the_player_arrow_perks(self):
        npc = NPCState("hunter", "Iva", 25, "hunter", [], 9, 10, 0, "", "",
                       inventory={self.bow.id: 1}, equipment={"hand": self.bow.id})
        self.select("core:steel_blunt_arrow")
        weapon = fighting.npc_weapon(self.sim, npc)
        move = next(m for m in fighting.moves(self.sim, weapon, npc) if m.name == "Shoot")
        self.assertFalse(move.stun)
        self.assertFalse(arrows.effects(weapon))
        self.assertEqual(weapon.ammo_item, arrows.STANDARD)

    def test_invalid_and_empty_selections_cannot_spend_another_stack(self):
        sim = self.sim
        beast = CreatureState("wild", "core:brown_bear", 9, 6, 0, 200)
        self.state.creatures[beast.uid] = beast
        before = dict(self.inv.items)
        for iid in ("core:sling_stone", "core:bronze_bodkin_arrow"):
            self.state.player_arrow = iid
            sim._ranged_attack(RangedAttackCommand(1, beast.uid))
            cmd = TacticalCommand(1, beast.uid, weapon_id=self.bow.id, part="torso", move="Shoot")
            self.assertIsInstance(encounter._strike(sim, cmd, beast), str)
            self.assertEqual(self.inv.items, before)
            self.assertFalse(beast.wounds)

    def test_free_aim_hunt_spends_and_recovers_just_the_selected_arrow(self):
        sim, iid = self.sim, "core:steel_poisoned_arrow"
        self.select(iid)
        beast = CreatureState("wild", "core:brown_bear", 9, 6, 0, 200, stamina=100)
        self.state.creatures[beast.uid] = beast
        sim.turn = next(i for i in range(1000) if hash_u64(
            sim.seed, "projectile-recovery", i, self.bow.id, beast.uid, 9, 6) % 100 < self.bow.recovery_percent
            and PCG32(derive_seed(sim.seed, "ranged-attack", i, beast.uid, 3, self.bow.id,
                                  beast.hp, beast.blood, "center", 0)).randbelow(100) < 10)
        sim._ranged_attack(RangedAttackCommand(1, beast.uid))
        self.assertEqual(beast.stamina, 82)
        self.assertEqual(self.inv.count(iid), 0)
        self.assertEqual([row["item_id"] for row in beast.embedded_projectiles], [iid])
        sim._ranged_attack(RangedAttackCommand(1, beast.uid))
        self.assertEqual(len(beast.wounds), 1)
        self.assertEqual(self.inv.count(arrows.STANDARD), 2)

    def test_tactical_blunt_shot_controls_and_preserves_the_actual_stack(self):
        sim, iid = self.sim, "core:bronze_blunt_arrow"
        self.select(iid)
        pack = app._inventory_ui_data(sim.registry, self.inv, sim)
        self.assertEqual(pack['items'][self.bow.id]['damage_type'], 'blunt')
        detail = screens.item_detail_screen(sim.registry, sim, self.inv, self.bow.id)
        self.assertIn('Blunt damage', detail)
        self.assertIn('Bronze Blunt Arrow', detail)
        beast = CreatureState("wild", "core:brown_bear", 9, 6, 0, 2)
        self.state.creatures[beast.uid] = beast
        sim.visible_tiles_set.add(pos_key(9, 6, 0))
        def favorable(turn):
            rng = PCG32(derive_seed(sim.seed, "tactical-strike", turn, beast.uid,
                                   self.bow.id, "Shoot", "torso", "Normal"))
            return rng.randbelow(100) < self.bow.recovery_percent and rng.randbelow(100) < 5
        sim.turn = next(i for i in range(1000) if favorable(i))
        cmd = TacticalCommand(1, beast.uid, weapon_id=self.bow.id, part="torso", move="Shoot")
        self.assertIsInstance(encounter._strike(sim, cmd, beast), int)
        self.assertEqual((beast.hp, beast.wounds[-1]["bleeding"], beast.wounds[-1]["type"]), (1, 0, "blunt"))
        self.assertEqual(beast.behavior, "unconscious")
        self.assertEqual(beast.embedded_projectiles[-1]["item_id"], iid)
        self.assertEqual(self.inv.count(arrows.STANDARD), 2)
        self.assertEqual(self.inv.count(iid), 0)

    def test_head_effects_match_direct_and_tactical_forecasts(self):
        sim = self.sim
        beast = CreatureState("wild", "core:brown_bear", 9, 6, 0, 200, behavior="charge", charge_momentum=5)
        for head, bonus in (("bodkin", "pierce"), ("poisoned", "pain"), ("flame", "panic"),
                            ("blunt", "stun"), ("tar_dipped", "break")):
            self.select(f"core:copper_{head}_arrow")
            move = next(m for m in fighting.moves(sim, self.bow) if m.name == "Shoot")
            q = fighting.forecast(sim, beast, self.bow, move, "torso", "Normal")
            loaded = sim.combat.readied_weapon(self.inv)
            mods = combat_perks.direct(self.state, beast, loaded, "shot", 3, 100)
            self.assertEqual(q.effects, mods)
            self.assertGreater(mods[bonus], 0)
            self.assertEqual(mods["aim"], 2)
        combat_perks.afflict(sim, beast, mods, False)
        self.assertEqual((beast.charge_momentum, beast.behavior), (0, "staggered"))
