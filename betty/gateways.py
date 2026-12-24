"""5.0 gateway routes observed in the two player flight tests.

Record names are repurposed by CIG. Never infer a route from a substring.
Unobserved routes remain unknown until their IDs are verified.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Gateway:
    origin_id: str
    origin: str
    gate_id: str
    gate_name: str
    target_id: str
    target: str
    exit_id: str
    exit_name: str


ROUTES = (
    Gateway('StantonSolarSystem', 'Stanton', 'RR_JP_StantonMagnus', 'Nyx Gateway',
            'NyxSolarSystem', 'Nyx', 'RR_JP_NyxCastra', 'Stanton Gateway'),
    Gateway('NyxSolarSystem', 'Nyx', 'RR_JP_NyxCastra', 'Stanton Gateway',
            'StantonSolarSystem', 'Stanton', 'RR_JP_StantonMagnus', 'Nyx Gateway'),
)
INDEX = {(g.origin_id, g.gate_id): g for g in ROUTES}


def lookup(system_id, location_id):
    return INDEX.get((system_id, location_id))
