"""Leader questions and reviewed exchanges, with one retained route per step."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from worldseed.sim.commands import AskCaravanCommand, CaravanTradeCommand
from worldseed.systems.artifacts import available_inventory_quantity
from worldseed.systems.caravan_trade import trade_quotes, visible_caravans
from .session import RouteState
from .widgets import select_menu
from .counter_trade import browse_counter, choose_quantity, graphical

COIN = 'core:copper_coin'


def itinerary(view):
    if view.origin == view.destination == 'Unknown settlement':
        return 'Unfamiliar route'
    if view.origin == 'Unknown settlement':
        return 'Bound for '+view.destination
    if view.destination == 'Unknown settlement':
        return 'From '+view.origin
    return f'{view.origin} to {view.destination}'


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


QUESTIONS = {
    'directions': 'Where are you headed?',
    'cargo': 'What are you carrying?',
    'patron': 'Who hired you?',
    'news': 'Any word from the road?',
}


def greeting(view):
    if view.blocked:
        return 'The road’s closed. Come sit by the wagons while we wait. What do you need?'
    if view.stopped:
        return 'Welcome, traveler. We’ve stopped to do business. What can I show you?'
    if view.returning:
        return 'We’re on our way home. Have a look at what we brought back from market.'
    return 'Good day, traveler. We’re bound for market. Are you here to trade or to hear news?'


def exchange(ctx, term, uid, nav, *, receipt=''):
    """Retain parent and page, even when a caravan moves during live play."""
    sim = ctx.sim
    inv = sim.entities.get(ctx.player_id, Inventory)
    depth = nav.depth
    nav.push(RouteState('caravan', 'Caravan leader'))
    while nav.depth > depth:
        view = next((v for v in visible_caravans(sim) if v.uid == uid and v.near), None)
        if not view:
            answer = 'The caravan is out of reach. Move beside the wagons to speak.'
            break
        route = nav.current
        step, order = route.route_id, route.payload
        buy = order.get('buy', True)
        iid = order.get('item')
        verb = 'Buy' if buy else 'Sell'
        icons = {}
        offers = {}
        if step == 'caravan':
            title = view.leader + ' · Caravan leader'
            note = receipt or greeting(view)
            rows = [('buy', 'Show me your goods.'), ('sell', 'I have goods to sell.'),
                    *QUESTIONS.items(), ('highway','Demand, steal or attack…'),
                    ('order','Can you find goods on your next run?'), ('leave', 'Safe travels.')]
        elif step in ('highway','cargo_raid','crew'):
            from worldseed.systems.highway import crew
            title = route.title
            note = 'Caught thieves face the crew. Drawing steel breaks the charter.'
            if step=='highway':
                rows=[('demand',f'Demand the purse · {view.wealth} copper'),('cargo_raid','Steal cargo'),
                      ('crew','Attack a member'),('back','Lower your hand')]
            elif step=='crew':
                note='Choose who to confront. Their guards can join the fight.'
                rows=[('attack:'+key,'Attack · '+name) for key,name,_,_ in crew(view)]
            else:
                note='Take one item. Sneaking improves your chances.'
                rows=[('steal:'+item,sim.registry.items[item].name+f' × {n}') for item,n in view.goods if n>0]
                if not rows:rows=[('back','The wagons are empty')]
        elif step == 'answer':
            title = route.title
            note = order['reply']
            rows = [('back', 'Ask another question')]
            if callable(getattr(term,'present_feature_menu',None)):
                rows += [('buy','Show me your goods.'), ('sell','I have goods to sell.')]
        else:
            title = route.title
            offers = _offers(sim, view, inv, buy)
            if step == 'goods':
                note = f'{verb} · You have {inv.count(COIN)} copper · Leader has {view.wealth} copper'
                if graphical(term):
                    peer = _offers(sim,view,inv,not buy)
                    choice = browse_counter(ctx,term,route,verb.lower(),view.leader,note,offers,peer)
                    if choice is None:
                        nav.pop()
                    elif choice in ('buy','sell'):
                        mode = choice == 'buy'
                        nav.replace(RouteState('goods','Wagon cargo' if mode else 'Your pack',
                                               selected=order.get('peer_index',0),payload={'buy':mode}))
                    elif choice in offers:
                        nav.push(RouteState('quantity','Choose quantity',
                                            payload=dict(buy=buy,item=choice,unit=offers[choice][2])))
                    continue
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
            elif iid not in offers or offers[iid][2] != order['unit'] or step == 'review' and offers[iid][3] < order['quantity']:
                note = 'The offer changed. Check the current stock and price.'
                rows = [('back', 'Go back')]
            else:
                name, stock, price, limit = offers[iid]
                note = f'{name} · {stock} available · {price} copper each'
                if step == 'quantity' and (graphical(term) or limit > 9):
                    if limit <= 0:
                        note = ('The wagons are full.' if not buy and sum(n for _,n in view.goods)>=view.capacity
                                else 'Buyer short of copper.')
                    count = choose_quantity(ctx,term,route,verb.lower(),view.leader,note,iid,max(0,limit),
                                            lambda n:n*price)
                    if count is None:
                        nav.pop()
                    elif type(count) is int and graphical(term):
                        answer = CaravanTradeCommand(ctx.player_id, uid, iid, count, buy, order['unit'])
                        break
                    elif type(count) is int:
                        nav.push(RouteState('review','Confirm exchange',payload=dict(order,quantity=count)))
                    continue
                if not limit:
                    note = 'You need more copper.' if buy else 'The leader needs more copper.'
                    rows = [('back', 'Return to the goods')]
                elif step == 'quantity':
                    rows = [(str(n), f'{verb} {n} × {name} — {n * price} copper')
                            for n in range(1,limit+1)]
                else:
                    n = order['quantity']
                    action = 'Pay' if buy else 'Receive'
                    rows = [('confirm', f'{verb} {n} × {name} — {action} {n * price} copper'),
                            ('back', 'Change quantity')]
                icons = {key: iid for key, _ in rows if key != 'back'}

        data = dict(view=view, sim=sim, step=step, icons=icons, coin=inv.count(COIN),
                    order=order,offers=offers,buy=buy,receipt=receipt,pack=inv,
                    quoted_at=sim.clock.minute, pos=sim.player_pos)
        choice = select_menu(term, title, rows, subtitle=note, state=route,
                             presentation='caravan_exchange', presentation_data=data)
        if choice == 'UI_REFRESH':
            continue
        if step=='goods' and choice in ('UI_ACTION:buy','UI_ACTION:sell'):
            mode = choice=='UI_ACTION:buy'
            if mode!=buy:
                nav.replace(RouteState('goods','Wagon cargo' if mode else 'Your pack',payload={'buy':mode}))
            continue
        if not choice or choice in ('back','leave') or choice not in dict(rows):
            nav.pop()
        elif choice == "order":
            from .freight import choose
            answer = choose(ctx,term,nav,train_uid=uid)
            if answer:
                break
        elif choice in ('highway','crew','cargo_raid'):
            nav.push(RouteState(choice,dict(rows)[choice]))
        elif step in ('highway','crew','cargo_raid'):
            from worldseed.sim.commands import FrontierCommand
            answer=FrontierCommand(ctx.player_id,'road:'+uid,choice)
            break
        elif step == 'caravan' and choice in QUESTIONS:
            sim.execute(AskCaravanCommand(ctx.player_id,uid,choice))
            reply = sim.log[-1].message if sim.log else 'The leader has nothing to add.'
            nav.push(RouteState('answer',QUESTIONS[choice],payload={'reply':reply,'topic':choice}))
        elif step in ('caravan','answer'):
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
