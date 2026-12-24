"""Status callouts: decoupled, bingo fuel / quantum, boost low / ready, chaff & flares low / out."""
import unittest

from helpers import frame, hold, run


def ship(coupled=True, h2=0.9, qt=0.0, reserves=1.0, critical=False, decoys=48, noise=5, model="ANVL_Lightning_F8C"):
    """A seated-in-a-ship frame with the status fields these callouts read."""
    f = frame(model=model)
    st = f["vehicle"]["state"]
    st["flight"]["settings"] = {"ifcs_coupled": {"enabled": coupled, "active": coupled}}
    ins = st["flight"]["instruments"]
    ins.update(hydrogen_fuel=h2, quantum_fuel=qt,
               boost={"reserves": reserves, "critical": critical, "engaged": False, "output": 0.0})
    f["weapons"] = {"countermeasures": [{"type": "COUNTERMEASURE_TYPE_DECOY", "amount": decoys},
                                        {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": noise}]}
    return f


def said(player, name):
    return [round(c[0], 2) for c in player.calls if c[1:] == ("play", name)]


class TestDecoupled(unittest.TestCase):
    def test_once_when_switching(self):
        e, p, _ = run(hold(ship(), 0, 9) + hold(ship(coupled=False), 9, 10))
        self.assertEqual(len(said(p, "decoupled")), 1)

    def test_again_after_coupling_back(self):
        seq = hold(ship(), 0, 9) + hold(ship(coupled=False), 9, 3)
        seq += hold(ship(), 12, 9) + hold(ship(coupled=False), 21, 3)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "decoupled")), 2)

    def test_quantum_jump_blips_do_not_repeat_it(self):
        # PU 2026-11-25: flying decoupled, the flight computer ("active") blinks coupled for
        # 1-5 s after each jump - your setting ("enabled") stays decoupled
        def blip():
            f = ship(coupled=False)
            f["vehicle"]["state"]["flight"]["settings"]["ifcs_coupled"] = {"enabled": False, "active": True}
            return f
        seq = hold(ship(), 0, 10) + hold(ship(coupled=False), 10, 10)      # real switch -> 1 call
        for start in (20, 40, 60):
            seq += hold(blip(), start, 3) + hold(ship(coupled=False), start + 3, 17)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "decoupled")), 1)

    def test_not_when_landed_or_engines_off(self):
        f = ship(coupled=False)
        f["vehicle"]["state"]["flight"]["state"]["is_landed"] = True
        e, p, _ = run(hold(ship(), 0, 10) + hold(f, 10, 5))
        self.assertEqual(said(p, "decoupled"), [])

    def test_coupled_after_a_real_decoupled_switch(self):
        seq = hold(ship(), 0, 9) + hold(ship(coupled=False), 9, 4) + hold(ship(), 13, 4)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "decoupled")), 1)
        self.assertEqual(len(said(p, "coupled")), 1)
        self.assertGreater(said(p, "coupled")[0], said(p, "decoupled")[0])

    def test_no_coupled_on_boarding(self):
        # spawning / boarding coupled must not say "Coupled"
        e, p, _ = run(hold(ship(), 0, 10))
        self.assertEqual(said(p, "coupled"), [])

    def test_no_coupled_for_flight_computer_blips(self):
        # PU 2026-11-25 pattern: decoupled from boarding, the flight computer blinks coupled
        def blip():
            f = ship(coupled=False)
            f["vehicle"]["state"]["flight"]["settings"]["ifcs_coupled"] = {"enabled": False, "active": True}
            return f
        seq = hold(ship(coupled=False), 0, 10)
        for start in (10, 30):
            seq += hold(blip(), start, 3) + hold(ship(coupled=False), start + 3, 17)
        e, p, _ = run(seq)
        self.assertEqual(said(p, "coupled") + said(p, "decoupled"), [])

    def test_landing_and_taking_off_while_decoupled_says_it_once(self):
        # real 23:10-23:11: decoupled, landed at 23:11:32, lifted off 23:11:39 -> was said twice
        landed = ship(coupled=False)
        landed["vehicle"]["state"]["flight"]["state"]["is_landed"] = True
        seq = hold(ship(), 0, 10) + hold(ship(coupled=False), 10, 20) + hold(landed, 30, 7)
        seq += hold(ship(coupled=False), 37, 10)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "decoupled")), 1)

    def test_quantum_travel_forcing_coupled_is_ignored(self):
        # real 00:13:59-00:16:26: you decoupled (enabled False); during the jump the flight
        # computer showed active=True. Neither "Coupled" nor a second "Decoupled".
        def qt(active):
            f = ship(coupled=False)
            f["vehicle"]["state"]["flight"]["settings"]["ifcs_coupled"] = {"enabled": False, "active": active}
            return f
        seq = hold(ship(), 0, 10) + hold(qt(False), 10, 10) + hold(qt(True), 20, 30) + hold(qt(False), 50, 10)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "decoupled")), 1)
        self.assertEqual(said(p, "coupled"), [])

    def test_starting_decoupled_then_switching(self):
        # real 00:33:19-27 (F8C at New Babbage): started decoupled, coupled 5 s, decoupled 3 s,
        # coupled again - each should speak; a split-second flick (00:30:27) should not
        seq = hold(ship(coupled=False), 0, 10) + hold(ship(), 10, 0.2) + hold(ship(coupled=False), 10.2, 10)
        seq += hold(ship(), 20.2, 5) + hold(ship(coupled=False), 25.2, 3) + hold(ship(), 28.2, 5)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "coupled")), 2)
        self.assertEqual(len(said(p, "decoupled")), 1)

    def test_quiet_when_coupled(self):
        e, p, _ = run(hold(ship(), 0, 5))
        self.assertEqual(said(p, "decoupled"), [])


