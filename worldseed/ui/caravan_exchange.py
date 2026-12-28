"""A read-only conversation. Only the final command can transfer cargo."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from worldseed.sim.commands import CaravanTradeCommand
from worldseed.systems.artifacts import available_inventory_quantity
from worldseed.systems.caravan_trade import trade_quotes, visible_caravans
from .session import RouteState
from .widgets import select_menu

COIN = 'core:copper_coin'


def itinerary(view):
    if view.origin == view.destination == 'Unknown settlement':
        return 'Unfamiliar route'
    return f'{view.origin} → {view.destination}'


def _offers(sim, view, inv, buy):
    stock = dict(view.goods) if buy else inv.items
    purse = inv.count(COIN) if buy else view.wealth
    room = view.capacity - sum(count for _, count in view.goods)
    prices = trade_quotes(sim, view.uid, stock, buy)
    offers = {}
    for iid, price in prices.items():
        count = stock[iid]
        if not buy:
            count = available_inventory_quantity(sim.state, inv, iid)
            if sim.state.player_readied_weapon == iid:
                count = min(count, inv.count(iid) - 1)
        if count <= 0:
            continue
        limit = min(count, purse // price)
        if not buy:
            limit = min(room, limit)
        offers[iid] = (sim.registry.items[iid].name, count, price, limit)
    return offers


def exchange(ctx, term, uid, nav):
    """Retain parent and page, even when a caravan moves during live play."""
    sim = ctx.sim
    inv = sim.entities.get(ctx.player_id, Inventory)
    depth = nav.depth
    nav.push(RouteState('caravan', 'Roadside trade'))
    while nav.depth > depth:
        view = next((v for v in visible_caravans(sim) if v.uid == uid and v.near), None)
        if not view:
            answer = 'The caravan is out of reach. Move beside the wagons to trade.'
            break
        route = nav.current
        step, order = route.route_id, route.payload
        buy = order.get('buy', True)
        iid = order.get('item')
        verb = 'Buy' if buy else 'Sell'
        icons = {}
        if step == 'caravan':
            title = view.leader + ' · Caravan leader'
            status = 'Road closed' if view.blocked else 'Return trip' if view.returning else 'Outward trip'
            note = f'{status} · {itinerary(view)} · {view.guards} guards'
            rows = [('buy', 'Buy from the wagons — Check the cargo and prices'),
                    ('sell', 'Sell from your pack — See what the caravan needs')]
        else:
            title = route.title
            offers = _offers(sim, view, inv, buy)
            if step == 'goods':
                note = f'{verb} · You have {inv.count(COIN)} copper · Leader has {view.wealth} copper'
                rows = []
                for key, (name, stock, price, limit) in sorted(offers.items(), key=lambda pair: pair[1][0]):
                    cap = f'up to {limit}' if limit else ('Short of coin' if buy else 'Leader short of coin')
                    rows.append((key, f'{name} × {stock} — {price} copper each · {cap}'))
                    icons[key] = key
                if not rows:
                    reason = 'No goods for sale' if buy else 'No matching goods to sell'
                    if not buy and sum(n for _, n in view.goods) >= view.capacity:
                        reason = 'The wagons are full'
                    rows = [('back', f'{reason} — Back to the leader')]
            elif iid not in offers or offers[iid][2] != order['unit'] or offers[iid][3] < order.get('quantity', 0):
                note = 'The offer changed. Check the current stock and price.'
                rows = [('back', 'Go back')]
            else:
                name, stock, price, limit = offers[iid]
                note = f'{name} · {stock} available · {price} copper each'
                if not limit:
                    note = 'You need more copper.' if buy else 'The leader needs more copper.'
                    rows = [('back', 'Return to the goods')]
                elif step == 'quantity':
                    sizes = sorted({n for n in (1, 2, 5, 10, 25, 50, 100, limit) if n <= limit})
                    rows = [(str(n), f'{verb} {n} × {name} — {n * price} copper') for n in sizes]
                else:
                    n = order['quantity']
                    action = 'Pay' if buy else 'Receive'
                    rows = [('confirm', f'{verb} {n} × {name} — {action} {n * price} copper'),
                            ('back', 'Change quantity')]
                icons = {key: iid for key, _ in rows if key != 'back'}

        data = dict(view=view, sim=sim, step=step, icons=icons, coin=inv.count(COIN),
                    quoted_at=sim.clock.minute, pos=sim.player_pos)
        choice = select_menu(term, title, rows, subtitle=note, state=route,
                             presentation='caravan_exchange', presentation_data=data)
        if choice == 'UI_REFRESH':
            continue
        if not choice or choice == 'back' or choice not in dict(rows):
            nav.pop()
        elif step == 'caravan':
            nav.push(RouteState('goods', 'Wagon cargo' if choice == 'buy' else 'Your pack',
                                payload={'buy': choice == 'buy'}))
        elif step == 'goods':
            nav.push(RouteState('quantity', 'Choose quantity',
                                payload=dict(order, item=choice, unit=offers[choice][2])))
        elif step == 'quantity':
            nav.push(RouteState('review', 'Confirm exchange', payload=dict(order, quantity=int(choice))))
        elif choice == 'confirm':
            answer = CaravanTradeCommand(ctx.player_id, uid, iid, order['quantity'], buy, order['unit'])
            break
    else:
        return None
    while nav.depth > depth:
        nav.pop()
    return answer
