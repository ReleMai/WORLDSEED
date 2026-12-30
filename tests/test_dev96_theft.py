"""Dev96. Provenance, real exchanges and promises made across a cell gate."""
import unittest
from unittest.mock import patch

from tests import test_frontier_company as base
from worldseed import app
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import FrontierCommand, SellCommand, ConverseCommand, EquipCommand
from worldseed.systems import (aftermath, cell_doors, conversation, custody, fence_trade,
                               frontier_actions, frontier_contracts, justice, outlaws, personal_trade,
                               stolen_goods as goods)
from worldseed.systems.artifacts import transfer_inventory_metadata
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.state import LivingWorldState
from worldseed.ui import chat

COIN = outlaws.COIN
BREAD = "core:bread"
PIKE = "core:watch_pike"


class PropertyTests(unittest.TestCase):
    setUpClass = classmethod(base.DistrictTests.setUpClass.__func__)
    setUp = base.DistrictTests.setUp
    person = base.DistrictTests.person
    talk = base.DistrictTests.talk

    def mark(self, item, count, owner):
        self.inv.add(item, count)
        goods.mark(self.sim.state, item, count, owner=owner, settlement=self.local.uid,
                   source="property_storage", minute=self.sim.clock.minute)

    def test_lots_survive_partial_return_storage_and_save_without_copying_goods(self):
        state = self.sim.state
        guard = self.person("guard")
        self.inv.items.clear()
        self.mark(BREAD, 2, guard.uid)
        self.mark(BREAD, 1, self.local.uid)
        self.inv.add(BREAD, 2)
        self.assertTrue(goods.surrender(self.sim, BREAD, guard.uid))
        self.assertEqual(guard.inventory[BREAD], 1)
        self.assertEqual(self.inv.count(BREAD), 4)
        self.assertEqual(goods.count(state, BREAD, owner=guard.uid), 1)
        self.inv.remove(BREAD, 1)
        transfer_inventory_metadata(state, self.registry, {BREAD:1}, "player", "ground:1,2,0", 12, "drop")
        self.assertEqual(goods.count(state, BREAD, holder="ground:1,2,0"), 1)
        raw = state.to_dict()
        self.assertEqual(validate_sim_state(raw), [])
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.player_stolen_goods, state.player_stolen_goods)
        transfer_inventory_metadata(restored, self.registry, {BREAD:1}, "ground:1,2,0", "player", 13, "take")
        self.assertEqual(goods.count(restored, BREAD), 2)
        self.assertNotIn("ground:1,2,0", restored.player_stolen_goods)
        raw["player_stolen_goods"]["player"][0]["quantity"] = -1
        self.assertIn("invalid stolen goods", validate_sim_state(raw))
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)
        self.assertEqual(LivingWorldState.from_dict({}).player_stolen_goods, {})

    def test_body_loot_worn_livery_and_forced_return_restore_one_original_artifact(self):
        s = self.sim
        guard = self.person("guard")
        item = guard.equipment["body"]
        if not guard.backstory.get("uniform"):
            from worldseed.systems.livery import issue
            issue(s, guard)
        artifact = s.state.artifacts[guard.backstory["uniform"]]
        amount = guard.inventory[item]
        with patch.object(justice, "theft") as witness:
            aftermath._give(s, guard, aftermath.Lot(item,1))
            witness.assert_called_once()
        self.assertEqual(artifact.owner, "player")
        lot, = goods.records(s.state)
        self.assertEqual((lot["owner"],lot["faction"]), (guard.uid,self.local.faction_id))
        data = app._inventory_ui_data(self.registry, self.inv, s)["items"][item]
        self.assertIn("Stolen", data["name"])
        self.assertNotIn(guard.name, str(data["detail_lines"]))
        before = justice.notoriety(s.state, self.local.uid)
        s._equip(EquipCommand(s.player_id, item))
        self.assertIn(item,s.state.player_equipment.values())
        goods.reconcile(s.state,self.inv)
        self.assertGreater(justice.notoriety(s.state, self.local.uid),before)
        self.assertTrue(goods.surrender(s,item,guard.uid))
        self.assertEqual(artifact.owner,guard.uid)
        self.assertNotIn(item,s.state.player_equipment.values())
        self.assertEqual(guard.inventory[item], amount)
        self.assertFalse(goods.surrender(s,item,guard.uid))
        self.assertEqual(justice.notoriety(s.state, self.local.uid),before)

    def test_no_early_resale_to_owner_or_original_market_clean_units_still_sell(self):
        sim = self.sim
        buyer = self.person("guard")
        buyer.occupation = "merchant"
        buyer.wealth = 200
        self.inv.items.clear()
        self.mark(BREAD,1,buyer.uid)
        self.assertFalse(personal_trade.offers(sim,buyer,"sell"))
        sim.entities.get(sim.player_id,Position).value = sim.player_pos.__class__(self.local.x,self.local.y)
        self.local.wealth = 1000
        sim._sell(SellCommand(sim.player_id,self.local.uid,BREAD,1))
        self.assertEqual(self.inv.count(BREAD),1)
        self.assertIn("recognizes", sim.log[-1].message)
        self.inv.add(BREAD,1)
        lot, = personal_trade.offers(sim,buyer,"sell")
        self.assertEqual(lot.quantity,1)
        personal_trade.exchange(sim,buyer,ConverseCommand(sim.player_id,buyer.uid,"sell",BREAD,lot.price))
        self.assertEqual(goods.count(sim.state,BREAD),1)
        self.assertEqual(self.inv.count(BREAD),1)
        sim.clock.minute += goods.COOLING_PERIOD
        self.assertTrue(personal_trade.offers(sim,buyer,"sell"))
        sim._sell(SellCommand(sim.player_id,self.local.uid,BREAD,1))
        self.assertEqual(self.inv.count(BREAD),0)
        self.assertFalse(goods.records(sim.state))

    def test_volume_slots_do_not_multiply_a_single_mark(self):
        self.inv.add("core:book", 2)
        self.mark("core:book", 1, self.local.uid)
        state = self.sim.state
        before = state.to_dict()
        items = app._inventory_ui_data(self.registry, self.inv, self.sim)["items"]
        self.assertEqual(sum(row.get("stolen", 0) for row in items.values()), 1)
        self.assertEqual(before, state.to_dict())

    def test_looting_an_already_stolen_unit_does_not_mark_clean_stock(self):
        guard = self.person("guard")
        self.inv.add(BREAD, 1)
        guard.inventory[BREAD] = 1
        goods.mark(self.sim.state, BREAD, 1, owner=self.local.uid, holder=guard.uid)
        aftermath._give(self.sim, guard, aftermath.Lot(BREAD, 1))
        self.assertEqual(goods.count(self.sim.state, BREAD), 1)
        self.assertEqual(goods.count(self.sim.state, BREAD, owner=self.local.uid), 1)
        self.assertEqual(goods.count(self.sim.state, BREAD, holder=guard.uid), 0)

    def test_fence_has_real_stock_and_purse_and_preserves_stolen_identity(self):
        self.d.update(member=True,rank=1)
        s = self.sim
        fence = self.person("fence")
        s.state.player_languages[self.d["cant"]] = 39
        self.assertNotIn("stock:core:lockpick",dict(frontier_actions.choices(s,fence)))
        s.state.player_languages[self.d["cant"]] = 40
        self.mark(BREAD,1,self.local.uid)
        old = s.state.to_dict()
        choices = dict(frontier_actions.choices(s,fence))
        self.assertEqual(s.state.to_dict(), old)
        self.assertIn("stock:core:lockpick",choices)
        self.assertIn("sell:"+BREAD,choices)
        self.assertEqual(fence_trade.price(s,BREAD,"player"),self.registry.items[BREAD].base_value//2)
        self.assertEqual(fence_trade.price(s,"core:rook_mail","player"),self.registry.items["core:rook_mail"].base_value)
        cash = self.inv.count(COIN) + fence.wealth
        initial = self.inv.count(BREAD)
        self.assertIn("copper",self.talk(fence,"sell:"+BREAD))
        self.assertEqual(self.inv.count(BREAD), initial-1)
        self.assertEqual(fence.inventory[BREAD],1)
        self.assertEqual(goods.count(s.state,BREAD),0)
        self.assertEqual(goods.count(s.state,BREAD,holder=fence.uid),1)
        self.talk(fence,"stock:"+BREAD)
        self.assertEqual(goods.count(s.state,BREAD,owner=self.local.uid),1)
        self.assertEqual(self.inv.count(BREAD),initial)
        self.assertNotIn(BREAD,fence.inventory)
        self.assertEqual(self.inv.count(COIN)+fence.wealth,cash)
        fence.wealth = 0
        self.assertIn("purse",self.talk(fence,"sell:"+BREAD))
        self.assertEqual(self.inv.count(BREAD),initial)

    def test_fence_wants_local_stolen_proof_and_pays_once(self):
        self.d.update(member=True, rank=1)
        self.sim.state.player_languages[self.d["cant"]] = 75
        fence = self.person("fence")
        self.inv.add(PIKE,1)
        before = self.inv.count(COIN)
        self.assertIn(self.local.name,self.talk(fence,"request:pike"))
        self.assertIn("proof",self.talk(fence,"request:pike"))
        self.mark(PIKE,1,self.local.uid)
        self.assertIn("88",self.talk(fence,"request:pike"))
        self.talk(fence,"request:pike")
        self.assertEqual(self.inv.count(COIN),before+88)
        self.assertEqual(self.inv.count(PIKE),1)
        self.talk(fence,"request:supplies")
        self.mark(BREAD,1,self.local.uid)
        self.assertIn("32",self.talk(fence,"request:supplies"))
        self.assertEqual(self.d["requests"],{"pike":"paid","supplies":"paid"})
        raw=self.sim.state.to_dict()
        self.assertEqual(validate_sim_state(raw),[])
        journal=[]
        frontier_contracts.journal(self.sim,lambda *line:journal.append(line))
        self.assertIn("Lift a watch pike",str(journal))

    def at_cell(self, role):
        s, n = self.sim, self.person(role)
        presence = s.state.interior_actors[n.uid]
        captive = self.d["captives"][n.uid]
        plan = s.interiors.prepare_workplace(self.d["sites"][captive["site"]])
        room = next(r for r in plan.rooms if r.uid == captive["room"])
        a,b,c,e = cell_doors.bounds(plan,room)
        x, y = (a+c)//2,(b+e)//2
        visitor = InteriorActor(plan.uid, x+(520 if presence.x<x else -520), y)
        s.interiors._put_actor("player", visitor)
        return n,room,visitor

    def test_actual_gate_rechecks_position_and_releases_promised_money_once(self):
        s = self.sim
        n,room,visitor = self.at_cell("poacher")
        self.assertNotIn("promise:cash",dict(frontier_actions.choices(s,n)))
        s.state.player_languages[self.d["cant"]] = 75
        choices=dict(frontier_actions.choices(s,n))
        self.assertIn("promise:cash",choices)
        self.assertIs(conversation.speaker(s,n.uid),n)
        offer=s.execute(FrontierCommand(s.player_id,n.uid,"promise:cash")).chat_reply
        self.assertIn("copper",offer)
        self.assertEqual(validate_sim_state(s.state.to_dict()),[])
        cash=self.inv.count(COIN)
        promised=min(20,n.wealth)
        self.inv.add("core:lockpick",1)
        s.state.player_held_tool = "core:lockpick"
        cmd=FrontierCommand(s.player_id,"gate:"+room.uid,"pick")
        visitor.y += 5000
        s.execute(cmd)
        self.assertIn(n.uid,self.d["captives"])
        visitor.y -= 5000
        self.assertIn("free",s.execute(cmd).chat_reply)
        self.assertNotIn(n.uid,self.d["captives"])
        self.assertEqual(self.inv.count(COIN),cash+promised)
        self.assertGreater(self.d["heat"],0)
        s.execute(cmd)
        self.assertEqual(self.inv.count(COIN),cash+promised)

    def test_ransom_promise_pays_actual_item_and_survives_roundtrip(self):
        s = self.sim
        n,room,_ = self.at_cell("courier")
        item="core:brass_glass"
        command=FrontierCommand(s.player_id,n.uid,"promise:"+item)
        s.execute(command)
        before=self.inv.count(item)
        self.assertEqual(LivingWorldState.from_dict(s.state.to_dict()).frontier,s.state.frontier)
        reply=s.execute(FrontierCommand(s.player_id,"gate:"+room.uid,"ransom")).chat_reply
        self.assertIn("promised",reply)
        self.assertEqual(self.inv.count(item),before+1)
        self.assertNotIn(item,n.inventory)
        self.assertEqual(s.state.factions[self.d["faction"]].treasury,35)
        self.assertFalse(custody.locked(s,s.interiors.current_plan(),(0,0),s.interiors.player_presence()))
        self.assertEqual(self.d["promises"][n.uid]["status"],"paid")

    def test_keeper_key_is_owned_and_does_not_consume_other_keys(self):
        s=self.sim
        keeper=self.person("warden")
        s.state.player_stealth_mode=True
        self.talk(keeper,"lift")
        self.assertEqual(goods.count(s.state,"core:cell_key",owner=keeper.uid),1)
        self.assertNotIn("core:cell_key",keeper.inventory)
        n,room,_ = self.at_cell("poacher")
        reply=s.execute(FrontierCommand(s.player_id,"gate:"+room.uid,"unlock")).chat_reply
        self.assertIn("free",reply)
        self.assertNotIn(n.uid,self.d["captives"])
