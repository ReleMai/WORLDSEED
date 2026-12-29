"""Trading, gift and personal transaction techniques. All quotes are observational."""


def _offers(title, names, tags, text):
    return title,tuple((name,text.format(kind=tag.replace("_"," "),rank="{rank}"),tag)
                       for name,tag in zip(names,tags,strict=True))


GIFTS = ("medical","clothing","tool","seed","herb")
WANTED = ("medicine","tool","clothing","seed","fuel")
MARKET_BUYS = ("weapon","armor","tool","medicine","seed")
MARKET_SALES = ("food","herb","plant","material","resource")
COMMERCE = {
    "etiquette": (
        _offers("Visiting gifts", ("Care Package","Winter Coat","Useful Present","Garden Gift","Herbal Bouquet"),
                GIFTS, "Unlock {kind} gifts worth up to 10 copper per rank."),
        ("Hospitality", (
            ("Good Host","+1 trust per rank on giving food.","food"),
            ("Shared Cup","+1 trust per rank on giving a drink.","drink"),
            ("Home Cooking","+1 affection per rank for cooked gifts.","cooked"),
            ("First Help","+1 affection per rank for medical gifts.","care"),
            ("Kind Hands","Gifts reduce fear by 2 per rank.","peace"))),
        ("Timely relief", (
            ("In Need","+1 trust per rank for a needed gift.","need"),
            ("Break Bread","+2 familiarity per rank on feeding the hungry.","hunger"),
            ("Last Drop","+2 familiarity per rank on quenching thirst.","thirst"),
            ("Relief Work","Gain {rank} XP for meeting a need.","relief"),
            ("Helping Hand","Repair {rank} lost trust on giving a gift.","mend"))),
        ("Proper presents", (
            ("Hand Delivered","+1 familiarity per rank on every gift.","name"),
            ("Generous Gesture","+1 affection per rank for gifts worth 10 or more.","fine"),
            ("Little Kindness","+1 affection per rank for gifts worth under 5.","token"),
            ("Professional Courtesy","+1 trust per rank when gifting a tool.","trade"),
            ("Public Service","+1 trust per rank when gifting a guard.","watch"))),
    ),
    "trading": (
        _offers("Market supply", ("Arms Contract","Quartermaster","Tool Order","Apothecary","Grower's Almanac"),
                MARKET_BUYS,"Save 1% per rank on {kind} purchases at market."),
        _offers("Export routes", ("Food Stall","Remedy Chest","Greengrocer","Merchant Factors","Raw Stock"),
                MARKET_SALES,"Earn 1% more per rank selling {kind} goods at market."),
        ("Lot sizes", (
            ("Wholesale","Save 1% per rank on market orders of five or more.","bulk"),
            ("Clearance","Earn 1% more per rank selling at least five at market.","wholesale"),
            ("Replenish","Earn 1% more per rank supplying a market with no stock.","scarce"),
            ("Surplus","Save 1% per rank when market stock reaches 30.","glut"),
            ("Sample Goods","Save 1% per rank buying one unit at market.","one"))),
        ("Business ties", (
            ("Licensed Dealer","Trade with residents at {rank} less trust.","dealer"),
            ("Letters of Credit","Personal trade tolerates {rank} more local heat.","credit"),
            ("Introductions","A personal sale earns {rank} familiarity.","face"),
            ("Custom Orders","Selling a needed job input earns {rank} trust.","orders"),
            ("Long Receipt","Gain {rank} XP on personal trades worth 25 copper or more.","value"))),
    ),
    "haggling": (
        _offers("Daily bargains", ("Pantry List","Thirst Quencher","Harvest Stock","Travel Kit","Cut Price"),
                ("food","drink","seed","tool","weapon"),"Save 1% per rank buying {kind} goods from people."),
        ("Buyer's leverage", (
            ("Overstock","Save 1% per rank buying from a personal stack of 3 or more.","stack"),
            ("Shop Floor Price","Save 1% per rank buying from a merchant.","merchant"),
            ("Market Day","Save 1% per rank buying personally in daylight.","day"),
            ("Closing Time","Save 1% per rank buying personally at night.","night"),
            ("Insider Deal","Save 1% per rank buying from a friend.","friend"))),
        ("Hard bargaining", (
            ("Luxury Buyer","Save 1% per rank buying items worth 25 copper or more.","rich"),
            ("Small Change","Save 1% per rank buying items worth under 25.","small"),
            ("Hard Times","Save 1% per rank buying from a resident below 15 copper.","poor"),
            ("Price Match","Save 1% per rank buying local workers’ products.","local"),
            ("Regular Patron","Save 1% per rank with 16 familiarity.","known"))),
        ("Goodwill", (
            ("Pay Promptly","Buying goods worth 10 copper or more earns {rank} trust.","paid"),
            ("Repeat Customer","Earn {rank} familiarity on a personal purchase.","repeat"),
            ("Fair Dealing","Buying privately dispels {rank} fear.","fair"),
            ("Supporting Farmers","Buying from farmers earns {rank} affection.","farmer"),
            ("Merchant's Peace","Buying from merchants restores {rank} lost trust.","peace"))),
    ),
    "appraisal": (
        _offers("Find a buyer", ("Field Remedies","Spare Implements","Secondhand Clothes","Seed Exchange","Hearth Supply"),
                WANTED,"Residents can buy one spare {kind} item worth up to 10 copper per rank."),
        _offers("Maker's marks", ("Weave Count","Tanner's Mark","Metal Grade","Mason's Eye","Grain Pattern"),
                ("cloth","leather","metal","stone","wood"),"Gain 1% per rank selling {kind} goods privately."),
        _offers("Condition", ("Kitchen Test","Cut of Meat","Fine Edge","Stitch Count","Rare Specimens"),
                ("cooked","protein","weapon","armor","rare_botanical"),"Gain 1% per rank selling {kind} items privately."),
        ("Expert valuation", (
            ("Resolve Doubt","Gain 1% per rank selling to suspicious buyers.","doubt"),
            ("Workshop Quote","Gain 1% per rank selling required job inputs privately.","input"),
            ("Trade Valuation","Gain 1% per rank selling to merchants.","market"),
            ("Provenance","Selling crafted components earns {rank} trust.","proof"),
            ("Fast Sale","Gain {rank} XP selling personal goods worth at least 10 copper.","sale"))),
    ),
}


