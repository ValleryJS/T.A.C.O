"""SC Betty - read-only Star Citizen warning-tone / callout app.

Commands (the .bat files run these for you):
    python -m betty run [--silent]           live: listen to the game and call out warnings
    python -m betty record [--minutes N]     save raw frames to recordings\\
    python -m betty replay FILE [--speed 2] [--fast] [--silent]
    python -m betty extract-schema [--exe PATH]   pull the schema out of StarCitizen.exe
    python -m betty show-fields              list every field the schema has
    python -m betty check                    check schema, field map and sound files
    python -m betty test-sounds              play each alert sound once
    python -m betty update-ships             download the official ship sizes (internet)
    python -m betty show-fleet               which class Betty uses for each ship in my_fleet.txt
    python -m betty ui                       the window (what "SC Betty.bat" starts)
"""
import argparse
import logging
import os
import sys
import time

from . import config
from .engine import Engine
from .rules import time_to_impact
from .ships import ShipClasses
from .schema import find_schema_file, load_schema
from .sound import FakePlayer, MixerPlayer, WinsoundPlayer, check_sounds
from .state import GameState

log = logging.getLogger("betty")



def setup_logging():
    os.makedirs(config.app_path("logs"), exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S")
    log.setLevel(logging.INFO)
    handlers = [__import__("logging.handlers",fromlist=["RotatingFileHandler"]).RotatingFileHandler(config.app_path("logs", "sentinel.log"), maxBytes=2_000_000, backupCount=2, encoding="utf-8")]
    if sys.stdout is not None:          # no console when started by the launcher (pythonw)
        handlers.append(logging.StreamHandler(sys.stdout))
    for h in handlers:
        h.setFormatter(fmt)
        log.addHandler(h)


def below_normal_priority():
    """Run at lower priority than the game so we never steal its CPU time."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)   # BELOW_NORMAL_PRIORITY_CLASS
    except Exception:
        pass


def get_schema(settings):
    schema_dir = config.app_path("schema")
    if settings["schema"]["file"] == "auto":
        from .gamefind import ensure_schema
        status, detail = ensure_schema(schema_dir, settings.get("game", {}).get("folder", ""))
        log.info("game check: %s (%s)", status, detail)
    path = find_schema_file(schema_dir, settings["schema"]["file"])
    schema = load_schema(path)
    log.info("schema: %s", os.path.basename(path))
    return schema


def make_state(settings, field_map, schema=None):
    return GameState(field_map,
                     stale_after_s=settings["connection"]["stale_after_seconds"],
                     missing_after_s=settings["engine"]["missing_field_after_seconds"],
                     schema=schema,
                     spike_filter=settings.get("spike_filter"),
                     wing_guns=config.load_ship_classes().get("wing_guns", {}),
                     weapon_names=config.load_weapon_names())


def make_engine(settings, player):
    from .ships import load_ship_db
    db = load_ship_db(config.ship_db_path())
    if db:
        log.info("ship list: %d ships (data/ships.json)", len(db))
    else:
        log.warning("no ship list (data/ships.json) - run Update Ships.bat. Unknown ships = medium")
    ships = ShipClasses(config.load_ship_classes(), settings["ship_classes"], db)
    return Engine(settings, player, ships)


def make_player(settings, silent=False):
    player = _make_player(settings, silent)
    ui = config.load_ui_state()                      # volumes / mutes set in the window
    for name, pct in ui["volumes"].items():
        player.set_volume(name, pct / 100)
    player.set_master(ui["master"] / 100)
    for name in ui["mutes"]:
        player.set_mute(name, True)
    return player


def _make_player(settings, silent=False):
    if silent or not settings["sound"].get("enabled", True):
        return FakePlayer()
    folder = config.app_path(settings["sound"]["folder"])
    missing = check_sounds(folder, settings)
    if missing:
        log.warning("missing sound files (a beep will play instead): %s", ", ".join(missing))
    snd = settings["sound"]
    try:
        return MixerPlayer(folder, config.app_path("cache"),
                           loop_volume=snd.get("loop_volume", 1.0), voice_volume=snd.get("voice_volume", 1.0))
    except Exception as e:
        log.warning("two-layer mixer could not start (%s) - using Windows' one-at-a-time player", e)
        return WinsoundPlayer(folder, config.app_path("cache"))


def connect(settings, schema):
    from .connection import TelemetryConnection
    c = settings["connection"]
    return TelemetryConnection(schema, c["host"], c["port"], c["retry_seconds"]).start()


# ---------------------------------------------------------------- commands
def cmd_run(args, settings, field_map):
    schema = get_schema(settings)
    state = make_state(settings, field_map, schema)
    engine = make_engine(settings, make_player(settings, silent=args.silent))
    conn = connect(settings, schema)
    print("SC Betty is running. Ctrl+C to quit.")
    last_status = 0.0
    try:
        while True:
            item = conn.get(timeout=0.05)
            now = time.time()
            if item:
                state.update(item[1], item[0])
            else:
                state.tick(now)
            engine.tick(state, now)
            if now - last_status >= 2:
                last_status = now
                print(status_line(conn, state, engine, now), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        engine.player.stop()
        conn.stop()
        print("SC Betty stopped.")


def status_line(conn, state, engine, now):
    if conn.status != "CONNECTED":
        return f"WAITING   for the game on {conn.target} (is telemetry switched on? see README)"
    fps = conn.fps(now)
    if fps == 0:
        return "CONNECTED  0 frames/s - spawn your character to start the stream"

    def num(name, unit):
        v = state.get(name)
        return f"{v:.0f}{unit}" if isinstance(v, (int, float)) else "--"
    alerts = ",".join(engine.active_alerts()) or "none"
    mute = " [landing mute]" if engine.muted else ""
    if engine.ground_off:
        mute += f" | ground alerts OFF ({engine.ground_off})"
    ship = f"{engine.ship_model} ({engine.ship_class})" if engine.ship_model else "no ship"
    tti = time_to_impact(state, engine.tti_cfg["min_descent_mps"])
    impact = f" impact {tti:.1f}s" if tti is not None else ""
    return (f"CONNECTED {fps:5.1f} frames/s | {ship} | radar alt {num('radar_altitude', 'm')} "
            f"vs {num('vertical_speed', 'm/s')}{impact} speed {num('speed', 'm/s')} gear {state.get('gear') or '--'} "
            f"| alerts: {alerts}{mute}")


def cmd_record(args, settings, field_map):
    from .recorder import record
    schema = get_schema(settings)
    conn = connect(settings, schema)
    minutes = args.minutes or settings["recorder"]["default_minutes"]
    try:
        record(conn, config.app_path(settings["recorder"]["folder"]), minutes,
               os.path.basename(schema.source))
    finally:
        conn.stop()


def cmd_replay(args, settings, field_map):
    from .replay import replay
    path = args.file or _newest_recording(settings)
    if not path:
        print("No recording given and none found in the recordings folder.")
        return 1
    print(f"Replaying {path}" + ("  (fast, silent)" if args.fast else f"  at {args.speed}x speed"))
    state = make_state(settings, field_map)
    engine = make_engine(settings, make_player(settings, silent=args.silent or args.fast))
    try:
        changes = replay(path, state, engine, speed=args.speed, fast=args.fast)
    except KeyboardInterrupt:
        engine.player.stop()
        print("Replay stopped.")
        return 0
    print(f"Done. {sum(1 for c in changes if c[2])} alert(s) fired.")
    if state.disabled:
        print("Fields that never showed up: " + ", ".join(sorted(state.disabled)))


def _newest_recording(settings):
    import glob
    files = glob.glob(os.path.join(config.app_path(settings["recorder"]["folder"]), "rec_*.jsonl"))
    return max(files, key=os.path.getmtime) if files else None


def cmd_extract(args, settings, field_map):
    from .extract_schema import extract
    from .gamefind import find_exe
    exe = args.exe or find_exe("LIVE", settings.get("game", {}).get("folder", ""))
    if not exe or not os.path.isfile(exe):
        print("Can't find StarCitizen.exe. Give the path with --exe, or set [game] folder in settings.toml.")
        return 1
    print(f"Reading {exe} (file on disk only - the game is not touched). This takes a minute...")
    out, files = extract(exe, config.app_path("schema"))
    for name, f in files.items():
        print(f"  {name}: {len(f.message_type)} messages")
    print(f"Saved -> {out}")
    print("Next: run 'Check Setup.bat' to make sure field_map.toml still matches.")


def cmd_update_ships(args, settings, field_map):
    from .update_ships import URL, download, save
    print(f"Downloading the official ship list from {URL} ...")
    try:
        ships = download()
    except Exception as e:
        print(f"Download failed ({e}). Your current ship list is unchanged.")
        return 1
    out = save(ships, config.ship_db_path())
    print(f"Saved {out['count']} ships -> {config.ship_db_path()} (old list kept as ships.json.bak)")


def cmd_show_fleet(args, settings, field_map):
    """Print the class Betty would use for each ship in my_fleet.txt, and why."""
    from .ships import load_ship_db
    db = load_ship_db(config.ship_db_path())
    ships = ShipClasses(config.load_ship_classes(), settings["ship_classes"], db)
    path = config.app_path("my_fleet.txt")
    if not os.path.isfile(path):
        print(f"No {path} yet. Make it: a text file with one ship per line (normal names, "
              "e.g. F8C Lightning), then run this again.")
        return 1
    with open(path, encoding="utf-8") as f:
        names = [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]
    seen, flagged = set(), []
    lim = settings["ship_classes"]
    print(f"{'SHIP':34s} {'CLASS':7s} {'SINK/PULL':10s} {'MATCHED IN SHIP LIST':38s} WHY")
    for name in names:
        if name.lower() in seen:
            print(f"{name:34s} (listed twice - shown once)")
            continue
        seen.add(name.lower())
        r = ships.explain_name(name)
        secs = f"{lim[r['cls']]['sink_rate_seconds']}s/{lim[r['cls']]['pull_up_seconds']}s"
        if r["no_ground"]:
            secs = "OFF"
        match = r["match"] or "-- NO MATCH --"
        flag = ""
        if r["how"] == "closest":
            flag = "  <- CHECK: closest match, not exact"
            if r["others"]:
                flag += f" (also: {', '.join(r['others'])})"
        if r["how"] is None:
            flag = "  <- NOT IN SHIP LIST"
        if flag:
            flagged.append(name)
        print(f"{name:34s} {r['cls']:7s} {secs:10s} {match:38s} {r['why']}{flag}")
    print()
    print("SINK/PULL = seconds to impact for SINK RATE / PULL UP. OFF = ground alerts off.")
    if flagged:
        print(f"{len(flagged)} to check: " + ", ".join(flagged))
    else:
        print("Every ship matched exactly.")


def cmd_ui(args, settings, field_map):
    from .ui import run
    return run()


def cmd_show_fields(args, settings, field_map):
    schema = get_schema(settings)
    for path, kind in schema.all_paths():
        print(f"{path:60s} {kind}")


def cmd_check(args, settings, field_map):
    ok = True
    schema = get_schema(settings)
    for name, spec in field_map.items():
        good = schema.has_path(spec["path"])
        ok &= good
        print(f"  field {name:15s} {'OK     ' if good else 'MISSING'} {spec['path']}")
    folder = config.app_path(settings["sound"]["folder"])
    for alert, cfg in settings["alerts"].items():
        if not cfg.get("enabled", True):
            print(f"  sound {cfg['sound']:17s} (alert switched off in settings.toml)")
            continue
        there = os.path.isfile(os.path.join(folder, cfg["sound"]))
        print(f"  sound {cfg['sound']:17s} {'OK' if there else 'missing (beep will play)'}")
    names = sorted(set(config.load_weapon_names().values()) | {"weapon", "inop"})
    have = [n for n in names if os.path.isfile(os.path.join(folder, "weapons", n + ".wav"))]
    sizes = [n for n in range(1, 13) if os.path.isfile(os.path.join(folder, "weapons", f"size_{n}.wav"))]
    print(f"  weapon INOP clips: names {len(have)}/{len(names)} "
          f"(missing: {', '.join(n for n in names if n not in have) or 'none'}); "
          f"sizes present: {', '.join(map(str, sizes)) or 'none'}")
    print("All fields found in the schema." if ok else "Some fields are missing - fix field_map.toml.")
    return 0 if ok else 1


def cmd_test_sounds(args, settings, field_map):
    """Play every switched-on alert's sound once, most urgent first, through SC Betty's player."""
    from .sound import wav_seconds
    player = make_player(settings)
    if isinstance(player, FakePlayer):
        print('Sound is switched off in settings.toml ([sound] enabled = false).')
        return 1
    for name in settings['engine']['priority']:
        cfg = settings['alerts'][name]
        if not cfg.get('enabled', True):
            print(f'  {name:13s} (switched off in settings.toml)')
            continue
        path = player._file(cfg['sound'])
        kind = 'loops in flight' if cfg.get('loop') else 'one-shot'
        print(f'  {name:13s} {os.path.basename(path):18s} {wav_seconds(path):4.2f} s  ({kind})', flush=True)
        player.play_once(name, cfg['sound'], 0)
        time.sleep(wav_seconds(path) + 0.5)
    if isinstance(player, MixerPlayer) and settings["alerts"]["chaff"].get("enabled", True):
        print("  LAYER DEMO: missile warning with 'Chaff, flares' on top, as in flight (6 s)", flush=True)
        player.loop("missile", settings["alerts"]["missile"]["sound"], 0)
        time.sleep(0.3)
        for _ in range(settings["alerts"]["chaff"].get("max_plays", 2) or 2):
            player.play_once("chaff", settings["alerts"]["chaff"]["sound"], 0)
            time.sleep(settings["alerts"]["chaff"].get("repeat_seconds", 2))
        time.sleep(1.7)
    player.stop()
    if hasattr(player, "close"):
        player.close()
    print('Done.')


def main(argv=None):
    ap = argparse.ArgumentParser(prog="betty", description="SC Betty - read-only warning tones")
    sub = ap.add_subparsers(dest="cmd")
    rn = sub.add_parser("run")
    rn.add_argument("--silent", action="store_true", help="no sound (testing)")
    r = sub.add_parser("record")
    r.add_argument("--minutes", type=float)
    p = sub.add_parser("replay")
    p.add_argument("file", nargs="?")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--fast", action="store_true")
    p.add_argument("--silent", action="store_true")
    e = sub.add_parser("extract-schema")
    e.add_argument("--exe")
    sub.add_parser("show-fields")
    sub.add_parser("check")
    sub.add_parser("test-sounds")
    sub.add_parser("update-ships")
    sub.add_parser("show-fleet")
    sub.add_parser("ui")
    args = ap.parse_args(argv)
    if args.cmd is None: args.cmd = "ui"
    if args.cmd in ("run", "record", "extract-schema", "update-ships"):
        ap.error("Use the SENTINEL desktop app for live sessions and recording. Legacy commands are retired in this rebuild.")

    setup_logging()
    below_normal_priority()
    settings = config.load_settings()
    field_map = config.load_field_map()
    if args.cmd is None:
        args.silent = False
    commands = {None: cmd_run, "run": cmd_run, "record": cmd_record, "replay": cmd_replay,
                "extract-schema": cmd_extract, "show-fields": cmd_show_fields, "check": cmd_check,
                "test-sounds": cmd_test_sounds, "update-ships": cmd_update_ships,
                "show-fleet": cmd_show_fleet, "ui": cmd_ui}
    return commands[args.cmd](args, settings, field_map) or 0


if __name__ == "__main__":
    sys.exit(main())
