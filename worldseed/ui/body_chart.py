"""Front-facing diagnostic illustration. Shapes and pointer targets share one transform."""
from worldseed.presentation.character_models import player_look
from .field_style import GOLD, RULE, tile

# Anatomical left appears on the viewer's right.
ZONES = {
    'head': (69,4,42,44), 'neck': (74,48,32,14),
    'chest': (58,62,64,49), 'abdomen': (60,111,60,72),
    'right_arm': (21,62,37,99), 'left_arm': (122,62,37,99),
    'right_hand': (10,161,34,40), 'left_hand': (136,161,34,40),
    'right_leg': (47,183,43,143), 'left_leg': (90,183,43,143),
    'right_foot': (37,326,48,27), 'left_foot': (95,326,48,27),
}


def injury_flags(wounds, internal):
    found = {}
    for w in wounds:
        deep = w.get('fracture') or w.get('organ_damage') or w.get('tissue') in ('bone','organ')
        if (deep if internal else True):
            found[w['part']] = w
    return found


def draw_chart(t, area, state, internal, selected):
    pg, draw = t.pg, t.pg.draw
    tile(t, area)
    for k in range(1,8):
        y=area.y+k*area.h//8
        draw.line(t.screen,(36,57,58),(area.left+13,y),(area.right-13,y))
        for x in (area.left+9, area.right-11):
            draw.circle(t.screen,RULE,(x,y),2)
    scale = min((area.w-12)/180,(area.h-10)/360)
    canvas=pg.Surface((180,360),pg.SRCALPHA)
    origin=(area.centerx-round(scale*90),area.centery-round(scale*180))
    hover=''
    for part,(x,y,w,h) in ZONES.items():
        box=pg.Rect(origin[0]+round(x*scale),origin[1]+round(y*scale),
                    round((x+w)*scale)-round(x*scale),round((y+h)*scale)-round(y*scale))
        t._ui_target(box,'UI_ACTION:part:'+part)
        if box.collidepoint(t._last_mouse):hover=part
    token=t._hit_token(t._last_mouse) or ''
    if token.startswith('UI_ACTION:part:'):
        hover=token.split(':')[-1]
    look=player_look(state)
    bone=(232,215,179)
    skin=look.skin
    dark=tuple(int(v*.58) for v in skin)
    light=tuple(min(255,round(v*1.18)) for v in skin)
    ink=(50,41,35)
    cloth=(73,110,113)
    background=(21,38,41)
    def xy(x,y):
        return 90+x,y
    def oval(c,x,y,w,h):
        draw.ellipse(canvas,c,(90+x-w//2,y-h//2,w,h))
    def stroke(c,a,b,w):
        draw.line(canvas,c,xy(*a),xy(*b),w)
        for p in (a,b):draw.circle(canvas,c,xy(*p),w//2)
    def link(a,b,w):
        stroke((145,129,101),a,b,w+2)
        stroke(bone,a,b,w)
        for p in (a,b):draw.circle(canvas,bone,xy(*p),w//2+1)
    def patch(c,*pts):
        draw.polygon(canvas,c,[xy(*p) for p in pts])

    if internal:
        for y in range(46,172,6):
            oval(bone,0,y,12 if y>75 else 9,5)
        for side in (-1,1):
            link((0,66),(side*32,72),4)
            link((0,70),(0,116),5)
            for j in range(8):
                width=19+min(7,j*2)-max(0,j-4)*2
                y=70+j*7
                pts=[xy(side*x,y+k) for x,k in [(0,0),(width-6,3),(width,8),(width-2,13),(width-5,15)]]
                draw.lines(canvas,bone,False,pts,3)
            oval(bone,side*15,160,28,35)
            oval(background,side*15,163,13,18)
            link((0,179),(side*21,172),5)
        oval(bone,0,24,34,36)
        oval(bone,0,40,22,14)
        for x in (-7,7):oval(ink,x,27,9,9)
        patch(ink,(0,29),(-3,36),(3,36))
        stroke(ink,(-7,40),(7,40),1)
        for x in range(-5,6,3):stroke(ink,(x,39),(x,43),1)
    else:
        waist=17 if look.sex=='female' else 21
        stroke(dark,(0,40),(0,73),20)
        stroke(skin,(0,53),(0,73),16)
        patch(skin,(-10,56),(-35,66),(-27,102),(-waist,131),(-26,165),
              (26,165),(waist,131),(27,102),(35,66),(10,56))
        oval(skin,0,28,34,42)
        if look.hair not in ('bald','shaved'):
            oval(look.hair_color,0,19,37,27)
            patch(skin,(-16,26),(-11,17),(5,21),(12,17),(15,27))
        for side in (-1,1):
            oval(dark,side*16,31,6,11)
            oval(ink,side*7,29,4,3)
            stroke(dark,(side*3,64),(side*19,68),2)
            stroke(light,(side*5,121),(side*6,138),3)
        stroke(dark,(-4,40),(4,40),1)
        oval(dark,0,140,4,4)
        patch(cloth,(-29,72),(0,77),(29,72),(25,108),(-25,108))
        stroke((143,177,165),(-25,102),(25,102),2)
    for side in (-1,1):
        def p(x,y):
            return side*x,y
        shoulder,elbow,wrist=p(34,75),p(48,119),p(60,163)
        hip,knee,ankle=p(14,176),p(18,247),p(24,326)
        if internal:
            link(shoulder,elbow,6)
            link(hip,knee,8)
            for h in (-4,4):
                link(p(48+h,123),p(60+h,161),3)
                link(p(18+h,254),p(24+h,326),4)
            oval(bone,side*18,250,13,11)
            link(ankle,p(30,338),7)
            for x in range(19,43,5):link(p(30,336),p(x,345-abs(30-x)//4),2)
            link(wrist,p(64,177),4)
        else:
            for a,b,w in [(shoulder,elbow,22),(elbow,wrist,15),(hip,knee,28),(knee,ankle,18),(ankle,p(34,341),16)]:
                stroke(dark,a,b,w+1)
                stroke(skin,a,b,w-2)
                stroke(light,(a[0]-2,a[1]),(b[0]-2,b[1]-2),3)
            oval(skin,side*20,277,24,51)
            oval(skin,side*52,132,19,32)
            oval(skin,side*64,175,16,25)
            oval(skin,side*33,342,29,10)
            patch(cloth,p(0,150),p(26,150),p(29,188),p(3,188),p(0,178))
        for j in range(4):
            stroke(bone if internal else skin,p(60+j*3,178),p(61+j*4,192-abs(j-1)*2),2)
        stroke(bone if internal else skin,p(61,170),p(52,179),3)
    for part,wound in injury_flags(state.player_wounds,internal).items():
        if part not in ZONES:continue
        x,y,w,h=ZONES[part]
        cx,cy=x+w//2,y+h//2
        draw.circle(canvas,(121,40,29),(cx,cy),8)
        draw.circle(canvas,(241,126,91),(cx,cy),9,2)
        draw.lines(canvas,(255,222,180),False,[(cx+3,cy-6),(cx-2,cy),(cx+2,cy),(cx-3,cy+6)],2)
    if hover or selected:
        box=pg.Rect(ZONES[hover or selected])
        draw.rect(canvas,GOLD,box,1,5)
    t.screen.blit(pg.transform.smoothscale(canvas,(round(180*scale),round(360*scale))),origin)
    return hover
