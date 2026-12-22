"""Local quantum/gateway snapshot and public, destination-independent UEX catalogue.

This module performs no network I/O. Shared incident data, if explicitly enabled,
is handled separately. No inferred tunnel state or arrival is presented as fact.
"""
from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
import tempfile
import os
import time
import unicodedata
from collections import defaultdict
from .gateways import Gateway, lookup as gateway_lookup


MAX_BYTES = 8 * 1024 * 1024
MAX_AGE = 7 * 86400
KINDS = ('space_stations', 'cities', 'outposts', 'planets', 'moons')
SERVICES = (('has_refuel', 'Fuel'), ('has_repair', 'Repair'), ('has_clinic', 'Clinic'),
            ('has_refinery', 'Refinery'), ('has_trade_terminal', 'Trade'),
            ('has_cargo_center', 'Cargo'))


def obj(value):
    return value if isinstance(value, dict) else {}


def clean(value, limit=120):
    if not isinstance(value, str):
        return ''
    return ' '.join(''.join(c for c in value[:limit * 2] if c.isprintable()).split())[:limit]


def positive(value):
    try:
        if type(value) in (int, float) and math.isfinite(value) and value >= 0:
            return float(value)
    except OverflowError:
        pass
    return None


@dataclass(frozen=True)
class Destination:
    id: str
    name: str
    phase: str
    eta: float | None = None
    distance: float | None = None
    shard_id: str = ''
    shard_name: str = ''
    system: str = ''
    # Explicit provenance: a name may be omitted on an otherwise active jump.
    target_source: str = 'reported'
    vehicle_model: str = ''
    system_id: str = ''
    gateway: Gateway | None = None

    @property
    def display_name(self):
        return self.name or self.id or 'Destination not reported'


@dataclass(frozen=True)
class Snapshot:
    destination: Destination | None = None
    shard_id: str = ''
    shard_name: str = ''
    quantum_state: str = ''
    game_state: str = ''
    current_system_id: str = ''
    current_location_id: str = ''
    suppressed_gate: str = ''


QUANTUM_STATES = ('UNSPECIFIED', 'OFF', 'IDLE', 'ALIGNING', 'TRAVELING', 'COOLDOWN')
GAME_STATES = ('UNSPECIFIED', 'FRONT_END', 'LOADING', 'IN_GAME')


def enum_state(value, prefix, known):
    # Protobuf normally emits enum names. Tolerate documented integer values
    # (e.g. diagnostic import) but never map an unknown value to a flight state.
    if type(value) is int and 0 <= value < len(known):
        return known[value]
    if isinstance(value, str) and value.startswith(prefix):
        name = value[len(prefix):]
        if name in known:
            return name
    return ''


def snapshot(frame, previous=None):
    game = obj(frame.get('game'))
    game_state = enum_state(game.get('state'), 'GAME_STATE_', GAME_STATES)
    # Loading and front-end are explicit gates; absence/UNSPECIFIED does not
    # negate an independently confirmed quantum drive state.
    if game_state in ('FRONT_END', 'LOADING'):
        return Snapshot(game_state=game_state)
    debug = obj(game.get('debug'))
    sid, sname = clean(debug.get('shard_id'), 256), clean(debug.get('shard_name'))
    vehicle = obj(obj(frame.get('vehicle')).get('state'))
    hierarchy = obj(obj(obj(frame.get('actor')).get('state')).get('location')).get('hierarchy')
    hierarchy = hierarchy if isinstance(hierarchy, list) else []
    system_id = clean(obj(hierarchy[0]).get('id'), 256) if hierarchy else ''
    current = clean(obj(hierarchy[0]).get('display_name')) if hierarchy else ''
    location_id = clean(obj(hierarchy[-1]).get('id'), 256) if len(hierarchy)>1 else ''
    # A crossing is only an observed system change, not a tunnel completion.
    # Do not advertise a reverse trip immediately at the exit gate.
    nearby = gateway_lookup(system_id, location_id) if vehicle else None
    suppression = previous.suppressed_gate if previous and previous.current_system_id == system_id else ''
    if previous and previous.current_system_id and system_id and previous.current_system_id != system_id:
        old_gate = gateway_lookup(previous.current_system_id, previous.current_location_id)
        if old_gate and old_gate.target_id == system_id:
            suppression = old_gate.exit_id
        elif nearby:
            suppression = nearby.gate_id
    if suppression and location_id and location_id != suppression:
        suppression = ''
    travel = obj(vehicle.get('quantum_travel'))
    state = enum_state(travel.get('state'), 'QUANTUM_TRAVEL_STATE_', QUANTUM_STATES)
    target = obj(travel.get('destination'))
    ident, name = clean(target.get('id'), 256), clean(target.get('display_name'))
    eta = positive(travel.get('eta_seconds'))
    distance = positive(travel.get('remaining_distance_m'))
    phase = state if state in ('ALIGNING', 'TRAVELING') else ''
    if state in ('', 'UNSPECIFIED'):
        if (eta is not None and eta > 0) or (distance is not None and distance > 0):
            phase = 'TRAVELING'
        elif ident or name:
            phase = 'TARGET AVAILABLE'
    model = clean(vehicle.get('class_name') or vehicle.get('name'))
    dest = None
    if phase:
        flying = phase == 'TRAVELING'
        dest = Destination(ident, name, phase, eta if flying else None, distance if flying else None,
                           sid, sname, current, 'reported' if ident or name else 'not reported',
                           model, system_id)
        prior = previous.destination if previous else None
        if (not ident and not name and state == 'TRAVELING' and prior and
                previous.quantum_state in ('ALIGNING', 'TRAVELING') and
                (prior.id or prior.name) and prior.vehicle_model == model and
                prior.shard_id == sid and prior.shard_name == sname and
                (not prior.system or not current or prior.system == current) and
                (not prior.system_id or not system_id or (prior.gateway.origin_id if prior.gateway else prior.system_id) == system_id)):
            # Recover original gateway record identity if the last target was a mapped gate.
            dest = replace(dest, id=prior.gateway.gate_id if prior.gateway else prior.id,
                           name=prior.gateway.gate_name if prior.gateway else prior.name,
                           target_source='last reported')
        gate = gateway_lookup(system_id, dest.id)
        if gate:
            dest = replace(dest, id=gate.exit_id, name=gate.target+' System', gateway=gate,
                           system_id=gate.target_id, phase='GATE APPROACH')
    elif nearby and suppression != nearby.gate_id and game_state == 'IN_GAME':
        dest = Destination(nearby.exit_id, nearby.target+' System', 'GATE AREA',
                           shard_id=sid, shard_name=sname, system=current,
                           target_source='gateway registry', vehicle_model=model,
                           system_id=nearby.target_id, gateway=nearby)
    return Snapshot(dest, sid, sname, state, game_state, system_id, location_id, suppression)


