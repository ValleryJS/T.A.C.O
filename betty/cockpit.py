"""Experimental, presentation-only SENTINEL glass cockpit.

No independent warning rules, radar contacts, telemetry subscription or game actions.
The existing Controller is the single source of live/simulated state.
"""
from dataclasses import dataclass
import math
import time
import tkinter as tk

from .dashboard import Pilot, VehicleSystems, ratio, POWER_GROUPS, SHIELD_FACES
from .hologram import Hologram
from .intel import Snapshot, coverage_label, distance_text, eta_text, minimum_label, clean
from .vehicle_identity import reported_identity

PAGES=('FLIGHT','SYSTEMS','TACTICAL','INTEL','BIOMETRICS')
BG='#0b1318'
PANEL='#101e25'
EDGE='#29444e'
GRID='#20353e'
TEXT='#dceaf0'
MUTED='#8da6b1'
DIM='#536c78'
CYAN='#83d3df'
GREEN='#69dcb1'
GOLD='#efb15c'
RED='#f16b6b'
W,H=900,500
POWER_SHORT=('PWR','ENG','WPN','COOL','LIFE','GRAV','RADR','GEN','EMIT')
CRITICAL=frozenset(('pull_up','missile','drives_critical','hull_critical','shield_critical','oxygen_critical','health_critical','hit'))
ALERT_NAMES={'missile':'INCOMING MISSILE','lock':'RADAR LOCK','pull_up':'PULL UP','hit':'UNDER ATTACK',
             'bingo_fuel':'LOW HYDROGEN','bingo_quantum':'LOW QUANTUM FUEL','weapon_inop':'WEAPON INOP'}


def reading(value,minimum=-1e12,maximum=1e12):
    try:
        if type(value) in (int,float) and math.isfinite(value) and minimum<=value<=maximum:
            return round(value)
    except OverflowError:pass
    return None


def percent(value):
    value=ratio(value)
    return None if value is None else round(value*100)


def shown(value,suffix=''):
    if value is None:return '—'
    if abs(value)>=1_000_000_000:return f'{value/1e9:.2f}G{suffix}'
    if abs(value)>=10_000_000:return f'{value/1e6:.2f}M{suffix}'
    return f'{value:,}{suffix}'


def short(value,n):
    value=str(value or '—')
    return value if len(value)<=n else value[:n-1]+'…'


def alert_name(name):
    return ALERT_NAMES.get(name,name.replace('_',' ').upper())


def level_color(value):
    return DIM if value is None else RED if value<25 else GOLD if value<55 else GREEN


def warning_state(receiving,active):
    if not receiving:return 'NO TELEMETRY',MUTED
    if not active:return 'NO ACTIVE WARNINGS',GREEN
    return ('MASTER WARNING',RED) if any(x in CRITICAL for x in active) else ('MASTER CAUTION',GOLD)


