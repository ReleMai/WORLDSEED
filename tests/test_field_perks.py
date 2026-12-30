"""Specialist effects at actual decision points, independent of the book UI."""
import unittest
from types import SimpleNamespace

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.systems import (field_perks, fieldcraft, harvest_perks,
                               salvage_games, stealth_rules, swimming, talents, trauma)
from worldseed.systems.building import BuildingSystem
from worldseed.systems.cultivation import sow
from worldseed.systems.fishing import FishingSystem
from worldseed.systems.hunting import HuntingSystem
from worldseed.systems.pack_load import player_load
from worldseed.systems.resources import FeatureView, ResourceSystem
from worldseed.systems.state import LivingWorldState, CarcassState
from worldseed.systems.processing import ProcessingSystem


class FieldPerksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.pos = WorldPos(1, 2, 0)

    def train(self, skill, *tags, rank=1):
        bits = self.state.player_talent_tree
        for tag in tags:
            slot = talents.slots(skill)[tag]
            bits[skill] = bits.get(skill, 0) | sum(1 << (slot + i*20) for i in range(rank))

    def test_each_ability_has_its_own_rank_and_name(self):
        self.assertEqual(set(field_perks.TREES), talents.FIELD)
        titles = set()
        for key in talents.FIELD:
            nodes = talents.tree(key)
            self.assertEqual(len(nodes), 240)
            for node in nodes[:20]:
                self.assertNotIn(node.title, titles)
                titles.add(node.title)
                self.train(key, node.tag, rank=12)
                self.assertEqual(talents.power(self.state,key,node.tag),12)
            self.assertEqual(self.state.player_talent_tree[key], (1<<240)-1)

    def test_all_forage_rules_have_live_sources_and_products(self):
        targets = {"wall","deep_wall","ore_face"}
        for item in self.registry.resources.values():
            if "natural_container" not in item.tags:
                targets.update(item.tags)
                targets.add(item.id.split(":")[-1])
        for item in self.registry.terrains.values():
            if item.gather_item and item.depleted_to:
                targets.add(item.gather_item.split(":")[-1]+"_face")
        for source,rules in harvest_perks._RULES.items():
            self.assertIn(source,targets)
            for skill,tag,product,_ in rules:
                self.assertIn(tag,talents.slots(skill))
                if product not in {"crop","time"}:
                    self.assertIn("core:"+product,self.registry.items)

    def test_stable_wood_mining_forage_and_naturalism(self):
        system=ResourceSystem(self.state,self.registry,b"harvest",None)
        inv=Inventory({"core:stone_axe":1,"core:stone_pick":1})
        tree=FeatureView("core:oak_tree")
        ore=next(t for t in self.registry.terrains.values() if t.gather_item=="core:iron_ore" and t.depleted_to)
        cave=WorldPos(1,2,-1)
        self.state.player_readied_weapon = "core:stone_axe"
        old_tree=system.harvest_preview(self.pos,inv,tree)
        self.state.player_readied_weapon = "core:stone_pick"
        old_ore=system.harvest_preview(cave,inv,None,terrain=ore)
        self.train("woodcutting","oak_wedges")
        self.train("mining","iron_wedges")
        self.train("foraging","lowbush",rank=12)
        self.train("naturalism","oak_symbiosis",rank=12)
        self.state.player_readied_weapon = "core:stone_axe"
        self.assertLess(system.harvest_preview(self.pos,inv,tree)[2],old_tree[2])
        self.state.player_readied_weapon = "core:stone_pick"
        self.assertLess(system.harvest_preview(cave,inv,None,terrain=ore)[2],old_ore[2])
        self.state.player_readied_weapon = "core:stone_axe"
        self.assertTrue(any("core:bolete" in system.harvest_preview(WorldPos(i,1,0),inv,tree)[3]
                            for i in range(50)))
        preview=system.harvest_preview(self.pos,inv,tree)
        self.assertEqual(preview,system.harvest_preview(self.pos,inv,tree))
        bush=FeatureView("core:blueberry_bush")
        self.assertTrue(any(system.harvest_preview(WorldPos(i,1,0),inv,bush)[3]["core:blueberries"]
                            > self.registry.resources[bush.feature_id].yields["core:blueberries"][1]
                            for i in range(80)))
        self.assertFalse(system.harvest_preview(self.pos,Inventory(),tree)[0])

    def test_built_storage_and_tilled_soil(self):
        build=BuildingSystem(self.state,self.registry)
        spec=self.registry.structures["core:wood_chest"]
        self.train("construction","mass","volume")
        inv=Inventory(dict(spec.cost))
        self.assertTrue(build.place(spec.id,self.pos,inv)[0])
        chest=next(iter(self.state.containers.values()))
        self.assertEqual(chest.capacity_mass_g,spec.capacity_mass_g*104//100)
        self.assertEqual(chest.capacity_volume_ml,spec.capacity_volume_ml*104//100)
        crop=self.registry.crops["core:beans"]
        plot=sow(self.state,crop,self.pos,0)
        soil=next(iter(self.state.soils.values()))
        self.train("farming","starter","n","rotate")
        soil.disease_pressure=7
        soil.last_crop_id="core:corn"
        field_perks.enrich(self.state,soil)
        field_perks.sow_bonus(self.state,crop,plot,soil)
        self.assertEqual((plot.growth,soil.nitrogen,soil.disease_pressure),(4,72,4))

    def test_hunting_sound_and_fishing_gear_change_independently(self):
        tile=SimpleNamespace(terrain_id="core:grass",terrain=SimpleNamespace(tags=()))
        hunt=HuntingSystem(self.state,self.registry,b"h",SimpleNamespace(tile_at=lambda pos:tile))
        fish=FishingSystem(self.state,self.registry,b"f",None)
        before=hunt.movement_noise(self.pos)
        self.train("hunting","moss")
        self.assertLess(hunt.movement_noise(self.pos),before)
        self.assertEqual(fish.method_minutes("net"),45)
        self.train("fishing","net_time")
        self.assertLess(fish.method_minutes("net"),45)
        self.assertEqual(fish.method_minutes("rod"),30)

    def test_field_cuts_consume_meat_and_fresh_skin_earns_bonus(self):
        cuts={"core:raw_game_meat":3}
        fieldcraft.joint_cuts(cuts,80,0)
        self.assertEqual(cuts,{"core:raw_game_meat":3})
        self.train("butchery","field")
        fieldcraft.joint_cuts(cuts,80,0,field_perks.ranks(self.state,"butchery"))
        self.assertEqual(cuts,{"core:game_haunch":1})
        self.train("field_dressing","fresh")
        rank=field_perks.ranks(self.state,"field_dressing")
        self.assertEqual(field_perks.wild_perks.skin_bonus(rank,"core:fresh_hide",1,False),2)
        self.assertEqual(field_perks.wild_perks.skin_bonus(rank,"core:fresh_hide",121,False),0)

    def test_mallard_can_be_plucked_without_a_blade_but_only_once(self):
        processor=ProcessingSystem(self.state,self.registry,None)
        body=CarcassState("bird","core:mallard",1,2,0,0)
        self.state.carcasses[body.uid]=body
        bag=Inventory()
        def pluck():
            return processor.process_carcass(body.uid,"skin",bag,0,0,pos=self.pos,stations=set())[0]
        self.assertFalse(pluck())
        self.train("field_dressing","pluck")
        self.assertTrue(pluck())
        self.assertFalse(pluck())
        self.assertEqual(bag.count("core:drake_feathers"),1)

    def test_weight_and_swimming_without_changing_item_mass(self):
        inv=Inventory({"core:wood":4})
        sim=SimpleNamespace(state=self.state,player_id=1,registry=self.registry,
            player_skill=lambda _:0,player_attribute=lambda _:5,
            world=SimpleNamespace(current_at=lambda *a,**kw:None,tile_at=lambda _:SimpleNamespace(
                terrain=SimpleNamespace(tags=("water",)))),
            entities=SimpleNamespace(get=lambda *args:inv))
        water=swimming.WaterExposure("swimming","swimming depth","fresh")
        before=swimming.stroke_cost(sim,self.pos,0,1,water)
        load=player_load(self.state,self.registry,inv)
        self.train("athletics","load")
        self.train("swimming","still")
        after=player_load(self.state,self.registry,inv)
        self.assertEqual((after.mass,after.mass_limit),(load.mass,load.mass_limit+500))
        self.assertLess(swimming.stroke_cost(sim,self.pos,0,1,water),before)

    def test_bandages_and_bonus_mending_do_not_affect_other_patients(self):
        wound=dict(severity=50,bleeding=12,infection=30,part="left_arm",type="cut")
        other=wound.copy()
        self.train("medicine","wrap","disinfect","fresh")
        trauma.apply_care(wound,"core:bandage",0,state=self.state)
        trauma.apply_care(other,"core:bandage",0)
        self.assertEqual((wound["severity"],wound["infection"]),(41,28))
        self.assertEqual((other["severity"],other["infection"]),(42,30))
        trauma.heal_hour(self.state,Vitals(),[wound],False)
        self.assertGreater(wound["mending"],0)

    def test_darkness_concealment_rain_and_survey(self):
        self.state.player_stealth_mode=True
        baseline=stealth_rules.recognition_scale(self.state,300,0)
        self.train("stealth","shadow")
        self.assertLess(stealth_rules.recognition_scale(self.state,300,0),baseline)
        self.train("survival","shelter")
        self.assertGreater(field_perks.body_perks.drying(self.state,5,0,0,True,0),5)
        self.train("salvaging","survey")
        node=dict(done=False,depends=-1,condition="fragile",ideal="tap",surveyed=False)
        project=dict(nodes=[node],selected=0,phase="work",stress=5)
        self.assertTrue(salvage_games.play(project,"survey",self.state)[0])
        self.assertEqual(project["stress"],3)
        self.assertFalse(salvage_games.play(project,"survey",self.state)[0])
        self.assertEqual(project["stress"],3)
