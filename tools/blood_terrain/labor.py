"""Opt-in labor and market batches. Only the game commits the resulting decisions."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from unittest.mock import patch

from tools.blood_terrain.labor_jobs import install_jobs
from tools.blood_terrain.labor_supply import install_supply
from worldseed.systems.economy import BASE_PRICE, LABOR_SHARES


class _Labor:
    """Disable this adapter on a bad reply, before any plan is committed."""
    def __init__(self, client, verify):
        self.client = client
        self.verify = verify
        self.stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0, pools=0,
                          offers=0, shares=0, bindings=0, representatives=0, markets=0, prices=0,
                          supplies=0, candidates=0, checks=0, primed=0, reused=0, stock=0, recipes=0,
                          workplaces=0, stores=0,
                          stations=0, logging=0, demand=0, jobs=0)

    def attempt(self, stage, params, inputs, size, decode, reference):
        if self.client is None or not 1 <= size <= 240000 or not 1 <= len(inputs) <= 240000:
            self.stats["fallback"] += 1
            return None
        try:
            header, rows = array("i", params), array("i", inputs)
        except (TypeError, OverflowError):
            self.stats["fallback"] += 1
            return None
        try:
            values, ns = self.client.simulation("ws_labor_v1", header, rows, size)
            if len(values) != size:
                raise ValueError("invalid labor reply size")
            result = decode(values)
        except (OSError, EOFError, RuntimeError, TypeError, ValueError):
            self.client = None
            self.stats["errors"] += 1
            self.stats["fallback"] += 1
            if self.verify:
                raise
            return None
        if self.verify:
            if result != reference():
                raise AssertionError(f"labor {stage} differs from Python")
            self.stats["verified"] += 1
        self.stats["batches"] += 1
        self.stats["dll_ns"] += ns
        self.stats[stage] += 1
        return result


def _markets(scope, economy, api):
    original = economy.update_prices
    pool = economy._occupation_pool
    roles = tuple(LABOR_SHARES)
    ids = tuple(roles.index(job) for job in ("merchant", "healer", "farmer", "guard"))

    def occupation_pool(town, active_cases):
        def reference():
            return pool(town, active_cases)

        if (not 0 <= town.population <= 10_000_000 or active_cases < 0
                or not 0 <= town.quarantine_level <= 120):
            api.stats["fallback"] += 1
            return reference()
        faction = economy.state.factions.get(town.faction_id)
        params = (5, town.population, active_cases, town.quarantine_level, town.food_stress,
                  int(bool(faction and faction.at_war)), *ids)

        def decode(values):
            if min(values) < 0 or max(values) > max(1, town.population):
                raise ValueError("invalid occupation pool")
            return dict(zip((*roles, "general"), values, strict=True))

        result = api.attempt("pools", params, LABOR_SHARES.values(), len(roles)+1, decode, reference)
        return reference() if result is None else result

    def update_prices():
        # The market's original item iteration order is retained. No currency
        # or price is written before the complete batch has been accepted.
        if api.client is None:
            return original()
        records, packed = [], []
        items = economy.registry.items
        targets = economy.targets
        for town in economy.state.settlements.values():
            goods = tuple(set(targets) | set(town.stocks))
            total = economy._market_kcal(town)
            if total < 0 or town.population < 0 or len(packed) + 6*len(goods) > 240000:
                api.stats["fallback"] += 1
                return original()
            for good in goods:
                base = BASE_PRICE.get(good, items[good].base_value if good in items else 5)
                stock = town.stocks.get(good, 0)
                target = targets.get(good, 30)
                kcal = economy.food_kcal.get(good, 0) if good in economy.foods else -1
                if not 0 <= base <= 500_000_000 or stock < 0 or target < 0:
                    api.stats["fallback"] += 1
                    return original()
                packed.extend((base, target, stock, town.population, kcal, total))
            records.append((town, goods, total))
        if not packed:
            return original()

        def reference():
            return [economy._local_price(town, good, total)
                    for town, goods, total in records for good in goods]

        def decode(values):
            if min(values) < 1:
                raise ValueError("invalid market price")
            return list(values)

        prices = api.attempt("markets", [1], packed, len(packed)//6, decode, reference)
        if prices is None:
            return original()
        api.stats["prices"] += len(prices)
        it = iter(prices)
        for town, goods, _ in records:
            economy.ensure_currency(town)
            town.prices = {good: next(it) for good in goods}

    scope.enter_context(patch.object(economy, "_occupation_pool", occupation_pool))
    scope.enter_context(patch.object(economy, "update_prices", update_prices))


@contextmanager
def labor_batches(sim, client, verify=False, *, residents=()):
    """Scope worker projections and temporary indexes to one live game."""
    api = _Labor(client, verify)
    with ExitStack() as scope:
        _markets(scope, sim.economy, api)
        install_jobs(scope, sim, api)
        install_supply(scope, sim, api, residents)
        try:
            yield api.stats
        finally:
            api.client = None
