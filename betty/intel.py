"""Local quantum destination snapshot and public, destination-independent UEX catalogue.

No player data is sent or stored. The catalogue is fetched only on explicit request.
No inferred contact, threat, or arrival status is presented as fact.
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
    sid, sname = clean(debug.get('shard_id')), clean(debug.get('shard_name'))
    vehicle = obj(obj(frame.get('vehicle')).get('state'))
    travel = obj(vehicle.get('quantum_travel'))
    state = enum_state(travel.get('state'), 'QUANTUM_TRAVEL_STATE_', QUANTUM_STATES)
    target = obj(travel.get('destination'))
    ident, name = clean(target.get('id'), 256), clean(target.get('display_name'))
    eta = positive(travel.get('eta_seconds'))
    distance = positive(travel.get('remaining_distance_m'))
    phase = state if state in ('ALIGNING', 'TRAVELING') else ''
    # The optional ETA/distance are documented as traveling-only. When the enum
    # is unavailable, real positive values can confirm travel. A named target
    # independently confirms quantum alignment/travel, but not its phase.
    if state in ('', 'UNSPECIFIED'):
        if (eta is not None and eta > 0) or (distance is not None and distance > 0):
            phase = 'TRAVELING'
        elif ident or name:
            phase = 'TARGET AVAILABLE'
    # Never override an explicit known inactive drive state.
    if not phase:
        return Snapshot(None, sid, sname, state, game_state)
    hierarchy = obj(obj(obj(frame.get('actor')).get('state')).get('location')).get('hierarchy')
    current = clean(obj(hierarchy[0]).get('display_name')) if isinstance(hierarchy, list) and hierarchy else ''
    flying = phase == 'TRAVELING'
    model = clean(vehicle.get('class_name') or vehicle.get('name'))
    dest = Destination(ident, name, phase, eta if flying else None, distance if flying else None,
                       sid, sname, current, 'reported' if ident or name else 'not reported', model)
    prior = previous.destination if previous else None
    # Only continuity of explicit state allows a previous target to be retained:
    # ALIGNING -> TRAVELING, or uninterrupted TRAVELING. Do not retain on an
    # inactive frame, re-alignment, new ship, shard change, or telemetry reset.
    if (not ident and not name and state == 'TRAVELING' and prior and
            previous.quantum_state in ('ALIGNING', 'TRAVELING') and
            (prior.id or prior.name) and prior.vehicle_model == model and
            prior.shard_id == sid and prior.shard_name == sname and
            (not prior.system or not current or prior.system == current)):
        dest = replace(dest, id=prior.id, name=prior.name, target_source='last reported')
    return Snapshot(dest, sid, sname, state, game_state)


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


def content_for(dest, catalogue, preview=False):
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
        distance_text(dest.distance), eta_text(dest.eta), source, preview)


def preview_content():
    # Always conspicuously synthetic; never saved or looked up on the network.
    dest = Destination('preview', 'Example destination', 'TRAVELING', 24, 124500000, 'preview', 'Example shard')
    loc = Location('Example destination', 'Example system', 'Example moon', jurisdiction='Example jurisdiction',
                   monitored=False, armistice=False, services=('Fuel', 'Repair'), pads='S|M|L')
    return content_for(dest, Catalogue([loc], time.time()), True)
