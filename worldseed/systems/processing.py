from __future__ import annotations
from worldseed.systems.workshops import station_type
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.systems.state import LivingWorldState, CarcassState, ProcessingJobState, GroundPile, pos_key
from worldseed.systems.fieldcraft import SKINS, body_mass, joint_cuts, carry_limit_kg
from . import wild_perks
from .field_traits import ranks, reduce_time
from .artifacts import recover_embedded

class ProcessingSystem:
    def __init__(self,state:LivingWorldState,registry:ContentRegistry,building,seed:bytes=b""):
        self.state=state;self.registry=registry;self.building=building;self.seed=seed or b"WORLDSEED-processing"

    def nearby_carcasses(self,pos:WorldPos,radius:int=1)->list[CarcassState]:
        table=self.state.carcasses
        nearby=(table.near_rect(pos.x-radius,pos.y-radius,pos.x+radius,pos.y+radius,pos.z)
                if hasattr(table,'near_rect') else table.values())
        return sorted((c for c in nearby if c.z==pos.z and abs(c.x-pos.x)+abs(c.y-pos.y)<=radius),
                      key=lambda c:(abs(c.x-pos.x)+abs(c.y-pos.y),c.uid))

    def set_down(self,pos:WorldPos):
        c=self.state.carried_carcass
        if c is not None:
            c.x,c.y,c.z=pos.x,pos.y,pos.z
            self.state.carcasses[c.uid]=c
            self.state.carried_carcass=None

    @staticmethod
    def quality_at(c,minute):
        age=max(0,(minute-c.killed_minute)//60)
        return max(0,c.quality-max(0,age-2)*2-max(0,age-24)*3)

    def _tool_quality(self,inv:Inventory,key:str)->int:
        from .gear_slots import held_item, tool_rating
        item = held_item(self.state, inv, self.registry, dressing=True)
        return tool_rating(self.state, self.registry, item, item.quality(key)) if item else 0

    def dressing_quality(self, inv, action, species):
        if action in ('butcher', 'anatomy'):
            return max(self._tool_quality(inv, 'butcher'), self._tool_quality(inv, 'cut'))
        if action == 'debone':
            return self._tool_quality(inv, 'cut')
        if action == 'skin':
            dress = ranks(self.state, 'field_dressing')
            quality = max(self._tool_quality(inv, 'skin'), min(dress('bone'), self._tool_quality(inv, 'cut')))
            skin = next((i for i in SKINS if i in species.carcass), 'core:fresh_hide')
            return max(quality, dress('pluck')) if skin == 'core:drake_feathers' else quality
        return None

    def process_carcass(self,uid:str,action:str,inv:Inventory,hunting_skill:int,minute:int,
                        *,pos:WorldPos|None=None,stations=None,indoors=False,received=None)->tuple[bool,str,int]:
        def collect(iid, count):
            inv.add(iid, count)
            if received:
                received(iid, count)

        dress=ranks(self.state,"field_dressing")
        carve=ranks(self.state,"butchery")
        carried=self.state.carried_carcass
        held=carried is not None and carried.uid==uid
        c=carried if held else self.state.carcasses.get(uid)
        if not c:return False,"That carcass is gone.",0
        if not held and (indoors or (pos and (pos.z!=c.z or abs(pos.x-c.x)+abs(pos.y-c.y)>1))):
            return False,"Move next to the carcass first.",0
        if action=='drop':
            if not held or not pos or indoors:return False,"Set down your load on open ground outside.",0
            self.set_down(pos)
            return True,"You lower the carcass to the ground.",1
        sp=self.registry.species.get(c.species_id)
        if not sp:return False,"Unknown carcass.",0
        if action=='salvage':
            if 'night' not in sp.habitats or c.butchered or not sp.drops:
                return False,"There is nothing left to salvage.",0
            goods={iid:n for iid,n in sp.drops.items() if iid in self.registry.items and n>0}
            if not goods:return False,"There is nothing left to salvage.",0
            from .pack_load import check
            if reason := check(self.state,self.registry,inv,goods):
                return False, reason, 0
            c.butchered=True
            c.processed_by='player'
            for iid,n in goods.items():collect(iid,n)
            contents=', '.join(f"{n} × {self.registry.items[i].name}" for i,n in goods.items())
            return True,f"You recover {contents} from the {sp.name.lower()}.",4
        if 'night' in sp.habitats and action!='recover':
            return False,"These remains yield salvage, not meat.",0
        if action=='carry':
            if carried:return False,"You can shoulder one carcass at a time.",0
            if not pos:return False,"Move next to the carcass first.",0
            if body_mass(c,self.registry)>1000*carry_limit_kg(self.state):
                return False,"Too heavy to shoulder whole. Butcher it here and carry the frame.",0
            from .cargo_state import held as held_cargo, pulling
            if held_cargo(self.state) or pulling(self.state) or self.state.player_equipment.get("offhand"):
                return False,"Free both hands before lifting a carcass.",0
            self.state.carried_carcass=self.state.carcasses.pop(uid)
            return True,f"You shoulder the {sp.name.lower()}. A workbench or butcher table yields finer cuts.",2
        profile=dict(sp.carcass) or {'core:raw_game_meat':max(1,sp.mass_kg//12),'core:fresh_hide':1 if sp.mass_kg>=3 else 0,'core:bone':max(1,sp.mass_kg//25),'core:animal_fat':max(0,sp.mass_kg//30),'core:offal':max(1,sp.mass_kg//35),'core:sinew':1 if sp.mass_kg>=8 else 0}
        # A carcass is a time-sensitive resource. Cooling buys time, but in the current
        # human-scale model exposed carcasses lose usable quality steadily after death.
        effective_quality=self.quality_at(c,minute)
        if effective_quality<=10 and action!='recover':
            return False,f"The {sp.name.lower()} carcass has spoiled beyond safe processing.",0
        if stations is None:
            here=pos or WorldPos(c.x,c.y,c.z)
            stations={key for key in ('core:workbench','core:butcher_table') if self._station(here,key)}
        table_bonus=15 if 'core:butcher_table' in stations else 10 if 'core:workbench' in stations else 0
        if action=='recover':
            if not c.embedded_items:return False,"There are no recoverable projectiles in the carcass.",0
            from .pack_load import check
            if reason := check(self.state, self.registry, inv, c.embedded_items):
                return False, reason, 0
            recovered=dict(c.embedded_items);c.embedded_items.clear()
            recover_embedded(self.state,self.registry,c.source_uid,recovered,received=received)
            for iid,n in recovered.items():
                if iid in self.registry.items and n>0:inv.add(iid,n)
            text=', '.join(f'{n} {self.registry.items[i].name.lower()}' for i,n in recovered.items() if i in self.registry.items) or 'nothing useful'
            return True,f"You extract {text} from the carcass.",max(1,4*(100-5*dress("pull"))//100)
        if action=='anatomy':
            if c.butchered:return False,"The organs have already been removed.",0
            q=self.dressing_quality(inv,action,sp)
            if q<1:return False,"Equip a cutting or butchering tool to harvest organs and anatomical parts.",0
            pending=[dict(p) for p in sp.harvest_parts if str(p.get("name","")) not in c.harvested_parts]
            if not pending:return False,"All recoverable anatomical parts have already been examined.",0
            outputs=[];hunting=max(0,int(hunting_skill))
            for part in pending:
                name=str(part.get("name","part"));iid=str(part.get("item",""));organ=str(part.get("organ",""))
                c.harvested_parts.append(name)
                if iid not in self.registry.items:continue
                rarity=max(0,min(100,int(part.get("rarity",100))))
                roll=int(hash_u64(self.seed,"anatomy-harvest",c.uid,sp.id,name)%100)
                if roll>=min(100,rarity+hunting*2+q*3+wild_perks.extraction(dress,part,table_bonus,rarity)):continue
                damage=max(0,min(100,int(c.organ_damage.get(organ,0)))) if organ else 0
                intact=max(0,100-max(0,damage-3*dress("bruise")))
                mass_g=max(1,round(float(part.get("mass_pct",0.005))*sp.mass_kg*1000))
                item_mass=max(1,self.registry.items[iid].mass_g)
                max_units=max(1,int(part.get("max_units",1)))
                base_units=max(1,min(max_units,max(1,mass_g//item_mass)))
                bonus=2*dress("fine") if mass_g<500 else 2*dress("mass") if mass_g>1000 else 0
                if damage:
                    bonus+=dress("deep")
                grade=min(100,45+min(45,hunting*3+q*5)+intact//10+bonus)
                units=min(mass_g//item_mass,max(0,(base_units*grade+50)//100))
                if damage>=85+dress("bleed") and organ:units=max(0,units//2)
                if units<=0:continue
                collect(iid,units)
                size="tiny" if mass_g<120 else "small" if mass_g<500 else "medium" if mass_g<1800 else "large" if mass_g<5000 else "massive"
                condition="damaged " if damage>=55 else ""
                outputs.append(f"{condition}{size} {name} → {units} {self.registry.items[iid].name.lower()}")
            if not outputs:return True,f"You examine the {sp.name.lower()}'s anatomy, but no additional parts are usable.",reduce_time(max(8,24-hunting-q),dress("inspect"))
            return True,"You harvest "+("; ".join(outputs))+".",reduce_time(max(10,32-hunting-q*2),dress("inspect"))
        if action=='skin':
            if c.skinned:return False,"The carcass has already been skinned.",0
            q=self.dressing_quality(inv,action,sp)
            skin=next((i for i in SKINS if i in profile),'core:fresh_hide')
            if q<1:return False,"Equip a sharp skinning tool.",0
            c.skinned=True;c.processed_by='player';base=profile.get(skin,0)
            salvage=7*dress("torn")+(5*dress("pelt") if skin.endswith("_pelt") else 0)
            if c.hide_ruined and hash_u64(self.seed,"dress.patch.v1",uid)%100 >= min(95,salvage):
                base=max(0,base//2)
            bonus=wild_perks.skin_bonus(dress,skin,minute-c.killed_minute,table_bonus)
            yield_n=max(0,(base*(60+min(40,effective_quality//3+hunting_skill*2+q*4+table_bonus+bonus))+50)//100)
            if yield_n:collect(skin,yield_n)
            verb="pluck" if skin=="core:drake_feathers" else "skin"
            return True,f"You {verb} the {sp.name.lower()} and recover {yield_n} {self.registry.items[skin].name.lower()}." if yield_n else f"No usable covering remains on the {sp.name.lower()}.",reduce_time(max(12,35-hunting_skill-q*2-table_bonus//3),dress("skin"))
        if action=='butcher':
            if c.butchered:return False,"The carcass has already been butchered.",0
            q=self.dressing_quality(inv,action,sp)
            if q<1:return False,"Equip a cutting or butchering tool.",0
            if not c.skinned and hash_u64(self.seed,"butchery.open.v1",uid)%100 >= 7*carve("order"):
                c.hide_ruined=True
            c.butchered=True;c.processed_by='player';outputs={}
            bonus=wild_perks.cut_quality(carve,sp,c,self._tool_quality(inv,"butcher"),effective_quality,table_bonus)
            quality=max(20,min(120,effective_quality+hunting_skill*2+q*4+(table_bonus or carve("field"))+bonus))
            for iid,n in profile.items():
                if iid in SKINS or iid in ('core:bone','core:sinew'):continue
                if iid=='core:offal' and c.harvested_parts:continue
                got=min(n,max(0,(n*(quality+wild_perks.cut_yield(carve,iid))+50)//100))
                if got:outputs[iid]=got
            joint_cuts(outputs,quality,table_bonus,carve)
            for iid,n in outputs.items():collect(iid,n)
            text=', '.join(f'{n} {self.registry.items[i].name.lower()}' for i,n in outputs.items()) or 'little usable meat'
            return True,f"You butcher the {sp.name.lower()} and recover {text}." + (" Working before skinning damages the hide." if c.hide_ruined and not c.skinned else ""),reduce_time(max(18,55-hunting_skill*2-q*2-table_bonus//2),carve("portion"))
        if action=='debone':
            if c.deboned:return False,"The carcass has already been deboned.",0
            if not c.butchered:return False,"Butcher the carcass before deboning it.",0
            q=self.dressing_quality(inv,action,sp)
            if q<1:return False,"Equip a cutting tool to debone the carcass.",0
            c.deboned=True;outs={}
            for iid,n in list(c.embedded_items.items()):
                if iid in self.registry.items and n>0:inv.add(iid,n);outs[iid]=outs.get(iid,0)+n
            recover_embedded(self.state,self.registry,c.source_uid,c.embedded_items,received=received)
            c.embedded_items.clear()
            for iid in ('core:bone','core:sinew'):
                n=profile.get(iid,0)
                marrow = (table_bonus and sp.mass_kg*2>=16-carve("light")) or (carve("split") and sp.mass_kg>=20-carve("split"))
                if iid=='core:bone' and n and marrow:
                    count=min(n,1+int(hash_u64(self.seed,"butchery.marrow.v1",uid)%100<5*carve("marrow")))
                    collect('core:marrow_bone',count);outs['core:marrow_bone']=count;n-=count
                if n:collect(iid,n);outs[iid]=n
            if held:self.state.carried_carcass=None
            else:self.state.carcasses.pop(uid,None)
            return True,"You debone the remaining carcass: "+(', '.join(f'{n} {self.registry.items[i].name.lower()}' for i,n in outs.items()) or 'little remains')+'.',reduce_time(max(10,30-hunting_skill-q),carve("frame")+(carve("rack") if table_bonus else 0))
        return False,"Unknown carcass process.",0

    def _station(self,pos:WorldPos,structure_id:str,exclude=()):
        # Match the same two-tile square used by BuildingSystem.nearby_station_ids.
        rows=[s for dx in range(-2,3) for dy in range(-2,3)
              if (key:=pos_key(pos.x+dx,pos.y+dy,pos.z)) not in exclude
              and (s:=self.state.structures.get(key))
              and station_type(s.structure_id)==structure_id and s.condition>0]
        return min(rows,key=lambda s:abs(s.x-pos.x)+abs(s.y-pos.y),default=None)

    def _spec(self,process_id):
        # RC7 commands and jobs use unqualified IDs.
        return self.registry.preservation.get(process_id if ':' in process_id else 'core:'+process_id)

    def start_job(self,process_id:str,pos:WorldPos,inv:Inventory,minute:int)->tuple[bool,str,int]:
        spec=self._spec(process_id)
        if not spec:return False,"Unknown processing job.",0
        busy={j.station_key for j in self.state.processing_jobs.values() if j.status=='working'}
        station=self._station(pos,spec.station,busy)
        if not station:
            name=self.registry.structures[spec.station].name.lower()
            return False,f"You need an idle {name} within two tiles.",0
        if self.building and self.building.damped_station(station):return False,"The fire has gone out.",0
        if station.fuel_until is not None and station.fuel_until < minute+spec.minutes:
            return False,f"Add wood first. This batch needs {spec.minutes} minutes of fire.",0
        if not inv.has(spec.inputs):return False,"You lack the materials for that process.",0
        inv.consume(spec.inputs)
        from .meal_quality import move
        move(self.state, spec.inputs, "player")
        uid=self.state.uid('job')
        key=pos_key(station.x,station.y,station.z)
        self.state.processing_jobs[uid]=ProcessingJobState(uid,spec.id,key,'player',minute,minute+spec.minutes,
            dict(spec.inputs),dict(spec.outputs),'working',spec.note)
        return True,f"You set the {self.registry.structures[spec.station].name.lower()} to work. {spec.note.capitalize()}.",10

    def decay(self,minute:int):
        for uid,c in list(self.state.carcasses.items()):
            sp=self.registry.species.get(c.species_id)
            lifetime=24*60 if sp and 'night' in sp.habitats else 48*60
            if minute-c.killed_minute<lifetime:continue
            if c.embedded_items:
                key=pos_key(c.x,c.y,c.z)
                pile=self.state.ground_piles.setdefault(key,GroundPile(c.x,c.y,c.z,{}))
                for iid,n in c.embedded_items.items():pile.items[iid]=pile.items.get(iid,0)+n
                recover_embedded(self.state,self.registry,c.source_uid,c.embedded_items,'ground:'+key)
            del self.state.carcasses[uid]

    def complete_due(self,minute:int)->list[str]:
        messages=[]
        for uid,job in list(self.state.processing_jobs.items()):
            if job.status!='working' or minute<job.complete_minute:continue
            try:x,y,z=(int(v) for v in job.station_key.split(','))
            except Exception:x=y=z=0
            pile=self.state.ground_piles.setdefault(job.station_key,GroundPile(x,y,z,{}))
            station=self.state.structures.get(job.station_key)
            spec=self._spec(job.process_id)
            usable=station and station.condition>0 and spec and station_type(station.structure_id)==spec.station
            # The batch owns the original inputs until completion. A missing
            # fixture or a removed mod returns those inputs at the worksite.
            goods=job.outputs if usable else job.inputs
            for iid,n in goods.items():pile.items[iid]=pile.items.get(iid,0)+n
            job.status='complete'
            messages.append(f"{spec.name} finished. Collect the batch at ({x}, {y})." if usable
                            else f"Station missing. Recover the unfinished batch at ({x}, {y}).")
        # keep a small ledger of finished jobs instead of unbounded records
        done=[u for u,j in self.state.processing_jobs.items() if j.status=='complete']
        for u in done[:-30]:self.state.processing_jobs.pop(u,None)
        return messages
