"""Game state: merges the incoming frames and answers "what is the radar altitude right now?".

HOW FRAMES WORK (measured on LIVE 4.10, 2026-11-25)
  Each frame has up to six "sections": vehicle, weapons, events, actor, force_feedback, turret.
  - A section that is MISSING from a frame keeps its previous value.
  - A section that IS in the frame replaces the old one completely.
  - Inside a received section, a missing number means ZERO (protobuf leaves zeros out to
    save space). The field map gives that "default" value per field.
  - A section that hasn't arrived for `stale_after_seconds` is treated as unknown.
    (Vehicle frames stop when you leave the seat, so old ship data must not linger.)

The alert rules never see proto paths. They ask for logical names like "radar_altitude",
and field_map.toml says where each one lives.
"""
import logging
import math

from .filters import SpikeFilter
from .signals import Signals
from .weapons import WeaponVoice

log = logging.getLogger("betty")

_MISSING = object()


class GameState:
    def __init__(self, field_map, stale_after_s=2.0, missing_after_s=30.0, schema=None, spike_filter=None,
                 wing_guns=None, weapon_names=None):
        self.field_map = field_map
        self._values = {}  # decoded values are shared by rules only within this frame/tick
        self.availability_revision = 0
        # Spike filters (settings.toml [spike_filter]): fields -> filter. Read with get_filtered().
        self.filters = {}
        if spike_filter and spike_filter.get("enabled", True):
            for name in spike_filter["fields"]:
                self.filters[name] = SpikeFilter(spike_filter["window_frames"], spike_filter["max_jump_percent"],
                                                 spike_filter["min_jump_m"], spike_filter["accept_after_seconds"])
        self.stale_after_s = stale_after_s
        self.missing_after_s = missing_after_s
        self.sections = {}           # name -> (dict, time last received)
        self.signals = Signals(wing_guns)  # small memories some callouts need (signals.py)
        self.weapon_voice = WeaponVoice(weapon_names)  # "Size 2, Tarantula, INOP" (weapons.py)
        self.events = []             # events in the latest frame only
        self.now = 0.0
        self.full_frame = False
        # field availability bookkeeping
        self.seen = set()            # logical fields seen at least once
        self.section_first = {}      # section -> first time we got it
        self.disabled = set()        # logical fields declared missing (logged once)
        self.bad_path = set()        # fields whose path isn't even in the schema
        if schema is not None:
            for name, spec in field_map.items():
                if not schema.has_path(spec["path"]):
                    self.bad_path.add(name)
                    self.disabled.add(name)
                    log.warning("field_map: '%s' -> %s is NOT in the schema; alerts that need it are off",
                                name, spec["path"])

        self._pending = {n for n,spec in field_map.items() if n not in self.bad_path and not spec.get("optional")}

    # ------------------------------------------------------------------ input
    def update(self, frame, t):
        """Merge one decoded frame (a dict) received at time t (seconds)."""
        self.now = t
        self._values.clear()
        self.events = frame.get("events", {}).get("events", [])
        if self.full_frame:
            # In the official contract, a vehicle / actor section is present only while relevant.
            for name in ("vehicle", "weapons", "actor", "turret"):
                if name not in frame:
                    self.sections.pop(name, None)
        for section, data in frame.items():
            if section in ("t", "_meta", "events"):
                continue
            self.sections[section] = (data, t)
            self.section_first.setdefault(section, t)
        # feed the spike filters with every new reading of their field
        for name, flt in self.filters.items():
            if self.field_map.get(name, {}).get("path", "").split(".")[0] in frame:
                flt.update(self.get(name), t)
        # every frame, so "no ship" (on foot between ships) is noticed - 2026-11-28: respawning
        # in the same model of ship kept the old ship's memories and said "Coupled" at spawn
        self.signals.update(self, t)
        self._track_availability()

    def tick(self, t):
        """Advance the clock without a frame (so stale data times out)."""
        self.now = max(self.now, t)
        self._values.clear()  # stale timeouts must still be evaluated without incoming frames
        self._track_availability()

    # ------------------------------------------------------------------ output
    def get(self, name):
        """Current value of a logical field, or None if unknown / stale / unavailable."""
        if name in self.disabled:
            return None
        if name in self._values:
            return self._values[name]
        spec = self.field_map.get(name)
        if spec is None:
            return None
        value = self._raw(spec)
        clean = None if value is _MISSING or value is None else _clean(value, spec)
        self._values[name] = clean
        return clean

    def get_filtered(self, name):
        """Like get(), but with sudden one-off jumps removed (see filters.py).
        Fields without a filter just return get()."""
        raw = self.get(name)
        flt = self.filters.get(name)
        if raw is None or flt is None:
            return raw          # unknown / stale stays unknown
        return flt.value

    def has(self, dotted):
        """True if e.g. 'vehicle.state.flight' is in the current (not stale) data."""
        parts = dotted.split(".")
        entry = self.sections.get(parts[0])
        if entry is None or self.now - entry[1] > self.stale_after_s:
            return False
        node = entry[0]
        for part in parts[1:]:
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        return True

    def available(self, name):
        """False once a field has been declared missing (never showed up)."""
        return name in self.field_map and name not in self.disabled

    # ------------------------------------------------------------------ internals
    def _raw(self, spec):
        parts = spec["path"].split(".")
        entry = self.sections.get(parts[0])
        if entry is None:
            return _MISSING
        data, t = entry
        if self.now - t > self.stale_after_s:
            return _MISSING                      # section stopped arriving
        node = data
        for i, part in enumerate(parts[1:]):
            if not isinstance(node, dict):
                return _MISSING
            if part not in node:
                last = i == len(parts) - 2
                # parent message is here but the field was left out -> it's the zero value
                return spec.get("default", _MISSING) if last else _MISSING
            node = node[part]
        return node

    def _explicit(self, spec):
        """True if the field literally appears in the current data (not just as a default)."""
        parts = spec["path"].split(".")
        entry = self.sections.get(parts[0])
        if entry is None:
            return False
        node = entry[0]
        for part in parts[1:]:
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        return True

    def _track_availability(self):
        for name in tuple(self._pending):
            spec = self.field_map[name]
            if self._explicit(spec):
                self.seen.add(name)
                self._pending.discard(name)
                if name in self.disabled:
                    self.disabled.discard(name)
                    self.availability_revision += 1
                    self._values.pop(name, None)
                    log.info("field '%s' showed up after all - alerts that need it are back on", name)
                continue
            if name in self.disabled:
                continue
            section = spec["path"].split(".")[0]
            first = self.section_first.get(section)
            # Only judge a field once its section has been flowing for a while.
            if first is not None and self.now - first > self.missing_after_s:
                self.disabled.add(name)
                self.availability_revision += 1
                self._values.pop(name, None)
                log.warning("field '%s' (%s) never showed up in %.0f s of '%s' data - "
                            "alerts that need it are OFF. Check field_map.toml.",
                            name, spec["path"], self.missing_after_s, section)


def _clean(value, spec):
    """Apply the small per-field fixes from field_map.toml."""
    if isinstance(value,str) and value in ("NaN","Infinity","-Infinity"):
        return None
    prefix = spec.get("strip_prefix")
    if prefix and isinstance(value, str) and value.startswith(prefix):
        value = value[len(prefix):]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            return None
        limit = spec.get("invalid_above")
        if limit is not None and value > limit:
            return None        # e.g. altitude 3.4e38 = "no altitude" (deep space)
    return value
