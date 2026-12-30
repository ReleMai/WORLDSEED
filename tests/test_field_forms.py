"""Harvestable world art, physical contact and one-time receipts."""
from types import SimpleNamespace
from unittest import TestCase, skipUnless

from PIL import Image

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.presentation.gpu_objects import PreparedObject, object_source
from worldseed.presentation.gpu_buildings import resource_at_pointer
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource, prepare_gpu_frame
from worldseed.presentation.visuals import VisualRegistry
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.field_forms import BOULDER_BOUNDS, field_variant
from worldseed.systems.foot_collision import sweep
from worldseed.systems.resources import ACTOR_FOOT_RADIUS, FeatureView, ResourceSystem
from worldseed.systems.state import LivingWorldState

try:
    import pygame as pg
except ImportError:
    pg = None


def cells(fid):
    examples = {}
    for x in range(-40, 40):
        examples.setdefault(field_variant(fid,x,0,0), (x,0,0))
    return [examples[n] for n in range(3)]


class FieldForms(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)
        cls.vis = VisualRegistry.load_default()
        cls.wild = [fid for fid, d in cls.reg.resources.items()
                    if ('living' in d.tags and 'tree' not in d.tags) or 'stone' in d.tags]

    def test_each_form_is_unique_transparent_and_stable(self):
        self.assertEqual(len(self.wild),71)
        pixels = set()
        for fid in self.wild + list(self.reg.crops):
            crop = fid in self.reg.crops
            ref = self.vis.ref('crops' if crop else 'resources',fid)
            self.assertEqual(len(ref.paths),5 if crop else 3, fid)
            if crop:
                for stage in (0,1):
                    self.assertEqual(self.vis.field_path(fid,(0,0,0),crop_stage=stage),
                                     self.vis.resolve(ref,stage))
            for n, cell in reversed(list(enumerate(cells(fid)))):
                path = self.vis.field_path(fid,cell,crop_stage=2 if crop else None)
                self.assertEqual(path,self.vis.resolve(ref,n+2 if crop else n))
                self.assertNotIn('items',path.parts)
                with Image.open(path) as im:
                    self.assertEqual(im.mode,'RGBA')
                    self.assertEqual(im.getchannel('A').getextrema(), (0,255))
                    self.assertTrue(im.tobytes() not in pixels, path.name)
                    pixels.add(im.tobytes())

    def test_all_wild_forms_keep_their_yield_and_deplete_once(self):
        for fid in self.wild:
            definition = self.reg.resources[fid]
            for cell in cells(fid):
                with self.subTest(feature=fid,cell=cell):
                    pos = WorldPos(*cell)
                    state = LivingWorldState(clock_minute=720)
                    system = ResourceSystem(state,self.reg,b"field",SimpleNamespace(delta_source=None))
                    system._base_feature = lambda p,*a,**kw: fid if p==pos else None
                    inv = Inventory()
                    if fid == 'core:surface_boulder':
                        self.assertFalse(system.harvest(pos,inv,720)[0])
                        inv.add("core:stone_pick",1)
                        state.player_readied_weapon = "core:stone_pick"
                        bounds = BOULDER_BOUNDS[field_variant(fid,*cell)]
                        self.assertEqual(system.obstacle_bounds(pos),bounds)
                        sim = SimpleNamespace(world=system.world,state=state,resources=system,
                                              building=SimpleNamespace(passable=lambda *args:True))
                        fraction = sweep(sim,pos.x-.5,.5,1,0,0,player=False)
                        self.assertAlmostEqual(fraction,.5+bounds[0]-ACTOR_FOOT_RADIUS,places=4)
                    else:
                        self.assertIsNone(system.obstacle_bounds(pos))
                    preview = system.harvest_preview(pos,inv,FeatureView(fid))
                    result = system.harvest(pos,inv,720)
                    self.assertEqual(result,preview)
                    ok,_,minutes,loot = result
                    self.assertTrue(ok)
                    self.assertEqual(minutes == 0,'instant_pickup' in definition.tags)
                    self.assertEqual(set(loot),set(definition.yields))
                    self.assertTrue(all(inv.count(k)==n and n>0 for k,n in loot.items()))
                    before = dict(inv.items)
                    self.assertFalse(system.harvest(pos,inv,720)[0])
                    self.assertEqual(inv.items,before)
                    self.assertIsNone(system.obstacle_bounds(pos))
                    self.assertFalse(system.blocks_movement(pos))
                    if definition.regrow_days:
                        day = 720+1440*definition.regrow_days
                        self.assertEqual(system.feature_at(pos,day).stage,'mature')

    @skipUnless(pg,'pygame optional')
    def test_renderers_select_same_art_and_software_hits_alpha(self):
        from worldseed.ui.pygame_terminal import PygameTerminal
        term = PygameTerminal.__new__(PygameTerminal)
        term.pg, term._visuals = pg,self.vis
        term.screen = pg.Surface((200,200),pg.SRCALPHA)
        materials = GpuMaterialSource(pg,visuals=self.vis)
        for fid in self.wild + list(self.reg.crops):
            for n,cell in enumerate(cells(fid)):
                with self.subTest(fid=fid,n=n):
                    foot = WorldFoot(cell[0]+.5,.95)
                    if fid in self.reg.crops:
                        path = self.vis.field_path(fid,cell,crop_stage=2)
                        source = object_source(materials,PreparedObject('test','crop',fid,foot,variant=2))
                        self.assertEqual(source[2],pg.image.tobytes(pg.image.load(str(path)),'RGBA'))
                    else:
                        path = term._resource_visual(fid,*cell)
                        feature = FeatureView(fid)
                        visible = frozenset((cell[0]+i,j,0) for i in range(-2,3) for j in range(-2,3))
                        frame = prepare_gpu_frame(camera=WorldCamera(foot,160,160,56),terrain_by={},
                            resource_by={cell:(feature,None)},resource_defs=self.reg.resources,
                            resource_style=self.vis.resource_style,visible_cells=visible,
                            discovered_cells=visible,viewer=WorldFoot(cell[0]+2,2),
                            materials=materials,show_player=False)
                        base = next(c for c in frame.scenery if c.visual_id.endswith(':base'))
                        snapshot = SimpleNamespace(resources=((cell,feature),),objects=(),
                                                   actors=(),current_cells=visible)
                        ground = (cell[0],-1,0)
                        self.assertEqual(resource_at_pointer(snapshot,frame.scenery,(0,0),ground),ground)
                        self.assertTrue(any(resource_at_pointer(snapshot,frame.scenery,(u,v),ground)==cell
                                            for v in range(75,15,-3) for u in range(55,106,3)))
                        self.assertEqual(base.rgba,pg.image.tobytes(pg.image.load(str(path)),'RGBA'))
                        hit = term._draw_resource_feature(FeatureView(fid),path,pg.Rect(40,40,56,56),cell)
                        _,box,sprite = hit
                        pixel = pg.mask.from_surface(sprite,47).get_bounding_rects()
                        self.assertTrue(pixel)
                        ctx = dict(resource_hits=[hit],z=0,visible={'0,-1,0'},player_cell=None,
                                   pile_by={},npc_by={},creature_by={},structure_by={},
                                   property_container_by={},crop_by={},resource_by={})
                        x,y = next((u,v) for u in range(box.width) for v in range(box.height)
                                   if sprite.get_at((u,v)).a>=48)
                        self.assertEqual(term._resource_target(ctx,(box.x+x,box.y+y),0,-1),cell[:2])
                        self.assertEqual(term._resource_target(ctx,box.topleft,0,-1),(0,-1))
