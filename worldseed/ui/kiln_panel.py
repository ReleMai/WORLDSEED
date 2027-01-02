"""A cutaway of the six kiln shelves. Only the simulation clock heats the clay."""
from functools import lru_cache
from math import cos, pi, sin

from worldseed.systems import kilns, pottery, skills
from .field_style import CREAM, DEEP, GOLD, INK, RULE, TIDE
from .pottery_art import vessel_surface

MUTED = (181,194,166)
READY = (115,222,182)
HEAT = (248,155,89)
STAGES = {"Firing": HEAT, "Cooling": (146,205,226), "Ready": READY, "Cracked": (249,135,111)}


@lru_cache(maxsize=5)
def chamber(pg, stage):
    """Radial firebrick arch, recessed shelf and a gradient of radiant heat."""
    surface = pg.Surface((112,124),pg.SRCALPHA)
    hot = {"Firing": 190, "Cooling": 85}.get(stage, 20)
    pg.draw.rect(surface,(46,31,24),(1,1,110,123),border_top_left_radius=55,border_top_right_radius=55)
    for y in range(54,124,17):
        for x in (2,97):
            pg.draw.rect(surface,(119-y//4,68,46),(x,y,13,16),border_radius=2)
    for i in range(13):
        a,b = i*pi/13+.01,(i+1)*pi/13-.01
        points = [(56+r*cos(t),55-r*sin(t)) for t,r in ((a,41),(a,54),(b,54),(b,41))]
        pg.draw.polygon(surface,(123+i%3*11,72+i%4*4,49),points)
        pg.draw.line(surface,(196,127,77),points[1],points[2])
    for y in range(15,114):
        r = 40 if y>=55 else round((1600-(y-55)**2)**.5)
        glow = hot*y//114
        pg.draw.line(surface,(26+glow,17+glow*2//5,16+glow//9),(56-r,y),(56+r,y))
    pg.draw.rect(surface,(92,55,36),(13,108,86,15))
    pg.draw.line(surface,(147+hot//2,90+hot//3,56),(13,108),(98,108),3)
    pg.draw.line(surface,(59,34,23),(13,114),(98,114),3)
    pg.draw.ellipse(surface,(49,26,21),(22,102,68,9))
    return surface


@lru_cache(maxsize=24)
def miniature(pg, iid, profile, hot):
    body = vessel_surface(pg,profile,pottery.PATTERNS[iid].height,wet=20)
    bounds = body.get_rect().fit(pg.Rect(0,0,76,78))
    image = pg.transform.smoothscale(body,bounds.size)
    if hot:
        image.fill((38,9,0),special_flags=pg.BLEND_RGB_ADD)
    return image


def shelf(bench, index, piece):
    pg, canvas, text = bench.pg, bench.canvas, bench.text
    x, y = 26+296*(index%3), 76+193*(index//3)
    stage = piece["stage"] if piece else "Empty"
    color = STAGES.get(stage,MUTED)
    bench.rect((x,y,286,181),INK,RULE,7)
    text(f"{index+1:02}",x+14,y+19,15,GOLD,bold=True)
    text(bench.ctx.registry.items[piece["id"]].name if piece else "Free slot",
         x+48,y+19,17,CREAM if piece else MUTED,bold=True)
    canvas.blit(chamber(pg,stage),(x+8,y+36))
    if not piece:
        text("Empty",x+134,y+93,17,MUTED)
        bench.rect((x+14,y+165,258,6),TIDE)
        return
    if stage == "Firing":
        from worldseed.presentation.workshop_smoke import panel
        panel(pg,canvas,x+64,y+102,60,bench.phase+index*.47)
        for n in range(9):
            cx = x+31+8*n
            h = round(13+9*sin(bench.phase*7+index+n*5))
            pg.draw.polygon(canvas,(252,153,54),[(cx-5,y+141),(cx+2,y+141-h),(cx+5,y+141)])
    if stage == "Cracked":
        bench.icon("component_ceramic_shards",x+64,y+118,57)
    else:
        image = miniature(pg,piece["id"],tuple(piece["profile"]),stage=="Firing")
        canvas.blit(image,image.get_rect(midbottom=(x+64,y+142)))
    text(stage,x+133,y+52,18,color,bold=True)
    text(f"Finish  {piece['quality']}/100",x+133,y+79,15,CREAM)
    if piece["remaining"]:
        text(f"Crack risk  {piece['risk']}%",x+133,y+103,14,MUTED)
        text(f"{piece['remaining']} min left",x+133,y+137,16,color,bold=True)
    else:
        bench.button(index,(x+126,y+116,146,38),
                     "Take shards" if stage=="Cracked" else "Collect",primary=True)
    bench.rect((x+14,y+165,258,6),TIDE)
    bench.rect((x+14,y+165,round(258*piece["progress"]),6),color)
    mark = x+14+round(258*kilns.FIRING/kilns.CYCLE)
    pg.draw.line(canvas,CREAM,(mark,y+162),(mark,y+174))


def draw_kiln(bench):
    text, piece = bench.text, bench.piece
    rack = kilns.slots(bench.sim,bench.uid)
    text("Kiln",30,39,26,GOLD,title=True)
    text(f"{len(rack)-rack.count(None)} / {len(rack)} occupied",135,39,17,CREAM,bold=True)
    text(f"Fire  {kilns.FIRING} min     /     Cool  {kilns.COOLING} min",413,39,17,MUTED)
    for index, job in enumerate(rack):
        shelf(bench,index,job)
    bench.rect((26,469,878,110),DEEP,RULE)
    if piece:
        name = bench.ctx.registry.items[piece["id"]].name
        risk = pottery.crack_risk(piece["quality"],skills.bonus(bench.sim,"kiln_firing"))
        text(f"On the bat    ·    {name}    ·    Finish {piece['quality']}/100",45,499,17,GOLD,bold=True)
        text(f"{risk}% crack risk after cooling. Come back after the firing cycle.",45,541,15,CREAM)
        bench.button("commit",(638,495,245,53),
                     f"Load slot {rack.index(None)+1}   ·   {kilns.LOAD} min" if None in rack else "Kiln full",
                     None in rack,True)
    else:
        prompt = ("Bring a fresh piece from the wheel to fill a free slot." if None in rack else
                  "The kiln is full. Collect cooled pieces to free up slots.")
        notice = getattr(bench,"notice",prompt)
        text(notice,45,500,16,GOLD,bold=True)
        text("Leave the kiln to let time pass. Return after cooling to see which pieces survived.",45,541,16,CREAM)
