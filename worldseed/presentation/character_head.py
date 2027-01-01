"""Hand-pixelled head, hair and headwear layers for full-length actors."""
from .character_attire import Half, INK, WOOL, BRASS, FABRIC, ramp, mix
from .material_finishes import color


def _face(s, female, skin, hair, eyes):
    jaw = 4 if female else 6
    s.shape(skin[2], (0, 5), (5, 6), (8, 10), (8, 15), (9, 14), (9, 18),
            (7, 19), (jaw, 22), (2, 25), (0, 25))
    s.line(INK, (0, 5), (5, 6), (8, 10), (8, 15), (9, 14), (9, 18),
           (7, 19), (jaw, 22), (2, 25), (0, 25))
    s.shape(skin[3], (0, 7), (4, 7), (6, 11), (5, 17), (6, 19),
            (jaw-1, 21), (1, 24), (0, 24))
    if not s.right:
        s.shape(skin[4], (0, 8), (4, 9), (5, 11), (3, 12), (0, 12))
        s.line(skin[4], (5, 18), (3, 18))
        s.line(skin[5], (0, 16), (1, 18))
        s.line(skin[4], (0, 22), (1, 22))
    else:
        s.line(skin[2], (0, 16), (1, 18), (0, 19))
    s.line(skin[2], (1, 14), (5, 13), (6, 15))
    s.line(hair[1], (1, 13), (4, 12), (5, 13))
    s.line(INK, (2, 15), (5, 15), (6, 14))
    if female:
        s.line(INK, (4, 14), (6, 14))
    s.line((247, 230, 212), (2, 16), (5, 16))
    s.line(eyes, (3, 16), (4, 16))
    s.dot(INK, 3, 15)
    s.dot((255, 247, 229), 4, 15)
    s.line(mix(skin[3], (165, 56, 44), .35), (4, 18), (5, 18))
    s.line(mix(skin[1], (155, 46, 47), .56 if female else .1), (0, 21), (2, 21))
    if female:
        s.line(mix(skin[3], (184, 59, 55), .7), (0, 22), (1, 22))


