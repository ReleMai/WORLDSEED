"""Playthrough regressions for safety, counter inventory and practice lanes."""
from contextlib import ExitStack
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import Mock, patch

from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.systems import market_counter, personal_trade, town_arrivals
from worldseed.systems.settlement_works import _drill_ground


class PlaythroughTests(TestCase):
    def test_fight_never_writes_or_prompts_for_autosave(self):
        ctx = Box(sim=Box(combat_active=lambda: True))
        with patch.object(app,"_save_checkpoint") as save, patch.object(app,"check_alive"), \
                patch.object(app,"_view_text") as message:
            self.assertFalse(app._try_save(ctx,Mock(),backup=False))
            message.assert_not_called()
            self.assertFalse(app._try_save(ctx,Mock()))
            message.assert_called_once()
            with self.assertRaises(RuntimeError):
                app._save(ctx)
            save.assert_not_called()

    def test_new_shooting_lanes_clear_in_every_rotation(self):
        for entry in ((-5,0),(5,0),(0,-4),(0,4)):
            lot = Box(uid="lot",cells=[(x,y) for x in range(-4,5) for y in range(-3,4)],
                      access_road_id="road",structure_ids=[])
            def build(version):
                posts,sites=[],[]
                _drill_ground(Box(uid='site',version=version),[Box(uid='road',polyline=[entry])],
                              [lot],sites,posts,lot)
                return Box(pieces=posts,structures=sites)
            old=build(23)
            new=build(24)
            self.assertEqual(old.pieces,build(23).pieces)
            self.assertEqual(new.pieces,build(24).pieces)
            points=town_arrivals.drill_posts(new)
            self.assertEqual(4,len({(p.x,p.y) for p in points if (p.x,p.y) in lot.cells}))
            lanes = {}
            for piece in new.pieces:
                if piece.role=='training_fixture':
                    lanes.setdefault(piece.piece_id,set()).add(piece.x if entry[1] else piece.y)
            self.assertFalse(lanes['core:training_dummy'] & lanes['core:archery_target'])

    def test_watch_phases_repeat_and_match_reference(self):
        from tools.blood_terrain.skydive import town_batches
        from worldseed.systems import watch_duty
        from array import array
        def execute(export,header,values,count):
            self.assertEqual((export,*header),("ws_industry_v1",9,1440))
            return array('i',[original(*values[i:i+3]) for i in range(0,len(values),3)]),1
        original = watch_duty.phase
        with town_batches(Box(simulation=execute),verify=True) as stats:
            for day in (0,1,55):
                for shift in range(4):
                    for m in (359,360,1079,1080,1439):
                        args = (day*1440+m,shift,5)
                        self.assertEqual(watch_duty.phase(*args),original(*args))
            self.assertEqual(stats["verified"],4)

    def test_counter_rechecks_funds_and_rolls_back_interrupted_cargo(self):
        npc = Box(uid='merchant',inventory={'hat':1},wealth=3)
        actor = Box(x=0,y=0,action="serving",waypoints=[],target_x=0,target_y=0)
        fixture = Box(uid="stock")
        stock = Box(items={'a':2,'b':1},uid='chest',interior_furniture_uid=fixture.uid)
        inv = Inventory()
        inv.add(personal_trade.COIN,10)
        def walk(npc,plan,actor):
            actor.x,actor.y=actor.waypoints.pop(0)
        registry = Box(items={iid:Box(mass_g=g,volume_ml=10)
                              for iid,g in (("a",400),("b",250),(personal_trade.COIN,5))})
        sim = Box(state=Box(interior_actors={npc.uid:actor},introduced_npcs={npc.uid}),
                  entities=Box(get=lambda *_:inv),player_id=1,registry=registry,clock=Box(minute=300),
                  crafting=Mock(),interiors=Box(current_plan=lambda:Box(furniture=[fixture]),
                  fixture_target=lambda *_:(1,0),_walk_inside=walk))
        goods = Mock()
        def take(carrier,item,count):
            carrier.inventory[item]=count
            return count
        goods.add_to_actor.side_effect=take
        order={'a':(1,6),'b':(1,5)}
        def interrupt(phase):
            if phase=='delivering':
                self.assertEqual(stock.items,{'a':1})
                self.assertEqual(npc.inventory,{'hat':1,'a':1,'b':1})
                raise InterruptedError()
        with ExitStack() as scope:
            for name,value in (
                ('market_counter.counter',stock),('conversation.speaker',npc),
                ('personal_trade.willing',True),('personal_trade.practice',None),
                ('artifacts.transfer_inventory_metadata',None),('household_economy.record_work_trade',None),
                ('market_counter.SettlementPhysicalGoodsSystem',goods),
                ('personal_trade.offers',[Box(item=i,container=stock.uid,quantity=1) for i in order]),
                ('interiors.interior_path',[(1,0)])):
                scope.enter_context(patch("worldseed.systems."+name,return_value=value))
            scope.enter_context(patch.object(personal_trade,'total',side_effect=lambda s,n,l,*_:order[l.item][1]))
            self.assertFalse(market_counter.deliver(sim,npc,order)[0])
            inv.add(personal_trade.COIN,1)
            registry.items["a"].mass_g=50000
            self.assertIn("Too heavy",market_counter.deliver(sim,npc,order)[1])
            self.assertEqual((stock.items,npc.wealth,inv.count(personal_trade.COIN)),({"a":2,"b":1},3,11))
            registry.items["a"].mass_g=400
            with self.assertRaises(InterruptedError):
                market_counter.deliver(sim,npc,order,interrupt)
            self.assertEqual((stock.items,npc.inventory,npc.wealth),({'a':2,'b':1},{'hat':1},3))
            self.assertEqual(inv.count(personal_trade.COIN),11)
            self.assertTrue(market_counter.deliver(sim,npc,order)[0])
            self.assertEqual((stock.items,npc.inventory,npc.wealth),({'a':1},{'hat':1},14))
            self.assertEqual((inv.count('a'),inv.count('b'),inv.count(personal_trade.COIN)),(1,1,0))
