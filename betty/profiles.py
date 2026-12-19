"""Versioned protocol contracts. 5.0 uses the official, authenticated API."""
from copy import deepcopy
from . import config
from .schema import load_schema

PROFILES = {'5.0': 'sc_telemetry_5.0.desc', '4.10': 'sc_telemetry_LIVE_4.10.201.48085.desc'}


def prepare(settings, version):
    if version not in PROFILES:
        raise ValueError('Unknown telemetry profile')
    settings = deepcopy(settings)
    settings['connection']['profile'] = version
    field_map = config.load_field_map()
    if version == '5.0':
        # MISL is a missile warning indicator, not a documented radar-lock detector.
        settings['states']['missile_inbound'] = settings['states']['light_on'][:]
        settings['states']['missile_lock'] = []
        settings['alerts']['lock']['enabled'] = False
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
    else:
        # Keep the original inference opt-in; disabled by default for actual live operation.
        settings['alerts']['lock']['enabled'] = False
        settings['states']['missile_inbound'] = settings['states']['light_on'][:]
    schema = load_schema(config.app_path('schema', PROFILES[version]))
    return settings, field_map, schema
