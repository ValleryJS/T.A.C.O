"""Read settings.toml and field_map.toml (TOML = a simple settings-file format, built into Python 3.11)."""
import json
import os
import sys
import tomllib

if getattr(sys, "frozen", False):          # SC Betty.exe: settings, sounds etc. sit next to the exe
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def load_toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_settings(path=None):
    s = load_toml(path or os.path.join(APP_DIR, "settings.toml"))
    host = s["connection"]["host"]
    if host not in LOCAL_HOSTS:
        # SC Betty only ever talks to this PC. Refuse anything else.
        raise ValueError(f"settings.toml: host must be 127.0.0.1 (this PC), not {host!r}")
    return s


def load_field_map(path=None):
    return load_toml(path or os.path.join(APP_DIR, "field_map.toml"))["fields"]


def load_ship_classes(path=None):
    return load_toml(path or os.path.join(APP_DIR, "ship_classes.toml"))


def load_weapon_names(path=None):
    p = path or os.path.join(APP_DIR, "weapon_names.toml")
    return load_toml(p).get("names", {}) if os.path.isfile(p) else {}


def ship_db_path():
    return os.path.join(APP_DIR, "data", "ships.json")


def ui_state_path():
    return os.path.join(APP_DIR, "ui_state.json")


def load_ui_state():
    """Volumes (alert -> %) and mutes set in the window. Missing file = all 100 %, none muted."""
    try:
        with open(ui_state_path(), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    return {"volumes": dict(s.get("volumes", {})), "mutes": list(s.get("mutes", [])),
            "master": s.get("master", 100)}


def save_ui_state(state):
    tmp = ui_state_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, ui_state_path())


def app_path(*parts):
    return os.path.join(APP_DIR, *parts)
