"""'Size 2, Tarantula, INOP': lost-gun detection and the three-part sentence."""
import logging
import os
import struct
import tempfile
import unittest
import wave

from helpers import frame, hold

from betty.weapons import GunWatch, WeaponVoice, class_of, size_of

NAMES = {"GATS_BallisticCannon_S2": "tarantula", "KLWE_LaserRepeater_S2": "badger",
         "KLWE_LaserRepeater_S3": "panther", "KLWE_LaserRepeater": "klwe_generic"}


def gun(name, powered=True, ready=True):
    return {"name": name, "is_powered": powered, "ready_to_fire": ready}


def ship_guns(broken=(), off=(), all_notready=False):
    names = ["GATS_BallisticCannon_S2_2000001", "GATS_BallisticCannon_S2_2000002",
             "KLWE_LaserRepeater_S3_2000003", "KLWE_LaserRepeater_S2_2000004"]
    return [gun(n, powered=n not in off, ready=not all_notready and n not in broken) for n in names]


def watch(seq, settle_until=0.0):
    w = GunWatch()
    for t, guns in seq:
        w.update(guns, t, settled=t >= settle_until)
    return w


class TestNames(unittest.TestCase):
    def test_size_and_class(self):
        self.assertEqual(size_of("GATS_BallisticCannon_S2_2000000101"), 2)
        self.assertEqual(size_of("BEHR_LaserCannon_S3_CleanAir_2000000102"), 3)
        self.assertEqual(class_of("GATS_BallisticCannon_S2_2000000101"), "GATS_BallisticCannon_S2")

    def test_the_sentence(self):
        v = WeaponVoice(NAMES)
        self.assertEqual(v.clips("GATS_BallisticCannon_S2_2000000101"),
                         ["weapons/size_2.wav", "weapons/tarantula.wav", "weapons/inop.wav"])

    def test_longest_match_wins(self):
        v = WeaponVoice(NAMES)
        self.assertEqual(v.name_clip("KLWE_LaserRepeater_S3_1234567"), "panther")
        self.assertEqual(v.name_clip("KLWE_LaserRepeater_S4_1234567"), "klwe_generic")

    def test_unknown_gun_says_weapon_and_logs_once(self):
        v = WeaponVoice(NAMES)
        with self.assertLogs("betty", level=logging.WARNING) as logs:
            for _ in range(3):
                self.assertEqual(v.clips("XYZ_MassDriver_S4_9999999")[1], "weapons/weapon.wav")
        self.assertEqual(len(logs.output), 1)
        self.assertIn("XYZ_MassDriver_S4", logs.output[0])


class TestDetection(unittest.TestCase):
    def test_one_gun_dead_for_5_s(self):
        w = watch(hold(ship_guns(), 0, 1) + hold(ship_guns(broken={"KLWE_LaserRepeater_S3_2000003"}), 1, 6))
        self.assertEqual(w.queue, ["KLWE_LaserRepeater_S3_2000003"])

    def test_short_dropout_is_not_inop(self):
        # real Corsair fight: the two small repeaters dropped out for 2 s and came back
        seq = hold(ship_guns(), 0, 1) + hold(ship_guns(broken={"KLWE_LaserRepeater_S2_2000004"}), 1, 2)
        seq += hold(ship_guns(), 3, 5)
        self.assertEqual(watch(seq).queue, [])

    def test_all_guns_not_ready_together_is_not_inop(self):
        # seen 7+ times in fights (4-5 s, cause unknown) - must not call every gun lost
        seq = hold(ship_guns(), 0, 1) + hold(ship_guns(all_notready=True), 1, 8)
        self.assertEqual(watch(seq).queue, [])

    def test_switched_off_is_not_inop(self):
        seq = hold(ship_guns(), 0, 1) + hold(ship_guns(off={"GATS_BallisticCannon_S2_2000001"}), 1, 8)
        self.assertEqual(watch(seq).queue, [])

    def test_announced_once(self):
        w = watch(hold(ship_guns(), 0, 1) + hold(ship_guns(broken={"GATS_BallisticCannon_S2_2000002"}), 1, 20))
        self.assertEqual(len(w.queue), 1)

    def test_not_during_settle(self):
        # spawning with a gun not ready yet must not be announced
        w = watch(hold(ship_guns(broken={"GATS_BallisticCannon_S2_2000002"}), 0, 2.5) + hold(ship_guns(), 2.5, 3),
                  settle_until=3.0)
        self.assertEqual(w.queue, [])


class TestThroughTheEngine(unittest.TestCase):
    def test_two_lost_guns_two_sentences_in_order(self):
        from helpers import field_map, make_engine, settings
        from betty.sound import FakePlayer
        from betty.state import GameState
        st = settings()
        state = GameState(field_map(), weapon_names=NAMES)
        player = FakePlayer(seconds=2.5)
        engine = make_engine(st, player)

        def f(broken=()):
            fr = frame(model="ANVL_Lightning_F8C")
            fr["weapons"] = {"weapons": ship_guns(broken=broken), "countermeasures": []}
            return fr
        seq = hold(f(), 0, 4) + hold(f(broken={"GATS_BallisticCannon_S2_2000001", "KLWE_LaserRepeater_S2_2000004"}), 4, 12)
        for t, fr in seq:
            state.update(fr, t)
            engine.tick(state, t)
        sentences = [fl for c, fl in zip([c for c in player.calls if c[1] == "play"], player.files) if c[2] == "weapon_inop"]
        self.assertEqual(sentences, [["weapons/size_2.wav", "weapons/tarantula.wav", "weapons/inop.wav"],
                                     ["weapons/size_2.wav", "weapons/badger.wav", "weapons/inop.wav"]])


class TestMixerSentence(unittest.TestCase):
    def test_clips_joined_with_a_short_gap(self):
        from betty.sound import MixerPlayer
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "weapons"))
        for n in ("size_2", "tarantula", "inop"):
            with wave.open(os.path.join(d, "weapons", n + ".wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
                w.writeframes(struct.pack("<800h", *[8192] * 800))          # 0.1 s each
        m = MixerPlayer(d, os.path.join(d, "cache"), start_stream=False, rate=8000)
        m.play_once("weapon_inop", ["weapons/size_2.wav", "weapons/tarantula.wav", "weapons/inop.wav"], 0)
        self.assertEqual(len(m.voice_clip), 3 * 800 + 2 * int(0.08 * 8000))   # 3 clips + 2 gaps
        self.assertAlmostEqual(m.voice_until, (3 * 800 + 2 * 640) / 8000, places=3)


if __name__ == "__main__":
    unittest.main()
