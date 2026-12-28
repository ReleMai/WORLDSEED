"""Native pixel-art tools for the WORLDSEED equipment catalog."""
import hashlib
from PIL import Image, ImageDraw

INK=(29,21,24)
GILT=(202,132,41)
GOLD=(255,210,108)
LIGHT=(255,235,189)
HIDE=(139,72,39)
WOOD=(170,99,50)
CLOTH=(60,105,95)
BONE=(218,189,137)
IRON=(121,143,156)
GEM=(53,187,161)
RUST=(160,55,31)


def shade(color,v):
    return tuple(max(0,min(255,c+v)) for c in color)


def material(key):
    palettes=(
        ('steel silver',(155,187,202)), ('iron ore plated lamellar',IRON),
        ('basalt flint',(81,88,99)), ('crystal',(91,170,174)),
        ('stone granite rock',(135,130,119)), ('clay ceramic stoneware',(181,87,53)),
        ('antler horn bone',BONE), ('copper',(209,106,56)),
        ('wicker fiber braided line',(193,151,83)), ('paper sailcloth',(207,188,143)),
        ('quilted padded',(108,111,77)), ('fur winter wool',(130,96,75)),
        ('bark pitch',(96,84,58)), ('leather hide',(145,76,42)),
        ('crafted',(105,117,138)), ('wood timber',WOOD))
    return next((c for names,c in palettes if any(n in key for n in names.split())), IRON)


class Plate:
    def __init__(self,k):
        self.key=k
        self.seed=int(hashlib.sha256(k.encode()).hexdigest()[:8],16)
        self.image=Image.new('RGBA',(64,64))
        self.pen=ImageDraw.Draw(self.image)
        self.m=material(k)
        self.trim=(CLOTH,RUST,GILT,(88,90,125),(138,83,53))[self.seed%5]

    def poly(self,color,*points,edge=INK):
        self.pen.polygon(points,fill=color,outline=edge)

    def disk(self,x,y,r,c,ry=None,edge=INK):
        ry=ry or r
        self.pen.ellipse((x-r,y-ry,x+r,y+ry),fill=c,outline=edge)

    def line(self,c,width,*points):
        self.pen.line(points,fill=c,width=width,joint='curve')

    def rod(self,a,b,c,width):
        self.line(INK,width+2,a,b)
        self.line(c,width,a,b)
        if width>2:self.line(shade(c,50),1,(a[0]-1,a[1]-1),(b[0]-1,b[1]-1))

    def pin(self,x,y):
        self.disk(x,y,2,GILT)
        self.pen.point((x-1,y-1),fill=LIGHT)
        self.pen.point((x,y),fill=GOLD)

    def finish(self):
        """One-pixel bevels, material grain and reflected light on the new drawing."""
        img=self.image.copy()
        out=img.load()
        src=self.image.load()
        for y in range(64):
            for x in range(64):
                rgb=src[x,y]
                if not rgb[3] or rgb[:3]==INK:continue
                grit=((self.seed ^ (x*27133+y*30593))%19)-9
                v=grit+(57-x-y)//4
                if y and src[x,y-1]!=rgb:v+=38
                elif y<63 and src[x,y+1]!=rgb:v-=35
                if x and src[x-1,y]!=rgb:v+=15
                elif x<63 and src[x+1,y]!=rgb:v-=23
                out[x,y]=(*shade(rgb[:3],v),255)
        return img
