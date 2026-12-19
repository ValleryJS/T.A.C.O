"""Writes tests/data/radar_glitch_synthetic.jsonl - a MADE-UP flight with the radar-altitude
glitch pattern SC Betty has to survive (shape and timing modelled on one seen in a real flight):
    1108.31 s  2179 m
    1108.36 s   338, 346, 355, 364, 373   <- 5-frame glitch (0.25 s first to last)
    1108.66 s  2163 m                     <- back to normal
    1109.15 s   291 m and stays           <- a real drop: the ground rises (cliff edge)
Times are 'seconds into the recording' on a made-up clock (T0 = 1800000000)."""
import json
import os

T0 = 1800000000.0
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "radar_glitch_synthetic.jsonl")
GLITCH = [(1108.36, 338.0), (1108.42, 346.0), (1108.48, 355.0), (1108.54, 364.0), (1108.60, 373.0)]


def radar(t):
    for gt, v in GLITCH:
        if abs(t - gt) < 0.001:
            return v
    if t >= 1109.15:
        return 291.0 - (t - 1109.15) * 30.0          # over the cliff: much nearer the ground, still sinking
    return 2335.0 - (t - 1105.0) * 47.0              # smooth descent: 2179 at 1108.31, ~2144 at 1109.07


def frame(t):
    r = radar(t)
    ann = {k: "ANNUNCIATOR_STATE_NOMINAL" for k in ("pwr", "thr", "shld", "radr", "prox", "hit", "misl")}
    ann.update({"wpn": "ANNUNCIATOR_STATE_OFF", "cool": "ANNUNCIATOR_STATE_OFF", "qdrv": "ANNUNCIATOR_STATE_OFF"})
    return {"t": round(T0 + t, 4), "vehicle": {"state": {
        "annunciators": ann,
        "flight": {"state": {"gear": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
                             "vtol": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"},
                   "instruments": {"speed": 145.0, "hydrogen_fuel": 0.95, "boost": {"reserves": 1.0},
                                   "altitude": 2335.0 - (t - 1105.0) * 47.0, "radar_altitude": r,
                                   "vertical_speed_indicator": -47.0, "atmospheric_density": 0.74,
                                   "heading": 206.0}}}}}


def times():
    t, out = 1105.0, []
    while t <= 1113.0:
        out.append(round(t, 2))
        t += 0.05                       # 20 frames/s (the game sends ~17)
    out = [x for x in out if not (1108.31 < x < 1108.66)]      # make room for exact glitch timing
    out += [1108.31] + [gt for gt, _ in GLITCH] + [1108.66, 1109.15]
    return sorted(set(out))


with open(OUT, "w", encoding="utf-8") as f:
    f.write(json.dumps({"_meta": {"note": "MADE-UP test flight (tests/make_glitch_fixture.py): radar glitch "
                                          "at 1108.36-1108.60 s, real-style cliff drop at 1109.15 s"}}) + "\n")
    for t in times():
        f.write(json.dumps(frame(t)) + "\n")
print("wrote", OUT)
