from __future__ import annotations
from collections import Counter
from worldseed.core.rng import hash_u64
from worldseed.systems.state import LivingWorldState
from worldseed.systems.history import HistorySystem

class LawSystem:
    def __init__(self,state:LivingWorldState,seed:bytes,history:HistorySystem):self.state=state;self.seed=seed;self.history=history

    def _watch(self):
        guards = Counter(n.settlement_id for n in self.state.npcs.values() if n.alive and n.occupation == "guard")
        for town in self.state.settlements.values():
            count = guards[town.uid]
            theft = town.law.get("theft", 30)
            pressure = max(0, town.food_stress + max(0, 25 - count * 5) - theft // 4)
            yield count, pressure, min(95, theft + count*10), min(95, town.law.get("assault", 30) + count*10)

    @staticmethod
    def _charge(theft, law, value):
        if theft:
            return max(1, value*max(25, law)//100), 15 + min(30, value//4)
        return max(1, value*max(20, law)//10), 5 + min(25, value)

    def daily_update(self,minute:int)->None:
        for town, rates in zip(self.state.settlements.values(), self._watch()):
            guard_count, crime_pressure, theft_rate, assault_rate = rates
            for incident in sorted(self.state.security_incidents.values(),key=lambda row:(row.minute,row.uid)):
                if incident.settlement_id!=town.uid or incident.resolved or not incident.witnessed:continue
                statute='assault' if incident.kind in {'assault','execution','coercion'} else 'theft'
                enforcement=assault_rate if statute=='assault' else theft_rate
                if hash_u64(self.seed,'resolve-security-incident',incident.uid,minute//1440)%100>=enforcement:continue
                if incident.actor_uid=="player":
                    fine,heat=self._charge(False,town.law.get(statute,30),incident.severity)
                    self.state.player_bounties[town.uid]=self.state.player_bounties.get(town.uid,0)+fine
                    self.state.player_crime_heat[town.uid]=min(
                        100,self.state.player_crime_heat.get(town.uid,0)+heat
                    )
                    incident.resolved=True
                    label={
                        'assault':'assault',
                        'execution':'the killing of a defenceless person',
                        'coercion':'coercion',
                        'plunder':'theft from a fallen person',
                        'lock_tampering':'lock tampering',
                        'forced_entry':'forced entry',
                        'trespass':'trespass',
                        'defied_trespass_warning':'defying a trespass warning',
                    }.get(incident.kind,'property intrusion')
                    self.history.record(
                        'law',f'{town.name} authorities recorded {label}.',
                        minute,town.region_x,town.region_y,
                        [town.uid,incident.uid,'player'],salience=15+min(20,incident.severity),
                    )
                    continue
                incident.resolved=True
            for theft in sorted(self.state.theft_records.values(),key=lambda row:(row.minute,row.uid)):
                if theft.settlement_id!=town.uid or theft.resolved or not theft.witnessed:continue
                enforcement=theft_rate
                if hash_u64(self.seed,'resolve-theft',theft.uid,minute//1440)%100>=enforcement:continue
                if theft.thief_uid=="player":
                    fine,heat=self._charge(True,town.law.get('theft',30),theft.value)
                    self.state.player_bounties[town.uid]=self.state.player_bounties.get(town.uid,0)+fine
                    self.state.player_crime_heat[town.uid]=min(
                        100,self.state.player_crime_heat.get(town.uid,0)+heat
                    )
                    theft.resolved=True
                    theft.outcome="reported"
                    self.history.record(
                        'law',f'{town.name} authorities recorded a theft charge.',
                        minute,town.region_x,town.region_y,
                        [town.uid,theft.uid,'player'],salience=18,
                    )
                    continue
                thief=self.state.npcs.get(theft.thief_uid)
                if thief is None or not thief.alive:continue
                fine=min(thief.wealth,self._charge(True,town.law.get('theft',30),theft.value)[0])
                thief.wealth-=fine;town.wealth+=fine;theft.resolved=True
                thief.needs['safety']=min(100,thief.needs.get('safety',0)+20)
                self.history.record('law',f'{town.name} guards resolved a reported theft.',minute,town.region_x,town.region_y,[town.uid,theft.uid,theft.thief_uid],salience=16)
            if hash_u64(self.seed,'crime',town.uid,minute//1440)%100<min(65,crime_pressure):
                candidates=[g for g,n in town.stocks.items() if n>2 and g!='core:copper_coin']
                if candidates:
                    good=candidates[hash_u64(self.seed,'crime-good',town.uid,minute//1440)%len(candidates)];qty=min(town.stocks[good],1+crime_pressure//20);town.stocks[good]-=qty
                    from .meal_quality import move
                    move(self.state, {good:qty}, town.uid)
                    self.history.record('crime',f'Theft in {town.name}: {qty} {good} disappeared amid rising hardship.',minute,town.region_x,town.region_y,[town.uid],salience=20+crime_pressure//2)
            if town.uid in self.state.player_crime_heat:
                self.state.player_crime_heat[town.uid]=max(0,self.state.player_crime_heat[town.uid]-1)
            # severe law + enough guards occasionally records arrest, damping stress
            if town.food_stress>30 and guard_count and hash_u64(self.seed,'arrest',town.uid,minute//1440)%100<15:
                town.food_stress=max(0,town.food_stress-2);self.history.record('law',f'{town.name} guards arrested a suspected thief.',minute,town.region_x,town.region_y,[town.uid],salience=12)
