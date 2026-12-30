"""A worker's current workshop ingredients, tools and market alternatives."""
from worldseed.systems.crafting_ingredients import resolve_recipe_inputs


class WorkshopSupply:
    """Read-only planning snapshot. Discard before any transfer or purchase."""
    def __init__(self, registry, npc, stores, market):
        self.registry = registry
        self.carried = npc.inventory
        self.market = market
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
                needed = resolve_recipe_inputs(recipe, self._available(), self.registry)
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
