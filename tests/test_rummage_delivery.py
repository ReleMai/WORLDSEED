"""A completed hand movement puts one real item in the pack immediately."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_dev78_village as village
from worldseed.app import _inventory_ui_data, _steal_market_action
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Position
from worldseed.sim.commands import StealContainerCommand, StealMarketCommand
from worldseed.systems import market_theft, rummage, stolen_goods
from worldseed.systems.state import ContainerState, LivingWorldState, NPCState


class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        sim, town, self.hall = village.VillageTests.scene(self)
        self.sim, self.town = sim, town
        sim.state.player_hunting_stance = "stalk"
        sim.state.player_stealth_mode = True
        self.pack = sim.entities.get(sim.player_id, Inventory)
        self.item = "core:wheat"
        self.before = self.pack.count(self.item)
        self.minute = sim.clock.minute
        self.xp = sim.state.player_experience
        town.stocks[self.item] = 4

    def assert_delivered(self, quantity, origin):
        sim = self.sim
        self.assertEqual(sim.clock.minute, self.minute)
        self.assertEqual(self.pack.count(self.item), self.before + quantity)
        self.assertEqual(stolen_goods.count(sim.state,self.item), quantity)
        self.assertEqual(stolen_goods.records(sim.state)[0]["origin"], origin)
        data = _inventory_ui_data(self.registry,self.pack,sim)["items"][self.item]
        self.assertEqual(data["stolen"], quantity)
        self.assertIn("Stolen", data["name"])
        self.assertIn(f"Stolen ×{quantity}", data["detail_lines"][0])
        restored = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(stolen_goods.records(restored),stolen_goods.records(sim.state))

    def test_distant_booth_uses_its_own_reach_and_one_transfer_per_drop(self):
        sim, town = self.sim, self.town
        physical = sim.settlement_physicalization
        stand = next(s for s in physical.skeleton_for(town.uid).structures
                     if s.function=="market" and s.building_form=="street_stall")
        position = sim.entities.get(sim.player_id, Position)
        position.value = physical.destination_for(stand.uid)
        self.assertFalse(market_theft.reach(sim,town).can_attempt)
        ctx = SimpleNamespace(sim=sim,registry=self.registry,player_id=sim.player_id)
        term = SimpleNamespace(_panel_item_sprite=True)
        with patch("worldseed.ui.rummage.play") as play:
            _steal_market_action(ctx,term,town,market_uid=stand.uid)
            play.assert_called_once_with(ctx,term,town.stocks,town=town,market_uid=stand.uid)
        cmd = StealMarketCommand(sim.player_id,town.uid,self.item,via_minigame=True,market_uid=stand.uid)
        with patch("worldseed.systems.market_theft.hash_u64",return_value=99):
            sim.execute(cmd)
            sim.execute(cmd)
        self.assertEqual(town.stocks[self.item],2)
        self.assert_delivered(2,stand.uid)
        self.assertEqual(sim.state.player_experience-self.xp,18)
        position.value = self.hall
        with patch("worldseed.ui.rummage.play") as play:
            _steal_market_action(ctx,term,town,market_uid=stand.uid)
            play.assert_not_called()
        sim.execute(cmd)
        self.assertEqual(town.stocks[self.item],2)
        self.assert_delivered(2,stand.uid)

    def test_overlapping_foreground_miss_and_two_drops_in_one_open_chest(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest("pygame unavailable")
        from worldseed.ui import rummage as ui
        sim,town = self.sim,self.town
        town.stocks.clear()
        town.stocks[self.item] = 2
        uid = market_theft.reach(sim,town).property_id
        ctx = SimpleNamespace(sim=sim,registry=self.registry,player_id=sim.player_id)
        pg.font.init()
        sprite = pg.Surface((48,48),pg.SRCALPHA)
        sprite.fill("gold")
        term = SimpleNamespace(pg=pg, screen=pg.Surface((736,580)),
                               small_font=pg.font.Font(None,16),_panel_item_sprite=lambda *args:sprite)

        def events():
            for attempt in range(2):
                pile = list(ui.scatter(sim,uid,[self.item]))
                _,images = ui.artwork(term,pile)
                item = next(p for p in pile if p.item)
                x,y = item.xy
                if not attempt:
                    # Find a real shared pixel and make sure the covering
                    # scrap catches the click instead of stealing through it.
                    box = images[item].get_rect(center=item.xy)
                    overlap = next((a,b) for a in range(box.left,box.right)
                                   for b in range(box.top,box.bottom)
                                   if images[item].get_at((a-box.x,b-box.y)).a>100
                                   and ui.pick(pile,images,(a,b)).depth>0)
                    yield pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=tuple(k+8 for k in overlap))
                    self.assertEqual(sim.state.player_experience,self.xp+1)
                    self.assertEqual(self.pack.count(self.item),self.before)
                aisle = 166+129*min(3,round((x-101)/129))
                path = ((x,y),(aisle,y),(aisle,345),(360,345),ui.BAG)
                for j,(a,b) in enumerate(path):
                    kind = pg.MOUSEBUTTONDOWN if not j else pg.MOUSEBUTTONUP if j==4 else pg.MOUSEMOTION
                    yield pg.event.Event(kind,button=1,pos=(a+8,b+8))
                self.assert_delivered(attempt+1,uid)
            yield pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE)

        stream = events()
        with patch.object(pg.event,"wait",lambda *_:next(stream)),patch.object(pg.event,"peek",return_value=False), \
             patch.object(pg.display,"flip"),patch.object(ui,"monotonic",return_value=1):
            status = _steal_market_action(ctx,term,town,market_uid=uid)
        self.assertIn("Empty",status)
        self.assertEqual(town.stocks[self.item],0)
        self.assertEqual(sim.state.player_experience-self.xp,19)

    def test_tracked_storage_and_failed_lift_practice(self):
        sim, town = self.sim, self.town
        chest = ContainerState("chest",self.hall.x,self.hall.y,0,town.uid,10000,10000,
                               items={self.item:1},kind="property",name="Crate",
                               property_id="store",settlement_id=town.uid)
        sim.state.containers[chest.uid] = chest
        rummage.bump(sim,self.item,"drop")
        self.assertEqual(sim.state.player_experience-self.xp,1)
        failed = sim.state.player_skill_log[-1]["gain"]
        self.assertEqual(self.pack.count(self.item), self.before)
        sim.execute(StealContainerCommand(sim.player_id,chest.uid,self.item,via_minigame=True))
        self.assertGreater(sim.state.player_skill_log[-1]["gain"],failed)
        self.assertEqual(sim.state.player_experience-self.xp,7)
        self.assert_delivered(1,chest.uid)
        self.assertNotIn(self.item,chest.items)
        self.assertEqual(town.stocks[self.item],4)

    def test_successful_lift_can_still_be_witnessed(self):
        sim, town = self.sim, self.town
        guard = NPCState("lookout","Guard",32,"guard",[],self.hall.x+1,self.hall.y,0,town.uid,"")
        sim.state.npcs[guard.uid] = guard
        sim.npcs.rebuild_spatial_index()
        market = market_theft.reach(sim,town).property_id
        command = StealMarketCommand(sim.player_id,town.uid,self.item,via_minigame=True,market_uid=market)
        with patch("worldseed.systems.market_theft.hash_u64",return_value=99):
            sim.execute(command)
        self.assert_delivered(1,market)
        self.assertEqual(sim.state.watch[town.uid]["speaker"],guard.uid)
        self.assertIn(guard.uid,next(iter(sim.state.theft_records.values())).witness_uids)

    def test_hearing_begins_and_ends_once_but_does_not_identify_the_player(self):
        sim, town = self.sim, self.town
        npc = NPCState("merchant","Leif",30,"merchant",[],self.hall.x+1,self.hall.y,0,town.uid,"")
        sim.state.npcs[npc.uid] = npc
        sim.npcs.rebuild_spatial_index()
        rummage.clatter(sim,self.item,100)
        opening = sim.heard_speech[-1]
        self.assertEqual(opening.uid,npc.uid)
        rummage.clatter(sim,self.item,100)
        self.assertIs(sim.heard_speech[-1],opening)
        npc.memories.append(dict(type="other",minute=self.minute))
        for _ in range(rummage.SEARCH_MINUTES):
            sim.advance_realtime(1)
        closing = sim.heard_speech[-1]
        self.assertEqual(closing.uid,npc.uid)
        self.assertNotEqual(closing.text,opening.text)
        self.assertTrue(rummage._search(npc)["finished"])
        self.assertFalse(rummage.investigate(sim,npc,self.minute+7))
        self.assertIs(sim.heard_speech[-1],closing)
        self.assertFalse(sim.state.theft_records)
        self.assertFalse(sim.state.player_crime_heat)
