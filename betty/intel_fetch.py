"""Explicit, read-only public catalogue retrieval. No player telemetry inputs."""
import json
import re
import time
import urllib.request
from urllib.parse import urlsplit
from .intel import Catalogue, MAX_BYTES, KINDS, obj, clean, flag, location_from_row
from .version import VERSION

BASE = 'https://api.uexcorp.uk/2.0/'

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_rows(endpoint):
    # Only public catalogue endpoints and system IDs from their public list.
    # No destination, location, shard, credentials, or telemetry in request.
    if endpoint != 'star_systems' and not re.fullmatch(r'(?:'+'|'.join(KINDS)+r')\?id_star_system=[1-9][0-9]{0,7}',endpoint):
        raise ValueError('Only public bulk catalogue endpoints are supported')
    url = BASE + endpoint
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != 'api.uexcorp.uk':
        raise ValueError('Invalid UEX endpoint')
    request = urllib.request.Request(url, headers={'User-Agent': f'REDLINE-SENTINEL/{VERSION}', 'Accept': 'application/json'})
    with urllib.request.build_opener(_NoRedirect()).open(request, timeout=8) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('UEX response too large')
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get('status') != 'ok' or not isinstance(data.get('data'), list):
        raise ValueError('Invalid UEX response')
    return data['data']


def download_catalogue(fetch=fetch_rows):
    systems = fetch('star_systems')
    active = []
    for row in systems:
        row = obj(row)
        name, ident = clean(row.get('name')), row.get('id')
        if type(ident) is int and 0 < ident < 100000000 and name and flag(row.get('is_available_live')) is True:
            active.append((ident, name))
    if not active or len(active) > 24:
        raise ValueError('Unexpected public system catalogue')
    locations = []
    for ident, system in active:
        for kind in KINDS:
            rows = fetch(f'{kind}?id_star_system={ident}')
            for row in rows:
                loc = location_from_row(row, kind, system)
                if loc:
                    locations.append(loc)
            if len(locations) > 10000:
                raise ValueError('Catalogue too large')
    if not locations:
        raise ValueError('UEX catalogue empty')
    return Catalogue(sorted(set(locations),key=lambda l:(l.system,l.name,l.kind,l.parent,l.aliases)), time.time())
