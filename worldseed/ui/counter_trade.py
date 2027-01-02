"""Shared stall browser and bounded order editor. Inventories stay with their owners."""
from itertools import islice
from worldseed.entities.components import Inventory
from worldseed.sim.commands import ConverseCommand
from worldseed.systems import conversation, language, personal_trade
from worldseed.systems.meal_quality import suffix
from .session import RouteState
from .stock_browser import next_sort, visible_stacks
from .trade_quotes import affordable_units
from .widgets import prompt_text, select_menu


def graphical(term):
    return hasattr(term, '_floating_feature_shell') and callable(getattr(term, 'present_feature_menu', None))


def _rows(registry, offers, query='', order='Catalog'):
    stacks = {}
    for iid, (name, count, price, *_) in offers.items():
        item = registry.items[iid]
        stacks[iid] = dict(name=name, count=count, price=price,
                           mass_kg=item.mass_g*count/1000, volume_l=item.volume_ml*count/1000)
    for iid, lot in visible_stacks(registry, stacks, query=query, order=order):
        yield iid, f'{lot["name"]} — ×{lot["count"]} — {lot["price"]}c'


def browse_counter(ctx, term, route, mode, title, note, offers, peer):
    """Each side maps item id to (name, available stock, first-unit copper)."""
    sim = ctx.sim
    data = route.payload
    query, order = data.get('query',''), data.get('sort','Catalog')
    rows = list(_rows(sim.registry, offers, query, order))
    basket = data.get('basket') if mode=='buy' else None
    preview = tuple(islice(_rows(sim.registry, peer), 8))
    if basket is not None:
        preview = tuple((key, f'{sim.registry.items[key].name} — ×{qty} · {price}c')
                        for key,(qty,price) in basket.items())
        if not graphical(term):
            if basket:
                rows.append(('checkout','Buy order'))
            rows.extend(('remove:'+key,'Remove '+text) for key,text in preview)
    if query or order != 'Catalog':
        note = f'{order} · {query or "All"} · {note}'
    if not rows:
        note = ('No matches.' if query else 'No goods available.') + ' ' + note
    other = 'sell' if mode == 'buy' else 'buy'
    if not graphical(term):
        rows.append((other,other.title()+' instead'))
    frame = dict(sim=sim, counter=title, mode=mode, step=mode, topic=mode, peer=preview, basket=basket,
                 quoted_at=sim.clock.minute, pos=sim.player_pos)
    choice = select_menu(term, title+' · '+mode.title(), rows or [('back','Back')], state=route,
                         subtitle=note, presentation='market_goods', presentation_data=frame)
    if choice in (None,'back'):
        return None
    if choice in ('UI_ACTION:market:buy','UI_ACTION:market:sell'):
        return choice.rsplit(':',1)[1]
    if basket is not None:
        if choice in ('UI_ACTION:checkout','checkout') and basket:
            return 'checkout'
        if choice.startswith(('UI_ACTION:peer:', 'remove:')):
            key = choice.removeprefix('UI_ACTION:peer:').removeprefix('remove:')
            basket.pop(key,None)
            return 'UI_REFRESH'
    if choice.startswith('UI_ACTION:peer:'):
        iid = choice.removeprefix('UI_ACTION:peer:')
        if iid in dict(preview):
            data['peer_index'] = list(dict(preview)).index(iid)
            return other
    if choice == 'UI_ACTION:sort':
        data['sort'] = next_sort(order)
        route.selected = route.scroll = 0
    elif choice == 'UI_ACTION:search':
        value = prompt_text(term, title, 'Name, material, slot or use (blank clears)', default=query)
        if value is not None:
            data['query'] = value
            route.selected = route.scroll = 0
    elif choice in dict(rows):
        return choice
    return 'UI_REFRESH'