def _hair(s, style, p):
    if style == "bald":
        return
    if style == "crest":
        s.shape(p[2], (0,1), (2,0), (4,3), (3,5), (5,8), (0,11))
        s.line(INK,(0,1),(2,0),(4,3),(3,5),(5,8),(0,11))
        s.line(p[4],(0,4),(2,2),(2,4))
        s.line(p[3],(1,8),(3,6),(3,8))
        s.line(p[1],(6,8),(8,10),(8,13))
        return
    if style == "high_curls":
        for x, y, r in ((8,10,5), (9,6,4), (5,5,5), (1,6,5), (12,9,3)):
            s.draw.circle(s.surface, p[0], s.xy(x,y), r)
            s.draw.circle(s.surface, p[2], s.xy(x,y), r-1)
            s.line(p[4], (x-2,y), (x-1,y-2), (x+1,y-2), (x+2,y))
            s.dot(p[1], x, y)
        s.line(BRASS, (0,10), (5,9), (9,12))
        return
    if style == "receding":
        s.shape(p[2], (6,7), (9,9), (9,13), (7,16), (6,12), border=INK)
        s.line(p[4], (7,9), (8,11), (7,13))
        return
    if style == "spiked":
        s.shape(p[2], (0,2), (2,7), (5,1), (6,7), (10,4), (9,12), (7,16),
                (6,10), (5,12), (3,9), (0,11), border=INK)
        s.line(p[4], (4,5), (4,8), (3,9))
        s.line(p[3], (9,6), (8,10), (7,12))
        return
    if style in ("coils", "waves"):
        for x, y in ((10, 13), (9, 9), (5, 6), (1, 5)):
            s.draw.circle(s.surface, p[0], s.xy(x, y), 5)
            s.draw.circle(s.surface, p[2], s.xy(x, y), 4)
            s.draw.circle(s.surface, p[3], s.xy(x-1, y-1), 3)
            s.line(p[4], (x-2, y-1), (x, y-3), (x+2, y-2))
    if style == "topknot":
        s.shape(p[2], (0, 0), (3, 0), (5, 2), (4, 6), (0, 7))
        s.line(INK, (0, 0), (3, 0), (5, 2), (4, 6))
        s.line(p[4], (0, 1), (2, 2), (2, 4))
        s.line(BRASS, (0, 5), (4, 5))
    if style in ("waves", "bob", "long", "braid", "twin_braids"):
        end = {"waves": 33, "long": 42, "bob": 24}.get(style,22)
        s.shape(p[2], (7, 12), (10, 9), (11, 17), (10, 22), (12, end-3),
                (8, end), (9, end-5), (6, end-1), (8, 19), (6, 15), border=INK)
        s.line(p[3], (9, 13), (9, 23), (8, end-3))
        s.line(p[4], (8, 14), (9, 16), (9, 18))
        s.line(p[3], (9, 22), (10, end-4))
        if style == "twin_braids" or (style == "braid" and not s.right):
            for i in range(6):
                x, y = 9-i//2, 20+i*3
                s.shape(p[3], (x, y), (x+3, y+2), (x, y+5), (x-3, y+2), border=INK)
                s.line(p[4], (x-1, y+1), (x+1, y+3))
            s.line(BRASS, (6, 39), (8, 39))
    crest = 5 if style in ("crop", "buzz") else 3
    s.shape(p[2], (0, crest), (5, crest), (9, 7), (9, 13), (7, 16),
            (6, 11), (4, 9), (0, 10))
    s.line(INK, (0, crest), (5, crest), (9, 7), (9, 13), (7, 16), (6, 11))
    s.shape(p[3], (0, crest+1), (4, crest+1), (8, 8), (7, 11), (4, 8), (0, 9))
    s.line(p[4], (1, crest+1), (4, crest+1), (6, crest+3))
    s.line(p[1], (6, 10), (4, 8), (1, 10))
    if style == "crown_braid":
        for x, y in ((1,6), (4,6), (7,8), (9,11), (10,14)):
            s.shape(p[3], (x-2,y), (x,y-3), (x+2,y), (x,y+2), border=p[0])
            s.line(p[5], (x-1,y), (x,y-1))
        s.line(BRASS, (8,14), (9,16), (11,15))
        s.dot(WOOL, 9, 15)
    elif style not in ("crop", "topknot", "braid", "twin_braids", "coils"):
        if not s.right:
            s.shape(p[3], (-3, 6), (2, 5), (9, 9), (6, 14), (6, 10),
                    (0, 12), (1, 10), (-2, 9))
            s.line(p[4], (-1, 6), (3, 7), (7, 10))
            s.line(p[1], (-3, 7), (1, 9), (5, 9))
            s.line(p[5], (3, 5), (5, 6))
        else:
            s.line(p[1], (2, 5), (4, 8), (8, 11))


