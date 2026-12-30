"""All shipped tree forms use the same resource identity across art and actions."""
from types import SimpleNamespace
import unittest

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.presentation.gpu_buildings import resource_at_pointer
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource, prepare_gpu_frame
from worldseed.presentation.visuals import VisualRegistry
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.resources import ACTOR_FOOT_RADIUS, FeatureView, ResourceSystem
from worldseed.systems.state import LivingWorldState, pos_key
from worldseed.systems.tree_forms import TRUNK_RADII, tree_form

try:
    import pygame as pg
except ImportError:
    pg = None


def examples():
    for fid, radii in TRUNK_RADII.items():
        cells = {}
        for x in range(-40, 41):
            cells.setdefault(tree_form(fid, x, 0, 0), (x, 0, 0))
        for index, radius in enumerate(radii):
            yield fid, cells[index], index, radius


class TreeForms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)
        cls.visuals = VisualRegistry.load_default()

    def test_contact_axe_yields_and_regrowth(self):
        for fid, cell, index, radius in examples():
            with self.subTest(fid=fid, index=index):
                pos = WorldPos(*cell)
                state = LivingWorldState(clock_minute=720)
                system = ResourceSystem(state, self.registry, b"forms", SimpleNamespace(delta_source=None))
                system._base_feature = lambda p, *a, **kw: fid if p == pos else None
                inv = Inventory()
                self.assertFalse(system.harvest(pos, inv, 720)[0])
                self.assertEqual(system.trunk_radius(pos), radius)
                contact = system.motion_fraction(pos.x, .95, pos.x+1, .95, 0)
                self.assertAlmostEqual(contact, .5-radius-ACTOR_FOOT_RADIUS, places=4)
                inv.add("core:stone_axe", 1)
                state.player_readied_weapon = "core:stone_axe"
                ok, _, minutes, drops = system.harvest(pos, inv, 720)
                self.assertTrue(ok)
                self.assertGreater(minutes, 0)
                definition = self.registry.resources[fid]
                self.assertEqual(set(drops), set(definition.yields))
                for item, quantity in drops.items():
                    self.assertGreater(quantity, 0)
                    self.assertEqual(inv.count(item), quantity)
                carried = dict(inv.items)
                self.assertFalse(system.harvest(pos, inv, 720)[0])
                self.assertEqual(inv.items, carried)
                for days, stage in ((0, "stump"), (50, "sapling"), (definition.regrow_days, "mature")):
                    state.clock_minute = 720 + days*1440
                    self.assertEqual(system.feature_at(pos), FeatureView(fid, stage))
                    self.assertEqual(system.trunk_radius(pos), radius if stage == "mature" else None)

    @unittest.skipUnless(pg, "requires pygame")
    def test_gpu_and_software_share_pixels_root_and_alpha_targets(self):
        from worldseed.ui.pygame_terminal import PygameTerminal
        terminal = PygameTerminal.__new__(PygameTerminal)
        terminal.pg = pg
        terminal._visuals = self.visuals
        terminal.screen = pg.Surface((160, 160), pg.SRCALPHA)
        materials = GpuMaterialSource(pg, visuals=self.visuals)
        seen = set()
        for fid, cell, index, _ in examples():
            with self.subTest(fid=fid, index=index):
                path = terminal._resource_visual(fid, *cell)
                self.assertEqual(path, self.visuals.resolve(self.visuals.ref("resources",fid),index))
                image = pg.image.load(str(path))
                self.assertEqual(image.get_size(), (104,112))
                pixels = pg.image.tobytes(image, "RGBA")
                self.assertNotIn(pixels, seen)
                seen.add(pixels)
                x, y, z = cell
                feature = FeatureView(fid)
                visible = frozenset((x+i,j,0) for i in range(-4,5) for j in range(-4,5))
                camera = WorldCamera(WorldFoot(x+.5,.95),320,320,40)
                frame = prepare_gpu_frame(camera=camera,terrain_by={},resource_by={cell:(feature,None)},
                    resource_defs=self.registry.resources,resource_style=self.visuals.resource_style,
                    visible_cells=visible,discovered_cells=visible,viewer=WorldFoot(x+3,3),
                    materials=materials,show_player=False)
                base = next(c for c in frame.scenery if c.visual_id.endswith(":base"))
                crown = next(c for c in frame.scenery if c.visual_id.endswith(":crown"))
                self.assertEqual(base.bounds, crown.bounds)
                self.assertEqual(bytes(a|b for a,b in zip(base.rgba,crown.rgba)), pixels)
                species = fid.removeprefix("core:").removesuffix("_tree")
                seasons = [materials.tree(f"{species}:{index}", "crown", season)[2]
                           for season in ("spring","summer","autumn","winter")]
                self.assertEqual(len(set(seasons)), 4)
                self.assertTrue(all(data[3::4] == crown.rgba[3::4] for data in seasons))
                snapshot = SimpleNamespace(resources=((cell,feature),),objects=(),actors=(),current_cells=visible)
                ground = (x, -1, z)
                self.assertEqual(resource_at_pointer(snapshot,frame.scenery,(160,156),ground),cell)
                self.assertEqual(resource_at_pointer(snapshot,frame.scenery,(1,1),ground),ground)
                self.assertTrue(any(resource_at_pointer(snapshot, frame.scenery, (u,v), ground) == cell
                                    for v in range(55,115,3) for u in range(120,200,3)))
                terminal._load_sprite = lambda *a, **kw: image
                hit = terminal._draw_resource_feature(feature,path,pg.Rect(28,40,104,112),cell)
                ctx = dict(resource_hits=[hit], z=0, visible={pos_key(*ground)}, player_cell=None,
                           npc_by={},creature_by={},structure_by={},property_container_by={},
                           crop_by={},resource_by={},pile_by={})
                bounds = hit[1]
                opaque = next((u,v) for v in range(50) for u in range(104) if image.get_at((u,v)).a>100)
                pixel = bounds.x+opaque[0], bounds.y+opaque[1]
                self.assertEqual(terminal._resource_target(ctx,pixel,*ground[:2]),cell[:2])
                self.assertEqual(terminal._resource_target(ctx,bounds.topleft,*ground[:2]),ground[:2])
                ctx["pile_by"][ground] = object()
                self.assertEqual(terminal._resource_target(ctx,pixel,*ground[:2]),ground[:2])
        self.assertEqual(len(seen), 12)