def _edit(route, action, limit):
    data = route.payload
    qty = data.get('quantity',1)
    typed = data.pop('digits','')
    steps = {'-10':-10,'-1':-1,'+1':1,'+10':10}
    if action in ('min','max'):
        qty = 1 if action == 'min' else limit
    elif action in steps:
        qty = max(1, min(limit, qty+steps[action]))
    elif action == 'erase':
        data['digits'] = (typed or str(qty))[:-1]
        qty = int(data['digits'] or '0')
    elif len(action)==1 and action in '0123456789':
        typed = (typed+action).lstrip('0') or '0'
        data['digits'] = typed[:max(12,len(str(limit))+1)]
        qty = int(data['digits'])
    data['quantity'] = qty


def choose_quantity(ctx, term, route, mode, title, note, iid, limit, total):
    """Return an explicitly confirmed integer, None for back, or UI_REFRESH.

    The owning loop requotes on every edit. Never silently clamp typed amounts
    to the current balance when stock, prices or the buyer's purse change.
    """
    sim = ctx.sim
    data = route.payload
    qty = data.get('quantity',1)
    valid = 1 <= qty <= limit
    native = graphical(term)
    name = (getattr(ctx,'registry',None) or sim.registry).items[iid].name
    def summary(n):
        value = total(n)
        value = str(value)+('c' if isinstance(value,int) else '')
        if native:
            return f'{value}   ·   {mode.title()} {n} × {name}'
        return f'{mode.title()} {n} × {name} — {value}'
    if not limit:
        rows = [('back','Back')]
    elif native:
        rows = [('back','Back'), ('confirm',summary(qty) if valid else 'Enter a valid quantity')]
        route.selected = 1
    else:
        amounts = sorted({n for n in (1,5,10,qty,limit) if 1<=n<=limit})
        rows = [(str(n),summary(n)) for n in amounts]
        if limit>1:
            rows.insert(max(1,len(rows)-1),('custom','Enter exact quantity'))
    frame = dict(sim=sim, counter=title, mode=mode, step='quantity', topic='confirm',
                 item_id=iid, limit=limit, quantity=qty, amount_editor=bool(limit),
                 quoted_at=sim.clock.minute, pos=sim.player_pos) if native else None
    choice = select_menu(term, route.title, rows, state=route, subtitle=note,
                         presentation='market_order' if native else '', presentation_data=frame)
    if choice in (None,'back'):
        return None
    if choice == 'confirm' and native and valid:
        if frame['quoted_at'] != sim.clock.minute or frame['pos'] != sim.player_pos:
            return 'UI_REFRESH'
        return qty
    if choice.startswith('UI_ACTION:amount:') and limit:
        _edit(route,choice.removeprefix('UI_ACTION:amount:'),limit)
    if not native and choice in dict(rows):
        if choice == 'custom':
            value = prompt_text(term,title,f'Quantity · 1–{limit}',max_len=12)
            if value and value.isascii() and value.isdigit() and 1<=int(value)<=limit:
                data['quantity'] = int(value)
                route.selected = len(rows)-1 if int(value)==limit else sum(n<int(value) for n in (1,5,10))
        else:
            return int(choice)
    return 'UI_REFRESH'


def _personal_rows(sim, npc, lots, buying):
    rows = {}
    for lot in lots:
        owner = ('container:'+lot.container if lot.container else npc.uid) if buying else 'player'
        name = sim.registry.items[lot.item].name + suffix(sim.state,owner,lot.item)
        rows[lot.item] = name,lot.quantity,lot.price
    return rows


