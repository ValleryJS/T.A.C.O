"""Public risk lookups and separately authorized session-only contribution.
Never accept redirects or send raw frames.

A single bounded worker handles HTTP; the UI/telemetry thread never waits for it.
No credentials, requests or game identifiers are logged or written to disk.
"""
from collections import deque
from dataclasses import dataclass, replace
import hashlib
import json
import queue
import re
import threading
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

ID = re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z')
KEY = re.compile(r'[A-Za-z0-9_-]{43}\Z')
LEVELS = ('UNKNOWN', 'ELEVATED', 'HIGH', 'CRITICAL')
MINIMUM_LEVELS = ('UNKNOWN', 'LOW', 'ELEVATED', 'HIGH', 'CRITICAL')
HEARTBEAT_INTERVAL = 60
MANUAL_KINDS = {'radar_lock':'Radar lock','missile':'Incoming missile','hostile_activity':'Hostile activity','gate_camping':'Gate camping','piracy':'Piracy'}
DEFAULT_ORIGIN = 'https://sentinel-api.redline-arsenal.net'
REFRESH = 15
EXPIRE = 30
CACHE_EXPIRE = 120


@dataclass(frozen=True)
class Scope:
    shard: str
    system: str
    location: str

    def body(self):
        return {'shard': self.shard, 'system': self.system, 'location': self.location}


def scope(shard, system, location=''):
    # Do not transmit raw shard identifiers. A stable digest allows same-shard
    # aggregation but is pseudonymous, not a guarantee of anonymity.
    if not isinstance(shard,str) or not shard or len(shard)>256 or not isinstance(system,str) or not ID.fullmatch(system):
        return None
    if not isinstance(location,str) or (location and not ID.fullmatch(location)):
        return None
    digest=hashlib.sha256(('sentinel-shard-v1:'+shard).encode('utf-8')).hexdigest()
    return Scope(digest, system, location)


def current_scope(snapshot):
    return scope(snapshot.shard_id,snapshot.current_system_id,snapshot.current_location_id) if snapshot.game_state=='IN_GAME' else None


def query_scope(destination):
    return scope(destination.shard_id,destination.system_id,destination.id) if destination else None


@dataclass(frozen=True)
class Risk:
    level: str
    total: int
    reporters: int
    radar_locks: int
    missiles: int
    last_age_seconds: int | None
    minimum_level: str = 'UNKNOWN'
    contributors: int | None = None
    manual_total: int = 0
    manual_reporters: int = 0
    manual_level: str = 'UNKNOWN'
    manual_last_age_seconds: int | None = None

    @property
    def effective_level(self):
        return max((self.level,self.manual_level,self.minimum_level), key=MINIMUM_LEVELS.index)


@dataclass(frozen=True)
class Intel:
    system: Risk
    location: Risk
    cached: bool = False
    age_seconds: int = 0


def risk(value):
    if not isinstance(value,dict) or value.get('level') not in LEVELS:
        raise ValueError('Invalid risk data')
    vals=[value.get(k) for k in ('total','reporters','radar_locks','missiles')]
    if any(type(n) is not int or not 0<=n<=1000000 for n in vals):
        raise ValueError('Invalid report counts')
    total,reporters,locks,missiles=vals
    age=value.get('last_age_seconds')
    if total!=locks+missiles or reporters>total or (total and not reporters):
        raise ValueError('Inconsistent report counts')
    if total:
        if type(age) is not int or not 0<=age<900 or value['level']=='UNKNOWN':
            raise ValueError('Invalid report age or level')
    elif age is not None or value['level']!='UNKNOWN':
        raise ValueError('Empty reports cannot establish risk')
    minimum=value.get('minimum_level','UNKNOWN')
    contributors=value.get('contributors')
    if minimum not in MINIMUM_LEVELS or (contributors is not None and
            (type(contributors) is not int or not 0<=contributors<=1000)):
        raise ValueError('Invalid risk minimum or coverage')
    mt,mr,ml,ma=(value.get('manual_total',0),value.get('manual_reporters',0),value.get('manual_level','UNKNOWN'),value.get('manual_last_age_seconds'))
    if (type(mt) is not int or type(mr) is not int or not 0<=mr<=mt<=1000000 or
            ml not in ('UNKNOWN','ELEVATED','HIGH') or
            (mt and (not mr or ml== 'UNKNOWN' or type(ma) is not int or not 0<=ma<900)) or
            (not mt and (mr or ml!='UNKNOWN' or ma is not None))):
        raise ValueError('Invalid manual report data')
    return Risk(value['level'],total,reporters,locks,missiles,age,minimum,contributors,mt,mr,ml,ma)


