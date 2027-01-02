"""Retained bulk salvage filters and explicit review before dismantling."""
from collections import Counter

from worldseed.entities.components import Inventory
from worldseed.sim.commands import SalvageAllCommand, SalvageCommand
from worldseed.systems.recovery_work import plan
from .session import RouteState
from .widgets import select_menu


GROUPS = {"Books":"core:book", "Gear":"core:watch_mail", "Weapons":"core:barbed_hunting_spear",
          "Tools":"core:iron_pick", "Other":"core:wood"}


def category(item):
    if item.id == "core:book" or "book" in item.tags:
        return "Books"
    if item.armor or item.shield_type or item.equip_slot not in ("",None,"hand","off_hand"):
        return "Gear"
    if item.tool_power or item.tool_qualities:
        return "Tools"
    if item.weapon_damage or item.weapon_class:
        return "Weapons"
    return "Other"


def kept(payload):
    return set(payload.get("keep_groups", ("Books",)))


def single(ctx, term, nav, item_id, *, finish=False):
    book_uid = ""
    if not finish and item_id == "core:book":
        from worldseed.systems.reading import available
        from .book_reader import choose_copy
        book_uid = choose_copy(term, nav, ctx.sim.state, available(ctx.sim), "Salvage")
        if book_uid is None:
            return ""
    ctx.sim.execute(SalvageCommand(ctx.player_id, item_id, book_uid=book_uid, finish=finish))
    return ctx.sim.log[-1].message if ctx.sim.log else ""


def bulk(ctx, term, nav, *, edit=False):
    """Persist exclusions for the lifetime of this workbench, including tab changes."""
    browser = nav.current
    payload = browser.payload
    groups = kept(payload)
    excluded = {iid for iid in ctx.registry.salvage if iid in ctx.registry.items and
                category(ctx.registry.items[iid]) in groups}
    inv = ctx.entities.get(ctx.player_id, Inventory)
    system = ctx.sim.salvaging
    route = nav.push(RouteState("salvage-filter", "Salvage all"))
    try:
        while True:
            if edit:
                rows = [("done","Apply filters")]
                rows += [(group, ("Keep   " if group in groups else "Include   ") + group)
                         for group in GROUPS]
                key = select_menu(term, "Salvage all / Filter", rows, state=route,
                                  subtitle="Select a category to keep or include all its copies.")
                if key is None:
                    return ""
                if key == "done":
                    payload["keep_groups"] = tuple(sorted(groups))
                    return "Salvage filters applied."
                if key in GROUPS:
                    groups.symmetric_difference_update((key,))
                continue
            # A search limits the visible scope too. Never destroy a hidden stack.
            search = payload.get("query", "").casefold()
            if search:
                excluded.update(row["item_id"] for row in system.available_items(inv)
                                if search not in row["name"].casefold())
            order = plan(system, inv, excluded)
            if not order:
                return "No eligible items. Check your tools and filters."
            labels = {iid: ctx.registry.items[iid].name for iid in set(order)}
            rows = [("cancel", "Cancel")]
            rows += [(iid, f"{qty} x {labels[iid]}") for iid, qty in Counter(order).items()]
            rows.append(("yes", f"Dismantle {len(order)} items"))
            note = "All listed copies will be destroyed, including books." if "core:book" in order else "All listed items will be destroyed."
            key = select_menu(term, "Review salvage", rows, state=route, subtitle=note)
            if not key or key == "cancel":
                return ""
            if key == "yes":
                ctx.sim.execute(SalvageAllCommand(ctx.player_id, tuple(sorted(excluded)), order))
                return ctx.sim.log[-1].message
    finally:
        nav.back()