def _headwear(s, head, material):
    p = ramp(color(material, FABRIC.get(head, (119, 103, 85))))
    hood = head.endswith(("hood", "coif"))
    s.shape(p[2], (0, 2), (6, 3), (10, 8), (10, 14), (7, 15), (6, 11), (0, 10))
    s.line(INK, (0, 2), (6, 3), (10, 8), (10, 14))
    s.shape(p[3], (0, 3), (5, 4), (8, 9), (0, 8))
    s.line(p[4], (1, 4), (5, 5), (7, 8))
    if hood:
        s.shape(p[2], (8, 10), (10, 11), (10, 19), (14, 29), (6, 32),
                (0, 27), (7, 22), border=INK)
        s.line(WOOL if head == "core:fur_lined_hood" else p[4],
               (0, 9), (6, 10), (8, 14), (7, 23), (1, 27))
        s.line(p[3], (10, 22), (11, 27), (6, 30))
        s.dot(BRASS, 1, 28)
        if head=='core:bark_lined_forester_hood':
            s.line((143,90,52),(1,5),(5,6),(10,10),(11,21),(7,28))
            for x,y in ((3,6),(7,8),(10,17),(11,23)):
                s.line(p[5],(x-1,y+1),(x+1,y))
        elif head=='core:fur_lined_hood':
            for x,y in ((1,9),(4,9),(7,11),(9,14),(9,17),(9,20),(8,23),(5,26),(2,28)):
                s.draw.circle(s.surface, WOOL, s.xy(x,y),2)
                s.dot((255,241,202),x-1,y)
        elif head=='core:padded_coif':
            for y in (6, 17, 21, 25):
                s.line(p[1], (7,y), (9,y-2), (11,y), (9,y+2), (7,y))
                s.line(p[4], (8,y), (9,y-1))
            s.line(p[5], (3,27), (5,32), (4,36))
        elif head=='core:leather_hood':
            s.line(p[1], (0,3), (0,9), (7,11), (8,15), (8,21), (1,27))
            for x,y in ((2,9), (5,10), (8,14), (8,18), (7,22), (4,25)):
                s.dot(p[5], x, y)
            s.draw.circle(s.surface, BRASS, s.xy(1,28), 2)
    else:
        s.line(p[1], (0, 11), (10, 12))
        s.line(BRASS, (0, 10), (9, 11))
        s.line(p[5], (0, 3), (0, 9))
        s.line(p[1], (1, 4), (1, 9))
        if head.endswith("helmet"):
            s.shape(p[3], (8, 12), (10, 13), (9, 22), (5, 24), (7, 16), border=INK)
            s.line(p[4], (8, 14), (7, 21))
            if head != 'core:crafted_helmet':
                s.line(p[3], (0, 10), (0, 18))
            s.dot(BRASS, 8, 20)
            if head == 'core:crafted_helmet':
                s.line(p[1], (0,3), (4,5), (8,10))
                s.line(p[5], (0,4), (4,6), (7,10))
                s.line((101, 43, 30), (0,10), (10,10))
                s.line((125, 59, 32), (7,21), (6,26), (6,28))
            else:
                s.line(p[5],(1,3),(6,6),(8,10))
            for x in (2,6,9):
                s.dot(p[5],x,10)
        elif head=='core:felt_cap':
            s.shape(p[3],(0,3),(7,4),(12,7),(8,11),(0,10),border=p[1])
            s.line(p[4],(0,4),(6,5),(10,7))
            s.line(p[1],(0,11),(9,11),(13,13))
            s.line((74, 32, 24), (0,10), (9,10))
            if not s.right:
                s.draw.circle(s.surface, BRASS, s.xy(7,9), 2)
        elif head=='core:layered_paper_cap':
            s.shape(p[3],(0,1),(6,4),(13,11),(0,10),border=p[1])
            s.line(p[5],(0,5),(6,6),(9,8))
            s.line((139,45,31),(0,10),(13,11))
            s.line((139,45,31),(10,11),(10,20),(9,24))
        elif head=='core:padded_mining_cap':
            s.shape(p[1],(8,11),(11,12),(10,20),(8,23),(7,14),border=INK)
            s.line(BRASS,(0,10),(6,10),(10,11))
            s.line(p[1],(2,4),(4,10))
            s.line(p[4],(1,5),(5,6),(7,9))
            s.dot(BRASS,9,19)


def draw_head(pg, surface, look, head):
    for right in (False, True):
        side = Half(pg, surface, right)
        hair = ramp(look.hair_color)
        if head == 'core:steel_helmet':
            # The closed shell has a dark lining, including behind the hinge.
            side.shape(INK,(0,9),(10,12),(9,21),(5,24),(0,24))
        elif not (head and look.pose.dy < 0):
            _face(side, look.sex == "female", ramp(look.skin), hair, look.eyes)
        if head:
            _headwear(side, head, look.material('head'))
        else:
            _hair(side, look.hair, hair)


