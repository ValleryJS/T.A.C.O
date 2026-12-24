"""The alert engine: runs every rule, then applies the global rules.

Global rules (all numbers in settings.toml):
  1. Confirmation - a condition must hold for confirm_seconds before it sounds.
     It must be gone for clear_seconds before it counts as cleared.
  2. Landing mute - ground alerts are silent while gear is down and speed is low.
  3. Cooldown / repeat / max_plays - one-shot callouts don't spam.
  4. Priority + two sound layers - the most urgent LOOP plays in the background, and the
     most urgent CALLOUT talks on top of it. Never two loops or two voices at once.
"""
import logging

from .rules import RULES, rule_available

log = logging.getLogger("betty")


class AlertTrack:
    """What the engine remembers about one alert."""

    def __init__(self, name, cfg):
        self.name = name
        self.cfg = cfg
        self.true_since = None     # when the raw condition became true
        self.false_since = None    # when it became false (while confirmed)
        self.confirmed = False     # passed the confirmation delay
        self.approximate = False
        self.last_played = None    # time of last play (one-shots)
        self.plays = 0             # callouts made in this episode (for max_plays)
        self.last_true = None      # last time the raw condition was true (for quiet_seconds)
        self.quiet_before = float("inf")  # how long it had been quiet when this episode began
        self.available = True
        self.result = None         # the rule's last result (may carry its own clips)