def _matches(item,tag):
    return item.category==tag or tag in item.tags


def adjust_price(sim,sid,item,buy,unit,extra):
    """Round to whole copper without crossing the market midpoint."""
    if not extra:
        return unit
    if sid in sim.state.settlements:
        fair=sum(sim.economy.trade_price(sid,item.id,b) for b in (False,True))//2
    else:
        fair=item.base_value
    fair=max(1,fair)
    change=(unit*extra+99)//100
    if buy:
        return max(min(unit,fair),unit-change)
    return min(max(unit,fair),unit+change)


def accepted(state,npc,item,gift):
    from .talents import power
    if not gift and npc.inventory.get(item.id,0):
        return False
    skill = "etiquette" if gift else "appraisal"
    return any(max(1,item.base_value)<=10*power(state,skill,tag)
               for tag in (GIFTS if gift else WANTED) if _matches(item,tag))


def market_edge(state,town,item,buy,amount):
    from .talents import power
    def p(tag):
        return power(state,"trading",tag)
    stock = town.stocks.get(item.id,0)
    if buy:
        extra = p("glut")*(stock>=30)+p("one")*(amount==1)+p("bulk")*(amount>=5)
    else:
        extra = p("scarce")*(stock==0)+p("wholesale")*(amount>=5)
    return extra+sum(p(k) for k in (MARKET_BUYS if buy else MARKET_SALES) if _matches(item,k))


def personal_edge(sim,npc,item,buy,n):
    from .talents import power
    def p(tag):
        return power(sim.state,"haggling" if buy else "appraisal",tag)
    job=sim.registry.settlement_processes.get(npc.assigned_process_id)
    if buy:
        rel=npc.relationships.get("player",{})
        return (sum(p(k) for k in ("food","drink","seed","tool","weapon") if _matches(item,k))
                + p("stack")*(n>=3)+p("merchant")*(npc.occupation=="merchant")
                + p("day" if 6<=sim.clock.minute//60%24<18 else "night")
                + p("friend")*(max(rel.get("trust",0),rel.get("affection",0))>=25)
                + p("rich" if item.base_value>=25 else "small")+p("poor")*(npc.wealth<15)
                + p("local")*bool(job and item.id in job.outputs)+p("known")*(rel.get("familiarity",0)>=16))
    return (sum(p(k) for k in ("cloth","leather","metal","stone","wood","cooked","protein",
                               "weapon","armor","rare_botanical") if _matches(item,k))
            + p("doubt")*("suspicious" in npc.traits)+p("input")*bool(job and item.id in job.inputs)
            + p("market")*(npc.occupation=="merchant"))


def gift_effects(sim,npc,item,rel,needed):
    from .talents import power
    from .social_actions import adjust,award
    def p(tag):
        return power(sim.state,"etiquette",tag)
    food = item.nutrition>0
    drink = "drink" in item.tags or item.id=="core:clean_water"
    recovery = min(max(0,-rel.get("trust",0)),p("mend"))
    adjust(rel,"trust",recovery+p("food")*food+p("drink")*drink+p("need")*needed
           +p("trade")*_matches(item,"tool")+p("watch")*(npc.occupation=="guard"))
    adjust(rel,"affection",p("cooked")*_matches(item,"cooked")+p("care")*_matches(item,"medical")
           +p("fine")*(item.base_value>=10)+p("token")*(item.base_value<5))
    adjust(rel,"familiarity",p("name")+2*p("hunger")*(food and npc.hunger>=45)
           +2*p("thirst")*(drink and npc.thirst>=45))
    adjust(rel,"fear",-2*p("peace"))
    if needed:
        award(sim,p("relief"))


def deal_effects(sim,npc,item,buy,price):
    from .talents import power
    from .social_actions import adjust,award
    def p(tag):
        return power(sim.state,"haggling" if buy else "appraisal",tag)
    rel=npc.relationships.setdefault("player",{})
    if price>=25:
        award(sim,power(sim.state,"trading","value"))
    if buy:
        if npc.occupation=="merchant":
            adjust(rel,"trust",min(p("peace"),max(0,-rel.get("trust",0))))
        adjust(rel,"trust",p("paid")*(item.base_value>=10))
        adjust(rel,"familiarity",p("repeat"))
        adjust(rel,"fear",-p("fair"))
        adjust(rel,"affection",p("farmer")*(npc.occupation=="farmer"))
    else:
        job=sim.registry.settlement_processes.get(npc.assigned_process_id)
        if item.base_value>=10:
            award(sim,p("sale"))
        adjust(rel,"trust",p("proof")*_matches(item,"craft_component")
               +power(sim.state,"trading","orders")*bool(job and item.id in job.inputs))
        adjust(rel,"familiarity",power(sim.state,"trading","face"))
