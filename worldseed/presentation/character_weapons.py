"""Held tools and weapons projected from the grip, including the bowstring."""
from math import cos, hypot, sin

from .character_attire import BRASS, HIDE, INK, WOOL, METAL, ramp, held_art
from .material_finishes import color as finish_color

FLINT = (148,134,122)
STEEL = (172,196,208)
BRONZE = (183,132,77)
OAK = (167,100,55)
IRON = (127,136,148)
BOWS = {'short_bow':(17, HIDE), 'hunting_reflex_bow':(21, OAK),
        'trail_bow':(22, OAK), 'brigand_bow':(18,HIDE),
        'recurve_hunting_bow':(23, BRONZE)}
SLINGS = {'sling','weighted_hide_sling'}
# Non-weapon implements issued to named workers between jobs.
IMPLEMENTS = {'bone_awl':14,'bone_needle':13,'crude_hoe':27,'digging_stick':29,'reed_rod':41,
              'bookbinders_needle':14,'book':12,'parchment':13,'ceramic_pestle':17,
              'grooved_mill_pestle':21,'bone_hand_shears':18,'root_lifting_spade':31}
# Profile, grip-to-tip distance and material. The grip is the hand pivot
# irrespective of item icon orientation, transparent padding or zoom level.
TWO_HAND_GRIPS = {"greatsword", "greataxe", "sledgehammer", "felling_axe",
                  "crafted_pick", "stone_pick", "iron_pick", "heavy_quarry_pick", "steel_pick"}
HEAVY_TOOLS = {'heavy_quarry_pick':('pick',32,STEEL), 'felling_axe':('axe',31,IRON)}
PROFILES = {
    'greatsword':('sword',39,STEEL), 'greataxe':('axe',34,IRON),
    'sledgehammer':('hammer',34,IRON),
    'watch_pike':('spear',41,STEEL), 'thorn_pike':('barb',38,IRON),
    'hook_blade':('sword',29,IRON),
    'hollow_crown':('sword',33,(154,172,189)),
    'alder_cane':('staff',32,BRONZE), 'gaoler_mace':('mace',29,IRON),
    'ruby_sword':('sword',34,(180,74,77)), 'gilt_stiletto':('knife',18,BRASS),
    'stores_axe':('axe',27,STEEL), 'red_hatchet':('axe',21,(145,62,52)),
    'crafted_sword':('sword',32,(173,169,151)), 'iron_sword':('sword',30,IRON),
    'steel_sword':('sword',35,STEEL), 'stone_knife':('knife',17,FLINT),
    'crude_knife':('knife',14,(182,165,142)), 'stone_flake':('flake',10,(148,145,147)),
    'antler_throwing_dart':('dart',17,WOOL), 'wooden_spear':('spear',37,OAK),
    'barbed_hunting_spear':('barb',40,IRON), 'fishing_spear':('spear',34,FLINT),
    'folding_pole_spear':('jointed',39,STEEL), 'barbed_fishing_trident':('trident',39,IRON),
    'horn_shod_staff':('staff',36,WOOL), 'basalt_head_mace':('mace',27,(102,96,98)),
    'club':('club',28,OAK), 'stone_axe':('axe',24,FLINT),
    'stone_hammer':('hammer',22,FLINT), 'stone_pick':('pick',21,FLINT),
    'crafted_pick':('pick',24,(165,143,121)), 'steel_pick':('pick',27,STEEL),
    'iron_pick':('pick',25,IRON),
}


def _core(iid):
    return iid.removeprefix('core:') if iid.startswith('core:') else ''


def grip(f, side, reach, height, spread):
    """Keep a held object clear of the hips during the arm's backswing."""
    weapon = _core(f.gear.get('hand', ''))
    action = f.pose.action
    if f.prone or action in ('work','downed'):
        return reach,height,spread
    if weapon in BOWS or weapon=='sling':
        if action in ('aim','strike'):
            # The rear hand nocks an arrow, or pulls the sling's second cord.
            return (23,32,7) if side<0 else (4,32,7)
        if side<0:
            return max(14,reach),max(18,height),spread
    if side>0 and f.gear.get('offhand'):
        if f.x>0 and f.y<0:
            # Carry the shield outside the shoulder in the rear three-quarter
            # view. A forward reach would place the entire buckler behind us.
            return -1,min(23,max(18,height)),24
        if f.x<0 and f.y>0:
            # On the opposite diagonal the near arm carries the shield at
            # the flank. A centred tower shield would swallow the torso.
            return 7 if action=='guard' else 2,max(19,height),23
        return (22 if action=='guard' else max(15,reach)),max(19,height),spread
    if side<0 and weapon:
        short = weapon in SLINGS or PROFILES.get(weapon,('',IMPLEMENTS.get(weapon,30)))[1] < 20
        if f.x<0 and f.y>0:
            reach=max(18,reach)
        return max(13 if short else 10,reach),max(14,height),spread
    return reach,height,spread


