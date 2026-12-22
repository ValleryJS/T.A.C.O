"""Opt-in, bounded Phase 0 jump-point observation from decoded 5.0 frames.

This is evidence collection, not a jump detector. Do not retain raw frames or
infer a target from the current location. Only explicit export writes a report.
"""
import json
import time

from .intel import GAME_STATES, QUANTUM_STATES, clean, enum_state, obj, positive
from .version import VERSION

MAX_SECONDS = 45 * 60
MAX_ENTRIES = 2048
SAMPLE_SECONDS = 5
MAX_SHARDS = 64
ANNUNCIATORS = ('UNSPECIFIED', 'NOMINAL', 'OFF', 'MINOR_FLASHING', 'MINOR_ON',
                'MAJOR_FLASHING', 'MAJOR_ON')
MASTER_MODES = ('UNSPECIFIED', 'NAVIGATION', 'SCM', 'STEALTH')
EVENT_TYPES = ('UNSPECIFIED', 'ACTOR_SPAWN', 'ACTOR_DEAD', 'ACTOR_ENTER_SEAT',
               'ACTOR_LEAVE_SEAT', 'ACTOR_RESPAWN', 'ACTOR_DOWNED')
TRANSPORT_STATES = ('WAITING', 'CONNECTING', 'CONNECTED', 'AUTH REQUIRED',
                    'INCOMPATIBLE', 'ERROR', 'STOPPED')


def enum_field(mapping, field, prefix, known):
    if field not in mapping:
        return None
    return enum_state(mapping[field], prefix, known) or 'UNRECOGNIZED'


def location(value):
    if not isinstance(value, dict):
        return None
    # The official LocationName fields are necessary to verify public gate IDs.
    return {'id': clean(value.get('id'), 256), 'display_name': clean(value.get('display_name'), 160)}


def progress_key(value, ratio=False):
    if value is None:
        return 'absent'
    if value == 0:
        return 'zero'
    if ratio and value == 1:
        return 'complete'
    return 'positive'


def number(value, maximum=None):
    n = positive(value)
    if n is None or (maximum is not None and n > maximum):
        return None
    return n