def tape_ticks(value,kind):
    """Moving numerical tapes: 5 evenly spaced labels centered around the real reading.
    Choose a readable scale for the present magnitude. No fabricated zero reading.
    """
    if value is None:return ()
    magnitude=abs(value)
    steps=(10,25,100,250,1000,2500,10000,100000,1000000,100000000)
    step=next((x for x in steps if x>=max(10,magnitude*.12)),steps[-1])
    if kind=='altitude':step=max(25,step)
    base=int(value//step)*step
    return tuple((n,(n-value)/step) for n in range(base-3*step,base+4*step,step)
                 if n>=0 and abs(n-value)<=2.65*step)


@dataclass(frozen=True)
class DisplayData:
    receiving:bool=False
    mode:str='OFFLINE'
    profile:str='5.0'
    vehicle:str=''
    model:str=''
    seated_missing:bool=False
    role:str=''
    master_mode:str=''
    kind:str=''
    speed:int|None=None
    radar_altitude:int|None=None
    vertical_speed:int|None=None
    heading:float|None=None
    hull:int|None=None
    shield:int|None=None
    hydrogen:int|None=None
    quantum:int|None=None
    boost:int|None=None
    faces:tuple=()
    power:tuple=()
    doors:str=''
    locks:str=''
    decoys:int|None=None
    noise:int|None=None
    ready:int|None=None
    weapons:int|None=None
    preset:str=''
    misl:str=''
    active:tuple=()
    player:str=''
    health:int|None=None
    food:int|None=None
    water:int|None=None
    oxygen:int|None=None
    heart:int|None=None
    current:str=''
    system:str=''
    destination:str=''
    phase:str=''
    distance:str='—'
    eta:str='—'
    shard:str=''
    system_risk:str='UNKNOWN'
    destination_risk:str='UNKNOWN'
    coverage:str='Coverage unavailable'


def collect(c,receiving):
    """Bounded, rounded display state; every missing input stays unknown."""
    mode='SIMULATION' if c.mode=='Simulation' else ('LIVE' if receiving else 'OFFLINE' if c.mode=='Offline' else 'WAITING')
    if not receiving:return DisplayData(mode=mode,profile=c.version)
    p=c.pilot if c.version=='5.0' else Pilot()
    s=p.systems if c.version=='5.0' else VehicleSystems()
    value=c.state.get
    if c.version=='5.0':vehicle=p.vehicle or p.model;model=p.model
    else:
        model=reported_identity(value('ship_model') or '')
        vehicle=reported_identity(value('ship_name') or '') or model
    vehicle=vehicle.removesuffix(' (simulation)')
    seated=not vehicle and (p.seated or value('locomotion')=='SEATED')
    kind=p.kind or value('vehicle_type') or ''
    # Explicitly avoid presenting a past flight reading for an actor on foot.
    has_vehicle=bool(vehicle or seated or s!=VehicleSystems())
    if value('locomotion') in ('ON_FOOT','EVA'):
        has_vehicle=False;vehicle=model=kind='';seated=False
    def flight(key,lo=-1e12,hi=1e12):return reading(value(key),lo,hi) if has_vehicle else None
    def gauge(v,legacy):
        return percent(v if c.version=='5.0' else value(legacy)) if has_vehicle else None
    h=s.heading if has_vehicle else None
    snap=c.intel if c.mode=='Live' and c.version=='5.0' else Snapshot()
    dest=snap.destination
    risk=c.network.result_for(dest) if dest else None
    return DisplayData(receiving=True,mode=mode,profile=c.version,vehicle=vehicle,model=model,seated_missing=bool(seated),
        role=clean(value('crew_role') or value('locomotion'),32),master_mode=clean(value('master_mode'),32),kind=clean(kind,32),
        speed=flight('speed',0),radar_altitude=flight('radar_altitude',0,1e9),vertical_speed=flight('vertical_speed'),
        heading=h%360 if h is not None else None,hull=gauge(s.hull,'hull_health'),shield=gauge(s.shield,'shield_level'),
        hydrogen=gauge(s.hydrogen,'hydrogen_fuel'),quantum=gauge(s.quantum,'quantum_fuel'),boost=gauge(s.boost,'boost_reserves'),
        faces=tuple(percent(x) for x in s.faces) if has_vehicle else (),power=s.power if has_vehicle else (),
        doors=s.doors if has_vehicle else '',locks=s.locks if has_vehicle else '',decoys=s.decoys if has_vehicle else None,
        noise=s.noise if has_vehicle else None,ready=(sum(w.ready is True for w in s.weapons) if s.weapons and all(w.ready is not None for w in s.weapons) else None) if has_vehicle else None,
        weapons=(len(s.weapons) if s.weapons else None) if has_vehicle else None,preset=s.preset if has_vehicle else '',
        misl=clean(value('missile_light'),32) if has_vehicle else '',active=tuple(c.engine.active_alerts()),
        player=p.name,health=percent(p.health),food=percent(p.food),water=percent(p.water),oxygen=percent(p.oxygen),heart=reading(p.heart,0,400),
        system=snap.current_system_name or snap.current_system_id,current=snap.current_location_name or snap.current_location_id,
        destination=dest.display_name if dest else '',phase=dest.phase if dest else snap.quantum_state,
        distance=distance_text(dest.distance) if dest else '—',eta=eta_text(dest.eta) if dest else '—',
        shard=snap.shard_name or snap.shard_id,
        system_risk=minimum_label(risk.system.effective_level,risk.system.minimum_level)+(' / CACHED' if risk.cached else '') if risk else 'UNKNOWN',
        destination_risk=minimum_label(risk.location.effective_level,risk.location.minimum_level)+(' / CACHED' if risk.cached else '') if risk else 'UNKNOWN',
        coverage=coverage_label(risk.system if risk else None))


class Painter:
    """Responsive logical-coordinate artwork. All vector primitives share one removable tag."""
    def __init__(self,canvas,width,height):
        self.c=canvas;self.scale=min(width/W,height/H)
        self.x=(width-W*self.scale)/2;self.y=(height-H*self.scale)/2
    def coords(self,*points):
        return tuple(v*self.scale+(self.x if i%2==0 else self.y) for i,v in enumerate(points))
    def rect(self,x,y,w,h,fill=PANEL,outline=EDGE,width=1):
        self.c.create_rectangle(*self.coords(x,y,x+w,y+h),fill=fill,outline=outline,width=max(1,width*self.scale),tags='art')
    def line(self,*points,fill=EDGE,width=1):
        self.c.create_line(*self.coords(*points),fill=fill,width=max(1,width*self.scale),tags='art')
    def text(self,x,y,text,size=13,color=TEXT,anchor='w',bold=False,limit=None):
        self.c.create_text(*self.coords(x,y),text=short(text,limit) if limit else str(text),fill=color,anchor=anchor,
            font=('Consolas',-max(8,round(size*self.scale)),'bold' if bold else 'normal'),tags='art')
    def arc(self,x,y,w,h,start,extent,color,width=2):
        self.c.create_arc(*self.coords(x,y,x+w,y+h),start=start,extent=extent,style='arc',outline=color,width=max(1,width*self.scale),tags='art')
    def poly(self,*points,fill=CYAN):
        self.c.create_polygon(*self.coords(*points),fill=fill,outline='',tags='art')
    def panel(self,x,y,w,h,title):
        self.rect(x,y,w,h)
        self.text(x+12,y+16,title,11,MUTED,bold=True)
        self.line(x+10,y+29,x+w-10,y+29,fill=GRID)
        # Bezel corner marks
        self.line(x,y+8,x,y,x+8,y,fill=CYAN)
        self.line(x+w-8,y+h,x+w,y+h,x+w,y+h-8,fill=EDGE)
    def gauge(self,x,y,w,h,label,value):
        self.rect(x,y,w,h)
        self.text(x+9,y+13,label,11,MUTED,bold=True)
        self.text(x+w-8,y+13,shown(value,'%'),14,level_color(value),anchor='e',bold=True)
        segments=20;length=(w-19)/segments
        for i in range(segments):
            lit=value is not None and value>=100*(i+.5)/segments
            self.rect(x+9+i*length,y+h-12,max(1,length-2),5,level_color(value) if lit else GRID,outline='')
    def status(self,x,y,w,h,label,value):
        color=GREEN if value is True else GOLD if value is False else DIM
        self.rect(x,y,w,h,'#142a26' if value is True else '#29241d' if value is False else PANEL,color)
        self.rect(x+7,y+8,5,5,color,outline='')
        self.text(x+17,y+11,label,11,color,bold=True)
        self.text(x+w-7,y+11,'ON' if value is True else 'OFF' if value is False else '—',10,color,anchor='e',bold=True)


def draw_header(p,d):
    p.rect(0,0,W,39,'#101d24',EDGE)
    p.rect(0,0,4,39,RED,outline='')
    name=d.vehicle or ('VEHICLE NOT REPORTED' if d.seated_missing else 'NO VEHICLE' if d.receiving else 'AWAITING TELEMETRY')
    p.text(16,12,name.upper(),15,TEXT,bold=True,limit=53)
    meta=' / '.join(v for v in (d.kind,d.role,d.master_mode) if v and v!='UNSPECIFIED') or 'TELEMETRY '+d.profile
    p.text(16,28,meta,11,MUTED,limit=80)
    color=GOLD if d.mode=='SIMULATION' else GREEN if d.mode=='LIVE' else DIM
    p.text(W-12,13,'● '+d.mode,13,color,anchor='e',bold=True)
    p.text(W-12,28,'READ ONLY',10,MUTED,anchor='e')


def draw_warning(p,d,flash=False):
    title,color=warning_state(d.receiving,d.active)
    edge=TEXT if color==RED and flash else color
    p.rect(0,454,W,46,'#291d21' if color==RED else '#29241c' if color==GOLD else '#111e25',edge)
    p.rect(0,454,5,46,color,outline='')
    p.text(14,467 if d.active or not d.receiving else 477,title,12,color,bold=True)
    names='   /   '.join(alert_name(n) for n in d.active[:3])
    if d.active and len(d.active)>3:names+=f'   +{len(d.active)-3}'
    if d.active or not d.receiving:p.text(14,485,names or 'CONNECT OR RUN SIMULATION',13,TEXT if d.active else MUTED,bold=bool(d.active),limit=108)


def draw_compass(p,d,x=223,y=47,w=454,h=48):
    p.panel(x,y,w,h,'HDG')
    p.line(x+55,y+25,x+w-55,y+25,fill=DIM)
    if d.heading is None:
        p.text(x+w/2,y+22,'—',20,CYAN,'center',True)
        return
    for bearing in range((int(d.heading)//5-6)*5,(int(d.heading)//5+7)*5,5):
        cx=x+w/2+(bearing-d.heading)*5.5
        if not x+55<=cx<=x+w-55:continue
        major=bearing%10==0
        p.line(cx,y+24,cx,y+34 if major else y+30,fill=DIM)
        if major:
            point={0:'N',90:'E',180:'S',270:'W'}.get(bearing%360,f'{bearing%360:03d}')
            p.text(cx,y+39,point,9,MUTED,'center')
    p.rect(x+w/2-34,y+3,68,22,'#1b3338',CYAN)
    p.text(x+w/2,y+14,f'{round(d.heading)%360:03d}°',15,CYAN,'center',True)
    p.poly(x+w/2-5,y+25,x+w/2+5,y+25,x+w/2,y+31,fill=CYAN)


def draw_tape(p,x,y,w,h,label,value,kind,unit,foot='',foot_value=''):
    p.panel(x,y,w,h,label)
    mid=y+137
    spine=x+w-18 if kind=='speed' else x+18
    inward=-1 if kind=='speed' else 1
    p.line(spine,y+40,spine,y+h-50,fill=DIM)
    for tick,delta in tape_ticks(value,kind):
        ty=mid-delta*36
        if y+40<=ty<=y+h-50:
            p.line(spine,ty,spine+inward*12,ty,fill=DIM)
            if abs(delta)>.42:p.text(spine+inward*18,ty,shown(tick),12,MUTED,'e' if inward<0 else 'w')
    p.rect(x+9,mid-20,w-18,40,'#1c3038',CYAN)
    if kind=='speed':p.poly(spine+1,mid-5,spine+1,mid+5,spine+8,mid,fill=CYAN)
    else:p.poly(spine-1,mid-5,spine-1,mid+5,spine-8,mid,fill=CYAN)
    p.text(x+w/2,mid,shown(value),26,CYAN if value is not None else DIM,'center',True)
    p.text(x+w/2,mid+33,unit,11,MUTED,'center')
    p.line(x+10,y+h-42,x+w-10,y+h-42,fill=GRID)
    p.text(x+10,y+h-27,foot or ('INDICATED' if kind=='speed' else 'ABOVE TERRAIN'),10,MUTED)
    if foot_value:p.text(x+w-10,y+h-13,foot_value,13,CYAN,'e',True)


def flight(p,d):
    draw_tape(p,0,47,215,288,'VELOCITY',d.speed,'speed','M/S','SPEED')
    draw_tape(p,685,47,215,288,'RADAR ALT',d.radar_altitude,'altitude','METRES','VERTICAL SPEED',shown(d.vertical_speed,' M/S'))
    draw_compass(p,d)
    p.rect(223,103,454,232,PANEL,EDGE)
    for i,(label,v) in enumerate((('HULL',d.hull),('SHIELDS',d.shield),('HYDROGEN',d.hydrogen),('QUANTUM',d.quantum),('BOOST',d.boost))):
        p.gauge(i*182,344,172,51,label,v)
    for i,label in enumerate(POWER_SHORT):
        v=d.power[i] if i<len(d.power) else None
        p.status(i*101,404,92,24,label,v)
    p.text(0,440,'POWER STATES',10,MUTED)
    p.text(W,440,'DECOYS '+shown(d.decoys)+'   NOISE '+shown(d.noise),11,CYAN,'e',True)
    return (225,105,450,228)


def systems(p,d):
    for i,(label,v) in enumerate((('HULL',d.hull),('SHIELDS',d.shield),('H2 FUEL',d.hydrogen),('QUANTUM FUEL',d.quantum),('BOOST',d.boost))):
        p.gauge(i*182,47,172,63,label,v)
    p.panel(0,119,442,264,'POWER DISTRIBUTION')
    for i,(_,label) in enumerate(POWER_GROUPS):
        y=156+(i//2)*43;x=12+(i%2)*211
        value=d.power[i] if i<len(d.power) else None
        p.status(x,y,202,26,label.upper(),value)
    p.panel(452,119,448,264,'SHIELD SECTORS')
    names=SHIELD_FACES.get(len(d.faces),())
    if names:
        for i,(label,v) in enumerate(zip(names,d.faces)):
            p.gauge(464+(i%2)*212,157+(i//2)*68,202,59,label.upper(),v)
    else:p.text(676,211,'SHIELD FACES NOT REPORTED',14,MUTED,'center')
    p.text(464,315,'DOORS',11,MUTED)
    p.text(888,315,d.doors.replace('OPENED','OPEN') if d.doors not in ('','UNSPECIFIED') else '—',13,CYAN,'e',True)
    p.text(464,345,'LOCKS',11,MUTED)
    p.text(888,345,d.locks if d.locks not in ('','UNSPECIFIED') else '—',13,CYAN,'e',True)
    p.panel(0,391,900,55,'ARMAMENT / REPORTED PRESET')
    p.text(12,431,short(d.preset or 'NOT REPORTED',45),12,CYAN,bold=True)
    p.text(888,431,f'READY {shown(d.ready)} / {shown(d.weapons)}   •   DECOYS {shown(d.decoys)}   NOISE {shown(d.noise)}',12,TEXT,'e')
    return None


def tactical(p,d):
    p.panel(0,47,215,287,'THREAT STATUS')
    lock='lock' in d.active;missile='missile' in d.active
    for y,label,active in ((92,'RADAR LOCK',lock),(157,'MISSILE',missile)):
        color=RED if active and label=='MISSILE' else GOLD if active else DIM
        p.rect(12,y,191,52,'#2c2024' if active else PANEL,color)
        p.text(21,y+13,label,12,color,bold=True)
        p.text(21,y+34,'ACTIVE' if active else 'NO ACTIVE ALERT' if d.receiving and d.misl else 'NOT REPORTED',15,color,bold=True)
    p.text(12,229,'MISL ANNUNCIATOR',10,MUTED)
    p.text(12,249,d.misl or '—',13,CYAN,bold=True,limit=24)
    p.text(12,276,'INFERRED FROM CIG MISL',10,MUTED)
    p.text(12,296,'NO CONTACT TRACKING',10,MUTED)
    p.rect(223,47,454,287,PANEL,EDGE)
    p.panel(685,47,215,287,'COUNTERMEASURES')
    for y,label,count in ((91,'DECOYS / FLARES',d.decoys),(173,'NOISE / CHAFF',d.noise)):
        p.text(697,y,label,11,MUTED)
        p.text(697,y+31,shown(count),30,CYAN if count is not None else DIM,bold=True)
        p.line(697,y+51,888,y+51,fill=GRID)
    p.gauge(697,263,191,55,'HULL',d.hull)
    labels=SHIELD_FACES.get(len(d.faces),())
    if labels:
        for i,(label,value) in enumerate(zip(labels,d.faces)):
            width=900/len(labels)-8
            p.gauge(i*(width+8),344,width,68,label.upper(),value)
    else:p.gauge(0,344,900,68,'OVERALL SHIELDS',d.shield)
    p.text(0,437,'SHIELD SECTORS • LIVE REPORTED VALUES',11,MUTED)
    return (225,49,450,283)


def risk_color(risk):
    return RED if risk.startswith(('CRITICAL','HIGH')) else GOLD if risk.startswith(('ELEVATED','MODERATE','MEDIUM')) else GREEN if risk.startswith('LOW') else DIM


def intelligence(p,d):
    p.panel(0,47,435,160,'CURRENT POSITION')
    p.text(16,88,d.system.upper() if d.system else 'SYSTEM NOT REPORTED',23,CYAN,bold=True,limit=30)
    p.text(16,123,d.current or 'Location not reported',15,TEXT,limit=42)
    p.text(16,160,'SHARD',10,MUTED)
    p.text(16,181,d.shard or 'Not reported',12,MUTED,limit=53)
    p.panel(465,47,435,160,'QUANTUM / GATE DESTINATION')
    p.text(481,88,d.destination or 'No destination reported',19,CYAN,bold=True,limit=34)
    p.text(481,120,'PHASE   '+(d.phase or '—'),13,TEXT,limit=48)
    p.text(481,160,'DISTANCE',10,MUTED);p.text(481,181,d.distance,17,CYAN,bold=True)
    p.text(884,160,'ETA',10,MUTED,'e');p.text(884,181,d.eta,17,CYAN,'e',True)
    p.line(436,126,464,126,fill=CYAN if d.destination else DIM,width=2)
    p.poly(456,120,464,126,456,132,fill=CYAN if d.destination else DIM)
    for x,label,value in ((0,'DESTINATION SYSTEM RISK',d.system_risk),(455,'DESTINATION LOCATION RISK',d.destination_risk)):
        p.panel(x,217,445,116,label)
        color=risk_color(value)
        p.text(x+15,271,value,23,color,bold=True,limit=32)
        p.line(x+15,304,x+430,304,fill=color,width=3)
    p.panel(0,343,900,103,'INTEL NETWORK')
    p.text(14,385,d.coverage,18,CYAN,bold=True)
    p.text(14,412,'Risk is based on recent reports and configured minima, not enemy radar.',12,MUTED)
    p.text(14,431,'No report or coverage does not mean safe.',12,MUTED)
    return None


def biometrics(p,d):
    p.panel(0,47,900,59,'ACTOR / BIOMETRICS')
    p.text(12,90,d.player or ('PLAYER NOT REPORTED' if d.receiving else 'NO PLAYER CONNECTED'),16,CYAN,bold=True,limit=68)
    for i,(label,value) in enumerate((('HEALTH',d.health),('FOOD',d.food),('HYDRATION',d.water),('OXYGEN',d.oxygen))):
        x=i*227
        p.panel(x,116,219,207,label)
        p.arc(x+37,149,145,145,135,270,GRID,9)
        if value is not None and value:p.arc(x+37,149,145,145,135,270*value/100,level_color(value),9)
        p.text(x+109.5,217,shown(value,'%'),30,level_color(value),'center',True)
        p.text(x+109.5,278,'NOT REPORTED' if value is None else 'REPORTED',10,MUTED,'center')
    p.panel(0,333,442,113,'HEART RATE')
    p.text(15,393,shown(d.heart,' BPM'),30,CYAN if d.heart is not None else DIM,bold=True)
    p.panel(452,333,448,113,'PLAYER CONTEXT')
    p.text(465,385,d.role or 'NOT REPORTED',20,CYAN,bold=True)
    p.text(465,422,'STAMINA NOT EXPOSED BY TELEMETRY',11,MUTED)
    return None


DRAW={'FLIGHT':flight,'SYSTEMS':systems,'TACTICAL':tactical,'INTEL':intelligence,'BIOMETRICS':biometrics}


def draw_display(p,page,data,flash=False):
    draw_header(p,data);geometry=DRAW[page](p,data);draw_warning(p,data,flash)
    return geometry


COMMON_FIELDS=('receiving','mode','profile','vehicle','model','seated_missing','role','kind','master_mode','active')
PAGE_FIELDS={
    'FLIGHT':('speed','radar_altitude','vertical_speed','heading','hull','shield','hydrogen','quantum','boost','faces','power','decoys','noise'),
    'SYSTEMS':('hull','shield','hydrogen','quantum','boost','power','faces','doors','locks','preset','ready','weapons','decoys','noise'),
    'TACTICAL':('heading','misl','hull','shield','faces','decoys','noise'),
    'INTEL':('system','current','destination','phase','distance','eta','shard','system_risk','destination_risk','coverage'),
    'BIOMETRICS':('player','health','food','water','oxygen','heart'),
}


def view_key(page,data):
    return tuple(getattr(data,k) for k in (*COMMON_FIELDS,*PAGE_FIELDS[page]))


class InstrumentDisplay(tk.Canvas):
    def __init__(self,parent,catalogue):
        super().__init__(parent,bg=BG,highlightthickness=0,width=700,height=390)
        self.data=DisplayData();self.page='FLIGHT';self.last=None;self.draw_count=0
        self.holo=Hologram(self,catalogue=catalogue)
        self.holo_item=self.create_window(0,0,anchor='nw',window=self.holo,state='hidden')
        self.holo_geometry=None
        self.bind('<Configure>',lambda _e:self.render())
        self.bind('<Map>',lambda _e:self.render())
        self.bind('<Unmap>',lambda _e:self._unmapped())
    def _visible(self):
        return self.winfo_viewable() and self.winfo_toplevel().state() not in ('withdrawn','iconic')
    def _unmapped(self):
        self.last=None
    def update_data(self,data):
        self.data=data;self.render()
    def select(self,page):
        if page not in PAGES:raise ValueError('Unknown MFD page')
        if self.page!=page:self.page=page;self.last=None
        self.render()
    def render(self):
        if not self._visible():return
        w,h=self.winfo_width(),self.winfo_height()
        if w<30 or h<30:return
        d=self.data
        flash=any(n in CRITICAL for n in d.active) and bool(int(time.monotonic()*2)%2)
        key=(w,h,self.page,view_key(self.page,d),flash)
        if key==self.last:return
        self.last=key;self.draw_count+=1
        self.delete('art')
        p=Painter(self,w,h)
        geometry=draw_display(p,self.page,d,flash)
        if geometry is None:
            if self.holo_geometry is not None:self.itemconfigure(self.holo_item,state='hidden');self.holo_geometry=None
        else:
            x,y,width,height=geometry
            placement=(*p.coords(x,y),max(1,round(width*p.scale)),max(1,round(height*p.scale)))
            if placement!=self.holo_geometry:
                px,py,pw,ph=placement
                self.coords(self.holo_item,px,py);self.itemconfigure(self.holo_item,width=pw,height=ph,state='normal')
                self.holo_geometry=placement
            self.holo.set_vehicle(d.model,d.vehicle,seated_without_identity=d.seated_missing,
                                  heading=d.heading,shields=tuple(None if f is None else f/100 for f in d.faces))


class Cockpit(tk.Frame):
    """Optional replacement for the Dashboard only; classic pages remain accessible."""
    def __init__(self,parent,owner,catalogue):
        super().__init__(parent,bg=BG)
        self.owner=owner;self.buttons={}
        softkeys=tk.Frame(self,bg=BG);softkeys.pack(fill='x',pady=(0,8))
        for i,page in enumerate(PAGES):
            softkeys.columnconfigure(i,weight=1,uniform='mfd')
            b=tk.Button(softkeys,text=page,command=lambda p=page:self.select(p),font=('Consolas',11,'bold'),
                        bg=PANEL,fg=MUTED,activebackground='#25404a',activeforeground=TEXT,bd=0,relief='flat',
                        highlightthickness=1,highlightbackground=EDGE,highlightcolor=CYAN,pady=9,cursor='hand2')
            b.grid(row=0,column=i,sticky='ew',padx=(0,5 if i<4 else 0));self.buttons[page]=b
        self.display=InstrumentDisplay(self,catalogue);self.display.pack(fill='both',expand=True)
        actions=tk.Frame(self,bg=BG);actions.pack(fill='x',pady=(8,0))
        for label,command in (('CONNECTION',lambda:owner.show('Connection')),('SIMULATION',owner.demo),('PRE-FLIGHT',lambda:owner.show('Pre-flight'))):
            tk.Button(actions,text=label,command=command,font=('Consolas',10,'bold'),bg=PANEL,fg=CYAN,
                      activebackground='#25404a',activeforeground=TEXT,bd=0,padx=12,pady=8,cursor='hand2').pack(side='left',padx=(0,5))
        self.report=tk.Button(actions,text='REPORT INCIDENT',command=owner.manual_incident,font=('Consolas',10,'bold'),
                              bg='#352125',fg='#ff9ca0',activebackground='#683337',activeforeground=TEXT,bd=0,padx=12,pady=8,cursor='hand2')
        self.report.pack(side='right')
        self.select('FLIGHT')
    def select(self,page):
        self.display.select(page)
        for key,b in self.buttons.items():
            b.configure(bg='#233b43' if key==page else PANEL,fg=CYAN if key==page else MUTED)
    def refresh(self,c,receiving):
        self.display.update_data(collect(c,receiving))
        current=c.manual_report_context() if c.network.share else None
        self.owner._set(self.report,state='normal' if not c.network.share or (current and c.network.manual_context==current) else 'disabled')
