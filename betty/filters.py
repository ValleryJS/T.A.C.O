"""Spike filter for radar altitude.

WHY: in the 2026-11-25 F8C recording, radar altitude once jumped 2179 -> 338 m for 5 frames
(0.30 s) and then went back to 2163 m. The fast alerts (pull_up, terrain) must not react to that.

BUT a big jump that STAYS is real: flying over a cliff edge, radar altitude really does drop
from 2144 to 291 m in one frame (same recording, 1109.2 s). So we can't just throw jumps away.

HOW IT WORKS
  - Compare each new reading with the median (middle value) of the last few accepted readings.
  - A small change is accepted straight away.
  - A big jump (more than max_jump_percent AND more than min_jump_m) is held back: the filter
    keeps giving the last good value while it waits.
  - If the new level holds for accept_after_seconds, it's real -> accepted.
  - If it goes back before that, it was a glitch -> ignored.
"""
from collections import deque
from statistics import median


class SpikeFilter:
    def __init__(self, window_frames=5, max_jump_percent=50.0, min_jump_m=20.0, accept_after_s=0.5):
        self.max_jump_percent = max_jump_percent
        self.min_jump_m = min_jump_m
        self.accept_after_s = accept_after_s
        self.history = deque(maxlen=window_frames)   # recently accepted readings
        self.candidate = []                          # readings of a jump we're still unsure about
        self.candidate_since = None
        self.value = None                            # the filtered value
        self.rejected = 0                            # how many readings were held back (for the log/tests)

    def _is_jump(self, value, ref):
        diff = abs(value - ref)
        return diff > self.min_jump_m and diff / max(abs(ref), 1.0) * 100 > self.max_jump_percent

    def update(self, value, t):
        """Feed one reading (None = no reading). Returns the filtered value."""
        if value is None:                 # e.g. deep space: start fresh next time
            self.history.clear()
            self.candidate, self.candidate_since, self.value = [], None, None
            return None
        if not self.history:
            return self._accept(value)
        ref = median(self.history)
        if not self._is_jump(value, ref):
            return self._accept(value)

        # A big jump. Is it the same new level we've been watching?
        if self.candidate and not self._is_jump(value, median(self.candidate)):
            self.candidate.append(value)
        else:
            self.candidate, self.candidate_since = [value], t
        if t - self.candidate_since >= self.accept_after_s:
            # held long enough: it's real
            self.history.clear()
            self.history.extend(self.candidate[-self.history.maxlen:])
            self.candidate, self.candidate_since = [], None
            self.value = value
            return value
        self.rejected += 1
        return self.value                 # keep the last good value meanwhile

    def _accept(self, value):
        self.history.append(value)
        self.candidate, self.candidate_since = [], None
        self.value = value
        return value
