"""Real command, offer, settlement and menu paths for the quest journal."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_dialogue_tree_navigation import RecordingDialogueTerm
from tools.reference_scene_fixtures import build_fixture
from worldseed.app import GameContext, _action_palette, _conversation_menu, _save
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import BuildCommand, CommissionCommand, CraftCommand, DiscoveryPotCommand, GatherCommand
from worldseed.sim.engine import Simulation
from worldseed.systems.commissions import offers, progress
from worldseed.systems.state import FactionState, LivingWorldState
from worldseed.ui.screens import faction_detail_screen, journal_screen, settlement_detail_screen


class Term(RecordingDialogueTerm):
    def present_menu(self, title, rows, selected, **kwargs):
        self.present_feature_menu("menu", title, rows, selected, **kwargs)

    def present(self, text):
        self.frames.append({"text": text})


def hover(key):
    return lambda frame: f'UI_HOVER:{frame["rows"].index(key)}'


class QuestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.f = build_fixture("village_street", self.registry, Path(temp.name))
        self.addCleanup(self.f.close)
        self.sim = sim = self.f.sim
        self.pid = sim.player_id
        self.ctx = GameContext(self.f.db, sim.registry, sim.world, sim.entities, sim, self.pid)
        self.inv = sim.entities.get(self.pid, Inventory)
        self.pos = sim.entities.get(self.pid, Position)
        self.s = s = sim.state
        self.town = town = s.settlements[sim.settlement_physicalization.active_settlement_ids[0]]
        self.market = self.pos.value = sim.npc_commerce.market_position(town)
        s.discovered_settlements = [town.uid]
        s.visited_settlements = [town.uid]
        s.factions["faction:local"] = FactionState("faction:local", "Guild", town.culture_id)
        town.faction_id = "faction:local"
        town.knowledge.append("tech:smelting")
        s.discovered_factions = [town.faction_id]
        s.player_crafting_discovery_enabled = True
        s.player_discovered_recipes = ["core:reclaim_plant_fiber"]
        self.npc = n = next(iter(s.npcs.values()))
        n.age, n.wealth, n.occupation = 32, 60, "farmer"
        n.relationships["player"] = dict(trust=12, familiarity=8)
        n.knowledge = ["tech:smelting"]
        s.discovered_npcs = s.introduced_npcs = [n.uid]

    def command(self, action, row):
        self.sim.execute(CommissionCommand(self.pid, action, row.uid, row.npc))
        return self.sim.log[-1].message

    def order(self):
        return next(q for q in offers(self.sim) if q.recipe == "core:reclaim_plant_fiber")

    def meet(self):
        self.pos.value = WorldPos(self.npc.x, self.npc.y, self.npc.z)

    def test_market_command_tracks_prior_work_delivery_and_prepaid_copper_once(self):
        s, town, sim = self.s, self.town, self.sim
        quote = self.order()
        coins, cash = self.inv.count("core:copper_coin"), town.wealth
        existing = self.inv.count(quote.item)
        self.inv.add(quote.item, 10)
        self.command("accept", quote)
        self.command("accept", quote)
        job = s.player_commissions[quote.uid]
        self.assertEqual(cash, town.wealth + quote.copper)
        self.assertEqual(progress(sim, job), existing + 10)
        self.inv.items.pop(quote.item)
        self.inv.items.pop("core:brush", None)
        sim.execute(CraftCommand(self.pid, quote.recipe))
        self.assertEqual(job.progress, 0)
        self.inv.add("core:brush", 8)
        sim.execute(CraftCommand(self.pid, quote.recipe, batches=4))
        self.assertEqual(min(progress(sim, job), job.quantity), quote.quantity)
        self.assertEqual(self.inv.count(quote.item), 4)
        self.pos.value = self.market.moved(4, 0)
        self.assertIn("Return", self.command("deliver", quote))
        self.pos.value = self.market
        self.inv.remove(quote.item, 4)
        self.assertIn("Bring", self.command("deliver", quote))
        self.inv.add(quote.item, 4)
        before = town.stocks.get(quote.item, 0)
        # A local worker can sell to the market during the 52 minutes of crafting.
        # Delivery draws exclusively on the copper already reserved at acceptance.
        treasury = town.wealth
        self.assertEqual(self.inv.count("core:copper_coin"), coins)
        self.assertIn("Paid", self.command("deliver", quote))
        self.assertIn("no longer active", self.command("deliver", quote))
        self.assertEqual(self.inv.count(quote.item), 4 - quote.quantity)
        self.assertEqual(town.stocks[quote.item], before + quote.quantity)
        self.assertEqual(town.wealth,treasury)
        self.assertEqual(self.inv.count("core:copper_coin"), coins + quote.copper)
        self.assertEqual(s.player_faction_reputation, {town.faction_id: 2})
        self.assertIn("tech:smelting", s.player_knowledge)
        self.assertEqual(sum(t.kind == "town_commission" for t in s.market_transactions.values()), 1)
        self.assertGreaterEqual(town.market_load, quote.quantity)
        self.assertFalse(any(q.item == quote.item for q in offers(sim)))
        self.assertIn("Guild +2", journal_screen(sim))

    def test_preowned_supplies_and_box_pay_once_through_real_graphical_controls(self):
        import os
        from unittest.mock import Mock
        from worldseed.ui.quest_board import choose_quest, submit
        from worldseed.ui.session import RouteState, NavigationStack
        from worldseed.ui.pygame_terminal import PygameTerminal
        if not PygameTerminal.available():
            self.skipTest("pygame optional")
        self.enterContext(patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"))
        term = PygameTerminal(800, 520)
        term.enter()
        self.addCleanup(term.restore)
        term._local_sound = Mock()
        nav = NavigationStack(RouteState("parent", "Market", selected=3, scroll=2))
        baseline = nav.snapshot()
        job = offers(self.sim)[0]
        self.inv.add(job.item, job.quantity + 2)
        original = self.inv.count(job.item)
        term.read_key = Mock(side_effect=["UI_SELECT:0","ESC","ESC"])
        before = self.s.to_dict()
        self.assertIsNone(choose_quest(self.ctx,term,nav))
        self.assertEqual(before, self.s.to_dict())
        self.assertEqual(baseline, nav.snapshot())

        def click(token):
            rect = next(r for r,k in term._pointer_targets if k == token)
            self.assertTrue(term.screen.get_rect().contains(rect))
            return term._hit_token(rect.center)

        tokens = iter(["UI_SELECT:0","UI_SELECT:0"])
        term.read_key = lambda: click(next(tokens))
        accept = choose_quest(self.ctx,term,nav)
        self.assertEqual(accept.uid, job.uid)
        submit(self.ctx,term,accept)
        submit(self.ctx,term,accept)
        self.assertEqual(self.s.player_commissions[job.uid].progress,0)
        tokens = iter(["UI_ACTION:box","UI_SELECT:0","UI_SELECT:0"])
        term.read_key = lambda: click(next(tokens))
        delivery = choose_quest(self.ctx,term,nav)
        xp = self.s.player_experience
        submit(self.ctx,term,delivery)
        submit(self.ctx,term,delivery)
        self.assertEqual(self.inv.count(job.item), original-job.quantity)
        self.assertEqual(self.s.player_experience, xp+40)
        self.assertEqual(self.s.player_commissions[job.uid].progress,job.quantity)
        self.assertEqual(nav.snapshot(), baseline)
        effects = [c.args[0] for c in term._local_sound.play.call_args_list if c.args[0] in ("tear","payout")]
        self.assertEqual(effects, ["tear","payout"])
        _save(self.ctx, backup=False)
        self.assertFalse(self.f.db.verify())

    def test_personal_gather_is_a_physical_transfer_and_improves_actual_trust(self):
        sim, n = self.sim, self.npc
        self.meet()
        quote = next(q for q in offers(sim, n.uid) if q.kind == "gather")
        self.assertEqual(quote.item, "core:brush")
        initial = self.inv.count("core:copper_coin") + n.wealth
        town_stock = self.town.stocks.copy()
        self.command("accept", quote)
        job = self.s.player_commissions[quote.uid]
        with patch.object(sim.resources, "_base_feature", return_value="core:fallen_branches"):
            sim.execute(GatherCommand(self.pid))
        self.assertEqual(min(progress(sim, job), job.quantity), quote.quantity)
        self.assertGreaterEqual(self.inv.count(job.item), job.quantity)
        self.pos.value = self.market.moved(50, 0)
        self.assertIn("Return", self.command("deliver", quote))
        self.meet()
        with patch.object(sim.physical_goods, "carry_fit", return_value=0):
            self.assertIn("no room", self.command("deliver", quote))
        self.assertEqual(job.status, "active")
        had = n.inventory.get(job.item, 0)
        self.assertIn("Trust +3", self.command("deliver", quote))
        self.assertEqual(n.relationships["player"]["trust"], 15)
        self.assertEqual(n.inventory[job.item], had + job.quantity)
        self.assertEqual(town_stock, self.town.stocks)
        self.assertEqual(initial, self.inv.count("core:copper_coin") + n.wealth)
        self.assertEqual(self.s.player_faction_reputation, {})

    def test_one_batch_cannot_fill_two_orders_for_the_same_item(self):
        self.npc.occupation = "weaver"
        self.npc.assigned_process_id = "core:cloth_weaving"
        self.meet()
        private = next(q for q in offers(self.sim, self.npc.uid) if q.item == "core:fiber")
        self.pos.value = self.market
        public = self.order()
        self.command("accept", public)
        self.meet()
        self.assertNotIn(private.item, [q.item for q in offers(self.sim, self.npc.uid)])
        self.assertIn("no longer available", self.command("accept", private))
        existing = self.inv.count(public.item)
        self.inv.add("core:brush", 4)
        self.sim.execute(CraftCommand(self.pid, "core:reclaim_plant_fiber", batches=2))
        self.assertEqual(list(self.s.player_commissions), [public.uid])
        self.assertEqual(progress(self.sim, self.s.player_commissions[public.uid]), existing + 2)

    def test_hunting_research_cannot_supply_the_commission(self):
        sim, inv = self.sim, self.inv
        for item, qty in sim.registry.structures["core:campfire"].cost.items():
            inv.add(item, qty)
        inv.add("core:game_ribs", 3)
        sim.execute(BuildCommand(self.pid, "core:campfire"))
        sim.execute(DiscoveryPotCommand(self.pid, ("core:game_ribs",), "core:campfire"))
        self.assertIn("core:game_grill", self.s.player_discovered_recipes)
        self.assertEqual(inv.count("core:game_ribs"),3)
        quote = next(q for q in offers(sim) if q.recipe == "core:game_grill")
        self.command("accept", quote)
        self.assertIn("Bring", self.command("deliver", quote))
        sim.execute(CraftCommand(self.pid, quote.recipe, batches=2))
        before = self.town.stocks.get(quote.item, 0)
        self.assertIn("Paid", self.command("deliver", quote))
        self.assertEqual(inv.count(quote.item), 0)
        self.assertEqual(self.town.stocks.get(quote.item), before + quote.quantity)

    def test_discovery_range_stale_quote_and_personal_consent_are_authoritative(self):
        sim, town, n = self.sim, self.town, self.npc
        quote = self.order()
        self.s.visited_settlements.clear()
        self.assertEqual(offers(sim), ())
        self.command("accept", quote)
        self.s.visited_settlements = [town.uid]
        self.pos.value = self.market.moved(3, 0)
        self.command("accept", quote)
        self.pos.value = self.market
        town.stocks[quote.item] = sim.economy.targets[quote.item]
        self.command("accept", quote)
        self.assertNotIn(quote.item, [q.item for q in offers(sim)])
        self.meet()
        personal = offers(sim, n.uid)[0]
        self.s.introduced_npcs = []
        self.command("accept", personal)
        self.s.introduced_npcs = [n.uid]
        self.s.player_crime_heat[town.uid] = 90
        self.command("accept", personal)
        self.assertFalse(self.s.player_commissions)
        self.s.player_crime_heat.clear()
        self.assertEqual(offers(sim, n.uid), offers(sim, n.uid))
        sim.execute(CommissionCommand(self.pid+1, "accept", personal.uid, n.uid))
        self.assertFalse(self.s.player_commissions)

    def test_withdraw_and_time_boundary_refunds_and_expiry_standing(self):
        sim, town = self.sim, self.town
        cash = town.wealth
        first, second = offers(sim)[:2]
        self.command("accept", first)
        self.command("accept", second)
        self.command("withdraw", first)
        self.command("withdraw", first)
        self.assertEqual(cash - town.wealth, second.copper)
        self.s.clock_minute = sim.clock.minute = second.deadline - 1
        sim._advance_time(1)
        self.assertEqual(self.s.player_commissions[second.uid].status, "expired")
        self.assertEqual(self.s.player_faction_reputation[town.faction_id], -1)
        self.assertEqual(town.wealth, cash)
        self.command("deliver", second)
        self.assertEqual(town.wealth, cash)

    def test_missing_patron_cancels_and_returns_escrow_to_community(self):
        self.meet()
        q = offers(self.sim, self.npc.uid)[0]
        self.command("accept", q)
        before = self.town.wealth
        self.npc.alive = False
        self.sim._advance_time(1)
        self.assertEqual(self.s.player_commissions[q.uid].status, "cancelled")
        self.assertEqual(self.town.wealth, before + q.copper)
        self.assertEqual(self.s.player_faction_reputation, {})

    def test_offline_expiry_and_reputation_change_the_next_quote(self):
        old = self.order()
        self.s.player_faction_reputation[self.town.faction_id] = 6
        new = self.order()
        self.assertIn("Extra town quest pay 1c", faction_detail_screen(self.sim, self.town.faction_id))
        self.assertEqual(old.copper + old.quantity, new.copper)
        self.assertIn("no longer available", self.command("accept", old))
        self.command("accept", new)
        self.s.clock_minute = self.sim.clock.minute = new.deadline - 1
        self.sim.advance_offline(1, "safe")
        self.assertEqual(self.s.player_commissions[new.uid].status, "expired")
        self.assertEqual(self.s.player_faction_reputation[self.town.faction_id], 5)

    def test_history_and_open_promises_are_bounded(self):
        original = self.town.wealth
        for _ in range(27):
            job = self.order()
            self.command("accept", job)
            self.command("withdraw", job)
            self.assertFalse(any(q.item == job.item for q in offers(self.sim)))
            self.s.clock_minute = self.sim.clock.minute = self.sim.clock.minute + 1440
        self.assertEqual(len(self.s.player_commissions), 24)
        self.assertEqual(original, self.town.wealth)
        for _ in range(4):
            job = offers(self.sim)[0]
            self.command("accept", job)
        self.assertEqual(offers(self.sim), ())
        self.assertEqual(len(self.s.player_commissions), 28)

    def test_material_lead_never_unlocks_a_recipe_or_reveals_an_unvisited_market(self):
        self.s.player_discovered_recipes = []
        quote = next(q for q in offers(self.sim) if q.kind == "craft")
        self.command("accept", quote)
        before = self.f.authority_fingerprint()
        self.assertIn("Try these samples", journal_screen(self.sim))
        self.assertIn("Town board at", settlement_detail_screen(self.sim, self.town.uid))
        self.assertEqual(before, self.f.authority_fingerprint())
        self.assertNotIn(quote.recipe, self.s.player_discovered_recipes)
        self.s.visited_settlements.clear()
        self.assertNotIn("Town board at", settlement_detail_screen(self.sim, self.town.uid))

    def test_visiting_visible_market_counts_when_town_center_is_out_of_sight(self):
        self.s.discovered_settlements.clear()
        self.s.visited_settlements.clear()
        self.town.x = self.market.x + 80
        self.assertEqual(offers(self.sim), ())
        self.assertFalse(self.s.visited_settlements)
        Simulation._discover(self.sim, self.pos.value)
        self.assertIn(self.town.uid, self.s.visited_settlements)
        self.assertTrue(offers(self.sim))

    def test_old_save_and_detached_active_checkpoint_verification(self):
        quote = self.order()
        self.command("accept", quote)
        self.s.player_faction_reputation[self.town.faction_id] = 10
        _save(self.ctx, backup=False)
        self.assertFalse(self.f.db.verify())
        raw = self.s.checkpoint_snapshot()
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.player_commissions, self.s.player_commissions)
        self.assertEqual(restored.player_faction_reputation, self.s.player_faction_reputation)
        raw["player_commissions"][quote.uid]["progress"] = 99
        self.assertIn("invalid player commissions or faction reputation", validate_sim_state(raw))
        self.assertEqual(self.s.player_commissions[quote.uid].progress, 0)
        del raw["player_commissions"], raw["player_faction_reputation"]
        legacy = LivingWorldState.from_dict(raw)
        self.assertFalse(legacy.player_commissions)
        self.assertFalse(legacy.player_faction_reputation)

    def test_actual_action_hub_widget_selection_and_escape_are_observational(self):
        term = Term(["\r", hover("quests"), "\r", hover(self.order().uid), "\r", "\r", "ESC",
                     "ESC", "ESC", "ESC", "ESC"], capacity=15)
        before = self.f.authority_fingerprint()
        _action_palette(self.ctx, term)
        self.assertEqual(before, self.f.authority_fingerprint())
        pages = [f for f in term.frames if f.get("title") == "Town board & quests"]
        self.assertEqual(pages[-1]["rows"][pages[-1]["selected"]], self.order().uid)
        self.assertTrue(any("Existing supplies" in f.get("text", "") for f in term.frames))
        parent = term.frames[-2]
        self.assertEqual(parent["rows"][parent["selected"]], "quests")

    def test_real_conversation_can_accept_without_duplicate_acquisition(self):
        self.meet()
        term = Term([hover("quests"), "\r", "\r", "DOWN", "\r", "ESC"], capacity=20)
        _conversation_menu(self.ctx, term, self.npc)
        job, = self.s.player_commissions.values()
        self.assertEqual(job.npc, self.npc.uid)
        self.assertIn("Accepted", term.frames[-1]["data"]["response"])
        self.assertIn(self.npc.name, journal_screen(self.sim))
