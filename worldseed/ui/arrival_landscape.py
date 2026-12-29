"""Pixel paintings for the opening. All scenery here is illustrative."""
from math import cos, sin
from worldseed.config import PACKAGE_ROOT
from worldseed.core.rng import PCG32, derive_seed

WIDTH, HEIGHT = 560, 315
SPRITES = PACKAGE_ROOT / 'assets' / 'sprites'
# Zenith, sky, horizon, disc, clouds, peaks, rock, near shore, water, needles.
PALETTES = (
    ('215276','92c2c1','ffdfa0','fff8d1','f0d4ad','81969a','4d777c','21474e','639792','0c3035'),
    ('303863','de7574','ffc165','fff8b1','ffbd79','a56266','694958','332e46','975666','1d2037'),
    ('10152f','34446c','6095aa','f7f8cd','516584','365478','273754','122645','32647d','0b162d'),
)


def blend(a, b, weight):
    t = max(0., min(1., weight))
    return tuple(round(x + (y-x) * t) for x, y in zip(a, b))


class Painting:
    def __init__(self, pg, mode):
        self.pg = pg
        self.mode = mode
        self.rng = PCG32(derive_seed(b"arrival", "lake.painting", mode))
        self.palette = tuple(tuple(bytes.fromhex(c)) for c in PALETTES[mode])
        self.paper = pg.Surface((WIDTH, HEIGHT))
        self.sun = ((366, 83), (348, 105), (374, 68))[mode]
        self.sky()
        self.shore()
        self.foreground()

    def pick(self, a, b):
        return a + self.rng.randbelow(b - a + 1)

    def sky(self):
        pg, p = self.pg, self.paper
        zenith, sky, haze, disc, cloud = self.palette[:5]
        x, y = self.sun
        night = self.mode == 2
        for i in range(159):
            ink = blend(zenith, sky, i/88) if i < 88 else blend(sky, haze, (i-88)/58)
            pg.draw.line(p, ink, (0,i), (WIDTH,i))
        if night:
            for _ in range(166):
                u, v = self.pick(8,552), self.pick(1,86)
                color = blend(sky, disc, self.pick(2,10)/10)
                p.set_at((u,v), color)
                if self.rng.chance(1,15):
                    pg.draw.line(p, color, (u,v-2), (u,v+2))
                    pg.draw.line(p, color, (u-1,v), (u+1,v))
        light = pg.Surface(p.get_size(), pg.SRCALPHA)
        r = (25,33,20)[self.mode]
        for k in range(90,r,-2):
            pg.draw.circle(light, (*disc, int(126*(1-k/90)**2)), (x,y), k)
        p.blit(light,(0,0))
        pg.draw.circle(p, disc, (x,y), r)
        if night:
            for _ in range(10):
                pg.draw.circle(p, (220,232,198), (x+self.pick(-12,12), y+self.pick(-10,10)), self.pick(1,4))
        for _ in range(21):
            u, v = self.pick(80,540), self.pick(22,121)
            w = self.pick(7,32)
            if abs(u-x)<w+7 and abs(v-y)<r:
                continue
            for j in range(9):
                d = self.pick(-w,w)
                h = max(2, round((w-abs(d))*.42))
                ink = blend(cloud,sky,self.pick(1,5)/8)
                pg.draw.ellipse(p, ink, (u+d-w//2,v-h,w,h+2))
            pg.draw.line(p, cloud, (u-2*w,v+2), (u+w,v+2))
        for _ in range(21):
            u,v = self.pick(95,524),self.pick(86,145)
            pg.draw.line(p,blend(haze,disc,.32),(u,v),(u+self.pick(6,52),v))

    def pine(self, x, base, h, ink, rim):
        pg, p, n = self.pg, self.paper, self.pick
        top = base-h
        pg.draw.line(p,ink,(x,top),(x,base))
        pg.draw.polygon(p,ink,[(x,top),(x-h//46,base),(x+h//46,base)])
        pg.draw.line(p,rim,(x-1,top+4),(x-1,top+7))
        for i in range(5,h*9//10, max(2,h//30)):
            r = max(2,round((1+i*.24)*n(6,11)/10))
            for s in (-1, 1):
                z = x+s*r
                pg.draw.polygon(p,ink,[(x,top+i-r//2-3),(z,top+i+r//4),
                                        (x+s*r//3,top+i+r//3+1),(x,top+i+1)])
                for _ in range(r//2+1):
                    d = n(1,r)
                    u, v = x+s*d, top+i+(d-r)//3
                    pg.draw.line(p,ink,(u,v-2),(u+s,v+n(1,4)))
                    if s<0 and n(0,5)==0:
                        pg.draw.line(p,rim,(u,v-2),(u+2,v-3))

    def ridge(self, points, ink, snow):
        pg, p = self.pg, self.paper
        a, b = points[0]
        for c, d in points[1:]:
            for u in range(a,c):
                t = (u-a)/(c-a)
                v = round(b+(d-b)*t + 1.8*sin(u*.37) + 1.2*cos(u*.9) + self.pick(-2,2))
                pg.draw.line(p,ink,(u,v),(u,168))
                depth = round((118-v)*(.33+.13*sin(u*.43)))
                if depth>0:
                    pg.draw.line(p, blend(ink,snow,.8 if d<b else .28), (u,v),(u,v+depth))
                if self.rng.chance(1,3):
                    pg.draw.line(p,blend(ink,snow,.12),(u,v+4),(u-self.pick(0,8),v+self.pick(6,22)))
            a,b=c,d

    def shore(self):
        pg,p,n = self.pg,self.paper,self.pick
        _, _, haze, sun, _, far, peak, shore, lake, needles = self.palette
        self.ridge([(0,103),(180,65),(235,105),(286,71),(336,119),(376,134),
                    (407,102),(458,49),(489,96),(530,65),(560,90)], far, haze)
        self.ridge([(0,121),(150,73),(240,107),(305,138),(330,132),(390,151),
                    (446,104),(464,113),(533,74),(560,99)], peak, far)
        for u in range(WIDTH):
            silhouette = int(145+12*cos(u*.018) + 5*sin(u*.043))
            pg.draw.line(p,shore,(u,silhouette-n(1,6)),(u,171))
            if u%3==0:
                h = n(6,14)
                pg.draw.polygon(p,shore,[(u-2,silhouette),(u,silhouette-h),(u+2,silhouette)])
        # An inhabited spit with a bell tower, a pier and a little skiff.
        pg.draw.polygon(p,needles,[(384,170),(456,149),(517,136),(560,120),(560,173)])
        for i in range(17):
            x = n(402,542)
            y = round(169-(x-395)*.17)
            w, h = n(5,11),n(4,10)
            pg.draw.rect(p,needles,(x,y-h,w,h+2))
            pg.draw.polygon(p,needles,[(x-2,y-h),(x+4,y-h-5),(x+w+2,y-h)])
            p.set_at((x+2,y-h+2),sun)
            p.set_at((x+2,y-h+3),sun)
        for x,y,h in [(439,161,26),(453,157,40),(467,156,20)]:
            top = y-h
            pg.draw.rect(p,needles,(x-4,top,9,h))
            pg.draw.polygon(p,needles,[(x-7,top),(x,top-h//2),(x+7,top)])
            pg.draw.line(p,needles,(x,top-h//2-6),(x,top))
            pg.draw.polygon(p,(172,69,46),[(x,top-h//2-6),(x+9,top-h//2-4),(x,top-h//2-2)])
            for i in range(3):
                pg.draw.line(p,sun,(x-2+2*i,top+2),(x-2+2*i,top+5))
        x,_=self.sun
        reflected = pg.transform.flip(p.subsurface((0,99,WIDTH,72)),False,True)
        for i in range(HEIGHT-171):
            y = 171+i
            color = blend(lake, needles, i/94)
            pg.draw.line(p,color,(0,y),(WIDTH,y))
            if i<72:
                reflected.set_alpha(max(0,158-2*i))
                p.blit(reflected,(n(-1,2),y),(0,i,WIDTH,1))
            for _ in range(9):
                u=n(106,546)
                pg.draw.line(p,blend(color,haze,n(1,4)/12),(u,y),(u+n(3,20),y))
            if i<76 and n(0,4):
                offset=n(-15,15)+round(7*sin(i))
                pg.draw.line(p,blend(sun,color,i/89),(x+offset-n(1,15),y),(x+offset+n(1,14),y))
        for u in range(365,421,8):
            pg.draw.rect(p,needles,(u,166,2,10))
        pg.draw.rect(p,needles,(364,168,60,2))
        pg.draw.polygon(p,needles,[(402,193),(419,193),(415,196),(405,196)])
        pg.draw.line(p,needles,(411,178),(411,194))
        pg.draw.polygon(p,haze,[(410,179),(410,191),(402,191)])

    def foreground(self):
        pg,p,n = self.pg,self.paper,self.pick
        rim = self.palette[3]
        wood = (14,30,36) if self.mode==0 else (17,18,34)
        leaf = (22,50,48) if self.mode==0 else (39,31,46)
        for u in list(range(2,285,8))+list(range(473,560,9)):
            h = n(37,87)+max(0,u-477)//2
            self.pine(u,244,h,self.palette[-1],leaf)
        for u in range(WIDTH):
            y = round(254 - .0009*(u-370)**2 + 3*sin(u/23) + n(-2,2))
            pg.draw.line(p,wood,(u,y),(u,315))
            pg.draw.line(p,leaf,(u,y-1),(u,y+n(0,4)))
            if n(0,4)==1:
                pg.draw.line(p,blend(leaf,rim,n(1,4)/12),(u,y),(u+n(-2,2),y-n(1,6)))
            for _ in range(3):
                v = y+n(4,43)
                pg.draw.line(p,leaf,(u,v),(u+n(1,6),v))
        for x, y, h in ((240,244,178),(210,262,228),(270,252,139),(522,254,209),
                        (547,264,273),(481,245,150),(496,264,182),(157,255,160)):
            self.pine(x,y,h,wood,blend(leaf,rim,.18))
        # Traveler on the ridge. A wool cloak faces the distant lights.
        pg.draw.ellipse(p,(9,17,24),(366,249,55,6))
        pg.draw.line(p,wood,(397,216),(393,253),3)
        pg.draw.polygon(p,(42,29,34),[(375,224),(381,219),(390,221),(394,236),
                                       (390,245),(388,251),(378,251),(377,245),(364,243)])
        pg.draw.polygon(p,(141,54,39),[(377,221),(387,219),(390,224),(383,245),(367,241)])
        pg.draw.polygon(p,(190,83,41),[(378,223),(380,224),(370,240),(366,240)])
        pg.draw.line(p,(217,124,49),(377,222),(367,238))
        pg.draw.circle(p,(39,26,32),(383,217),6)
        pg.draw.arc(p,rim,(377,211,11,12),1.6,3.0)
        pg.draw.line(p,(200,83,44),(378,222),(387,221),2)
        fire = pg.image.load(str(SPRITES/'structures'/'campfire.png'))
        p.blit(pg.transform.scale(fire,(18,21)),(335,236))
        light = pg.Surface((140,104),pg.SRCALPHA)
        for r in range(50,0,-1):
            pg.draw.circle(light,(255,127,28,round(116*(1-r/50)**2)),(70,52),r)
        p.blit(light,(274,193))
        for i in range(4):
            x=289+i*6
            pg.draw.line(p,wood,(x,229),(x,252),2)
            pg.draw.line(p,wood,(x,233),(x+7,232),2)
        for x,y,h in ((318,286,41),(463,302,48),(274,297,48),(546,310,57)):
            for _ in range(48):
                u,v = x+n(-28,26),y-n(2,h)
                pg.draw.line(p,wood,(x+n(-21,21),y),(u,v))
                if n(0,3)==0:
                    pg.draw.circle(p,leaf,(u,v),2)
        # Left-hand scrim behind typography, painted once at source resolution.
        shade = pg.Surface((WIDTH,HEIGHT),pg.SRCALPHA)
        for x in range(324):
            a = max(0,min(1,(324-x)/152))
            pg.draw.line(shade,(4,21,29,round(225*a*a*(3-2*a))),(x,0),(x,315))
        p.blit(shade,(0,0))

    def frame(self, seconds):
        pg = self.pg
        frame = self.paper.copy()
        for i in range(12):
            t = (seconds*.54 + i*.357) % 1
            point = int(344+4*sin(i+t*4)+t*8),int(245-t*27)
            frame.set_at(point,blend((255,214,79),(202,86,36),t))
        for i in range(6):
            x = int(290+(seconds*5+13*i)%123)
            y = 63+round(4*sin(seconds*.8+i))+i%3*4
            wing = round(2*cos(seconds*5+i))
            pg.draw.lines(frame,self.palette[-1],False,[(x-3,y+wing),(x,y+1),(x+3,y+wing)])
        for i in range(16):
            y = 174 + i*4
            x = self.sun[0] + round(18*cos(seconds*.9+i))
            pg.draw.line(frame,self.palette[3],(x,y),(x+5,y))
        return frame
