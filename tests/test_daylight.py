from array import array
from types import SimpleNamespace
from unittest import TestCase

from worldseed.core import daylight
from worldseed.presentation.gpu_sun_shadows import _facade, _sun
from worldseed.systems import beast_alarm


class DaylightTests(TestCase):
    def test_batch_ray_endpoints_reverse_and_shorten_with_the_sun(self):
        blockers = array('i', [0,1024,450, 1024,3072,420, 0,8192,350])
        for minute in range(0, 1440, 13):
            for clouds in (0., .37, 1.):
                sun = _sun(minute, clouds)
                self.assertEqual(daylight.rays(sun, blockers),daylight.reference(sun, blockers))
        def ray(minute,cloud=0.):
            return daylight.rays(_sun(minute,cloud),blockers)
        east, noon, west = ray(480), ray(720), ray(960)
        self.assertGreater(east[2],0)
        self.assertLess(west[2],0)
        self.assertLess(noon[3],east[3])
        self.assertLess(ray(480,1.)[4],east[4])
        self.assertEqual(ray(0)[4],0)
        self.assertEqual(east[2:4],east[6:8])
        self.assertEqual(daylight.rays(_sun(720,0.),array('i')),array('i'))

    def test_only_currently_seen_facade_texels_can_block_rays(self):
        shell=SimpleNamespace(bounds=(3,4,4,4),footprint=((3,4),(4,4)))
        row=SimpleNamespace(shell=shell,visible_cells=frozenset({(4,4,0)}))
        source=('roof',1,bytes([255])*16,4,1)
        visible=_facade(None,row,source)
        self.assertEqual(visible[2],bytes(8)+bytes([255])*8)
        self.assertEqual(source[2],bytes([255])*16)

    def test_defender_decisions_match_reference(self):
        rows=[(gap,hp,nerve,70) for gap in (1,4) for hp in (10,25,60,100) for nerve in (30,100)]
        self.assertEqual(list(daylight.responses(rows,beast_alarm.decisions)),beast_alarm.decisions(rows))