def _back(pg, image, look, helmet):
    """Rear hair falls over the collar. One three-quarter view shows the ear."""
    p = (ramp(color(look.material('head'), FABRIC[helmet])) if helmet in FABRIC else
         ramp(look.skin if look.hair == 'bald' else look.hair_color))
    long = not helmet and look.hair in ('long', 'waves', 'braid', 'bob', 'twin_braids')
    for right in (False, True):
        s = Half(pg, image, right)
        end = 39 if long and look.hair=='long' else 31 if long else 24
        s.shape(p[2],(0,8),(8,9),(9,15),(10 if long else 7,end-4),(4,end),(0,end-1))
        s.shape(p[3],(0,9),(6,9),(7,14),(5,end-5),(0,end-3))
        s.line(INK,(8,10),(9,15),(10 if long else 7,end-4),(4,end),(0,end-1))
        if helmet and helmet.endswith(('hood','coif')):
            s.shape(p[2],(0,9),(9,10),(10,20),(13,28),(0,31))
            s.line(p[4],(0,5),(0,20),(8,27))
            s.line(p[1],(2,6),(2,19),(10,26))
            s.line(WOOL if helmet=='core:fur_lined_hood' else p[4],(0,31),(8,30),(12,28))
            if helmet=='core:padded_coif':
                for y in (10,15,20,25):
                    s.line(p[1],(1,y),(9,y-1))
        elif helmet:
            s.line(BRASS,(0,12),(9,11))
            s.line(p[4],(1,13),(1,19))
            s.dot(BRASS,5,19)
            if helmet=='core:felt_cap':
                s.shape(p[3],(0,4),(8,5),(12,9),(8,12),(0,12),border=p[1])
                s.line(p[4],(0,6),(8,7),(10,9))
            elif helmet=='core:steel_helmet':
                s.line(p[5],(0,18),(8,17))
                s.line(p[1],(0,19),(8,18))
            elif helmet=='core:layered_paper_cap':
                s.line(p[5],(0,14),(8,11))
                s.line(p[1],(0,15),(9,12))
        elif look.hair!='bald':
            s.line(p[4],(2,10),(5,12),(6,17))
            s.line(p[1],(7,15),(5,end-6),(3,end-2))
            s.line(p[1],(2,14),(2,end-5))
        if look.pose.dx and right and not helmet:
            s.shape(look.skin,(5,14),(8,14),(8,19),(7,21),(5,19),border=INK)
            s.line(p[1],(3,10),(5,12),(5,17))
    if helmet and helmet.endswith('helmet') and look.pose.dx:
        # On the rear diagonal the near edge of the cheek guard is visible.
        s = Half(pg, image, True)
        s.shape(p[2],(5,12),(10,10),(11,20),(8,23),(5,21),border=INK)
        s.line(p[4],(7,13),(8,20))
        s.line(BRASS,(5,12),(10,11))
        s.dot(BRASS,8,14)
    if look.hair=='braid' and not helmet:
        for y in range(20,39,3):
            pg.draw.polygon(image,p[1],((29,y),(35,y),(32,y+6)))
            pg.draw.line(image,p[4],(30,y),(32,y+2))
        pg.draw.line(image,BRASS,(31,39),(33,39))


