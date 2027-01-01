"""Fittings in the health chart's own anatomical coordinates."""
from .anatomy_plate import Brush, INK, GOLD, LIGHT
from .character_attire import FABRIC, HIDE, ramp, held_art
from .material_finishes import color as tone
from worldseed.systems.gear_slots import storage_key


def _cuirass(b, p):
    b.shape(p[2], INK, (-33,62),(-17,55),(0,70),(17,55),(33,62),
            (29,106),(24,130),(28,153),(0,159),(-28,153),(-24,130),(-29,106))
    for b.side in (-1,1):
        b.fill(p[3],(0,72),(18,59),(29,64),(23,94),(19,124),(0,130))
        b.stroke(p[4],1.8,(0,73),(18,59),(29,64))
        b.stroke(p[1],2,(0,104),(17,100),(24,96))
        b.stroke(p[4],1,(0,106),(18,102),(24,98))
        b.shape(p[3],p[1],(22,61),(37,59),(47,72),(47,83),(32,80))
        b.stroke(p[5],1.6,(26,63),(37,61),(43,70),smooth=True)
        b.stroke(p[1],2,(31,75),(46,78))
        for x in (32,41):
            b.oval(GOLD,x,71+x*.1,1.4,1.4)
        for y in (112,122,132,142):
            b.stroke(p[1],2,(0,y+4),(22,y))
            b.stroke(p[4],1,(0,y+6),(22,y+2))
            b.oval(GOLD,19,y+5,1,1)
    b.side = 1
    b.stroke(p[1],3,(0,72),(0,146))
    for y in (79,88,97):
        b.oval(GOLD,0,y,1.4,1.4)


def _limb(b, gear, side, palette):
    b.side = -1 if side == "right" else 1

    def color(part):
        key = storage_key(gear, side+"_"+part)
        if key in gear:
            return palette(key)

    if p := color("leg"):
        b.shape(p[3],INK,(1,171),(29,169),(34,203),(27,246),(36,279),(29,326),
                (15,326),(8,285),(8,247),(3,214))
        b.fill(p[2],(25,178),(34,205),(26,245),(35,278),(26,319),(20,316),(23,255))
        b.stroke(p[4],1.4,(9,185),(12,215),(16,231))
        b.shape(p[2],p[1],(7,241),(18,233),(28,242),(26,255),(14,258))
        b.stroke(p[4],1.5,(10,246),(19,240),(26,245))
        for y in (266,298):
            b.stroke(p[1],4,(12,y),(31,y-3))
            b.oval(GOLD,24,y-2,1.6,1.6)
    if p := color("foot"):
        b.shape(p[2],INK,(11,285),(34,285),(30,328),(48,341),(47,352),(14,349))
        b.fill(p[3],(14,288),(26,288),(24,327),(42,344),(18,342))
        b.stroke(p[4],3,(12,287),(33,287))
        b.stroke(INK,3,(16,348),(45,350))
        for y in (304,319):
            b.stroke(p[1],4,(15,y),(29,y))
            b.stroke(GOLD,1,(23,y-2),(27,y-2),(27,y+2),(23,y+2),(23,y-2))
    if p := color("arm"):
        b.shape(p[3],INK,(40,117),(57,111),(67,155),(54,161))
        b.stroke(p[4],2,(48,116),(60,155))
        for y in (120,135,151):
            x=44+(y-120)*.33
            b.stroke(p[1],3,(x,y+4),(x+14,y))
            b.oval(GOLD,x+10,y+1,1,1)
    if p := color("hand"):
        b.shape(p[3],INK,(53,154),(66,150),(68,162),(76,180),(74,194),(58,197),
                (55,178),(50,184),(49,177),(56,166))
        b.stroke(p[4],2,(55,158),(65,155))
        for x in (59,64,69):
            b.stroke(p[1],1,(x,178),(x+1,194))
    if color("ring"):
        b.stroke(GOLD,2,(65,182),(69,181))
    if gear.get("earrings"):
        b.oval(GOLD,18,36,2.2,3.3)
        b.oval(INK,18,36,1.3,2.2)


def dress(pg, canvas, equipment, weapon, uniform=None, finishes=()):
    if not equipment and not weapon:
        return
    b = Brush(pg, canvas)
    materials = dict(finishes)

    def palette(key):
        return ramp(tone(materials.get(key), FABRIC.get(equipment[key], HIDE)))

    if equipment.get("legs"):
        p=palette('legs')
        b.shape(p[3],INK,(-26,146),(26,146),(33,192),(5,195),(0,182),
                (-5,195),(-33,192))
        b.stroke(p[1],7,(-26,151),(0,153),(26,151))
        b.stroke(GOLD,1.6,(-4,150),(4,150),(4,156),(-4,156),(-4,150))
        b.stroke(p[2],1,(0,157),(0,181))
    if equipment.get("body"):
        _cuirass(b,palette('body'))
        if uniform:
            trim = ramp(uniform.facing)
            b.shape(trim[3],INK,(-24,59),(-12,58),(20,127),(10,130))
            b.stroke(trim[4],1.5,(-14,59),(18,126))
            b.oval(GOLD,-11,72,4,4)
            b.oval(trim[1],-11,72,2,2)
    for side in ("right","left"):
        _limb(b,equipment,side,palette)
    b.side=1
    if equipment.get("head"):
        p=palette("head")
        b.shape(p[3],INK,(-20,38),(-21,12),(-12,2),(10,1),(21,12),(20,38),
                (15,42),(13,21),(-13,21),(-15,42))
        b.stroke(p[5],1.5,(-17,16),(-12,6),(-1,3),smooth=True)
        b.stroke(p[1],5,(-19,21),(0,19),(19,21))
        b.stroke(p[4],1.4,(-19,19),(0,17),(19,19))
        for x in (-15,-8,0,8,15):
            b.oval(GOLD,x,20+abs(x)/12,1,1)
    if equipment.get("neck"):
        b.stroke(INK,10,(-14,54),(0,60),(14,54))
        b.stroke(palette('neck')[3],8,(-14,54),(0,60),(14,54))
    if equipment.get("necklace"):
        b.stroke(GOLD,1.5,(-14,56),(-11,70),(0,84),(11,70),(14,56))
        b.oval(GOLD,0,85,3,4)
        b.oval(LIGHT,-.7,84,1,1)
    if equipment.get("abdomen"):
        b.stroke(INK,11,(-25,144),(0,147),(25,144))
        b.stroke(palette('abdomen')[3],8,(-25,144),(0,147),(25,144))
        b.stroke(GOLD,2,(-5,143),(5,143),(5,151),(-5,151),(-5,143))
    for iid, side in ((weapon or equipment.get("hand"),-1),(equipment.get("offhand"),1)):
        if iid:
            # This plate has room for the detailed crest. The in-world
            # silhouette is much smaller and its grip has a different pivot.
            shield=side>0
            material=materials.get('offhand' if shield else 'hand','')
            image=held_art(pg,iid,shield,detail=8,material=material)
            if not image:continue
            rect=image.get_rect()
            if shield:
                rect.center=b.point(55,172)
            else:
                rect.midbottom=b.point(-65,191)
            canvas.blit(image,rect)
