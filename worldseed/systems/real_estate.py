"""Occupancy, title and operating stock are distinct rights over the same address."""
from collections import defaultdict

from worldseed.core.clock import MINUTES_PER_DAY
from .family_estates import EstateLedger
from .family_rules import LEASE
from .household_economy import record_work_trade


COMMERCIAL = {"smithy", "bakery", "workshop", "mill", "fishery", "barn", "logging_camp", "mine_site"}
ELIGIBLE = COMMERCIAL | {"residence"}
ACTIONS = {"buy_building", "sell_building", "lease_home", "collect_rent"}


def storage_holder(prop):
    """A landlord does not acquire the tenant's provisions or production inputs."""
    if prop.owner_uid == "player" and getattr(prop, "kind", "") in {"workshop", "farm"}:
        return prop.settlement_id
    if prop.owner_uid == "player" and getattr(prop, "kind", "") == "home":
        return min(prop.occupants, default="player")
    return prop.owner_uid


def _price(prop):
    return max(1, prop.value * prop.condition // 100)


def _sites(state, town, plan):
    for site in sorted(getattr(plan, "structures", ()), key=lambda s: s.uid):
        if site.function not in ELIGIBLE:
            continue
        if site.function in {"logging_camp", "mine_site"} and not site.enclosed:
            continue
        prop = state.properties.get(site.uid)
        if (prop and prop.settlement_id == town.uid
                and town.property_owners.get(site.uid, prop.owner_uid) == prop.owner_uid):
            yield site, prop


def _label(site):
    entrance = site.entrance or next(iter(site.footprint), None)
    return site.function + (f" near {entrance[0]}, {entrance[1]}" if entrance else "")


def summary(sim, town, plan):
    lines = []
    for site, prop in _sites(sim.state, town, plan):
        if prop.owner_uid == "player":
            lines.append(f"Your {_label(site)} · {prop.condition}% sound · {prop.rent_balance}c rent to collect")
        elif prop.leased_until > sim.clock.minute:
            remaining = prop.leased_until - sim.clock.minute
            lines.append(f"Rented {_label(site)} · {remaining//1440} days {remaining//60%24} hours left")
    return lines


def offers(sim, town, plan, npc):
    from .land_titles import Deed
    municipal = npc.occupation in {"merchant", "steward"}
    state = sim.state
    full = {c.property_id for c in state.containers.values() if c.owner == "player" and c.items}
    for site, prop in _sites(state, town, plan):
        owner = prop.owner_uid
        if owner != npc.uid and not (municipal and owner in ("player", town.uid)):
            continue
        name = _label(site)
        if owner == "player" and prop.rent_balance:
            yield Deed("collect_rent", site.uid, owner, prop.rent_balance,
                       f"Collect {prop.rent_balance}c rent from {name}")
            continue
        if (site.destroyed or site.condition <= 20 or site.condition != prop.condition
                or prop.leased_until > sim.clock.minute or not site.entrance):
            continue
        price = _price(prop)
        if owner == "player":
            price = max(1, price * 3 // 4)
            if site.uid not in full and town.wealth >= price:
                yield Deed("sell_building", site.uid, owner, price, f"Sell {name} · {price}c")
            continue
        if owner == npc.uid and npc.age < 18:
            continue
        if site.function == "residence":
            if not prop.occupants:
                yield Deed("lease_home", site.uid, owner, prop.rent,
                           f"Rent {name} for 30 days · {prop.rent}c · door access only")
            use = (f"{len(prop.occupants)} residents stay" if prop.occupants else "vacant, fixtures included")
        else:
            use = "workers and stock stay"
        terms = f"{site.function}|{len(prop.occupants)}|{prop.rent}|{prop.condition}"
        yield Deed("buy_building", site.uid, owner, price,
                   f"Buy {name} · {price}c · {use} · rent up to {prop.rent}c per tenant", terms)


def exchange(sim, town, npc, pack, deed):
    """The caller rechecks the full quote, including the current title and price."""
    from .personal_trade import COIN
    prop = sim.state.properties[deed.parcel]
    now = sim.clock.minute
    if deed.action == "collect_rent":
        pack.add(COIN, prop.rent_balance)
        prop.rent_balance = 0
        return f"{deed.label}. The account is settled."
    if deed.action == "sell_building":
        town.wealth -= deed.price
        pack.add(COIN, deed.price)
        EstateLedger(sim.state, None).retitle(town, prop, town.uid)
        return f"{deed.label}. The town holds the deed again."
    if not pack.remove(COIN, deed.price):
        return "You don’t have enough copper."
    lease = deed.action == "lease_home"
    if deed.owner == npc.uid:
        npc.wealth += deed.price
        record_work_trade(sim.state, npc, now, "rent_received" if lease else "building_sale", deed.price, {})
    else:
        town.wealth += deed.price
    if lease:
        prop.leased_until = now + 30 * MINUTES_PER_DAY
        return f"{deed.label}. The owner keeps the keys to the cupboards."
    EstateLedger(sim.state, None).retitle(town, prop, "player")
    from .moodlets import remember
    remember(sim.state,"home",now)
    return f"{deed.label}. The title is yours. Collect paid rents here before selling."


def pay_rent(state, town, prop, tenant, minute, due):
    """Returns the part of a settled payment retained by the municipal treasury."""
    if not due:
        return 0
    tenant.wealth -= due
    owner = state.npcs.get(prop.owner_uid)
    if prop.owner_uid == "player":
        prop.rent_balance += due
    elif owner and owner.alive:
        owner.wealth += due
        if owner.family_uid == tenant.family_uid:
            return 0
        record_work_trade(state, owner, minute, "rent_received", due, {})
    else:
        town.wealth += due
        record_work_trade(state, tenant, minute, "rent_paid", due, {})
        return due
    record_work_trade(state, tenant, minute, "rent_paid", due, {})
    return 0


def accounts(state, town, plan, residents, minute, ledger, decide):
    """One seasonal resident purchase per town. Employees pay one workplace rent."""
    if not plan:
        return 0, 0, 0
    workers = defaultdict(list)
    for person in residents:
        if not person.migration_uid and person.workplace_id:
            workers[person.workplace_id].append(person)
    quotes, leases, bids = [], [], []
    for site, prop in _sites(state, town, plan):
        if site.destroyed or prop.condition <= 20 or prop.leased_until > minute:
            continue
        business = site.function in COMMERCIAL
        tenants = workers[site.uid] if business else (state.npcs[i] for i in prop.occupants if i in state.npcs)
        price = _price(prop)
        for tenant in tenants:
            if tenant.uid == prop.owner_uid or tenant.age < 18 or tenant.migration_uid or not tenant.alive:
                continue
            if business:
                quotes.extend((prop.rent, prop.condition, tenant.wealth, town.food_stress))
                leases.append((prop, tenant))
            if (prop.owner_uid == town.uid and town.food_stress < 40
                    and tenant.wealth >= price + max(24, price//3)
                    and not getattr(state.households.get(tenant.family_uid), "food_shortage", 0)):
                bids.append((-tenant.wealth, prop.uid, tenant.uid, price))
    sales = flow = public = 0
    if quotes:
        for (prop, tenant), due in zip(leases, decide(LEASE, quotes)):
            public += pay_rent(state, town, prop, tenant, minute, due)
            flow += due
    for _, uid, buyer, price in sorted(bids):
        tenant = state.npcs[buyer]
        if tenant.wealth < price + max(24, price//3):
            continue
        tenant.wealth -= price
        town.wealth += price
        ledger.retitle(town, state.properties[uid], tenant.uid)
        record_work_trade(state, tenant, minute, "building_purchase", price, {})
        sales = price
        break
    return sales, flow, public
