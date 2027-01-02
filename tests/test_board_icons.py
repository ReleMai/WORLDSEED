"""An atlas reads the notices the player saw, including in unloaded towns."""
from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import patch

from tests.test_dev22_atlas import fixture
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.exterior_memory import ExteriorMemory, RememberedCell, RememberedObject, observe_exterior
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import PropertyState
from worldseed.world.atlas import read_atlas


class BoardIcons(TestCase):
    def test_board_observations_are_cell_exact_read_only_and_survive_unloading(self):
        td,db,world,sim = fixture()
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        db.store_generated_chunk(ChunkKey(0,0,0),world.generator.version,['core:grass']*(CHUNK_SIZE**2))
        sim.clock = Row(minute=1)
        sim.registry = world.registry
        sim.resources = Row(prepared_feature_at=lambda *_:None)
        sim.state.properties['forge'] = PropertyState('forge','town','smithy','smith',150,5,2)
        shell = BuildingShell('forge','town','smithy','core:smithy',((2,0),(3,0)),
                              (3,0),'entry',0,'rectangular',(2,0,3,0))
        site = Row(uid='forge',function='smithy',content_id='core:smithy',entrance=(3,0),
                   destroyed=False,condition=100)
        sim.settlement_physicalization = Row(
            shell_at=lambda p:shell if p.x in (2,3) else None,
            cell_at=lambda p:PhysicalizedSettlementCell(p.x,p.y,'town',fixture_piece_id='core:bounty_board')
                              if p.x==1 else None,
            structure_by_id=lambda _:site, board_at=lambda p:'town' if p.x==0 else None,
            board_points={'town':WorldPos(0,0),'hidden':WorldPos(9,0)},
            bounty_points={'town':WorldPos(1,0),'hidden':WorldPos(10,0)})
        with patch.object(world,'prepared_tile_at',return_value=Row(terrain_id='core:grass')):
            observe_exterior(sim,{(x,0,0) for x in range(4)})
        memory = sim.state.exterior_memory
        memory.remember((4,0,0),RememberedCell('core:grass',objects=(
            RememberedObject('other','settlement_piece','mod:harbor_bulletin',tags=('board',)),)))
        sim.discovered_tiles_set = {'0,0,0','2,0,0'}
        first = read_atlas(sim,span=32)
        self.assertEqual([(m.x,m.name) for m in first.markers if m.kind=='board'],[(0,'Mission board')])
        self.assertEqual([(m.x,m.name) for m in first.markers if m.kind=='landmark'],[(2,'Smithy')])
        sim.discovered_tiles_set.update(('1,0,0','3,0,0','4,0,0'))
        sim.state.exterior_memory = ExteriorMemory.from_dict(memory.to_dict())
        for active in (True,False):
            if not active:
                sim.settlement_physicalization = None
            before = sim.state.to_dict()
            with patch.object(world.generator,'generate_chunk',side_effect=AssertionError('generated')):
                view = read_atlas(sim,span=32)
            self.assertEqual(before,sim.state.to_dict())
            self.assertEqual({m.x:m.name for m in view.markers if m.kind=='board'},
                             {0:'Mission board',1:'Bounty board',3:'Job board · Smithy',4:'Harbor Bulletin'})
            self.assertEqual([(m.x,m.name) for m in view.markers if m.kind=='landmark'],[(3,'Smithy')])

    def test_every_building_gets_a_distinct_sign(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest("pygame required")
        from worldseed.systems.interior_templates import interior_profiles
        from worldseed.ui.atlas_trades import sign
        from worldseed.ui.atlas_symbols import glyph, INK
        roles = {r for p in interior_profiles() for r in p["functions"]} - {"*"}
        for size in (22,29):
            stamps = set()
            for role in roles:
                key = sign(role.replace("_"," ").title())
                self.assertNotEqual("building",key,role)
                icon = glyph(pg,key,INK,size)
                self.assertEqual((size,size),icon.get_size())
                stamps.add(pg.image.tobytes(icon,"RGBA"))
            self.assertEqual(len(roles),len(stamps))
        self.assertEqual(sign("Modded Guild"),"building")

    def test_chart_symbols_have_distinct_ink_in_both_sizes(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest('pygame required')
        from worldseed.ui.atlas_symbols import glyph,INK
        for size in (22,25):
            stamps = []
            for kind in ('board','building'):
                icon = glyph(pg,kind,INK,size)
                self.assertEqual(icon.get_size(),(size,size))
                self.assertGreater(pg.mask.from_surface(icon).count(),size*size//4)
                stamps.append(pg.image.tobytes(icon,'RGBA'))
            self.assertNotEqual(*stamps)
