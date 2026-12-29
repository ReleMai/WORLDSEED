"""Known-only map inks, stable page references and explicit user record writes."""
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import tempfile

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.engine import Simulation
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.exterior_memory import RememberedCell, RememberedObject, RememberedShell
from worldseed.systems.field_journal import FieldJournal, MAX_SIGHTINGS, MAX_BOOKMARKS, MAX_NOTES
from worldseed.systems.state import (CreatureState, HistoricEvent, LivingWorldState,
                                    NPCState, SettlementState, RoofState, StructureInstance)
from worldseed.ui.atlas_map import atlas_input, begin_atlas
from worldseed.ui.lore_entries import reading_list
from worldseed.ui.lore_journal import open_journal
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.world.atlas import read_atlas


class JournalTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.fixture = build_fixture('forest',self.registry,Path(directory),width=640,height=480,zoom=28)
        self.addCleanup(self.fixture.close)
        self.sim = self.fixture.sim
        self.state = self.sim.state
        self.journal = self.state.field_journal
        self.animal = CreatureState('wolf','core:wolf',257,256,0,5)

    def terminal(self):
        if not PygameTerminal.available():
            self.skipTest('pygame optional')
        self.enterContext(patch.dict(os.environ, {'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}))
        term = PygameTerminal(640,480)
        term.enter()
        self.addCleanup(term.restore)
        return term

    def test_real_discovery_copies_sightings_never_tracking_hidden_motion(self):
        self.state.creatures['wolf'] = animal = self.animal
        self.state.creatures['covered'] = CreatureState('covered','core:wolf',256,257,0,5)
        self.state.roofs['256,257,0'] = RoofState('core:roof',256,257,0)
        Simulation._discover(self.sim,self.sim.player_pos)
        self.assertEqual(set(self.journal.sightings),{'wolf'})
        minute = self.sim.clock.minute
        self.assertEqual(self.journal.sightings['wolf'],[animal.species_id,257,256,minute])
        animal.x = 260
        self.sim._visible_tile_set.clear()
        before = self.state.to_dict()
        with patch.object(self.state.creatures,'near_rect',side_effect=AssertionError('live lookup')):
            view = read_atlas(self.sim,span=32)
            pages = reading_list(self.sim)
        self.assertFalse(view.features_at(257,256))
        self.assertIn('last seen',view.features_at(257,256,True)[-1].label)
        self.assertFalse(any(f.kind=='animal' for f in view.features_at(260,256,True)))
        self.assertEqual(next(e for e in pages['Wildlife'] if e.key=='animal:core:wolf').point,(257,256))
        self.assertEqual(before,self.state.to_dict())

    def test_known_cell_cannot_reveal_a_new_or_changed_foreign_camp(self):
        self.state.structures['256,256,0'] = StructureInstance('core:campfire',256,256,0,owner='other')
        self.assertNotIn('camp',{m.kind for m in read_atlas(self.sim,span=32).markers})
        Simulation._discover(self.sim,self.sim.player_pos)
        self.state.structures['256,256,0'].condition = 0
        self.sim._visible_tile_set.clear()
        self.assertIn('camp',{m.kind for m in read_atlas(self.sim,span=32).markers})
        Simulation._discover(self.sim,self.sim.player_pos)
        self.assertNotIn('camp',{m.kind for m in read_atlas(self.sim,span=32).markers})

    def test_detached_detailed_toggle_no_hidden_resources_or_roof_expansion(self):
        term = self.terminal()
        mem = self.state.exterior_memory
        house = BuildingShell('home','town','residence','core:home',((257,256),(258,256)),
                              (257,256),'door',0,'rectangular',(257,256,258,256))
        mem.remember((257,256,0),RememberedCell(shell_key='h',door=('door',False)),RememberedShell(house))
        mem.remember((255,256,0),RememberedCell(objects=(
            RememberedObject('r','settlement_piece','core:road',category='road'),)))
        mem.remember((256,256,0),RememberedCell('core:grass',('core:oak_tree','mature')))
        mem.remember((256,257,0),RememberedCell('core:grass',('core:berries','mature')))
        before = self.state.to_dict()
        with (patch.object(self.sim.resources,'prepared_feature_at',side_effect=AssertionError),
              patch.object(self.sim.settlement_physicalization,'cell_at',side_effect=AssertionError)):
            begin_atlas(term,self.sim)
            term.present_region_map(self.sim)
            state = term._atlas_controls
            view = state.snapshot
            self.assertEqual(view.features_at(255,256)[0].kind,'road')
            self.assertEqual(view.features_at(257,256)[0].kind,'door')
            self.assertFalse(view.features_at(258,256,True))
            self.assertFalse(view.features_at(256,256))
            first = term.pg.image.tobytes(state.raster,'RGB')
            self.assertIn('ATLAS:detailed',dict((token,r) for r,token in term._pointer_targets))
            atlas_input(term,self.sim,'ATLAS:detailed')
            term.present_region_map(self.sim)
            self.assertIs(view,state.snapshot)
            self.assertNotEqual(first,term.pg.image.tobytes(state.raster,'RGB'))
            self.assertEqual(view.features_at(256,256,True)[0].kind,'tree')
            self.assertEqual(view.features_at(256,257,True)[0].kind,'resource')
        self.assertEqual(before,self.state.to_dict())

    def test_notes_marks_and_last_seen_survive_verified_checkpoint_and_old_defaults(self):
        self.journal.sight(self.animal,500)
        self.journal.toggle('overview')
        note = self.journal.write('A valley','Wolves near the trail',500,(256,256))
        raw = self.state.to_dict()
        db = self.fixture.db
        db.save_state(turn=self.sim.turn,tile_deltas={},player_id=self.sim.player_id,
                      position=self.sim.player_pos,inventory={},sim_state=raw)
        self.assertEqual(db.verify(),[])
        restored = LivingWorldState.from_dict(db.load_sim_state()).field_journal
        self.assertEqual(restored.to_dict(),self.journal.to_dict())
        note['point'][0] = -800
        self.assertEqual(restored.notes[0]['point'],[256,256])
        self.assertEqual(raw['field_journal']['notes'][0]['point'],[256,256])
        raw.pop('field_journal')
        self.assertEqual(LivingWorldState.from_dict(raw).field_journal,FieldJournal())

    def test_limits_deterministic_pruning_and_verifier_rejection(self):
        for i in range(MAX_SIGHTINGS+7):
            self.animal.uid = str(i)
            self.journal.sight(self.animal,i)
        self.assertEqual(len(self.journal.sightings),MAX_SIGHTINGS)
        self.assertNotIn('6',self.journal.sightings)
        self.assertIn('7',self.journal.sightings)
        for data in (None, {'bookmarks':['a']*(MAX_BOOKMARKS+1)},
                     {'notes':[{}]*(MAX_NOTES+1)}, {'sightings':{'a':['wolf',False,1,0]}},
                     {'notes':[dict(uid='note:1',title='bad',text='x',minute=0,point=[1])],'serial':1}):
            with self.subTest(data=repr(data)[:40]):
                self.assertTrue(any('field journal' in s for s in validate_sim_state({'field_journal':data})))

    def test_journal_ignores_unknown_stories_names_and_rumored_coordinates(self):
        self.state.history.append(HistoricEvent('secret',0,'lost','Untold history'))
        self.state.npcs['secret'] = NPCState('secret','Hidden resident',41,'baker',[],10,5,0,'town','')
        town = SettlementState('town','Bywater',0,0,12233,15213,99,'','','')
        self.state.settlements['town'] = town
        self.state.discovered_settlements.append('town')
        self.state.player_rumors.append('Travel west.')
        self.state.discovered_species.append('core:wolf')
        before = self.state.to_dict()
        pages = reading_list(self.sim)
        self.assertIsNone(pages['Places'][0].point)
        self.assertIn('Travel west.',str(pages))
        for hidden in ('Untold history','Hidden resident','12233','15213'):
            self.assertNotIn(hidden,str(pages))
        self.assertIsNone(pages['Wildlife'][0].point)
        self.assertEqual(before,self.state.to_dict())

    def test_people_and_conversations_use_ids_not_duplicate_names(self):
        from worldseed.systems.place_knowledge import remember
        s = self.state
        for uid in ("one","two","heard"):
            s.npcs[uid] = NPCState(uid,"Vera Rill",32,"merchant",[],4521,7801,0,"town","")
            s.discovered_npcs.append(uid)
        s.introduced_npcs.extend(("one","two"))
        s.npcs["one"].relationships["player"] = dict(trust=-4,respect=10)
        remember(s,s.npcs["one"],"work","What do you do?","I make bread.",15)
        remember(s,s.npcs["two"],"work","What do you do?","I sell fish.",17)
        remember(s,s.npcs["one"],"greet","How are you?","I'm well.",29)
        before = s.to_dict()
        pages = reading_list(self.sim)
        notes = pages["Conversations"]
        self.assertEqual([row.speaker for row in notes],["one","two"])
        self.assertEqual([row.text for row in notes[0].children],["I'm well.","I make bread."])
        self.assertNotIn("fish",notes[0].text)
        people = {e.key:e for e in pages["People"]}
        self.assertEqual(people["person:one"].children,notes[0].children)
        text = people["person:one"].text
        for term in ("Wary","Trust -4","Respect +10","Last spoke","00:29"):
            self.assertIn(term,text)
        self.assertNotIn("4521",text)
        self.assertFalse(people["person:heard"].speaker)
        self.assertNotIn("Trust",people["person:heard"].text)
        self.assertEqual(before,s.to_dict())

    def test_watch_page_hides_unknown_names_and_reads_current_jurisdiction(self):
        s = self.state
        for uid,name in (("a","Oakstead"),("b","Unseen Hamlet")):
            s.settlements[uid] = SettlementState(uid,name,0,0,1111,1000,99,"","","")
        s.discovered_settlements.append("a")
        s.player_bounties.update(a=37,b=21)
        s.player_crime_heat["a"] = 31
        s.watch["a"] = dict(chase=s.clock_minute+9,regional=1,reason="theft")
        before = s.to_dict()
        pages = reading_list(self.sim)["Notoriety"]
        text = str(pages)
        for term in ("Oakstead","37 copper","21 copper","31 / 100","Regional warrant for theft","9 min"):
            self.assertIn(term,text)
        for term in ("Unseen Hamlet","1111"):
            self.assertNotIn(term,text)
        self.assertEqual(before,s.to_dict())

    def test_author_note_pin_view_and_delete_explicitly(self):
        term = self.terminal()
        nav = NavigationStack(RouteState('world','World',3,1))
        before = nav.snapshot()
        def commands():
            self.assertNotIn('BOOK:new',{token for _,token in term._pointer_targets})
            yield 'BOOK:tab:Notes'
            self.assertIn('BOOK:new',{token for _,token in term._pointer_targets})
            yield 'BOOK:new'
            self.assertEqual(term._input_mode,'text')
            yield from 'WASD at a trail'
            yield '\r'
            yield 'BOOK:mark'
            yield 'BOOK:tab:Bookmarks'
            yield 'BOOK:go'
            self.assertEqual(nav.current.payload['tab'],'Notes')
            yield 'BOOK:attach'
            self.assertEqual(nav.current.route_id,'atlas')
            yield 'ATLAS:attach'
            self.assertEqual(nav.current.route_id,'journal')
            yield 'BOOK:view'
            self.assertEqual(term._atlas_controls.selected_marker().detail,'WASD at a trail')
            yield 'ESC'
            yield 'BOOK:remove'
            yield 'ESC'
            self.assertEqual(len(self.journal.notes),1)
            yield 'BOOK:remove'
            yield 'BOOK:confirm'
            yield 'ESC'
        with patch.object(term,'read_key',side_effect=commands()):
            open_journal(term,self.sim,nav)
        self.assertEqual(nav.snapshot(),before)
        self.assertFalse(self.journal.notes or self.journal.bookmarks)

    def test_map_copy_can_only_be_confirmed_on_known_ground(self):
        term = self.terminal()
        nav = NavigationStack(RouteState('world','World'))
        self.state.player_rumors = ['First story']
        def commands():
            yield 'DOWN'
            yield 'BOOK:attach'
            yield 'RIGHT'
            yield 'RIGHT'
            yield 'RIGHT'
            term._last_mouse = term._atlas_rect.center
            yield 'ATLAS_INSPECT'
            yield 'ATLAS:attach'
            self.assertEqual(nav.current.route_id,'atlas')
            self.assertFalse(self.journal.notes)
            yield 'HOME'
            yield 'ATLAS:attach'
            yield 'ESC'
        with patch.object(term,'read_key',side_effect=commands()):
            open_journal(term,self.sim,nav)
        self.assertEqual(self.journal.notes[0]['text'],'First story')
        self.assertEqual(self.journal.notes[0]['point'],[256,256])
