"""Validate contracted round trips without requiring retired route geometry."""


def caravan_issues(uid, row, settlements, routes):
    goods = row.get('goods', {})
    if (not isinstance(goods,dict) or
            any(not isinstance(key,str) or not key or type(n) is not int for key,n in goods.items())):
        yield f'invalid caravan cargo: {uid}'
        return
    if any(n < 0 for n in goods.values()):
        yield f'negative caravan cargo: {uid}'
    for key in ('wealth','cargo_value','guards','toll_paid','wagons','porters','capacity','advance',
                'hire_cost','leg_index','held_minutes','checked_minute','halt_until'):
        value = row.get(key,0)
        if type(value) is not int or value<0:
            yield f'invalid caravan {key}: {uid}'
            return
    if type(row.get('returning',False)) is not bool:
        yield f'invalid caravan return flag: {uid}'
    leader = row.get('leader','')
    if not leader and not row.get('legs') and not row.get('wagons'):
        return  # One-way legacy shipment.
    if not isinstance(leader,str) or not leader.strip() or len(leader)>80 or not isinstance(row.get('sponsor_uid',''),str):
        yield f'invalid caravan leader: {uid}'
    if row.get('status') not in ('traveling','arrived','lost'):
        yield f'invalid caravan status: {uid}'
    home,market = row.get('home_uid'),row.get('market_uid')
    if (not isinstance(home,str) or not isinstance(market,str) or home==market
            or home not in settlements or market not in settlements):
        yield f'invalid caravan contract endpoints: {uid}'
    if not (1 <= row.get('wagons',0) <= 2 and row.get('porters',0)==row.get('wagons') and row.get('guards',0)<=4):
        yield f'invalid caravan crew: {uid}'
    if not 1<=row.get('capacity',0)<=36*row.get('wagons',0) or sum(goods.values())>row.get('capacity',0):
        yield f'invalid caravan capacity: {uid}'
    if row.get('status')=='arrived' and (goods or row.get('wealth',0)):
        yield f'unsettled caravan balance: {uid}'
    legs,idx = row.get('legs'),row.get('leg_index',0)
    if (not isinstance(legs,list) or len(legs) not in (2,4,6,8) or
            any(not isinstance(k,str) or not k for k in legs) or idx>=len(legs)
            or legs[idx]!=row.get('route_id') or row.get('returning',False)!=(idx>=len(legs)//2)):
        yield f'invalid caravan itinerary: {uid}'
        return
    depart,arrive = row.get('depart_minute'),row.get('arrive_minute')
    if (type(depart) is not int or type(arrive) is not int or depart<0 or
            arrive<=depart+row.get('held_minutes',0) or row.get('checked_minute',0)<depart
            or row.get('halt_until',0)>arrive):
        yield f'invalid caravan timing: {uid}'
    if row.get('status')!='traveling':
        return
    current = routes.get(legs[idx])
    if (not current or current.get('origin')!=row.get('origin')
            or current.get('destination')!=row.get('destination') or not current.get('physical_route_id')):
        yield f'invalid caravan road: {uid}'
    # A future edge can disappear while traveling. Never invent a replacement.
    # Its disappearance will be settled on arrival at the transfer point.
    if all(key in routes for key in legs):
        stop = home
        for i,key in enumerate(legs):
            road = routes[key]
            if road.get('origin')!=stop or (i==len(legs)//2 and stop!=market):
                yield f'disconnected caravan itinerary: {uid}'
                return
            stop = road.get('destination')
        if stop!=home:
            yield f'invalid caravan return endpoint: {uid}'
