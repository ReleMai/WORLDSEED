"""Guard recognition, appointments at the prison board and combat regressions."""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests import test_dev91_combat, test_frontier_patrol
from tests.test_dev86_responses import Menu
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32
from worldseed.entities.components import Inventory
from worldseed.sim.commands import SpendAttributeCommand, TacticalCommand
from worldseed.systems import (aftermath, bounty_board, encounter, fighting, justice, livery,
                               outlaws, progression, stolen_goods, watch_patrol)
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect
from worldseed.systems.state import FactionState, LivingWorldState, pos_key
from worldseed.ui import warrants
from worldseed.ui.session import NavigationStack, RouteState


class WatchTests(TestCase):
    actor = test_frontier_patrol.PatrolTests.actor
    jail = test_frontier_patrol.PatrolTests.jail

    def setUp(self):
        test_frontier_patrol.PatrolTests.setUp(self)
        self.inv=self.sim.entities.get(self.sim.player_id, Inventory)
        self.ctx=NS(sim=self.sim,player_id=self.sim.player_id)
        self.minute=self.sim.clock.minute

    def visible(self, actor):
        self.sim.visible_tiles_set.add(pos_key(actor.x,actor.y,actor.z))
        return actor

    def test_outlaw_challenge_uses_live_uniform_and_loses_sight(self):
        guard=self.visible(self.actor('guard',10,10))
        self.d.update(member=True,heat=25)
        fid=self.town.faction_id
        self.state.factions[fid]=FactionState(fid,'Oaks','')
        guard.inventory['core:watch_mail']=1
        guard.equipment['body']='core:watch_mail'
        livery.issue(self.sim,guard)
        art=self.state.artifacts[guard.backstory['uniform']]
        self.assertEqual(art.name, self.sim.registry.items['core:watch_mail'].name)
        self.assertEqual(art.components['body']['livery'], fid)
        self.assertEqual(self.state.factions[art.components['body']['livery']].name, 'Oaks')
        art.owner='player'
        self.state.player_equipped_artifacts['body']=art.uid
        self.state.player_equipment['body']=art.base_item
        self.assertFalse(watch_patrol.patrol(self.sim,guard,self.minute))
        self.state.player_equipment.clear()
        self.assertTrue(watch_patrol.patrol(self.sim,guard,self.minute))
        self.assertEqual(self.state.watch['town']['speaker'],guard.uid)
        self.assertIn("alarm",justice.decision(self.sim,'town','run'))
        self.sim.visible_tiles_set.clear()
        self.assertFalse(watch_patrol.patrol(self.sim,guard,self.minute+25))
        self.assertFalse(self.state.tactical_foe)

    def test_worn_theft_owner_can_get_property_back_or_report_it(self):
        owner=self.visible(self.actor('courier',9,10))
        for reply in ('return','run'):
            item='core:watch_mail'
            stolen_goods.mark(self.state,item,1,owner=owner.uid,settlement="town")
            self.state.player_equipment['body']=item
            self.assertGreater(justice.notoriety(self.state,'town'),0)
            self.assertTrue(watch_patrol.patrol(self.sim,owner,self.minute+10))
            self.assertFalse(self.state.player_bounties)
            self.assertIn("Unknown",justice.decision(self.sim,'town','lie'))
            justice.decision(self.sim,'town',reply)
            if reply=='return':
                self.assertEqual(owner.inventory[item],1)
                self.assertNotIn('body',self.state.player_equipment)
                self.assertFalse(self.state.player_bounties)
        self.assertGreater(self.state.player_bounties['town'],0)
        self.assertIn(owner.uid,self.state.watch['town']['runners'])
        self.actor('guard',10,10)
        self.assertTrue(watch_patrol.patrol(self.sim,owner,self.minute+11))
        self.assertNotIn(owner.uid,self.state.watch['town']['runners'])
        self.assertGreater(self.state.watch['town']['alarm'],self.minute+11)

    def test_board_reader_witness_and_one_payment_across_reload(self):
        npc=self.visible(self.actor('courier',9,10))
        guard=self.visible(self.actor('guard',11,10))
        self.sim.settlement_physicalization.bounty_points['town']=WorldPos(9,11)
        self.state.player_bounties['town']=151
        self.assertTrue(watch_patrol.patrol(self.sim,npc,self.minute))
        self.assertIn(npc.uid,self.state.watch['town']['readers'])
        raw=self.state.to_dict()
        self.assertTrue(justice.valid(raw))
        self.assertEqual(LivingWorldState.from_dict(raw).watch,self.state.watch)
        raw=deepcopy(raw)
        raw['watch']['town']['readers'][npc.uid]=-1
        self.assertFalse(justice.valid(raw))
        self.assertTrue(watch_patrol.patrol(self.sim,guard,self.minute))
        self.assertIn('need',justice.decision(self.sim,'town','pay'))
        wealth=self.town.wealth
        self.inv.add(outlaws.COIN,151)
        self.assertIn('paid',justice.decision(self.sim,'town','pay'))
        self.assertEqual(self.town.wealth,wealth+151)
        self.assertFalse(justice.debt(self.sim,guard))
        self.assertNotIn('paid',justice.pay(self.sim,guard))

    def test_body_without_eyewitness_starts_report_without_false_charge(self):
        dead=self.actor('scout',9,10)
        encounter._impact(self.sim,'player',None,fighting.MOVES['knife'][0],dead,'head',35,PCG32(1))
        self.assertFalse(dead.alive)
        witness=self.visible(self.actor('courier',10,10))
        watch_patrol.patrol(self.sim,witness,self.minute)
        self.assertIn(dead.uid,self.state.watch['town']['bodies'])
        self.assertIn(witness.uid,self.state.watch['town']['runners'])
        self.assertFalse(self.state.player_bounties)

    def test_lethal_head_wound_sends_poorly_armed_witness_to_guard(self):
        witness=self.actor('courier',9,11)
        victim=self.actor('scout',9,10)
        self.state.tactical_foe=witness.uid
        encounter._impact(self.sim,'player',None,fighting.MOVES['knife'][0],victim,'head',35,PCG32(1))
        self.assertFalse(victim.alive)
        self.assertEqual(self.state.watch['town']['regional'],1)
        self.assertIn(witness.uid,self.state.watch['town']['runners'])
        self.assertNotIn(witness.uid,self.state.tactical_support)
        self.assertFalse(self.state.tactical_foe)
        self.assertGreater(self.state.player_bounties['town'],0)

    def test_board_navigation_capture_delivery_and_unique_payment(self):
        self.jail('prison')
        sid=self.town.uid
        target=self.visible(self.actor('raider',9,10))
        self.sim.settlement_physicalization.bounty_points[sid]=WorldPos(9,10)
        self.town.wealth=200
        root=RouteState('parent','Town',2,3)
        nav=NavigationStack(root)
        before=deepcopy(self.d)
        warrants.browse(self.ctx,Menu('1','ESC','ESC'),nav,sid)
        self.assertIs(nav.current,root)
        self.assertEqual((root.selected,root.scroll),(2,3))
        self.assertEqual(before,self.d)
        result=warrants.browse(self.ctx,Menu('1','1'),nav,sid)
        self.assertIn('accepted',result)
        x,y,radius,name=next(bounty_board.circles(self.sim))
        self.assertEqual(name,target.name)
        self.assertLess((target.x-x)**2+(target.y-y)**2,radius**2)
        self.state.combat_recovery[target.uid]=self.minute+6
        self.visible(target)
        self.assertEqual(aftermath.commit(self.sim,TacticalCommand(1,target.uid,"capture"),target),1)
        self.assertFalse(list(bounty_board.circles(self.sim)))
        self.assertTrue(bounty_board.escort(self.sim,target,self.minute))
        self.assertIn('receive',bounty_board.resolve(self.sim,sid,target.uid))
        self.assertIn(target.uid,self.d['captives'])
        self.assertNotIn('receive',bounty_board.resolve(self.sim,sid,target.uid))
        self.assertEqual(self.town.wealth,140)
        self.assertTrue(bounty_board.valid(self.d))

    def test_indoor_body_beyond_wall_is_hidden_then_witness_leaves_by_door(self):
        victim=self.actor("scout",10,9)
        plan=InteriorPlan("room","building","door",10,9,0,5000,4000)
        self.state.interiors[plan.uid]=plan
        self.sim.interiors._put_actor(victim.uid,InteriorActor(plan.uid,2000,1000))
        encounter._impact(self.sim,"player",None,fighting.MOVES["knife"][0],victim,"head",35,PCG32(1))
        npc=self.actor("courier",10,9)
        actor=InteriorActor(plan.uid,1000,1000)
        self.sim.interiors._put_actor(npc.uid,actor)
        plan.walls.append(InteriorRect(1440,0,100,3000))
        args=(self.sim.interiors,npc,actor,plan,self.minute)
        self.assertFalse(watch_patrol.indoor(*args))
        self.assertFalse(self.state.watch)
        plan.walls.clear()
        self.assertTrue(watch_patrol.indoor(*args))
        self.assertEqual(actor.action,"leaving")
        self.assertIn(npc.uid,self.state.watch["town"]["runners"])
        self.assertFalse(self.state.player_bounties)

    def test_captain_names_home_and_knows_where_to_trade(self):
        from worldseed.systems import conversation
        from worldseed.sim.commands import ConverseCommand
        chief=self.actor("chieftain",9,10)
        self.d.update(member=True,camp=[8,10])
        self.state.introduced_npcs.append(chief.uid)
        self.state.discovered_npcs.append(chief.uid)
        self.visible(chief)
        with patch("worldseed.systems.language.level",return_value=100):
            def ask(question):
                return conversation.converse(self.sim,ConverseCommand(1,chief.uid,question))
            self.assertIn(self.d["name"],ask("place"))
            self.assertIn("loot tent",ask("market"))
            self.assertIn(self.town.name,ask("roads"))
        self.assertTrue(self.d["camp_known"])

    def test_return_vault_taking_preserves_unrelated_money(self):
        self.inv.add(outlaws.COIN,5000)
        before=self.inv.count(outlaws.COIN)
        wealth=self.town.wealth
        stolen_goods.mark(self.state,outlaws.COIN,4800,owner='town',settlement='town',source='treasury')
        self.assertTrue(stolen_goods.return_claim(self.sim,outlaws.COIN,'town'))
        self.assertEqual(self.town.wealth,wealth+4800)
        self.assertEqual(self.inv.count(outlaws.COIN),before-4800)
        self.assertFalse(stolen_goods.return_claim(self.sim,outlaws.COIN,'town'))

    def test_atomic_attribute_allocation(self):
        progression.award(self.sim,500)
        before=deepcopy(self.state.player_attributes)
        for rows in ((('strength',1),('agility',99)),(('strength',1),('strength',1)),
                     (('strength',1),('agility',-1))):
            progression.spend(self.state,SpendAttributeCommand(1,'',rows))
            self.assertEqual(self.state.player_attributes,before)
            self.assertFalse(self.state.player_attribute_spending)


