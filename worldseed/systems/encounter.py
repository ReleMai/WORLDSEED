"""Resolve a chosen exchange against the world actors at their current positions."""
from collections import Counter
from worldseed.core.coords import WorldPos
from worldseed.core.events import PackReceipt
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import MoveCommand
from . import aftermath, arrows, assault_response, combat_perks, fighting, npc_trauma, trauma, remains
from .state import CreatureState, pos_key


def recovering(sim,actor):
    return sim.state.combat_recovery.get(actor.uid,0)>sim.clock.minute


def standing(sim,actor):
    return (actor and actor.hp>0 and getattr(actor,'alive',True) and
            actor.z==sim.player_pos.z and actor.uid not in sim.state.interior_actors
            and not recovering(sim,actor))


def visible(sim,actor,*,include_fallen=False):
    if actor and 'player' in sim.state.interior_actors:
        slot=sim.state.interior_actors.get(actor.uid)
        return bool(slot and actor.alive and actor.hp>0 and (include_fallen or not recovering(sim,actor))
                    and remains.indoor_reach(sim,slot))
    if not standing(sim,actor):
        if (not include_fallen or not aftermath.fallen(sim,actor) or actor.z!=sim.player_pos.z
                or actor.uid in sim.state.interior_actors):
            return False
    if 'player' in sim.state.interior_actors:
        return False
    if pos_key(actor.x,actor.y,actor.z) not in sim.visible_tiles_set:
        return False
    pos=WorldPos(actor.x,actor.y,actor.z)
    plan=sim.settlement_physicalization
    cell=plan.cell_at(pos)
    roof=sim.building.roof_at(pos)
    return not (plan.shell_at(pos) or (cell and (cell.room_id or cell.roof_piece_id))
                or (roof and roof.condition>0))


def hostile(sim,c):
    return (not c.domestic and not recovering(sim,c) and
            (c.behavior in ('display','pursue','charge','flank','defend')
             or (c.last_attacked_turn>=0 and 0<=sim.turn-c.last_attacked_turn<=2)))


def named_foe(sim):
    for uid in assault_response.opponents(sim.state):
        npc=sim.state.npcs.get(uid)
        if visible(sim,npc) and fighting.distance(sim,npc)<=8:
            return npc


def targets(sim,preferred=''):
    actors=[]
    if preferred:
        selected=sim.state.creatures.get(preferred) or sim.state.npcs.get(preferred)
        if visible(sim,selected) and fighting.distance(sim,selected)<=24:
            actors.append(selected)
    for uid in assault_response.opponents(sim.state):
        foe=sim.state.npcs.get(uid)
        if foe and uid!=preferred and visible(sim,foe):
            actors.append(foe)
    nearby=(sim.state.creatures.get(uid) for uid in sim._combat_actor_ids if uid!=preferred)
    others=[c for c in nearby if c and hostile(sim,c) and visible(sim,c)]
    return actors+sorted(others,key=lambda a:(fighting.distance(sim,a),a.uid))


def label(sim,a):
    if isinstance(a,CreatureState):
        return sim.registry.species[a.species_id].name if a.species_id in sim.known_species_ids() else 'Wild animal'
    return a.name if a.uid in sim.introduced_npc_ids() else 'Stranger'


def upper_hand(sim,npc):
    from worldseed.entities.components import Vitals
    vitals = sim.entities.get(sim.player_id,Vitals)
    return vitals.hp > npc.hp and len(assault_response.opponents(sim.state)) == 1


def surrender(sim,target):
    from . import custody, justice, party
    if target.uid not in assault_response.opponents(sim.state):
        return "They aren't fighting you."
    district = sim.state.frontier.get(target.settlement_id)
    if target.occupation in justice.WATCH and district:
        if not custody.hold(sim,district,"prison","player"):
            return "There is no free cell here. Withdraw or negotiate."
        justice.clear(sim,target.settlement_id)
        district["sentence"] = sim.clock.minute + 120
        text = "You surrender to the watch. Serve two hours in the cells."
    else:
        text = "You yield and call off your companions. The fight ends. Any charges still stand."
    assault_response.disengage(sim.state)
    party.command(sim,'follow')
    sim._message(text)
    return 1


