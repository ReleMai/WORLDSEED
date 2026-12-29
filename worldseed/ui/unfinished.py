"""Read-only project slots, using the product sprite and a separate job key."""
from worldseed.systems import craft_projects


def pack(registry, inv):
    for rid, job in inv.projects.items():
        product = craft_projects.product(registry, rid)
        if product not in registry.items:
            continue
        paid = [(registry.items[iid], qty) for iid, qty in sorted(job["inputs"].items())
                if iid in registry.items]
        mass = sum(item.mass_g * n for item,n in paid)
        volume = sum(item.volume_ml * n for item,n in paid)
        yield craft_projects.owner(rid), dict(
            iid=product, project=rid, name="Unfinished "+registry.items[product].name,
            count=1, category="unfinished", mass_kg=mass/1000, unit_mass_kg=mass/1000,
            volume_l=volume/1000, unit_volume_l=volume/1000, can_use=True,
            use_label="Resume", description=f"{job['spent']} of {job['total']} minutes worked. "
            "Resume here or from the original recipe. Materials already committed.",
            detail_lines=[f"{item.name} x{n}" for item,n in paid])


def resume(sim, rid):
    from worldseed.sim.commands import CraftCommand, ComponentCraftCommand
    job = sim.state.player_unfinished_crafts.get(rid)
    if not job:
        return "That work has already ended."
    cmd = (ComponentCraftCommand(sim.player_id, rid[7:], dict(job["choices"]))
           if job["choices"] else CraftCommand(sim.player_id, rid, job["preference"], job["batches"]))
    sim.execute(cmd)
    return sim.log[-1].message if sim.log else ""


def recipe(sim, inv, spec, job, missing):
    reg = sim.registry
    inputs = [dict(id=iid, name=reg.items[iid].name + " (paid)", have=n, need=n, paid=True)
              for iid,n in job["inputs"].items() if iid in reg.items]
    return dict(name="Unfinished "+reg.items[craft_projects.product(reg,spec.id)].name, category=spec.category or "general",
                description=craft_projects.label(reg, spec.id, job)+". Materials already committed.",
                minutes=job["total"]-job["spent"], difficulty=spec.difficulty, skill=spec.skill,
                batches=job["batches"], batch_limit=1, project=True, ready=not missing,
                inputs=inputs, consumed={}, consumed_items=[], missing=list(missing),
                tools=[(tool,sim.crafting._best_quality(inv,tool),need) for tool,need in spec.tool_qualities.items()],
                station=reg.structures[spec.station].name if spec.station in reg.structures else "",
                material_preference=job["preference"],
                outputs=[dict(id=i,name=reg.items[i].name,qty=n*job["batches"])
                         for i,n in spec.outputs.items()])
