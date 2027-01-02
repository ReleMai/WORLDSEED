"""Cross-sections of the metal blank. Furniture and grips are fitted after quenching."""
from functools import lru_cache
from math import sin, cos, pi
from .smelter_art import tint, masonry, glow, crucible
from .field_style import ART, CREAM, GOLD
from worldseed.systems.smith_heat import SECTIONS
from worldseed.systems.smith_dies import family, geometry


def metal_color(h):
    colors=((0,(72,99,114)),(44,(154,117,108)),(45,(202,52,24)),
            (69,(248,89,26)),(88,(255,152,36)),(100,(255,216,96)))
    for (a,c),(b,d) in zip(colors,colors[1:]):
        if a<=h<=b:
            return tuple(v+(w-v)*(h-a)//(b-a) for v,w in zip(c,d))


def model(pg,surf,box,rid,shape,heat,outline=False):
    """Project the 16 struck sections with continuous bevels between neighbors."""
    x0,y0,width,height=box
    d=pg.draw
    profile=geometry(rid)
    k=family(rid)
    top,bottom=[],[]
    for j in range(width):
        x=x0+j
        u=j/(width-1)
        i=u*SECTIONS-.5
        section=min(SECTIONS-1,int(i+.5))
        t=min(1,shape[section]/82)
        neighbor=min(SECTIONS-1,max(0,section+(1 if i>section else -1)))
        blend=abs(i-section)**3*4
        t+=(min(1,shape[neighbor]/82)-t)*blend
        h=round(heat[section]+(heat[neighbor]-heat[section])*blend)
        a,b=profile[round(u*256)]
        def y(v):
            return round(y0+height*(.5+v/160))
        top.append((x,y(a)-2))
        bottom.append((x,y(b)+2))
        half=23-7*max(0,1-min(u,1-u)*32)
        lo,hi=y(t*a-(1-t)*half),y(t*b+(1-t)*half)
        color=metal_color(h)
        shine=.9+.07*cos(j*.16)+.05*sin(j*.91)+.06*sin(j*5)
        if k=="auger":
            shine+=.21*sin(u*16*pi)
        prev=lo
        for f,gain in ((.04,1.65),(.18,1.26),(.42,1.04),(.55,.84),(.8,.94),(.95,.63),(1,.42)):
            end=lo+round((hi-lo)*f)
            d.line(surf,tint(color,gain*shine),(x,prev),(x,end))
            prev=end
        if t>.82:
            eye=(k in ("pick","sledge","hammer","axe") and abs(u-(.32 if k=="axe" else .5))<.047)
            gap=(k=="tongs" and (u<.5 or .75<u<.985)) or (k=="loop" and .14<u<.86)
            if eye or gap:
                size=round((hi-lo)*(.16 if eye else .28)*min(1,(t-.82)*6))
                mid=(lo+hi)//2
                d.line(surf,(37,32,36),(x,mid-size),(x,mid+size))
                d.line(surf,color,(x,mid+size),(x,mid+size+1))
    if outline:
        for edge in (top,bottom):
            for j in range(0,width-2,10):
                d.lines(surf,CREAM,False,edge[j:j+7],2)


@lru_cache(maxsize=1)
def dies(pg):
    import json
    path=ART/"smithing"
    return json.loads((path/"dies.json").read_text()),pg.image.load(str(path/"blanks.png"))


def preview(bench,rid,hot,x,y):
    index,sheet=dies(bench.pg)
    if rid in index:
        i=index[rid]
        bench.canvas.blit(sheet,(x,y),(i%6*112,(2*(i//6)+int(hot))*44,112,44))


@lru_cache(maxsize=1)
def anvil(pg):
    surf=pg.Surface((594,284))
    d=pg.draw
    surf.fill((27,24,26))
    for i in range(20):
        d.rect(surf,tint((82,51,37),.6+(i*7%13)/32),(i*31,0,30,284))
        for j in range(7):
            x=i*31+(j*9+i)%30
            d.line(surf,(48,31,27),(x,0),(x+2,283))
    for i in range(9):
        d.ellipse(surf,tint((101,59,33),1.1-i*.045),(102+i*4,220+i*3,390-i*8,84))
    for points,base in (
        ([(96,243),(497,243),(497,218),(382,188),(356,158),(382,120),(193,120),(224,178),(191,201),(96,216)],(58,64,67)),
        ([(7,115),(86,39),(585,39),(585,185),(79,185)],(107,119,125)),
        ([(7,115),(83,172),(585,172),(585,195),(111,195)],(60,68,75)),
        ([(81,45),(584,45),(584,166),(81,166)],(89,100,108))):
        d.polygon(surf,base,points)
        d.lines(surf,tint(base,1.45),True,points,2)
    for i in range(650):
        x,y=85+(i*37)%491,51+(i*i*3+i*7)%106
        d.line(surf,tint((87,98,103),.76+(i%15)*.035),(x,y),(x+i%10,y+i%4))
    for x in (137,410):
        d.circle(surf,(27,31,37),(x,229),7)
        d.circle(surf,(133,133,124),(x,228),4)
    return surf


def fractured(pg,job,section):
    """Keep the struck profile and shear it along the final cold blow."""
    scene=anvil(pg).copy()
    billet=pg.Surface((420,142),pg.SRCALPHA)
    model(pg,billet,(0,0,420,142),job["rid"],job["shape"],job["heat"])
    cut=round((section+.5)*420/SECTIONS)
    edges=[cut+round(5*sin(y*.18)+3*sin(y*.5)) for y in range(142)]
    for side in (-1,1):
        piece=billet.copy()
        for y,x in enumerate(edges):
            if piece.get_at((x,y)).a:
                pg.draw.line(piece,(212,200,171) if side<0 else (52,45,44),(x,y),(x+side*3,y))
            pg.draw.line(piece,(0,0,0,0),(x-side,y),(419 if side<0 else 0,y))
        piece=pg.transform.rotate(piece,side*4)
        place=piece.get_rect(center=(328+side*22,108+side*7))
        shade=pg.mask.from_surface(piece).to_surface(setcolor=(10,9,13,151),unsetcolor=(0,0,0,0))
        scene.blit(shade,place.move(3,7))
        scene.blit(piece,place)
    for i in range(24):
        x,y=cut+118+(i*13%29)-14,64+i*37%84
        size=2+i%5
        pg.draw.polygon(scene,(38,42,48),[(x,y),(x+size,y+2),(x-1,y+size)])
        pg.draw.line(scene,(217,194,154),(x,y),(x+size,y+1))
    return scene


def station_scene(b,kind,level):
    pg=b.pg
    d=pg.draw
    phase=b.phase/1000
    surf=masonry(pg).copy()
    if kind=="fire":
        if level:
            surf.blit(glow(pg,level),(0,0),special_flags=pg.BLEND_RGB_ADD)
        for i in range(60):
            x,y=42+i*17%155,85+i*13%17
            color=tint((225,71,11),.42+level*.06+.2*sin(phase*4+i)) if level else (40,36,34)
            d.ellipse(surf,color,(x,y,9,6))
            tip=x+round(5*sin(phase*4+i)),y-6-round(level*(1.7+1.4*sin(i+phase*7)))
            if level:
                d.polygon(surf,(227,81,17),[(x-4,y),(x+5,y),tip])
                d.line(surf,(255,169,31),(x,y),((x+tip[0])//2,(y+tip[1])//2))
        if level:
            from worldseed.presentation.workshop_smoke import panel
            for x in (61,120,176):
                panel(pg,surf,x,78,72,phase+x*.024)
    else:
        trough=kind=="trough"
        for i in range(13):
            rect=(30+i,62+i*.6,180-2*i,48-2*i)
            d.rect(surf,tint((104,66,41) if trough else (93,86,74),.7+i*.046),rect,border_radius=7)
        d.rect(surf,(28,55,63) if trough else (33,32,36),(42,69,156,27),border_radius=6)
        if trough:
            for i in range(46):
                x=45+i*11%136
                y=72+i*5%19+round(sin(phase*3+i))
                d.line(surf,tint((102,182,191),.4+(i%10)*.065),(x,y),(x+4+i%9,y))
            for x in (49,177):
                d.rect(surf,(57,58,59),(x,97,14,13))
                d.circle(surf,GOLD,(x+7,103),2)
        if kind=="pour":
            pot=crucible(pg,10).subsurface((74,34,100,75)).copy()
            d.ellipse(pot,(255,168,42),(8,4,74,17))
            angle=min(60,b.hold//15)
            tip=pg.transform.rotozoom(pot,angle,.63)
            rect=tip.get_rect(center=(158,40))
            if angle>20:
                origin=(158-round(28*cos(angle*.01745)+16*sin(angle*.01745)),
                        40+round(28*sin(angle*.01745)-16*cos(angle*.01745)))
                d.line(surf,(255,116,26),origin,(128,80),7)
                d.line(surf,(255,230,100),origin,(128,80),2)
                width=min(142,b.hold//7)
                d.ellipse(surf,(245,144,36),(120-width//2,75,width,15))
                d.ellipse(surf,(255,201,66),(120-width//3,77,2*width//3,9))
            surf.blit(tip,rect)
    b.canvas.blit(pg.transform.scale(surf,(576,274)),(28,121))