class TestBingo(unittest.TestCase):
    def test_hydrogen(self):
        e, p, _ = run(hold(ship(h2=0.30), 0, 2) + hold(ship(h2=0.24), 2, 10))
        self.assertEqual(len(said(p, "bingo_fuel")), 1)

    def test_exact_zero_is_no_reading(self):
        # real data: hydrogen reads exactly 0 when you die (AC) or shut the engines off (PU)
        e, p, _ = run(hold(ship(h2=0.9), 0, 2) + hold(ship(h2=0.0), 2, 5))
        self.assertEqual(said(p, "bingo_fuel"), [])

    def test_hydrogen_never_reported_stays_quiet(self):
        # a ship that only ever sends 0 hydrogen is "not reported", not "empty"
        e, p, _ = run(hold(ship(h2=0.0), 0, 5))
        self.assertEqual(said(p, "bingo_fuel"), [])

    def test_quantum_zero_on_live_stays_quiet(self):
        # LIVE 4.10 always sends quantum_fuel = 0: must NOT shout "bingo quantum"
        e, p, _ = run(hold(ship(qt=0.0), 0, 5))
        self.assertEqual(said(p, "bingo_quantum"), [])

    def test_quantum_when_the_game_reports_it(self):
        e, p, _ = run(hold(ship(qt=0.8), 0, 2) + hold(ship(qt=0.2), 2, 5))
        self.assertEqual(len(said(p, "bingo_quantum")), 1)


class TestBoost(unittest.TestCase):
    def test_low_then_ready(self):
        seq = hold(ship(reserves=0.6), 0, 2)
        seq += hold(ship(reserves=0.24, critical=True), 2, 3)       # critical
        seq += hold(ship(reserves=0.3), 5, 3)                        # recharged past 25 %
        seq += hold(ship(reserves=1.0), 8, 4)                        # full - says nothing more
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "boost_low")), 1)
        ready = said(p, "boost_ready")
        self.assertEqual(len(ready), 1)
        # critical off at 5.0 s, must stay off 1 s, then the confirm (1.5 s in tests, 0.3 s shipped)
        self.assertAlmostEqual(ready[0], 7.5, delta=0.15)

    def test_flicker_is_one_callout(self):
        # the game's critical flag can blink off for 0.1 s
        seq = hold(ship(reserves=0.25, critical=True), 0, 2)
        seq += [(2.0, ship(reserves=0.25, critical=False))]
        seq += hold(ship(reserves=0.25, critical=True), 2.05, 2)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "boost_low")), 1)
        self.assertEqual(said(p, "boost_ready"), [])      # a 0.05 s blink is not "ready"

    def test_full_without_going_critical_says_nothing(self):
        seq = hold(ship(reserves=0.5), 0, 3) + hold(ship(reserves=1.0), 3, 4)
        e, p, _ = run(seq)
        self.assertEqual(said(p, "boost_ready"), [])


