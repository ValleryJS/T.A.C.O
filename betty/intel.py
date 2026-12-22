"""Local quantum destination snapshot and public, destination-independent UEX catalogue.

No player data is sent or stored. The catalogue is fetched only on explicit request.
No inferred contact, threat, or arrival status is presented as fact.
"""
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Snapshot:
    destination: Destination | None = None
    shard_id: str = ''
    shard_name: str = ''


def snapshot(frame):
    game = obj(frame.get('game'))
    if game.get('state') != 'GAME_STATE_IN_GAME':
        return Snapshot()
    debug = obj(game.get('debug'))
    sid, sname = clean(debug.get('shard_id')), clean(debug.get('shard_name'))
    travel = obj(obj(obj(frame.get('vehicle')).get('state')).get('quantum_travel'))
    phase = travel.get('state')
    target = obj(travel.get('destination'))
    ident, name = clean(target.get('id'), 256), clean(target.get('display_name'))
    if phase not in ('QUANTUM_TRAVEL_STATE_ALIGNING', 'QUANTUM_TRAVEL_STATE_TRAVELING') or not (name or ident):
        return Snapshot(None, sid, sname)
    # The current location system is contextual only. It must not be used to
    # assign an ambiguous destination or infer that a jump stays in that system.
    hierarchy = obj(obj(obj(frame.get('actor')).get('state')).get('location')).get('hierarchy')
    current = clean(obj(hierarchy[0]).get('display_name')) if isinstance(hierarchy, list) and hierarchy else ''
    flying = phase == 'QUANTUM_TRAVEL_STATE_TRAVELING'
    return Snapshot(Destination(ident, name or ident, 'TRAVELING' if flying else 'ALIGNING',
        positive(travel.get('eta_seconds')) if flying else None,
        positive(travel.get('remaining_distance_m')) if flying else None, sid, sname, current), sid, sname)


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
    return OverlayContent(dest.phase, dest.name, location, security, jurisdiction, services,
        dest.shard_name or dest.shard_id or 'Unknown (enable telemetry debug info)',
        distance_text(dest.distance), eta_text(dest.eta), source, preview)


def preview_content():
    # Always conspicuously synthetic; never saved or looked up on the network.
    dest = Destination('preview', 'Example destination', 'TRAVELING', 24, 124500000, 'preview', 'Example shard')
    loc = Location('Example destination', 'Example system', 'Example moon', jurisdiction='Example jurisdiction',
                   monitored=False, armistice=False, services=('Fuel', 'Repair'), pads='S|M|L')
    return content_for(dest, Catalogue([loc], time.time()), True)