def wrist(f, side, hand):
    """Raise a long item when crouched so it never lifts the foot line."""
    iid=f.gear.get('offhand' if side>0 else 'hand','')
    if not iid or f.prone:
        return hand
    name=_core(iid)
    if side>0:
        from .character_shields import SHIELDS
        extent=SHIELDS.get(iid,('',0,34))[2]//2
    elif name in BOWS:
        extent=BOWS[name][0]+2
    elif name in SLINGS:
        extent=25
    else:
        extent=22 if PROFILES.get(name,('',0))[1] >= 34 else 12
    return hand[0],min(hand[1],90-extent)


def _toward(f):
    return (1 if f.x > 0 else -1) if f.x else (-1 if f.y > 0 else 1)


def blade_hand(f, hand):
    """Keep the blade visible by leaving room in front of the wrist."""
    name = _core(f.gear.get('hand', ''))
    profile = PROFILES.get(name) or HEAVY_TOOLS.get(name)
    if not profile:
        return wrist(f, -1, hand)
    kind, length, _ = profile
    dx = _toward(f) * cos(f.armed.weapon_angle())
    width = 7 if kind in ('axe', 'hammer', 'pick') else 3
    room = round(length * .9 * abs(dx)) + width
    x = min(hand[0], 94-room) if dx > 0 else max(hand[0], 2+room)
    return x, hand[1]


class Grip:
    """Map local (blade width, shaft length) coordinates to screen pixels."""
    def __init__(self, f, hand, length, breadth, tail):
        self.f = f
        x,y = self.hand = hand
        sign = _toward(f)
        if getattr(f, 'armed', None):
            arc = f.armed.weapon_angle()
            dx, up = sign * cos(arc), sin(arc)
            # Swing as a rigid unit. Foreshortening cannot change the angle
            # of the blade or make the hilt jump at the edge of the cell.
            inset = (7 if breadth > 10 else 3)
            horizontal = (94-x if dx > 0 else x-1) - inset
            vertical = (y-1 if up > 0 else 92-y) - inset
            scale = min(1., max(1,horizontal)/max(.01,length*abs(dx)),
                        max(1,vertical)/max(.01,length*abs(up)))
            self.dx, self.up = dx*scale, up*scale
            self.tail = tail
            return
        strike = f.pose.action in ('aim','strike')
        # In portrait view present the blade on the outside of the wrist.
        dx = (1. if strike else .42 if length<35 else .22)*sign
        dy = .28 if strike and f.x else .76 if strike else 1.
        # Keep the tip inside the common 96 px canvas. Steepen a weapon
        # near the edge before shortening its perspective.
        room = max(1,(94-x if sign>0 else x-1)-breadth)
        self.dx = sign*min(abs(dx)/hypot(dx,dy),room/length)
        self.up = min((1-self.dx**2)**.5,max(1,y-breadth-1)/length)
        self.tail = min(tail,max(0,(92-y)/max(.15,self.up)))

    def at(self, u, v):
        along = max(-self.tail,v)
        return (round(self.hand[0]+self.dx*along+self.up*u),
                round(self.hand[1]-self.up*along+self.dx*u))

    def poly(self, color, *points):
        self.f.poly(color,*(self.at(*p) for p in points), border=INK)

    def line(self, color, *points, w=1):
        self.f.line(color,*(self.at(*p) for p in points), w=w)

    def dot(self,color,u,v,r=1):
        self.f.dot(color,self.at(u,v),r)


