"""Visible tailoring shared by the articulated figure and its painted bust."""
from dataclasses import dataclass

from .character_attire import FABRIC, BRASS, INK, MAIL, mix, ramp

# Cut and default trim are attached to garments. The dyed facing can change
# owner, unlike facial parts, which always follow the saved portrait identity.
GARMENTS = {
    'core:alder_robe': ('chain',(104,51,68)),
    'core:counting_vest': ('doublet',(42,92,86)),
    'core:stores_apron': ('apron',(112,70,41)),
    'core:trail_mantle': ('mantle',(76,93,54)),
    'core:marshal_plate': ('chain',(122,46,43)),
    'core:watch_mail': ('guard',(42,68,96)),
    'core:gaoler_coat': ('keys',(67,58,65)),
    'core:rook_mail': ('mantle',(126,46,37)),
    'core:patched_jerkin': ('scarf',(136,60,43)),
}
CUTS = {'gaoler':'keys','lookout':'mantle','outrider':'sash','fence':'doublet',
        'poacher':'apron','courier':'sash'}


@dataclass(frozen=True,slots=True)
class Uniform:
    cut: str
    body: tuple
    facing: tuple
    armored: bool


def tailoring(body, role='', dye=None):
    if body not in GARMENTS and not (body and dye):
        return None
    cut,trim = GARMENTS.get(body,('sash',(122,57,46)))
    return Uniform(CUTS.get(role,cut), FABRIC.get(body,(124,96,71)), dye or trim, body in MAIL)


def outfit(state,npc=None,*,service_attire=True):
    from worldseed.systems.livery import worn_color
    gear = (getattr(state,'player_equipment',{}) if npc is None else getattr(npc,'equipment',{}))
    role = getattr(npc,"occupation","")
    if service_attire and role=="innkeeper":
        return Uniform("tapster",(107,41,36),(164,57,40),False)
    if service_attire and role=="healer":
        from worldseed.systems.clinic import clinical_role
        if clinical_role(npc)=="nurse":
            return Uniform("nurse",(51,106,99),(64,132,127),False)
        return Uniform("doctor",(38,58,91),(43,71,110),False)
    issued = hasattr(npc,'backstory') if npc is not None else hasattr(state,'frontier')
    color = worn_color(state,npc) if state is not None and gear and issued else None
    return tailoring(gear.get('body'),getattr(npc,'occupation',''),color)


