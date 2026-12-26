"""Drive the real market widgets and observe which commands cross into simulation."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import BarterCommand, BuyCommand, SellCommand


class MarketKeys:
    def __init__(self, keys):
        self.keys = iter(keys)
        self.frames = []

    def present_menu(self, title, rows, selected, **kwargs):
        self.frames.append((title, rows[selected].key, kwargs['subtitle'], [row.label for row in rows]))

    def size(self):
        return 90, 24

    def read_key(self):
        return next(self.keys)


class SurvivalTradeTests(unittest.TestCase):
    def setUp(self):
        self.inv = Inventory({'core:copper_coin': 100, 'wood': 9, 'apple': 5})
        self.town = SimpleNamespace(uid='town', name='Mill', stocks={'fish': 10, 'pear': 8},
                                    wealth=100, currency_id='', barter_enabled=True)
        self.state = SimpleNamespace(player_stealth_mode=False, player_bounties={},
                                     player_equipment={}, player_equipped_artifacts={}, artifacts={})
        self.execute = Mock()
        sim = SimpleNamespace(state=self.state, execute=self.execute, log=[],
                              economy=SimpleNamespace(currency_quote=lambda town, value: ('Marks', value * 2)),
                              player_trade_total=lambda town, iid, buy, n: n * (4 if buy else 2) + n - 1,
                              player_barter_value=lambda town, goods, offer: sum(goods.values()) * (2 if offer else 4),
                              player_barter_balance=lambda town, give, take: sum(give.values()) * 2 - sum(take.values()) * 4)
        items = {key: SimpleNamespace(name=key.title()) for key in ('fish', 'pear', 'wood', 'apple')}
        self.ctx = SimpleNamespace(player_id=1, sim=sim, registry=SimpleNamespace(items=items),
                                   entities=SimpleNamespace(get=lambda pid, cls: self.inv))

    def market(self, *keys):
        term = MarketKeys(keys)
        before = deepcopy((self.town, self.inv, self.state))
        with patch.object(app, '_near_market', return_value=self.town):
            app._handle_menu(self.ctx, term, 'o')
        self.assertEqual(before, (self.town, self.inv, self.state))
        return term.frames

    def test_escape_restores_the_selected_good_then_the_market_mode(self):
        for key, mode, good in (('1', 'buy', 'pear'), ('2', 'sell', 'wood')):
            frames = self.market(key, 'DOWN', '\r', 'ESC', 'ESC', 'ESC')
            self.assertEqual([row[:2] for row in frames[-3:]],
                             [('QUANTITY', '1'), (mode.upper(), good), ('Mill MARKET', mode)])
        self.execute.assert_not_called()

    def test_quantity_back_restores_a_later_market_page(self):
        for index in range(25):
            iid = f'tool_{index:02d}'
            self.town.stocks[iid] = 4
            self.ctx.registry.items[iid] = SimpleNamespace(name=iid)
        frames = self.market('1', 'END', '\r', 'ESC', 'ESC', 'ESC')
        self.assertEqual(frames[-2], frames[2])
        self.assertEqual(frames[-2][1], 'tool_24')
        self.execute.assert_not_called()

    def test_short_barter_reason_fits_the_text_fallback(self):
        frames = []
        keys = iter(['3', '1', '1', '1', '1'] + ['ESC'] * 6)
        term = SimpleNamespace(size=lambda: (42, 14), read_key=lambda: next(keys), present=frames.append)
        with patch.object(app, '_near_market', return_value=self.town):
            app._handle_menu(self.ctx, term, 'o')
        self.assertIn('short by 2c', frames[5])
        for text in frames:
            self.assertLessEqual(len(text.splitlines()), 14)
            self.assertTrue(all(len(line) <= 42 for line in text.splitlines()))
        self.execute.assert_not_called()

    def test_escape_unwinds_each_barter_step_without_trading(self):
        frames = self.market('3', '2', '2', '2', '1', *(['ESC'] * 6))
        self.assertEqual([row[:2] for row in frames[-6:]], [
            ('BARTER · REVIEW', 'confirm'), ('BARTER · REQUEST QUANTITY', '1'),
            ('BARTER · REQUEST', 'pear'), ('BARTER · OFFER QUANTITY', '5'),
            ('BARTER · OFFER', 'wood'), ('Mill MARKET', 'barter')])
        self.execute.assert_not_called()

    def test_short_barter_has_no_confirmation_and_change_returns_to_offer(self):
        frames = self.market('3', '1', '1', '1', '1', '\r', 'ESC', 'ESC')
        review = frames[-3]
        self.assertIn('short by 2c', review[2])
        self.assertEqual(review[3], ['Change offer'])
        self.assertEqual(frames[-2][0], 'BARTER · OFFER')
        self.execute.assert_not_called()

    def test_no_stock_funds_or_barter_show_reasons_without_a_command(self):
        self.inv.items['core:copper_coin'] = 1
        self.town.wealth = 1
        for mode, reason in (('1', 'Short by 3c'), ('2', 'Short by 1c')):
            frames = self.market(mode, '1', '\r', 'ESC', 'ESC')
            self.assertIn(reason, frames[2][2])
            self.assertEqual(frames[2][3], ['Back'])
        self.town.stocks.clear()
        self.assertIn('stock', self.market('1', 'ESC', 'ESC')[1][2])
        self.town.barter_enabled = False
        self.assertIn('not accepting', self.market('3', 'ESC', 'ESC')[1][2])
        self.execute.assert_not_called()

    def test_both_sides_cap_quantity_using_cumulative_quotes(self):
        self.inv.items['core:copper_coin'] = 19
        self.town.wealth = 11
        self.town.currency_id = 'marks'
        for key, item, command, cost in (('1', 'fish', BuyCommand, 19), ('2', 'apple', SellCommand, 11)):
            frames = self.market(key, '1', 'END', '\r')
            self.assertEqual(frames[-1][1], '4')
            self.assertIn(f'{cost}c / {cost * 2} Marks', frames[-1][3][-1])
            self.execute.assert_called_once_with(command(1, 'town', item, 4))
            self.execute.reset_mock()

    def test_equipped_instance_cannot_be_offered_or_sold(self):
        self.inv.items['wood'] = 1
        self.state.player_equipped_artifacts['hand'] = 'stick'
        self.state.artifacts['stick'] = SimpleNamespace(
            uid='stick', base_item='wood', owner='player', condition=100)
        for mode in ('2', '3'):
            frames = self.market(mode, '2', 'ESC', 'ESC', 'ESC')
            self.assertIn('unequipped', frames[2][2])
            self.assertEqual(frames[2][3], ['Back'])
        self.execute.assert_not_called()

    def test_acceptable_barter_submits_once_after_review(self):
        self.market('3', '2', '2', '1', '1', '\r')
        self.execute.assert_called_once_with(BarterCommand(1, 'town', 'wood', 5, 'fish', 1))
