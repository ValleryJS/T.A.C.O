"""Ship size classes: which seconds-to-impact numbers to use for the current ship, and whether
it is a ground vehicle / hover bike (no ground alerts).

Where the answer comes from, in this order:
  1. ship_classes.toml [no_ground_alerts]   - hover bikes etc. (start of the feed name)
  2. ship_classes.toml [ships] / [families] - YOUR overrides. Always win.
  3. data/ships.json                         - the official RSI ship-matrix sizes
                                               (refresh with Update Ships.bat)
  4. nothing matched                         - medium, and the name is logged ONCE.

Official size -> class:  snub, small -> small   medium -> medium   large, capital -> heavy
                         vehicle / no size / type "ground" -> ground vehicle
"""
import json
import logging
import os
import re
from .vehicle_identity import new_ground_vehicle

log = logging.getLogger("betty")

SIZE_TO_CLASS = {"snub": "small", "small": "small", "medium": "medium",
                 "large": "heavy", "capital": "heavy"}

# Words in feed names that don't help find the ship.
NOISE = {"pu", "ai", "unmanned", "template", "base", "scitem"}


def tokens(text):
    """'ANVL_Hornet_F7C_Mk2' -> {'hornet', 'f7c', 'mk2'}; 'F7C Hornet Mk II' -> same."""
    t = text.lower().replace("-", " ").replace("_", " ").replace("'", "")
    t = re.sub(r"\bmk\s*(ii|2)\b", "mk2", t)
    t = re.sub(r"\bmk\s*(i|1)\b", "mk1", t)
    return {w for w in re.split(r"[^a-z0-9]+", t) if w and w not in NOISE}


def load_ship_db(path):
    """data/ships.json -> list of ships (or [] if the file isn't there)."""
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)["ships"]


def ship_kind(entry):
    """'ground' or the size class for one ship-list entry."""
    size = (entry.get("size") or "").lower()
    typ = (entry.get("type") or "").lower()
    if size in ("", "vehicle") or typ == "ground":
        return "ground"
    return SIZE_TO_CLASS.get(size, None)


class ShipMatcher:
    """Finds a feed name like 'ANVL_Lightning_F8C' in the ship list ('F8C Lightning')."""

    def __init__(self, ships):
        self.ships = []
        for s in ships:
            kind = ship_kind(s)
            if kind is None:
                continue
            self.ships.append({**s, "kind": kind, "tok": tokens(s["name"]),
                               "maker": (s.get("manufacturer_code") or "").lower()})
        self.makers = {s["maker"] for s in self.ships}

    def match(self, model):
        """Returns the best ship-list entry, or None if nothing (or nothing clear) matches."""
        parts = model.lower().split("_", 1)
        maker = parts[0] if parts[0] in self.makers else None
        want = tokens(parts[1] if maker and len(parts) > 1 else model)
        if not want:
            return None
        pool = [s for s in self.ships if s["maker"] == maker] if maker else self.ships
        best, best_key = [], None
        for s in pool:
            hits = len(want & s["tok"])
            if hits == 0:
                continue
            key = (hits, -len(s["tok"] - want))     # most words in common, fewest extra words
            if best_key is None or key > best_key:
                best, best_key = [s], key
            elif key == best_key:
                best.append(s)
        if not best:
            return None
        if len({s["kind"] for s in best}) > 1:
            return None                              # a tie between different sizes: not sure
        return best[0]

    def match_name(self, name):
        """A human ship name ('Captured Vanduul Scythe') -> (entry, how, others).
        how = 'exact' (same words), 'closest' (best partial match) or None (nothing)."""
        want = tokens(name)
        best, best_key = [], None
        for s in self.ships:
            hits = len(want & s["tok"])
            if hits == 0:
                continue
            key = (hits, -len(s["tok"] - want))
            if best_key is None or key > best_key:
                best, best_key = [s], key
            elif key == best_key:
                best.append(s)
        if not best:
            return None, None, []
        exact = [s for s in best if s["tok"] == want]
        if exact:
            return exact[0], "exact", []
        return best[0], "closest", [s["name"] for s in best[1:]]


