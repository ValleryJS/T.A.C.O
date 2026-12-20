"""Versioned protocol contracts. 5.0 uses the official, authenticated API."""
from copy import deepcopy
from . import config
from .schema import load_schema

PROFILES = {'5.0': 'sc_telemetry_5.0.desc', '4.10': 'sc_telemetry_LIVE_4.10.201.48085.desc'}


def prepare(settings, version, experimental=False):
    if version not in PROFILES:
        raise ValueError('Unknown telemetry profile')
    settings = deepcopy(settings)
    settings['connection']['profile'] = version
    field_map = config.load_field_map()
    # Both schemas expose the same MISL severity enum, not independent lock and
    # launch events. Player flight testing confirmed MAJOR_ON for lock and
    # MAJOR_FLASHING for an active missile. Minor states remain provisional.
    # Combined mode restores the conservative all-active missile annunciation.
    states = settings['states']
    mode = states.get('missile_mode', 'severity_split')
    if mode == 'combined':
        states['missile_inbound'] = states['light_on'][:]
        states['missile_lock'] = []
        settings['alerts']['lock']['enabled'] = False
    elif mode == 'severity_split':
        lock_states = set(states['missile_lock'])
        inbound_states = set(states['missile_inbound'])
        active = set(states['light_on'])
        # Migrate the exact v0.1.3 default in memory, even if a user retains their
        # old settings.toml. Do not overwrite any custom nondefault mapping.
        if lock_states == {'MINOR_ON', 'MINOR_FLASHING'} and inbound_states == {'MAJOR_ON', 'MAJOR_FLASHING'}:
            states['missile_lock'] = ['MINOR_ON', 'MAJOR_ON']
            states['missile_inbound'] = ['MINOR_FLASHING', 'MAJOR_FLASHING']
            lock_states = set(states['missile_lock'])
            inbound_states = set(states['missile_inbound'])
        if (not lock_states or not inbound_states or lock_states & inbound_states
                or lock_states | inbound_states != active):
            raise ValueError('MISL split must assign each active state to exactly one warning')
    else:
        raise ValueError('Unknown missile_mode: choose severity_split or combined')
    states['missile_mode'] = mode
    if version == '5.0':
        # Optional proto3 fields omitted by CIG are unknown, not zero.
        for name in ('altitude', 'quantum_fuel', 'gear', 'vtol', 'transformation'):
            field_map[name].pop('default', None)
            field_map[name]['optional'] = True
        extras = {
            'ship_name': ('vehicle.state.name', None),
            'shield_level': ('vehicle.state.shields.level', 0.0),
            'hull_health': ('vehicle.state.health', None),
            'master_mode': ('vehicle.state.master_mode.mode', None),
            'quantum_state': ('vehicle.state.quantum_travel.state', None),
            'oxygen_current': ('actor.vitals.oxygen.current', 0.0),
            'oxygen_max': ('actor.vitals.oxygen.max', 0.0),
            'health_current': ('actor.vitals.health.current', 0.0),
            'health_max': ('actor.vitals.health.max', 0.0),
            'game_state': ('game.state', None),
        }
        for name, (path, default) in extras.items():
            field_map[name] = {'path': path, 'optional': True}
            if default is not None:
                field_map[name]['default'] = default
        field_map['quantum_state']['strip_prefix'] = 'QUANTUM_TRAVEL_STATE_'
        field_map['master_mode']['strip_prefix'] = 'VEHICLE_MASTER_MODE_'
        # The alert pack has no matched voice recordings for these systems; use distinct original tones.
        for name, file, threshold, repeat in [('hull_critical','hull_critical.wav',0.15,8), ('shield_critical','shield_critical.wav',0.1,10), ('oxygen_critical','oxygen_critical.wav',0.15,8), ('health_critical','health_critical.wav',0.15,10)]:
            settings['alerts'][name] = {'sound': 'sentinel/'+file, 'below_ratio': threshold, 'repeat_seconds': repeat, 'cooldown_seconds': repeat, 'confirm_seconds': 1.0, 'enabled': True}
        p = settings['engine']['priority']
        p[4:4] = ['hull_critical','oxygen_critical','health_critical','shield_critical']
        from .malfunctions import add
        add(settings, field_map, experimental)
    schema = load_schema(config.app_path('schema', PROFILES[version]))
    return settings, field_map, schema