def parley_chance(sim,npc):
    if npc.uid not in assault_response.opponents(sim.state):return 100
    from .social_actions import parley_edge, power
    if 0 < npc.hp <= power(sim.state,"persuasion","cease"):return 100
    trust=npc.relationships.get('player',{}).get('trust',0)
    return min(92,max(8,36+5*sim.player_skill('persuasion')+trust//3
                      +(100-npc.hp)//4-(15 if npc.occupation=='guard' else 0)+parley_edge(sim,npc)))


def _provoke(sim,a):
    if isinstance(a,CreatureState):
        if a.uid in sim.state.creatures and not recovering(sim,a):
            sim.hunting.notify_attack(a,sim.player_pos,sim.turn,sim.clock.minute,loudness=54,hit=False)
        return
    state=sim.state
    if a.uid in assault_response.opponents(state):return
    # Re-targeting an active exchange keeps the other nearby defenders involved.
    support=[u for u in assault_response.opponents(state)
             if visible(sim,state.npcs.get(u)) and fighting.distance(sim,state.npcs[u])<=8]
    if a.uid.startswith("bandit:"):
        from .outlaws import company
        row=company(state,a)
        if row:
            row.update(member=False,rank=0,truce=0)
            state.player_faction_reputation[row["faction"]]=-40
            state.tactical_foe=a.uid
            state.tactical_support=support[:assault_response.MAX_SUPPORT]
            return
    state.tactical_foe=a.uid
    state.tactical_support=support[:assault_response.MAX_SUPPORT]
    assault_response.report(sim,a,'assault')


def _impact(sim,actor,weapon,move,target,part,power,rng,mods=None):
    mods=mods or Counter()
    controlled=move.stun
    bleed=mods["cut"] if move.kind in ("cut","pierce") and not controlled else 0
    state=sim.state
    player=actor=='player'
    source='Player' if player else label(sim,actor)
    before=target.hp
    if isinstance(target,CreatureState):
        inventory=sim.entities.get(sim.player_id,Inventory) if player and not move.projectile else None
        sim.combat.wound_creature(target,inventory,sim.turn,part,weapon,power,move.kind,move.name,
                                  rng,move.penetration+mods["pierce"],controlled=controlled,source=source,
                                  bleeding_bonus=bleed)
        dead=target.uid not in state.creatures
    else:
        damage=min(max(0,target.hp-1),power) if controlled else power
        # Power already includes armor and penetration. Preserve controlled blows.
        if not controlled and part=="head" and move.kind in ("pierce","cut") and damage>=30:
            damage=target.hp
        npc_trauma.injure(sim.npcs,target,sim.clock.minute,part,move.kind,damage,bleeding_bonus=bleed)
        from . import listening
        listening.pain(sim,target,damage)
        sim.combat._damage_event('dealt',before-target.hp,source,label(sim,target),move.kind,part)
        dead=not target.alive
        if weapon and player and not move.projectile and sim.combat.artifact_system:
            worn=sim.artifacts.wear(weapon.id,'player',1,sim.turn,'combat use')
            if worn and worn.condition<=0:
                inv=sim.entities.get(sim.player_id,Inventory)
                inv.remove(weapon.id,1)
                if not inv.count(weapon.id):state.player_readied_weapon=''
    extra=""
    if not dead and mods:
        extra=combat_perks.afflict(sim,target,mods,controlled)
        dead=target.hp<=0 or (isinstance(target,CreatureState) and target.uid not in state.creatures)
    outcome=f"{max(0,before-max(0,target.hp))} damage to {part.replace('_',' ')}{extra}"
    if dead:
        outcome+=' · killed'
        if player and not isinstance(target,CreatureState):
            from .justice import killing
            killing(sim,target)
        if player and target.uid.startswith(("office:","bandit:")):
            from .frontier_contracts import on_kill
            on_kill(sim,target)
    elif (not isinstance(target,CreatureState) and trauma.blackout(target.wounds,sim.clock.minute)
          or controlled and (target.hp<=1 or target.pain>=max(20,70-2*mods["arrest"])
                             or part=='head' and power>=(4 if mods["stun"] else 7)
                             and rng.randbelow(100)<min(95,min(80,power*3+target.pain//2)+2*mods["stun"]))):
        until=sim.clock.minute+(10+power if controlled else trauma.blackout(target.wounds,sim.clock.minute))
        if len(state.combat_recovery)>=128:
            del state.combat_recovery[min(state.combat_recovery,key=state.combat_recovery.get)]
        state.combat_recovery[target.uid]=until
        if isinstance(target,CreatureState):
            target.behavior='unconscious'
            target.alertness=0
            target.last_attacked_turn=-1000
        elif target.wounds:
            target.wounds[-1]['blackout_until']=until
        outcome+=' · knocked out'
    if dead or recovering(sim,target):
        if player:
            from .moodlets import remember
            remember(state,"win",sim.clock.minute)
        if target.uid in assault_response.opponents(state):
            assault_response.disengage(state,target.uid)
    elif aftermath.yielding(sim,target):
        outcome += ' · offers terms'
    return outcome


def _offset(sim, target):
    actors=sim.state.interior_actors
    player=actors.get("player",sim.player_pos)
    other=actors.get(target.uid,target)
    return player.x-other.x, player.y-other.y


def can_ambush(sim,target):
    """A fresh approach from the rear, judged by the same cone as Sneak."""
    state=sim.state
    if (state.player_hunting_stance!="stalk" or isinstance(target,CreatureState)
            or target.uid in state.player_party or target.uid in assault_response.opponents(state)
            or not visible(sim,target)):
        return False
    dx,dy=_offset(sim,target)
    fx,fy=sim.stealth.facing(target)
    return fx*dx+fy*dy<0 and not sim.stealth.can_see(target,sim.player_pos,sim.clock.minute)


def opening(sim,quote):
    from dataclasses import replace
    bonus=2+quote.damage//3+sim.player_skill("stealth")//2
    return replace(quote,hit=min(98,quote.hit+20),damage=quote.damage+bonus,dodge=quote.dodge//2)


def _ambush(sim,target,quote):
    from .skills import practice
    boosted=opening(sim,quote)
    # A miss also gives away the attacker's position.
    dx,dy=_offset(sim,target)
    target.facing_dx=sim._step_sign(dx)
    target.facing_dy=sim._step_sign(dy)
    practice(sim,"stealth",5)
    sim._message("Sneak attack! You catch them off guard.")
    return boosted


def _strike(sim,c,target):
    inv=sim.entities.get(sim.player_id,Inventory)
    vit=sim.entities.get(sim.player_id,Vitals)
    if c.weapon_id not in fighting.weapons(sim) or c.style not in fighting.STYLES:
        return 'Equip that weapon first and choose a valid stance.'
    weapon=arrows.loaded(sim.state, sim.registry.items.get(c.weapon_id))
    if weapon and weapon.two_handed and sim.state.player_equipment.get('offhand'):
        return 'Stow your offhand item first.'
    move=next((m for m in fighting.moves(sim,weapon) if m.name==c.move),None)
    if not move or c.part not in fighting.anatomy(sim,target):
        return 'Select a valid move and target area.'
    p=sim.player_pos
    dest=WorldPos(target.x,target.y,target.z)
    quote=fighting.forecast(sim,target,weapon,move,c.part,c.style)
    if fighting.distance(sim,target)>quote.reach:return 'Out of reach. Advance or switch weapons.'
    if vit.stamina<quote.stamina:return 'Catch your breath with Wait.'
    if move.projectile and weapon.ammo_item and not inv.count(weapon.ammo_item):
        return f'No {sim.registry.items[weapon.ammo_item].name.lower()} left. Select ammunition in your pack.'
    if not sim._visible_from(p,dest):return 'The path is blocked.'
    if c.verb=='sneak':
        quote=_ambush(sim,target,quote)
    rng=PCG32(derive_seed(sim.seed,'tactical-strike',sim.turn,c.target_uid,c.weapon_id,c.move,c.part,c.style))
    sim.combat.clear_aim()
    sim.state.player_facing_dx=sim._step_sign(dest.x-p.x)
    sim.state.player_facing_dy=sim._step_sign(dest.y-p.y)
    vit.stamina-=quote.stamina
    sim.state.tactical_tempo=(sim.state.tactical_tempo+quote.delay)%100
    shot_id=''
    impact=dest
    penalty=0
    if move.projectile:
        flight=sim.projectiles.resolve(p,dest,weapon,sim.turn,target.uid)
        impact=flight.stopped_at or dest
        penalty=combat_perks.cover_penalty(quote.effects,flight.cover_penalty)
        if weapon.throwable:
            shot_id=weapon.id
            inv.remove(shot_id,1)
        elif weapon.ammo_item:
            inv.remove(weapon.ammo_item,1)
            if rng.randbelow(100)<combat_perks.recovery(quote.effects,weapon):shot_id=weapon.ammo_item
    down = aftermath.fallen(sim,target)
    if not down:
        _provoke(sim,target)
    elif not isinstance(target,CreatureState):
        assault_response.report(sim,target,"assault")
    roll=rng.randbelow(100)
    hit=impact==dest and ((down and not move.projectile) or roll<max(1,quote.hit-penalty))
    if hit:
        amount=max(1,quote.damage*(90+rng.randbelow(21))//100)
        note=_impact(sim,'player',weapon,move,target,c.part,amount,rng,quote.effects)
    else:
        note='stopped by cover' if impact!=dest else 'dodged' if roll<quote.hit+quote.dodge else 'missed'
        if move.projectile and impact==dest:
            impact=sim.projectiles.miss_landing(p,dest,weapon,sim.turn,target.uid)
    if shot_id:
        embedded = hit and isinstance(target,CreatureState) and target.uid in sim.state.creatures
        if embedded:
            target.embedded_projectiles.append(dict(item_id=shot_id,weapon_id=weapon.id,turn=sim.turn,part=c.part))
        else:
            sim._drop_projectile(shot_id,impact)
        if weapon.throwable:
            sim.artifacts.release_thrown(shot_id,inv,impact,target.uid if embedded else '')
    sim._emit_visual_effect('projectile' if move.projectile else 'melee',p,impact,weapon_id=c.weapon_id,
                            mode='power' if move.motion=='overhead' else 'standard',hit=hit)
    combat_perks.refund(vit,quote.effects,quote.stamina,hit)
    fighting.train(sim,weapon,move.projectile,c.style,hit)
    sim._message(f'{move.name} · {note}.')
    return quote.ticks


def _maneuver(sim,actor,target,retreat,result):
    from .foot_collision import resident_at
    from .pathfinding import local_path
    p=sim.player_pos
    def clear(cell):
        return (sim.world.prepared_tile_at(cell) is not None and
                not sim.property_security.blocks_player(cell) and not resident_at(sim,cell)
                and sim.settlement_physicalization.shell_at(cell) is None and sim._combat_cell_free(cell))
    goal=WorldPos(target.x,target.y,target.z)
    if retreat:
        choices=(p.moved(dx,dy) for dx,dy in ((0,1),(-1,0),(1,0),(0,-1)))
        step=next((c for c in choices if abs(c.x-target.x)+abs(c.y-target.y)>fighting.distance(sim,target)
                   and clear(c)),None)
    else:
        # A guard at a gate can block the direct approach. Find the first
        # legal step around them, then reassess positions next turn.
        route=local_path(p,goal,lambda c:pos_key(c.x,c.y,c.z) in sim.visible_tiles_set and clear(c),
                         max_nodes=180,goal_radius=1)
        step=route[1] if len(route)>1 else None
    if not step:return 'No clear step. Choose a direction with WASD or wait.'
    sim._move(MoveCommand(actor,step.x-p.x,step.y-p.y),result)
    if sim.player_pos==p:return 'That way is blocked.'
    if retreat:
        sim.state.player_disengage_turn=sim.turn+1
        if isinstance(target,CreatureState):
            # Turning slowly out of reach avoids provoking a fresh rush.
            if target.behavior!='charge' and target.last_attacked_turn<sim.turn-2 and fighting.distance(sim,target)>=3:
                target.staggered_until_turn=sim.turn+4
                target.alertness=0
                target.last_threat_turn=sim.turn-3
        elif fighting.distance(sim,target)>=4:
            assault_response.disengage(sim.state,target.uid)
    sim._message('You withdraw a step.' if retreat else 'You close the distance.')
    return 1


def commit(sim,c,result):
    """Return the number of exchanges, or a refusal without spending a turn."""
    from . import party
    target=sim.state.creatures.get(c.target_uid) or sim.state.npcs.get(c.target_uid)
    if type(c.actor) is not int or c.actor!=sim.player_id:
        return 'Only the player can issue that command.'
    if c.verb in aftermath.VERBS:
        received = PackReceipt(result.events, c.actor, sim.player_pos) if result is not None else None
        return aftermath.commit(sim, c, target, received=received)
    if c.verb == "strike_fallen":
        if (not aftermath.fallen(sim,target) or not visible(sim,target,include_fallen=True)
                or target.uid in sim.state.player_party or fighting.distance(sim,target)>24):
            return "That opponent is no longer down and in view."
        return _strike(sim,c,target)
    if c.verb == "approach_body":
        body=remains.resolve(sim,c.target_uid)
        if not body or "player" in sim.state.interior_actors or fighting.distance(sim,body)>24:
            return "The body is no longer in sight."
        return _maneuver(sim,c.actor,body,False,result)
    if not visible(sim,target) or fighting.distance(sim,target)>24:
        return 'The target has left your sight.'
    if c.verb=='sneak' and not can_ambush(sim,target):
        return 'Approach unseen from behind in Sneak stance.'
    if not isinstance(target,CreatureState):
        if c.verb=='surrender':
            return surrender(sim,target)
        if target in party.members(sim):return 'That person is in your party.'
        if sim.interiors.player_presence() and c.verb != 'parley':
            if c.verb not in ("strike","sneak"):
                return "Use the room controls to move or talk indoors."
            return indoor_strike(sim,target,c)
    if c.verb in ('strike','sneak'):return _strike(sim,c,target)
    if c.verb in ('advance','withdraw'):
        return _maneuver(sim,c.actor,target,c.verb=='withdraw',result)
    if c.verb=='parley' and not isinstance(target,CreatureState):
        if target.uid not in assault_response.opponents(sim.state):
            return 'They are at peace with you. Speak with them directly.'
        chance=100 if upper_hand(sim,target) else parley_chance(sim,target)
        if chance<100:
            from .skills import practice
            practice(sim,"persuasion",4)
        if hash_u64(sim.seed,'combat-parley',sim.turn,target.uid)%100<chance:
            from .social_actions import truce
            truce(sim,target)
            assault_response.disengage(sim.state)
            party.command(sim,'follow')
            sim._message('“Enough. Let us both walk away.” You break contact.')
        else:
            sim._message('“You started this. Stand and fight!” Your appeal fails.')
        return 1
    if c.verb in ('focus','retreat','follow'):
        if not party.members(sim,nearby=True):return 'No companions are within calling distance.'
        text=party.command(sim,c.verb,target)
        if c.verb=='focus':_provoke(sim,target)
        sim._message(text)
        return 1
    return 'Choose another action.'


def _ally(sim,ally,target):
    from . import party
    if not standing(sim,target):return ''
    weapon=fighting.npc_weapon(sim,ally)
    move=fighting.moves(sim,weapon,ally)[-1]
    if move.projectile:
        weapon=None
        move=fighting.moves(sim,None,ally)[-1] if party.specialty_bonus(sim,ally,None) else fighting.JAB
    part=fighting.anatomy(sim,target)[0]
    skill=ally.skills.get('melee',0)+party.specialty_bonus(sim,ally,weapon)
    rng=PCG32(derive_seed(sim.seed,'party-melee',ally.uid,target.uid,sim.turn))
    hit=rng.randbelow(100)<min(95,62+skill*3+move.aim)
    damage=max(1,((weapon.weapon_damage if weapon else 4)+skill//2)*move.power//100
               -max(0,fighting.armor_at(sim,target,part)-move.penetration)//3)
    origin=WorldPos(ally.x,ally.y,ally.z)
    sim._emit_visual_effect('melee',origin,WorldPos(target.x,target.y,target.z),
                            weapon_id=weapon.id if weapon else '',mode='standard',hit=hit,
                            ally=ally.uid,opponent=target.uid,motion=move.motion)
    note=_impact(sim,ally,weapon,move,target,part,damage,rng) if hit else 'missed'
    return f'{label(sim,ally)} · {move.name} · {note}.'


def npc_move(sim,npc):
    weapon=fighting.npc_weapon(sim,npc)
    if npc.uid.startswith("bandit:") and weapon:
        from .frontier_patrol import strike
        return weapon,strike(npc)
    moves=fighting.moves(sim,weapon,npc)
    melee=[m for m in moves if not m.projectile]
    return (weapon,melee[-1]) if melee else (None,fighting.JAB)


def intent_name(sim,npc):
    weapon,move=npc_move(sim,npc)
    if npc.uid not in sim.introduced_npc_ids() and move not in sum(fighting.MOVES.values(),()):
        return 'Trained strike'
    return move.name


def respond(sim,vit):
    """Only a bounded roster of actual local allies receives an exchange."""
    for uid in assault_response.opponents(sim.state):
        if vit.hp<=0 or trauma.blackout(sim.state.player_wounds,sim.clock.minute):
            break
        foe=sim.state.npcs.get(uid)
        if not visible(sim,foe) or fighting.distance(sim,foe)>8:
            assault_response.disengage(sim.state,uid)
            if not sim.state.tactical_foe:
                sim._message('You break contact.')
            continue
        if not aftermath.yielding(sim,foe):
            _respond_one(sim,vit,foe)


def indoor_strike(sim, npc, command=None):
    """One close-range exchange, never a tactical chase at the exterior anchor."""
    from . import metabolism
    inside = sim.interiors.player_presence()
    target = sim.state.interior_actors.get(npc.uid)
    if not inside or not target or inside.space_id != target.space_id:
        return "You need to be in the room together."
    dx, dy = target.x-inside.x, target.y-inside.y
    if dx*dx + dy*dy > 1400**2:
        return "Step closer to strike."
    vit = sim.entities.get(sim.player_id, Vitals)
    if not remains.indoor_reach(sim,target):
        return "A wall or closed gate blocks the strike."
    weapon,move,part,style=None,fighting.JAB,"chest","Normal"
    if command:
        if command.weapon_id not in fighting.weapons(sim) or command.style not in fighting.STYLES:
            return "Equip that weapon first and choose a valid stance."
        weapon=sim.registry.items.get(command.weapon_id)
        move=next((m for m in fighting.moves(sim,weapon) if m.name==command.move),None)
        if not move or move.projectile or command.part not in fighting.anatomy(sim,npc):
            return "Choose a close combat move and a valid target area."
        if weapon and weapon.two_handed and sim.state.player_equipment.get("offhand"):
            return "Stow your offhand item first."
        part,style=command.part,command.style
    quote = fighting.forecast(sim, npc, weapon, move, part, style)
    if vit.stamina < quote.stamina:
        return "You are too tired to strike."
    if command and command.verb=="sneak":
        quote=_ambush(sim,npc,quote)
    rng = PCG32(derive_seed(sim.seed, "indoor-strike", sim.turn, npc.uid))
    sim.combat.clear_aim()
    vit.stamina -= quote.stamina
    metabolism.exert(sim.state, 4)
    assault_response.report(sim, npc, "assault")
    note = "missed"
    if rng.randbelow(100) < quote.hit:
        note = _impact(sim, "player", weapon, move, npc, part, quote.damage, rng, quote.effects)
    combat_perks.refund(vit, quote.effects, quote.stamina, note!="missed")
    fighting.train(sim,weapon,False,style,note!="missed")
    sim.turn += 1
    if npc.alive and not recovering(sim, npc):
        _respond_one(sim, vit, npc, indoor_offset=(sim._step_sign(dx), sim._step_sign(dy)))
    sim._advance_time(1)
    sim._post_action(allow_hostile_attacks=False)
    return f"{move.name} · {note}."


def _respond_one(sim,vit,foe,*,indoor_offset=None):
    from . import party
    weapon,move=npc_move(sim,foe)
    if indoor_offset is None and fighting.distance(sim,foe)>(weapon.reach if weapon else 1):
        party.advance(sim,foe,sim.player_pos)
        return
    skill=foe.skills.get('melee',0)+party.specialty_bonus(sim,foe,weapon)
    rng=PCG32(derive_seed(sim.seed,'resident-counter',sim.turn,foe.uid))
    name=f'{label(sim,foe)} · {intent_name(sim,foe)}'
    evade=sim.player_attribute('agility')*2+sim.player_skill('athletics')+(move.delay-100)//6
    from .skills import bonus, practice
    evade+=bonus(sim,"evasion")
    practice(sim,"evasion",2)
    hit=rng.randbelow(100)<max(12,min(96,83+3*skill+move.aim-evade-foe.pain//4))
    p=sim.player_pos
    origin=WorldPos(foe.x,foe.y,foe.z)
    if indoor_offset is None:
        sim._emit_visual_effect('melee',origin,p,weapon_id=weapon.id if weapon else '',mode='standard',hit=hit,attacker=foe.uid,motion=move.motion)
    dx,dy = indoor_offset or (foe.x-p.x,foe.y-p.y)
    if not hit:
        sim._message(name+' misses.')
        return
    part=trauma.REGIONS[rng.randbelow(len(trauma.REGIONS))]
    power=max(1,((weapon.weapon_damage if weapon else 4)+skill//2)*move.power//100)
    wounds=sim.state.player_wounds
    previous=wounds[-1] if wounds else None
    sim._message(sim.combat.resolve_player_hit(vit,part,power,move.kind,'melee',sim.turn,name,foe.uid,
                                              dx,dy,controlled=move.stun))
    if move.stun and wounds and wounds[-1] is not previous and (vit.hp==1 or trauma.blackout(wounds,sim.clock.minute)):
        assault_response.disengage(sim.state)
        if sim.state.player_wounds:sim.state.player_wounds[-1]['blackout_until']=sim.clock.minute+4
        sim._message('You are knocked out. Your opponent leaves you to recover.')


def wake(sim):
    state=sim.state
    for uid,until in tuple(state.combat_recovery.items()):
        if until<=sim.clock.minute:
            del state.combat_recovery[uid]
            if uid in state.npcs:
                state.npcs[uid].backstory.pop("bound_until",None)
            creature=state.creatures.get(uid)
            if creature and creature.behavior=='unconscious':creature.behavior='calm'


def after_action(sim):
    from . import party
    state=sim.state
    if not party.members(sim):return
    target=state.party_target
    a=state.creatures.get(target) or state.npcs.get(target)
    if state.party_order=='focus' and aftermath.yielding(sim,a):
        party.command(sim,'parley')
        return
    if not visible(sim,a):
        party.command(sim,'follow')
        return
    for msg in party.combat_step(sim,a,lambda ally,foe:_ally(sim,ally,foe)):
        if msg:sim._message(msg)
