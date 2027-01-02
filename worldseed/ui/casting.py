"""The mold, jet and crucible use the same coordinates as the casting solver."""
from math import cos, sin, radians
from worldseed.entities.components import Vitals
from worldseed.systems import smith_cast as cast, smith_heat
from .field_style import CREAM, GOLD, RULE
from .pottery import CORAL, TEAL, MUTED
from .smith_art import scene

TABLE = (28,104,576,292)


def liquid(points, level):
    """Clip a rotating bowl against a horizontal free surface."""
    clipped = []
    for (x,y),(u,v) in zip(points,points[1:]+points[:1]):
        if y>=level:
            clipped.append((x,y))
        if (y>=level)!=(v>=level):
            clipped.append((round(x+(u-x)*(level-y)/(v-y)),level))
    return clipped


def vessel(b,c,stamina,hot):
    d,s = b.pg.draw,b.canvas
    angle = b.angle if hot and not c.get("rest") else 0
    x,y,sx,sy = cast.pose(b.x,angle,c.get("ticks",0),stamina)
    a = radians(angle)
    def rotate(u,v):
        return (x+round(u*cos(a)+v*sin(a)),y+round(-u*sin(a)+v*cos(a)))
    # Pivot the jaws with the clay pot. The reins remain in the smith's hands.
    for sign in (-1,1):
        path = [rotate(20,sign*22),rotate(47,sign*17),(x+71,y),(x+174,y-sign*24)]
        for width,color in ((13,(20,17,18)),(9,(86,87,91)),(3,(168,163,145))):
            d.lines(s,color,False,path,width)
    d.circle(s,GOLD,(x+71,y),7)
    d.circle(s,(61,51,52),(x+71,y),4)
    wall = [rotate(*pair) for pair in ((-48,-40),(-32,33),(-23,42),(23,42),(32,33),(48,-40))]
    d.polygon(s,(90,46,37) if hot else (67,59,58),wall)
    d.lines(s,(30,24,23),True,wall,10)
    d.lines(s,(188,117,72),False,wall,5)
    remain = cast.CHARGE-c.get("fill",0)-c.get("lost",0)
    # Find the height enclosing the remaining cross-sectional area.
    def area(poly):
        return abs(sum(u*y-x*v for (x,y),(u,v) in zip(poly,poly[1:]+poly[:1])))
    lo,hi = min(v for _,v in wall),max(v for _,v in wall)
    while hi-lo>1:
        mid=(hi+lo)//2
        if area(liquid(wall,mid))*cast.CHARGE > area(wall)*remain*.81:
            lo=mid
        else:
            hi=mid
    mass,speed,flight,travel = cast.stream(remain,angle,cast.LIP_Y-sy)
    level = min(lo,sy) if mass else lo
    for offset,color in ((0,(255,235,145)),(4,(255,157,41)),(16,(237,76,18))):
        metal=liquid(wall,level+offset)
        if len(metal)>=3:
            d.polygon(s,color if hot else (113,93,83),metal)
    if mass:
        jet = [(sx-speed*t//1000,sy+9*t*t//10000) for t in range(0,flight,8)]
        jet.append((sx-travel,cast.LIP_Y))
        for width,color in ((11,(221,65,20)),(7,(255,151,25)),(3,(255,238,153))):
            d.lines(s,color,False,jet,width)
        u,v=jet[-1]
        for j in range(7):
            t=(b.phase*.004+j*.37)%1
            du=round((j-3)*t*10)
            v1=v-round(73*t*(1-t))
            d.line(s,(255,193,53),(u+du,v1),(u+du+du//5,v1-2),2)
        if not cast.LEFT<=u<=cast.RIGHT:
            d.ellipse(s,(255,100,26),(u-18,v,36,9))


def draw(b,w,row,stage):
    pg,d,s = b.pg,b.pg.draw,b.canvas
    active = stage=="crucible"
    setting = stage=="mold"
    c=w.get("casting",{})
    fill=cast.FULL if setting else c.get("fill",0)
    s.blit(scene(pg,"mold",TABLE[2:]),TABLE[:2])
    old=s.get_clip()
    s.set_clip(TABLE)
    for i,color in enumerate(((23,20,24),(116,110,97),(66,63,62),(28,27,31))):
        d.rect(s,color,(193+i*6,310+i*4,224-i*12,70-10*i),border_radius=8)
    d.rect(s,(27,22,22),(cast.LEFT,321,180,23),border_radius=5)
    hot=min(row)>=smith_heat.WORKABLE
    if fill:
        h=max(1,21*fill//cast.FULL)
        d.rect(s,(255,121,24) if hot else (140,135,129),(215,344-h,180,h),border_radius=4)
        d.line(s,(255,234,133) if hot else (202,199,185),(219,344-h),(390,344-h),3)
    if active:
        stamina=b.sim.entities.get(b.sim.player_id,Vitals).stamina
        vessel(b,c,stamina,hot)
        if hot:
            b.buttons["pour"]=pg.Rect(TABLE)
    elif setting and hot:
        s.blit(scene(pg,"steamFX",(126,85),int(b.phase*.01)),(241,240))
    s.set_clip(old)
    if w:
        b.summary(w,row)
    if active:
        b.text(f"Mold   {fill//100}%     ·     Spilled   {c.get('lost',0)/100:.1f}%",648,249,17,GOLD)
        b.gauge(648,274,302,fill//100,GOLD)
        b.text(f"Stamina    {stamina}",648,318,17,CREAM)
        b.gauge(648,343,302,stamina,TEAL if stamina>=40 else CORAL)
        hint = ("Metal set. Reheat this crucible at the furnace." if not hot else
                "Catch your breath. Pouring resumes after one second." if c.get("rest") else
                "Almost out of metal. You need at least 100% in the mold." if c.get("lost",0)>600 else
                "Low stamina makes your grip shake." if stamina<55 else
                "Keep the stream between the rims. You have 6% extra metal.")
        b.lines(hint,648,399,34,CORAL if not hot or stamina<55 else CREAM,17)
        b.text("Drag across the scene to aim. Pull down to tip.",44,437,18,GOLD,bold=True)
        b.text("Raise the tongs or release to stop pouring.",44,474,17,CREAM)
        b.text("A cooling charge can be reheated without losing the fill.",44,509,16,MUTED)
    elif setting:
        left=max(0,w["last"]+smith_heat.SET_MINUTES-b.sim.clock.minute)
        b.text(f"Setting   ·   {left} min left" if left else "Ready to collect",648,266,19,TEAL)
        b.gauge(648,300,302,100-left*100//smith_heat.SET_MINUTES,GOLD)
        b.button("wait",(648,368,302,48),"Wait until ready",left>0)
        b.button("collect",(648,440,302,52),"Collect ingots",not left,True)
        b.text("The casting cools here while you work elsewhere.",44,450,17,CREAM)
        b.text("Next, heat the ingot in the hooded forge.",44,492,17,GOLD)
    else:
        b.text("Empty mold",648,157,23,GOLD,bold=True)
        b.lines("At the smelter, balance the ore and fuel. Keep the melt in the green band, then lift it with tongs.",648,206,34,CREAM,17)
        b.lines("Return here with the crucible to pour.",648,318,32,TEAL,17)
        b.text(f"A full mold takes {smith_heat.SET_MINUTES} game minutes to cool.",44,458,18,CREAM)
