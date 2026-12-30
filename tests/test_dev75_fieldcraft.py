"""One kill, one carried body, one set of products. Real command paths on a prepared map."""
import tempfile
import unittest
from pathlib import Path

from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed.app import GameContext, _save
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import ProcessCarcassCommand, CraftCommand, StartProcessingCommand
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.fieldcraft import body_mass
from worldseed.systems.night_visitors import KINDS
from worldseed.systems.pack_load import player_load
from worldseed.systems.state import (CarcassState, CreatureState, LivingWorldState,
                                     StructureInstance, pos_key)
from worldseed.ui.fieldcraft import choose_action


class FieldcraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.scene = build_fixture("camp", self.reg, Path(folder.name))
        self.addCleanup(self.scene.close)
        self.sim = s = self.scene.sim
        self.pid = s.player_id
        self.state = s.state
        self.pos = s.entities.get(s.player_id, Position)
        self.p = self.pos.value
        self.inv = s.entities.get(s.player_id, Inventory)
        self.inv.items.clear()
        self.inv.add("core:stone_knife", 1)
        self.sim.state.player_readied_weapon = "core:stone_knife"
        self.ctx = GameContext(self.scene.db, s.registry, s.world, s.entities, s, self.pid)

    def command(self, action, uid="body"):
        self.sim.execute(ProcessCarcassCommand(self.pid, uid, action))

    def put(self, kind, uid="body", dx=0):
        c = CarcassState(uid, "core:"+kind, self.p.x+dx, self.p.y, 0, self.sim.clock.minute)
        self.state.carcasses[uid] = c
        return c

    def station(self, name):
        p = self.pos.value
        key = pos_key(p.x+1, p.y, p.z)
        self.state.structures[key] = StructureInstance("core:"+name, p.x+1, p.y, p.z)
        return key

    def test_combat_to_home_table_to_cooked_meal(self):
        s = self.sim
        animal = CreatureState("wild:test", "core:pronghorn", self.p.x+1, self.p.y, 0, 1)
        animal.embedded_projectiles.append({"item_id":"core:wood_arrow"})
        self.state.creatures[animal.uid] = animal
        for turn in range(12):
            s.combat.attack_creature(animal, self.inv, turn)
            if animal.uid not in self.state.creatures:
                break
        uid = next(c.uid for c in self.state.carcasses.values() if c.source_uid == animal.uid)
        old = player_load(self.state, self.reg, self.inv)
        self.command("carry", uid)
        self.assertNotIn(uid, self.state.carcasses)
        self.assertGreater(player_load(self.state, self.reg, self.inv).extra_stamina, old.extra_stamina)
        _save(self.ctx, backup=False)
        self.assertEqual([], self.scene.db.verify())
        loaded = LivingWorldState.from_dict(self.scene.db.load_sim_state())
        self.assertEqual(loaded.carried_carcass, self.state.carried_carcass)
        self.assertNotIn(uid, loaded.carcasses)
        self.assertGreaterEqual(body_mass(loaded.carried_carcass, self.reg), 44000)
        self.pos.value = WorldPos(self.p.x+7, self.p.y)
        self.station("workbench")
        self.command("skin", uid)
        old_arrows = self.inv.count("core:wood_arrow")
        for action in ("butcher","debone"):
            self.command(action, uid)
        self.assertIsNone(self.state.carried_carcass)
        self.assertEqual(old_arrows+1, self.inv.count("core:wood_arrow"))
        for iid in ("fresh_hide","game_haunch","game_ribs","marrow_bone","pronghorn_horn","sinew"):
            self.assertGreater(self.inv.count("core:"+iid), 0, iid)
        self.assertEqual(0, self.inv.count("core:raw_game_meat"))
        self.state.player_discovered_recipes.append("core:game_grill")
        self.station("campfire")
        s.execute(CraftCommand(self.pid, "core:game_grill"))
        self.assertEqual(1, self.inv.count("core:grilled_ribs"), s.log[-1].message)
        self.assertEqual(0, self.inv.count("core:game_ribs"))
        before = dict(self.inv.items)
        self.command("debone", uid)
        self.assertEqual(before, self.inv.items)

    def test_reach_weight_single_slot_and_same_id_on_drop(self):
        initial = self.sim.turn, self.sim.clock.minute
        self.put("moose", "heavy")
        body = self.put("lynx")
        self.put("raccoon", "far", 7)
        for uid in ("far", "heavy"):
            self.command("carry", uid)
            self.assertIsNone(self.state.carried_carcass)
        self.command("skin", "far")
        self.assertEqual(initial, (self.sim.turn, self.sim.clock.minute))
        self.assertFalse(self.state.carcasses["far"].skinned)
        self.command("carry")
        self.pos.value = WorldPos(self.p.x+7, self.p.y)
        self.command("carry", "far")
        self.assertIs(body, self.state.carried_carcass)
        self.command("drop")
        self.assertEqual(self.pos.value.x, body.x)
        self.assertIn(body, self.sim.processing.nearby_carcasses(self.pos.value))
        self.assertNotIn(body, self.sim.processing.nearby_carcasses(self.p))
        self.assertIsNone(self.state.carried_carcass)

    def test_skin_yields_and_practice_are_once_per_body(self):
        for species, expected in (("raccoon", "ringtail_pelt"), ("lynx", "lynx_pelt"), ("mallard", "drake_feathers")):
            self.put(species, species)
            self.command("skin", species)
            self.command("skin", species)
            self.command("butcher", species)
            self.command("debone", species)
            self.assertEqual(1, self.inv.count("core:"+expected))
        self.assertEqual(1, self.sim.player_skill("field_dressing"))
        self.assertGreaterEqual(self.sim.player_skill("butchery"), 1)

    def test_character_sheet_reports_practice_without_training(self):
        from worldseed.ui.screens import equipment_screen
        self.put("lynx")
        self.command("skin")
        before = self.state.to_dict()
        text = equipment_screen(self.sim, self.reg, self.inv, width=64)
        self.assertIn("Field Dressing 0 · 10/30 XP", text)
        self.assertEqual(before, self.state.to_dict())

    def test_death_leaves_the_same_kill_and_gear_at_the_death_cell(self):
        body = self.put("lynx")
        body.embedded_items["core:wood_arrow"] = 1
        self.command("carry")
        self.pos.value = WorldPos(self.p.x+1, self.p.y)
        self.sim._handle_death("fieldcraft check")
        self.assertIsNone(self.state.carried_carcass)
        self.assertIs(self.state.carcasses[body.uid], body)
        self.assertEqual((body.x,body.y,body.z), (self.p.x+1,self.p.y,self.p.z))
        self.assertEqual(body.embedded_items, {"core:wood_arrow":1})

    def test_spoilage_and_cleanup_return_embedded_gear(self):
        c = self.put("mallard")
        c.embedded_items["core:wood_arrow"] = 2
        c.killed_minute -= 3000
        self.command("skin")
        self.assertFalse(c.skinned)
        self.sim.processing.decay(self.sim.clock.minute)
        self.assertNotIn(c.uid, self.state.carcasses)
        self.assertEqual(2, self.state.ground_piles[pos_key(c.x,c.y,c.z)].items["core:wood_arrow"])

    def test_no_spent_inputs_duplicated_by_save_or_second_batch(self):
        key = self.station("drying_rack")
        self.inv.add("core:loin_strips", 6)
        for _ in range(2):
            self.sim.execute(StartProcessingCommand(self.pid,"dry_loins"))
        self.assertEqual(3, self.inv.count("core:loin_strips"))
        self.assertEqual(1, len(self.state.processing_jobs))
        self.sim.advance_offline(500)
        self.sim.processing.complete_due(self.sim.clock.minute)
        self.assertEqual(2, self.state.ground_piles[key].items["core:dried_meat"])

    def test_two_idle_racks_and_lost_station_conserve_the_batch(self):
        p = self.p
        first = self.station("drying_rack")
        other = pos_key(p.x+2,p.y+1,p.z)
        self.state.structures[other] = StructureInstance("core:drying_rack",p.x+2,p.y+1,p.z)
        self.inv.add("core:loin_strips",6)
        for _ in range(2):
            self.sim.execute(StartProcessingCommand(self.pid,"core:dry_loins"))
        self.assertEqual({first,other},{j.station_key for j in self.state.processing_jobs.values()})
        del self.state.structures[first]
        self.sim.processing.complete_due(self.sim.clock.minute+500)
        self.assertEqual({"core:loin_strips":3},self.state.ground_piles[first].items)
        self.assertEqual({"core:dried_meat":2},self.state.ground_piles[other].items)

    def test_job_data_rejects_bad_quantities_unknown_resources_and_shadowing(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            spec = json.loads((DATA_DIR/"preservation.json").read_text(encoding="utf8"))[0]
            for overrides in (dict(minutes=-1), dict(outputs={"core:dried_meat":-2}),
                              dict(inputs={"mod:unknown":1}),dict(station="mod:unknown"),
                              dict(id="bad"),dict(id=spec["id"])):
                row = dict(spec,id="mod:weathering")
                row.update(overrides)
                (folder/"preservation.json").write_text(json.dumps([row]),encoding="utf8")
                with self.assertRaises(ValueError):ContentRegistry.load(DATA_DIR,[folder])

    def test_carried_carcass_verifier_and_legacy_defaults(self):
        self.put("lynx")
        self.command("carry")
        raw = self.state.to_dict()
        self.assertFalse(validate_sim_state(raw))
        raw["carcasses"]["body"] = raw["carried_carcass"]
        self.assertTrue(validate_sim_state(raw))
        legacy = LivingWorldState.from_dict({"clock_minute": 50})
        self.assertIsNone(legacy.carried_carcass)
        self.assertEqual(-2, legacy.last_monster_night)

    def test_missing_knife_preserves_field_dressing_target_and_selection(self):
        from tests.test_dev86_responses import Menu
        self.put("pronghorn", "a")
        self.put("pronghorn", "b")
        self.state.player_readied_weapon = ""
        self.state.player_quick_slots = {"3": "core:stone_knife"}
        term = Menu("pick:b", "pick:butcher", "UI_ACTION:quick:3", "\r")
        self.assertEqual(choose_action(self.sim,term,ctx=self.ctx), ("b","butcher"))
        self.assertEqual(self.state.player_readied_weapon,"core:stone_knife")
        self.assertFalse(self.state.carcasses["b"].butchered)
        self.assertFalse(self.state.carcasses["a"].butchered)

    def test_back_from_dressing_keeps_selection_and_is_observational(self):
        self.put("mallard", "a")
        self.put("pronghorn", "b")
        before = self.state.to_dict()
        term = _fake_term(["DOWN","\r","ESC","\r","\r"], (57,14))
        self.assertEqual(("b","carry"), choose_action(self.sim, term))
        self.assertEqual(before, self.state.to_dict())

    def test_indoor_menu_brings_the_same_carried_kill_to_a_real_workbench(self):
        from worldseed.app import _interior_context_menu
        from worldseed.systems.interior_state import InteriorActor, InteriorFurniture, InteriorPlan
        self.put("pronghorn")
        self.command("carry")
        furniture = InteriorFurniture("fixture:bench","core:joiners_workbench_piece",1000,1000,1200,1000)
        plan = InteriorPlan("interior:bench","work","door:work",self.p.x,self.p.y,0,10000,10000,
                            furniture=[furniture],entry_x=5000,entry_y=9000)
        self.state.interiors[plan.uid] = plan
        self.state.interior_actors["player"] = InteriorActor(plan.uid,1600,2500)
        self.assertIn("core:workbench",self.sim._player_station_ids())
        term = _fake_term(["END","\r","ESC","\r","\r","END","\r"])
        _interior_context_menu(self.ctx,term,1600,2500)
        self.assertTrue(self.state.carried_carcass.butchered)
        self.assertEqual(1,self.inv.count("core:game_haunch"))

    def test_animal_cohorts_deterministic_never_include_night_creatures(self):
        snapshots = []
        for cells in (range(10), reversed(range(10))):
            state = LivingWorldState()
            eco = EcologySystem(state, self.reg, b"night")
            for x in cells:
                eco.ensure_cell(x, 1)
            snapshots.append(state.cohorts)
        self.assertEqual(*snapshots)
        species = {c.species_id for c in snapshots[0].values() if c.count}
        self.assertFalse(species.intersection(KINDS))
        self.assertTrue({"core:pronghorn", "core:mallard", "core:lynx", "core:raccoon"} <= species)

    def visitors(self):
        return [c for c in self.state.creatures.values() if c.species_id in KINDS]

    def test_materializing_after_a_kill_never_overwrites_a_wounded_survivor(self):
        state = LivingWorldState()
        eco = EcologySystem(state, self.reg, b"fish")
        p = WorldPos(33*256,0)
        eco.ensure_cell(33,0)
        state.cohorts["33,0,0:core:pronghorn"].count = 60
        eco.materialize_near(p)
        uid = "wild:33:0:0:core:pronghorn:"
        survivor = state.creatures[uid+"1"]
        survivor.hp = 1
        survivor.embedded_projectiles.append({"item_id":"core:wood_arrow"})
        eco.record_individual_death(state.creatures.pop(uid+"0"))
        eco.materialize_near(p)
        self.assertIs(state.creatures[uid+"1"], survivor)
        self.assertEqual(survivor.hp, 1)
        self.assertEqual(len(survivor.embedded_projectiles), 1)
        self.assertEqual(state.cohorts[survivor.cohort_key].count, 59)

    def test_climate_alone_cannot_found_a_population(self):
        from types import SimpleNamespace
        fields = SimpleNamespace(temperature=32000, moisture=32000)
        tile = SimpleNamespace(terrain_id="core:grass", terrain=SimpleNamespace(passable=True))
        world = SimpleNamespace(tile_at=lambda p:tile,generator=SimpleNamespace(sample_fields=lambda p:fields))
        eco = EcologySystem(LivingWorldState(),self.reg,b"fish",world)
        lynx = self.reg.species["core:lynx"]
        self.assertEqual(0, eco._surface_suitability(1,1,lynx))
        self.assertIsNone(eco._spawn_position(1,1,0,lynx,0))

    def night(self):
        self.state.clock_minute = self.sim.clock.minute = 1199
        self.sim._advance_time(1)
        self.assertEqual(set(KINDS), {c.species_id for c in self.visitors()})

    def test_sunrise_uses_seasonal_clock_removes_monsters_and_frees_arrows(self):
        self.night()
        c = self.visitors()[0]
        self.assertTrue(self.sim.world.prepared_tile_at(WorldPos(c.x,c.y)).terrain.passable)
        c.embedded_projectiles = [{"item_id":"core:wood_arrow"}]
        self.state.player_aim_target = c.uid
        self.sim.visible_tiles_set.add(pos_key(c.x,c.y,0))
        self.sim.ecology.dematerialize_far(WorldPos(self.p.x,self.p.y,-1))
        sunrise = 1440 + self.sim.environment.lighting.at(1440).sunrise_minute
        self.sim._advance_time(sunrise-1-self.sim.clock.minute)
        self.assertEqual(2,len(self.visitors()))
        self.sim._advance_time(1)
        self.assertEqual("", self.state.player_aim_target)
        self.assertFalse(self.visitors())
        self.assertTrue(any(e['kind']=='dawn_burn' for e in self.sim.visual_effects))
        self.assertNotIn(pos_key(c.x,c.y,0),self.state.fires)
        self.assertFalse(any(b.species_id in KINDS for b in self.state.carcasses.values()))
        self.assertEqual(1, self.state.ground_piles[pos_key(c.x,c.y,0)].items["core:wood_arrow"])

    def test_killed_monster_no_meat_no_respawn_and_offline_dawn(self):
        self.night()
        c = self.visitors()[0]
        c.hp = 0
        self.sim.combat.tick_wounds()
        self.assertNotIn(c.uid, self.state.creatures)
        self.sim._advance_time(2)
        self.assertEqual(1, len(self.visitors()))
        self.sim.advance_offline(1500)
        self.assertFalse(self.visitors())
        self.assertFalse(any(b.species_id in KINDS for b in self.state.carcasses.values()))

    def test_realtime_pauses_for_hostiles_and_reloading_cannot_repeat_the_wave(self):
        self.state.clock_minute = self.sim.clock.minute = 1199
        self.assertEqual(1, self.sim.advance_realtime(30))
        self.assertTrue(self.sim.combat_active())
        snapshot = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(snapshot.last_monster_night, 0)
        self.assertEqual([snapshot.creatures[c.uid] for c in self.visitors()], self.visitors())
        self.state.creatures.clear()
        self.sim._advance_time(5)
        self.assertFalse(self.visitors())

    def test_new_recipes_conserve_mass_and_match_npc_jobs(self):
        recipes = [r for r in self.reg.recipes.values() if r.id.startswith("core:game_")]
        self.assertEqual(20, len(recipes))
        jobs = {p.recipe_id:p for p in self.reg.settlement_processes.values()}
        self.assertEqual(12, sum(r.id in jobs for r in recipes))
        for recipe in recipes:
            def grams(items):
                return sum(self.reg.items[iid].mass_g*n for iid,n in items.items())
            self.assertLessEqual(grams(recipe.outputs), grams(recipe.inputs), recipe.id)
            if recipe.id in jobs:
                self.assertEqual(jobs[recipe.id].inputs, recipe.inputs)
                self.assertEqual(jobs[recipe.id].outputs, recipe.outputs)
