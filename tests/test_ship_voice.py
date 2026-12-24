"""Quantum and ship-systems callouts (replacing the game's ship voice)."""
import unittest

from helpers import field_map, frame, hold, make_engine, settings

from betty.sound import FakePlayer
from betty.state import GameState

ALL_ON = {"powerplants": True, "engines": True, "weapons": True, "coolers": True, "life_support": True,
          "sensors": True, "shield_generators": True, "shield_emitters": True}


def ship(power=None, qdrv="OFF", thr="NOMINAL", jump=False, gsafe_on=True, esp_on=True):
    """jump=True: the game forces G-safe and ESP off (what it does for the whole quantum jump)."""
    f = frame(model="ANVL_Valkyrie")
    st = f["vehicle"]["state"]
    st["power"] = dict(ALL_ON if power is None else power)
    st["annunciators"]["qdrv"] = "ANNUNCIATOR_STATE_" + qdrv
    st["annunciators"]["thr"] = "ANNUNCIATOR_STATE_" + thr
    settings_ = st.setdefault("flight", {}).setdefault("settings", {})
    settings_["ifcs_g_safe"] = {"enabled": gsafe_on, "active": gsafe_on and not jump}
    settings_["ifcs_esp"] = {"enabled": esp_on, "active": esp_on and not jump}
    return f


def run(seq):
    state = GameState(field_map())
    player = FakePlayer(seconds=1.0)
    engine = make_engine(settings(), player)
    for t, f in seq:
        state.update(f, t)
        engine.tick(state, t)
    plays = [c for c in player.calls if c[1] == "play"]
    out = []
    for c, f in zip(plays, player.files):
        out.append(c[2] if isinstance(f, str) else " + ".join(x.split("/")[-1][:-4] for x in f))
    return out


def off(*names):
    p = dict(ALL_ON)
    for n in names:
        p[n] = False
    return p


class TestSystems(unittest.TestCase):
    def test_power_up_is_one_line(self):
        cold = off("engines", "weapons", "sensors", "shield_generators", "shield_emitters")
        said = run(hold(ship(cold), 0, 2) + hold(ship(off("engines")), 2, 3) + hold(ship(), 5, 3))
        self.assertEqual([x for x in said if "online" in x or "offline" in x], ["systems_online", "engines_online"])

    def test_one_at_a_time(self):
        seq = hold(ship(), 0, 2) + hold(ship(off("engines")), 2, 3) + hold(ship(off("engines", "weapons")), 5, 3)
        said = run(seq)
        self.assertEqual([x for x in said if "offline" in x], ["engines_offline", "weapons_offline"])

    def test_power_off_is_one_line(self):
        dead = {k: False for k in ALL_ON}
        said = run(hold(ship(), 0, 2) + hold(ship(dead), 2, 4))
        self.assertEqual([x for x in said if "offline" in x], ["systems_offline"])

    def test_nothing_on_boarding(self):
        self.assertEqual(run(hold(ship(off("engines")), 0, 5)), [])


class TestQuantum(unittest.TestCase):
    def test_full_jump_and_no_shield_calls(self):
        no_shields = off("shield_generators", "shield_emitters")
        seq = hold(ship(), 0, 4)
        seq += hold(ship(no_shields, qdrv="NOMINAL"), 4, 5)                 # quantum mode on, shields dropped
        seq += hold(ship(no_shields, qdrv="NOMINAL", thr="MAJOR_ON", jump=True), 9, 20)  # jumping
        seq += hold(ship(no_shields, qdrv="NOMINAL"), 29, 5)                # arrived
        seq += hold(ship(qdrv="OFF"), 34, 5)                                 # quantum mode off, shields back
        said = run(seq)
        self.assertEqual([x for x in said if x.startswith("quantum")],
                         ["quantum_on", "quantum_jump", "quantum_complete", "quantum_off"])
        self.assertFalse([x for x in said if "shields" in x])

    def test_corsair_short_thr_light_is_not_the_end(self):
        # real 2026-12-08 Corsair: jump 17:31:13, THR MAJOR only until 17:31:19, dropped out 17:35:09
        # (G-safe + ESP forced off the whole time). Old logic said "complete" 6 s in and nothing on arrival.
        seq = hold(ship(qdrv="NOMINAL"), 0, 5)
        seq += hold(ship(qdrv="NOMINAL", thr="MAJOR_ON", jump=True), 5, 6)
        seq += hold(ship(qdrv="NOMINAL", jump=True), 11, 230)
        seq += hold(ship(qdrv="NOMINAL"), 241, 5)
        said = run(seq)
        q = [x for x in said if x.startswith("quantum")]
        self.assertEqual(q, ["quantum_jump", "quantum_complete"])

    def test_complete_comes_at_drop_out(self):
        seq = hold(ship(qdrv="NOMINAL"), 0, 5)
        seq += hold(ship(qdrv="NOMINAL", thr="MAJOR_ON", jump=True), 5, 6)
        seq += hold(ship(qdrv="NOMINAL", jump=True), 11, 30)
        said_mid = run(seq)
        self.assertNotIn("quantum_complete", said_mid)

    def test_g_safe_dropping_alone_is_not_a_jump(self):
        # real 2026-11-28 F8C: G-safe active false for 1-7 s in normal flight, ESP stayed on
        f = ship(qdrv="NOMINAL")
        f["vehicle"]["state"]["flight"]["settings"]["ifcs_g_safe"]["active"] = False
        said = run(hold(ship(qdrv="NOMINAL"), 0, 5) + hold(f, 5, 7) + hold(ship(qdrv="NOMINAL"), 12, 4))
        self.assertNotIn("quantum_jump", said)

    def test_your_own_esp_off_still_finds_the_jump(self):
        seq = hold(ship(qdrv="NOMINAL", esp_on=False), 0, 5)
        seq += hold(ship(qdrv="NOMINAL", esp_on=False, jump=True), 5, 20)
        seq += hold(ship(qdrv="NOMINAL", esp_on=False), 25, 5)
        said = run(seq)
        self.assertEqual([x for x in said if x.startswith("quantum")], ["quantum_jump", "quantum_complete"])

    def test_both_off_by_you_falls_back_to_thr(self):
        seq = hold(ship(qdrv="NOMINAL", gsafe_on=False, esp_on=False), 0, 5)
        seq += hold(ship(qdrv="NOMINAL", thr="MAJOR_ON", gsafe_on=False, esp_on=False), 5, 20)
        seq += hold(ship(qdrv="NOMINAL", gsafe_on=False, esp_on=False), 25, 5)
        said = run(seq)
        self.assertEqual([x for x in said if x.startswith("quantum")], ["quantum_jump", "quantum_complete"])

    def test_engine_start_thr_blip_is_not_a_jump(self):
        said = run(hold(ship(), 0, 4) + hold(ship(thr="MAJOR_ON"), 4, 0.3) + hold(ship(), 4.3, 3))
        self.assertNotIn("quantum_jump", said)


if __name__ == "__main__":
    unittest.main()