class TestCountermeasures(unittest.TestCase):
    def test_chaff_low_then_out(self):
        # F8C: 5 noise (chaff). 25 % of 5 = 1.25 -> "low" at 1 left, "out" at 0
        seq = hold(ship(noise=5), 0, 2) + hold(ship(noise=2), 2, 3)
        seq += hold(ship(noise=1), 5, 3) + hold(ship(noise=0), 8, 3)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "chaff_low")), 1)
        self.assertGreater(said(p, "chaff_low")[0], 5)
        self.assertEqual(len(said(p, "chaff_out")), 1)
        self.assertEqual(said(p, "flares_low"), [])

    def test_flares_low_then_out(self):
        seq = hold(ship(decoys=48), 0, 2) + hold(ship(decoys=12), 2, 3) + hold(ship(decoys=0), 5, 3)
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "flares_low")), 1)
        self.assertEqual(len(said(p, "flares_out")), 1)

    def test_spawn_blip_of_zero_is_ignored(self):
        # real AC data: a new ship first reports 0/0, then 48/5 a moment later
        seq = [(0.0, ship(decoys=0, noise=0)), (0.1, ship())] + hold(ship(), 0.2, 3)
        e, p, _ = run(seq)
        self.assertEqual(said(p, "flares_out") + said(p, "chaff_out"), [])

    def test_new_ship_starts_fresh(self):
        seq = hold(ship(noise=0), 0, 1)                                       # ship 1 starts empty?
        seq += hold(ship(noise=5, model="DRAK_Cutlass_Black"), 1, 3)          # new ship, full
        e, p, _ = run(seq)
        self.assertEqual(said(p, "chaff_out"), [])

    def test_restock_rearms(self):
        seq = hold(ship(noise=5), 0, 1) + hold(ship(noise=0), 1, 3)
        seq += hold(ship(noise=5), 4, 10) + hold(ship(noise=0), 14, 3)   # restock, empty again later
        e, p, _ = run(seq)
        self.assertEqual(len(said(p, "chaff_out")), 2)


class TestUnderAttack(unittest.TestCase):
    """HIT light -> "Under attack": the first hit after 3 minutes with no hits."""

    def run_hits(self, starts, length=2.0):
        from helpers import settings
        seq, t = [], 0.0
        for start in starts:
            seq += hold(frame(), t, start - t, hz=10)                    # no hit
            seq += hold(frame(hit="MAJOR_FLASHING"), start, length, hz=10)
            t = start + length
        seq += hold(frame(), t, 2, hz=10)
        st = settings()
        st["alerts"]["hit"].update(quiet_seconds=180, cooldown_seconds=0, confirm_seconds=0.3)
        from helpers import field_map, make_engine
        from betty.sound import FakePlayer
        from betty.state import GameState
        state, player = GameState(field_map()), FakePlayer()
        engine = make_engine(st, player)
        for tt, f in seq:
            state.update(f, tt)
            engine.tick(state, tt)
        return said(player, "hit")

    def test_first_hit_is_announced(self):
        times = self.run_hits([10])
        self.assertEqual(len(times), 1)
        self.assertAlmostEqual(times[0], 10.3, delta=0.15)

    def test_more_hits_within_3_minutes_stay_quiet(self):
        self.assertEqual(len(self.run_hits([10, 30, 60, 120, 185])), 1)

    def test_every_hit_restarts_the_clock(self):
        # hits keep coming less than 3 min apart -> one call only, even 5+ minutes in
        self.assertEqual(len(self.run_hits([10, 150, 300, 440])), 1)

    def test_new_fight_after_3_quiet_minutes(self):
        # first hit ends at 12 s; next at 200 s = 188 s of quiet -> a new "Under attack"
        times = self.run_hits([10, 200])
        self.assertEqual(len(times), 2)

    def test_just_under_3_quiet_minutes_stays_quiet(self):
        # first hit ends at 12 s; next at 190 s = 178 s of quiet -> still the same fight
        self.assertEqual(len(self.run_hits([10, 190])), 1)


