"""Optional schema-3 district records. A district owns one bounded company."""
from .frontier_sites import SITES
from .road_companies import REGIONAL


def valid(raw):
    from .justice import valid as valid_watch
    if not valid_watch(raw):
        return False
    rows=raw.get("frontier",{})
    if not isinstance(rows,dict):
        return False
    required={"town","faction","name","sites","doors","roster","captives","jobs",
              "member","rank","camp","heat","truce","parley","raided","warned",
              "loot","stores","sentence","cleared","cant"}
    people=raw.get("npcs",{})
    for sid,d in rows.items():
        if (not isinstance(d,dict) or not required<=d.keys() or sid!=d["town"]
                or sid not in raw.get("settlements",{})):
            return False
        if any(not isinstance(d[k],dict) for k in ("sites","doors","captives","jobs","loot","stores")):
            return False
        if not (d["sites"].keys()==d["doors"].keys() and set(d["sites"])<=SITES.keys()):
            return False
        if any(not isinstance(uid,str) or not uid.startswith("structure:") for uid in d["sites"].values()):
            return False
        if any(not isinstance(xy,list) or len(xy)!=2 or not all(type(v) is int for v in xy)
               for xy in d["doors"].values()):
            return False
        if (not isinstance(d["roster"],list) or len(d["roster"])>32
                or any(not isinstance(u,str) or u not in people for u in d["roster"])
                or len(set(d["roster"]))!=len(d["roster"])):
            return False
        if any(type(d[k]) is not int or d[k]<(-1 if k=="raided" else 0)
               for k in ("rank","heat","truce","sentence","raided")):
            return False
        if (type(d["member"]) is not bool or d["member"]!=bool(d["rank"]) or
                d["heat"]>100 or d["rank"]>4 or type(d["cleared"]) is not bool):
            return False
        if d["camp"]!=d["doors"].get("captain_pavilion",[]):
            return False
        if d["camp"] and (not isinstance(d["faction"],str) or d["faction"] not in raw.get("factions",{})
                          or d.get("chief") not in d["roster"]):
            return False
        if (not isinstance(d.get("keys",[]),list)
                or any(k not in ("prison","stockade") for k in d.get("keys",[]))
                or any(d.get(k) and d[k] not in d["roster"] for k in ("courier","poacher","parley","warned"))):
            return False
        requests = d.get("requests", {})
        promises = d.get("promises", {})
        allowed = {"pike", "supplies"}
        if "tradition" in d:
            style = d["tradition"]
            if not isinstance(style, str) or style not in REGIONAL:
                return False
            allowed.add(REGIONAL[style].request)
        if (not isinstance(requests, dict) or set(requests) - allowed
                or any(v not in ("active", "paid") for v in requests.values())
                or requests and not d["camp"]):
            return False
        if requests.get("core:tide_catch") == "active":
            if type(d.get("catch_after")) is not int or not 0 <= d["catch_after"] <= raw.get("clock_minute", 0):
                return False
        elif "catch_after" in d:
            return False
        if not isinstance(promises, dict) or set(promises) - set(d["roster"]):
            return False
        for agreement in promises.values():
            if (not isinstance(agreement, dict) or set(agreement) != {"status", "item", "quantity"}
                    or agreement["status"] not in ("active", "paid", "failed")
                    or not isinstance(agreement["item"], str) or ":" not in agreement["item"]
                    or type(agreement["quantity"]) is not int or not 1 <= agreement["quantity"] <= 20
                    or agreement["quantity"] > 1 and agreement["item"] != "core:copper_coin"):
                return False
        from .bounty_board import valid as valid_warrants
        if not valid_warrants(d):
            return False
        if d["jobs"] and not d["camp"]:
            return False
        effects=d.get("effects",{})
        if (type(d.get("evidence_open",False)) is not bool or not isinstance(effects,dict)
                or not isinstance(d.get("evidence_box",""),str)
                or effects and ("player" not in d["captives"] or not d.get("evidence_box"))
                or any(not isinstance(i,str) or ":" not in i or type(n) is not int or n<=0
                       for i,n in effects.items())):
            return False
        rooms=set()
        for uid,c in d["captives"].items():
            if (uid!="player" and uid not in d["roster"] or not isinstance(c,dict)
                    or c.get("site") not in ("prison","stockade") or c["site"] not in d["sites"]
                    or not isinstance(c.get("room"),str) or not c["room"] or c["room"] in rooms):
                return False
            rooms.add(c["room"])
        if not (set(d["jobs"])<={"ring","rescue","bounty","clear"}
                and all(s in ("active","paid","failed") for s in d["jobs"].values())):
            return False
        if any(not isinstance(i,str) or ":" not in i or type(v) is not int or v<1
               for k in ("loot","stores") for i,v in d[k].items()):
            return False
    return True
