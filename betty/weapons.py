"""Lost-gun detection and the three-part "Size 2, Tarantula, INOP" callout.

A gun counts as LOST (INOP) when, for INOP_AFTER_S seconds, it is
  - still in the weapons list and powered, but NOT ready to fire, while
  - at least one other powered gun IS ready.
Why (from the 2026-11-28 recordings):
  - a gun knocked out in a crash stayed "powered, not ready" until the end (25 s);
  - all guns going "not ready" together for 4-5 s happens too (cause unknown, maybe missile
    mode) - that must NOT count, hence "another gun is still ready";
  - overheating, running out of ammo and draining the capacitor never changed "ready".
Guns you switch off (unpowered) or that leave the list (Corsair wings folded) don't count.
"""
import logging
import re

log = logging.getLogger("betty")

INOP_AFTER_S = 5.0
FOLDER = "weapons"          # sounds\weapons\...


def size_of(feed_name):
    """'GATS_BallisticCannon_S2_2000000123' -> 2 (or None)."""
    m = re.search(r"_S(\d+)(?:_|$)", feed_name)
    return int(m.group(1)) if m else None


def class_of(feed_name):
    """Drop the instance number: 'GATS_BallisticCannon_S2_2000000123' -> 'GATS_BallisticCannon_S2'."""
    return re.sub(r"_\d{6,}$", "", feed_name)


class WeaponVoice:
    """Turns a feed gun name into the clip list for 'Size N, Name, INOP'."""

    def __init__(self, names):
        self.names = sorted(((k.lower(), v) for k, v in (names or {}).items()), key=lambda kv: -len(kv[0]))
        self.warned = set()

    def name_clip(self, feed_name):
        cls = class_of(feed_name).lower()
        for prefix, clip in self.names:
            if cls.startswith(prefix):
                return clip
        if cls not in self.warned:
            self.warned.add(cls)
            log.warning("unknown weapon '%s' - add it to weapon_names.toml", class_of(feed_name))
        return "weapon"

    def clips(self, feed_name):
        parts = []
        size = size_of(feed_name)
        if size is not None:
            parts.append(f"{FOLDER}/size_{size}.wav")
        parts.append(f"{FOLDER}/{self.name_clip(feed_name)}.wav")
        parts.append(f"{FOLDER}/inop.wav")
        return parts

    def text(self, feed_name):
        size = size_of(feed_name)
        return f"Size {size} {self.name_clip(feed_name)} INOP" if size else f"{self.name_clip(feed_name)} INOP"


class GunWatch:
    """Per-ship memory of every gun; queues the ones that became INOP."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.since = {}       # gun -> when it went powered+not-ready
        self.inop = set()     # guns already announced
        self.queue = []       # guns waiting to be announced

    def update(self, guns, t, settled):
        if not isinstance(guns, list):
            return
        powered = [g for g in guns if g.get("is_powered")]
        ready_count = sum(1 for g in powered if g.get("ready_to_fire"))
        present = set()
        for g in powered:
            name = str(g.get("name", ""))
            present.add(name)
            if g.get("ready_to_fire"):
                self.since.pop(name, None)
                self.inop.discard(name)          # working again (repaired) - may be announced again later
                continue
            self.since.setdefault(name, t)
            if (settled and name not in self.inop and t - self.since[name] >= INOP_AFTER_S
                    and ready_count >= 1):
                self.inop.add(name)
                self.queue.append(name)
                log.info("weapon INOP: %s", name)
        for name in list(self.since):            # gone from the list / switched off: forget
            if name not in present:
                self.since.pop(name, None)
