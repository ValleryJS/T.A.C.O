"""Presentation-only, ephemeral player/vehicle fields. No recorder or network use."""
from dataclasses import dataclass
from .intel import obj, clean, positive, enum_state, GAME_STATES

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


def snapshot(frame):
    state=enum_state(obj(frame.get('game')).get('state'),'GAME_STATE_',GAME_STATES)
    if state in ('LOADING','FRONT_END'):return Pilot()
    actor=obj(frame.get('actor'));a=obj(actor.get('state'));vitals=obj(actor.get('vitals'))
    vehicle=obj(obj(frame.get('vehicle')).get('state'))
    heart=positive(vitals.get('heart_rate'))
    return Pilot(clean(a.get('player_name'),80),gauge(vitals.get('health')),gauge(vitals.get('hunger')),
                 gauge(vitals.get('thirst')),gauge(vitals.get('oxygen')),heart if heart and heart<=400 else None,
                 clean(vehicle.get('name'),90),clean(vehicle.get('class_name'),90),
                 enum_state(vehicle.get('type'),'VEHICLE_TYPE_',TYPES),clean(vehicle.get('manufacturer'),60))
