"""Writes tests/data/sample_flight.jsonl - a MADE-UP flight for the replay test.

Run it again only if you want to change the made-up flight:
    .venv\\Scripts\\python.exe tests\\make_sample_flight.py
"""
import json
import os

from helpers import frame

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sample_flight.jsonl")
HZ = 17


def segment(seconds, **kw):
    return [dict(kw) for _ in range(int(seconds * HZ))]


plan = []
plan += segment(4, radar=3, vs=0, speed=0, gear="DEPLOYED", landed=True, prox="MAJOR_ON")  # parked, muted
plan += segment(4, radar=300, vs=20, speed=60, gear="RETRACTED")                         # climb out
plan += segment(4, radar=1500, vs=0, speed=200)                                          # cruise
plan += segment(3, radar=1500, vs=0, speed=200, misl="MINOR_ON")                         # someone locks on
plan += segment(3, radar=1500, vs=0, speed=200, misl="MAJOR_FLASHING")                   # missile inbound
plan += segment(3, radar=1500, vs=0, speed=200)                                          # it misses
plan += segment(3, radar=120, vs=-60, speed=180)                                         # dive: pull up!
plan += segment(4, radar=600, vs=10, speed=150)                                          # recover
plan += segment(3, radar=250, vs=-35, speed=120)                                         # steep approach: sink rate
plan += segment(4, radar=20, vs=-5, speed=20, gear="DEPLOYED")                           # gear down, landing
plan += segment(2, radar=3, vs=0, speed=0, gear="DEPLOYED", landed=True, prox="MAJOR_ON")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    t = 1800000000.0
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(json.dumps({"_meta": {"app": "SC Betty", "note": "made-up test flight"}}) + "\n")
        for i, kw in enumerate(plan):
            fr = frame(**kw)
            # like the real game, leave zeros out of the frame
            fr["vehicle"]["state"]["flight"]["instruments"] = {
                k: v for k, v in fr["vehicle"]["state"]["flight"]["instruments"].items() if v != 0}
            f.write(json.dumps({"t": round(t, 4), **fr}) + "\n")
            # every 5th frame, an actor-only frame in between (vehicle keeps its last value)
            if i % 5 == 0:
                f.write(json.dumps({"t": round(t + 0.02, 4), "actor": {"state": {"locomotion": "SEATED"}}}) + "\n")
            t += 1.0 / HZ
    print("wrote", OUT)


if __name__ == "__main__":
    main()