class ShipClasses:
    def __init__(self, table, settings_section, ship_db=None):
        # compare without caring about upper/lower case
        self.ships = {k.lower(): v for k, v in table.get("ships", {}).items()}
        self.families = sorted(((k.lower(), v) for k, v in table.get("families", {}).items()),
                               key=lambda kv: -len(kv[0]))          # longest prefix wins
        names = table.get("no_ground_alerts", {}).get("names", [])
        self.no_ground_prefixes = [n.lower() for n in names if "_" in n]       # feed-name starts
        self.no_ground_words = [tokens(n) for n in names if "_" not in n]       # ship names
        self.limits = {k: v for k, v in settings_section.items() if isinstance(v, dict)}
        self.default = settings_section.get("default", "medium")
        for name, cls in list(self.ships.items()) + self.families:
            if cls not in self.limits:
                raise ValueError(f"ship_classes.toml: '{name}' has class '{cls}', "
                                 f"but settings.toml only has {sorted(self.limits)}")
        self.matcher = ShipMatcher(ship_db or [])
        # overrides also apply to the ship-list entry their name matches, so they still work
        # if the real feed name differs a little from the one written in ship_classes.toml
        self.override_by_entry = {}
        for key, cls in table.get("ships", {}).items():
            e = self.matcher.match(key)
            if e is not None:
                self.override_by_entry[e["name"]] = (cls, key)
        self.cache = {}
        self.warned = set()

    def info(self, model):
        """Everything about one feed model name:
        {"cls", "source", "ground_vehicle", "no_ground_alerts", "matched"}"""
        if not model:
            return {"cls": self.default, "source": "no ship", "ground_vehicle": False,
                    "no_ground_alerts": False, "matched": None}
        if model in self.cache:
            return self.cache[model]
        key = model.lower()
        result = None
        if key in self.ships:
            result = {"cls": self.ships[key], "source": "override", "ground_vehicle": False, "matched": None}
        else:
            for prefix, cls in self.families:
                if key.startswith(prefix):
                    result = {"cls": cls, "source": "override", "ground_vehicle": False, "matched": None}
                    break
        known_ground=new_ground_vehicle(model)
        if known_ground:
            if result is None:result={"cls":self.default,"source":"known ground vehicle"}
            result.update(ground_vehicle=True,matched=known_ground,no_ground_alerts=True)
            self.cache[model]=result
            return result
        entry = self.matcher.match(model)
        if result is None and entry is not None and entry["name"] in self.override_by_entry:
            result = {"cls": self.override_by_entry[entry["name"]][0], "source": "override",
                      "ground_vehicle": False, "matched": None}
        if result is None and entry is not None:
            kind = entry["kind"]
            result = {"cls": self.default if kind == "ground" else kind, "source": "ship list",
                      "ground_vehicle": kind == "ground", "matched": entry["name"]}
            log.info("ship '%s' = '%s' in the ship list (%s) -> %s", model, entry["name"],
                     entry.get("size") or "no size", "ground vehicle" if kind == "ground" else kind)
        elif result is not None and entry is not None:
            result["ground_vehicle"] = entry["kind"] == "ground"
            result["matched"] = entry["name"]
        if result is None:
            if model not in self.warned:
                self.warned.add(model)
                log.warning("unknown ship model '%s' - using %s. Add it to ship_classes.toml",
                            model, self.default)
            result = {"cls": self.default, "source": "unknown", "ground_vehicle": False, "matched": None}
        result["no_ground_alerts"] = self.no_ground_for(model, entry)
        self.cache[model] = result
        return result

    def no_ground_for(self, model, entry):
        """Is this ship in ship_classes.toml [no_ground_alerts]? Checks the feed name and
        the ship-list name (with its maker), e.g. 'Ursa' catches RSI_Ursa_Medivac."""
        key = (model or "").lower()
        if any(key.startswith(p) for p in self.no_ground_prefixes):
            return True
        have = tokens(model or "")
        if entry is not None:
            have |= entry["tok"] | tokens(entry.get("manufacturer") or "")
        return any(words and words <= have for words in self.no_ground_words)

    def explain_name(self, name):
        """For Show My Fleet: what Betty would do with a ship known by its normal name."""
        entry, how, others = self.matcher.match_name(name)
        if entry is None:
            return {"name": name, "match": None, "how": None, "others": [], "cls": self.default,
                    "why": "no match in the ship list -> default", "no_ground": self.no_ground_for(name, None)}
        size = entry.get("size") or "no size"
        if entry["name"] in self.override_by_entry:
            cls, key = self.override_by_entry[entry["name"]]
            why = f"OVERRIDE in ship_classes.toml ({key}); official size {size}"
        elif entry["kind"] == "ground":
            cls, why = self.default, f"ground vehicle in the ship list ({size})"
        else:
            cls, why = entry["kind"], f"official size {size}"
        return {"name": name, "match": entry["name"], "how": how, "others": others, "cls": cls,
                "why": why, "no_ground": self.no_ground_for(name, entry) or entry["kind"] == "ground"}

    def classify(self, model):
        """Returns (class name, known?)."""
        i = self.info(model)
        return i["cls"], i["source"] in ("override", "ship list")

    def limits_for(self, model):
        return self.limits[self.classify(model)[0]]