def _pole(g,kind,h,p):
    shaft = HIDE if kind=='jointed' else OAK
    g.line(INK,(0,-20),(0,h-2),w=5)
    g.line(shaft,(0,-20),(0,h-2),w=3)
    g.line(BRONZE,(-1,-19),(-1,h-4))
    if kind in ('jointed','staff'):
        for y in (-16,10,14,26):
            g.line(INK,(-2,y),(2,y),w=3)
            g.line(p[3],(-2,y),(2,y))
    if kind=='staff':
        g.dot(INK,0,h-3,4)
        g.dot(p[3],0,h-3,3)
        g.dot(p[5],-1,h-2)
        return
    if kind=='trident':
        for sign in (-1,1):
            pts=((0,h-12),(sign*6,h-9),(sign*6,h-3))
            g.line(INK,*pts,w=4)
            g.line(p[3],*pts,w=2)
            g.poly(p[4],(sign*6,h-1),(sign*9,h-6),(sign*5,h-4))
    if kind=='barb':
        for y in (h-11,h-7):
            g.poly(p[3],(0,y+4),(-5,y-3),(0,y),(5,y-3))
    g.poly(p[3],(0,h),(-3,h-7),(0,h-10),(3,h-7))
    g.line(p[5],(0,h-1),(-1,h-6),(0,h-8))
    for y in (h-10,h-12):
        g.line(BRASS,(-2,y),(2,y+1))


def _blade(g,kind,h,p,name):
    if kind=='flake':
        g.poly(p[3],(-4,2),(-3,6),(1,10),(4,5),(3,2))
        g.line(p[5],(-3,4),(1,9),(0,4))
        return
    g.line(INK,(0,-5),(0,8),w=5)
    g.line(HIDE,(0,-5),(0,8),w=3)
    if kind=='sword':
        if name=='hook_blade':
            # The hooked edge faces away from the wielder as the wrist turns.
            s=_toward(g.f)
            g.poly(p[3],(-2*s,5),(-4*s,h-6),(-2*s,h-2),(2*s,h),(7*s,h-1),(9*s,h-6),
                   (5*s,h-4),(2*s,h-5),(s,h-10),(3*s,5))
            g.line(p[5],(-s,6),(-3*s,h-6),(-s,h-3),(3*s,h-1),(6*s,h-2))
            g.line(p[1],(s,8),(-s,h-6),(s,h-3))
        else:
            g.poly(p[3],(-3,5),(-2,h-6),(0,h),(2,h-6),(3,5))
            g.line(p[1],(1,7),(1,h-7))
            g.line(p[5],(-2,6),(-1,h-6),(0,h-2))
        color = IRON if name=='iron_sword' else BRASS
        guard=((-7,4),(-4,6),(4,6),(7,4)) if name=='crafted_sword' else ((-6,6),(6,6))
        g.line(INK,*guard,w=4)
        g.line(color,*guard,w=2)
        g.dot(INK,0,-5,3)
        g.dot(color,0,-5,2)
        if name=='hollow_crown':
            # Blue stone and the broken tooth of the road king's guard.
            g.line(BRASS,(-6,5),(-7,9),(-4,7),w=2)
            g.line(BRASS,(6,5),(7,7),w=2)
            g.dot(INK,0,6,3)
            g.dot((56,138,216),0,6,2)
            g.dot((172,223,238),-1,7,1)
    elif kind=='dart':
        g.poly(p[3],(0,h),(-2,10),(-1,4),(2,4))
        g.line(p[5],(0,4),(0,h-2))
        g.line(WOOL,(-3,-9),(0,-5),(3,-9),w=2)
    else:
        g.poly(p[3],(-3,4),(-3,h-5),(1,h),(3,h-7),(2,4))
        g.line(p[5],(-2,5),(-2,h-5),(1,h-1))
        g.line(WOOL,(-2,4),(2,5))


def _tool(g,kind,h,p):
    g.line(INK,(0,-6),(0,h),w=5)
    g.line(OAK,(0,-6),(0,h),w=3)
    g.line(BRONZE,(-1,-6),(-1,h-1))
    if kind=='pick':
        g.poly(p[3],(-11,h-7),(-7,h-2),(-2,h),(4,h),(9,h-3),(11,h-7),
               (5,h-5),(-3,h-4))
        g.line(p[5],(-8,h-4),(-3,h-1),(4,h-1),(8,h-4))
    elif kind=='axe':
        s = _toward(g.f)
        g.poly(p[3],(8*s,h),(2*s,h-2),(-4*s,h-1),(-4*s,h-7),(3*s,h-7),(9*s,h-10),(10*s,h-4))
        g.line(p[5],(8*s,h-1),(9*s,h-5),(8*s,h-9))
    elif kind=='hammer':
        g.poly(p[3],(-7,h), (6,h),(8,h-4),(6,h-8),(-7,h-8),(-9,h-4))
        g.line(p[4],(-7,h-2),(6,h-2))
    elif kind=='club':
        g.poly(p[3],(-2,6),(-6,h-7),(-4,h-2),(0,h),(5,h-3),(6,h-9),(2,6))
        g.line(p[4],(-2,10),(-4,h-6),(-2,h-3))
        g.dot(p[2],2,h-6,2)
        return
    else:
        for u,v in ((-8,h-4),(7,h-4),(5,h-12),(-6,h-12),(0,h)):
            g.line(INK,(0,h-7),(u,v),w=4)
            g.line(p[4],(0,h-7),(u,v),w=2)
        g.dot(INK,0,h-7,7)
        g.dot(p[3],0,h-7,6)
        g.dot(p[4],-2,h-9,3)
        g.dot(p[5],-3,h-10)
        return
    for v in (h-7,h-5,h-3):
        g.line(INK,(-2,v),(2,v+2),w=2)
        g.line(WOOL,(-2,v+1),(2,v+3))


