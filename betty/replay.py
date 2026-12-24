"""Replay: play a recording back through the alert engine - no game needed.

Normal replay waits between frames like the real flight (optionally faster with --speed),
and plays the sounds. --fast runs as quickly as possible, silently, and just prints
when each alert turned on and off.
"""
import json
import logging
import time

log = logging.getLogger("betty")


def read_frames(path):
    """Yield (t, frame) from a recording, skipping the _meta line and broken lines."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue          # e.g. last line cut off when the recorder was stopped
            if "_meta" in rec or "t" not in rec:
                continue
            t = rec.pop("t")
            yield t, rec


def replay(path, state, engine, speed=1.0, fast=False, tick_hz=20):
    """Feed every frame to state + engine. Returns the list of alert changes."""
    changes = []
    start = None

    def on_change(name, on, approx, t):
        rel = t - start
        changes.append((round(rel, 2), name, on, approx))
        word = "ON " if on else "off"
        print(f"  {rel:8.1f}s  {word} {name}{' (APPROXIMATE)' if approx and on else ''}", flush=True)

    engine.on_change = on_change
    wall0 = time.time()
    last_t = None
    for t, frame in read_frames(path):
        if start is None:
            start = t
        # Between frames, keep ticking the engine so timers (confirm, clear, stale) still run.
        if last_t is not None:
            step = 1.0 / tick_hz
            tt = last_t + step
            while tt < t:
                if not fast:
                    _sleep_until(wall0 + (tt - start) / speed)
                state.tick(tt)
                engine.tick(state, tt)
                tt += step
        if not fast:
            _sleep_until(wall0 + (t - start) / speed)
        state.update(frame, t)
        engine.tick(state, t)
        last_t = t
    # let things time out at the end of the file
    if last_t is not None:
        for i in range(1, 4 * tick_hz):
            tt = last_t + i / tick_hz
            state.tick(tt)
            engine.tick(state, tt)
    engine.player.stop()
    return changes


def _sleep_until(wall_t):
    d = wall_t - time.time()
    if d > 0:
        time.sleep(d)