class TestProximitySpace(unittest.TestCase):
    """PROX in space: short close-pass blinks stay quiet, a sustained PROX speaks."""

    def run_prox(self, seconds):
        from helpers import field_map, make_engine, settings
        from betty.sound import FakePlayer
        from betty.state import GameState
        st = settings()
        st["alerts"]["proximity"].update(enabled=True, confirm_seconds=1.0, cooldown_seconds=10)
        state, player = GameState(field_map()), FakePlayer()
        engine = make_engine(st, player)
        seq = hold(frame(radar=3.4e38), 0, 2) + hold(frame(radar=3.4e38, prox="MAJOR_ON"), 2, seconds)
        seq += hold(frame(radar=3.4e38), 2 + seconds, 3)
        for t, f in seq:
            state.update(f, t)
            engine.tick(state, t)
        return said(player, "proximity")

    def test_close_pass_blink_is_quiet(self):
        self.assertEqual(self.run_prox(0.4), [])

    def test_sustained_proximity_speaks_once(self):
        times = self.run_prox(25)
        self.assertEqual(len(times), 1)
        self.assertAlmostEqual(times[0], 3.0, delta=0.1)       # after 1 s of PROX


class TestVtolAndWings(unittest.TestCase):
    """VTOL on/off and control surfaces (wings), spoken on a CHANGE only."""

    def corsair(self, vtol="RETRACTED", wings_out=False):
        f = frame(model="DRAK_Corsair")
        f["vehicle"]["state"]["flight"]["state"]["vtol"] = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_" + vtol
        guns = [{"name": f"BEHR_LaserCannon_S4_{i}", "is_powered": True, "ready_to_fire": True} for i in range(4)]
        if wings_out:
            guns += [{"name": f"BEHR_LaserCannon_S5_{i}", "is_powered": True, "ready_to_fire": True} for i in range(2)]
        f["weapons"] = {"weapons": guns, "countermeasures": []}
        return f

    def run_corsair(self, seq):
        from helpers import field_map, make_engine, settings
        from betty.sound import FakePlayer
        from betty.state import GameState
        st = settings()
        state = GameState(field_map(), wing_guns={"DRAK_Corsair": "_S5"})
        player = FakePlayer()
        engine = make_engine(st, player)
        for t, f in seq:
            state.update(f, t)
            engine.tick(state, t)
        return player

    def test_nothing_at_spawn(self):
        # spawning with VTOL on and wings out must not announce either
        p = self.run_corsair(hold(self.corsair(vtol="DEPLOYED", wings_out=True), 0, 6))
        self.assertEqual([c for c in p.calls if c[1] == "play"], [])

    def test_wing_flicker_during_settle_is_ignored(self):
        # real data: the wing guns flickered in the first second after spawn
        seq = hold(self.corsair(), 0, 0.5) + hold(self.corsair(wings_out=True), 0.5, 1) + hold(self.corsair(), 1.5, 4)
        p = self.run_corsair(seq)
        self.assertEqual(said(p, "wings_out") + said(p, "wings_in"), [])

    def test_vtol_on_then_off(self):
        seq = hold(self.corsair(), 0, 4) + hold(self.corsair(vtol="DEPLOYING"), 4, 1)
        seq += hold(self.corsair(vtol="DEPLOYED"), 5, 4) + hold(self.corsair(vtol="RETRACTING"), 9, 4)
        p = self.run_corsair(seq)
        self.assertEqual(len(said(p, "vtol_on")), 1)
        self.assertEqual(len(said(p, "vtol_off")), 1)
        self.assertLess(said(p, "vtol_on")[0], said(p, "vtol_off")[0])

    def test_corsair_wings_from_wing_guns(self):
        seq = hold(self.corsair(), 0, 4) + hold(self.corsair(wings_out=True), 4, 5) + hold(self.corsair(), 9, 5)
        p = self.run_corsair(seq)
        self.assertEqual(len(said(p, "wings_out")), 1)
        self.assertEqual(len(said(p, "wings_in")), 1)

    def test_transformation_field_when_a_ship_sends_it(self):
        def ship_f(tr):
            f = frame(model="ANVL_Lightning_F8C")
            f["vehicle"]["state"]["flight"]["state"]["transformation"] = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_" + tr
            return f
        seq = hold(ship_f("RETRACTED"), 0, 4) + hold(ship_f("DEPLOYED"), 4, 4)
        p = self.run_corsair(seq)
        self.assertEqual(len(said(p, "wings_out")), 1)


if __name__ == "__main__":
    unittest.main()
