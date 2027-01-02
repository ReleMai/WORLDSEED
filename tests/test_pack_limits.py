"""Player weight limits, real custody, movement and stamina."""
from unittest import TestCase

from tests.test_homestead_safety import prepared_engine
from tests.test_dev90_workshop import street
from worldseed.core import pack
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import DropCommand, PickupCommand
from worldseed.systems import meal_quality, moodlets, pack_load, workshop_start
from worldseed.systems.state import pos_key


class PackLimits(TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.actor = self.sim.player_id
        self.inv = self.sim.entities.get(self.actor,Inventory)
        self.inv.items.clear()
        self.state = self.sim.state
        self.state.player_attributes.update(strength=5,endurance=5)

    def test_load_bands_are_exclusive_read_only_and_slow_real_movement(self):
        sim, s = self.sim, self.state
        vitals = sim.entities.get(self.actor,Vitals)
        speeds = []
        for count, band, icon in [(1,"Light","stride"),(8,"Medium","pack"),
                                  (13,"Heavy","weight"),(35,"Heavy","weight")]:
            self.inv.items["core:wood"] = count
            before = s.to_dict()
            load = pack_load.current(sim)
            self.assertEqual(load.band,band)
            active = moodlets.active(s,vitals,sim.clock.minute,load=load)
            self.assertEqual([m.icon for m in active if m.icon in ("stride","pack","weight")],[icon])
            self.assertEqual(s.to_dict(),before)
            s.player_fx = .5
            sim.update_free_movement(.1,1,0)
            speeds.append(s.player_fx-.5)
        self.assertTrue(all(a>b>0 for a,b in zip(speeds,speeds[1:])),speeds)
        # A pre-patch overweight bag can always be unloaded.
        sim.execute(DropCommand(self.actor,"core:wood",30))
        self.assertEqual(self.inv.count("core:wood"),5)

    def test_overflow_retains_physical_quantity_and_ore_assay(self):
        sim, s = self.sim, self.state
        item = "core:iron_ore"
        self.inv.add("core:wood",12)
        self.assertEqual(pack_load.deliver(sim,self.inv,item,3,82),1)
        p = sim.player_pos
        key, owner = pos_key(p.x,p.y,p.z), f'ground:{p.x},{p.y},{p.z}'
        self.assertEqual(s.ground_piles[key].items,{item:2})
        self.assertEqual(list(meal_quality.portions(s, owner, item, 9)),[(82,2)])
        sim.execute(PickupCommand(self.actor,item_id=item))
        self.assertIn("Too heavy",sim.log[-1].message)
        self.assertEqual(s.ground_piles[key].items,{item:2})
        s.player_attributes["strength"] = 6
        sim.execute(PickupCommand(self.actor,item_id=item))
        self.assertEqual(s.ground_piles[key].items,{item:1})
        self.assertEqual(list(meal_quality.portions(s,owner,item,9)),[(82,1)])
        self.assertEqual(list(meal_quality.portions(s,"player",item,9)),[(82,2)])
        self.assertEqual(meal_quality.validate(s.to_dict(),self.inv.items),[])

    def test_smith_kit_fits_and_refused_chest_transfer_preserves_stock(self):
        sim, s = self.sim, self.state
        s.player_origin = "workshop"
        street(sim)
        workshop_start.begin(sim,profession="Blacksmith")
        s.player_attributes["strength"] = 1
        load = pack_load.current(sim)
        self.assertLessEqual(load.mass,load.mass_limit)
        plan = sim.interiors.current_plan()
        chest = sim.interiors.container_for_furniture(plan.furniture[-1].uid)
        ore = "core:iron_ore"
        before = dict(chest.items),dict(self.inv.items)
        ok, reason = sim.building.take(chest,self.inv,ore,4)
        self.assertFalse(ok)
        self.assertIn("Too heavy",reason)
        self.assertEqual((chest.items,self.inv.items),before)
        self.assertTrue(sim.building.store(chest,self.inv,ore,1)[0])
        self.assertTrue(sim.building.take(chest,self.inv,ore,1)[0])
        self.assertEqual((chest.items,self.inv.items),before)

    def test_endurance_reduces_action_and_sprint_costs(self):
        sim, s = self.sim, self.state
        costs = []
        for endurance in (5,12,20):
            s.player_attributes["endurance"] = endurance
            vitals = Vitals()
            sim._sprint_fraction = 0
            for _ in range(100):
                sim._charge_sprint(vitals,.2,0)
            costs.append((100-vitals.stamina,pack_load.stamina_cost(s,20)))
        for a,b in zip(costs,costs[1:]):
            self.assertTrue(a[0]>b[0]>0 and a[1]>b[1]>0,costs)
        self.assertEqual(pack_load.stamina_cost(s,0),0)
        self.assertEqual(pack_load.stamina_cost(s,1),1)

    def test_fracture_drops_graded_scrap_on_workshop_floor_if_full(self):
        from worldseed.systems.smithing import salvage_fracture
        sim, s = self.sim, self.state
        s.player_origin = "workshop"
        street(sim)
        workshop_start.begin(sim,profession="Blacksmith")
        plan = sim.interiors.current_plan()
        self.inv.add("core:wood",10)
        item = "core:metal_scraps"
        note = salvage_fracture(sim,self.inv,{"item":"core:iron_bloom","count":1,"quality":72,"purity":90})
        self.assertIn("at your feet",note)
        self.assertEqual(self.inv.count(item),0)
        pile, = plan.piles
        qty = pile.items[item]
        self.assertGreater(qty,0)
        self.assertEqual(meal_quality.validate(s.to_dict(),self.inv.items),[])
        sim.execute(PickupCommand(self.actor,item_id=item))
        self.assertEqual(pile.items[item],qty)
        sim.execute(DropCommand(self.actor,"core:wood",10))
        sim.execute(PickupCommand(self.actor,item_id=item))
        self.assertEqual(self.inv.count(item),qty)
        self.assertNotIn(item,pile.items)
        self.assertEqual(list(meal_quality.portions(s,"player",item,qty)),[(71,qty)])
        self.assertEqual(meal_quality.validate(s.to_dict(),self.inv.items),[])

    def test_kernel_matches_reference_at_every_legal_input(self):
        for percent in range(201):
            for endurance in range(21):
                self.assertEqual(pack.modifiers(percent,endurance),pack.reference(percent,endurance))