def normalized(value):
    # Conservative exact match (including explicit UEX aliases); no fuzzy matching.
    return unicodedata.normalize('NFKC', clean(value, 256)).casefold()


def flag(value):
    return value in (1, '1', True) if type(value) in (int, str, bool) and value in (0, 1, '0', '1', False, True) else None


@dataclass(frozen=True)
class Location:
    name: str
    system: str = ''
    parent: str = ''
    faction: str = ''
    jurisdiction: str = ''
    monitored: bool | None = None
    armistice: bool | None = None
    services: tuple = ()
    pads: str = ''
    aliases: tuple = ()
    kind: str = ''


def location_from_row(row, kind, system=''):
    row = obj(row)
    name = clean(row.get('name'))
    if not name or flag(row.get('is_available_live')) is not True or flag(row.get('is_decommissioned')) is True:
        return None
    aliases = tuple(dict.fromkeys(x for x in (name, clean(row.get('nickname')), clean(row.get('name_origin'))) if x))
    return Location(name, clean(row.get('star_system_name')) or system,
        clean(row.get('moon_name')) or clean(row.get('planet_name')) or clean(row.get('orbit_name')),
        clean(row.get('faction_name')), clean(row.get('jurisdiction_name')),
        flag(row.get('is_monitored')), flag(row.get('is_armistice')),
        tuple(label for field, label in SERVICES if flag(row.get(field)) is True),
        clean(row.get('pad_types'), 48), aliases, kind)


class Catalogue:
    def __init__(self, locations=(), updated=0):
        self.locations = tuple(locations)
        self.updated = updated
        self.index = defaultdict(set)
        for loc in self.locations:
            for alias in loc.aliases or (loc.name,):
                if normalized(alias):
                    self.index[normalized(alias)].add(loc)

    def match(self, dest):
        # CIG record IDs and UEX numeric IDs are unrelated. Use exact display
        # names/aliases and reject collisions, rather than guessing by origin.
        candidates = self.index.get(normalized(dest.name), ())
        return next(iter(candidates)) if len(candidates) == 1 else None

    @property
    def stale(self):
        return not self.updated or time.time() - self.updated > MAX_AGE


def load_catalogue(path):
    try:
        path = Path(path)
        if path.stat().st_size > MAX_BYTES:
            return Catalogue()
        payload = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(payload, dict) or payload.get('version') != 1:
            return Catalogue()
        rows = payload['locations']
        if not isinstance(rows, list) or len(rows) > 10000:
            return Catalogue()
        result = []
        for item in rows:
            # Cache contains only normalized public catalogue data. Validate on read.
            item = obj(item)
            name = clean(item.get('name'))
            if not name:
                continue
            result.append(Location(name, clean(item.get('system')), clean(item.get('parent')),
                clean(item.get('faction')), clean(item.get('jurisdiction')),
                flag(item.get('monitored')), flag(item.get('armistice')),
                tuple(x for x in item.get('services', []) if x in {label for _, label in SERVICES}),
                clean(item.get('pads'), 48), tuple(clean(x) for x in item.get('aliases', [])[:12] if isinstance(x, str)),
                clean(item.get('kind'))))
        updated = positive(payload['updated']) or 0
        if updated > time.time() + 60:
            updated = 0
        return Catalogue(result, updated)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return Catalogue()


