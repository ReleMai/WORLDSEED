"""Fitted sleeves, handwear and leggings follow each projected limb."""
from math import hypot
from .character_attire import INK, HIDE, WOOL, BRASS, FABRIC, MAIL, ramp
from .garment_patterns import INDIGO, OXBLOOD
from .player_sprites import STARTER_DYES, starter_shoe_style
from .material_finishes import color

LINEN=(200,185,153)
CANVAS=(111,106,93)

# Midtones from the two painted models. A custom dye changes only the cloth.
TUNICS = {'hearth': ((34, 102, 114), (38, 112, 123)),
          'forester': ((46, 110, 88), (31, 82, 59)),
          'watch': ((58, 85, 171), (34, 65, 141))}
BINDING = {'hearth': (202, 148, 44), 'forester': (175, 125, 47), 'watch': (190, 146, 44)}
BREECHES = {'hearth': ramp((46, 61, 77)), 'forester': ramp((147, 66, 35)),
            'watch': ramp((37, 49, 74))}
BOOTS = {'hearth': ramp((134, 66, 44)), 'forester': ramp((99, 61, 44)),
         'watch': ramp((49, 43, 49))}
CREAM = ramp((226, 214, 187))


def tunic_color(f):
    if material := f.look.material('shirt'):
        return color(material, f.look.tunic)
    if f.binding and f.look.tunic == STARTER_DYES[f.style]:
        return TUNICS[f.style][f.female]
    return f.look.tunic


