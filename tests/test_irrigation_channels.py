"""Finite irrigation, authoritative commands, field pests and native replay."""
from copy import deepcopy
import sys
from types import SimpleNamespace
import unittest

from tests.test_homestead_safety import prepared_engine
from tools.blood_terrain.husbandry import husbandry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import (DigChannelCommand, FillChannelCommand, IrrigateCommand,
                                    PlantCommand, TrapVerminCommand, WeedCommand)
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.irrigation import _inflow, flow, variant
from worldseed.systems.state import CropPlot, IrrigationChannel, LivingWorldState, pos_key
from worldseed.ui.farming import farm_rows, plot_report


def beds(reverse=False):
    state = LivingWorldState()
    cells = [IrrigationChannel(0,0,100,4), IrrigationChannel(1,0,100),
             IrrigationChannel(2,0,99), IrrigationChannel(1,1,96), IrrigationChannel(1,-1,400)]
    if reverse:
        cells.reverse()
    state.channels = {pos_key(c.x,c.y,0):c for c in cells}
    for x,y in ((3,0),(2,1),(-1,1),(0,-1)):
        state.crops[pos_key(x,y,0)] = CropPlot("core:wheat", x,y,0,0,moisture=25)
    state.crops["0,-1,0"].mature = True
    env = EnvironmentSystem(state,ContentRegistry.load(DATA_DIR),b"channels",None)
    env.weather.at = lambda *args: {"temp_delta":0, "rain":0}
    env._crop_temperature = lambda *args: 48
    return SimpleNamespace(state=state,environment=env)


