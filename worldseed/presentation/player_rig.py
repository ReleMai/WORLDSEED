"""Render the player on the common actor surface, with no inventory writes."""
from math import atan2, degrees

from worldseed.systems.appearance import APPEARANCE_COLORS as COLORS
from .character_head import _beard, _scar
from .character_attire import BRASS, INK, MAIL, ramp
from .character_fittings import details
from .character_rig import Figure
from .character_shields import wear_shield, shield_hand
from .character_tailoring import fingers, forearm, starting_clothes
from .character_weapons import wield, wrist, TWO_HAND_GRIPS
from .garment_patterns import CHESTS
from .player_clips import action_frame
from .player_sprites import KIT, TAILORED, Wardrobe, joints
from .uniforms import facing


class PlayerFigure(Figure):
    """Authored gait frames and the same face and clothes on the action skeleton."""

    def __init__(self, pg, look):
        super().__init__(pg, look)
        self.art = Wardrobe(pg, look)
        if look.skin == COLORS['sand']:
            self.skin = ramp((247,194,144) if self.female else (224,166,125))

    def _face_details(self, head):
        look = self.look
        if self.y < 0 or (look.eyes == COLORS['hazel'] and look.scar=='none'
                          and look.facial_hair=='none'):
            return
        # Existing facial marks are authored on the right-facing head.
        left = self.x < 0
        marks = self.pg.Surface((64,44),self.pg.SRCALPHA)
        if look.eyes != COLORS['hazel']:
            cx = 38 if not self.y else 34 if self.x else 31
            for x in (cx-3,cx+3) if self.y else (cx,):
                marks.set_at((x,16 if not self.female else 17),look.eyes)
        if look.scar != 'none':
            _scar(self.pg,marks,look)
        if look.facial_hair != 'none':
            _beard(self.pg,marks,look)
        head.blit(self.pg.transform.flip(marks,True,False) if left else marks,(0,0))

    def head(self):
        if self.art.custom_head:
            return super().head()
        head = self.pg.Surface((64,44),self.pg.SRCALPHA)
        head.blit(self.art.body(),(0,0),(16,0,64,24))
        if self.gear.get('head'):
            key = 'iron_helmet' if self.gear['head']=='core:iron_helmet' else 'head'
            head.blit(self.art.garment('head',key),(-16,0))
        self._face_details(head)
        self.art.hair(head,-16)
        if self.look.pose.action in ('downed','sleep','dead') and self.y>0:
            for x in (28,35):
                self.d.line(head,INK,(x-1,15),(x+1,15))
        return head

    def jacket_layer(self):
        # Work, combat and low gaits need moving shoulders and independent
        # elbows. Seat the painted chest panel on the articulated spine.
        super().jacket_layer()
        if not self.art.dune_mail and (self.look.uniform or (self.look.clothes and self.shirt)):
            return
        chest = self.art.body()
        self.art.wear(chest,'body')
        w = 8 if self.female else 10
        if self.x:
            w -= 2
        panel = chest.subsurface((48-w,24,2*w,26))
        nx,ny = self.neck
        hx,hy = self.hip
        panel = self.pg.transform.rotate(panel,degrees(atan2(hx-nx,hy-ny)))
        self.image.blit(panel,panel.get_rect(center=((hx+nx)//2,(hy+ny)//2)))

    def _fittings(self):
        arms,feet = joints(self.pg,self.art.sex,self.art.col,self.art.row)
        for side,arm,foot in zip((-1,1),arms,feet):
            # Project the hand from the lower edge of the moving bracer.
            grip = arm.centerx,arm.bottom+3
            self.grips[side] = wrist(self,side,grip)
            self.elbows[side] = arm.midtop
            self.shins[side] = (foot.centerx,foot.top-10),foot.center,foot.midbottom
        return feet

    def _trim(self):
        look = self.look
        cut = look.clothes if self.shirt else ''
        if self.art.starter_tunic and cut in ('trail_mantle', 'field_smock', 'city_doublet'):
            # The fitted tunic already carries this origin's collar and hem.
            cut = ''
        if not self.body and not cut and not look.uniform:
            return
        width = (10 if self.female else 12)-round(4*abs(self.x))
        front = round(self.x*(width-2))
        def at(x,y):
            return 48+x,24+y
        if self.coat:
            # Longer garments keep their own cut below the vest-length plate.
            hem = 36 if self.low else 41
            self.poly(self.jacket[2],at(-width,23),at(width,23),at(width+3,hem),
                      at(0,hem-2),at(-width-3,hem),border=INK)
            for x in range(2-width,width,4):
                self.line(self.jacket[3],at(x,26),at(x+x//4,hem-3),w=2)
            self.line(self.jacket[4],at(-width-2,hem-2),at(0,hem-4),at(width+2,hem-2))
        if self.body in MAIL and self.body not in CHESTS:
            for y in (12,16,20):
                self.line(self.jacket[4],at(-width+2,y),at(width-2,y))
                for x in range(2-width,width,4):
                    self.dot(BRASS,at(x,y))
        if cut and (not self.body or (cut=='work_apron' and self.body==KIT['body'][1])
                    or (cut=='runner_wrap' and self.body=='core:patched_jerkin')):
            starting_clothes(self,at,width,width-2,5,front)
        if look.uniform:
            facing(self,look.uniform,width,front,at)

    def _gear(self):
        self.art.wear(self.image,'hands')
        if (('left_hand' in self.gear or 'right_hand' in self.gear)
                and not any(self.gear.get(slot) for slot in ('hands', 'hand', 'offhand'))):
            # The normal walking layers carry their own moving cuffs. A weapon
            # or shield instead redirects the wrist to its articulated grip.
            self.art.gloves(self.image)
            for slot in ('left_hand', 'right_hand'):
                if self.gear.get(slot) == 'core:leather_glove':
                    self.gear.pop(slot)
        if self.art.custom_head:
            self.image.fill((0,0,0,0),(0,0,96,23))
            if self.female and self.x:
                # The default ponytail extends below the jaw in profile.
                self.image.fill((0,0,0,0),(24 if self.x>0 else 55,23,17,7))
            self.image.blit(self.head(),(16,0))
        else:
            self.art.wear(self.image,'head')
            self._face_details(self.image.subsurface((16,0,64,44)))
            self.art.hair(self.image)
        if (self.shirt and self.body and not self.art.dune_mail
                and (not self.art.starter_tunic or self.body in MAIL)):
            # A mail skirt and shield can conceal every painted shirt pixel.
            x,y = self.hip
            width = 9-round(3*abs(self.x))
            self.line(self.cloth[3],(x-width,y+6),(x,y+7),(x+width,y+6),w=2)
            self.line(self.cloth[4],(x-width,y+5),(x,y+6),(x+width,y+5))
        if shield := self.gear.get('offhand'):
            if self.x:
                # The shield arm reaches forward instead of hiding the torso
                # and weapon arm behind a tower shield in profile.
                a = self.elbows[1]
                self.grips[1] = shield_hand(self, (48+round(24*self.x),self.grips[1][1]-4))
                self.bone(a,self.grips[1],3,3,self.skin)
                forearm(self,a,self.grips[1])
            wear_shield(self,self.grips[1],shield)
        if held := self.gear.get('hand'):
            wield(self,self.grips[-1],self.grips[1],held)
            fingers(self,self.grips[-1],-1)
        if self.gear.get('abdomen') and self.gear.get('offhand') and self.x:
            # When the shield covers the buckle, the rear belt loop remains exposed.
            belt = self.art.layer('waist').get_bounding_rect()
            x = belt.left+1 if self.x>0 else belt.right-2
            y = belt.centery
            self.d.rect(self.image,INK,(x-2,y-2,5,6))
            self.d.rect(self.image,BRASS,(x-1,y-1,3,4),1)
        # The plate already contains the belt and pouch.
        self.gear.pop('abdomen',None)
        details(self)

    def draw(self):
        if self.pose.action not in ('idle', 'walk'):
            frame = action_frame(self.art)
            if frame is not None:
                return frame
        if self.pose.action == 'sprint':
            run = self.art.trail_run()
            return run if run is not None else super().draw()
        if self.pose.action in ('training_swing','mayor_write','mayor_count'):
            from .civic_motion import perform
            return perform(self)
        weapon = self.gear.get('hand', '').removeprefix("core:")
        if self.pose.action not in ('idle','walk') or self.look.cargo or weapon in TWO_HAND_GRIPS:
            return super().draw()
        self.image = self.art.body()
        feet = self._fittings()
        self.art.wear(self.image,'legs')
        self.art.shoes(self.image,feet)
        self.art.wear(self.image,'body')
        if not self.art.dune_mail and (self.body not in TAILORED or self.look.uniform):
            self._trim()
            if self.look.resident and self.body in ('core:counting_vest', 'core:alder_robe'):
                # Merchant brocade belongs above the fitted coat but beneath the belt.
                from .field_gear import chest
                chest(self, walk=True)
        self.art.wear(self.image,'abdomen')
        self._gear()
        return self.image