def trade_with_person(ctx, term, nav, npc, mode):
    """Both a stall click and a conversation use this merchant's actual offers."""
    sim = ctx.sim
    if reason := language.barrier(sim.state,npc,mode):
        return reason
    if npc.uid not in sim.state.introduced_npcs or npc.uid not in sim.state.discovered_npcs:
        return "Tell me your name first."
    if not personal_trade.willing(sim,npc):
        return "I’m not willing to trade with you."
    inv = ctx.entities.get(ctx.player_id,Inventory)
    from worldseed.systems import market_counter
    basket = {} if market_counter.counter(sim,npc) else None
    depth, receipt = nav.depth, ''
    nav.push(RouteState(mode,mode.title()))
    while nav.depth > depth:
        if conversation.speaker(sim,npc.uid) is not npc:
            while nav.depth > depth:
                nav.pop()
            return "You can no longer speak with them."
        route = nav.current
        buying = mode == 'buy'
        purse = inv.count(personal_trade.COIN)
        lots = personal_trade.offers(sim,npc,mode)
        if route.route_id == 'quantity':
            lot = route.payload['lot']
            if lot not in lots:
                receipt = 'The offer changed. Check the stock and price.'
                nav.pop()
                continue
            prices = {}
            def total(n):
                if n not in prices:
                    prices[n] = personal_trade.total(sim,npc,lot,buying,n)
                return prices[n]
            funds = purse if buying else npc.wealth
            if buying and basket:
                funds = max(0,funds-sum(price for iid,(_,price) in basket.items() if iid!=lot.item))
            limit = affordable_units(lot.quantity, funds, total)
            note = f'{lot.quantity} available · Buyer has {funds}c' if limit else f'Buyer needs {lot.price-funds}c more.'
            count = choose_quantity(ctx,term,route,mode,npc.name,note,lot.item,limit,total)
            if count == 'UI_REFRESH':
                continue
            nav.pop()
            if count is not None:
                if buying and basket is not None:
                    if lot.item not in basket and len(basket)>=8:
                        receipt='One delivery holds eight lines. Click a purchase to remove it.'
                    else:
                        basket[lot.item]=(count,total(count))
                        receipt='Click a purchase to remove it. Buy order sends the merchant.'
                    continue
                command = ConverseCommand(ctx.player_id,npc.uid,mode,lot.item,prices[count],count,lot.container)
                receipt = sim.execute(command).chat_reply
            continue
        other = personal_trade.offers(sim,npc,'sell' if buying else 'buy')
        if buying and basket is not None:
            route.payload['basket']=basket
            if not receipt:
                receipt=f'Stockroom · You have {purse}c · Select items to build your order.'
        note = receipt or f'You have {purse}c · {npc.name} has {npc.wealth}c · First unit shown'
        choice = browse_counter(ctx,term,route,mode,npc.name,note,
                                _personal_rows(sim,npc,lots,buying),_personal_rows(sim,npc,other,not buying))
        if choice is None:
            nav.pop()
        elif choice=='checkout' and basket and buying:
            def frame(action):
                if callable(getattr(term,'present_game',None)):
                    from worldseed.app import _present_game_frame
                    _present_game_frame(term,ctx,None,npc.name+' · '+action+' your order')
                    if getattr(term,'clock',None):
                        term.clock.tick(30)
                    if getattr(term,'pg',None):
                        term.pg.event.pump()
            old_purse = inv.count(personal_trade.COIN)
            ok, receipt = market_counter.deliver(sim,npc,basket,frame)
            if ok and (delta:=inv.count(personal_trade.COIN)-old_purse) and hasattr(term,'present_gathered'):
                from worldseed.core.events import GatheredEvent
                term.present_gathered(ConverseCommand(ctx.player_id,npc.uid,"buy"),
                    (GatheredEvent(ctx.player_id,sim.player_pos,personal_trade.COIN,delta),))
            if ok:
                labels = [f'{qty} × {sim.registry.items[key].name}   {price}c'
                          for key,(qty,price) in basket.items()]
                basket.clear()
                from .widgets import view_text
                view_text(term,'\n'.join([receipt,'',*labels]),title=npc.name+' · Your delivery')
        elif choice in ('buy','sell'):
            mode = choice
            nav.replace(RouteState(mode,mode.title(),selected=route.payload.get('peer_index',0)))
        elif choice != 'UI_REFRESH':
            lot = next(lot for lot in lots if lot.item == choice)
            nav.push(RouteState('quantity','Choose quantity',payload={'lot':lot}))
    return receipt