def facing(figure,uniform,w,front,at):
    """Local seams bend with the neck and hips, even on the far side."""
    colors = ramp(uniform.facing)
    cut = uniform.cut
    if cut in ("tapster","doctor","nurse"):
        linen = {"tapster":(238,218,171), "doctor":(226,233,239), "nurse":(164,218,198)}[cut]
        if figure.y < 0:
            for side in (-1,1):
                figure.line(linen,at(side*(w-2),3),at(-side*(w-3),18),w=2)
        else:
            a = max(3,w-3)
            figure.poly(linen,at(-a+2,7),at(a-2,7),at(a+1,25),at(-a-1,25),border=INK)
            for side in (-1,1):
                figure.line(linen,at(side*(w-2),3),at(side*(a-2),9),w=2)
            if cut=="tapster":
                figure.line(BRASS,at(-3,4),at(0,7),at(3,4),w=2)
                figure.line((127,48,29),at(-a,21),at(a,21),w=2)
                figure.dot(INK,at(a,16),2)
                figure.dot(BRASS,at(a,16))
            else:
                figure.line(colors[0],at(0,9),at(0,17),w=2)
                figure.line(colors[0],at(-3,13),at(3,13),w=2)
        figure.line((81,45,26),at(-w,18),at(w,18),w=2)
        return
    if figure.body == 'core:marshal_plate' and cut == 'chain':
        # A short gorget follows the collar. Its clasp turns away with the
        # breastplate, leaving the metal visible below the throat.
        span = min(7, w-1)
        drop = 7 if figure.y > 0 else 5
        middle = max(1-span, min(span-1, front))
        for y, tone in ((2, INK), (3, colors[3]), (4, colors[2]), (5, INK)):
            figure.line(tone, at(-span, y), at(middle, drop+y-4), at(span, y))
        if figure.y > 0:
            figure.dot(INK, at(middle, drop), 2)
            figure.dot(BRASS, at(middle, drop))
        return
    if cut in ('mantle','scarf','guard','chain'):
        points = ((-w,5),(-5,1),(5,1),(w,5),(w-1,9),(0,12),(-w+1,9))
        figure.poly(colors[3],*(at(*point) for point in points),border=INK)
        figure.line(colors[4],at(-w+2,5),at(front,8),at(w-1,5))
        figure.line(colors[2],at(-w+1,7),at(front,10),at(w-1,7))
        if cut=='mantle':
            figure.poly(colors[2],at(0,9),at(w-1,8),at(w-3,21),border=INK)
    else:
        start,end = (-w+3,4),(w-4,20)
        figure.line(INK,at(*start),at(*end),w=6)
        figure.line(colors[3],at(*start),at(*end),w=4)
        figure.line(colors[4],at(-w+4,3),at(w-3,19))
    if figure.y < 0:
        return
    if cut=='chain':
        for dx in range(-w+3,w-2,3):
            figure.dot(BRASS,at(dx,14-abs(dx)//2))
    if cut=='keys':
        for i in (-1,1):
            figure.dot(INK,at(3*i,13),3)
            figure.dot(BRASS,at(3*i,13),2)
            figure.line(BRASS,at(3*i,14),at(4*i,18),at(5*i,18))
    if cut=='scarf':
        return
    figure.dot(INK,at(0,11),3)
    figure.dot(BRASS,at(0,11),2)
    figure.dot(colors[1],at(0,11))


def collar(pg,surface,uniform,width):
    """Work under the face and hair layers on the 64-pixel portrait grid."""
    draw = pg.draw
    p,trim = ramp(uniform.body),ramp(uniform.facing)
    cut = uniform.cut
    for side in (-1,1):
        def at(offset,y):
            return 32+side*offset,y
        points = [at(0,55),at(11,48),at(width-2,55),at(width,64),at(0,64)]
        draw.polygon(surface,p[3 if side<0 else 2],points)
        draw.lines(surface,INK,False,points)
        if uniform.armored:
            for y in range(54,65,4):
                start = 9+(y//4)%2*2
                for dx in range(start,min(width-1,16+(y-54)),5):
                    draw.line(surface,p[1],at(dx,y),at(dx+1,y+3))
                    draw.line(surface,p[5],at(dx+1,y),at(dx+3,y))
        else:
            for dx in (13,17):
                draw.line(surface,p[1],at(dx,55),at(dx+2,63))
                draw.line(surface,p[4],at(dx-1,55),at(dx+1,63))
        span = width-3 if cut in ('mantle','scarf') else 13
        rise = 46 if cut in ('keys','doublet') else 48
        hem = [at(0,55),at(9,rise),at(span,53),at(9,57),at(0,60)]
        draw.polygon(surface,trim[3 if side<0 else 2],hem)
        draw.lines(surface,INK,False,hem)
        draw.lines(surface,trim[4],False,[at(1,56),at(10,rise+2),at(span-2,53)])
        if cut in ('chain','doublet'):
            for dx in range(3,17,3):
                draw.circle(surface,BRASS,at(dx,62-dx//3),1)
    if cut in ('keys','apron','sash','scarf'):
        draw.line(surface,INK,(17,54),(37,64),6)
        draw.line(surface,trim[3],(17,54),(37,64),4)
        draw.line(surface,trim[4],(18,53),(38,63))
    if cut!='scarf':
        draw.circle(surface,INK,(44,54),4)
        draw.circle(surface,BRASS,(44,54),3)
        draw.circle(surface,trim[1],(44,54),2)
        draw.circle(surface,mix(BRASS,(255,255,255),.5),(43,53),1)
    if cut=='keys':
        draw.line(surface,BRASS,(44,56),(44,62),2)
        draw.line(surface,BRASS,(44,61),(48,61),2)
