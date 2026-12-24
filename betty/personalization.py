"""Local audio buses and explicit vehicle/seat overrides. Never changes rule thresholds."""
from .alerting import CUE_PREFIX
from .intel import obj, enum_state

BUSES = {'voice':'Betty warnings', 'lock':'Radar lock', 'missile':'Incoming missile',
         'tones':'Electronic system warnings', 'advisory':'Betty status / advisories',
         'cues':'Supplemental tones'}
ROLES = ('Any seat','Pilot','Driver','Gunner','Crew','Unknown seat')
STATUS = {'pilot_online','decoupled','coupled','touchdown','takeoff','gear_up','gear_down',
          'atmo_enter','atmo_leave','quantum_on','quantum_jump','quantum_complete','quantum_off',
          'systems','vtol_on','vtol_off','wings_out','wings_in','boost_ready'}
TONES = {'pilot_online','hull_critical','shield_critical','oxygen_critical','health_critical',
         'power_fault','cooling_fault','radar_fault','shield_fault','weapon_fault','quantum_fault'}


def bus(name):
    name=(name or '').removeprefix('preview_')
    if name.startswith(CUE_PREFIX):return 'cues'
    if name in ('lock','missile'):return name
    if name in TONES:return 'tones'
    if name in STATUS:return 'advisory'
    return 'voice'


def clean_gains(raw):
    raw=raw if isinstance(raw,dict) else {}
    return {k:raw[k] if type(raw.get(k)) is int and 0<=raw[k]<=100 else 100 for k in BUSES}


def clean_profiles(raw):
    rows=[]
    if not isinstance(raw,list):return rows
    seen=set()
    for p in raw[:64]:
        if not isinstance(p,dict):continue
        model=p.get('model','');role=p.get('role')
        if not isinstance(model,str) or len(model)>90 or any(ord(c)<32 for c in model) or role not in ROLES:continue
        model=model.strip().casefold();key=(model,role)
        if key in seen:continue
        seen.add(key);rows.append({'model':model,'role':role,'gains':clean_gains(p.get('gains'))})
    return rows


def context(frame,pilot):
    """Only explicit seated model and crew role; no guess based on seat-name strings."""
    if not pilot.seated or not pilot.model:return ('','Any seat')
    role=enum_state(obj(obj(frame.get('actor')).get('state')).get('crew_role'),
                    'ACTOR_CREW_ROLE_',('UNSPECIFIED','PILOT','GUNNER','CREW'))
    role={'PILOT':'Driver' if pilot.kind in ('GROUND','GRAVLEV','BOAT') else 'Pilot',
          'GUNNER':'Gunner','CREW':'Crew'}.get(role,'Unknown seat')
    return pilot.model.casefold(),role


def resolve(rows,model,role):
    # Most specific wins; no multiplication of multiple profile overrides.
    keys=((model,role),(model,'Any seat'),('',role))
    for key in keys:
        for p in rows:
            if key==(p['model'],p['role']):return p
    return None
