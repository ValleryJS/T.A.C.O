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


POWER_GROUPS=(('powerplants','Powerplants'),('engines','Main engines'),('weapons','Weapons'),
              ('coolers','Cooling'),('life_support','Life support'),('gravity_generators','Gravity'),
              ('sensors','Radar / sensors'),('shield_generators','Shield generators'),('shield_emitters','Shield emitters'))
SHIELD_FACES={1:('Bubble',),2:('Front','Rear'),4:('Front','Rear','Left','Right')}


def ratio(value):
    value=positive(value)
    return value if value is not None and value<=1 else None


def heading(value):
    value=positive(value)
    return value%360 if value is not None and value<=360 else None


def boolean(value):
    return value if type(value) is bool else None


@dataclass(frozen=True)
class Weapon:
    name:str
    powered:bool|None
    ready:bool|None
    active:bool|None


@dataclass(frozen=True)
class VehicleSystems:
    heading:float|None=None
    hull:float|None=None
    shield:float|None=None
    faces:tuple=()
    hydrogen:float|None=None
    quantum:float|None=None
    boost:float|None=None
    power:tuple=()
    doors:str=''
    locks:str=''
    decoys:int|None=None
    noise:int|None=None
    preset:str=''
    weapons:tuple=()


def vehicle_systems(vehicle, weapons):
    """Use complete current 5.0 frames only. Never infer unsupported data."""
    if not vehicle:return VehicleSystems()
    instruments=obj(obj(vehicle.get('flight')).get('instruments'))
    shields=obj(vehicle.get('shields'));power=obj(vehicle.get('power'));doors=obj(vehicle.get('doors'))
    faces=shields.get('faces')
    faces=tuple(ratio(x) for x in faces) if isinstance(faces,list) and len(faces) in SHIELD_FACES else ()
    counters={}
    pods=weapons.get('countermeasures')
    if isinstance(pods,list):
        for pod in pods[:128]:
            pod=obj(pod);kind=enum_state(pod.get('type'),'COUNTERMEASURE_TYPE_',('UNSPECIFIED','DECOY','NOISE'))
            count=pod.get('amount')
            if kind in ('DECOY','NOISE') and type(count) is int and 0<=count<=2**32-1:
                counters[kind]=counters.get(kind,0)+count
    rows=[]
    entries=weapons.get('weapons')
    if isinstance(entries,list):
        for entry in entries[:128]:
            entry=obj(entry)
            name=clean(entry.get('name'),90)
            if name:rows.append(Weapon(name,boolean(entry.get('is_powered')),boolean(entry.get('ready_to_fire')),boolean(entry.get('contained_in_preset'))))
    return VehicleSystems(heading(instruments.get('heading')),ratio(vehicle.get('health')),ratio(shields.get('level')),faces,
        ratio(instruments.get('hydrogen_fuel')),ratio(instruments.get('quantum_fuel')),ratio(obj(instruments.get('boost')).get('reserves')),
        tuple(boolean(power.get(key)) for key,_ in POWER_GROUPS),
        enum_state(doors.get('open_state'),'DOOR_OPEN_STATE_',('UNSPECIFIED','OPENED','CLOSED')),
        enum_state(doors.get('lock_state'),'DOOR_LOCK_STATE_',('UNSPECIFIED','UNLOCKED','LOCKED')),
        counters.get('DECOY'),counters.get('NOISE'),clean(weapons.get('preset_name'),90),tuple(rows))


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
    systems:VehicleSystems=VehicleSystems()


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
                 name,model,kind,clean(vehicle.get('manufacturer'),60),seated,
                 vehicle_systems(vehicle,obj(frame.get('weapons'))) if locomotion not in ('ON_FOOT','EVA') else VehicleSystems())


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
