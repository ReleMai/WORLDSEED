"""Production assets and a deterministic clock for mixer scheduling."""
import os
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch

from worldseed.presentation.local_sound import ROOT, LocalSound
from worldseed.presentation.weather_sound import levels, BEDS
from worldseed.ui.page_sound import turn


class WeatherSoundTests(unittest.TestCase):
    def test_weather_gains_and_filtered_takes(self):
        mist = levels(dict(rain=1))
        storm = levels(dict(rain=9,kind="storm",storm_intensity=90))
        self.assertGreater(mist["rain"],0)
        self.assertEqual(mist["deluge"],0)
        self.assertGreater(storm["deluge"],storm["rain"])
        self.assertFalse(any(levels(dict(rain=8,snow=8)).values()))
        for name in BEDS:
            with wave.open(str(ROOT/(name+".wav"))) as wav:
                self.assertEqual((wav.getnchannels(),wav.getsampwidth()),(1,2))
                self.assertGreater(wav.getnframes(),30*wav.getframerate())

    def test_real_channel_uses_new_segment_and_page_gate(self):
        import pygame as pg
        self.enterContext(patch.dict(os.environ,SDL_AUDIODRIVER="dummy",WORLDSEED_VOLUME="1"))
        if not pg.mixer.get_init():
            pg.mixer.init()
            self.addCleanup(pg.mixer.quit)
        audio = LocalSound(pg)
        term = SimpleNamespace(_local_sound=audio)
        with patch("worldseed.presentation.local_sound.time.monotonic",return_value=80.) as now:
            turn(term)
            now.return_value += .15
            turn(term)
            self.assertEqual(audio.last["paper"],80.)
            now.return_value += .65
            turn(term)
            self.assertAlmostEqual(audio.last["paper"],80.8)
            audio.play("rain",.3)
            layer = audio.weather.active["rain"]
            first, deadline = layer.channel, layer.deadline
            duration = first.get_sound().get_length()
            self.assertGreater(duration,18)
            now.return_value = deadline-.1
            audio.play("rain",.5)
            self.assertIs(first,audio.weather.active["rain"].channel)
            self.assertEqual(layer.gain,.3)
            audio.weather.tick(81.3)
            self.assertTrue(.3 < layer.gain < .5)
            now.return_value = deadline+.1
            audio.play("rain",.5)
            second = audio.weather.active["rain"].channel
            self.assertNotEqual(duration,second.get_sound().get_length())
            self.assertTrue(first.get_busy() and second.get_busy())
            self.assertGreater(audio.weather.active["rain"].deadline,now.return_value+14.)
            audio.quiet()
            self.assertFalse(audio.weather.active)