def _profile(pg, image, look, helmet):
    p, h = ramp(look.skin), ramp(look.hair_color)
    side = Half(pg, image, True)
    side.shape(p[2],(-6,15),(-4,9),(5,9),(8,11),(8,15),(10,18),
               (8,19),(8,22),(6,24),(1,24),(-4,20),border=INK)
    side.shape(p[3],(0,11),(6,11),(7,15),(9,18),(6,19),(6,22),(4,23),(0,21))
    side.line(p[4],(6,17),(9,18))
    side.line(p[1],(6,21),(8,21))
    side.line(h[1],(3,13),(6,12),(7,13))
    side.line(INK,(4,15),(7,15))
    side.line(look.eyes,(5,16),(6,16))
    side.dot((245,231,207),4,16)
    if helmet:
        metal = ramp(color(look.material('head'), FABRIC.get(helmet,(135,125,117))))
        side.shape(metal[2],(-7,11),(-1,11),(2,19),(-1,24),(-7,21),border=INK)
        side.line(metal[4],(-2,12),(0,18))
        side.line(BRASS,(-9,11),(9,11))
        if helmet.endswith(('hood','coif')):
            side.shape(metal[2],(-9,12),(2,10),(4,18),(2,23),(6,28),(0,32),(-9,29))
            side.line(WOOL if helmet=='core:fur_lined_hood' else metal[4],
                      (1,10),(3,15),(2,22),(7,28),(0,32))
        elif helmet=='core:felt_cap':
            side.shape(metal[3],(-8,4),(3,4),(9,8),(8,11),(14,14),(-9,11),border=metal[1])
            side.line(metal[4],(-7,6),(1,5),(7,8))
        elif helmet=='core:layered_paper_cap':
            side.shape(metal[3],(-6,9),(7,8),(14,12),(5,12),border=metal[1])
        elif helmet=='core:padded_mining_cap':
            side.shape(metal[3],(2,9),(10,10),(15,13),(1,12),border=INK)
            side.line(BRASS,(-7,10),(9,10),(13,12))
    else:
        if look.hair=='receding':
            side.shape(h[2],(-8,10),(-5,9),(-4,16),(-6,20),(-8,18))
            side.line(h[4],(-7,11),(-6,14))
        elif look.hair!='bald':
            side.shape(h[2],(-8,10),(2,8),(-2,17),(-5,21),(-8,18))
            side.line(h[4],(-8,12),(-4,9),(2,8))
            side.line(h[1],(-5,13),(-2,12),(-4,18))
        side.shape(p[3],(-3,15),(-1,14),(0,17),(-1,19),(-3,18),border=p[1])
    if look.pose.action in ('downed','dead','sleep'):
        side.line(p[3],(4,16),(7,16))
        side.line(p[1],(4,16),(6,16))


def _steel_visor(pg,image,pose,material):
    """The closed helm leaves a narrow eye slit and two rows of air holes."""
    p=ramp(color(material, FABRIC['core:steel_helmet']))
    side=Half(pg,image,True)
    left = -2 if not pose.dy else -7 if pose.dx else -10
    center = 11 if not pose.dy else 5 if pose.dx else 0
    right = 12 if not pose.dy else 10 if pose.dx else 9
    tip = min(7,center)
    side.shape(p[2],(left,10),(right,11),(right+1,18),(right-2,23),
               (tip,25),(left,22),border=INK)
    side.shape(p[3],(left+1,11),(center,12),(center,18),(tip,24),(left+1,21))
    for y in (14,15):
        side.line(INK,(left+1,y),(center,y+1),(right,y))
    side.line(BRASS,(left+1,13),(center,14),(right,13))
    side.line(p[5],(center,17),(tip,24))
    side.line(BRASS,(left+1,21),(tip,24),(right-2,22))
    for x in range(left+2,right-1,3):
        for y in (18,20):
            side.dot(p[1],x,y)
    pg.draw.circle(image, INK, side.xy(left,12), 3)
    pg.draw.circle(image, BRASS, side.xy(left,12), 2)
    side.dot(p[5],left-1,11)