class JumpCapture:
    def __init__(self):
        self.active = False
        self.started = None
        self.ended = None
        self.reason = ''
        self.entries = []
        self.frames = 0
        self._aliases = {}
        self._last_key = None
        self._last_sample = None
        self._last_transport = None

    def start(self, now=None):
        if self.active:
            return
        self.__init__()
        self.started = time.monotonic() if now is None else now
        self.active = True

    def elapsed(self, now=None):
        if self.started is None:
            return 0
        end = self.ended if self.ended is not None else (time.monotonic() if now is None else now)
        return max(0, end - self.started)

    def stop(self, reason='user stopped', now=None):
        if self.active:
            self.ended = time.monotonic() if now is None else now
            self.reason = reason
            self.active = False
            # Actual shard IDs are needed only to compare within this capture.
            self._aliases.clear()

    def _ready(self, now):
        if self.active and self.elapsed(now) >= MAX_SECONDS:
            self.stop('time limit reached', now)
        return self.active

    def _append(self, entry, now):
        self.entries.append({'elapsed_s': round(self.elapsed(now), 3),
                             'frames_observed': self.frames, **entry})
        if len(self.entries) >= MAX_ENTRIES:
            self.stop('entry limit reached', now)

    def transport(self, status, fresh, now=None):
        """Record connection and freshness changes even when no frames arrive."""
        now = time.monotonic() if now is None else now
        if not self._ready(now):
            return
        state = (status if status in TRANSPORT_STATES else 'UNKNOWN', bool(fresh))
        if state != self._last_transport:
            self._append({'kind': 'transport', 'connection': state[0],
                          'recent_frame': state[1]}, now)
            if not state[1] or state[0] != 'CONNECTED':
                self._last_key = None
            self._last_transport = state

    def observe(self, frame, gap=False, now=None):
        """Observe every fresh decoded frame, even when game.state is LOADING."""
        now = time.monotonic() if now is None else now
        if not self._ready(now):
            return
        game = obj(frame.get('game'))
        debug = obj(game.get('debug'))
        sid = debug.get('shard_id')
        alias = None
        if isinstance(sid, str) and sid and len(sid) <= 256:
            if sid not in self._aliases:
                if len(self._aliases) >= MAX_SHARDS:
                    self.stop('shard limit reached', now)
                    return
                self._aliases[sid] = f'shard-{len(self._aliases)+1}'
            alias = self._aliases[sid]
        actor = obj(obj(frame.get('actor')).get('state'))
        loc = obj(actor.get('location'))
        hierarchy = loc.get('hierarchy')
        vehicle = obj(obj(frame.get('vehicle')).get('state'))
        travel = vehicle.get('quantum_travel')
        master = obj(vehicle.get('master_mode'))
        quantum = None
        if isinstance(travel, dict):
            quantum = {
                'state': enum_field(travel, 'state', 'QUANTUM_TRAVEL_STATE_', QUANTUM_STATES),
                'destination': location(travel.get('destination')),
                'spool_ratio': number(travel.get('spool_ratio'), 1),
                'calibration_ratio': number(travel.get('calibration_ratio'), 1),
                'eta_seconds': number(travel.get('eta_seconds')),
                'remaining_distance_m': number(travel.get('remaining_distance_m')),
            }
        events = obj(frame.get('events')).get('events')
        types = []
        if isinstance(events, list):
            types = list(dict.fromkeys(x for event in events[:32] if (x := enum_field(
                obj(event), 'type', 'GAME_EVENT_TYPE_', EVENT_TYPES)) is not None))
        fields = {
            'game_state': enum_field(game, 'state', 'GAME_STATE_', GAME_STATES),
            'shard_alias': alias,
            'shard_name_present': bool(clean(debug.get('shard_name'))),
            'debug_present': isinstance(game.get('debug'), dict),
            'location_hierarchy': [location(item) for item in hierarchy[:12]] if isinstance(hierarchy, list) else None,
            'vehicle_present': isinstance(obj(frame.get('vehicle')).get('state'), dict),
            'quantum_travel': quantum,
            'qdrv': enum_field(obj(vehicle.get('annunciators')), 'qdrv', 'ANNUNCIATOR_STATE_', ANNUNCIATORS),
            'master_mode': enum_field(master, 'mode', 'VEHICLE_MASTER_MODE_', MASTER_MODES),
            'master_mode_spooled': master.get('spooled') if type(master.get('spooled')) is bool else None,
            'event_types': types,
        }
        self.frames += 1
        # Always record identifier, enum and presence changes. Continuous numeric
        # progress is sampled every five seconds and at zero/complete transitions.
        # This retains brief spool start/end signals without recording every frame.
        key = dict(fields)
        if quantum is not None:
            key['quantum_travel'] = {k: progress_key(v, k.endswith('_ratio')) if k in (
                'spool_ratio', 'calibration_ratio', 'eta_seconds', 'remaining_distance_m') else v
                for k, v in quantum.items()}
        changed = key != self._last_key
        if gap or changed or types or self._last_sample is None or now-self._last_sample >= SAMPLE_SECONDS:
            self._last_key = key
            self._last_sample = now
            self._append({'kind': 'telemetry', 'reason': 'after frame gap' if gap else
                          'change' if changed or types else 'periodic', **fields}, now)

    def report_text(self):
        if self.active or self.started is None:
            raise ValueError('Stop the jump capture before exporting.')
        return json.dumps({
            'format': 'sentinel-jump-point-observation-v1',
            'app_version': VERSION,
            'profile': '5.0',
            'duration_s': round(self.elapsed(), 3),
            'frames_observed': self.frames,
            'stop_reason': self.reason,
            'notes': [
                'Explicitly selected decoded fields only; not a confirmed jump detector.',
                'Shard aliases are meaningful only within this report; null means ID not supplied or invalid.',
                'Location hierarchy is current location, not the inferred destination.',
                'Null means not supplied or invalid. Numeric progress is sampled every 5 seconds and on state, presence or endpoint transitions.',
                'Elapsed times are local monotonic offsets, not game or wall-clock timestamps.',
            ],
            'timeline': self.entries,
        }, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
