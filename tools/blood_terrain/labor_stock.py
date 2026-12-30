"""Ingredient availability of anonymous public orders during one labor pass."""


def stock_orders(economy, town, api, missing):
    # A public batch has no carry limit, salvage, purchases or substitutions
    # outside the exact/tagged inputs and reserved catalysts of its recipe.
    catalog = economy.registry
    if api.client is None or len(catalog.settlement_processes) > 4096:
        return {}
    orders, packed, resolved = [], [], {}
    for proc in catalog.settlement_processes.values():
        if (not proc.recipe_id or proc.named_only or proc.knowledge and proc.knowledge not in town.knowledge
                or town.stocks.get(proc.priority_good, 0) >= economy.targets.get(proc.priority_good, 30)):
            continue
        recipe = catalog.recipes.get(proc.recipe_id)
        if recipe is None:
            continue
        if recipe.input_tags:
            # The game's shared resolver handles overlapping tag capacities.
            resolved[proc.id] = proc, missing(town, proc)
            continue
        need = dict(recipe.inputs)
        for item, qty in recipe.catalysts.items():
            need[item] = need.get(item, 0) + qty
        if len(need) > 128 or any(not 0 <= q <= 1_000_000 for q in need.values()):
            continue
        if len(packed) + 4 + 8*len(need) > 240000:
            break
        orders.append(proc)
        packed.extend((0, 0, 0, len(need)))
        for item, quantity in need.items():
            packed.extend((quantity, 0, max(0, town.stocks.get(item, 0)), 0, 0, 0, 0, 0))
    if not orders:
        return resolved

    def decode(values):
        if any(value not in (0, 3) for value in values):
            raise ValueError("invalid public stock decision")
        return [not value for value in values]

    def reference():
        return [missing(town, proc) for proc in orders]

    flags = api.attempt("stock", [0], packed, len(orders), decode, reference)
    if flags is not None:
        api.stats["recipes"] += len(orders)
        for proc, absent in zip(orders, flags, strict=True):
            resolved[proc.id] = proc, absent
    return resolved
