from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
from worldseed.content.registry import ContentRegistry
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.systems.state import LivingWorldState
from worldseed.systems import arrows
from worldseed.systems import workshop_perks as workshop
from worldseed.systems import crafting_variants as variants
from worldseed.systems.pottery import POT_RECIPES, MANUAL, distinct_patterns
from worldseed.systems.gear_traits import craft_notice
from worldseed.systems.crafting_ingredients import allocate_tag_inputs, resolve_recipe_inputs, signature_matches, token_matches


MAX_BATCHES = 10


def batch_recipe(recipe, batches):
    """Allocate one work order. Catalysts and reusable tools are held once."""
    if type(batches) is not int or not 1 <= batches <= MAX_BATCHES:
        raise ValueError(f"Choose between 1 and {MAX_BATCHES} batches.")
    if batches == 1:
        return recipe
    if recipe.process:
        raise ValueError("Complete one heat treatment or metal process at a time.")
    def totals(values):
        return {key: value * batches for key, value in values.items()}
    return replace(recipe, inputs=totals(recipe.inputs), input_tags=totals(recipe.input_tags),
                   outputs=totals(recipe.outputs))


def assembly_minutes(base):
    # Shorten player assembly without accelerating aggregate workshop production.
    return max(3, (min(70, base)*3+4)//5)


def recipe_minutes(recipe, skill_level, work_bonus):
    return max(3, assembly_minutes(recipe.minutes) * max(45, 100-skill_level*4-work_bonus)//100)


class CraftingSystem:
    def __init__(self,state:LivingWorldState,registry:ContentRegistry,artifact_system=None,metallurgy=None):self.state=state;self.registry=registry;self.artifact_system=artifact_system;self.metallurgy=metallurgy

    def discovery_signature(self, recipe) -> tuple[str, ...]:
        """Return the 1-5 exact-item or tag clue slots for one recipe.

        Crafting cost and discovery clues are deliberately separate. Most simple
        recipes use their full input stack. Larger recipes author discovery_items
        so the experiment grid never requires more than five physical samples.
        Repeated ids are significant quantities.
        """
        if recipe.discovery_items or recipe.discovery_tags:
            return tuple(recipe.discovery_items)+tuple("tag:"+tag for tag in recipe.discovery_tags)
        out=[]
        for iid,n in sorted(recipe.inputs.items()):
            out.extend([str(iid)]*max(0,int(n)))
        for tag,n in sorted(recipe.input_tags.items()):out.extend(["tag:"+tag]*int(n))
        return tuple(out)

    def discovery_matches(self,recipe,items,*,partial=False)->bool:
        return signature_matches(self.discovery_signature(recipe),tuple(items),self.registry,partial=partial)

    def discovery_examples(self,recipe)->tuple[str,...]:
        """Concrete carried samples for audits and authors, including tag clues."""
        return tuple(next(iid for iid in sorted(self.registry.items) if token_matches(token,iid,self.registry))
                     for token in self.discovery_signature(recipe))

    def recipe_uses_item(self,recipe,item_id:str)->bool:
        return item_id in recipe.inputs or item_id in recipe.catalysts or any(
            token_matches("tag:"+tag,item_id,self.registry) for tag in recipe.input_tags)

    def player_order(self,recipe,inv,*,preference="auto"):
        """Rebuild from the pinned definition so repeat inspections never stack discounts."""
        if recipe.id in POT_RECIPES and getattr(self.state, 'player_talent_tree', None):
            from .pottery import CLAY, POT, pot_clay
            return replace(recipe, inputs={CLAY:pot_clay(self.state,recipe.outputs[POT])})
        if getattr(self.state, 'player_talent_tree', None) and recipe.id in workshop.BY_RECIPE:
            source = self.registry.recipes[recipe.id]
            product = next(iter(source.outputs))
            batches = recipe.outputs[product] // source.outputs[product]
            recipe = workshop.requirements(self.state,batch_recipe(source,batches),inv,batches)
        return variants.select(recipe,self.registry,preference)

    def ingredient_rows(self,recipe,inv:Inventory,*,preference="auto",include_options=True)->list[dict]:
        recipe=self.player_order(recipe,inv,preference=preference)
        allocation=allocate_tag_inputs(recipe,inv,self.registry,preference=preference)
        rows=[{"id":iid,"name":self.registry.items[iid].name,"need":n,
               "have":max(0,inv.count(iid)-recipe.catalysts.get(iid,0))} for iid,n in recipe.inputs.items()]
        for tag,need in sorted(recipe.input_tags.items()):
            options = []
            if include_options:
                options = [{"id": iid, "name": item.name, "have": inv.count(iid),
                            "quality": item.crafting_quality, "source": item.crafting_source,
                            "units": recipe.input_units.get(iid, 1)}
                           for iid, item in sorted(self.registry.items.items()) if tag in item.tags]
            rows.append({"id":"tag:"+tag,"name":"Any "+tag.replace("_"," "),"tag":tag,"need":need,
                         "have":sum(allocation[tag].values()),"options":options,"allocated":allocation[tag],"unit_label":"material units" if recipe.input_units else "items"})
        return rows

    def resolve_inputs(self,recipe,inv:Inventory,*,preference="auto")->dict[str,int]|None:
        return resolve_recipe_inputs(self.player_order(recipe,inv,preference=preference),inv.items,self.registry,preference=preference)

    def _graded(self,recipe):
        from .gear_traits import is_gear
        return recipe.material_quality or any(is_gear(self.registry.items[iid]) for iid in recipe.outputs)

    def preview(self,recipe_or_id,inv:Inventory,*,preference="auto",skill_level=0,work_bonus=0)->dict:
        """The exact materials and deterministic grade used by the command path."""
        recipe=self.registry.recipes.get(recipe_or_id) if isinstance(recipe_or_id,str) else recipe_or_id
        if recipe is None:return {}
        costs=self.resolve_inputs(recipe,inv,preference=preference)
        data={"preference":preference,"consumed":costs,"material_quality_enabled":self._graded(recipe),
              "material_quality":None,"source_label":"", "outputs":[]}
        if costs is None:return data
        return self._grade(recipe,costs,preference,skill_level,work_bonus)

    def _grade(self,recipe,costs,preference,skill_level,work_bonus,owner="player"):
        from worldseed.systems.crafting_quality import ingredient_quality,output_preview
        data={"preference":preference,"consumed":costs,"material_quality_enabled":self._graded(recipe),
              "material_quality":None,"source_label":"", "outputs":[]}
        material=ingredient_quality(self.state,self.registry,costs,owner=owner,preference=preference,metallurgy=self.metallurgy)
        data['artifact_uids']=material['artifact_uids']
        if data["material_quality_enabled"]:
            bonus=workshop.rank_for(self.state,recipe.id,'finish')+2*workshop.rank_for(self.state,recipe.id,'grade')
            material['material_quality']=min(100,material['material_quality']+bonus)
            data.update(material)
            data["outputs"]=output_preview(recipe,self.registry,material,skill_level=skill_level,
                                           work_bonus=work_bonus,preference=preference,state=self.state)
        else:
            for base, qty in recipe.outputs.items():
                iid = arrows.product(base, preference)
                item = self.registry.items[iid]
                data["outputs"].append({"id":iid,"name":item.name,"qty":qty,"quality":None,
                                        "benefits":[],"material":item.material})
        return data

    def _discovery_requirements(self, recipe) -> set[str]:
        return set(self.discovery_signature(recipe))

    def discovery_requirements(self, recipe) -> set[str]:
        """Return the material clues for a recipe without changing discovery state."""
        return set(self._discovery_requirements(recipe))

    def _discovery_mode(self, recipe) -> str:
        if recipe.discovery_mode:
            return recipe.discovery_mode
        if recipe.knowledge:
            return 'knowledge'
        req=self._discovery_requirements(recipe)
        return 'auto' if len(req)<=1 else 'experiment'

    def sync_discoveries(self, inv:Inventory) -> tuple[list[str],list[str]]:
        """Learn carried material types without teaching a recipe.

        New worlds use this discovery layer. Legacy worlds keep the old recipe
        visibility contract until explicitly migrated, preserving old saves.
        """
        if not self.state.player_crafting_discovery_enabled:
            return [],[]
        known_items=set(self.state.player_discovered_items)
        new_items=[]
        for iid,n in sorted(inv.items.items()):
            if n>0 and iid in self.registry.items and iid not in known_items:
                known_items.add(iid);new_items.append(iid)
        if new_items:self.state.player_discovered_items=sorted(known_items)
        # Handling an item reveals its identity, not a predetermined recipe.
        # Previously learned recipes remain recorded on existing saves.
        return new_items,[]

    def discovery_pools(self, item_ids, *, learned_uses=None):
        """Group trial clues, or production inputs of explicitly learned recipes.

        Discard this index with the projection. Even a same-size registry
        replacement or a change to an item's tags is visible on the next read.
        """
        clues = defaultdict(set)
        for iid in item_ids:
            item = self.registry.items.get(iid)
            if item is not None:
                clues[iid].add(iid)
                for tag in item.tags:
                    clues["tag:" + tag].add(iid)
        pools = {}
        if clues:
            for recipe in sorted(self.registry.recipes.values(), key=lambda r: r.id):
                matches = set()
                if learned_uses is None:
                    tokens = self.discovery_signature(recipe)
                elif recipe.id in learned_uses:
                    tokens = (*recipe.inputs, *recipe.catalysts, *('tag:' + t for t in recipe.input_tags))
                else:
                    continue
                for token in tokens:
                    matches.update(clues.get(token, ()))
                # Repeated clues and overlapping tags still identify one use.
                for iid in sorted(matches):
                    pools.setdefault(iid, []).append(recipe)
        return pools

    def recipe_pool_for_item(self, item_id: str):
        """Single-item counterpart to the carried pack query."""
        return self.discovery_pools((item_id,)).get(item_id, [])

    def _experiment_matches(self, items, station_id, *, notes=False):
        """One eligibility check for committed outcomes and read-only clues."""
        known = set(self.state.player_discovered_recipes)
        hinted = {h.get("recipe_id"): h.get("station_id") for h in self.state.player_crafting_hints}
        for r in self.registry.recipes.values():
            # Keep legacy learned IDs valid without teaching two identical patterns.
            if r.id in POT_RECIPES and r.id not in known and known.intersection(POT_RECIPES):
                continue
            if station_id and r.station != station_id:
                continue
            if r.id in known:
                if notes and self.discovery_matches(r, items):
                    yield "known", r
                continue
            if r.knowledge and r.knowledge not in self.state.player_knowledge:
                continue
            if not station_id and r.id in hinted:
                if notes and hinted[r.id] == r.station and self.discovery_matches(r, items):
                    yield "hint", r
                continue
            signature = self.discovery_signature(r)
            if not len(items) <= len(signature) <= 5:
                continue
            if signature_matches(signature, items, self.registry, partial=notes):
                yield ("ready" if len(items) == len(signature) else "partial"), r

    def _valid_samples(self, items, inv):
        return (1 <= len(items) <= 5 and
                all(i in self.registry.items and inv.count(i) >= n for i, n in Counter(items).items()))

    def nearby_experiment_site(self, items, inv, nearby):
        """Resolve staged samples against reachable benches, including previous clues."""
        if not nearby or not self._valid_samples(items, inv):
            return ''
        for sid in sorted(nearby):
            if next(self._experiment_matches(items, sid), None):
                return sid
        return ''

    def pot_candidates(self, items: tuple[str, ...], inv: Inventory, station_id: str = ""):
        """Read-only recipes that could result from the placed quantities."""
        if not self.state.player_crafting_discovery_enabled or not self._valid_samples(items, inv):
            return []
        return sorted((r for _, r in self._experiment_matches(items, station_id)), key=lambda r: r.id)

    def experiment_status(self, items, inv: Inventory, station_id: str = "") -> dict:
        """Describe a trial without exposing any unearned process, station or ingredient."""
        result = dict(state="empty", candidates=0, known_exact=[], hint_station="")
        if not self.state.player_crafting_discovery_enabled:
            result["state"] = "legacy"
        elif items and not self._valid_samples(items, inv):
            result["state"] = "invalid"
        elif items:
            partial = False
            for kind, recipe in self._experiment_matches(items, station_id, notes=True):
                if kind == "ready":
                    result["candidates"] += 1
                elif kind == "known":
                    result["known_exact"].append(recipe.name)
                elif kind == "hint":
                    result["hint_station"] = recipe.station
                else:
                    partial = True
            # Two recipes can share a signature. A learned one never blocks
            # trying another, and a candidate could yield only a field clue.
            if result["candidates"]:
                result["state"] = "ready"
            elif result["hint_station"]:
                result["state"] = "hint"
            elif result["known_exact"]:
                result["state"] = "known"
            elif partial:
                result["state"] = "partial"
            else:
                result["state"] = "none"
        return result

    def combine_in_pot(self,items:tuple[str,...],inv:Inventory,world_seed:bytes,minute:int=0,station_id:str="",*,received=None) -> tuple[bool,str,int]:
        """Study a sample without consuming stock. Production goes through normal crafting."""
        if not self.state.player_crafting_discovery_enabled:
            return False,'This world uses the legacy crafting catalog.',5
        if not self._valid_samples(items, inv):
            return False,'Place 1–5 items you actually carry in the experiment grid.',5
        candidates=self.pot_candidates(items,inv,station_id=station_id)
        candidates=distinct_patterns(candidates,{r.id for r in candidates})
        if not candidates:
            return False,'These materials reveal no new recipe in this discovery tab.',3
        # A sample studied in the field can point to several workshops.
        # A workshop process is learned only at its actual station.
        ready=[r for r in candidates if not r.station or r.station==station_id]
        attempt=max(0,int(self.state.player_crafting_experiments))
        pool=ready or candidates
        choice=hash_u64(world_seed,'crafting.discovery_pot.v1',attempt,*sorted(items))%len(pool)
        recipe=pool[choice]
        clues=[]
        if len(items)==1:
            clues=[r for r in candidates if r.station and r.station!=station_id]
        elif not ready:
            clues=[recipe]
        for clue in clues:
            self.state.player_crafting_hints.append(dict(recipe_id=clue.id,station_id=clue.station,item_id=items[0]))
        if clues:self.state.player_crafting_hints=self.state.player_crafting_hints[-200:]
        if not ready:
            station=self.registry.structures.get(recipe.station)
            name=station.name if station else recipe.station.split(':')[-1].replace('_',' ').title()
            self.state.player_crafting_experiments=attempt+1
            return True,f'I could probably make something with this at a {name}. Hint added to known hints.',3
        learned={r.id for r in ready} if len(items)==1 else {recipe.id}
        self._record_recipes(learned)
        self.state.player_crafting_experiments=attempt+1
        entry={"recipe_id":recipe.id,"minute":int(minute),"ingredients":list(items)}
        if len(learned)>1:
            entry["also_learned"]=sorted(learned-{recipe.id})
        self.state.player_crafting_log.append(entry)
        self.state.player_crafting_log=self.state.player_crafting_log[-80:]
        self.sync_discoveries(inv)
        name = recipe.name if len(learned)==1 else f'{len(learned)} recipes'
        return True, f'Idea to craft {name}. Check Recipes for materials. Samples kept.', max(10,9+recipe.difficulty*3)

    def record_recipe(self, recipe_id):
        self._record_recipes({recipe_id})

    def _record_recipes(self, learned):
        self.state.player_discovered_recipes=sorted(set(self.state.player_discovered_recipes)|learned)
        self.state.player_unseen_recipes=sorted(set(self.state.player_unseen_recipes)|learned)

    def recipe_is_discovered(self, recipe_id:str) -> bool:
        if not self.state.player_crafting_discovery_enabled:return True
        return recipe_id in set(self.state.player_discovered_recipes)

    def discovered_recipes(self, inv:Inventory|None=None):
        known = (set(self.state.player_discovered_recipes) if self.state.player_crafting_discovery_enabled
                 else self.registry.recipes.keys())
        return distinct_patterns((r for r in self.registry.recipes.values() if r.id in known),known)

    def researchable_recipes(self, inv:Inventory|None=None):
        # Legacy caller compatibility: the pot owns discovery choice and must
        # not reveal a named list of experiments before a combination is made.
        return []

    def experiment(self, recipe_id:str, inv:Inventory) -> tuple[bool,str,int]:
        return False,'Combine carried materials in the experiment grid to learn recipes.',5

    def discovery_tree_rows(self, inv:Inventory|None=None) -> list[tuple[str,str,str]]:
        """Return stable (recipe,status,parents) rows for graphical/terminal UIs."""
        discovered=set(self.state.player_discovered_recipes);known_items=set(self.state.player_discovered_items)
        output_to_recipes={}
        for r in self.discovered_recipes(inv):
            for iid in r.outputs:output_to_recipes.setdefault(iid,[]).append(r.id)
        rows=[]
        for r in sorted(self.registry.recipes.values(),key=lambda q:(q.category,q.name)):
            if not self.state.player_crafting_discovery_enabled:status='known'
            elif r.id in discovered:status='known'
            elif r.knowledge and r.knowledge not in self.state.player_knowledge:status='knowledge'
            else:
                missing=any(not any(token_matches(token,iid,self.registry) for iid in known_items) for token in self.discovery_signature(r))
                status='materials' if missing else 'locked'
            parents=sorted({pid for iid in output_to_recipes if self.recipe_uses_item(r,iid) for pid in output_to_recipes[iid] if pid!=r.id})
            rows.append((r.id,status,', '.join(parents[:3])))
        return rows
    def _best_quality(self,inv:Inventory,key:str)->int:
        from .gear_slots import held_quality
        return held_quality(self.state, inv, self.registry, key)
    def missing_requirements(self,recipe_id:str,inv:Inventory,nearby_structures:set[str],*,preference="auto",
                             batches=1, known=None, tool_cache=None)->list[str]:
        """Use optional known IDs and tool qualities only within one UI projection."""
        r=self.registry.recipes.get(recipe_id);out=[]
        if not r:return ["unknown recipe"]
        if recipe_id in POT_RECIPES and getattr(self.state,"unfired_vessel",None):
            return ["Fire the previous vessel in a kiln first."]
        if preference not in variants.PRIORITIES and preference not in variants.options(r,self.registry):
            return ["Invalid material for this pattern."]
        job=getattr(self.state,"player_unfinished_crafts",{}).get(recipe_id)
        if job:
            from .craft_projects import resume_blocker
            reason=resume_blocker(self,recipe_id,job,inv,nearby_structures)
            return [reason] if reason else []
        from .smithing import manual
        if reason:=manual(self.state,r,preference):
            return [reason]
        try:r=batch_recipe(r,batches)
        except ValueError as error:return [str(error)]
        if known is None:
            known = self.state.player_discovered_recipes
        if self.state.player_crafting_discovery_enabled and recipe_id not in known:
            out.append("recipe not yet discovered")
        if r.knowledge and r.knowledge not in self.state.player_knowledge:out.append(f"knowledge: {r.knowledge}")
        r=self.player_order(r,inv)
        if r.station and r.station not in nearby_structures:out.append(f"station: {self.registry.structures[r.station].name}")
        for row in self.ingredient_rows(r,inv,preference=preference,include_options=False):
            if row["have"]<row["need"]:out.append(f'{row["name"]} {row["have"]}/{row["need"]}')
        for iid,n in r.catalysts.items():
            if inv.count(iid)<n:out.append(f"{self.registry.items[iid].name} catalyst {inv.count(iid)}/{n}")
        for q,need in r.tool_qualities.items():
            if tool_cache is None:
                have = self._best_quality(inv, q)
            else:
                if q not in tool_cache:
                    tool_cache[q] = self._best_quality(inv, q)
                have = tool_cache[q]
            if have<need:out.append(f"Equipped {q} quality {have}/{need}")
        if self.metallurgy:
            ok,reason=self.metallurgy.can_process(r,inv,'player')
            if not ok:out.append(reason)
        return out

    def can_craft(self,recipe_id:str,inv:Inventory,nearby_structures:set[str],*,preference="auto")->tuple[bool,str]:
        r=self.registry.recipes.get(recipe_id)
        if not r:return False,"Unknown recipe."
        from .smithing import manual
        if reason:=manual(self.state,r,preference):
            return False,reason
        if preference not in variants.PRIORITIES and preference not in variants.options(r,self.registry):
            return False,"Invalid material for this pattern."
        if not self.recipe_is_discovered(recipe_id):return False,"You have not discovered that recipe yet."
        if r.knowledge and r.knowledge not in self.state.player_knowledge:return False,f"You lack knowledge: {r.knowledge}."
        r=self.player_order(r,inv)
        if r.station and r.station not in nearby_structures:return False,f"Requires {self.registry.structures[r.station].name}."
        if self.resolve_inputs(r,inv,preference=preference) is None:return False,"You lack the required materials or reserved catalyst quantities."
        for quality,need in r.tool_qualities.items():
            have=self._best_quality(inv,quality)
            if have<int(need):return False,f"Requires {quality} quality {need}; equipped tool provides {have}."
        if any(inv.count(iid)<n for iid,n in r.catalysts.items()):return False,"You lack a required catalyst."
        if self.metallurgy:
            ok,why=self.metallurgy.can_process(r,inv,"player")
            if not ok:return False,why
        return True,""

    def craft(self,recipe_id:str,inv:Inventory,nearby_structures:set[str],minute:int=0,creator:str="player",skill_level:int=0,work_bonus:int=0,*,preference:str="auto",batches=1,reserve_minutes=0)->tuple[bool,str,int]:
        if creator == "player" and recipe_id in POT_RECIPES:
            return False, MANUAL, 0
        if preference not in variants.PREFERENCES:return False,"Choose a valid material preference.",0
        ok,why=self.can_craft(recipe_id,inv,nearby_structures,preference=preference)
        if not ok:return False,why,0
        try:r=batch_recipe(self.registry.recipes[recipe_id],batches)
        except ValueError as error:return False,str(error),0
        preview=self.preview(r,inv,preference=preference,skill_level=skill_level,work_bonus=work_bonus)
        costs=preview['consumed']
        if costs is None:return False,"Not enough materials for the full order.",0
        if reserve_minutes:
            from .craft_projects import reserve
            return reserve(self,r.id,inv,costs,reserve_minutes,minute,preference=preference,
                           batches=batches,skill=skill_level,bonus=work_bonus)
        if not inv.consume(costs):return False,"Materials changed before crafting.",0
        return self._produce(r,inv,minute,creator,skill_level,work_bonus,batches,preview,creator)

    def finish_project(self,name,inv,minute,*,received=None):
        from .craft_projects import owner
        if name in POT_RECIPES:
            return False, MANUAL, 0
        job=self.state.player_unfinished_crafts.get(name)
        if not job or job["spent"]<job["total"]:
            return False,"That order is not finished.",0
        if job["choices"]:
            design=self.registry.designs[name[7:]]
            outcome=self._assemble(design,job["choices"],inv,minute,"player",owner(name),received=received)
        else:
            recipe=batch_recipe(self.registry.recipes[name],job["batches"])
            preview=self._grade(recipe,job["inputs"],job["preference"],job["skill"],job["bonus"],owner(name))
            outcome=self._produce(recipe,inv,minute,"player",job["skill"],job["bonus"],job["batches"],preview,owner(name),received=received)
        if outcome[0]:
            del self.state.player_unfinished_crafts[name]
        return outcome

    def _produce(self,r,inv,minute,creator,skill_level,work_bonus,batches,preview,source,*,received=None):
        from .gear_traits import is_gear
        recipe_id=r.id
        costs=preview["consumed"]
        # Browsing is observational. Retire the new-technique marker on actual use.
        if creator == 'player' and recipe_id in self.state.player_unseen_recipes:
            self.state.player_unseen_recipes.remove(recipe_id)
        from worldseed.systems.crafting_quality import retire_consumed_artifacts
        from . import meal_quality, ore_quality
        feed = ore_quality.feed_grade(self.state, source, costs)
        retire_consumed_artifacts(self.state,self.registry,costs,minute=minute,
                                  reason=f'Used in {r.name}',owner=source,artifact_uids=preview.get('artifact_uids',()))
        meta=self.metallurgy.apply(r,creator,minute,consumed_inputs=costs,source_owner=source,
                                   ore_grade=feed) if self.metallurgy else None
        made=[]
        # Stackable ammunition carries its finish in the quoted output ID.
        for output in preview['outputs']:
            iid, n = output['id'], output['qty']
            first = len(made)
            inv.add(iid,n)
            if feed is not None and iid in ore_quality.REFINED:
                meal_quality.mark(self.state, creator, iid, n, feed)
            if creator == "player" and iid in self.registry.items and self.registry.items[iid].nutrition > 0:
                from .meal_quality import mark, player_grade
                from .pottery import rank
                mark(self.state, creator, iid, n, min(100,player_grade(skill_level, len(costs), work_bonus)+3*rank(self.state,iid)))
            if self.artifact_system and (r.material_quality or is_gear(self.registry.items[iid])):
                components={'body':{'material':output['material'],'quality':output['quality'],'condition':100},
                            'crafting':{'quality_version':1,'recipe_id':r.id,'material_quality':preview['material_quality'],
                                        'source':preview['source'],'ingredients':preview['ingredients']}}
                notes=meta.notes if meta and preview['preference']!='wood' else None
                for _ in range(n):
                    made.append(self.artifact_system.create(
                        iid,creator,minute,quality_hint=output['quality'],material_override=output['material'],
                        components_override=components,process_notes=notes,
                        origin="craft" if creator=="player" and is_gear(self.registry.items[iid]) else ""))
            if creator == "player":
                from .pottery import record
                record(self.state,iid,batches)
            if received:
                received(iid, n, made[first:])
        self.sync_discoveries(inv)
        minutes=recipe_minutes(r,skill_level,work_bonus)*batches
        if len(made)==1 and len(r.outputs)==1 and "gear" in made[0].components:
            piece=made[0]
            rarity=piece.components["gear"]["rarity"]
            return True,craft_notice(piece) or f"You made {piece.name} ({rarity}, quality {piece.quality}/100).",minutes
        names = [piece.name for piece in made if not craft_notice(piece)]
        suffix=(" Artifact: "+", ".join(names)) if names else ""
        metal=(f" Metal quality {meta.quality_hint}." if meta and meta.quality_hint is not None else "")
        result=', '.join(f"{row['name']} ×{row['qty']}" for row in preview['outputs'])
        lines=[f"You complete {r.name}. Made {result}."+metal+suffix]
        lines.extend(notice for piece in made if (notice := craft_notice(piece)))
        return True,"\n".join(lines),minutes

    def can_craft_design(self,design_id:str,choices:dict[str,str],inv:Inventory,nearby_structures:set[str],*,creator="player")->tuple[bool,str]:
        d=self.registry.designs.get(design_id)
        if not d:return False,"Unknown component design."
        if d.knowledge and d.knowledge not in self.state.player_knowledge:return False,f"You lack knowledge: {d.knowledge}."
        if creator=="player" and self.state.player_crafting_discovery_enabled and d.station=="core:forge":
            from .smith_patterns import METALS
            primary = d.components[d.primary_component].get(choices.get(d.primary_component), {})
            if primary.get("material") in METALS:
                return False,"Heat the stock in a furnace and choose this modular design at an anvil."
        if d.station and d.station not in nearby_structures:return False,f"Requires {self.registry.structures[d.station].name}."
        costs={}
        for slot,options in d.components.items():
            choice=choices.get(slot)
            if choice not in options:return False,f"Choose a valid material for {slot}."
            costs[choice]=costs.get(choice,0)+int(options[choice]['qty'])
        if not inv.has(costs):return False,"You lack the selected component materials."
        return True,""

    def craft_design(self,design_id:str,choices:dict[str,str],inv:Inventory,nearby_structures:set[str],minute:int=0,creator:str='player',*,reserve_minutes=0)->tuple[bool,str,int]:
        ok,why=self.can_craft_design(design_id,choices,inv,nearby_structures,creator=creator)
        if not ok:return False,why,0
        d=self.registry.designs[design_id]
        if set(choices)!=set(d.components):
            return False,"Choose exactly one material per component.",0
        if reserve_minutes:
            from .craft_projects import reserve
            costs={}
            for slot,choice in choices.items():
                costs[choice]=costs.get(choice,0)+int(d.components[slot][choice]["qty"])
            return reserve(self,"design:"+design_id,inv,costs,reserve_minutes,minute,choices=choices)
        return self._assemble(d,choices,inv,minute,creator,creator)

    def _assemble(self,d,choices,inv,minute,creator,source,*,received=None):
        costs={};components={};quality_rows=[]
        # Determine metadata before consuming the stack counts; metal metadata consumption mirrors each selected unit.
        for slot,choice in choices.items():
            meta=d.components[slot][choice];qty=int(meta['qty']);costs[choice]=costs.get(choice,0)+qty
            if self.metallurgy:
                qmeta=self.metallurgy.consume_component_input(choice,source)
                q=qmeta.quality_hint or 50;material=qmeta.material or meta['material'];notes=list(qmeta.notes or [])
                # Additional identical units are commodity mass rather than separately treated batches.
                for _ in range(max(0,qty-1)):
                    if choice in self.metallurgy.METAL_ITEMS:self.metallurgy.consume_component_input(choice,source)
            else:q=50;material=meta['material'];notes=[]
            mat=self.registry.materials.get(material);property_q=(mat.hardness+mat.toughness+(mat.edge if slot in ('blade','head') else 0))//(3 if slot in ('blade','head') else 2) if mat else 50
            q=max(15,min(100,(q+property_q)//2));components[slot]={'input_item':choice,'material':material,'quality':q,'condition':100,'notes':notes};quality_rows.append((q,2 if slot==d.primary_component else 1))
        if source==creator:
            inv.consume(costs)
        from worldseed.systems.crafting_quality import retire_consumed_artifacts
        retire_consumed_artifacts(self.state,self.registry,costs,minute=minute,owner=source,reason=f'Used in {d.name}')
        inv.add(d.output_item,1)
        quality=sum(q*w for q,w in quality_rows)//max(1,sum(w for _,w in quality_rows));primary=components[d.primary_component]['material']
        if creator == "player":
            from .pottery import rank, record
            quality = min(100,quality+3*rank(self.state,d.output_item))
            record(self.state,d.output_item)
        components["crafting"]={"quality_version":1,"material_quality":quality,"recipe_id":d.id}
        art=self.artifact_system.create(d.output_item,creator,minute,quality_hint=quality,material_override=primary,
                                        process_notes=['component-built'],components_override=components,
                                        origin="craft" if creator=="player" else "") if self.artifact_system else None
        if received:
            received(d.output_item, 1, [art] if art else ())
        message = f"You assemble {d.name} from selected components."
        if art:
            message = craft_notice(art) or message + f" {art.name}, quality {quality}."
        return True,message,assembly_minutes(d.minutes)

    def learn(self,fact:str)->None:
        if fact not in self.state.player_knowledge:self.state.player_knowledge.append(fact)
