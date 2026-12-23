"""Presentation-only, ephemeral player/vehicle fields. No recorder or network use."""
from dataclasses import dataclass
from .intel import obj, clean, positive, enum_state, GAME_STATES
from .vehicle_identity import new_ground_vehicle, reported_identity

TYPES=('UNSPECIFIED','SPACESHIP','GROUND','GRAVLEV','BOAT')


def gauge(v):
    v=obj(v)
    current,maximum=positive(v.get('current')),positive(v.get('max'))
    if current is None or maximum is None or maximum<=0 or current>maximum:
        return None
    return current/maximum


@dataclass(frozen=True)
class Pilot:
    name:str=''
    health:float|None=None
    food:float|None=None
    water:float|None=None
    oxygen:float|None=None
    heart:float|None=None
    vehicle:str=''
    model:str=''
    kind:str=''
    manufacturer:str=''
    seated:bool=False


def snapshot(frame):
    state=enum_state(obj(frame.get('game')).get('state'),'GAME_STATE_',GAME_STATES)
    if state in ('LOADING','FRONT_END'):return Pilot()
    actor=obj(frame.get('actor'));a=obj(actor.get('state'));vitals=obj(actor.get('vitals'))
    vehicle=obj(obj(frame.get('vehicle')).get('state'))
    heart=positive(vitals.get('heart_rate'))
    model=reported_identity(clean(vehicle.get('class_name'),90))
    name=reported_identity(clean(vehicle.get('name'),90))
    kind=enum_state(vehicle.get('type'),'VEHICLE_TYPE_',TYPES)
    canonical=new_ground_vehicle(model,name)
    if canonical:
        name=canonical
        if kind in ('','UNSPECIFIED'):kind='GROUND'  # verified public vehicle category, display only
    locomotion=enum_state(a.get('locomotion'),'ACTOR_LOCOMOTION_STATE_',('UNSPECIFIED','ON_FOOT','EVA','SEATED'))
    role=enum_state(a.get('crew_role'),'ACTOR_CREW_ROLE_',('UNSPECIFIED','PILOT','GUNNER','CREW'))
    seated=locomotion=='SEATED' or (locomotion not in ('ON_FOOT','EVA') and role in ('PILOT','GUNNER','CREW'))
    return Pilot(clean(a.get('player_name'),80),gauge(vitals.get('health')),gauge(vitals.get('hunger')),
                 gauge(vitals.get('thirst')),gauge(vitals.get('oxygen')),heart if heart and heart<=400 else None,
                 name,model,kind,clean(vehicle.get('manufacturer'),60),seated)


def vehicle_diagnostics(frame):
    """Minimal local troubleshooting view, never persisted or uploaded."""
    actor=obj(obj(frame.get('actor')).get('state'))
    vehicle=obj(obj(frame.get('vehicle')).get('state'))
    def state(value,limit=90):
        return clean(value,limit) if isinstance(value,str) else value if type(value) is int else ''
    return {
        'vehicle_section_present':'vehicle' in frame,
        'vehicle_state_present':bool(vehicle),
        'class_name':clean(vehicle.get('class_name'),90),
        'display_name_present':bool(reported_identity(clean(vehicle.get('name'),90))),
        'vehicle_type':state(vehicle.get('type')),
        'locomotion':state(actor.get('locomotion')),
        'crew_role':state(actor.get('crew_role')),
        'seat_name':clean(actor.get('seat_name'),90),
    }