def save_catalogue(path, catalogue):
    from dataclasses import asdict
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps({'version': 1, 'updated': catalogue.updated,
                       'locations': [asdict(loc) for loc in catalogue.locations]}, ensure_ascii=False)
    if len(data.encode('utf-8')) > MAX_BYTES:
        raise ValueError('Catalogue too large')
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def eta_text(value):
    if value is None:
        return '—'
    seconds = min(359999, int(math.ceil(value)))
    h, sec = divmod(seconds, 3600)
    m, s = divmod(sec, 60)
    return f'{h:d}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def distance_text(m):
    if m is None:
        return '—'
    if m >= 1e9:
        return f'{m / 1e9:,.2f} Gm'
    if m >= 1000:
        return f'{m / 1000:,.0f} km'
    return f'{m:,.0f} m'


@dataclass(frozen=True)
class OverlayContent:
    phase: str
    name: str
    location: str
    security: str
    jurisdiction: str
    services: str
    shard: str
    distance: str
    eta: str
    source: str
    preview: bool = False
    threat: str = 'UNKNOWN'
    system_threat: str = 'UNKNOWN'
    reports: str = 'No live intel'
    system_reports: str = 'No live intel'
    last_report: str = '—'
    interstellar: bool = False


def risk_label(summary):
    if summary is None or summary.total == 0:
        return 'UNKNOWN', 'No recent reports'
    return summary.level, f'{summary.total} reports / {summary.reporters} sources'


def content_for(dest, catalogue, preview=False, live=None):
    local = live.location if live else None
    system = live.system if live else None
    threat, reports = risk_label(local)
    system_threat, system_reports = risk_label(system)
    age = local.last_age_seconds if local and local.total else None
    if dest.gateway:
        age = system.last_age_seconds if system and system.total else None
        gate=dest.gateway
        return OverlayContent(dest.phase, dest.display_name, f'{gate.origin} → {gate.target} / mapped route',
            'Unknown', 'Unknown', gate.exit_name,
            dest.shard_name or dest.shard_id or 'Unknown (enable debug info)',
            distance_text(dest.distance), eta_text(dest.eta),
            'Route only • jump tunnel state unavailable', preview, threat, system_threat,
            reports if live else 'No live intel', system_reports if live else 'No live intel',
            f'{age//60}m {age%60}s ago' if age is not None else '—', True)

    loc = catalogue.match(dest)
    source = 'UEX catalogue • cached' if loc else 'CIG telemetry • destination metadata unknown'
    if dest.target_source == 'last reported':
        source = 'Last reported target • ' + ('UEX cached' if loc else 'metadata unknown')
    elif dest.target_source == 'not reported':
        source = 'CIG telemetry • target not supplied'
    if loc and catalogue.stale:
        source += ' / older than 7 days'
    security = 'Unknown'
    jurisdiction = 'Unknown'
    services = 'Unknown'
    location = 'Destination hierarchy unknown'
    if loc:
        location = ' / '.join(dict.fromkeys(x for x in (loc.system, loc.parent) if x)) or 'Destination hierarchy unknown'
        security = ('Monitored' if loc.monitored is True else 'Unmonitored' if loc.monitored is False else 'Monitoring unknown')
        security += (' • Armistice' if loc.armistice is True else ' • No armistice' if loc.armistice is False else '')
        jurisdiction = loc.jurisdiction or loc.faction or 'Unknown'
        services = ' · '.join(loc.services) or 'Not listed'
        if loc.pads:
            services += f' / Pads: {loc.pads}'
    return OverlayContent(dest.phase, dest.display_name, location, security, jurisdiction, services,
        dest.shard_name or dest.shard_id or 'Unknown (enable telemetry debug info)',
        distance_text(dest.distance), eta_text(dest.eta), source, preview,
        threat, system_threat, reports if live else 'No live intel',
        system_reports if live else 'No live intel', f'{age//60}m {age%60}s ago' if age is not None else '—')


def preview_content():
    # Always conspicuously synthetic; never saved or looked up on the network.
    dest = Destination('preview', 'Example destination', 'TRAVELING', 24, 124500000, 'preview', 'Example shard')
    loc = Location('Example destination', 'Example system', 'Example moon', jurisdiction='Example jurisdiction',
                   monitored=False, armistice=False, services=('Fuel', 'Repair'), pads='S|M|L')
    return content_for(dest, Catalogue([loc], time.time()), True)


def preview_gateway_content():
    from .gateways import ROUTES
    gate=ROUTES[0]
    dest=Destination(gate.exit_id,gate.target+' System','GATE AREA',
                     shard_name='Example shard',target_source='gateway registry',
                     system_id=gate.target_id,gateway=gate)
    return content_for(dest,Catalogue(),True)
