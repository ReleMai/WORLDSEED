"""The Workshop start must give one usable, persistent home and a first job."""
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CraftCommand, SmithCommand, StoreCommand
from worldseed.systems import smith_shop, workshop_home, workshop_start
from worldseed.systems.civic_leagues import LEAGUES
from worldseed.systems.homestead_blueprints import doorway, footprint
from worldseed.systems.interiors import placement_clear, position_clear, exit_reachable
from worldseed.systems.state import CasingIntelState, LivingWorldState, SettlementState, FactionState, NPCState
from worldseed.ui.housing_window import report


def street(sim):
    town = SettlementState("town", "Oakstead", 0, 0, 13, 13, 20, "culture", "faith", "faction")
    sim.state.settlements[town.uid] = town
    sim.state.factions["faction"] = FactionState("faction", "Oak League", "culture")
    physical = sim.settlement_physicalization
    road = SimpleNamespace(blocked=False, polyline=[(x, 13) for x in range(8, 18)])
    physical._skeletons[town.uid] = SimpleNamespace(plan=SimpleNamespace(rank="hamlet"), roads=[road])
    physical._active_settlement_ids = (town.uid,)
    return town, road


class WorkshopStartTests(unittest.TestCase):
    def test_blacksmith_can_start_tools_weapons_and_armor_without_fetching_fittings(self):
        from worldseed.systems import home_furnishings, smithing, smith_patterns
        sim, _ = prepared_engine(self)
        sim.state.player_origin = "workshop"
        sim.state.player_crafting_discovery_enabled = True
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.items.clear()
        street(sim)
        workshop_start.begin(sim, "Blacksmith")
        for iid in (smith_shop.HAMMER, smith_shop.ARMOR_HAMMER, smith_shop.TONGS):
            self.assertEqual(inv.count(iid), 1)
        self.assertEqual(inv.count("core:coal"), 6)  # one smelt, initial heat, three reheats
        patterns = smith_patterns.patterns(sim)
        for rid in ("core:iron_pick", "core:iron_sword", "core:iron_helmet",
                    "core:craft_smith_tongs", "core:craft_smith_hammer", "core:craft_armor_hammer"):
            billet = {"material": "core:iron", "item": "core:iron_bloom"}
            self.assertEqual(smithing.requirements(sim, billet, patterns[rid]), "", rid)
        catalog = home_furnishings.catalog(sim.registry)
        for fixture in (smith_shop.SMELTER, smith_shop.MOLD, smith_shop.FURNACE, smith_shop.ANVIL, smith_shop.TROUGH):
            self.assertTrue(catalog[fixture])
            for iid, count in catalog[fixture].items():
                self.assertIn(iid, sim.registry.items)
                self.assertGreater(count, 0)

    def test_seed_selects_all_five_independently_of_order_and_town(self):
        cases = {b"mint":"Carpenter", b"workshop":"Fisherman", b"copper":"Blacksmith",
                 b"oak":"Alchemist", b"wheat":"Farmer"}
        for seed in (*cases, *reversed(cases)):
            self.assertIn(workshop_start.town_kind(seed), ("hamlet","village","capital"))
            self.assertEqual(workshop_start.trade_for(seed).name, cases[seed])

    def test_each_workshop_has_real_kit_storage_and_first_job_after_sqlite_roundtrip(self):
        for trade in workshop_start.TRADES:
            with self.subTest(trade=trade.name):
                sim, db = prepared_engine(self)
                sim.state.player_origin = "workshop"
                sim.state.player_crafting_discovery_enabled = True
                inv = sim.entities.get(sim.player_id, Inventory)
                inv.items.clear()
                town, road = street(sim)
                # Every profession can now be chosen on the same prepared street.
                workshop_start.begin(sim, profession=trade.name)
                plan = sim.interiors.current_plan()
                site = sim.state.homesteads[plan.building_id]
                self.assertTrue(sim.homestead.completed(plan.building_id))
                self.assertEqual(plan.owner_uid, "player")
                self.assertEqual(sim.state.door_security[plan.door_uid].owner_uid, "player")
                self.assertIn(doorway(site)[1][:2], road.polyline)
                self.assertFalse({xy[:2] for xy in footprint(site)}.intersection(road.polyline))
                smith = trade.occupation == "smith"
                extra = [smith_shop.SMELTER, smith_shop.MOLD, smith_shop.ANVIL, smith_shop.TROUGH] if smith else []
                self.assertEqual([f.piece_id for f in plan.furniture],
                                 [trade.piece, "core:single_bed_piece", *extra, "core:house_chest_piece"])
                stores = [sim.interiors.container_for_furniture(f.uid) for f in plan.furniture]
                self.assertEqual(stores[:-1], [None] * (len(stores)-1))
                chest = stores[-1]
                supplies = workshop_start.SMITH_RESERVES if smith else {}
                self.assertEqual((chest.owner, chest.items), ("player", supplies))
                for f in plan.furniture:
                    self.assertEqual(sim.interiors.furniture_use_status(f.uid), "available")
                self.assertEqual(sim.state.player_equipment, workshop_start.GEAR)
                self.assertEqual(inv.count("core:copper_coin"), 30)
                for name, qty in trade.kit:
                    self.assertEqual(inv.count("core:"+name), qty)
                for name in (*workshop_start.BASICS, *trade.lessons):
                    self.assertIn("core:"+name, sim.state.player_discovered_recipes)
                self.assertIn(town.uid, sim.state.visited_settlements)
                self.assertEqual(validate_sim_state(sim.state.to_dict()), [])
                with patch.object(sim,"_advance_time"),patch.object(sim,"_post_action"):
                    sim.execute(StoreCommand(sim.player_id,"core:copper_coin",1,chest.uid))
                self.assertEqual(chest.items, {**supplies, "core:copper_coin":1})
                saved, _ = reload_engine(self,sim,db)
                self.assertEqual(saved.state.player_languages[town.culture_id],100)
                self.assertEqual(saved.interiors.current_plan().furniture,plan.furniture)
                self.assertEqual(saved.state.player_equipment,workshop_start.GEAR)
                data = report(saved,site["uid"],plan=saved.interiors.current_plan())
                self.assertIn(("Resident’s trade",trade.name,""), data["tabs"]["work"])
                if smith:
                    self.assertCountEqual(data["tabs"]["belongings"][1:], [
                        ("Stored", f"{qty} × {saved.registry.items[iid].name}", iid)
                        for iid, qty in supplies.items()])
                else:
                    self.assertIn(("Contents","Empty",""), data["tabs"]["belongings"])
                self.assertEqual(saved.interiors.container_for_furniture(plan.furniture[-1].uid).items,chest.items)
                pack = saved.entities.get(saved.player_id, Inventory)
                self.assertEqual(pack.count("core:copper_coin"),29)
                self.assertIn(trade.station,saved._player_station_ids())
                ctx = SimpleNamespace(sim=saved,registry=sim.registry,player_id=saved.player_id)
                station = plan.furniture[0]
                with patch.object(app,"_select",return_value="use"),patch.object(app,"_crafting_menu") as craft, \
                        patch("worldseed.ui.smithing.play") as play:
                    app._interior_context_menu(ctx,None,station.x,station.y,"furniture",station.uid)
                    if smith:
                        craft.assert_not_called()
                        play.assert_called_once_with(ctx, None, station)
                    else:
                        play.assert_not_called()
                        craft.assert_called_once_with(ctx,None,"workshops",trade.station)
                with patch.object(saved,"_advance_time"),patch.object(saved,"_post_action"):
                    if trade.name in ('Carpenter','Fisherman'):
                        # These recipes require a blade in hand after the equipment overhaul.
                        from worldseed.systems.quick_equipment import shortcut
                        from worldseed.sim.commands import BindQuickSlotCommand
                        from worldseed.systems.gear_slots import in_hand
                        saved.execute(BindQuickSlotCommand(saved.player_id,'1','core:stone_knife'))
                        saved.execute(shortcut(saved.state,pack,saved.registry,saved.player_id,'1'))
                        self.assertEqual(in_hand(saved.state),'core:stone_knife')
                    saved.execute(CraftCommand(saved.player_id,trade.first_recipe))
                if smith:
                    self.assertIn("smelter", saved.log[-1].message.lower())
                    smithy = saved.interiors.current_plan().furniture
                    smelter = smithy[2]
                    for fitting in (smithy[0], *smithy[2:-1]):
                        with patch.object(app, "_select", return_value="use") as select, \
                                patch("worldseed.ui.smithing.play") as play:
                            app._interior_context_menu(ctx, None, fitting.x, fitting.y, "furniture", fitting.uid)
                            rows = select.call_args.args[2]
                            use = [title for key, title in rows if key in ("use", "smith")]
                            self.assertEqual(len(use), 1)
                            self.assertTrue(use[0].startswith("Use "))
                            if fitting.piece_id == smith_shop.MOLD:
                                self.assertEqual(use[0], "Use ingot mold")
                            play.assert_called_once_with(ctx, None, fitting)
                    with patch.object(saved, "_advance_time"), patch.object(saved, "_post_action"):
                        saved.execute(SmithCommand(saved.player_id, smelter.uid, "smelt",
                                                   payload=(2, 0, 0, 0, 0, 2) + (1,) * 80))
                    self.assertEqual(saved.state.smith_work["stage"], "crucible")
                else:
                    self.assertIn("complete",saved.log[-1].message)
                with self.assertRaises(ValueError):
                    workshop_start.begin(saved)
                for turn in range(4):
                    rotated = workshop_home._interior(dict(site,orientation=turn),trade)
                    self.assertTrue(position_clear(rotated,2850,2950))
                    self.assertTrue(exit_reachable(rotated,2850,2950))
                    for f in rotated.furniture:
                        self.assertTrue(placement_clear(rotated,f.rect,f.uid),f)

    def test_contacts_are_local_include_all_represented_guilds_and_survive_save(self):
        sim, _ = prepared_engine(self)
        town, _ = street(sim)
        trade = workshop_start.trade_for(b"copper")
        state = sim.state
        state.player_origin = "workshop"
        for idx, occupation in enumerate(["guard","merchant","smith","farmer"] + ["gatherer"]*16):
            uid = f"person:{idx}"
            state.npcs[uid] = NPCState(uid, uid, 24, occupation, [], 13, 13, 0, town.uid, town.faction_id)
        state.npcs["stranger"] = NPCState("stranger","Guest",42,"smith",[],13,13,0,"elsewhere","other")
        workshop_start._introduce(sim,town,trade)
        learned = LivingWorldState.from_dict(state.to_dict())
        self.assertEqual(learned.player_faction_reputation[town.faction_id],12)
        self.assertIn(town.faction_id,learned.discovered_factions)
        self.assertGreaterEqual(len(learned.introduced_npcs),15)
        self.assertNotIn("stranger", learned.discovered_npcs)
        self.assertFalse(learned.npcs["stranger"].relationships)
        for _, group in LEAGUES.values():
            members = [learned.npcs[u] for u in learned.introduced_npcs if learned.npcs[u].occupation in group]
            self.assertTrue(members)
            for n in members:
                self.assertGreaterEqual(n.relationships["player"]["trust"],16)
        state.npcs = dict(reversed(list(state.npcs.items())))
        state.introduced_npcs.clear()
        workshop_start._introduce(sim,town,trade)
        self.assertEqual(learned.introduced_npcs,state.introduced_npcs)
        state.casing_intel["shop"] = CasingIntelState("shop",town.uid,owner_uid="player",
                                                     household_notes={"occupation":trade.name})
        before = deepcopy(state.to_dict())
        work = report(sim,"shop",plan=SimpleNamespace(owner_uid="player"))["tabs"]["work"]
        self.assertEqual([k for k,_,_ in work].count("Guild trust"),len(LEAGUES))
        self.assertIn(("Faction standing","Oak League  +12",""),work)
        self.assertEqual(state.to_dict(),before)

    def test_blocked_streets_never_overwrite_other_saves_or_leave_partial_starts(self):
        sim, _ = prepared_engine(self)
        _, road = street(sim)
        road.blocked = True
        before = sim.player_pos
        with self.assertRaises(workshop_start.NoFrontage):
            workshop_home._building_lot(sim)
        self.assertEqual(sim.player_pos,before)
        self.assertFalse(sim.state.homesteads)
        with TemporaryDirectory() as folder:
            path = Path(folder)/"Trade.db"
            sel = app.StartSelection(path, True, "Trade", "aabb", "Rowan", "workshop")
            with patch.object(app,"_open_world",side_effect=workshop_start.NoFrontage) as launch:
                with self.assertRaises(workshop_start.NoFrontage):
                    app._load_context(sel)
                self.assertEqual(launch.call_count,3)
                self.assertFalse(path.exists())
                path.write_bytes(b"original")
                with self.assertRaises(FileExistsError):
                    app._load_context(sel)
                self.assertEqual(path.read_bytes(),b"original")
                self.assertEqual(launch.call_count,3)

    def test_retry_skips_a_full_town_and_discards_its_partial_ledger(self):
        def choose(sel, progress, prepare, *, workshop_db, tried):
            if not tried:
                workshop_db.set_meta("first_site","occupied")
                workshop_db.connection.commit()
                tried.add((1,2))
                raise workshop_start.NoFrontage
            self.assertEqual(tried,{(1,2)})
            with self.assertRaises(KeyError):
                workshop_db.get_meta("first_site")
            return workshop_db
        with TemporaryDirectory() as folder, patch.object(app,"_open_world",side_effect=choose):
            sel = app.StartSelection(Path(folder)/"Retry.db", True, "Retry", "aabb", "Rowan", "workshop")
            db = app._load_context(sel)
            try:
                self.assertEqual(db.get_meta("world_seed"),"aabb")
                self.assertTrue(sel.path.exists())
            finally:
                db.close()
