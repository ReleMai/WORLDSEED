"""A worker's current workshop ingredients, tools and market alternatives."""
from collections import defaultdict

from worldseed.systems.crafting_ingredients import resolve_recipe_inputs


class LaborQuotes:
    """Shared reads during one town's reservation pass, before any transfer."""
    def __init__(self, jobs, town):
        self.jobs = jobs
        self.town = town
        self.sites = {}
        self.stations = {}
        self.workers = {}
        self.budgets = {}
        self.prices = {}
        self.tagged = {}
        self.scraps = defaultdict(list)
        if jobs.salvaging is not None:
            for scrap, definition in sorted(getattr(jobs.registry, "salvage", {}).items()):
                for iid in definition.yields:
                    self.scraps[iid].append((scrap, definition))

    def supply(self, npc, stores):
        # Local work offers and supplier checks can visit the same containers
        # in different orders. No contents change while comparing jobs.
        key = npc.uid, tuple(sorted(map(id, stores)))
        if key not in self.workers:
            market = self.town.stocks if self.jobs.commerce is not None else None
            self.workers[key] = WorkshopSupply(self.jobs.registry, npc, stores, market, tagged=self.tagged)
        return self.workers[key]

    def budget(self, npc):
        if npc.uid not in self.budgets:
            self.budgets[npc.uid] = self.jobs.commerce.input_budget(npc, self.town)
        return self.budgets[npc.uid]

    def price(self, iid):
        if iid not in self.prices:
            self.prices[iid] = self.jobs.commerce.economy.trade_price(self.town.uid, iid, True)
        return self.prices[iid]


class WorkshopSupply:
    """Read-only planning snapshot. Discard before any transfer or purchase."""
    def __init__(self, registry, npc, stores, market, *, tagged=None):
        self.registry = registry
        self.carried = npc.inventory
        self.market = market
        self.tagged = tagged
        self._combined = None
        self._tools = {}
        self.owned = {iid: max(0, int(qty)) for iid, qty in npc.inventory.items()}
        properties = {npc.home_id, npc.workplace_id}
        for container in stores:
            if container.property_id in properties:
                for iid, qty in container.items.items():
                    self.owned[iid] = self.owned.get(iid, 0) + max(0, int(qty))

    def _available(self):
        if self.market is None:
            return self.owned
        if self._combined is None:
            stock = self.owned.copy()
            for iid, qty in self.market.items():
                if qty > 0:
                    stock[iid] = stock.get(iid, 0) + int(qty)
            self._combined = stock
        return self._combined

    def _ingredients(self, recipe):
        """Exclude unrelated market rows before the exact tag-flow solver."""
        if self.tagged is None:
            return self._available()
        relevant = set(recipe.inputs)
        relevant.update(recipe.catalysts)
        for tag in recipe.input_tags:
            if tag not in self.tagged:
                items = self.registry.items
                self.tagged[tag] = tuple(i for i, q in self.market.items()
                                         if q > 0 and i in items and tag in items[i].tags)
            relevant.update(self.tagged[tag])
        supply = self.owned.copy()
        for iid in relevant:
            if (qty := self.market.get(iid, 0)) > 0:
                supply[iid] = supply.get(iid, 0) + int(qty)
        return supply

    def _tool(self, quality, minimum):
        """Return an empty string for an equipped pack, None if no tool exists."""
        key = quality, minimum
        if key not in self._tools:
            items = self.registry.items
            if max((items[i].quality(quality) for i, q in self.carried.items()
                    if q > 0 and i in items), default=0) >= minimum:
                chosen = ""
            else:
                tools = (items[i] for i, q in self._available().items()
                         if q > 0 and i in items and items[i].quality(quality) >= minimum)
                tool = min(tools, key=lambda t: (self.owned.get(t.id, 0) <= 0, t.base_value, t.mass_g, t.id),
                           default=None)
                chosen = tool.id if tool else None
            self._tools[key] = chosen
        return self._tools[key]

    def requirements(self, proc, recipe):
        # Prefer the worker's own batch even if cheaper substitutes exist at market.
        if recipe.input_tags:
            needed = resolve_recipe_inputs(recipe, self.owned, self.registry)
            if needed is None and self.market is not None:
                needed = resolve_recipe_inputs(recipe, self._ingredients(recipe), self.registry)
            if needed is None:
                return None
        else:
            needed = dict(proc.inputs)
        for iid, qty in recipe.catalysts.items():
            needed[iid] = needed.get(iid, 0) + int(qty)
        for quality, minimum in recipe.tool_qualities.items():
            tool = self._tool(quality, int(minimum))
            if tool is None:
                return None
            if tool:
                needed[tool] = max(1, needed.get(tool, 0))
        return needed
