"""A spoken report can teach directions. Looking at a caravan never does."""
from types import SimpleNamespace

from .caravan_trade import visible_caravans
from .place_knowledge import report, record_reports


def _directions(sim, c, view, road):
    state = sim.state
    endpoints = (c.market_uid,c.home_uid) if c.returning else (c.home_uid,c.market_uid)
    towns = [state.settlements.get(uid) for uid in dict.fromkeys((*endpoints,c.origin,c.destination))]
    if not all(towns) or not road or (road.origin,road.destination)!=(c.origin,c.destination):
        return 'Our orders changed. I can’t give you reliable directions today.'
    x,y = view.leader_spot or (view.x,view.y)
    speaker = SimpleNamespace(x=x,y=y,name=view.leader,occupation='merchant')
    reports = {t.uid:report(speaker,t,sim.clock.minute,'directions',
                            road if t.uid in (c.origin,c.destination) else None) for t in towns}
    record_reports(state,reports)
    state.discovered_routes = sorted(set(state.discovered_routes)|{road.uid})
    start, end = (state.settlements[uid] for uid in endpoints)
    via = '' if end.uid==c.destination else ' Next stop is '+state.settlements[c.destination].name+'.'
    where = reports[end.uid]['bearing']
    bearing = 'close by' if where=='nearby' else 'to the '+where
    return (f'We set out from {start.name} for {end.name}, {bearing}.{via} '
            'I’ve marked the area in your atlas. You’ll have to scout the road yourself.')


def _patron(state, c):
    # Testimony grants a name, never a personal introduction, private purse or live location.
    if c.sponsor_uid:
        sponsor = state.npcs.get(c.sponsor_uid)
        if not sponsor:
            return 'Our sponsor signed the charter before we set out. I no longer have their name.'
        state.discovered_npcs = sorted(set(state.discovered_npcs)|{sponsor.uid})
        return (f'{sponsor.name} hired us and advanced {c.advance} copper. '
                'We owe our patron the balance of that advance and a share of the profit.')
    town = state.settlements.get(c.home_uid)
    source = (town.name+'’s treasury' if town and town.uid in state.discovered_settlements
              else 'The treasury back home')
    return f'{source} sent us out with {c.advance} copper. We bring the proceeds and supplies back to the village.'


def ask_leader(sim, uid, topic):
    view = next((v for v in visible_caravans(sim) if v.uid==uid and v.near),None)
    if view is None:
        return 'The caravan is out of reach. Step beside the wagons to speak.'
    c = sim.state.caravans[view.uid]
    if not view.blocked and topic in ("hail","directions","patron","cargo","news"):
        from .caravan_routes import halt
        halt(c,sim.clock.minute)
    if topic=="hail":
        return f"{view.leader} calls a halt." if not view.stopped else f"{view.leader} greets you."
    road = sim.state.trade_routes.get(c.route_id)
    if topic=='directions':
        return _directions(sim,c,view,road)
    if topic=='patron':
        return _patron(sim.state,c)
    if topic=='cargo':
        goods = sorted(view.goods,key=lambda item:(-item[1],item[0]))
        if not goods:
            return f'The wagons are empty. I have {c.wealth} copper if you’re selling.'
        stacks = [f'{n} × {sim.registry.items[key].name}' for key,n in goods[:3] if key in sim.registry.items]
        if not stacks:
            return 'The manifest is unreadable. I can’t offer a price for those goods.'
        more = ' and other supplies' if len(goods)>len(stacks) else ''
        space = view.capacity-sum(n for _,n in goods)
        room = 'The wagons are full.' if not space else (
            'I can take one more unit.' if space==1 else f'I have room for {space} more units.')
        return f'We carry {", ".join(stacks)}{more}. {room} I have {view.wealth} copper to spend.'
    if topic=='news' and road:
        if view.blocked:
            return 'This road is closed. We’ll keep the wagons here with the cargo until the crossing is safe.'
        risk = ('The road is contested.' if road.contested else
                'It’s a dangerous stretch.' if road.danger>=45 else 'The road is open for trade.')
        toll = f' The toll is {road.toll_copper} copper.' if road.toll_copper else ' No toll on this stretch.'
        town = sim.state.settlements.get(c.destination)
        if town and town.uid in sim.state.discovered_settlements and town.resource_specializations:
            trades = ' and '.join(job.replace('_',' ') for job in town.resource_specializations[:2])
            return f'{risk}{toll} In {town.name}, people make a living from {trades}.'
        if road.patrol_strength>0:
            return f'{risk}{toll} We’ve seen patrols along the way.'
        return f'{risk}{toll} Ask me for directions if you’d like to know the towns along our route.'
    return 'I’m afraid I can’t help you with that.'
