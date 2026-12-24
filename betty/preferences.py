"""Non-secret desktop preferences. Credentials remain exclusively in DPAPI."""
import json
from pathlib import Path
import os
import tempfile
from . import config
from .intel_network import DEFAULT_ORIGIN, endpoint
from .alerting import CATALOGUE, LEVELS
from .personalization import clean_gains, clean_profiles

INTEL_PLACEMENTS = ('Top right','Mid-Right','Bottom right','Top left','Mid-Left','Bottom left')

DEFAULTS = {'auto_connect':True, 'profile':'5.0', 'port':2942, 'output':'System default',
            'close_to_tray':False, 'experimental':False, 'dashboard_layout':'classic',
            'intel_lookup':True, 'intel_origin':DEFAULT_ORIGIN,
            'intel_overlay':True, 'intel_corner':'Top right', 'intel_scale':100, 'intel_opacity':92,
            'alert_overlay':False, 'alert_info':False, 'alert_corner':'Top right',
            'audio_buses':{}, 'vehicle_profiles':[], 'intel_position':None, 'alert_position':None,
            'intel_monitor':'Game window', 'alert_monitor':'Game window', 'current_intel':False,
            'alert_scale':100, 'alert_opacity':95, 'alert_disabled':(), 'alert_cues':(), 'alert_volume':35}


def _clean(values):
    if not isinstance(values,dict): values={}
    p=DEFAULTS.copy()
    for key in ('auto_connect','close_to_tray','experimental','intel_overlay','intel_lookup','alert_overlay','alert_info','current_intel'):
        if isinstance(values.get(key),bool): p[key]=values[key]
    if values.get('dashboard_layout') in ('classic','cockpit'):p['dashboard_layout']=values['dashboard_layout']
    if values.get('profile') in ('5.0','4.10'): p['profile']=values['profile']
    port=values.get('port')
    if type(port) is int and 1<=port<=65535: p['port']=port
    output=values.get('output')
    if isinstance(output,str) and 0<len(output)<=512 and '\x00' not in output: p['output']=output
    try:p['intel_origin']=endpoint(values.get('intel_origin',DEFAULT_ORIGIN))
    except ValueError:pass
    if values.get('intel_corner') in INTEL_PLACEMENTS:
        p['intel_corner']=values['intel_corner']
    if values.get('alert_corner') in INTEL_PLACEMENTS:p['alert_corner']=values['alert_corner']
    for key,allowed in (('alert_disabled',CATALOGUE),('alert_cues',LEVELS)):
        raw=values.get(key)
        if isinstance(raw,(list,tuple)):p[key]=tuple(n for n in allowed if n in raw)
    for key, low, high in (('intel_scale',70,160),('intel_opacity',50,100),('alert_scale',70,160),('alert_opacity',50,100),('alert_volume',0,100)):
        v=values.get(key)
        if type(v) is int and low<=v<=high:p[key]=v
    p['audio_buses']=clean_gains(values.get('audio_buses'))
    p['vehicle_profiles']=clean_profiles(values.get('vehicle_profiles'))
    for prefix in ('intel','alert'):
        xy=values.get(prefix+'_position')
        if isinstance(xy,(tuple,list)) and len(xy)==2 and all(type(n) is int and 0<=n<=1000 for n in xy):
            p[prefix+'_position']=tuple(xy)
        monitor=values.get(prefix+'_monitor')
        if isinstance(monitor,str) and len(monitor)<=80 and (monitor=='Game window' or monitor.startswith('DISPLAY')):
            p[prefix+'_monitor']=monitor
    return p


def load(path=None):
    path=Path(path or config.app_path('preferences.json'))
    try:
        if path.stat().st_size>65536: return _clean({})
        return _clean(json.loads(path.read_text(encoding='utf-8')))
    except (OSError,ValueError): return _clean({})


def save(values,path=None):
    path=Path(path or config.app_path('preferences.json'))
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try: json.dump(_clean(values),f,indent=2)
        except BaseException:
            f.close();tmp.unlink(missing_ok=True);raise
    try: os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)


def auto_connection(values, secret):
    p=_clean(values)
    if not p['auto_connect']: return None
    if p['profile']=='5.0':
        if not isinstance(secret,str) or not secret.strip(): return None
        return p['profile'],secret,p['port']
    return p['profile'],'',p['port']
