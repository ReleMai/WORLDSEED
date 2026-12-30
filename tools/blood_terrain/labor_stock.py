"""Ingredient availability of anonymous public orders during one labor pass."""


def stock_orders(economy, town, api, missing, needs=None):
    # A public batch has no carry limit, salvage, purchases or substitutions
    # outside the exact/tagged inputs and reserved catalysts of its recipe.
    catalog = economy.registry
    if api.client is None or len(catalog.settlement_processes) > 4096:
        return {}
    orders, packed, resolved = [], [], {}
    by_tag = {}
    for proc in catalog.settlement_processes.values():
        if needs is not None and proc.id not in needs:
            continue
        if (not proc.recipe_id or proc.named_only or proc.knowledge and proc.knowledge not in town.knowledge
                or town.stocks.get(proc.priority_good, 0) >= economy.targets.get(proc.priority_good, 30)):
            continue
        recipe = catalog.recipes.get(proc.recipe_id)
        if recipe is None:
            continue
        if (needs is not None and not recipe.catalysts and not recipe.input_tags
                and recipe.inputs == proc.inputs):
            # The same fixed bill was already checked by the demand batch.
            resolved[proc.id] = proc, not needs[proc.id][2]
            continue
        if len(recipe.input_tags) > 1:
            # The shared resolver handles overlapping tag capacities.
            resolved[proc.id] = proc, missing(town, proc)
            continue
        need = dict(recipe.inputs)
        for item, qty in recipe.catalysts.items():
            need[item] = need.get(item, 0) + qty
        equivalent = {}
        demand = 0
        if recipe.input_tags:
            tag, demand = next(iter(recipe.input_tags.items()))
            if tag not in by_tag:
                by_tag[tag] = tuple(i for i, n in town.stocks.items()
                                    if n > 0 and i in catalog.items and tag in catalog.items[i].tags)
            units = getattr(recipe, "input_units", {})
            for iid in by_tag[tag]:
                equivalent[iid] = units.get(iid, 1)
                need.setdefault(iid, 0)
        if len(need) > 4096 or len(packed) + 2 + 3*len(need) > 240000:
            continue
        orders.append(proc)
        packed.extend((len(need), demand))
        for item, quantity in need.items():
            packed.extend((max(0, town.stocks.get(item, 0)), quantity, equivalent.get(item, 0)))
    if not orders:
        return resolved

    def decode(values):
        if any(value not in (0, 1) for value in values):
            raise ValueError("invalid public stock decision")
        return [not value for value in values]

    def reference():
        return [missing(town, proc) for proc in orders]

    flags = api.attempt("stock", [7], packed, len(orders), decode, reference)
    if flags is not None:
        api.stats["recipes"] += len(orders)
        for proc, absent in zip(orders, flags, strict=True):
            resolved[proc.id] = proc, absent
    return resolved
