"""MISL steady/flashing split regression through the real profile and protobuf decoder.

These synthetic enum fixtures verify routing, not the live meaning of MISL states.
"""
import unittest
from google.protobuf.json_format import ParseDict
from betty.config import load_settings, app_path
from betty.connection import frame_to_dict
from betty.engine import Engine
from betty.profiles import prepare
from betty.sound import FakePlayer, check_sounds
from betty.state import GameState


class TestMissileProfiles(unittest.TestCase):
    def setup_profile(self, version, mode='severity_split'):
        base = load_settings()
        base['states']['missile_mode'] = mode
        self.settings, fields, self.schema = prepare(base, version)
        self.state = GameState(fields, schema=self.schema)
        self.state.full_frame = version == '5.0'
        self.player = FakePlayer(seconds=1.0)
        self.engine = Engine(self.settings, self.player)
        self.now = 0

    def hold(self, state, seconds=2, *, radr=None):
        ann = {} if state is None else {'misl': 'ANNUNCIATOR_STATE_'+state}
        if radr:
            ann['radr'] = 'ANNUNCIATOR_STATE_'+radr
        payload = {'vehicle': {'state': {'annunciators': ann}}}
        decoded = frame_to_dict(ParseDict(payload, self.schema.Response()))
        for _ in range(round(20*seconds)):
            self.now += .05
            self.state.update(decoded, self.now)
            self.engine.tick(self.state, self.now)

    def voices(self):
        return [n for _, action, n in self.player.calls if action == 'play']

    def loops(self):
        return [n for _, action, n in self.player.calls if action == 'loop']

    def test_observed_major_lock_uses_only_lock_tone_then_escalates_and_downgrades(self):
        for version in ('5.0', '4.10'):
            with self.subTest(version=version):
                self.setup_profile(version)
                self.assertEqual(check_sounds(app_path('sounds'), self.settings), [])
                self.hold('NOMINAL')
                self.assertIsNone(self.player.loop_name)
                self.hold('MAJOR_ON')
                self.assertEqual(self.player.loop_name, 'lock')
                self.assertEqual(self.loops(), ['lock'])
                self.assertNotIn('chaff', self.voices())
                self.assertTrue(self.engine.tracks['lock'].approximate)
                self.hold('MINOR_ON')
                self.assertEqual(self.loops(), ['lock'])
                self.assertNotIn('chaff', self.voices())
                self.hold('MAJOR_FLASHING')
                self.assertEqual(self.player.loop_name, 'missile')
                self.assertEqual(self.loops(), ['lock', 'missile'])
                self.assertNotIn('lock', self.engine.active_alerts())
                self.assertIn('chaff', self.voices())
                self.hold('MINOR_FLASHING')
                self.assertEqual(self.loops(), ['lock', 'missile'])
                self.hold('MAJOR_ON')
                self.assertEqual(self.player.loop_name, 'lock')
                self.assertNotIn('missile', self.engine.active_alerts())
                self.assertNotIn('chaff', self.engine.active_alerts())
                voice_count = len(self.voices())
                self.hold('MAJOR_ON', seconds=5)
                self.assertEqual(len(self.voices()), voice_count)
                self.assertEqual(self.loops(), ['lock', 'missile', 'lock'])
                self.hold('NOMINAL')
                self.assertIsNone(self.player.loop_name)

    def test_flashing_without_prior_lock_is_inbound(self):
        self.setup_profile('5.0')
        self.hold('MAJOR_FLASHING')
        self.assertEqual(self.loops(), ['missile'])
        self.assertIn('chaff', self.voices())

    def test_provisional_minor_steady_and_flashing_mapping(self):
        self.setup_profile('5.0')
        self.hold('MINOR_ON')
        self.assertEqual(self.loops(), ['lock'])
        self.assertNotIn('chaff', self.voices())
        self.hold('MINOR_FLASHING')
        self.assertEqual(self.loops(), ['lock', 'missile'])
        self.assertIn('chaff', self.voices())

    def test_unknown_missing_off_and_radar_subsystem_fault_do_not_warn(self):
        self.setup_profile('5.0')
        for state in (None, 'UNSPECIFIED', 'NOMINAL', 'OFF'):
            self.hold(state, radr='MAJOR_ON')
            self.assertIsNone(self.player.loop_name)
        self.assertEqual(self.loops(), [])
        self.assertNotIn('chaff', self.voices())

    def test_combined_mode_restores_previous_behavior(self):
        for version in ('5.0', '4.10'):
            with self.subTest(version=version):
                self.setup_profile(version, 'combined')
                self.assertFalse(self.settings['alerts']['lock']['enabled'])
                self.hold('MINOR_ON')
                self.assertEqual(self.loops(), ['missile'])
                self.assertIn('chaff', self.voices())
                self.assertNotIn('lock', self.engine.active_alerts())

    def test_legacy_default_settings_migrate_on_startup(self):
        for version in ('5.0', '4.10'):
            with self.subTest(version=version):
                base = load_settings()
                base['states']['missile_lock'] = ['MINOR_ON', 'MINOR_FLASHING']
                base['states']['missile_inbound'] = ['MAJOR_ON', 'MAJOR_FLASHING']
                prepared, _, _ = prepare(base, version)
                self.assertEqual(set(prepared['states']['missile_lock']), {'MINOR_ON', 'MAJOR_ON'})
                self.assertEqual(set(prepared['states']['missile_inbound']), {'MINOR_FLASHING', 'MAJOR_FLASHING'})
                self.assertEqual(base['states']['missile_lock'], ['MINOR_ON', 'MINOR_FLASHING'])

    def test_custom_valid_mapping_remains_unchanged(self):
        base = load_settings()
        base['states']['missile_lock'] = ['MAJOR_ON']
        base['states']['missile_inbound'] = ['MINOR_ON', 'MINOR_FLASHING', 'MAJOR_FLASHING']
        prepared, _, _ = prepare(base, '5.0')
        self.assertEqual(prepared['states']['missile_lock'], ['MAJOR_ON'])
        self.assertEqual(prepared['states']['missile_inbound'], base['states']['missile_inbound'])

    def test_overlapping_or_incomplete_state_mapping_is_rejected(self):
        for inbound in (['MAJOR_ON'], ['MAJOR_ON', 'MAJOR_FLASHING', 'MINOR_ON']):
            with self.subTest(inbound=inbound):
                base = load_settings()
                base['states']['missile_inbound'] = inbound
                with self.assertRaisesRegex(ValueError, 'exactly one warning'):
                    prepare(base, '5.0')


if __name__ == '__main__':
    unittest.main()
