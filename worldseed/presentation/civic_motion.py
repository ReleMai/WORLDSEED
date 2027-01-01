"""Actions drawn by PixelLab on the two fitted wanderers."""
from dataclasses import replace

from .player_sprites import COLORS, dyed, plate


# Crown travel in the painted swings, before mirroring for a westward cut.
_CROWN = {
    ('female',0):(0,0,-1,-1,-2,5,5,5),
    ('female',1):(0,0,-1,-1,1,9,8,4),
    ('female',5):(0,1,1,1,6,5,3,0),
    ('female',6):(0,0,-1,-1,0,3,2,0),
    ('female',7):(0,-1,-3,-6,-8,-2,0,0),
    ('male',0):(0,1,2,2,3,1,0,0),
    ('male',1):(0,-1,-2,-2,3,6,6,2),
    ('male',5):(0,-2,-4,-4,-2,5,5,1),
}


def perform(figure):
    pose, pg, look = figure.pose, figure.pg, figure.look
    phase = max(0,pose.phase) % 8
    if pose.action == "training_swing":
        if look.player or look.material() or look.material('offhand'):
            # The baked practice sword cannot represent a custom finish.
            strike = replace(pose,action="duel_swing",phase=(0,1,2,3,4,5,7,10)[phase])
            return type(figure)(pg,replace(look,pose=strike)).draw()
        row = 1 if pose.dx else 2 if pose.dy < 0 else 0
        if figure.art.dune_mail:
            row += 5
    else:
        row = 3 if pose.action == "mayor_write" else 4
    sex = figure.art.sex
    image = plate(pg,sex,phase,row,"civic_actions").copy()
    if look.skin != COLORS['sand']:
        image.blit(dyed(pg,sex,phase,row,'civic_skin',look.skin),(0,0))
    # Retain the resident's pinned face, headwear and facial markings.
    offset = _CROWN.get((sex,row),(0,)*8)[phase]
    image.fill((0,0,0,0),(36+offset,0,24,23))
    if pose.dx < 0:
        image = pg.transform.flip(image,True,False)
        offset = -offset
    image.blit(figure.head(),(16+offset,0))
    return image
