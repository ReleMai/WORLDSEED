"""Hand-coloured woodcut scenes printed on the facing leaf of a manuscript."""
from functools import lru_cache
import math

INK = (58, 64, 58)
PINE = (52, 89, 77)
MOSS = (113, 130, 92)
BARK = (101, 65, 43)
GOLD = (202, 150, 69)
RUST = (168, 65, 43)
ROSE = (200, 92, 61)
IVORY = (255, 240, 193)
CREAM = (236, 210, 156)
WATER = (86, 139, 135)


class Print:
    """Two strokes per design unit for clean shapes at either book size."""

    def __init__(self, pg):
        self.pg = pg
        self.s = pg.Surface((800,704),pg.SRCALPHA)

    @staticmethod
    def point(x,y):
        return round(2*x),round(2*y)

    def line(self, color, *points, w=1):
        self.pg.draw.lines(self.s,color,False,[self.point(*p) for p in points],max(1,round(2*w)))

    def poly(self, color, *points, ink=INK):
        path=[self.point(*p) for p in points]
        self.pg.draw.polygon(self.s,color,path)
        if ink:
            self.pg.draw.lines(self.s,ink,True,path,2)

    def dot(self,color,x,y,r,stroke=0):
        self.pg.draw.circle(self.s,color,self.point(x,y),round(2*r),round(stroke*2))

    def frame(self, color, extra, stroke):
        self.pg.draw.rect(self.s,color,(*self.point(26-extra,16-extra),*self.point(348+2*extra,285+2*extra)),
                          round(stroke*2),border_top_left_radius=286,border_top_right_radius=286)

    def house(self, x,y,w,h,spire=False):
        self.poly(CREAM,(x-w,y-h),(x+w,y-h),(x+w,y),(x-w,y))
        self.poly(IVORY,(x-w,y-h),(x-w/2,y-h-9),(x,y-h),(x,y),(x-w,y))
        self.poly(RUST,(x-w/2,y-h-9),(x+w*.67,y-h-9),(x+w+2,y-h+1),(x-1,y-h+1))
        self.line(BARK,(x-w-2,y-h+1),(x-w/2,y-h-11),(x+1,y-h+1),w=2)
        for i in range(5):
            self.line(BARK,(x+1+i*w/6,y-h+1),(x-w*.32+i*w/6,y-h-8),w=.6)
        for dx in (.2,.7):
            self.line(BARK,(x+w*dx,y-h+4),(x+w*dx,y-h+8),w=3)
        self.line(BARK,(x-w*.5,y-9),(x-w*.5,y),w=5)
        if spire:
            self.poly(IVORY,(x-7,y-h-33),(x+7,y-h-33),(x+7,y-h-9),(x-7,y-h-9))
            self.poly(PINE,(x-10,y-h-33),(x,y-h-63),(x+10,y-h-33))
            self.dot(BARK,x,y-h-24,4)
            self.dot(GOLD,x,y-h-24,2)
            self.line(BARK,(x,y-h-73),(x,y-h-61),w=1.5)
            self.poly(ROSE,(x,y-h-73),(x+16,y-h-70),(x,y-h-67))

    def pine(self,x,y,h):
        self.line(BARK,(x,y-h),(x,y),w=2)
        for i in range(6):
            yy=y-h+i*h*.112
            span=h*(.062+i*.021)
            self.poly(PINE,(x,yy),(x-span,yy+h*.25),(x,yy+h*.22),(x+span,yy+h*.25),ink=None)
            self.line(INK,(x-span,yy+h*.25),(x,yy+h*.215),(x+span,yy+h*.25),w=.7)
            self.line(MOSS,(x,yy+3),(x-span*.78,yy+h*.22),w=1.3)

    def tree(self,x,y,h):
        self.line(BARK,(x+4,y),(x-2,y-h*.28),(x+2,y-h*.65),w=5)
        self.line(BARK,(x-2,y-h*.28),(x-16,y-h*.4),(x-18,y-h*.7),w=3)
        self.line(BARK,(x,y-h*.2),(x+17,y-h*.47),w=3)
        for dx,dy,r in ((-19,36,21),(18,29,25),(1,13,24),(-3,30,23)):
            self.dot(PINE,x+dx,y-h+dy,r)
            self.dot(MOSS,x+dx-2,y-h+dy-4,r-3)
            self.dot(PINE,x+dx,y-h+dy,r,1)
            for i in range(4):
                xx,yy=x+dx+(11*i+dy)%21-11,y-h+dy+(8*i+dx)%23-10
                self.dot(BARK,xx,yy,3)
                self.dot(ROSE,xx,yy-1,2.5)
                self.dot(IVORY,xx-1,yy-2,.8)

    def ship(self,x,y,w,sail=True):
        self.poly(BARK,(x-w,y-10),(x+w,y-10),(x+w*.64,y),(x-w*.8,y))
        self.line(GOLD,(x-w,y-8),(x+w,y-8))
        if sail:
            self.line(BARK,(x,y-10),(x,y-15-w*1.5),w=2)
            self.poly(IVORY,(x+2,y-w*1.5-10),(x+w*.85,y-17),(x+3,y-13))
            self.poly(CREAM,(x-3,y-w*1.1-9),(x-w*.91,y-14),(x-2,y-16))
            self.poly(RUST,(x,y-16-w*1.5),(x-15,y-11-w*1.5),(x,y-8-w*1.5))
        else:
            for i in range(10):
                u=x-35+i*7
                if i<9:
                    self.dot(BARK,u,y-21,2.5)
                    self.line(PINE,(u,y-18),(u,y-10),w=5)
                self.line(BARK,(u-5,y-14),(u+10,y+9),w=1.7)
                self.line(BARK,(u+7,y+5),(u+11,y+10),w=3)
        for i in range(4):
            span=w*(1-i/5)
            self.line(IVORY,(x-span,y+2+i*3),(x+span,y+2+i*3),w=.6)

    def windmill(self,x,y):
        self.poly(IVORY,(x-20,y),(x-10,y-72),(x+10,y-72),(x+20,y))
        self.poly(RUST,(x-15,y-70),(x,y-84),(x+15,y-70))
        self.line(BARK,(x,y-13),(x,y),w=8)
        self.line(BARK,(x,y-34),(x,y-27),w=5)
        for sign in (-1,1):
            for other in (-1,1):
                a,b=sign*.76,other*.66
                def at(u,v):
                    return x+a*u+b*v,y-60+b*u-a*v
                self.poly(CREAM,at(12,0),at(54,0),at(54,10),at(12,7))
                self.line(BARK,at(0,0),at(54,0),w=2)
                for j in range(14,55,5):
                    self.line(BARK,at(j,0),at(j,6+j/14),w=.6)
        self.dot(BARK,x,y-60,4)

    def emblem(self,subject):
        """Silhouettes of the objects for which there is no stock item."""
        if subject=="apple":
            self.line(BARK,(198,275),(197,260),(203,254),w=4)
            self.poly(PINE,(201,266),(210,257),(223,256),(218,264),(205,269))
            for x in (192,208):
                self.dot(RUST,x,289,19)
                self.dot(ROSE,x-2,285,14)
            self.line(IVORY,(180,287),(182,282),(187,279),w=3)
        elif subject=="compass":
            self.dot(IVORY,200,288,32)
            self.dot(BARK,200,288,32,2)
            for i in range(8):
                a=i*math.tau/8
                x,y=math.cos(a),math.sin(a)
                r=36 if i%2==0 else 23
                self.poly(RUST if i==6 else PINE,(200+x*r,288+y*r),
                          (200-y*6,288+x*6),(200+y*6,288-x*6))
            self.dot(GOLD,200,288,5)
        elif subject=="lamp":
            self.dot(BARK,200,263,7,2)
            self.poly(IVORY,(183,274),(217,274),(215,306),(185,306))
            self.poly(GOLD,(188,305),(189,289),(196,293),(206,277),(213,304))
            self.poly(RUST,(193,304),(202,289),(207,304))
            self.poly(INK,(179,274),(193,264),(207,264),(221,274))
            self.line(INK,(181,306),(219,306),w=5)
        elif subject=="hive":
            for i in range(7):
                r=12+i*2
                self.poly(GOLD,(200-r,265+6*i),(200+r,265+6*i),
                          (204+r,271+6*i),(196-r,271+6*i))
            self.dot(INK,200,298,6)
        elif subject=="home":
            self.house(200,302,21,23)
            self.line(PINE,(177,308),(218,308),w=2)
        elif subject=="boat":
            self.ship(200,310,23)
        elif subject=="bell":
            self.dot(INK,200,306,6)
            self.dot(BARK,200,264,5,2)
            self.poly(GOLD,(176,303),(183,296),(186,276),(195,267),
                      (205,267),(214,276),(217,296),(224,303))
            self.line(BARK,(176,303),(224,303),w=3)
            self.line(IVORY,(189,294),(192,277),(197,272),w=3)

    def background(self,scene,key,subject):
        night=scene in ("stars","snow","water") or subject=="lamp"
        self.frame((61,94,106) if night else (238,204,147),0,0)
        x=131+key%122
        y=86
        self.dot((66,104,112) if night else (242,186,113),x,y,54)
        self.dot(IVORY if night else ROSE,x,y,39)
        for i in range(44):
            a=i*math.tau/44
            radius=53+(i%3)*3
            self.line(IVORY if not night else GOLD,
                      (x+42*math.cos(a),y+42*math.sin(a)),
                      (x+radius*math.cos(a),y+radius*math.sin(a)),w=.85)
        for i in range(21):
            xx=79+(i*67+key)%213
            yy=57+(i*71+key)%68
            if night:
                self.dot(IVORY,xx,yy,1.1)
                self.line(IVORY,(xx,yy-3),(xx,yy+3),w=.6)
            elif abs(xx-x)>24:
                self.line(IVORY,(xx-12,yy),(xx+16,yy),w=1 if i%3 else 2)
        if not night:
            for i in range(5):
                xx=120+(key*3+19*i)%171
                yy=48+(key+11*i)%39
                self.line(INK,(xx-5,yy),(xx,yy+3),(xx+5,yy-1),w=1.3)
        if scene!="ocean":
            self.poly((119,142,129),(26,164),(49,130),(75,143),(143,78),(178,119),
                      (219,93),(262,127),(305,80),(374,162),(374,204),(26,204))
            for px,py,span in ((143,78,43),(305,80,64),(219,93,39)):
                for i in range(3,span-2,4):
                    self.line(INK,(px+i*.6,py+i+1),(px+i*.5-10,py+i+13),w=.6)
                self.poly(IVORY,(px,py),(px+16,py+20),(px+4,py+12),
                          (px,py+19),(px-4,py+12),(px-21,py+22),ink=None)
        self.poly((151,151,96),(26,170),(63,140),(138,155),(199,180),(312,140),
                  (374,166),(374,212),(26,212),ink=LEAD)
        for i in range(41):
            xx=32+i*8
            yy=180+10*math.sin(xx*.04)
            self.pine(xx,yy,17+(i*7+key)%24)
        wet=scene in ("river","water","ocean","bridge","town")
        land_color=WATER if wet else (234,225,189) if scene=="snow" else (202,159,78)
        self.poly(land_color,(26,181),(74,177),(200,188),(307,171),(374,179),(374,301),(26,301))
        if wet:
            for i in range(184):
                xx=30+(i*91+key)%305
                yy=186+(i*13+key)%112
                self.line(IVORY if i%3 else PINE,(xx,yy),(xx+6+i%28,yy),w=.7)
        else:
            for i in range(14):
                xx=36+i*25
                self.line(BARK if scene!="snow" else MOSS,(xx,300),(160+i*5,190))
                self.line(IVORY,(xx+5,300),(160+i*5,190),w=1.5)
        if scene=="bridge":
            self.poly(BARK,(26,173),(374,173),(374,217),(26,217))
            for xx in range(55,370,58):
                self.dot(WATER,xx,204,24)
            self.poly(CREAM,(26,158),(374,158),(374,177),(26,177))
            for xx in range(27,374,8):
                self.line(BARK,(xx,159),(xx,176),w=.7)
        if scene=="town":
            for i in range(8):
                self.house(53+i*41,177+(i%2)*4,18,19+(i*11)%16,i==4)
        elif scene=="mill":
            self.house(265,175,26,24)
            self.windmill(154,181)
        elif scene in ("river","bridge","water","ocean"):
            if scene!="ocean":
                self.house(86,163,21,20)
            if scene=="river" and subject=="home":
                self.house(197,212,31,32)
                self.poly(BARK,(153,212),(241,212),(233,220),(159,220))
                for x in range(166,233,12):
                    self.dot(GOLD,x,216,3)
            elif scene=="water" and subject=="ancient_key":
                for x in range(164,236,8):
                    self.line(INK,(x,218),(x,154+abs(x-200)//3),w=3)
                for y in (173,201):
                    self.line(INK,(163,y),(231,y),w=3)
                for x in (156,240):
                    self.line(BARK,(x,148),(x,218),w=10)
                    self.dot(CREAM,x,148,7)
            else:
                self.ship(184,218 if scene == "river" else 230,41,scene!="river" or subject!="copper_coin")
            if scene=="ocean":
                self.ship(277,201,23)
        else:
            self.house(202,178,22,24)
            self.house(242,181,14,17)
        for sign in (-1,1):
            def pos(n):
                return 200+sign*n
            self.poly(PINE,(pos(174),209),(pos(137),230),(pos(78),272),(pos(44),301),(pos(174),301))
            if scene == "orchard":
                self.tree(pos(119),229,134)
            else:
                for i in range(3):
                    self.pine(pos(148-i*18),235+12*i,114-25*i+(key%23))
            for i in range(10):
                xx=pos(164-i*12)
                yy=299
                h=27+(key+19*i)%25
                self.line(GOLD,(xx,yy),(xx+sign*8,yy-h))
                for j in range(4):
                    x0=xx+sign*(6-j)
                    y0=yy-h+4*j
                    self.line(CREAM,(x0-4,y0-5),(x0,y0),(x0+4,y0-5),w=1.6)
        self.frame(INK,0,2)
        self.frame(GOLD,4,1)
        self.frame(BARK,8,1.5)
        for r,c in ((54,INK),(52,GOLD),(49,IVORY),(46,BARK),(45,CREAM)):
            self.dot(c,200,288,r)
        for i in range(24):
            a=i*math.tau/24
            self.dot(IVORY,200+50*math.cos(a),288+50*math.sin(a),1)


LEAD=(83,91,78)


@lru_cache(maxsize=16)
def _woodcut(pg, scene, subject, key, width, height):
    art=Print(pg)
    art.background(scene,key,subject)
    art.emblem(subject)
    return pg.transform.smoothscale(art.s,(width,height))


EMBLEMS={"home","boat","lamp","hive","compass","apple","bell"}


def vignette(term, area, plate):
    """Cache only the current working set of illustrated leaves."""
    pg=term.pg
    w=int(min(area.w,area.h*400/352))
    h=round(w*352/400)
    key=sum((i+1)*ord(ch) for i,ch in enumerate(plate.caption))
    image=_woodcut(pg,plate.scene,plate.subject,key,w,h)
    rect=image.get_rect(center=area.center)
    term.screen.blit(image,rect)
    if plate.subject not in EMBLEMS:
        icon=pg.Rect(0,0,round(w*.175)+8,round(w*.175)+8)
        icon.center=(rect.centerx, rect.y+round(h*288/352))
        term._panel_item_icon("core:"+plate.subject,icon)
