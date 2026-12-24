"""Find the Star Citizen install, its version, and keep the telemetry schema in step with it.

Read-only: looks at files on disk (the RSI Launcher's own log, build_manifest.id). Never touches
the game process.

Where the game is, in order:
  1. settings.toml [game] folder = "..." (the folder that holds LIVE / PTU), if you set it
  2. the RSI Launcher's log (%APPDATA%\\rsilauncher\\logs\\log.log names the install folder)
  3. the usual install folders on every drive
"""
import glob
import json
import logging
import os
import re
import string

log = logging.getLogger("betty")

COMMON = [
    r"Program Files\Roberts Space Industries\StarCitizen",
    r"Roberts Space Industries\StarCitizen",
    r"Games\Roberts Space Industries\StarCitizen",
    r"Star Citizen\Game\StarCitizen",
    r"Games\Star Citizen\Game\StarCitizen",
    r"StarCitizen",
    r"Games\StarCitizen",
]


def _exe(root, channel):
    p = os.path.join(root, channel, "Bin64", "StarCitizen.exe")
    return p if os.path.isfile(p) else None


def _from_launcher_log():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    roots = []
    for name in ("log.log", "log.old.log"):
        p = os.path.join(appdata, "rsilauncher", "logs", name)
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        for m in re.finditer(r"([A-Za-z]:(?:\\\\|\\)[^\"\n,()]*?StarCitizen)(?:\\\\|\\)(?:LIVE|PTU|EPTU|TECH-PREVIEW)", text):
            root = m.group(1).replace("\\\\", "\\")
            if root not in roots:
                roots.append(root)
    return roots


def candidate_roots(setting=""):
    roots = []
    if setting:
        roots.append(setting)
    roots += _from_launcher_log()
    for d in string.ascii_uppercase:
        drive = f"{d}:\\"
        if not os.path.isdir(drive):
            continue
        roots += [os.path.join(drive, c) for c in COMMON]
    seen, out = set(), []
    for r in roots:
        k = os.path.normcase(os.path.normpath(r))
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def find_exe(channel="LIVE", setting=""):
    """Path of StarCitizen.exe for LIVE (or PTU), or None."""
    for root in candidate_roots(setting):
        exe = _exe(root, channel)
        if exe:
            return exe
    return None


def game_version(exe):
    manifest = os.path.join(os.path.dirname(os.path.dirname(exe)), "build_manifest.id")
    try:
        with open(manifest, encoding="utf-8") as f:
            return json.load(f)["Data"]["Version"]
    except Exception:
        return None


def schema_for(schema_dir, channel, version):
    p = os.path.join(schema_dir, f"sc_telemetry_{channel}_{version}.desc")
    return p if os.path.isfile(p) else None


def ensure_schema(schema_dir, setting="", channel="LIVE"):
    """Make sure schema/ has the schema of the installed game version.
    Returns (status, detail): 'ok' (already there), 'extracted' (made it now),
    'no-game' (game not found: keep using what's there), 'failed' (extract failed)."""
    exe = find_exe(channel, setting)
    if not exe:
        return "no-game", "Star Citizen not found - using the schema that came with SC Betty"
    version = game_version(exe) or "unknown-version"
    if schema_for(schema_dir, channel, version):
        return "ok", f"{channel} {version}"
    try:
        from .extract_schema import extract
        log.info("new game version %s %s - reading its telemetry schema from %s", channel, version, exe)
        out, _ = extract(exe, schema_dir)
        os.utime(out)                    # newest = the one 'auto' picks
        return "extracted", f"{channel} {version}"
    except Exception as e:
        return "failed", f"could not read the schema from {exe}: {e}"


def installed_schemas(schema_dir):
    return sorted(glob.glob(os.path.join(schema_dir, "*.desc")), key=os.path.getmtime)
