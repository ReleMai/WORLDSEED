from __future__ import annotations
from collections import OrderedDict
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.systems.state import LivingWorldState, FireCell, FluidCell, DiseaseState, pos_key
from worldseed.systems.history import HistorySystem
from worldseed.world.lighting import LightingSystem
from worldseed.systems.weather_exposure import precipitation_blocked, fire_spread_chance, surface_conditions

Q=65535

class WeatherSystem:
    """Legacy-compatible weather plus v8 climate-driven moving fronts."""

    MAX_CACHED_SAMPLES = 512
    FRONT_SLOTS = 6

    def __init__(self,seed:bytes,generator=None):
        self.seed=seed;self.generator=generator
        # Cache values contain only immutable scalars, never caller-owned dicts.
        # Per-instance storage cannot retain worlds through a global method LRU.
        self._sample_cache=OrderedDict()
        self._sample_context=None

    def _legacy_at(self,minute:int,x:int,y:int)->dict:
        day=minute//1440;cellx=x//128;celly=y//128;rng=PCG32(derive_seed(self.seed,"weather",day,cellx,celly))
        kinds=["clear","clear","cloudy","rain","rain","wind","storm","fog"]
        kind=rng.choice(kinds);temp_delta={"clear":5,"cloudy":0,"rain":-4,"wind":-2,"storm":-6,"fog":-3}[kind]
        wind=rng.randbelow(5);rain=0 if kind not in ("rain","storm") else 3+rng.randbelow(7)
        return {"kind":kind,"temp_delta":temp_delta,"wind":wind,"rain":rain,"visibility":4 if kind=="fog" else 6 if kind=="storm" else 8,
                "cloud_cover":65 if kind=="cloudy" else 85 if kind in ("rain","storm") else 45 if kind=="fog" else 15,
                "storm_intensity":80 if kind=="storm" else 0,"humidity":75 if kind in ("rain","storm","fog") else 45,
                "wetness":min(100,rain*10),"fog":75 if kind=="fog" else 0,"wind_dx":0,"wind_dy":0,"wind_speed":wind*20}

    def _v8_slot(self,slot:int,x:int,y:int,climate)->dict:
        # A front lasts twelve game hours. Sample advection at its beginning,
        # otherwise a weather-cell boundary could reroll rain within the front.
        front,phase=divmod(max(0,int(slot)),self.FRONT_SLOTS)
        front_start=front*self.FRONT_SLOTS
        advx=int(x)-(int(climate.prevailing_wind_dx)*front_start)//24
        advy=int(y)-(int(climate.prevailing_wind_dy)*front_start)//24
        token=hash_u64(self.seed,"weather-v8-dev65-front",front,advx//256,advy//256)
        precip=max(0,min(100,int(climate.precipitation_potential)*100//Q))
        humidity=max(0,min(100,int(climate.humidity)*100//Q))
        wind_strength=max(0,min(100,int(climate.wind_strength)*100//Q))
        # Physical climate drives incidence; most fronts remain dry even in
        # humid climates, with cloudy dry periods between rain systems.
        rain_chance=max(2,min(36,(precip*36+humidity*10)//100-14))
        wet_front=token%100<rain_chance
        cloud=max(6,min(95,(humidity*2+precip)//4+int((token>>13)%37)-18))
        if wet_front:cloud=max(cloud,72+int((token>>23)%19))
        rain=0
        if wet_front:
            envelope=(1,2,3,3,2,1)[phase]
            severity=1+precip//23+int((token>>29)%3)
            rain=min(10,max(1,severity*envelope//3))
        storm=0
        if wet_front and rain>=5 and int((token>>35)%100)<10+precip//15:
            storm=min(95,max(24,(rain-4)*16+int((token>>42)%20)))
        wind_speed=max(5,min(100,wind_strength+int((token>>48)%21)-10+(12 if storm else 0)))
        fog=0
        if not wet_front and humidity>=76 and wind_speed<42 and int((token>>8)%100)<humidity-55:
            fog=max(15,min(85,humidity-8))
        if storm>0:kind="storm"
        elif rain>0:kind="rain"
        elif fog>0:kind="fog"
        elif cloud>=58:kind="cloudy"
        elif wind_speed>=62:kind="wind"
        else:kind="clear"
        temp_delta=2 if kind=="clear" else 0 if kind=="cloudy" else -3 if kind=="rain" else -6 if kind=="storm" else -2
        visibility=4 if fog>=55 else 5 if storm>=55 else 6 if rain>=6 else 8
        return {"kind":kind,"temp_delta":temp_delta,"wind":wind_speed//20,"rain":rain,"visibility":visibility,
                "cloud_cover":cloud,"storm_intensity":storm,"humidity":humidity,"fog":fog,
                "wind_dx":int(climate.prevailing_wind_dx),"wind_dy":int(climate.prevailing_wind_dy),"wind_speed":wind_speed}

    def at(self,minute:int,x:int,y:int)->dict:
        generator=self.generator
        climate_getter=getattr(generator,"climate_at",None) if generator is not None else None
        if generator is None or int(getattr(generator,"version",0))<8 or not callable(climate_getter):
            return self._legacy_at(minute,x,y)
        context=(self.seed,id(generator),int(generator.version))
        if context!=self._sample_context:
            self._sample_cache.clear()
            self._sample_context=context
        slot=max(0,int(minute))//120
        x,y=int(x),int(y)
        key=(slot,x,y)
        cached=self._sample_cache.get(key)
        if cached is not None:
            self._sample_cache.move_to_end(key)
            return dict(cached)
        climate=climate_getter(WorldPos(x,y,0))
        if climate is None:return self._legacy_at(minute,x,y)
        current=self._v8_report(slot,x,y,climate)
        self._sample_cache[key]=tuple(current.items())
        if len(self._sample_cache)>self.MAX_CACHED_SAMPLES:
            self._sample_cache.popitem(last=False)
        return current

    def _v8_report(self,slot,x,y,climate):
        current=self._v8_slot(slot,x,y,climate)
        recent=[current["rain"]]
        for age in range(1, min(slot, 4) + 1):
            recent.append(self._v8_slot(slot-age,x,y,climate)["rain"])
        # A wet front brings a cloud bank and a strengthening breeze ahead
        # of its rain band. Clouds linger for a while behind that same band.
        phase = slot % self.FRONT_SLOTS
        if not current["rain"]:
            edge = 0
            if phase >= 4:
                ahead = self._v8_slot(slot + self.FRONT_SLOTS - phase, x, y, climate)
                if ahead["rain"]:
                    edge = phase - 3
            elif phase < 2 and any(recent[1:3]):
                edge = 2 - phase
            if edge:
                current["cloud_cover"] = max(current["cloud_cover"], 38 + edge * 16)
                current["wind_speed"] = min(100, current["wind_speed"] + 4 * edge)
                current["wind"] = current["wind_speed"] // 20
                if current["kind"] != "fog" and current["cloud_cover"] >= 58:
                    current["kind"] = "cloudy"
                    current["temp_delta"] = 0
        surface_conditions(slot, climate, current, recent)
        return current

class EnvironmentSystem:
    def __init__(self,state:LivingWorldState,registry:ContentRegistry,seed:bytes,history:HistorySystem,world=None):
        self.state=state;self.registry=registry;self.seed=seed;self.history=history;self.world=world
        self.weather=WeatherSystem(seed,getattr(world,"generator",None));self.lighting=LightingSystem()

    def visual_conditions(self,minute:int,pos:WorldPos):
        weather=self.weather.at(minute,pos.x,pos.y)
        lighting=self.lighting.at(minute,weather.get("cloud_cover",0),weather.get("storm_intensity",0))
        if pos.z==0:
            from .snowpack import depth
            weather=dict(weather,snow_depth=depth(self.weather,minute,pos.x,pos.y))
        return weather,lighting

    def _crop_temperature(self, x: int, y: int, delta: int) -> int:
        if self.world is not None and int(getattr(self.world.generator, "version", 0)) >= 8:
            # Crop limits use the same 0–100 warmth scale as regional farmland
            # suitability. A Celsius conversion made a temperate field lethal.
            fields = self.world.generator.sample_fields(WorldPos(x, y, 0))
            return int(fields.temperature) * 100 // Q + delta
        return (hash_u64(self.seed, "temp", x//64, y//64) % 60) + 15 + delta

    def _crop_inputs(self,minute,hours):
        # Both cadences read the endpoint first, followed by at most 23
        # earlier hourly samples. Snow and roof cover supply no liquid water.
        season=("spring","summer","autumn","winter")[(minute//1440//30)%4]
        for key,c in list(self.state.crops.items()):
            crop=self.registry.crops.get(c.crop_id)
            if not crop:continue
            w=self.weather.at(minute,c.x,c.y)
            covered = precipitation_blocked(self.state,(c.x,c.y,c.z))
            showers = []
            for age in reversed(range(min(hours, 24))):
                sample = self.weather.at(minute - age * 60, c.x, c.y) if age else w
                showers.append(0 if covered else sample["rain"] - sample.get("snow", 0))
            climate = self._crop_temperature(c.x, c.y, w["temp_delta"])
            yield (c, crop, self.state.soils.get(key), showers,
                   crop.min_temp <= climate <= crop.max_temp, season in crop.seasons)

    def hourly_update(self,minute:int)->None:
        self._hourly_crops(minute,self._crop_inputs(minute,1))
        self._spread_fire(minute);self._flow_fluids()

    def _hourly_crops(self,minute,inputs):
        for c,crop,soil,showers,good_temp,in_season in inputs:
            c.moisture=max(0,min(100,c.moisture+showers[0]*3)-crop.water_use)
            if c.moisture<15 or not good_temp:c.health=max(0,c.health-4)
            elif c.moisture>90:c.health=max(0,c.health-1)
            else:c.health=min(100,c.health+1)
            if soil and minute%360==0:
                # Different crops stress nutrients differently; rotation and fertility matter.
                n_use,p_use,k_use=(crop.nitrogen,crop.phosphorus,crop.potassium)
                soil.nitrogen=max(0,soil.nitrogen-n_use);soil.phosphorus=max(0,soil.phosphorus-p_use);soil.potassium=max(0,soil.potassium-k_use)
                nutrient=min(soil.nitrogen,soil.phosphorus,soil.potassium)
                c.disease=min(100,max(c.disease,soil.disease_pressure)+(1 if c.moisture>88 else 0))
                if nutrient<20:c.health=max(0,c.health-4)
                elif nutrient<40:c.health=max(0,c.health-2)
                if c.disease>35:c.health=max(0,c.health-max(1,c.disease//25))
                if c.health<=0:soil.disease_pressure=min(100,soil.disease_pressure+8)
            if c.health>0 and in_season:
                nutrient_bonus=0 if not soil else min(3,min(soil.nitrogen,soil.phosphorus,soil.potassium)//25)
                c.growth+=max(1,c.health//25+nutrient_bonus)
            if c.growth>=crop.growth_hours*4:c.mature=True

    def coarse_advance(self,start_minute:int,end_minute:int)->None:
        """Advance local environmental state in bounded blocks for offline simulation.

        This intentionally approximates repeated hourly stepping without replaying
        every missed hour. Persistent crops, fire, fluids and contamination still
        change, but the cost is proportional to realized state rather than elapsed
        wall-clock seconds.
        """
        hours=max(0,(end_minute-start_minute)//60)
        if hours<=0:return
        minute=end_minute
        self._coarse_crops(hours,self._crop_inputs(minute,hours))
        # Coarse fire burns down rather than branching through hundreds of missed
        # hourly spread rolls. One deterministic spread/flow step per block keeps
        # persistent hazards alive without pathological catch-up work.
        self._coarse_burn(hours,self._fire_inputs(minute,hours))
        self._spread_fire(minute)
        for _ in range(min(4,max(1,hours//6))):self._flow_fluids()
        for k in [k for k,v in self.state.fires.items() if v.fuel<=0 or v.intensity<=0]:self.state.fires.pop(k,None)

    def _fire_inputs(self,minute,hours):
        for f in list(self.state.fires.values()):
            # Apply intervening showers even if a catch-up block ends dry.
            # The endpoint is already charged by _spread_fire below.
            rain = 0
            if not precipitation_blocked(self.state, (f.x,f.y,f.z)):
                rain = sum(self.weather.at(minute - age * 60, f.x, f.y)["rain"]
                           for age in range(1, min(hours, 24)))
            yield f,rain

    def _coarse_burn(self,hours,inputs):
        for f,rain in inputs:
            f.fuel = max(0, f.fuel - max(1, hours*2) - rain)
            f.intensity = max(0, f.intensity - max(1, hours//2) - 3*rain)

    def _coarse_crops(self,hours,inputs):
        for c,crop,soil,showers,good_temp,in_season in inputs:
            c.moisture = max(0, c.moisture - crop.water_use * (hours - len(showers)))
            for rain in showers:
                c.moisture=max(0,min(100,c.moisture+rain*3)-crop.water_use)
            stress=0
            if not good_temp:stress+=hours//2
            if c.moisture<15 or c.moisture>92:stress+=hours//3
            cycles=max(0,hours//6)
            if soil and cycles:
                n_use,p_use,k_use=(crop.nitrogen,crop.phosphorus,crop.potassium)
                soil.nitrogen=max(0,soil.nitrogen-n_use*cycles);soil.phosphorus=max(0,soil.phosphorus-p_use*cycles);soil.potassium=max(0,soil.potassium-k_use*cycles)
                nutrient=min(soil.nitrogen,soil.phosphorus,soil.potassium)
                c.disease=min(100,max(c.disease,soil.disease_pressure)+(cycles if c.moisture>88 else 0))
                if nutrient<20:stress+=cycles*3
                elif nutrient<40:stress+=cycles
            if stress:c.health=max(0,c.health-stress)
            else:c.health=min(100,c.health+max(1,hours//4))
            if c.health>0 and in_season:
                nutrient_bonus=0 if not soil else min(3,min(soil.nitrogen,soil.phosphorus,soil.potassium)//25)
                c.growth+=hours*max(1,c.health//25+nutrient_bonus)
            if c.growth>=crop.growth_hours*4:c.mature=True

    def daily_update(self,minute:int)->None:
        # Human/animal epidemiology is owned by EpidemiologySystem.  Keeping the
        # environment cadence separate prevents weather/crop code from mutating
        # settlement disease state merely because a renderer or tool touches it.
        return

    def _spread_fire(self,minute:int)->None:
        additions={};removals=[]
        for key,f in list(self.state.fires.items()):
            if f.fuel<=0 or f.intensity<=0:
                removals.append(key)
                continue
            weather = ({} if precipitation_blocked(self.state,(f.x,f.y,f.z))
                       else self.weather.at(minute,f.x,f.y))
            rain=int(weather.get("rain",0) or 0)
            if rain:
                f.intensity=max(0,f.intensity-rain*3)
                f.fuel=max(0,f.fuel-rain)
            f.fuel-=max(1,f.intensity//10);f.intensity=max(0,f.intensity-2)
            # Doused embers cannot inflict one last point of damage.
            if f.fuel<=0 or f.intensity<=0:
                removals.append(key)
                continue
            struct=self.state.structures.get(key)
            if struct and "flammable" in self.registry.structures[struct.structure_id].tags:
                struct.condition-=max(1,f.intensity//8)
                if struct.condition<=0:
                    name=self.registry.structures[struct.structure_id].name;self.state.structures.pop(key,None);self.state.containers.pop(key,None);self.history.record("structure_fire",f"{name} burned down.",minute,f.x//512,f.y//512,salience=15)
            roof=self.state.roofs.get(key)
            if roof and "flammable" in self.registry.structures[roof.structure_id].tags:
                roof.condition-=max(1,f.intensity//10)
                if roof.condition<=0:
                    name=self.registry.structures[roof.structure_id].name;self.state.roofs.pop(key,None);self.history.record("roof_fire",f"{name} burned away.",minute,f.x//512,f.y//512,salience=10)
            for dx,dy in self._fire_targets(f,minute):
                nk=pos_key(f.x+dx,f.y+dy,f.z)
                if nk not in self.state.fires:additions[nk]=FireCell(f.x+dx,f.y+dy,f.z,max(10,f.intensity//2),40)
        for k in removals:self.state.fires.pop(k,None)
        self.state.fires.update(additions)

    def _fire_probes(self,f,minute):
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
            target = (f.x+dx, f.y+dy, f.z)
            conditions = ({} if precipitation_blocked(self.state,target)
                          else self.weather.at(minute, target[0], target[1]))
            roll = hash_u64(self.seed,"fire-spread",minute//60,f.x,f.y,dx,dy)%100
            yield dx, dy, conditions, roll

    def _fire_targets(self,f,minute):
        return [(dx,dy) for dx,dy,weather,roll in self._fire_probes(f,minute)
                if roll < fire_spread_chance(f.intensity,weather,dx,dy)]

    def _flow_fluids(self)->None:
        # intentionally cellular and bounded: only realized fluid cells move
        changes=[]
        for key,f in list(self.state.fluids.items()):
            if f.amount<8:continue
            below=pos_key(f.x,f.y,f.z-1)
            if below in self.state.fluids:
                dst=self.state.fluids[below];m=min(20,f.amount//4);f.amount-=m;dst.amount=min(255,dst.amount+m)
            else:
                # horizontal equalization to a deterministic neighbor
                dx=1 if (f.x+f.y)%2==0 else -1; nk=pos_key(f.x+dx,f.y,f.z);changes.append((nk,f,8))
        for nk,src,m in changes:
            if src.amount<m:continue
            src.amount-=m
            if nk in self.state.fluids:self.state.fluids[nk].amount=min(255,self.state.fluids[nk].amount+m)
            else:
                x,y,z=(int(v) for v in nk.split(','));self.state.fluids[nk]=FluidCell(x,y,z,src.fluid,m,src.contamination)
        for k in [k for k,v in self.state.fluids.items() if v.amount<=0]:self.state.fluids.pop(k,None)
    def _update_disease(self,minute:int)->None:
        for d in self.state.diseases.values():
            s=None
            for town in self.state.settlements.values():
                if (town.region_x,town.region_y)==(d.region_x,d.region_y):s=town;break
            if not s:continue
            susceptible=max(0,s.population-d.infected);new=min(susceptible,(d.infected*d.contagiousness)//1000);recover=max(1,d.infected//20)
            d.infected=max(0,d.infected+new-recover)
            if d.infected and minute%(7*1440)==0 and d.severity>60 and s.population>5:s.population-=1

    def fluid_at(self,pos:WorldPos):
        return self.state.fluids.get(pos_key(pos.x,pos.y,pos.z))
    def fluid_passable(self,pos:WorldPos)->bool:
        f=self.fluid_at(pos);return f is None or f.amount<220

    def ignite(self,pos:WorldPos,intensity:int=70)->None:self.state.fires[pos_key(pos.x,pos.y,pos.z)]=FireCell(pos.x,pos.y,pos.z,intensity,80)
    def add_water(self,pos:WorldPos,amount:int=120)->None:self.state.fluids[pos_key(pos.x,pos.y,pos.z)]=FluidCell(pos.x,pos.y,pos.z,"water",min(255,amount),0)
