"""Experimental 5.0 major annunciator cautions, never inferred from missing data."""
from .rules import Result, OFF

FAULTS = {
    'power_fault': ('power_light','pwr'), 'cooling_fault': ('cool_light','cool'),
    'radar_fault': ('radar_light','radr'), 'shield_fault': ('shield_light','shld'),
    'weapon_fault': ('weapon_light','wpn'), 'quantum_fault': ('qdrv_light','qdrv'),
}


def fault_rule(name, field):
    def rule(state,cfg,states):
        if state.get('locomotion') != 'SEATED' or state.get('vehicle_type') != 'SPACESHIP': return OFF
        if name=='quantum_fault' and state.get('quantum_state')=='TRAVELING': return OFF
        active=state.get(field) in ('MAJOR_ON','MAJOR_FLASHING')
        return Result(active,approximate=active)
    return rule


def add(settings, fields, experimental):
    from .rules import RULES
    priority=settings['engine']['priority']
    # Existing critical flight and missile alerts keep precedence.
    index=priority.index('weapon_inop')
    for name,(field,wire) in FAULTS.items():
        if field not in fields:
            fields[field]={'path':'vehicle.state.annunciators.'+wire,'strip_prefix':'ANNUNCIATOR_STATE_','optional':True}
        RULES[name]=(fault_rule(name,field),[[field,'locomotion','vehicle_type']])
        settings['alerts'][name]={'sound':f'sentinel/{name}.wav','enabled':bool(experimental),
            'confirm_seconds':2.0,'repeat_seconds':12.0,'cooldown_seconds':12.0,'stop_on_clear':True,
            'experimental':True}
        if name not in priority:
            priority.insert(index,name);index+=1
