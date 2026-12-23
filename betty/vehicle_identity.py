"""Conservative exact identity aliases for the new Alpha 5.0 ground vehicles.

The public model catalogue already has these meshes. These are display-name
aliases (including normalized manufacturer-prefixed spellings), not claims
about game class identifiers that have not yet been observed in live telemetry.
"""

NEW_GROUND_VEHICLES={
    'Anvil HM6 Auxilia': ('HM6 Auxilia', 'Anvil Auxilia', 'Auxilia', 'Anvil Aerospace HM6 Auxilia',
                         'Anvil Aerospace Auxilia','ANVL Auxilia','ANVL HM6 Auxilia','ANVL Atlas Auxilia',
                         'MH6 Auxilia','Anvil MH6 Auxilia','ANVL MH6 Auxilia'),
    'Greycat MFC': ('MFC','Greycat Industrial MFC','GRIN MFC'),
    'MISC R.A.P.T.O.R.': ('RAPTOR','R.A.P.T.O.R.','MISC RAPTOR',
                          'Musashi Industrial and Starflight Concern RAPTOR'),
}


def identity_key(value):
    return ''.join(c for c in value.casefold() if c.isalnum()) if isinstance(value,str) else ''


_ALIASES={identity_key(alias):canonical
          for canonical,aliases in NEW_GROUND_VEHICLES.items() for alias in (canonical,*aliases)}

_PLACEHOLDERS={'','unknown','unspecified','none','novehicle','novehicleconnected','noidentityreported','vehiclenotreported'}


def reported_identity(value):
    """Treat explicit absence markers as absent, never as a vehicle identity."""
    return value if identity_key(value) not in _PLACEHOLDERS else ''


def new_ground_vehicle(model='',name=''):
    """Only recognize an exact normalized alias, preferring reported class."""
    return _ALIASES.get(identity_key(model)) or _ALIASES.get(identity_key(name)) or ''