def parse_intel(value):
    if not isinstance(value,dict) or value.get('version')!=1:
        raise ValueError('Unsupported Intel Network response')
    return Intel(risk(value.get('system')),risk(value.get('location')))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def endpoint(value):
    if not isinstance(value,str):raise ValueError('Enter an HTTPS API origin.')
    p=urlsplit(value.strip())
    if (p.scheme not in ('http','https') or not p.hostname or p.username or p.password or
            p.path not in ('','/') or p.query or p.fragment):
        raise ValueError('Enter an HTTPS API origin without a path.')
    if p.scheme!='https' and p.hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('HTTPS is required except local development.')
    if p.port is not None and not 1<=p.port<=65535:
        raise ValueError('Invalid API port.')
    return f'{p.scheme}://{p.netloc}'


def request(origin, token, route, payload):
    if route not in ('intel','incidents','manual-incidents','heartbeat'):
        raise ValueError('Invalid route')
    headers={'Content-Type':'application/json','User-Agent':'REDLINE-SENTINEL-Intel/1'}
    # Public lookups must not expose even a valid contribution key.
    if route in ('incidents','manual-incidents','heartbeat'):
        if not isinstance(token,str) or not KEY.fullmatch(token):raise ValueError('Contribution key required')
        headers['Authorization']='Bearer '+token
    req=Request(f'{origin}/v1/{route}', data=json.dumps(payload,separators=(',',':')).encode(),
                headers=headers,method='POST')
    with build_opener(NoRedirect()).open(req, timeout=5) as response:
        body=response.read(16385)
    if len(body)>16384:
        raise ValueError('Intel response too large')
    return json.loads(body)