def _bow(f,hand,other,name):
    from .field_gear import swatch
    x,y=hand
    h,stain=BOWS[name]
    stain = swatch(f.pg,'core:'+name,stain,f.look.material())
    h=min(h,93-y,y-2)
    direction=(1 if f.x>0 else -1) if f.x else (-1 if f.y>0 else 1)
    reach=10 if f.x else 7
    tips=[]
    for side in (-1,1):
        tip=(x-reach*direction,y+h*side)
        tips.append(tip)
        limb=[(x,y),(x+direction,y+side*5),(x-3*direction,y+side*(h-6)),tip]
        if name!='short_bow':
            limb.insert(-1,(x-(reach+2)*direction,y+(h-3)*side))
            if name=='hunting_reflex_bow':
                limb[2]=(x+direction,y+side*(h-10))
        f.line(INK,*limb,w=4)
        f.line(stain,*limb,w=2)
        f.dot(BRASS,tip,2)
    if f.pose.action in ('aim','strike') or (f.pose.action == 'duel_shot' and f.pose.phase < 5):
        f.line(WOOL,tips[0],other,tips[1])
        arrow=(x+round(f.x*13),y+round(f.y*6))
        f.line(INK,other,arrow,w=3)
        f.line(BRONZE,other,arrow)
        if f.x:
            a,b=arrow
            f.poly(STEEL,(a,b),(a-direction*6,b-3),(a-direction*6,b+3),border=INK)
        else:
            f.dot(INK,arrow,3)
            f.dot(STEEL,arrow,2)
    else:
        f.line(WOOL,*tips)
    f.line(BRASS,(x,y-5),(x,y+5),w=2)


def _sling(f,hand,other,weighted):
    x,y=hand
    side = 1 if x>48 else -1
    end = other if not weighted and f.pose.action in ('aim','strike') else (x+side*3,y+1)
    pouch = (x+side*7, min(88,y+(19 if weighted else 14)))
    for pt in (hand,end):
        f.line(INK,pt,pouch,w=3)
        f.line(WOOL if weighted else BRONZE,pt,pouch)
    f.dot(INK,pouch,6 if weighted else 5)
    f.dot(HIDE,pouch,5 if weighted else 4)
    material = f.look.material()
    f.dot(finish_color(material) if material else METAL if weighted else BRONZE,(pouch[0]-1,pouch[1]-1),3)
    f.dot(WOOL,(pouch[0]-2,pouch[1]-2))


