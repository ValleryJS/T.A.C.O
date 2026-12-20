"""Pilot-seat tone is an entry confirmation, not a repeating danger warning."""
import array
import sys
import unittest
import wave
from pathlib import Path

from google.protobuf.json_format import ParseDict
from betty.config import load_settings, app_path
from betty.connection import frame_to_dict
from betty.engine import Engine
from betty.profiles import prepare
from betty.sound import FakePlayer
from betty.state import GameState


class TestPilotOnline(unittest.TestCase):
    def setup_profile(self, version):
        settings, fields, self.schema = prepare(load_settings(), version)
        self.state = GameState(fields, schema=self.schema)
        self.state.full_frame = version == '5.0'
        self.player = FakePlayer(seconds=1.0)
        self.engine = Engine(settings, self.player)
        self.now = 0.0

    def hold(self, role='PILOT', loc='SEATED', duration=2, vehicle='SPACESHIP', misl='NOMINAL'):
        data = {'actor': {'state': {'locomotion': 'ACTOR_LOCOMOTION_STATE_'+loc}}}
        if role is not None:
            data['actor']['state']['crew_role'] = 'ACTOR_CREW_ROLE_'+role
        if vehicle is not None:
            data['vehicle'] = {'state': {'type': 'VEHICLE_TYPE_'+vehicle, 'class_name': 'TestShip',
                                         'annunciators': {'misl': 'ANNUNCIATOR_STATE_'+misl}}}
        f = frame_to_dict(ParseDict(data, self.schema.Response()))
        for _ in range(round(20*duration)):
            self.now += .05
            self.state.update(f, self.now)
            self.engine.tick(self.state, self.now)

    def plays(self):
        return [t for t, action, name in self.player.calls if action == 'play' and name == 'pilot_online']

    def test_once_on_entry_and_reentry_in_both_protocols(self):
        for version in ('5.0', '4.10'):
            with self.subTest(version=version):
                self.setup_profile(version)
                self.hold(role=None, loc='ON_FOOT', vehicle=None)
                self.assertEqual(self.plays(), [])
                entered = self.now
                self.hold(duration=10)
                self.assertEqual(len(self.plays()), 1)
                self.assertLess(self.plays()[0]-entered, 1.0)
                self.assertNotIn('pilot_online', self.engine.active_alerts())
                self.hold(role='CREW')
                self.hold(duration=10)
                self.assertEqual(len(self.plays()), 2)
                self.hold(role=None, loc='ON_FOOT', vehicle=None)
                self.hold()
                self.assertEqual(len(self.plays()), 3)
                self.assertEqual(self.player.files.count('sentinel/pilot_online.wav'), 3)

    def test_only_confirmed_pilot_seat_in_spacecraft(self):
        self.setup_profile('5.0')
        for role, loc, vehicle in (('CREW','SEATED','SPACESHIP'), ('GUNNER','SEATED','SPACESHIP'),
                                  ('UNSPECIFIED','SEATED','SPACESHIP'), (None,'SEATED','SPACESHIP'),
                                  ('PILOT','ON_FOOT','SPACESHIP'), ('PILOT','SEATED','GROUND'),
                                  ('PILOT','SEATED',None)):
            self.hold(role=role, loc=loc, vehicle=vehicle)
        self.assertEqual(self.plays(), [])
        self.hold(duration=.1)
        self.hold(role='CREW')
        self.assertEqual(self.plays(), [])  # an isolated pilot frame isn't an entry
        self.hold()
        self.assertEqual(len(self.plays()), 1)
        self.hold(role=None, duration=.1)
        self.hold()
        self.assertEqual(len(self.plays()), 1)  # brief role dropout doesn't re-arm

    def test_missile_reminders_take_priority(self):
        self.setup_profile('5.0')
        self.hold(misl='MAJOR_FLASHING', duration=5)
        self.assertEqual(self.player.loop_name, 'missile')
        self.assertEqual(self.plays(), [])
        self.assertIn('chaff', [n for _, a, n in self.player.calls if a == 'play'])
        self.hold(duration=5)
        self.assertEqual(self.plays(), [])  # old startup tone must not arrive after the emergency

    def test_muted_confirmation_is_not_delayed_until_unmute(self):
        self.setup_profile('5.0')
        self.player.set_mute('pilot_online', True)
        self.hold(duration=5)
        self.player.set_mute('pilot_online', False)
        self.hold()
        self.assertEqual(self.plays(), [])
        self.hold(role='CREW')
        self.hold()
        self.assertEqual(len(self.plays()), 1)

    def test_original_tone_contains_three_rising_pulses(self):
        path = Path(app_path('sounds', 'sentinel', 'pilot_online.wav'))
        self.assertTrue(path.is_file(), 'startup tone must ship with the application')
        with wave.open(str(path), 'rb') as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 24000))
            samples = array.array('h', w.readframes(w.getnframes()))
        if sys.byteorder != 'little': samples.byteswap()
        self.assertLess(len(samples), 24000)
        self.assertLess(max(map(abs, samples)), 32767)
        # Detect pulses using 10ms RMS energy, then estimate pitch from positive crossings.
        blocks = [samples[i:i+240] for i in range(0, len(samples), 240)]
        runs = []
        for i, block in enumerate(blocks):
            if sum(v*v for v in block)/len(block) > 500**2:
                if not runs or i > runs[-1][-1]+1: runs.append([])
                runs[-1].append(i)
        self.assertEqual(len(runs), 3)
        pitches = []
        for run in runs:
            part = samples[run[0]*240:(run[-1]+1)*240]
            pitches.append(sum(a <= 0 < b for a,b in zip(part, part[1:])) * 24000/len(part))
        self.assertLess(pitches[0], pitches[1])
        self.assertLess(pitches[1], pitches[2])
