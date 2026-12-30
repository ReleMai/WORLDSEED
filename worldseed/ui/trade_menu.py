"""Read-only market menus. Only a final affordable choice returns a command."""
from itertools import islice

from worldseed.entities.components import Inventory
from worldseed.sim.commands import BarterCommand, BuyCommand, SellCommand
from worldseed.systems.artifacts import available_inventory_quantity
from worldseed.systems.meal_quality import suffix
from worldseed.ui.session import RouteState
from worldseed.ui.trade_quotes import max_affordable_trade, trade_total
from worldseed.ui.widgets import select_menu, prompt_text
from worldseed.ui.stock_browser import next_sort, visible_stacks


def _quantities(limit):
    return sorted({n for n in (1, 5, 10, limit) if 0 < n <= limit})


def _price(sim, town, copper):
    # currency_quote initializes missing currencies. Inspection must not do so.
    if not town.currency_id:
        return f'{copper}c'
    name, units = sim.economy.currency_quote(town.uid, copper)
    return f'{copper}c / {units} {name}'


def _goods(ctx, town, inv, step, exclude=None, query='', order='Catalog'):
    market = step in ('buy', 'request')
    source = town.stocks if market else inv.items
    metadata = {}
    for iid, count in sorted(source.items()):
        item = ctx.registry.items.get(iid)
        if count > 0 and iid != exclude and item and (market or iid != 'core:copper_coin'):
            metadata[iid] = dict(name=item.name, count=count,
                                 mass_kg=getattr(item, 'mass_g', 0)*count/1000,
                                 volume_l=getattr(item, 'volume_ml', 0)*count/1000)
            if iid == 'core:book':
                from worldseed.systems.reading import market_owners
                from worldseed.ui.book_reader import identify_stack
                owner = market_owners(ctx.sim, town) if market else "player"
                identify_stack(ctx.sim.state, metadata[iid], owner)
    for iid, row in visible_stacks(ctx.registry, metadata, query=query, order=order):
        count = row['count']
        if step in ('offer', 'request'):
            value = ctx.sim.player_barter_value(town.uid, {iid: 1}, step == 'offer')
            price = f'{step} value {value}c'
        else:
            price = _price(ctx.sim, town, trade_total(ctx.sim, town.uid, iid, market, 1))
        quantity = f'stock {count}' if market else f'x{count}'
        grade = suffix(getattr(ctx.sim, "state", None), town.uid if market else "player", iid)
        yield iid, f'{row["name"]}{grade} — {quantity} — {price}'


