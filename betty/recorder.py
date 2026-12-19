"""Recorder: save every frame the game sends to a JSON-lines file (one frame per line).

Two ways to use it:
  - the UI's Record button: start / stop whenever you like (Recorder class)
  - Record.bat: records N minutes, counted from the first frame (record())

At the end a short summary (which fields showed up, and up to 10 example values each) is
saved next to it, so you can see what the game actually sends.

File format (same as the 2026-11-25 sc-telemetry recordings, so those replay too):
    {"_meta": {...}}                               <- first line: info about the recording
    {"t": 1800000000.0, "vehicle": {...}, ...}   <- one line per frame, t = seconds
"""
import json
import logging
import os
import threading
import time

log = logging.getLogger("betty")


def _leaves(d, prefix, out):
    if isinstance(d, dict):
        for k, v in d.items():
            _leaves(v, f"{prefix}.{k}" if prefix else k, out)
    elif isinstance(d, list):
        for x in d:
            _leaves(x, prefix + "[]", out)
    else:
        out[prefix] = d


class Recorder:
    """Start / stop recording at any time. add() is called with every frame."""

    def __init__(self, folder, schema_name=""):
        self.folder = folder
        self.schema_name = schema_name
        self.lock = threading.Lock()
        self.file = None
        self.path = None
        self.frames = 0
        self.started = None
        self.seen = {}

    @property
    def active(self):
        return self.file is not None

    def start(self):
        with self.lock:
            if self.file is not None:
                return self.path
            os.makedirs(self.folder, exist_ok=True)
            self.path = os.path.join(self.folder, time.strftime("rec_%Y%m%d_%H%M%S.jsonl"))
            self.file = open(self.path, "w", encoding="utf-8")
            self.file.write(json.dumps({"_meta": {"app": "REDLINE SENTINEL",
                                                  "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                                                  "schema": self.schema_name}}) + "\n")
            self.frames, self.started, self.seen = 0, time.time(), {}
            self._last_flush = time.time()
        log.info("recording started -> %s", self.path)
        return self.path

    def add(self, t, frame):
        with self.lock:
            if self.file is None:
                return
            self.file.write(json.dumps({"t": round(t, 4), **frame}) + "\n")
            self.frames += 1
            leaves = {}
            _leaves(frame, "", leaves)
            for p, v in leaves.items():
                e = self.seen.setdefault(p, {"count": 0, "values": []})
                e["count"] += 1
                if len(e["values"]) < 10 and v not in e["values"]:
                    e["values"].append(v)
            if t - self._last_flush > 1:
                self.file.flush()
                self._last_flush = t

    def stop(self):
        """Close the file and write the field summary. Returns (recording, summary) paths."""
        with self.lock:
            if self.file is None:
                return None, None
            self.file.close()
            self.file = None
            summary = self.path[:-len(".jsonl")] + "_fields.json"
            with open(summary, "w", encoding="utf-8") as f:
                json.dump({"frames": self.frames, "fields": dict(sorted(self.seen.items()))}, f, indent=1)
        log.info("recording stopped: %d frames -> %s", self.frames, self.path)
        return self.path, summary


def record(conn, folder, minutes, schema_name):
    """Record.bat: record `minutes` minutes, counted from the first frame."""
    rec = Recorder(folder, schema_name)
    path = rec.start()
    first_t = None
    last_status = 0.0
    print(f"Recording to {path}")
    print(f"Will record {minutes} minute(s) from the first frame. Ctrl+C stops early (file is kept).")
    try:
        while True:
            item = conn.get(timeout=0.25)
            now = time.time()
            if item:
                t, frame = item
                first_t = first_t or t
                rec.add(t, frame)
            if now - last_status >= 2:
                last_status = now
                elapsed = (now - first_t) if first_t else 0
                print(f"  {conn.status:9s} {conn.fps(now):5.1f} frames/s   {rec.frames} frames   "
                      f"{elapsed / 60:4.1f} / {minutes} min", flush=True)
            if first_t and now - first_t >= minutes * 60:
                break
    except KeyboardInterrupt:
        print("Stopped early.")
    path, summary = rec.stop()
    print(f"Saved {rec.frames} frames -> {path}")
    print(f"Field summary  -> {summary}")
    return path