class IncidentTracker:
    """One report per sustained major MISL episode; no hit/kill assumptions."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.current=None
        self.since=0
        self.sent=False

    def observe(self,frame,context,now):
        vehicle=frame.get('vehicle',{}).get('state',{})
        raw=vehicle.get('annunciators',{}).get('misl')
        kind={'ANNUNCIATOR_STATE_MAJOR_ON':'radar_lock','ANNUNCIATOR_STATE_MAJOR_FLASHING':'missile',
              6:'radar_lock',5:'missile'}.get(raw) if isinstance(raw,(str,int)) else None
        current=(context,kind) if context and kind else None
        if current!=self.current:
            self.current=current;self.since=now;self.sent=False
        if current and not self.sent and now-self.since>=1:
            self.sent=True
            return {'kind':kind,**context.body()}
        return None


class Network:
    def __init__(self, send=request):
        self.send=send
        self.enabled=False;self.share=False;self.coverage=False;self.origin='';self.token=''
        self.generation=0;self.thread=None;self.results=queue.Queue()
        self.pending=deque(maxlen=8);self.tracker=IncidentTracker()
        self.manual_pending=deque(maxlen=4);self.manual_context=None;self.manual_status='Off';self.next_manual=0
        self.next_lookup=0;self.lookup=None;self.cached=None;self.cache_at=0;self.min_lookup=0
        self.current_lookup=None;self.current_cached=None;self.current_at=0;self.current_next=0;self.current_failed=False
        self.current_notice=None;self.current_notice_until=0
        self.lookup_failed=False
        self.status='Disabled (local-only)'
        self.report_status='Off'
        self.heartbeat_status='Off';self.presence_context=None;self.next_heartbeat=0

    def enable(self, origin=DEFAULT_ORIGIN):
        origin=endpoint(origin)
        if self.enabled and origin==self.origin:
            return
        self.disable()
        self.enabled=True;self.origin=origin
        self.status='Public lookup enabled; waiting for live telemetry'

    def enable_reporting(self, token, coverage=False):
        if not self.enabled:raise ValueError('Enable Intel lookup before contributing reports.')
        token=token.strip()
        if not KEY.fullmatch(token):raise ValueError('Enter an issued 43-character reporting key.')
        self.disable_reporting()
        self.share=True;self.token=token;self.coverage=bool(coverage)
        self.heartbeat_status='Waiting for eligible live telemetry' if self.coverage else 'Off'
        self.report_status='Waiting for inferred incident'
        self.manual_status='Waiting for live location'

    def disable_reporting(self):
        # Drop pending events and invalidate in-flight results. Public lookup
        # remains enabled and its scoped, still-fresh aggregate remains usable.
        self.generation+=1
        self.share=False;self.coverage=False;self.token=''
        self.pending.clear();self.tracker.reset();self.next_lookup=0
        self.manual_pending.clear();self.manual_context=None;self.manual_status='Off';self.next_manual=0
        self.report_status='Off'
        self.heartbeat_status='Off';self.presence_context=None;self.next_heartbeat=0

    def disable(self):
        self.generation+=1
        self.enabled=False;self.share=False;self.coverage=False;self.origin='';self.token=''
        self.clear_session();self.status='Disabled (local-only)'

    def clear_session(self):
        self.generation+=1
        self.lookup=None;self.cached=None;self.cache_at=0;self.next_lookup=0;self.lookup_failed=False
        self.current_lookup=None;self.current_cached=None;self.current_at=0;self.current_next=0;self.current_failed=False
        self.current_notice=None;self.current_notice_until=0
        self.pending.clear();self.tracker.reset()
        self.manual_pending.clear();self.manual_context=None;self.manual_status='Ready' if self.share else 'Off'
        if self.enabled:self.status='Public lookup enabled; waiting for live telemetry'
        self.report_status='Waiting for inferred incident' if self.share else 'Off'
        self.heartbeat_status='Waiting for eligible live telemetry' if self.coverage else 'Off'
        self.presence_context=None;self.next_heartbeat=0

    def observe(self,frame,snapshot,now):
        if not self.enabled or not self.share:
            return
        context=current_scope(snapshot)
        if context!=self.manual_context:
            self.manual_pending.clear();self.manual_context=context
            self.manual_status='Ready' if context else 'Waiting for live location'
        # Coarse current-system presence only; never send a location or coordinates.
        eligible=(self.coverage and snapshot.game_state=='IN_GAME' and
                  bool(frame.get('vehicle',{}).get('state',{})))
        self.presence_context=scope(snapshot.shard_id,snapshot.current_system_id) if eligible else None
        incident=self.tracker.observe(frame,context,now)
        if incident:self.pending.append((time.monotonic(),incident))

    def manual_report(self,snapshot,kind,now=None):
        now=time.monotonic() if now is None else now
        context=current_scope(snapshot)
        if not self.enabled or not self.share or not self.token:
            raise ValueError('Enable reporting with an issued key in Intel first.')
        if not context or context!=self.manual_context:
            raise ValueError('Current live system and shard are required.')
        if kind not in MANUAL_KINDS:raise ValueError('Unknown incident type.')
        if now<self.next_manual or len(self.manual_pending)>=self.manual_pending.maxlen:
            raise ValueError('Please wait before submitting another report.')
        self.next_manual=now+15
        self.manual_pending.append((now,context,{'kind':kind,**context.body()}))
        self.manual_status='Queued manual report'

    def _visible(self,value,at,failed,now):
        age=max(0,int(now-at))
        if not self.enabled or not value or age>=CACHE_EXPIRE:return None
        return replace(value,cached=failed or age>=EXPIRE,age_seconds=age)

    def result_for(self,destination,now=None):
        now=time.monotonic() if now is None else now
        if self.lookup==query_scope(destination):
            return self._visible(self.cached,self.cache_at,self.lookup_failed,now)
        return None

    def current_result(self,now=None):
        now=time.monotonic() if now is None else now
        return self._visible(self.current_cached,self.current_at,self.current_failed,now)

    def tick(self,destination,live,now=None,current=None):
        now=time.monotonic() if now is None else now
        if not live:current=None
        if current!=self.current_lookup:
            self.current_lookup=current;self.current_cached=None;self.current_at=0
            self.current_failed=False;self.current_next=0;self.current_notice=None;self.current_notice_until=0
        while True:
            try:gen,kind,context,result=self.results.get_nowait()
            except queue.Empty:break
            if gen!=self.generation or not self.enabled:continue
            if result is None:
                if kind=='intel' and self.lookup==context:
                    self.status='Risk lookup unavailable; recent cache may be shown';self.lookup_failed=True
                elif kind=='current' and self.current_lookup==context:self.current_failed=True
                elif kind=='incidents':self.report_status='Unavailable or key denied'
                elif kind=='heartbeat':self.heartbeat_status='Unavailable or key denied'
                elif kind=='manual-incidents':self.manual_status='Report failed / key denied / API update required'
            elif kind=='intel' and self.lookup==context:
                self.cached=result;self.cache_at=now;self.lookup_failed=False;self.status='Live Intel received'
            elif kind=='current' and self.current_lookup==context:
                old=self.current_cached
                before=old.location.effective_level if old and context.location else old.system.effective_level if old else 'UNKNOWN'
                after=result.location.effective_level if context.location else result.system.effective_level
                if old and now-self.current_at<CACHE_EXPIRE and MINIMUM_LEVELS.index(after)>MINIMUM_LEVELS.index(before) and after in ('ELEVATED','HIGH','CRITICAL'):
                    self.current_notice=after;self.current_notice_until=now+5
                self.current_cached=result;self.current_at=now;self.current_failed=False
            elif kind=='incidents':
                self.report_status='Submitted (or duplicate/limited)'
            elif kind=='manual-incidents':
                self.manual_status='Manual report accepted' if result else 'Duplicate or rate limited'
                if result:self.next_lookup=0
            elif kind=='heartbeat':
                self.heartbeat_status='Sharing system coverage' if result else 'Coverage limited'
        if not self.enabled:return
        if not live:
            if self.lookup or self.pending or self.tracker.current or self.presence_context or self.manual_pending or self.manual_context:
                self.clear_session()
            self.status='Public lookup enabled; waiting for live telemetry'
            return
        requested=query_scope(destination)
        if requested!=self.lookup:
            self.lookup=requested;self.cached=None;self.next_lookup=0;self.lookup_failed=False
        if self.thread and self.thread.is_alive():return
        while self.pending and now-self.pending[0][0]>10:self.pending.popleft()
        while self.manual_pending and (now-self.manual_pending[0][0]>10 or self.manual_pending[0][1]!=self.manual_context):
            self.manual_pending.popleft();self.manual_status='Manual report expired or location changed'
        if self.manual_pending and self.share:
            _,context,payload=self.manual_pending.popleft();route='manual-incidents'
        elif self.pending and self.share:
            _,payload=self.pending.popleft();route='incidents';context=None
        elif requested and now>=max(self.next_lookup,self.min_lookup):
            payload=requested.body();route='intel';context=requested;self.next_lookup=now+REFRESH;self.min_lookup=now+2
        elif current and now>=max(self.current_next,self.min_lookup):
            payload=current.body();route='current';context=current;self.current_next=now+REFRESH;self.min_lookup=now+2
        elif self.share and self.coverage and self.presence_context and now>=self.next_heartbeat:
            payload={'shard':self.presence_context.shard,'system':self.presence_context.system}
            route='heartbeat';context=self.presence_context;self.next_heartbeat=now+HEARTBEAT_INTERVAL
        else:
            if not requested and not current and not self.share:self.status='Waiting for known destination and shard ID'
            return
        gen=self.generation;origin=self.origin;token=self.token if route not in ('intel','current') else ''
        def work():
            try:
                result=self.send(origin,token,'intel' if route=='current' else route,payload)
                result=parse_intel(result) if route in ('intel','current') else result['accepted'] if isinstance(result,dict) and type(result.get('accepted')) is bool else None
            except Exception:
                result=None
            self.results.put((gen,route,context,result))
        self.thread=threading.Thread(target=work,daemon=True,name='sentinel-intel-network')
        self.thread.start()
