"""Ordinary salvage and bounded, inventory-snapshot bulk orders."""
from .field_traits import ranks, reduce_time
from .salvage_perks import owned

# One bulk confirmation is enough for a full pack. Avoid an unbounded clock
# advance from corrupt, imported or spawned stacks.
MAX_SOURCES = 256
DEFAULT_KEEP = ("core:book",)


def plan(system, inventory, excluded=DEFAULT_KEEP):
    if not isinstance(excluded, (list,tuple,set,frozenset)) or any(
            not isinstance(i, str) or i not in system.registry.items for i in excluded):
        return ()
    # Process tools last, and retain spare tool requirements during the plan.
    from worldseed.entities.components import Inventory
    bag = Inventory(dict(inventory.items))
    order = []
    def key(i):
        return bool(system.registry.items[i].tool_qualities), i
    ids = set(bag.items).intersection(system.registry.salvage).difference(excluded)
    for item in sorted(ids, key=key):
        for _ in range(min(MAX_SOURCES - len(order), bag.count(item))):
            if not system.can_quick(item, bag)[0]:
                break
            order.append(item)
            bag.remove(item, 1)
    return tuple(order)


def run_all(sim, command, result):
    from worldseed.entities.components import Inventory, Vitals
    from worldseed.sim.commands import SalvageCommand
    if type(command.actor) is not int or command.actor != sim.player_id:
        return "Only the player may salvage carried items."
    bag = sim.entities.get(sim.player_id, Inventory)
    order = plan(sim.salvaging, bag, command.excluded)
    if not order:
        return "No eligible items match your salvage filter."
    if command.confirmed and command.confirmed != order:
        return "Your pack changed. Review the salvage order again."
    done = 0
    vital = sim.entities.get(sim.player_id, Vitals)
    before = (vital.hp, getattr(sim, "_damage_serial", 0))
    for item_id in order:
        if sim.combat_active() or before != (vital.hp, getattr(sim, "_damage_serial", 0)):
            break
        tick = sim.execute(SalvageCommand(sim.player_id, item_id))
        result.events.extend(tick.events)
        if not tick.work_completed:
            break
        done += 1
    result.work_completed = done == len(order)
    return f"Salvaged {done} of {len(order)} items." + ("" if result.work_completed else " Work interrupted.")


def profile(system, definition, inv, *, legacy=None):
    state = system.state
    skill = system._effective_level()
    rank = ranks(state, "salvaging")
    perks = owned(state)
    item = definition.item_id
    tool = min(12, rank("tool") + sum(system._best_quality(inv, q, item)
                                    for q in ("salvage", "cut", "hammer", "fasten")))
    if legacy:
        tool = legacy["tool_bonus"]
        skill = legacy["skill_level"]
    grade = 70 + skill * 3 + tool - definition.difficulty + 2 * rank("survey")
    grade += 5 * len(perks.intersection(("seam_sense", "steady_hands", "gentle_undo")))
    speed = rank("quick") + 10 * int("fast_hands" in perks) + 5 * int("sweep_job" in perks)
    efficiency = 2 * rank("sort") + 10 * int("sorted_scrap" in perks)
    chance = rank("rare") + 10 * int("wreckbreaker" in perks)
    method = definition.method
    if method == "crush":
        grade += 2 * rank("fault")
        speed += rank("tap")
        efficiency += 2 * rank("strike")
        chance += rank("wedge")
        if definition.difficulty >= 3:
            grade += 3 * rank("shock")
    elif method in ("clean", "strip"):
        grade += 2 * rank("layers")
        speed += rank("unpick")
        efficiency += 2 * rank("wash")
        chance += rank("dry")
        if method == "strip":
            grade += 2 * rank("fray")
    else:
        grade += 2 * rank("undo")
        speed += rank("links")
        efficiency += 2 * rank("fasten")
    if definition.rare_yields:
        grade += rank("value")
    priority = next((drop.item_id for drop in definition.rare_yields), "")
    return dict(grade=min(100, max(0, grade)), skill_level=skill, tool_bonus=tool,
                recovery_bonus=efficiency, rare_bonus=chance, priority=priority,
                duration=reduce_time(definition.minutes, speed))


def recover(system, item_id, inv, world_seed, minute, book_uid="", *, finish=False):
    state = system.state
    legacy = state.player_salvage_session if finish else None
    if finish:
        if not legacy or legacy["item_id"] != item_id:
            return False, "No matching reserved salvage.", 0
    else:
        ok, reason = system.can_quick(item_id, inv)
        if not ok:
            return False, reason, 0
    definition = system.registry.salvage[item_id]
    job = profile(system, definition, inv, legacy=legacy)
    job.update(item_id=item_id, game="salvage")
    if legacy:
        # Pre-Dev95 projects paid the source and advanced the attempt already.
        job.update(attempt=legacy["attempt"])
        if "book_title" in legacy:
            job["book_title"] = legacy["book_title"]
    else:
        from .crafting_quality import retire_consumed_artifacts
        if not inv.remove(item_id, 1):
            return False, "You no longer carry that item.", 0
        job.update(attempt=state.salvaging_attempts,
                   book_title=system._source_name(item_id, book_uid, consume=True))
        retire_consumed_artifacts(state, system.registry, {item_id:1}, minute=minute, reason="Salvage")
        state.salvaging_attempts += 1
    return system._finish_game(job, definition, inv, world_seed, minute, job["duration"])