def _scar(pg, image, look):
    """One-pixel healed edges follow the facial plane and preserve the pupils."""
    center = 37 if not look.pose.dy else 34 if look.pose.dx else 32
    strokes = {
        'brow': ((-3,11,-5,14), (-6,17,-6,19)),
        'cheek': ((-6,17,-3,20),),
        'nose_bridge': ((-3,18,2,17),),
        'claw_marks': ((-6,17,-4,20), (-4,17,-2,19), (-2,17,0,19)),
        'cross_cut': ((-5,17,-3,20), (-6,20,-3,17)),
    }
    for x,y,u,v in strokes[look.scar]:
        pg.draw.line(image, mix(look.skin,(255,213,174),.68), (center+x,y+1), (center+u,v+1))
        pg.draw.line(image, mix(look.skin,(102,26,30),.75), (center+x,y), (center+u,v))


def _beard(pg,image,look):
    style = look.facial_hair
    p = ramp(look.hair_color)
    centre = 37 if not look.pose.dy else 34 if look.pose.dx else 32
    d = pg.draw
    if style in ('moustache','handlebar','van_dyke','full_beard','short_beard','forked_beard','braided_beard'):
        d.lines(image,p[1],False,[(centre-5,22),(centre-2,20),(centre+2,20),(centre+4,22)],2)
        d.line(image,p[4],(centre-3,20),(centre-1,20))
    if style == 'handlebar':
        for sign in (-1,1):
            d.lines(image,p[2],False,[(centre+4*sign,21),(centre+6*sign,21),
                                     (centre+7*sign,19)],2)
    if style in ('moustache','handlebar'):
        return
    width = 3 if style in ('goatee','van_dyke') else 6
    beard = 8 if style in ('full_beard','forked_beard','braided_beard') else 4
    for side in (-1,1):
        if not look.pose.dy and side>0:
            continue
        if width>3:
            d.line(image,p[2],(centre+side*6,18),(centre+side*5,23),2)
        if style=='chinstrap':
            d.line(image,p[2],(centre+side*5,23),(centre,26),2)
            continue
        if style=='sideburns':
            continue
        for i in range(width):
            x = centre+side*i
            y = 23-i//2
            if style=='stubble':
                image.set_at((x,y+i%2),p[2])
                continue
            end = 22+beard-round(1.3*i)+(i%2)
            if style=='forked_beard':
                end += min(0,i-2)*2
            d.line(image,p[2+i%2],(x,y),(x,max(y,end)))
            image.set_at((x,max(y,end)),p[1])
    if style=='braided_beard':
        d.line(image,BRASS,(centre-2,28),(centre+2,28))


def head_surface(pg, look):
    image = pg.Surface((64, 44), pg.SRCALPHA)
    head = dict(look.gear).get('head')
    draw_head(pg, image, look, head)
    pose = look.pose
    if head=='core:steel_helmet' and pose.dy>=0:
        _steel_visor(pg,image,pose,look.material('head'))
        return pg.transform.flip(image,True,False) if pose.dx<0 else image
    if pose.dy < 0:
        _back(pg, image, look, head)
    elif pose.dy == 0:
        # Front locks must stay behind the ear on the profile.
        image.fill((0,0,0,0),(32,10,32,34))
        _profile(pg, image, look, head)
    elif pose.dx:
        # Off-centre the facial plane for the near diagonal.
        face = image.subsurface((26,12,12,11)).copy()
        pg.draw.polygon(image, mix(look.skin, INK, .48), ((25,12),(33,12),(33,23),(26,20)))
        image.blit(face,(28,12))
        if not head:
            pg.draw.line(image,look.hair_color,(25,11),(26,17),2)
    if pose.action in ('downed','dead','sleep') and pose.dy > 0:
        center = 34 if pose.dx else 32
        for x in (center-4,center+3):
            pg.draw.line(image,INK,(x-1,16),(x+1,16))
    if pose.dy>=0 and look.scar!='none':
        _scar(pg,image,look)
    if pose.dy>=0 and look.facial_hair!='none':
        _beard(pg,image,look)
    return pg.transform.flip(image,True,False) if pose.dx<0 else image
