"""Plan whole batches from finished demand back to ingredients, without owning stock."""
from __future__ import annotations

from collections import Counter, defaultdict

from worldseed.systems.careers import apprenticeship, review_shifts, specialty, trade_key, grade


def material_plan(count, rows):
    """Gross requirements and additional urgency, in consumer-before-supplier order."""
    result = [0] * (2 * count)
    at = 0
    for i in range(count):
        stock, target, size, limit, width = rows[at:at + 5]
        at += 5
        # Pool requests from every customer before using on-hand components.
        # A buffer and a planned use can be satisfied by the same inventory.
        requested = result[2*i]
        gap = max(0, max(requested, target) - stock)
        batches = min(limit, (gap + size - 1) // size)
        result[2*i + 1] = min(60, max(0, requested - stock) * 4)
        for _ in range(width):
            supplier, units = rows[at:at + 2]
            required = result[2*supplier] + batches * units
            result[2*supplier] = min(10000, required)
            at += 2
    return result


class Chain:
    """Compile the fixed-input part of the authored catalog once per session."""
    def __init__(self, economy):
        catalog = self.catalog = economy.registry.settlement_processes
        recipes = getattr(economy.registry, "recipes", {})
        consumers = Counter()
        candidates = {}
        for process in sorted(catalog.values(), key=lambda p: p.id):
            item = process.priority_good
            recipe = recipes.get(getattr(process, "recipe_id", ""))
            # A tagged recipe needs an actual inventory to select substitutes.
            # Never guess a material for it or feed byproducts back into a loop.
            if (not process.inputs or item in process.inputs or not process.outputs.get(item)
                    or getattr(process, "named_only", False) or getattr(recipe, "input_tags", None)
                    or item.endswith("_seed") or item in candidates):
                continue
            candidates[item] = process
            consumers.update(process.inputs.keys())

        # Leave cyclic salvage/reprocessing components to the normal stock-led
        # scheduler. Their customers may still order the items as raw inputs.
        ready = sorted(set(candidates) - set(consumers))
        order, layers = [], []
        while ready:
            layers.append(ready)
            order.extend(ready)
            upstream = []
            for item in ready:
                for ingredient in candidates[item].inputs:
                    consumers[ingredient] -= 1
                    if not consumers[ingredient] and ingredient in candidates:
                        upstream.append(ingredient)
            ready = sorted(upstream)
        raw = sorted(set(consumers) - set(order))
        self.goods = tuple(order + raw)
        self.depth = {key: i for i, layer in enumerate(reversed(layers), 1) for key in layer}
        indices = {item: i for i, item in enumerate(self.goods)}
        self.template, self.slots, self.makers = [], [], {}
        self.meals = frozenset(economy.foods)
        finished = set(layers[0]) if layers else set()
        for item in self.goods:
            at = len(self.template)
            if item not in self.depth:
                self.template.extend((0, 0, 1, 0, 0))
                self.slots.append((item, at, None, None, False))
                continue
            p = self.makers[item] = candidates[item]
            recipe = recipes.get(getattr(p, "recipe_id", ""))
            gate = p.knowledge or getattr(recipe, "knowledge", None)
            use = (item in self.meals or getattr(p, "consumption_days", 0) > 0 or item in finished)
            self.slots.append((item, at, p, gate, use))
            self.template.extend((0, 0, p.outputs[item], 0, len(p.inputs)))
            for iid, qty in sorted(p.inputs.items()):
                self.template.extend((indices[iid], qty))

    def plan(self, economy, town, solve):
        if not self.goods or town.population <= 0:
            return {}, {}
        rows = self.template.copy()
        # A small town looks one batch ahead. A large one can queue several
        # crews. Labor, tools, leases and real withdrawals still gate execution.
        horizon = min(8, 1 + town.population // 80)
        orders = defaultdict(list)
        for item, at, process, gate, use in self.slots:
            rows[at] = max(0, town.stocks.get(item, 0))
            if process is None or gate and gate not in town.knowledge:
                continue
            rows[at + 3] = max(1, horizon // max(1, process.workers))
            if use:
                target = economy.targets.get(item, 30)
                gap = target - rows[at]
                if gap > 0:
                    # Do not commission the entire catalog in every hamlet.
                    # Plan first for food stress and partly supplied orders.
                    urgency = town.food_stress if item in self.meals else 0
                    ready = sum(town.stocks.get(k, 0) >= q for k, q in process.inputs.items())
                    score = gap + urgency + 24 * ready // len(process.inputs)
                    orders[process.occupation].append((-score, item, at, target))
        for role, choices in orders.items():
            available = min(8, town.labor_pool.get(role, horizon))
            for _, _, at, target in sorted(choices)[:available]:
                rows[at + 1] = target
        result = solve(len(self.goods), rows)
        needs, urgency = {}, {}
        for i, item in enumerate(self.goods):
            if result[2*i]:
                needs[item] = result[2*i]
            if result[2*i+1]:
                urgency[item] = result[2*i+1]
        return needs, urgency


def steward_grade(paid_hours):
    return int(paid_hours >= 12) + int(paid_hours >= 36)


def duties(count, rows):
    """Hourly steward payroll. Return task, copper, grade and refusal code."""
    result = []
    for i in range(count):
        minute, today, paid_hours, base, funds, load, prep, fatigue, sanitation = rows[9*i:9*i+9]
        grade = steward_grade(paid_hours)
        rate = base + grade
        duty = (1 if load >= 2 else 2 if prep else 3 if fatigue >= 16
                else 4 if sanitation < 100 else 0)
        reason = (1 if not 480 <= minute <= 960 else 2 if today == 6
                  else 3 if funds < rate else 4 if not duty else 0)
        result.extend((duty, rate, grade, reason))
    return result


def maintenance(count, rows):
    """Return job mask, urgency net of walking distance and minutes per pump or hull."""
    result = []
    for i in range(count):
        hull, life, steam, walk, coal, iron, rope, timber = rows[8*i:8*i+8]
        need, job, minutes = 100-life, 0, 0
        if hull:
            if life <= 92 and rope and timber:
                job, minutes = 4, 60
        else:
            if steam <= 120 and coal:
                job, minutes = 1, 10
                need += 121-steam
            if life <= 20 and iron and rope:
                job += 2
                minutes += 30
        result.extend((job, 513+need*8-walk if job else 0, minutes))
    return result


def ore(count, rows):
    """Assay, chip, crush or smelt. Grade 50 preserves legacy furnace results."""
    result = []
    for i in range(count):
        op, grade, depth, skill, water, base, carbon = rows[7*i:7*i+7]
        extra = purity = quality = 0
        if op == 0:
            grade = max(1, min(100, 12 + grade*55//100 + depth*2 + skill*2 - water//16))
        elif op == 2:
            grade, extra = min(100, grade+12), 2
        elif op >= 3:
            gain = grade//2 - 25
            purity = max(1, min(100, base + gain))
            floor, cap = (28, 88) if op == 3 else (25, 82)
            penalty = abs(carbon-3)*5 if op == 4 else 0
            quality = max(floor, min(99, cap + max(0, gain), (purity*3 + 100 - penalty)//4))
        result.extend((grade, extra, purity, quality))
    return result


def tavern(count, rows):
    """Plan a round from disposable copper, company and the cost of walking home."""
    result = []
    for i in range(count):
        cash, social, fatigue, walk, buzz, price, friends, roll, hour = rows[9*i:9*i+9]
        buy = int(0 < price <= cash and buzz < 105 and roll < 55 + social//3 + friends*4)
        cash -= buy * price
        buzz += buy * 70
        need = fatigue + walk + buzz//2
        bid = min(cash, 3 + need//10) if hour >= 17 and need >= 70 else 0
        cash -= bid
        stake = min(4, 1 + cash//20) if friends and roll < 45 + buzz//3 and cash >= 2 else 0
        relief = min(social, 12 + friends*3 + buy*4) if friends else 0
        result.extend((buy, buzz, bid, stake, relief))
    return result


class Industry:
    """Pure decisions scoped to one simulation. No day or save state is cached."""
    materials = staticmethod(material_plan)
    shifts = staticmethod(review_shifts)
    duties = staticmethod(duties)
    maintenance = staticmethod(maintenance)
    ore = staticmethod(ore)
    tavern = staticmethod(tavern)
    apprentice = staticmethod(apprenticeship)

    def __init__(self, economy):
        self.chain = Chain(economy)

    def network(self, economy):
        # Tests and content tools can replace the registry after constructing a game.
        return self.chain if self.chain.catalog is economy.registry.settlement_processes else Chain(economy)


def input_requirements(economy, town):
    """Market quantities for all planned inputs, before subtracting local stock."""
    network = economy.industry.network(economy)
    return network.plan(economy, town, economy.industry.materials)[0]


def industry_lines(economy, town):
    """Read current upstream pressure without touching the optional worker."""
    network = economy.industry.network(economy)
    needs, urgency = network.plan(economy, town, material_plan)
    if not urgency:
        return ["Local stocks cover planned workshop inputs."]
    names = economy.registry.items
    lines = [f"Workshop inputs short  {len(urgency)} of {len(needs)} materials"]
    for good in sorted(urgency, key=lambda k: (-urgency[k], k))[:5]:
        maker = network.makers.get(good)
        source = maker.occupation if maker else "local supply or imports"
        label = names[good].name if good in names else good
        lines.append(f"{label}   {town.stocks.get(good, 0)} of {needs[good]}   ·   {source}")
    return lines


def career_line(npc):
    if npc.age < 16:
        return "Learning at home"
    if getattr(npc, "employment", None):
        from .careers import work_title
        return work_title(npc).capitalize()
    skill = trade_key(npc.occupation)
    if not skill:
        return npc.occupation.replace("_", " ").capitalize()
    rank = npc.skills.get(skill, 0)
    progress = f"   {npc.skill_xp.get(skill, 0)}/{70 + rank*28} XP" if rank < 10 else ""
    return f"{grade(rank)} {npc.occupation}   ·   {skill} {rank}/10{progress}"


def household_trade(state, household):
    members = [n for uid in household.member_uids if (n := state.npcs.get(uid)) and n.alive]
    return specialty(members) or "mixed livelihoods"


def household_lines(state, household):
    members = [n for uid in household.member_uids if (n := state.npcs.get(uid)) and n.alive]
    balance = sum(max(0, n.wealth) for n in members)
    return [f"Family trade   {household_trade(state, household)}",
            f"Household cash   {balance}c   ·   {household.total_income}c earned, {household.total_spent}c spent"]
