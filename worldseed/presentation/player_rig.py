"""Render the player on the common actor surface, with no inventory writes."""
from math import atan2, degrees

from worldseed.systems.appearance import APPEARANCE_COLORS as COLORS
from .character_head import _beard, _scar
from .character_attire import BRASS, INK, MAIL, ramp
from .character_fittings import details, torso_details
from .character_rig import Figure
from .character_shields import SHIELDS, _width, wear_shield, shield_hand
from .character_tailoring import fingers, starting_clothes
from .character_weapons import wield, wrist, TWO_HAND_GRIPS
from .garment_patterns import CHESTS
from .leg_fittings import walking_guards
from .player_clips import action_frame
from .player_sprites import KIT, TAILORED, Wardrobe, joints, wrist_points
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
        offset = self.art.offset() if self.art.row else (0,0)
        head.blit(self.pg.transform.flip(marks,True,False) if left else marks,offset)

    def head(self):
        if self.art.custom_head:
            return super().head()
        head = self.pg.Surface((64,44),self.pg.SRCALPHA)
        x,y = self.art.crown()
        # The painted forester hood has a rear opening for the tied hair.
        tie = self.female and self.y < 0 and self.gear.get('head') == KIT['head'][1]
        head.blit(self.art.body(),(0,0),(16,0,64,y+(26 if tie else 21)))
        self._face_details(head)
        self.art.hair(head,-16)
        if self.look.pose.action in ('downed','sleep','dead') and self.y>0:
            for eye in (28,35):
                self.d.line(head,INK,(eye-1,15),(eye+1,15))
        if self.gear.get('head'):
            key = 'iron_helmet' if self.gear['head']=='core:iron_helmet' else 'head'
            head.blit(self.art.garment('head',key),(-16,0))
        # The action skeleton blits this layer at chin minus (32,24).
        head.scroll(48-x,2-y)
        return head

    def jacket_layer(self):
        super().jacket_layer()
        # These pieces already follow the articulated spine. A rectangular
        # crop of the idle torso carries pieces of the parked arms with it.
        if not self.art.dune_mail and (self.body in CHESTS or self.gear.get('abdomen')
                                      or self.look.uniform or (self.look.clothes and self.shirt)):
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
        grips = wrist_points(self.pg,self.art.sex,self.art.col,self.art.row)
        for side,arm,grip in zip((-1,1),arms,grips):
            self.grips[side] = wrist(self,side,grip)
            self.elbows[side] = arm.midtop
        return feet

    def _coat_skirt(self, at, width):
        hem = 36 if self.low else 41
        self.poly(self.jacket[2],at(-width,23),at(width,23),at(width+3,hem),
                  at(0,hem-2),at(-width-3,hem),border=INK)
        for x in range(2-width,width,4):
            self.line(self.jacket[3],at(x,26),at(x+x//4,hem-3),w=2)
        self.line(self.jacket[4],at(-width-2,hem-2),at(0,hem-4),at(width+2,hem-2))

    def _trim(self):
        look = self.look
        cut = look.clothes if self.shirt else ''
        if self.art.starter_tunic and cut in ('trail_mantle', 'field_smock', 'city_doublet'):
            # The fitted tunic already carries this origin's collar and hem.
            cut = ''
        if not self.body and not cut and not look.uniform:
            return
        cutout = self.art.layer('top')
        box = cutout.get_bounding_rect()
        width = (10 if self.female else 12)-round(4*abs(self.x))
        front = round(self.x*(width-2))
        def at(x,y):
            return box.centerx+x, box.top+y
        if self.coat and self.body not in CHESTS:
            self._coat_skirt(at, width)
        if self.body in MAIL and self.body not in CHESTS:
            for y in (12,16,20):
                self.line(self.jacket[4],at(-width+2,y),at(width-2,y))
                for x in range(2-width,width,4):
                    self.dot(BRASS,at(x,y))
        if cut and (not self.body or (cut=='work_apron' and self.body==KIT['body'][1])
                    or (cut=='runner_wrap' and self.body=='core:patched_jerkin')):
            starting_clothes(self,at,width,width-2,5,front)
        if look.uniform:
            # Stop facing and chain trim at the painted arm holes, including
            # the forearm that passes over the torso on diagonal strides.
            layer = self.image
            self.image = self.pg.Surface(layer.get_size(), self.pg.SRCALPHA)
            facing(self,look.uniform,width,front,at)
            mask = self.pg.mask.from_surface(cutout)
            self.image.blit(mask.to_surface(setcolor='white', unsetcolor=(0,0,0,0)),
                            (0,0), special_flags=self.pg.BLEND_RGBA_MULT)
            layer.blit(self.image,(0,0))
            self.image = layer

    def _gear(self):
        x,y = self.art.crown()
        self.chin = x,y+22
        self.neck = x,y+23
        box = self.art.layer('top').get_bounding_rect()
        self.hip = box.centerx, box.bottom-6
        torso_details(self)
        self.art.wear(self.image,'hands')
        self.art.gloves(self.image)
        if self.art.custom_head:
            head = self.head()
            self.image.blit(head,(x-32,max(-head.get_bounding_rect().top,y-2)))
        else:
            self._face_details(self.image.subsurface((16,0,64,44)))
            self.art.hair(self.image)
            self.art.wear(self.image,'head')
        self._carry()
        details(self, self.art.palms())

    def _carry(self):
        for side in self.sides:
            item = self.gear.get('offhand' if side > 0 else 'hand')
            if not item:
                continue
            # The distant wrist can pass behind the body during the stride.
            behind = self.x * side > 0 or (not self.x and self.y < 0)
            if behind:
                actor = self.image
                self.image = self.pg.Surface(actor.get_size(), self.pg.SRCALPHA)
            if side > 0:
                self._shield(item, behind)
            else:
                wield(self,self.grips[-1],self.grips[1],item)
                if self.art.palms()[0] is not None:
                    fingers(self,self.grips[-1],-1)
            if behind:
                self.image.fill((192, 199, 214), special_flags=self.pg.BLEND_RGB_MULT)
                self.image.blit(actor,(0,0))

    def _shield(self, shield, behind):
        # The gait already paints both arms. Rest the near rim against
        # the animated left palm instead of drawing another forearm.
        x,y = self.grips[1]
        if shield in SHIELDS:
            outward = 1 if (self.y or self.x) > 0 else -1
            x += outward * (2 if behind else _width(self,shield)//2 - 2)
        wear_shield(self,shield_hand(self,(x,y)),shield)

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
        walking_guards(self)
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