class IrrigationTests(unittest.TestCase):
    def test_channel_has_no_free_water_seed_loss_or_command_bypass(self):
        sim, _ = prepared_engine(self)
        sim._ensure_nearby_world = lambda *a, **k: None
        actor = sim.player_id
        pos = sim.player_pos
        inv = sim.entities.get(actor, Inventory)
        key = pos_key(pos.x,pos.y,0)
        minute = sim.clock.minute
        sim.execute(DigChannelCommand(actor))
        self.assertEqual(sim.clock.minute, minute)
        inv.add("core:digging_stick",1)
        inv.add("core:wheat_seed",1)
        sim.state.player_held_tool = "core:digging_stick"
        sim.execute(DigChannelCommand(actor + 1))
        self.assertEqual(sim.clock.minute, minute)
        sim.execute(DigChannelCommand(actor))
        self.assertEqual(sim.state.channels[key].water,0)
        minute = sim.clock.minute
        sim.execute(PlantCommand(actor,"core:wheat"))
        self.assertEqual((sim.clock.minute,inv.count("core:wheat_seed")), (minute,1))
        inv.add("core:clean_water",1)
        sim.execute(IrrigateCommand(actor))
        self.assertEqual(sim.state.channels[key].water,35)
        self.assertEqual(inv.count("core:clean_water"),0)
        before = sim.state.to_dict()
        self.assertIn("backfill",dict(farm_rows(sim)))
        self.assertIn("35% full",plot_report(sim))
        self.assertEqual(sim.state.to_dict(),before)
        sim.execute(FillChannelCommand(actor))
        self.assertNotIn(key,sim.state.channels)
        sim.world.set_terrain(pos.moved(1,0),"core:lake_shallow")
        sim.execute(DigChannelCommand(actor))
        self.assertTrue(sim.state.channels[key].intake & 1)
        self.assertEqual(_inflow(sim.environment,sim.state.channels[key]),32)
        sim.world.set_terrain(pos.moved(1,0), sim.world.prepared_tile_at(pos).terrain.id)
        self.assertEqual(_inflow(sim.environment,sim.state.channels[key]),0)

    def test_weeds_and_vermin_are_removed_only_by_committed_actions(self):
        sim, _ = prepared_engine(self)
        sim._ensure_nearby_world = lambda *a, **k: None
        pos = sim.player_pos
        sim.state.crops[pos_key(pos.x,pos.y,0)] = plot = CropPlot("core:wheat",pos.x,pos.y,0,0,weeds=60,vermin=3)
        for cmd, key in ((WeedCommand, "weed"),(TrapVerminCommand, "trap")):
            self.assertIn(key,dict(farm_rows(sim)))
            sim.execute(cmd(sim.player_id))
            self.assertNotIn(key,dict(farm_rows(sim)))
            minute = sim.clock.minute
            sim.execute(cmd(sim.player_id))
            self.assertEqual(sim.clock.minute,minute)
        self.assertEqual((plot.weeds,plot.vermin),(0,0))

    def test_pressure_does_not_climb_hills_cross_gaps_or_duplicate_water(self):
        sim, other = beds(), beds(True)
        c = sim.state.channels
        self.assertEqual(variant(c,c["1,0,0"]),15)
        for tick in range(1,14):
            for world in (sim, other):
                world.environment._water_fields(60*tick)
            self.assertEqual(sim.state.to_dict(),other.state.to_dict())
            if tick==1:
                self.assertEqual(c["2,0,0"].water,0)
            self.assertEqual(c["1,-1,0"].water,0)
            self.assertEqual(sim.state.crops["0,-1,0"].moisture,25)
            self.assertEqual(sim.state.crops["-1,1,0"].moisture,25)
        self.assertGreater(sim.state.crops["3,0,0"].moisture,25)
        for amount in range(101):
            rows=[(amount,100,1,2,3,4),(0,10,0,-1,-1,-1),(0,10,0,-1,-1,-1),
                  (60,0,-1,-1,-1,-1),(100,0,-1,-1,-1,-1)]
            result=flow(rows,3)
            self.assertEqual(sum(result),amount+160)
            self.assertGreaterEqual(min(result),0)
            self.assertLessEqual(max(result),100)

    def test_restoration_and_verifier(self):
        raw = beds().state.to_dict()
        self.assertEqual(raw,LivingWorldState.from_dict(raw).to_dict())
        for table,field,value in (("channels","water",101),("channels","intake",-1),
                                  ("crops","weeds",True),("crops","vermin",21)):
            bad = deepcopy(raw)
            next(iter(bad[table].values()))[field] = value
            self.assertTrue(validate_sim_state(bad))
        del raw["channels"]
        for plot in raw["crops"].values():
            del plot["weeds"], plot["vermin"]
        state = LivingWorldState.from_dict(raw)
        self.assertFalse(state.channels)
        self.assertFalse(any(plot.weeds or plot.vermin for plot in state.crops.values()))

    @unittest.skipUnless(sys.platform=="win32" and LIBRARY.is_file(), "optional Blood DLL")
    def test_live_dll_channel_branch_and_full_crop_state_match(self):
        sim, reference = beds(), beds(True)
        with terrain_worker() as client, husbandry_batches(sim,client,verify=True) as stats:
            for hour in range(1, 25):
                for world in (sim, reference):
                    world.environment.hourly_update(hour*60)
                self.assertEqual(sim.state.to_dict(),reference.state.to_dict())
            for day in range(1, 8):
                for world in (sim, reference):
                    world.environment.coarse_advance(1440*day, 1440*(day+1))
                self.assertEqual(sim.state.to_dict(),reference.state.to_dict())
        self.assertEqual(stats["channels"],192)
        self.assertEqual(stats["verified"],stats["batches"])
        self.assertEqual(stats["errors"]+stats["fallback"],0)

    def test_growth_uses_channel_water_before_each_hour(self):
        sim, slow = beds(), beds()
        sim.environment.coarse_advance(0,1440)
        for hour in range(1,25):
            slow.environment.hourly_update(hour*60)
        self.assertEqual(sim.state.to_dict(),slow.state.to_dict())

    def test_pixel_sheet_dry_wet_and_turns(self):
        try:
            import pygame
        except ImportError:
            self.skipTest("optional pygame")
        from worldseed.presentation.channel_art import surface
        sprites = [pygame.image.tobytes(surface(pygame, i),"RGBA") for i in (5,21,26,31)]
        self.assertEqual(len(set(sprites)),4)