class Engine:
    def __init__(self, settings, player, ships=None):
        self.settings = settings
        self.ships = ships         # ShipClasses (ships.py); None = always the default class
        self.ship_model = None
        self.ship_class = settings["ship_classes"]["default"]
        self.tti_cfg = settings["time_to_impact"]
        self.ground_alerts = set(settings.get("ground_alerts", {}).get("alerts", []))
        self.ground_off = None     # why ground alerts are off right now (None = they're on)
        self.player = player
        eng = settings["engine"]
        self.confirm_s = eng["confirm_seconds"]
        self.clear_s = eng["clear_seconds"]
        alerts = settings["alerts"]
        # Alerts with enabled = false in settings.toml are left out completely (no sound, no beep).
        self.disabled_in_settings = [n for n in eng["priority"] if not alerts[n].get("enabled", True)]
        self.priority = [n for n in eng["priority"] if alerts[n].get("enabled", True)]
        if self.disabled_in_settings:
            log.info("switched off in settings.toml: %s", ", ".join(self.disabled_in_settings))
        self.states = settings["states"]
        self.mute_cfg = settings["landing_mute"]
        self.tracks = {name: AlertTrack(name, settings["alerts"][name]) for name in self.priority}
        self.muted = False
        self._availability_source = None
        self._availability_revision = None
        self.on_change = None      # optional callback(name, confirmed, approximate, t)

    # ------------------------------------------------------------------ main step
    def tick(self, state, now):
        """Run once per frame (and also when no frames arrive). `now` = seconds."""
        self.muted = self._landing_mute(state)
        ground = set(self.mute_cfg["ground_alerts"])
        limits = self._ship_limits(state)
        self.ground_off = self._ground_off_reason(state)

        revision = getattr(state, "availability_revision", None)
        # GameState changes this revision only when a field is disabled or returns.
        # Custom state implementations without a revision retain per-tick checks.
        if revision is None or self._availability_source is not state or revision != self._availability_revision:
            for track in self.tracks.values():
                self._update_availability(track, state)
            self._availability_source, self._availability_revision = state, revision

        for name, track in self.tracks.items():
            func = RULES[name][0]
            cfg = track.cfg
            if f"{name}_seconds" in limits:
                # seconds-to-impact alerts: add this ship's number + the shared settings
                # shared [time_to_impact] values first, so an alert's own setting wins
                cfg = {**self.tti_cfg, **cfg, "seconds": limits[f"{name}_seconds"],
                       "braking_mps2": limits.get("braking_mps2")}
            result = func(state, cfg, self.states) if track.available else None
            raw = bool(result and result.active)
            if self.muted and name in ground:
                raw = False
            if self.ground_off and name in self.ground_alerts:
                raw = False
            self._confirm(track, raw, result, now)

        self._choose_sound(now)

    def active_alerts(self):
        """Confirmed warnings, most urgent first (not persistent status confirmations)."""
        return [n for n in self.priority if self.tracks[n].confirmed
                and not self.tracks[n].cfg.get("status_only")]

    # ------------------------------------------------------------------ helpers
    def _ship_limits(self, state):
        """The seconds-to-impact numbers for the ship we're in now."""
        model = state.get("ship_model")
        self.ship_model = model or None
        if self.ships is not None:
            self.ship_class = self.ships.classify(model)[0]
        else:
            self.ship_class = self.settings["ship_classes"]["default"]
        return self.settings["ship_classes"][self.ship_class]

    def _update_availability(self, track, state):
        ok = rule_available(track.name, state)
        if ok != track.available:
            track.available = ok
            if ok:
                log.info("alert '%s' is available again", track.name)
            else:
                log.warning("alert '%s' DISABLED - a field it needs is missing", track.name)

    def _ground_off_reason(self, state):
        """Why sink rate / pull up / too low gear / terrain are off right now, or None."""
        loc = state.get("locomotion")
        if loc in ("ON_FOOT", "EVA"):
            return "on foot" if loc == "ON_FOOT" else "EVA"
        role = state.get("crew_role")
        # UNSPECIFIED must count as "could be the pilot": in the Idris-P's PILOT seat the game
        # reports seat "Seat_CoPilot" and role UNSPECIFIED (Arena Commander, 2026-11-28).
        # Only an explicit GUNNER / CREW role switches the ground alerts off.
        if loc == "SEATED" and role not in (None, "PILOT", "UNSPECIFIED"):
            return f"not the pilot ({role.lower()})"
        if not state.has("vehicle"):
            return "no ship data"
        vtype = state.get("vehicle_type")
        if vtype in ("GROUND", "GRAVLEV", "BOAT"):
            return {"GROUND": "ground vehicle", "GRAVLEV": "hover vehicle", "BOAT": "boat"}[vtype]
        if self.ships is not None and self.ship_model:
            info = self.ships.info(self.ship_model)
            if info["no_ground_alerts"]:
                return "hover bike (ship_classes.toml)"
            if info["ground_vehicle"]:
                return f"ground vehicle (ship list: {info['matched']})"
        if not state.has("vehicle.state.flight"):
            return "no flight frame"
        return None

    def _landing_mute(self, state):
        cfg = self.mute_cfg
        if not cfg.get("enabled", True):
            return False
        if cfg.get("also_when_landed") and state.get("is_landed") is True:
            return True
        gear = state.get("gear")
        speed = state.get("speed")
        return (gear is not None and gear in cfg["gear_down_states"]
                and speed is not None and speed < cfg["speed_below_mps"])

    def _confirm(self, track, raw, result, now):
        confirm_s = track.cfg.get("confirm_seconds", self.confirm_s)
        if raw:
            track.false_since = None
            if track.true_since is None:
                track.true_since = now
                # quiet_seconds: how long since this condition was last true at all
                if track.last_true is not None:
                    track.quiet_before = now - track.last_true
            track.last_true = now
            track.result = result
            track.approximate = bool(result and result.approximate)
            if not track.confirmed and now - track.true_since >= confirm_s:
                track.confirmed = True
                self._changed(track, now)
        else:
            track.true_since = None
            if track.confirmed:
                if track.false_since is None:
                    track.false_since = now
                if now - track.false_since >= self.clear_s:
                    track.confirmed = False
                    track.false_since = None
                    track.plays = 0            # next episode counts from zero again
                    if track.cfg.get("stop_on_clear"):
                        track.last_played = None  # new critical episode must warn immediately
                    self._changed(track, now)

    def _changed(self, track, now):
        if self.on_change:
            self.on_change(track.name, track.confirmed, track.approximate, now)
        else:
            word = "ON " if track.confirmed else "off"
            extra = " (APPROXIMATE)" if track.approximate and track.confirmed else ""
            log.info("ALERT %s %s%s", word, track.name, extra)

    def _wants_sound(self, track, now):
        """Does this confirmed one-shot alert want to speak right now?"""
        if track.cfg.get("stop_on_clear") and track.true_since is None:
            return False  # do not start a fresh urgent callout during recovery debounce
        window = track.cfg.get("play_within_seconds")
        if window is not None and (track.true_since is None or now - track.true_since > window):
            return False  # an old status confirmation must not play late
        quiet = track.cfg.get("quiet_seconds", 0)
        if quiet:
            # Speak once, and only if it had been quiet this long before (every new true
            # restarts the quiet clock). "Under attack" = first hit after 3 minutes of no hits.
            return track.plays == 0 and track.quiet_before >= quiet
        limit = track.cfg.get("max_plays", 0)
        if limit and track.plays >= limit:
            return False                 # said it enough times this episode
        if track.last_played is None:
            return True
        since = now - track.last_played
        repeat = track.cfg.get("repeat_seconds", 0)
        override = track.result.repeat_seconds if track.result else None
        # Never turn a user-configured one-shot into a repeater.
        if repeat > 0 and override is not None:
            repeat = min(repeat, override)
        if since < track.cfg.get("cooldown_seconds", 0):
            return False
        if repeat <= 0:
            # once per episode: only again if it cleared in between (see _choose_sound)
            return False
        return since >= repeat

    def _choose_sound(self, now):
        """Two layers: the background loop (missile / lock) and the voice on top."""
        p = self.player
        # A cleared one-shot may speak again next episode (cooldown still applies).
        for t in self.tracks.values():
            if not t.confirmed and t.true_since is None and t.cfg.get("repeat_seconds", 0) <= 0:
                if t.last_played is not None and now - t.last_played >= t.cfg.get("cooldown_seconds", 0):
                    t.last_played = None

        # Background layer: the most urgent confirmed looping alert.
        loops = [n for n in self.priority if self.tracks[n].confirmed and self.tracks[n].cfg.get("loop") and p.gain(n) > 0]
        want_loop = loops[0] if loops else None
        if want_loop != p.loop_name:
            if want_loop is None:
                p.stop_loop()
            else:
                p.loop(want_loop, self.tracks[want_loop].cfg["sound"], now)

        # A critical warning owns its redundant lower-level callouts throughout
        # the episode, not just during a clip. A muted critical alert must not
        # suppress an audible lower-level warning.
        suppressed = {other for n, t in self.tracks.items()
                      if t.confirmed and t.true_since is not None and p.gain(n) > 0
                      for other in t.cfg.get("suppresses", [])}
        current = self.tracks.get(p.voice_name)
        if current and p.voice_busy(now) and (p.gain(p.voice_name)<=0 or (current.cfg.get("stop_on_clear") and not current.confirmed)):
            p.stop_voice()

        # Voice layer: the most urgent one-shot that wants to speak.
        wanting = [n for n in self.priority
                   if n not in suppressed and self.tracks[n].confirmed and not self.tracks[n].cfg.get("loop")
                   and p.gain(n) > 0 and self._wants_sound(self.tracks[n], now)]
        if wanting:
            top = wanting[0]
            rank = self.priority.index
            # Don't cut off a callout that is still talking, unless the new one is more urgent.
            busy = p.voice_busy(now) and p.voice_name in self.tracks and p.gain(p.voice_name) > 0
            if not (busy and rank(p.voice_name) <= rank(top)):
                track = self.tracks[top]
                res = track.result
                p.play_once(top, (res.sounds if res is not None and res.sounds else track.cfg["sound"]), now)
                track.last_played = now
                track.plays += 1
                if res is not None and res.on_played:
                    res.on_played()
        p.update(now)