class FightingTests(TestCase):
    setUp=test_dev91_combat.AfterFightTests.setUp
    knock_out=test_dev91_combat.AfterFightTests.knock_out

    def test_retarget_a_second_person_after_breaking_sight(self):
        from worldseed.systems.state import NPCState
        old=NPCState('old','Old',30,'farmer',[],18,10,0,'','')
        fresh=NPCState('new','New',30,'farmer',[],10,9,0,'','')
        self.sim.state.npcs.update(old=old,new=fresh)
        self.sim.state.tactical_foe=old.uid
        with patch.object(encounter,'_strike',return_value=1) as attack:
            self.assertEqual(encounter.commit(self.sim,TacticalCommand(1,fresh.uid),None),1)
            attack.assert_called_once()
        encounter._provoke(self.sim,fresh)
        self.assertEqual(self.sim.state.tactical_foe,fresh.uid)
        self.assertNotIn(old.uid,self.sim.state.tactical_support)

    def test_dead_body_batch_is_atomic_and_costs_one_exchange(self):
        target=self.knock_out("person")
        sim=self.sim
        sim.execute(TacticalCommand(1,target.uid,'finish'))
        keys=[lot.token for lot in aftermath.belongings(sim,target)]
        self.assertGreaterEqual(len(keys),2)
        before=sim.turn
        for batch in (keys+['gone'],keys+keys,keys):
            sim.execute(TacticalCommand(1,target.uid,'loot_body',exchange_id='|'.join(batch)))
            if batch!=keys:
                self.assertEqual(len(aftermath.belongings(sim,target)),len(keys))
                self.assertEqual(sim.turn,before)
        self.assertFalse(aftermath.belongings(sim,target))
        self.assertEqual(sim.turn,before+1)

    def test_indoor_close_weapon_obeys_wall_and_uses_selected_move(self):
        sim=self.sim
        n=self.knock_out("person")
        aftermath._release(sim,n)
        n.hp=100
        plan=InteriorPlan("hall","building","door",10,9,0,5000,4000)
        sim.state.interiors[plan.uid]=plan
        sim.interiors._put_actor("player",InteriorActor("hall",1000,1000))
        sim.interiors._put_actor(n.uid,InteriorActor("hall",2000,1000))
        self.inv.add('core:stone_knife',1)
        sim.state.player_readied_weapon = "core:stone_knife"
        command=TacticalCommand(1,n.uid,weapon_id='core:stone_knife',move='Stab',part='chest')
        plan.walls.append(InteriorRect(1440,0,100,3000))
        self.assertFalse(encounter.visible(sim,n))
        plan.walls.clear()
        self.assertTrue(encounter.visible(sim,n))
        turn=sim.turn
        self.assertIn("Stab",encounter.commit(sim,command,None))
        self.assertEqual(sim.turn,turn+1)