def starting_clothes(f, at, w, waist, hem, front):
    """The origin's cut follows the actor's pose. Armor and uniforms take precedence."""
    cut = f.look.clothes
    p = f.cloth

    def panel(color, *pts):
        f.poly(color, *(at(*pt) for pt in pts), border=INK)

    def stitch(color, *pts, width=1):
        f.line(color, *(at(*pt) for pt in pts), w=width)

    if cut == "trail_mantle" and f.binding:
        # This mantle wraps across the chest and splits below the belt.
        if f.y >= 0:
            fold = max(-waist+1, front-waist//2)
            stitch(f.binding, (front+3,4), (fold,10), (front,21), (front-2,26+hem))
            stitch(f.binding, (front,21), (front+2,26+hem))
            f.dot(BRASS,at(fold,10),2)
    elif cut == "trail_mantle":
        panel(p[2], (-w-2,8), (-w+1,3), (-4,0), (0,4), (4,0), (w,4), (w+2,9),
              (w-2,13), (2,11), (0,13), (-w+2,14))
        stitch(p[4], (-w,7), (-4,2), (0,6), (5,2), (w,6))
        stitch(WOOL, (-w,10), (-w+2,13), (0,10), (w-3,11), (w,9))
        if f.y >= 0:
            f.dot(INK,at(front,9),3)
            f.dot(BRASS,at(front,9),2)
    elif cut == "field_smock":
        panel(p[3], (-waist,22), (waist,22), (waist+4,29+hem), (0,31+hem), (-waist-4,29+hem))
        for x in range(-waist+2,waist,4):
            stitch(p[2], (x,24), (x+x//3,26+hem))
        binding = f.binding or LINEN
        for y in (25+hem,28+hem):
            stitch(binding, (-waist-2,y), (0,y+1), (waist+2,y))
        stitch(binding, (-w+2,6), (0,11), (w-2,6), width=2)
        if f.binding:
            for x in range(-waist,waist,4):
                stitch(binding, (x-1,26+hem), (x+1,28+hem), (x+3,26+hem))
    elif cut == "potter_apron":
        # A clay-stained linen half-apron ties at the back of the village smock.
        q = ramp((192,142,96))
        stitch(q[1], (-waist,20), (waist,20), width=3)
        stitch(q[5], (-waist,19), (waist,19))
        if f.y >= 0:
            panel(q[3], (-waist,21), (waist,21), (waist+1,35), (0,37), (-waist-1,35))
            stitch(q[2], (-waist+2,22), (-waist+1,33))
            stitch(q[4], (waist-2,22), (waist-1,32))
            stitch(LINEN, (-waist,33), (0,35), (waist,33))
            for x, y in ((-3,26), (-4,28), (2,31), (3,31)):
                f.dot(q[1], at(x,y))
        else:
            stitch(q[4], (-4,28), (0,20), (4,26), width=2)
            f.dot(q[2], at(0,21), 2)
    elif cut == "work_apron":
        q = ramp((146,89,52))
        for side in (-1,1):
            stitch(q[1], (side*6,2), (side*4 if f.y>=0 else -side*6,18), width=3)
            stitch(q[4], (side*6,2), (side*4 if f.y>=0 else -side*6,18))
        if f.y >= 0:
            panel(q[3], (-5,10), (5,10), (waist,21), (waist+1,37), (-waist-1,37), (-waist,21))
            stitch(q[4], (-4,11), (4,11))
            if f.style and f.shirt == 'core:linen_shirt' and not f.look.uniform:
                stitch(p[3], (-waist,35), (waist,35), width=2)
                stitch(p[4], (-waist,34), (waist,34))
            else:
                stitch(q[2], (-waist+1,35), (waist-1,35))
            panel(q[2], (-5,26), (4,26), (4,31), (-5,31))
            stitch(WOOL, (-4,27), (3,27))
            for x in (-4,4):
                f.dot(BRASS,at(x,12))
    elif cut == "runner_wrap":
        # The crew's heraldry sits over a personal sash in the chosen dye.
        p = ramp(f.look.tunic)
        if not f.look.uniform:
            panel(p[1],(-w,5),(0,8),(w,4),(w-3,12),(0,15),(-w+2,10))
            stitch(p[4],(-w+2,7),(0,11),(w-1,6),width=2)
        panel(p[2],(-waist-1,19),(-waist+4,20),(-waist+1,35),(-waist-3,32))
        stitch(p[4],(-waist,24),(-waist,32))
        stitch(p[2],(-waist,20),(waist,15),width=3)
        stitch(p[4],(-waist,19),(waist,14))
    elif cut == "city_doublet":
        for side in (-1,1):
            panel(p[2],(side*4,1),(side*w,4),(side*(w+2),10),(side*(w-5),10))
            stitch(BRASS,(side*4,2),(side*(w-1),5),(side*w,8))
            stitch(f.binding or p[5], (side*(w-3),10), (side*3,19), (side*3,27+hem))
            if f.y >= 0:
                for y in (11,14,17):
                    f.dot(BRASS,at(front+side*2,y))
        stitch(BRASS, (-waist-2,25+hem), (0,26+hem), (waist+2,25+hem))


def mid(a,b,t):
    return tuple(round(x+(y-x)*t) for x,y in zip(a,b))


def band(f,a,b,t,r,color,w=1):
    """A seam across the limb. Its corners turn with elbow or knee flexion."""
    x,y=mid(a,b,t)
    dx,dy=b[0]-a[0],b[1]-a[1]
    scale=r/max(1,hypot(dx,dy))
    u,v=round(dy*scale),round(-dx*scale)
    f.line(color,(x-u,y-v),(x+u,y+v),w=w)


def _breeches(f, side, hip, knee, ankle, p):
    x,y = knee
    if f.style == 'hearth':
        f.poly((125, 65, 42), (x-4,y-3), (x+3,y-4), (x+4,y+2), (x-3,y+3), border=p[1])
        for dx in (-2,0,2):
            f.line(HIDE,(x+dx,y-2),(x+dx,y-1))
    elif f.style == 'forester':
        for centre in (mid(hip,knee,.62), knee, mid(knee,ankle,.28)):
            a,b = centre
            f.line(p[1], (a-3,b), (a,b+3), (a+3,b))
            f.line(p[4], (a-3,b), (a,b-3), (a+3,b))
    else:
        # The outseam turns with the leg as the fabric stretches over the knee.
        offset = side * (-3 if f.y < 0 else 3)
        f.line(BINDING['watch'], (hip[0]+offset,hip[1]), (x+offset,y), (ankle[0]+offset,ankle[1]))


def leg_layer(f,side,hip,knee,ankle,toe):
    kind=f.gear.get('legs')
    # The wanderer base has charcoal breeches and low shoes even with
    # empty slots. This is visual cloth only, never an inventory entry.
    player = f.look.player or f.look.resident
    bare = not kind and not player
    foot_slot = 'left_foot' if side>0 else 'right_foot'
    foot=f.gear.get(foot_slot)
    winter=kind=='core:layered_winter_trousers'
    gaiters=kind=='core:reinforced_gaiters'
    from .field_gear import swatch
    breeches = f.style and kind == 'core:canvas_trousers'
    shoe_style = starter_shoe_style(f.style,foot)
    p = BREECHES[f.style] if breeches else ramp(swatch(
        f.pg,kind,FABRIC.get(kind,(84,74,73) if player else CANVAS if bare else (78,77,86))))
    boot = BOOTS[shoe_style] if shoe_style else ramp(swatch(
        f.pg,foot,FABRIC.get(foot,(103,66,45) if player else HIDE)))
    if material := f.look.material('legs'):
        p = ramp(color(material, p[3]))
    if material := f.look.material(foot_slot):
        boot = ramp(color(material, boot[3]))
    cropped = (player and f.female and not kind) or (breeches and f.style == 'hearth')
    shin=f.skin if bare or cropped else p
    f.bone(hip,knee,6,5,p)
    f.dot(INK,knee,5)
    f.dot(shin[3],knee,4)
    f.bone(knee,ankle,4,3,shin)
    if bare:
        band(f,hip,knee,.78,5,p[1],2)
        band(f,hip,knee,.71,5,p[4])
    else:
        if winter:
            for t in (.44,.63,.82):
                band(f,hip,knee,t,5,p[1],2)
                band(f,hip,knee,t-.07,5,p[4])
        elif kind=='core:leather_leggings':
            f.bone(mid(hip,knee,.66),knee,4,5,ramp((95,47,29)))
            band(f,hip,knee,.72,5,p[4])
        f.dot(p[2],knee,4)
        x,y=knee
        f.line(p[4],(x-3,y),(x,y-2),(x+2,y-2))
        f.line(p[1],(x-2,y+2),(x+2,y+1))
        if gaiters:
            f.bone(knee,ankle,5,4,p)
            f.bone(knee,mid(knee,ankle,.88),4,3,p)
            for t in (.18,.7):
                band(f,knee,ankle,t,5,p[1],2)
                a,b=mid(knee,ankle,t)
                f.dot(BRASS,(a+side*2,b),1)
        elif winter:
            band(f,knee,ankle,.47,5,WOOL,4)
            band(f,knee,ankle,.52,4,CREAM[5])
    if cropped:
        cuff = .43 if f.female else .62
        f.bone(knee,mid(knee,ankle,cuff),5,4,p)
        band(f,knee,ankle,cuff,4,p[1],2)
        band(f,knee,ankle,cuff-.05,4,p[4])
    if breeches:
        _breeches(f,side,hip,knee,ankle,p)
    if foot:
        high=foot=='core:walking_boot'
        start=mid(knee,ankle,.4 if high else .78 if shoe_style else .85)
        f.bone(start,ankle,4,3,boot)
        band(f,start,ankle,0,4,boot[4],2)
        if high:
            for t in (.23,.48,.73):
                band(f,start,ankle,t,2,boot[5])
        if shoe_style == 'hearth':
            band(f,start,ankle,.55,2,BINDING['hearth'])
        elif shoe_style == 'watch':
            band(f,start,ankle,.55,4,boot[4],2)
            a,b = mid(start,ankle,.55)
            f.d.rect(f.image,BRASS,(a-2,b-2,5,4),1)
        elif shoe_style == 'forester':
            band(f,start,ankle,0,5,(85,89,51),3)
            for t in (.4,.72):
                band(f,start,ankle,t,4,boot[1],2)
                band(f,start,ankle,t,4,boot[4])
        elif high:
            for t in (.32,.67):
                band(f,start,ankle,t,4,boot[1])
                a,b=mid(start,ankle,t)
                f.dot(BRASS,(a+side*2,b))
    x,y=ankle
    tip=round(f.x*5)+side*2
    floor=min(95,toe[1])
    left,right=x-4+min(tip,0),x+4+max(tip,0)
    unshod = not foot and (not player or 'left_foot' in f.gear or 'right_foot' in f.gear)
    shoe=f.skin if unshod else boot
    f.poly(shoe[2],(x-3,y-1),(x+3,y-1),(right,floor-3),(right,floor),
           (left,floor),(left,floor-3),border=INK)
    f.line(shoe[4],(x-2+tip,floor-3),(x+tip,floor-4),(x+2+tip,floor-3))
    if unshod:
        for dx in (-2,0,2):
            f.dot(shoe[3],(x+tip+dx,floor-1))
    else:
        f.line(boot[1],(left+1,floor-1),(right-1,floor-1))
    # A bent or distant shin must stay behind the other leg, coat and hands.
    leg_slot = 'left_leg' if side > 0 else 'right_leg'
    if guard := f.gear.get(leg_slot):
        from .leg_fittings import shin_guard
        shin_guard(f.pg, f.image, guard, f.look.material(leg_slot), knee, ankle)


def sleeve(f,shoulder,elbow,hand,side):
    body=f.body
    winter=body=='core:pasture_winter_coat'
    sleeved=f.coat or body=='core:quilted_jerkin'
    rolled = (f.look.player or f.look.resident) and (not f.female or body=='core:leather_vest')
    p=f.jacket if sleeved else f.sleeve if f.shirt or rolled else f.skin
    if f.service:
        p = f.cloth
    elif (f.look.player or f.look.resident) and body=='core:leather_vest':
        p = ramp((89,123,103))
    f.bone(shoulder,elbow,6 if sleeved else 5,4,p)
    f.dot(p[1],shoulder,5)
    f.dot(p[3],shoulder,4)
    x,y=shoulder
    f.line(p[4],(x-3,y),(x-1,y-3),(x+2,y-3))
    if body in MAIL or body=='core:hardened_leather_cuirass':
        a=f.jacket
        f.poly(a[2],(x-6,y+2),(x-4,y-5),(x+3,y-5),(x+6,y+1),(x,y+5),border=INK)
        f.line(a[5],(x-4,y),(x-3,y-3),(x+1,y-3))
        if body in MAIL:
            f.line(a[1],(x-5,y),(x,y+2),(x+5,y))
            if body == 'core:marshal_plate':
                f.line(BRASS,(x-5,y+1),(x,y+3),(x+5,y+1))
        f.dot(BRASS,(x,y+2))
    elif sleeved:
        for t in (.46,.75):
            band(f,shoulder,elbow,t,4,p[2],2)
            band(f,shoulder,elbow,t-.06,4,p[4])
    long_sleeve = f.binding and f.female and f.style in ('forester', 'watch')
    f.bone(elbow,hand,5 if f.coat else 4,3,p if f.coat or long_sleeve else f.skin)
    if f.shirt or sleeved or rolled:
        band(f,shoulder,elbow,.97,4,INK,2)
        if f.binding:
            a,b = (elbow,hand) if long_sleeve else (shoulder,elbow)
            trim = CREAM[3] if f.style == 'watch' else p[2] if f.style == 'hearth' else f.binding
            band(f,a,b,.78,4,trim,3)
        else:
            band(f,shoulder,elbow,.9,4,p[4])
    if f.coat:
        band(f,elbow,hand,.77,4,p[1],3)
        cuff = INDIGO if body=='core:sailcloth_travel_coat' else WOOL if winter else p[4]
        band(f,elbow,hand,.83,5,cuff,3)
    if f.shirt and sleeved:
        band(f,elbow,hand,.9 if f.coat else .15,4,f.cloth[4],2)
    forearm(f,elbow,hand,side)


def forearm(f,elbow,hand,side):
    """Fit an equipped cuff to the actual wrist, including a raised shield."""
    prefix = 'left_' if side > 0 else 'right_'
    if wrap := f.gear.get(prefix+'arm'):
        cloth = ramp(color(f.look.material(prefix+'arm'), FABRIC.get(wrap, WOOL)))
        end = mid(elbow,hand,.74)
        f.bone(elbow,end,4,3,cloth)
        for t in (.12,.42,.72):
            band(f,elbow,end,t,3,cloth[1])
            band(f,elbow,end,t+.1,3,cloth[5])
        band(f,elbow,end,.88,3,HIDE,2)
    slot = 'hands' if f.gear.get('hands') else prefix+'hand'
    gauntlet=f.gear.get(slot)
    if not gauntlet:
        return
    material = f.look.material(slot)
    g=ramp(color(material, FABRIC.get(gauntlet,HIDE)))
    short=gauntlet in ('core:riveted_work_gloves','core:wool_lined_mitts','core:leather_glove')
    start=mid(elbow,hand,.5 if short else .09)
    end=mid(elbow,hand,.84)
    f.bone(start,end,5,4,g)
    if gauntlet=='core:wool_lined_mitts':
        band(f,start,end,.15,6,WOOL,4)
    elif gauntlet=='core:plated_mining_gauntlets':
        band(f,start,end,.3,5,OXBLOOD,3)
        for t in (.12,.45,.8):
            band(f,start,end,t,5,g[1],2)
            band(f,start,end,t+.08,4,g[5])
    elif gauntlet=='core:layered_hunter_bracers':
        # At full flexion this raised seam can be the only visible layer.
        band(f,start,end,.09,5,g[5] if material else WOOL,2)
        band(f,start,end,.56,4,(67, 92, 46),3)
        for t in (.34,.8):
            band(f,start,end,t,5,HIDE,2)
            f.dot(BRASS,mid(start,end,t))
    else:
        for t in (.18,.8):
            band(f,start,end,t,4,g[1],2)
            f.dot(BRASS,mid(start,end,t))


def fingers(f, hand, side=None):
    if side is None:
        side = 1 if hand == f.grips.get(1) else -1
    gauntlet=f.gear.get('hands')
    slot = 'hands'
    if not gauntlet:
        # Workshop tools are composited after the fittings. Cover the
        # handle with the actual glove on this wrist when redrawing fingers.
        slot = 'left_hand' if side > 0 else 'right_hand'
        gauntlet = f.gear.get(slot)
    bare=not gauntlet or gauntlet.endswith('bracers')
    g=f.skin if bare else ramp(color(f.look.material(slot), FABRIC.get(gauntlet,HIDE)))
    x,y=hand
    f.dot(INK,hand,4 if bare else 5)
    f.dot(g[2],hand,3 if bare else 4)
    f.dot(g[4],(x-1,y-1),2)
    if not bare:
        # The thumbs turn inward as the torso turns away from the camera.
        thumb = side if f.y < 0 else -side
        f.dot(g[3], (x+thumb*3,y), 2)
    if gauntlet=='core:wool_lined_mitts':
        f.dot(g[3],(x,y+1),3)
    else:
        f.line(g[1],(x,y+1),(x+2,y+1))
        if not bare:
            for u in (-2,0,2):
                f.dot((208,212,221) if gauntlet=='core:riveted_work_gloves' else g[5],(x+u,y-1))


def undershirt(f,waist,w,at):
    """Neutral linen singlet and drawstring waist over knee-length shorts."""
    p=f.cloth
    def panel(color,*pts):
        f.poly(color,*(at(*pt) for pt in pts),border=INK)
    panel(p[2],(-w,3),(-6,1),(0,6),(6,1),(w,3),(w,10),(waist,20),(waist+3,28),
          (-waist-3,28),(-waist,20),(-w,10))
    f.line(p[4],at(-w+1,5),at(-5,3),at(0,7),at(5,3),at(w-1,5),w=2)
    f.line(p[3],at(-w+3,9),at(-waist+3,19),at(0,22),at(waist-3,21),w=4)
    f.line(p[4],at(-waist-1,25),at(0,26),at(waist+1,25))
    hem = color(f.look.material("legs"), FABRIC.get(f.gear.get("legs"),CANVAS))
    panel(hem,(-waist-2,27),(waist+2,27),(waist+3,33),(0,35),(-waist-3,33))
    if f.y>=0:
        f.line(WOOL,at(-2,32),at(0,28),at(3,31))