def _implement(g,name):
    length=IMPLEMENTS[name]
    if name == 'book':
        g.poly((132,55,36),(-6,-4),(6,-4),(6,11),(-6,11))
        g.line(WOOL,(-4,-2),(5,-2),w=2)
        g.line(BRASS,(-4,1),(-4,9))
        g.dot(BRASS,1,5,2)
        return
    if name == 'parchment':
        g.poly((218,197,144),(-2,-6),(3,-6),(3,12),(-2,12))
        g.line(WOOL,(1,-5),(1,11))
        g.line((115,40,29),(-2,3),(3,3),w=3)
        g.dot(BRONZE,0,12,2)
        return
    if name.endswith('_pestle'):
        color = (181,105,70) if name=='ceramic_pestle' else FLINT
        g.line(INK,(0,-5),(0,length),w=6)
        g.line(color,(0,-5),(0,length),w=4)
        g.dot(INK,0,length-2,5)
        g.dot(color,0,length-2,4)
        g.line(WOOL,(-1,3),(-1,length-4))
        if name=='grooved_mill_pestle':
            g.line(INK,(-3,length-3),(3,length-3))
        return
    if name == 'bone_hand_shears':
        for side in (-1,1):
            g.dot(INK,side*3,-2,4)
            g.dot(HIDE,side*3,-2,2)
            g.poly(WOOL,(side*3,0),(side,4),(-side*4,length),(-side*4,11))
        g.dot(BRASS,0,6,2)
        return
    if name in ('bone_awl','bone_needle','bookbinders_needle'):
        g.line(INK,(0,-4),(0,length),w=4)
        g.line(WOOL,(0,-4),(0,length),w=2)
        if name=='bone_awl':
            for x in (-2,1):
                g.dot(WOOL,x,-4,2)
        else:
            g.dot(WOOL,0,length-2,3)
            g.dot(INK,0,length-2)
            if name=='bookbinders_needle':
                g.line(BRONZE,(0,length-2),(4,length-1),(6,4),(4,0))
        return
    g.line(INK,(0,-11),(0,length),w=4)
    g.line(OAK,(0,-11),(0,length),w=2)
    if name=='crude_hoe':
        s = _toward(g.f)
        g.poly(FLINT,(2*s,length-5),(9*s,length-11),(10*s,length-4),(0,length))
        for y in (length-4,length-2):
            g.line(BRONZE,(-2,y),(2,y+1),w=2)
    elif name=='digging_stick':
        g.line(BRONZE,(-1,4),(-1,length-4))
        g.poly((76,51,38),(-2,-6),(0,-12),(2,-6))
    elif name=='root_lifting_spade':
        g.poly(IRON,(-5,length-9),(5,length-9),(4,length-2),(0,length),(-4,length-2))
        g.line(STEEL,(-3,length-2),(0,length),(3,length-2))
        g.line(METAL,(0,length-11),(0,length-4),w=2)
        g.line(OAK,(-4,-10),(4,-10),w=3)
    else:
        # The hanging hook remains under the rod tip even when turned.
        x,y=g.at(0,length)
        g.f.line(WOOL,(x,y),(x,y+14))
        g.f.line(METAL,(x,y+14),(x-1,y+17),(x-3,y+16))


def wield(f,hand,other,iid):
    """Modded gear and other carried tools keep their inventory cutout."""
    name=_core(iid)
    material=f.look.material()
    from .field_gear import held, panel
    if name in ("oak_bucket", "water_bucket"):
        bucket = panel(f.pg,iid,21,19,material=material)
        if bucket is not None:
            f.image.blit(bucket,bucket.get_rect(midtop=(hand[0],hand[1]-1)))
            return
    if name in PROFILES or name in HEAVY_TOOLS:
        kind,h,_ = PROFILES.get(name) or HEAVY_TOOLS[name]
        long = kind in ('barb','spear','jointed','staff','trident')
        wide = kind in ('pick','hammer','axe') or name=='hook_blade'
        tail = 16 if long else min(8,h//3)
        grip = Grip(f,hand,h,11 if wide else 5,tail)
        two = name in TWO_HAND_GRIPS and not f.gear.get("offhand") and 1 in f.elbows
        if two:
            # One shared pivot for the shaft, the leading wrist and the tool art.
            second = grip.at(0,5 if kind == "sword" else 10)
            f.grips[1] = second
            f.bone(f.elbows[1],second,3,3,f.skin)
            from .character_tailoring import forearm
            forearm(f,f.elbows[1],second,1)
        if held(f,iid,hand,grip.at(0,h),tail,22 if wide else 14,facing=_toward(f),material=material):
            if two:
                from .character_tailoring import fingers
                fingers(f,second)
            return
    if name in BOWS:
        _bow(f,hand,other,name)
    elif name in SLINGS:
        _sling(f,hand,other,name=='weighted_hide_sling')
    elif name in IMPLEMENTS and not material:
        _implement(Grip(f,hand,IMPLEMENTS[name],11,12),name)
    elif name in PROFILES:
        kind,h,metal=PROFILES[name]
        p=ramp(finish_color(material) if material else metal)
        if kind in ('barb','spear','jointed','staff','trident'):
            _pole(Grip(f,hand,h,9 if kind=='trident' else 5,20),kind,h,p)
        elif kind in ('sword','dart','knife','flake'):
            _blade(Grip(f,hand,h,10 if name=='hook_blade' else 4,10),kind,h,p,name)
        else:
            _tool(Grip(f,hand,h,12,7),kind,h,p)
    else:
        h = IMPLEMENTS.get(name, 22)
        if name and held(f,iid,hand,Grip(f,hand,h,10,5).at(0,h),5,18,facing=_toward(f),material=material):
            return
        image = held_art(f.pg,iid,False,material=material)
        if image is not None:
            f.image.blit(image,image.get_rect(midbottom=(hand[0], hand[1]+4)))