def choose_trade(ctx, term, town, mode, nav):
    if mode == "freight":
        from .freight import choose
        return choose(ctx,term,nav,town=town)
    sim, pid = ctx.sim, ctx.player_id
    inv = ctx.entities.get(pid, Inventory)
    uid, items = town.uid, ctx.registry.items
    window = hasattr(term, '_floating_feature_shell')
    depth = nav.depth
    if mode == 'barter':
        nav.push(RouteState('offer', 'BARTER · OFFER'))
    else:
        nav.push(RouteState(mode, mode.upper()))
    while nav.depth > depth:
        route = nav.current
        step, data = route.route_id, route.payload
        rows, note = [], ''
        browsing = step in ('buy', 'sell', 'offer', 'request')
        if browsing:
            market = step in ('buy', 'request')
            if step == 'offer' and not town.barter_enabled:
                note = 'This market is not accepting barter.'
            else:
                query = data.get('query', '')
                order = data.get('sort', 'Catalog')
                rows = list(_goods(ctx, town, inv, step, data.get('offer'), query, order))
                if not rows:
                    note = 'No matching stock at this market.' if market else 'No goods in your pack to trade.'
                elif step == 'offer':
                    note = 'Choose one good from your pack.'
                elif step == 'request':
                    note = 'Choose a different good from the market.'
                else:
                    note = f"You have {inv.count('core:copper_coin')}c. Market funds {town.wealth}c. First unit shown."
                if window:
                    note = f"{order}  ·  " + (f"Matching {query}  ·  " if query else "") + note
                else:
                    note = f"Sort [O] {order} · Find [/] {query} · " + note
        elif step == 'theft':
            from worldseed.systems.market_theft import quote
            iid = data['item']
            risk = quote(sim, uid, iid)
            if risk.can_attempt:
                note = (f"Take unnoticed {risk.success_percent}%  ·  Reported {risk.detection_percent}%"
                        f"  ·  Fumble {risk.fumble_percent}%")
                rows = [('take', f"Steal 1 × {items[iid].name}"), ('back', 'Cancel')]
            else:
                note = risk.reason
                if sim.state.player_hunting_stance != 'stalk':
                    rows = [('stalk', 'Enter Sneak to check the odds'), ('back', 'Cancel')]
        elif step == 'quantity':
            buy = mode == 'buy'
            iid = data[mode]
            stock = town.stocks.get(iid, 0) if buy else available_inventory_quantity(sim.state, inv, iid)
            funds = inv.count('core:copper_coin') if buy else town.wealth
            maximum = max_affordable_trade(sim, uid, iid, stock, funds, buy=buy)
            payer = 'You have' if buy else 'The market has'
            note = f'{items[iid].name} · {stock} available. {payer} {funds}c.'
            if stock <= 0:
                note = 'Out of stock.' if buy else 'No unequipped items available to sell.'
            elif maximum == 0:
                cost = trade_total(sim, uid, iid, buy, 1)
                note = f'Short by {cost - funds}c. {payer} {funds}c. One {items[iid].name} costs {cost}c.'
            elif maximum < stock:
                note = f'{payer} {funds}c. Enough for {maximum} of {stock} available.'
            for count in _quantities(maximum):
                total = trade_total(sim, uid, iid, buy, count)
                rows.append((str(count), f'{count} × {items[iid].name} — {_price(sim, town, total)}'))
        elif step == 'offer_qty':
            iid = data['offer']
            maximum = available_inventory_quantity(sim.state, inv, iid)
            if not maximum:
                note = 'No unequipped items available to offer.'
            for count in _quantities(maximum):
                value = sim.player_barter_value(uid, {iid: count}, True)
                rows.append((str(count), f'{count} × {items[iid].name} — {value}c offer value'))
        elif step == 'request_qty':
            iid = data['request']
            maximum = town.stocks.get(iid, 0)
            if not maximum:
                note = 'Out of stock.'
            for count in _quantities(maximum):
                balance = sim.player_barter_balance(uid, {data['offer']: data['offer_qty']}, {iid: count})
                status = 'acceptable' if balance >= 0 else f'short {-balance}c'
                rows.append((str(count), f'{count} × {items[iid].name} — {status}'))
        elif step == 'review':
            offered, requested = data['offer'], data['request']
            give, take = data['offer_qty'], data['request_qty']
            balance = sim.player_barter_balance(uid, {offered: give}, {requested: take})
            note = f'{give} {items[offered].name} → {take} {items[requested].name}'
            if not town.barter_enabled:
                note = 'This market is not accepting barter.'
            elif town.stocks.get(requested, 0) < take:
                note = 'The market has insufficient stock.'
            elif available_inventory_quantity(sim.state, inv, offered) < give:
                note = 'Not enough unequipped items in your pack.'
            elif balance < 0:
                note = f'Offer short by {-balance}c. {note}'
            else:
                note += ' · Offer accepted by value.'
                rows.append(('confirm', 'Confirm trade'))
            rows.append(('change', 'Change offer'))

        panel = 'market_goods' if browsing else ''
        if window:
            panel = 'market_goods' if browsing else 'market_order'
        # Preview only the first page opposite the active side. A click switches
        # sides and selects the stack, never skipping quantity or consent.
        other = 'sell' if step == 'buy' else 'buy'
        peer = ()
        if window and step in ('buy', 'sell'):
            peer = tuple(islice(_goods(ctx, town, inv, other), 8))
        choice = select_menu(term, route.title, rows or [('back', 'Back')], state=route, subtitle=note,
                             presentation=panel, presentation_data={'sim':sim,'town':town,'mode':mode,'step':step,
                                                                    'peer':peer,'quoted_at':sim.clock.minute} if window else None)
        if window and choice == 'UI_REFRESH':
            continue
        if window and choice == "UI_ACTION:market:freight":
            from .freight import choose
            command = choose(ctx,term,nav,town=town)
            if command:
                return command
            continue
        if peer and str(choice).startswith('UI_ACTION:peer:'):
            iid = choice.removeprefix('UI_ACTION:peer:')
            index = next((i for i,(key, _) in enumerate(peer) if key == iid), None)
            if index is not None:
                mode = other
                nav.pop()
                nav.push(RouteState(mode, mode.title(), selected=index))
            continue
        if window and choice in ('UI_ACTION:market:buy', 'UI_ACTION:market:sell', 'UI_ACTION:market:barter'):
            mode = choice.rsplit(':',1)[1]
            while nav.depth>depth:
                nav.pop()
            nav.push(RouteState('offer' if mode=='barter' else mode,mode.title()))
            continue
        if window and choice in ('UI_ACTION:stalk','stalk'):
            from worldseed.sim.commands import SetHuntingStanceCommand
            stance = 'normal' if sim.state.player_hunting_stance=='stalk' else 'stalk'
            sim.execute(SetHuntingStanceCommand(pid,stance))
            continue
        if window and step=='buy' and str(choice).startswith('UI_ACTION:steal:'):
            selected = choice.removeprefix('UI_ACTION:steal:')
            if selected in dict(rows):
                nav.push(RouteState('theft','Review theft',payload={'item':selected}))
            continue
        if window and step=='theft' and choice=='take' and risk.can_attempt:
            from worldseed.sim.commands import StealMarketCommand
            # Time keeps running. Require fresh consent if exposure has changed.
            if quote(sim,uid,iid) == risk:
                return StealMarketCommand(pid,uid,iid,1)
            continue
        if browsing and choice == 'UI_ACTION:sort':
            data['sort'] = next_sort(data.get('sort','Catalog'))
            route.selected = route.scroll = 0
            continue
        if browsing and choice == 'UI_ACTION:search':
            value = prompt_text(term, route.title, "Name, material, slot or use (blank clears)", default=data.get('query',''))
            if value is not None:
                data['query'] = value
                route.selected = route.scroll = 0
            continue
        if choice in (None, 'back'):
            nav.pop()
        elif not any(key == choice for key, _ in rows):
            # An action from a previously visible panel cannot authorize a trade.
            continue
        elif step == 'quantity':
            command = BuyCommand if mode == 'buy' else SellCommand
            if data[mode] == 'core:book' and int(choice) == 1:
                from worldseed.ui.book_reader import choose_copy
                from worldseed.systems.reading import copies, market_owners
                owner = market_owners(sim, town) if mode == "buy" else "player"
                copy_id = choose_copy(term, nav, sim.state, copies(sim.state, owner, stock), mode.title())
                if copy_id is None:
                    continue
                return command(pid, uid, data[mode], 1, copy_id)
            return command(pid, uid, data[mode], int(choice))
        elif step == 'review':
            if choice == 'confirm':
                return BarterCommand(pid, uid, offered, give, requested, take)
            while nav.depth > depth + 1:
                nav.pop()
        elif step in ('buy', 'sell'):
            nav.push(RouteState('quantity', 'QUANTITY', payload={mode: choice}))
        else:
            next_step = {'offer': 'offer_qty', 'offer_qty': 'request',
                         'request': 'request_qty', 'request_qty': 'review'}[step]
            title = next_step.replace('_qty', ' quantity').upper()
            value = int(choice) if step.endswith('_qty') else choice
            payload = {k:v for k,v in data.items() if k not in {"query","sort"}}
            nav.push(RouteState(next_step, 'BARTER · ' + title, payload={**payload, step: value}))
    return None
