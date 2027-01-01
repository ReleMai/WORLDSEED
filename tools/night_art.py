"""Articulated nocturnal creatures. Bake five bearings and mirror the other three in play."""
import json
from math import sin, cos, pi, sqrt
import pygame as pg

INK = (13,13,26)
STEEL = (45,75,107)
ICE = (133,221,240)
IVORY = (241,240,206)
JADE = (130,251,151)
PLUM = (84,42,87)


def limb(canvas,points,width,color,rim):
    pg.draw.lines(canvas,INK,False,points,width+2)
    pg.draw.lines(canvas,color,False,points,width)
    for a,b in zip(points,points[1:]):
        pg.draw.line(canvas,rim,(a[0]-1,a[1]-width//3),(b[0]-1,b[1]-width//3))


def facet(canvas,a,b,c,color,rim):
    pg.draw.polygon(canvas,color,(a,b,c))
    pg.draw.polygon(canvas,INK,(a,b,c),1)
    pg.draw.line(canvas,rim,b,((a[0]+c[0])//2,(a[1]+c[1])//2),2)


def shell(canvas,x,y,w,h,color,gloss=0):
    # Quantized ellipsoid light, with a cold upper rim and scattered highlights.
    for v in range(-h,h+1):
        for u in range(-w,w+1):
            r = (u/w)**2+(v/h)**2
            if r>1:continue
            lambert = .72*sqrt(1-r)-.54*v/h-.32*u/w
            grain = ((u*113+v*107+u*v*37)%67)/230
            shade = .39+int(5*(lambert+grain))*.16
            if r>.88:
                pixel = INK
            else:
                glint = round(gloss*max(0.,lambert)**17)
                pixel = tuple(max(9,min(255,int(c*shade)+glint)) for c in color)
            canvas.set_at((x+u,y+v),pixel)


def frame(widow,row,col,motion):
    plate = pg.Surface((128,120),pg.SRCALPHA)
    draw = pg.draw
    reach,dip,lift,spring,sweep,impact = motion
    side,depth = sin(row*pi/4),cos(row*pi/4)
    low = col in (2,3)
    walk = 4<=col<12
    age = (col-4)*pi/4 if walk else 0
    t = max(0,col-12)
    strike = sin(t*pi/11)
    hit = max(0.,1-abs(t-impact)/4)
    x = round(62+side*(reach*hit-6*strike-2)+depth*sweep*hit+2*sin(age)+3*sin(t*pi/5))
    y = round((74 if low else 57 if widow else 54)-spring*strike+2*cos(age)*walk+depth*hit*5)
    coat = PLUM if widow else STEEL
    edge = (158,87,136) if widow else (86,157,177)
    eyes = []
    def leg(sign,j):
        long = (j-1.5)*12 if widow else (j-.5)*36
        cycle = age+j*2.82+sign*1.58
        moving = 9*sin(cycle) if walk else 0
        z = int(4*strike+max(0,cos(cycle))*8*walk)
        start = x+round(long*side+sign*depth*9),y+round(6*sign*side+long*depth*.25)
        if widow:
            bend = x+round((long*1.78+moving)*side+sign*depth*(34-abs(j-1.5)*5))
            elbow = (bend,round(y-20+sign*side*7+long*depth*.6-3*cos(cycle)*walk+low*13))
            foot = x+round(side*(2.2*long+moving)+sign*depth*(49-abs(j-1.5)*5))
            end = max(6,min(121,foot)),round(87+long*depth*.31+sign*side*6-z-(lift*hit if j==3 else 0))
            limb(plate,[start,elbow,end],4,coat,edge)
            draw.circle(plate,INK,elbow,4)
            draw.circle(plate,(187,108,68),elbow,3)
            draw.circle(plate,IVORY,(elbow[0]-1,elbow[1]-1),1)
            draw.line(plate,INK,end,(end[0]-sign*2,end[1]+3),2)
        else:
            knee = (start[0]+round(moving*.5+side*(3 if j else -6)),start[1]+16)
            foot = start[0]+round(moving*side+depth*sign*4+hit*side*j*6),round(86+sign*side*3+depth*long*.23-z-j*hit*lift*.6)
            limb(plate,[start,knee,foot],8,coat,edge)
            draw.ellipse(plate,INK,(foot[0]-5,foot[1]-2,11,6))
            draw.line(plate,ICE,(foot[0]-3,foot[1]-1),(foot[0]+3,foot[1]-2))
    def body():
        bx,by=x-round(13*side),y-round(depth*8)
        if widow:
            shell(plate,bx,by-6,22,21,(70,34,82),95)
            for k in range(3):
                dx = bx-11+k*10
                facet(plate,(dx-4,by-6),(dx,by-21+4*abs(k-1)),(dx+4,by-7),(41,160,116),JADE)
            shell(plate,x+round(10*side),y,16,13,PLUM,51)
        else:
            shell(plate,bx,by+5,22,21,STEEL,25)
            shell(plate,x,y,24,25,STEEL,25)
            for k in range(7):
                dx=x+round((k-3)*(6+side))
                dy=y-9-round(7*sin(k*pi/6))
                facet(plate,(dx-6,dy+5),(dx-7-round(side*6),dy-9-(k*7)%15),
                      (dx+6,dy+3),(55,109,136),ICE)
            for k in range(5):
                dx = x-16+8*k
                draw.lines(plate,(86,152,175),False,[(dx-3,y-2),(dx+2,y+6),(dx-1,y+11)],2)
    def face():
        a=x+round((23+4*hit)*side)
        b=y+round(depth*14+hit*dip*.42)+(7 if col==1 else 0)
        if not widow:
            for sign in (-1,1):
                facet(plate,(a+sign*6,b-7),(a+sign*18,b-24),(a+sign*14,b-2),STEEL,ICE)
        shell(plate,a,b,16,13 if widow else 17,(52,27,55) if widow else (55,80,103),36)
        if row>=3:return
        nose = a+round(11*side)
        if not widow:
            shell(plate,nose,b+9,10,7,(97,117,140),25)
            for dx in (-4,4):draw.ellipse(plate,INK,(nose+dx-1,b+8,3,4))
        for sign in (-1,1):
            if row==2 and sign==1:continue
            fx,fy=nose+sign*round(8*depth),b+9
            if widow:
                facet(plate,(fx-3,fy-3),(fx+sign*3,fy+10),(fx+3,fy-4), (181,147,116),IVORY)
            else:
                tx=fx+round(6*side+sign*depth*9)
                limb(plate,[(fx,fy+2),(tx,fy),(tx+round(side*5+sign*depth*3),fy-9)],4,(191,194,179),IVORY)
            ex=a+round(6*side+sign*7*depth)
            ey=b-3
            draw.line(plate,INK,(ex-4,ey-sign),(ex+4,ey+sign),5)
            if not low:
                eyes.append((ex,ey))
                draw.ellipse(plate,JADE if widow else ICE,(ex-2,ey-1,5,3))
                draw.line(plate,IVORY,(ex-1,ey),(ex+1,ey))
                if widow:draw.circle(plate,JADE,(ex-2,ey-5),1)
    count = 4 if widow else 2
    for j in range(count):leg(-1,j)
    if row>=3:face()
    body()
    for j in range(count):leg(1,j)
    if row<3:face()
    if col==3:plate.fill((130,119,137),special_flags=pg.BLEND_RGB_MULT)
    # Keep feet planted when a raised leg changes the silhouette.
    box = plate.get_bounding_rect()
    dy = 96-box.bottom
    tile = pg.Surface((128,96),pg.SRCALPHA)
    tile.blit(plate,(0,dy))
    return tile,[(x,y+dy) for x,y in eyes]


def bake_hunter(name,studies,atlas,motion):
    sheet = pg.Surface((3072,480),pg.SRCALPHA)
    refs = pg.Surface((1536,192),pg.SRCALPHA)
    points = []
    for row in range(5):
        for col in range(24):
            art,eyes = frame(name=='lantern_widow',row,col,motion)
            points.append(eyes)
            sheet.blit(art,(col*128,row*96))
            if col==0 or (col==2 and row==0):
                refs.blit(pg.transform.scale2x(art),((row if col==0 else 5)*256,0))
            if col==0 and row<4:
                card = pg.Surface((160,136),pg.SRCALPHA)
                card.blit(art,(16,20))
                pg.image.save(card,str(atlas.parent/'sprites'/'species'/'illustrated'/f'{name}_{row}.png'))
    pg.image.save(sheet,str(atlas/(name+'.png')))
    pg.image.save(refs,str(studies/(name+'.png')))
    (atlas/(name+'.json')).write_text(json.dumps(points)+'\n',encoding='utf8')
