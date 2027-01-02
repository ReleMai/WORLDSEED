"""Small face-to-face exchanges of real goods, separate from market stock."""
from collections import Counter
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from . import aftermath, npc_progression, trade_perks, stolen_goods
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .household_economy import record_work_trade
from .skills import bonus, practice

COIN='core:copper_coin'


@dataclass(frozen=True)
class Offer:
    item: str
    price: int
    quantity: int
    container: str = ""


def willing(sim,npc):
    from .talents import power
    relation=npc.relationships.get('player',{})
    return (npc.age>=18 and relation.get('fear',0)<35+power(sim.state,"persuasion","sale")
            and relation.get('trust',0)>=-power(sim.state,"trading","dealer")
            and sim.state.player_crime_heat.get(npc.settlement_id,0)<35+power(sim.state,"trading","credit"))


def _wanted(sim,npc,item):
    if npc.occupation=='merchant':
        return True
    if item.nutrition>0 or 'drink' in item.tags or item.id=='core:clean_water':
        return npc.inventory.get(item.id,0)<2
    job=sim.registry.settlement_processes.get(npc.assigned_process_id)
    return bool(job and item.id in job.inputs and npc.inventory.get(item.id,0)<job.inputs[item.id])


def _prices(sim, item, holder, count, base):
    """Use the same instance order as transfer_inventory_metadata."""
    if sim.state.artifacts:
        from .artifacts import ArtifactSystem
        artifacts = ArtifactSystem(sim.state, sim.registry, b'')
        instances = artifacts.trade_candidates(item.id, holder)[:count]
        if instances:
            for artifact in instances:
                yield max(1, base*artifacts.describe_effects(artifact)['value_percent']//100), 1
            if len(instances) < count:
                yield base, count-len(instances)
            return
    from .meal_quality import lots
    yield from lots(sim.state, holder, item.id, count, base)


def total(sim, npc, lot, buying, amount):
    """Quote the actual stack. Apply the personal bargain per distinct unit price."""
    item = sim.registry.items[lot.item]
    if npc.settlement_id in sim.state.settlements:
        base = sim.economy.trade_price(npc.settlement_id, lot.item, buying)
    else:
        base = max(1, item.base_value*(115 if buying else 85)//100)
    holder = ("container:"+lot.container if lot.container else npc.uid) if buying else "player"
    skill = "haggling" if buying else "appraisal"
    edge = max(0, bonus(sim, skill)-npc_progression.proficiency(npc,"trading"))
    extra = (trade_perks.personal_edge(sim,npc,item,buying,lot.quantity)
             if sim.state.player_talent_tree.get(skill) else 0)
    value = 0
    for price, count in _prices(sim, item, holder, amount, base):
        price += (-1 if buying else 1)*(price*edge//100)
        price = trade_perks.adjust_price(sim,npc.settlement_id,item,buying,price,extra)
        value += max(1,price)*count
    return value


def needed_gift(npc, item):
    return ((item.nutrition > 0 and npc.hunger >= 45)
            or (item.id == "core:clean_water" and npc.thirst >= 45))


def offers(sim,npc,action):
    """Quote one unit. A command must match the current quote, including its price."""
    giving=action=='gift'
    buying=action=='buy'
    if not giving and not willing(sim,npc):
        return []
    inv=sim.entities.get(sim.player_id,Inventory)
    worn=Counter(npc.equipment.values())
    counters = {}
    if buying:
        # Excludes committed shipments, household deliveries and busy work batches.
        stock={lot.item:lot.count for lot in aftermath.belongings(sim,npc) if not lot.purse}
        town = sim.state.settlements.get(npc.settlement_id)
        from .market_counter import counter as market_stock
        room = market_stock(sim, npc)
        if room:
            stock = dict(room.items)
            counters = {iid:room.uid for iid in stock}
        elif npc.occupation == "merchant" and town and getattr(sim, "npc_commerce", None):
            from .merchant_counters import stores, WARES
            for counter in stores(sim.npc_commerce, npc, town):
                for iid, count in counter.items.items():
                    if count > 0 and iid in WARES and stock.get(iid, 0) <= worn[iid] and iid not in counters:
                        counters[iid] = counter.uid
                        stock[iid] = count
    else:
        stock=inv.items
    rows=[]
    for iid,n in stock.items():
        # Readable volumes require the dedicated physical-copy picker.
        if n<1 or iid in (COIN,'core:book'):
            continue
        item=sim.registry.items.get(iid)
        if item is None or {'key','quest','currency','book'} & set(item.tags):
            continue
        if buying:
            # Never sell the last meal or drink a hungry resident is counting on.
            if iid not in counters:
                n-=worn[iid]
                if npc.hunger>=45 and item.nutrition>0 or npc.thirst>=45 and iid=='core:clean_water':
                    n-=1
        else:
            if giving and not (item.nutrition>0 or iid=='core:clean_water' or 'drink' in item.tags
                               or trade_perks.accepted(sim.state,npc,item,True)):
                continue
            if not giving and not _wanted(sim,npc,item) and not trade_perks.accepted(sim.state,npc,item,False):
                continue
            n=available_inventory_quantity(sim.state,inv,iid)-int(sim.state.player_readied_weapon==iid)
            n-=stolen_goods.protected(sim.state,iid,npc.uid,sim.clock.minute)
        if n<1:
            continue
        if not buying and not giving and npc.occupation != 'merchant':
            # Bulk orders must respect the same personal need as repeat purchases.
            job = sim.registry.settlement_processes.get(npc.assigned_process_id)
            need = (2 if item.nutrition>0 or 'drink' in item.tags or iid=='core:clean_water'
                    else job.inputs.get(iid,1) if job else 1)
            n = min(n,max(1,need-npc.inventory.get(iid,0)))
        lot = Offer(iid,0,n,counters.get(iid, ""))
        price = 0 if giving else total(sim,npc,lot,buying,1)
        if not buying and price>npc.wealth:
            continue
        rows.append(Offer(iid,price,n,counters.get(iid, "")))
    def priority(row):
        item = sim.registry.items[row.item]
        return (giving and not needed_gift(npc, item), item.name, row.item)
    return sorted(rows, key=priority)


def exchange(sim,npc,cmd):
    count = getattr(cmd, 'amount', 1)
    if (cmd.subject not in ('buy','sell','gift') or type(cmd.copper) is not int
            or type(count) is not int or count < 1 or cmd.subject == 'gift' and count != 1):
        return 'That is not an offer.'
    if cmd.subject in ("sell", "gift") and stolen_goods.refused(
            sim,sim.entities.get(sim.player_id,Inventory),cmd.item_id,count,npc.uid):
        return "That belongs to me. I recognize the marks on it."
    buying=cmd.subject=='buy'
    lot=next((r for r in offers(sim,npc,cmd.subject) if r.item==cmd.item_id),None)
    if (not lot or count > lot.quantity
            or getattr(cmd,'container_uid',None) not in (None,lot.container)):
        return 'That offer has changed. No goods or coins changed hands.'
    iid = lot.item
    price = 0 if cmd.subject == 'gift' else total(sim,npc,lot,buying,count)
    if price != cmd.copper or not buying and price > npc.wealth:
        return 'That offer has changed. No goods or coins changed hands.'
    item=sim.registry.items[iid]
    inv=sim.entities.get(sim.player_id,Inventory)
    minute=sim.clock.minute
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, iid, count, price, buying):
        return reason
    if buying:
        stock = npc.inventory
        if lot.container:
            from .merchant_counters import stores
            town = sim.state.settlements[npc.settlement_id]
            stock = next((c.items for c in stores(sim.npc_commerce,npc,town) if c.uid == lot.container), {})
            if stock.get(iid,0) < count:
                return 'That offer has changed. No goods or coins changed hands.'
        if not inv.remove(COIN,price):
            return f'I need {price} copper for that.'
        npc.wealth+=price
        stock[iid]-=count
        if not stock[iid]:
            del stock[iid]
        inv.add(iid,count)
        source,destination=("container:"+lot.container if lot.container else npc.uid),'player'
    else:
        if not inv.remove(iid,count):
            return 'You no longer have that item.'
        stolen_goods.sold(sim,iid,count,npc.uid)
        npc.inventory[iid]=npc.inventory.get(iid,0)+count
        if price:
            npc.wealth-=price
            inv.add(COIN,price)
        source,destination='player',npc.uid
    transfer_inventory_metadata(sim.state,sim.registry,{iid:count},source,destination,minute,'Personal exchange')
    if buying:
        sim.crafting.sync_discoveries(inv)
    if cmd.subject=='gift':
        from .rapport import scores, changes
        needed=needed_gift(npc,item)
        before=scores(npc)
        rel=npc.relationships.setdefault('player',{})
        trust=(4 if needed else 2)+bonus(sim,"etiquette")//4
        practice(sim,"etiquette",3)
        for key,amount in (('trust',trust),('affection',5 if needed else 3),('familiarity',3)):
            rel[key]=min(100,rel.get(key,0)+amount)
        if sim.state.player_talent_tree.get("etiquette"):
            trade_perks.gift_effects(sim,npc,item,rel,needed)
        npc.memories.append(dict(minute=minute,type='gift',subject='player',item_id=iid,
                                 salience=8,valence=5 if needed else 3))
        del npc.memories[:-40]
        return f'Thank you for the {item.name.lower()}.'+(' I really needed that.' if needed else '')+changes(npc,before)
    record_work_trade(sim.state,npc,minute,'sale' if buying else 'purchase',price,{iid:count})
    if sim.state.player_talent_tree:
        trade_perks.deal_effects(sim,npc,item,buying,price)
    practice(sim,"haggling" if buying else "appraisal",3)
    practice(sim,"trading",2)
    if count > 1:
        return f'{"Bought" if buying else "Sold"} {count} × {item.name.lower()} for {price} copper.'
    return (f'Here you are. One {item.name.lower()} for {price} copper.' if buying else
            f'Thank you. Here’s {price} copper for the {item.name.lower()}.')
