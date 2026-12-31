"""Workplace quantities belong to an order or a parcel, never both."""
from dataclasses import replace
from types import SimpleNamespace as Obj
from unittest import TestCase, skipUnless

from tests import test_workplace_logistics as fixture
from worldseed.core.coords import WorldPos
from worldseed.systems import market_haul, dock_haul
from worldseed.systems.cargo_state import cargo_errors, loads
from worldseed.systems.state import LivingWorldState
from worldseed.presentation.caravan_art import visible_carts
from worldseed.presentation.character_models import npc_look, model_surface
from worldseed.presentation.work_effects import cart_surface, contact, FAMILIES
from worldseed.presentation.actor_poses import Pose

try:
    import pygame as pg
except ImportError:
    pg = None


class MarketHauls(TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.WorkplaceLogisticsTests.setUpClass()

    def reserve(self, carts=True):
        e = fixture.WorkplaceLogisticsTests()
        state,town,npc,storage,eco,system,proc = e.fixture(
            items={"core:wood":500}, stocks=dock_haul.CART_COST if carts else {})
        npc.x, npc.y = storage.x, storage.y-1
        town.livestock_species_ids = ["core:cow"]
        from worldseed.systems.state import CreatureState
        state.creatures["ox"] = CreatureState("ox", "core:cow", town.x, town.y, 0, 78,
                                              domestic=True, pen_id="yard", settlement_id=town.uid)
        system.physicalization = Obj(skeleton_for=lambda u: Obj(plan=Obj(version=21)),
                                     destination_for_function=lambda u, f: WorldPos(20,12,0))
        row = system._row(town,proc,npc,storage)
        qty = system._queue_market_shipment(town,proc,row,storage,"core:wood",500,0)
        self.assertTrue(0 < qty < 500)
        order = next(iter(state.workplace_shipments.values()))
        npc.tasks = npc.tasks[2:]
        self.assertTrue(system.pickup_shipment(order.uid, npc.uid, 30))
        self.assertEqual(order.quantity, 0)
        self.assertEqual(loads(state,npc.uid)[0].items, {"core:wood":qty})
        self.assertFalse(system.dropoff_shipment(order.uid, npc.uid, 40))
        return system, npc, town, order, storage, qty

    def test_hand_and_cart_delivery_restore_and_conserve_same_lot(self):
        for carts in (False, True):
            system, npc, town, order, storage, qty = self.reserve(carts)
            state = system.state
            if carts:
                market_haul.transfer(system, npc, town, npc.tasks.pop(0))
                cart = next(iter(state.carts.values()))
                self.assertFalse(loads(state,npc.uid))
                self.assertEqual(loads(state,cart.uid)[0].items["core:wood"],qty)
            self.assertEqual(system.process_overdue(2000),0)
            raw = state.to_dict()
            self.assertFalse(list(cargo_errors(raw)))
            self.assertEqual(LivingWorldState.from_dict(raw).to_dict(),raw)
            walk = npc.tasks.pop(0)
            self.assertLess(walk["haul_speed"],100)
            for x in range(npc.x+1,20):
                dock_haul.follow(state,npc,walk,npc.x,npc.y)
                npc.x = x
            if carts:
                self.assertFalse(system.dropoff_shipment(order.uid,npc.uid,2010))
                market_haul.transfer(system, npc, town, npc.tasks.pop(0))
            self.assertTrue(system.dropoff_shipment(order.uid,npc.uid,2020))
            self.assertFalse(system.dropoff_shipment(order.uid,npc.uid,2020))
            self.assertFalse(state.cargo)
            self.assertEqual(storage.items["core:wood"]+town.stocks["core:wood"],500)
            if carts:
                self.assertEqual(npc.tasks[0]["cart_uid"],cart.uid)
                market_haul.transfer(system,npc,town,npc.tasks[-1])
                self.assertFalse(cart.puller)

    def test_stopped_loading_is_valid_but_double_custody_and_carrying_while_towing_are_rejected(self):
        system, npc, town, order, storage, qty = self.reserve()
        raw = system.state.to_dict()
        self.assertFalse(list(cargo_errors(raw)))
        raw["npcs"][npc.uid]["tasks"][0]["kind"] = "move"
        self.assertIn("puller also carrying freight", list(cargo_errors(raw)))
        raw["workplace_shipments"][order.uid]["quantity"] = qty
        self.assertIn("invalid market cargo custody", list(cargo_errors(raw)))
        market_haul.transfer(system, npc, town, npc.tasks.pop(0))
        npc.tasks.clear()
        self.assertEqual(system.process_overdue(2000), 0)
        self.assertEqual(npc.tasks[1]["action"], "workplace_unstrap")
        self.assertNotIn("core:wood", {k for k,v in town.stocks.items() if v})

    def test_distant_reconciliation_clears_custody_once(self):
        system, npc, town, order, storage, qty = self.reserve()
        market_haul.transfer(system, npc, town, npc.tasks.pop(0))
        system.physicalization=None
        self.assertEqual(system.process_overdue(2000),1)
        self.assertFalse(system.state.cargo)
        self.assertEqual(system.process_overdue(2100),0)
        self.assertEqual(town.stocks["core:wood"],qty)
        self.assertEqual(system.process_overdue(2000 + 3*1440),0)
        self.assertNotIn(order.uid, system.state.workplace_shipments)
        row = system.state.workplace_logistics[order.workplace_uid]
        self.assertEqual(row.market_outputs_total["core:wood"],qty)

    @skipUnless(pg, "pygame unavailable")
    def test_visible_cargo_hands_and_work_fx_are_read_only(self):
        system, npc, town, order, storage, qty = self.reserve()
        sim = Obj(state=system.state, seed=b"ship", clock=Obj(minute=60))
        before = sim.state.to_dict()
        look = npc_look(sim,npc,npc.uid)
        self.assertEqual(look.cargo,"crate")
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)):
            view = replace(look,pose=Pose(dx,dy,"walk",3))
            bare = model_surface(pg,replace(view,cargo=""))
            self.assertNotEqual(pg.image.tobytes(model_surface(pg,view),"RGBA"),pg.image.tobytes(bare,"RGBA"))
        self.assertEqual(sim.state.to_dict(),before)
        market_haul.transfer(system,npc,town,npc.tasks.pop(0))
        dock_haul.follow(sim.state,npc,npc.tasks[0],npc.x,npc.y)
        npc.x += 1
        before = sim.state.to_dict()
        visible = {(npc.x,npc.y,0)}
        self.assertFalse(list(visible_carts(sim,visible)))
        visible.add((npc.x-1,npc.y,0))
        cart, ox = visible_carts(sim,visible)
        self.assertEqual(ox.look.kind,"ox")
        self.assertEqual(cart.look.freight,("crate",))
        self.assertTrue(cart_surface(pg,cart.look).get_bounding_rect().width)
        for action in (*FAMILIES, "cook"):
            sheet = pg.Surface((96,96),pg.SRCALPHA)
            contact(pg,sheet,Pose(1,0,action,5))
            self.assertTrue(sheet.get_bounding_rect().height)
        self.assertEqual(sim.state.to_dict(),before)
