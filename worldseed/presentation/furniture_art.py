"""Carved furniture and soft furnishings. All designs are object-local
cutouts, independent of the room, contents, ownership and hit test."""
from functools import lru_cache
from pathlib import Path

from .character_attire import mix

INK=(31,17,13)
OAK=(158,94,46)
NUT=(104,53,22)
GOLD=(244,191,99)
LINEN=(239,220,173)
COPPER=(173,80,43)
IRON=(91,100,118)
PINE=(56,119,107)
RED=(173,61,47)
BLUE=(62,96,132)


class Joinery:
    """Small pixel drawing tools shared by domestic and workshop craft."""
    def __init__(self,pg,kind):
        self.d=pg.draw
        self.pg=pg
        self.image=pg.Surface((144,144),pg.SRCALPHA)
        self.kind=kind

    def line(self,color,*points,w=1):
        self.d.lines(self.image,color,False,points,w)

    def box(self,color,x,y,w,h,edge=None,r=0):
        rect=(x,y,w,h)
        self.d.rect(self.image,color,rect,border_radius=r)
        if edge:
            self.d.rect(self.image,edge,rect,1,border_radius=r)

    def oval(self,color,x,y,w,h,edge=None):
        rect=(x-w,y-h,w*2+1,h*2+1)
        self.d.ellipse(self.image,color,rect)
        if edge:
            self.d.ellipse(self.image,edge,rect,1)

    def poly(self,color,*points,edge=INK):
        self.d.polygon(self.image,color,points)
        if edge:
            self.d.polygon(self.image,edge,points,1)

    def rose(self,x,y,r=6,color=GOLD):
        self.poly(color,(x-r,y),(x,y-r),(x+r,y),(x,y+r))
        self.oval(NUT,x,y,max(1,r//3),max(1,r//3))

    def plank(self,x,y,w,h,color=OAK):
        self.box(color,x,y,w,h,INK,1)
        light=mix(color,LINEN,.48)
        dark=mix(color,INK,.46)
        self.line(light,(x+1,y+h-3),(x+1,y+1),(x+w-2,y+1))
        self.line(dark,(x+w-2,y+2),(x+w-2,y+h-2),(x+2,y+h-2),w=2)
        if min(w,h)<7:
            return
        # Split oak grain follows the long axis and stops at the bevel.
        length, thickness = max(w,h), min(w,h)
        def point(a,b):
            return (x+a,y+b) if w>=h else (x+b,y+a)
        if color not in (OAK,NUT,PINE) or length<20:
            self.line(mix(light,color,.66),point(3,2),point(length//2,2))
            return
        for i in range(3,thickness-3,2):
            a=(x*7+y*13+i*i*3)%(length-12)+2
            b=min(a+5+(i*13+y)%(length//2),length-4)
            shade=mix(color,light if i%5<3 else dark,.40)
            self.line(shade,point(a,i),point((a+b)//2,i),point(b,i+1))
        if length>=46 and thickness>=10:
            for p in (5,length-6):
                cx,cy=point(p,thickness//2)
                self.oval(dark,cx,cy,1,1)
                self.image.set_at((cx,cy+1),light)
            if w>h and h<25:
                cx,cy=point(12+(x+y*3)%(length-24),h//2)
                self.oval(mix(color,dark,.57),cx,cy,4,1)
                self.line(light,(cx-2,cy+2),(cx+2,cy+2))

    def padded(self,x,y,w,h,color):
        self.box(mix(color,INK,.35),x,y,w,h,INK,6)
        self.box(color,x+2,y+2,w-5,h-6,r=5)
        self.line(mix(color,LINEN,.48),(x+3,y+h-7),(x+3,y+5),(x+7,y+3),(x+w-7,y+3))
        if h<=19:
            self.line(mix(color,INK,.25),(x+4,y+6),(x+10,y+10),(x+5,y+9))
            return
        shadow=mix(color,INK,.25)
        glint=mix(color,LINEN,.28)
        for yy in range(y+7,y+h-8,4):
            self.line(shadow,(x+w-6,yy),(x+w-6,yy+1))
            self.line(glint,(x+5,yy),(x+5,yy+1))
        for xx in range(x+7,x+w-7,5):
            self.line(shadow,(xx,y+h-8),(xx+2,y+h-8))
        for xx in range(x+11,x+w-6,18):
            for yy in range(y+10,y+h-5,17):
                self.line(shadow,(xx-4,yy-3),(xx,yy),(xx+3,yy-3))
                self.oval(mix(color,INK,.42),xx,yy,2,2)
                self.oval(mix(color,LINEN,.6),xx,yy+2,1,1)

    def post(self,x,top,bottom):
        self.plank(x-5,top,11,bottom-top,NUT)
        for y in (top+3,bottom-10):
            self.plank(x-6,y,13,6)
        self.oval(GOLD,x,top,4,4,INK)
        self.oval(LINEN,x-1,top-1,1,1)
        self.line(COPPER,(x-2,top+2),(x+1,top+3),(x+3,top))

    def seat(self):
        k=self.kind
        stool='stool' in k
        bench=k in ('bench','carved_bench','corner_settee')
        wide=58 if bench else 27
        left=72-wide
        for x in (left+8,72+wide-8):
            self.post(x,96,138)
        arms=k in ('oak_armchair','padded_armchair','corner_settee')
        if not stool and k!='bench':
            y=73 if bench else 12 if k in ('high_back_chair','padded_armchair') else 39
            for x in (left+7,72+wide-7):
                self.post(x,y,104)
            if k in ('padded_armchair','corner_settee'):
                self.padded(left+5,y+3,wide*2-10,103-y,RED if bench else PINE)
            else:
                for x in range(left+15,left+wide*2-12,10):
                    self.plank(x,y+9,7,92-y)
            self.plank(left,y,wide*2,13,NUT)
            self.rose(72,y+6,7)
            if k=='high_back_chair':
                self.padded(56,29,32,60,BLUE)
                self.rose(72,56,11)
        if k=='round_stool':
            self.oval(NUT,72,102,29,16,INK)
            self.oval(OAK,72,97,29,15,INK)
            self.oval((194,130,68),72,96,22,10,GOLD)
            self.rose(72,96)
        else:
            self.plank(left,94,wide*2,23)
            self.plank(left,111,wide*2,10,NUT)
            if k in ('padded_armchair','corner_settee'):
                self.padded(left+1,89,wide*2-2,25,RED if bench else PINE)
            if k=='carved_bench':
                for x in range(28,123,14):
                    self.rose(x,102,5)
            if arms:
                for x in (left+3,72+wide-4):
                    self.plank(x-4,82,9,30,NUT)
                    self.plank(x-6,78,13,12)

    def bed(self):
        k=self.kind
        bunk=k=='bunk_bed'
        canopy=k=='canopy_bed'
        cradle=k=='cradle'
        w=51 if k=='double_bed' else 39 if canopy else 30
        left=72-w
        cover={'linen_cot_bed':LINEN,'bunk_bed':BLUE,'double_bed':RED,
               'canopy_bed':(120,54,73),'cradle':(192,135,71)}.get(k,PINE)
        def mattress(y,h):
            self.plank(left,y,2*w,h,NUT)
            self.plank(left-1,y,2*w+2,12)
            self.padded(left+4,y+9,2*w-8,h-10,(231,203,163))
            for sign in ((-1,1) if k=='double_bed' else (0,)):
                px=72+sign*23
                self.padded(px-19,y+9,38,18,(244,231,206))
            self.padded(left+4,y+26,2*w-8,h-28,cover)
            self.box(mix(cover,LINEN,.55),left+5,y+28,2*w-11,7)
            self.line(INK,(left+5,y+36),(72+w-7,y+36))
            for x in range(left+9,72+w-8,7):
                self.line(mix(cover,NUT,.42),(x,y+31),(x+2,y+31))
            if h>64:
                self.line(GOLD,(left+6,y+h-15),(72+w-8,y+h-15),w=2)
                self.line(LINEN,(left+6,y+h-12),(72+w-8,y+h-12))
                for xx in range(left+10,72+w-8,10):
                    self.rose(xx,y+h-15,3,LINEN)
            self.plank(left-2,y+h-6,2*w+4,10)
        if bunk:
            mattress(71,56)
            mattress(12,55)
            for y in range(72,133,11):
                self.plank(79,y,22,5)
            for x in (78,98):
                self.plank(x,62,5,74)
        else:
            mattress(50 if cradle else 29 if canopy else 19,76 if cradle else 98 if canopy else 108)
        for x in (left,72+w):
            self.post(x,8 if canopy else 109,139)
            if canopy:
                i=1 if x<72 else -1
                self.poly(RED,(x-4*i,8),(x+23*i,8),(x+7*i,69),(x+13*i,122),(x-5*i,128))
                self.line(GOLD,(x+18*i,11),(x+3*i,69),(x+8*i,121),w=2)
                self.rose(x+3*i,69)
        if canopy:
            self.plank(left-6,6,2*w+12,14,NUT)
            for x in range(left,72+w+1,12):
                self.rose(x,15,5)
        elif cradle:
            for x in range(left+2,72+w,11):
                self.plank(x,88,6,36)
            self.plank(left-3,84,2*w+6,9)
            self.line(NUT,(left-6,132),(72,139),(77+w,132),w=5)

    def drawer(self,x,y,w,h,color=OAK):
        self.plank(x,y,w,h,color)
        self.box(mix(color,INK,.36),x+3,y+3,w-6,h-6)
        self.plank(x+5,y+5,w-10,h-10,mix(color,INK,.12))
        cx,cy=x+w//2,y+h//2
        for a in ((cx-15,cx+15) if w>=60 else (cx,)):
            self.oval(GOLD,a,cy,4,3,INK)
            self.oval(NUT,a,cy+1,2,1)
            self.line(LINEN,(a-2,cy-1),(a,cy-1))

    def cabinet(self):
        k=self.kind
        short=k in ('house_chest','ironbound_coffer')
        wide=53 if 'shelf' in k or k=='scroll_bookcase' else 44
        left=72-wide
        top=58 if short else 28 if k in ('oak_dresser','cupboard') else 11
        color=PINE if k=='painted_wardrobe' else OAK
        self.plank(left,top,wide*2,126-top,NUT)
        for x in (left+4,72+wide-5):
            self.post(x,top,135)
        self.plank(left-5,top-3,wide*2+10,11,color)
        self.plank(left-3,121,wide*2+6,11,NUT)
        if short:
            self.plank(left,top+4,wide*2,24)
            for y in (top+29,top+46):
                self.plank(left,y,wide*2,17)
            for x in (left+10,72+wide-18):
                self.plank(x,top,9,68,IRON if k=='ironbound_coffer' else NUT)
                for y in range(top+5,125,19):
                    self.oval(GOLD,x+4,y,2,2,INK)
            self.box(IRON,61,77,22,21,INK,3)
            self.rose(72,87,9)
        elif k in ('scroll_bookcase','wall_shelf'):
            for j,y in enumerate((44,79,114)):
                self.plank(left+3,y,wide*2-6,8)
                if k=='scroll_bookcase':
                    for i in range(9):
                        x=left+10+i*10
                        h=17+(i*7+j*5)%10
                        p=(PINE,RED,BLUE,LINEN,NUT)[(i+j)%5]
                        self.plank(x,y-h,10,h,p)
                        self.line(GOLD,(x+1,y-h+5),(x+8,y-h+5))
                        self.line(GOLD,(x+1,y-4),(x+8,y-4))
                else:
                    for i in range(3-j%2):
                        x=left+24+i*28
                        glaze=(COPPER,PINE,(165,134,81),BLUE)[(i+j)%4]
                        self.oval(glaze,x,y-10,10,10,INK)
                        self.line(mix(glaze,INK,.45),(x+6,y-14),(x+8,y-10),(x+3,y-3),w=2)
                        self.line(GOLD,(x-8,y-7),(x+7,y-7))
                        self.oval(GOLD,x,y-18,7,3,INK)
                        self.oval(INK,x,y-18,4,1)
                        self.line(LINEN,(x-6,y-12),(x-5,y-6),w=2)
        elif k=='oak_dresser':
            for y in (36,57,78,99):
                self.drawer(left+10,y,wide*2-20,21)
        else:
            for sign in (-1,1):
                x=left+9 if sign<0 else 72
                self.drawer(x,top+9,wide-9,90-top,color)
                for y in (top+22,77):
                    self.rose(x+17,y,8 if k=='painted_wardrobe' else 4)
                if k=='corner_cabinet':
                    self.line(GOLD,(x+5,top+14),(x+29,82),(x+5,82),(x+29,top+14))
            self.drawer(left+9,101,wide*2-18,19)

    def table(self):
        k=self.kind
        desk=k in ('writing_desk','scribe_desk')
        bench='bench' in k
        w=60 if bench or k=='large_table' else 48
        left=72-w
        for x in (left+9,72+w-9):
            self.post(x,88,137)
        if desk:
            self.plank(left+6,41,w*2-12,34,NUT)
            for x in (left+9,72+w-44):
                self.drawer(x,46,35,19)
            self.drawer(77,106,36,24)
        for y in (66,80,94):
            self.plank(left,y,w*2,14)
        self.plank(left-2,105,w*2+4,10,NUT)
        if bench:
            self.plank(30,58,70,18,(190,131,74))
            self.plank(35,63,68,15,(219,154,91))
            self.line(INK,(53,92),(82,62),w=9)
            self.line(OAK,(53,92),(82,62),w=5)
            self.line(INK,(71,54),(91,72),w=13)
            self.line(IRON,(71,54),(91,72),w=9)
            self.line(LINEN,(75,52),(93,68),w=2)
            if k=='toolmakers_workbench':
                self.plank(102,62,20,37,IRON)
                self.rose(112,77)
            if k=='joiners_workbench':
                self.plank(22,92,22,31,IRON)
                self.plank(29,98,9,37,NUT)
        elif desk:
            self.box(LINEN,50,73,39,25,INK)
            for i in range(4):
                self.line(NUT,(56,77+i*5),(80-(i*5)%9,77+i*5))
            self.oval(INK,101,83,9,9)
            self.poly(LINEN,(100,83),(103,57),(117,37),(115,60))
            self.line(IRON,(99,84),(116,42))
            if k=='scribe_desk':
                for x in (31,44):
                    self.oval(GOLD,x,74,5,9,INK)
                self.oval(RED,80,94,6,5,INK)
        elif k=='large_table':
            self.padded(51,63,42,52,RED)
            self.rose(72,82,12)
            for i in range(54,92,5):
                self.line(GOLD,(i,111),(i,118+i%3),w=2)
            for x in (30,111):
                self.oval(NUT,x,85,14,9)
                self.oval(LINEN,x,82,12,9,INK)
                self.oval((213,183,128),x,82,8,5)
                self.oval(NUT,x+11,68,6,5,INK)
                self.oval(LINEN,x+11,65,6,4,INK)
                self.oval(COPPER,x+11,65,4,2)
                self.line(IRON,(x+15,79),(x+15,91),w=2)
            self.oval(GOLD,72,70,9,4,INK)
            for x,h in ((66,13),(78,13),(72,21)):
                self.box(LINEN,x-2,69-h,5,h,INK)
                self.oval(COPPER,x,67-h,3,5,INK)
                self.oval(GOLD,x,68-h,2,3)
                self.oval(LINEN,x,69-h,1,2)
        else:
            self.oval(NUT,72,81,16,11,INK)
            self.oval(GOLD,72,77,14,9,INK)
            for x,c in ((65,RED),(78,PINE),(71,COPPER)):
                self.oval(c,x,73,5,5,INK)

    def rug(self):
        vertical=self.kind in ('hall_carpet','bedside_runner')
        w=25 if self.kind=='bedside_runner' else 34 if vertical else 61
        h=63 if vertical else 42
        x,y=72-w,72-h
        color={'bedside_runner':BLUE,'hall_carpet':RED,'hearth_rug':COPPER}.get(self.kind,PINE)
        for side in (-1,1):
            for i in range(x+2,72+w,5):
                self.line(LINEN,(i,72+h*side),(i+1,72+(h+5)*side),w=2)
        self.box(color,x,y,2*w,2*h,INK)
        for pad,c in ((3,GOLD),(6,INK),(10,LINEN)):
            self.d.rect(self.image,c,(x+pad,y+pad,2*(w-pad),2*(h-pad)),2)
        for i in range(x+15,72+w-10,12):
            for j in range(y+16,72+h-10,13):
                self.rose(i,j,4,mix(color,LINEN,.45))
        for sign in (-1,0,1):
            self.rose(72 if vertical else 72+sign*31,72+sign*31 if vertical else 72,
                      13 if sign else 18,LINEN if sign else GOLD)

    def partition(self):
        for i in range(3):
            x=10+41*i
            self.plank(x,40,42,89)
            self.padded(x+5,48,32,71,LINEN)
            self.rose(x+21,81,13,PINE)
            self.post(x,36,135)
        self.post(133,36,135)


_GROUPS = {
    Joinery.seat:'bench carved_bench chair corner_settee high_back_chair oak_armchair padded_armchair round_stool stool',
    Joinery.bed:'bunk_bed canopy_bed cradle double_bed linen_cot_bed single_bed',
    Joinery.cabinet:'corner_cabinet cupboard house_chest ironbound_coffer oak_dresser painted_wardrobe scroll_bookcase wall_shelf wardrobe',
    Joinery.rug:'bedside_runner hall_carpet hearth_rug woven_rug',
    Joinery.table:'carpenter_bench joiners_workbench large_table scribe_desk small_table toolmakers_workbench writing_desk',
    Joinery.partition:'partition_screen',
}
_DOMESTIC = {k:paint for paint,keys in _GROUPS.items() for k in keys.split()}


@lru_cache(maxsize=1)
def _guild_plates():
    # Subset of the existing manifest. Never build a file path from a save ID.
    import json
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "assets/visuals.json").read_text(encoding="utf-8"))
    return {uid.removeprefix("core:").removesuffix("_piece"): root / path
            for uid, path in manifest["interiors"].items()
            if isinstance(path, str) and path.startswith("assets/sprites/interiors/guild/")}


# PixelLab's first column extends past the nominal 64 px boundary.
_STORE_CUTS = {
    "grain_sacks": (20, 16, 52, 48),
    "grain_baskets": (72, 16, 52, 48),
    "bread_rack": (124, 16, 52, 48),
    "pantry_crate": (20, 64, 52, 48),
    "smith_tool_rack": (72, 64, 52, 48),
}


@lru_cache(maxsize=1)
def _stores(pg):
    path = Path(__file__).resolve().parents[1] / "assets/atlases/workroom_stores.png"
    return pg.image.load(str(path))


@lru_cache(maxsize=96)
def furniture_plate(pg,kind):
    """A cached unscaled cutout shared by the software and GPU backends."""
    if kind=="hooded_forge":
        path = Path(__file__).resolve().parents[1]/"assets/sprites/interiors/dev52/hooded_forge.png"
    else:
        path = _guild_plates().get(kind)
    if path and path.is_file():
        image = pg.image.load(str(path))
        return image.subsurface(image.get_bounding_rect()).copy()
    if kind == "market_stall":
        from .exchange_art import stall
        return pg.transform.scale(stall(pg, 2), (144,144))
    from .workshop_art import WORKSHOPS
    paint = _DOMESTIC.get(kind) or WORKSHOPS.get(kind)
    if kind in _STORE_CUTS:
        sprite = _stores(pg).subsurface(_STORE_CUTS[kind])
        return sprite.subsurface(sprite.get_bounding_rect()).copy()
    if not paint:
        # Placement previews and static views share the indoor south cutout.
        from .trade_art import frame
        return frame(pg, kind, 0)
    canvas=Joinery(pg,kind)
    paint(canvas)
    image=canvas.image
    return image.subsurface(image.get_bounding_rect()).copy()
