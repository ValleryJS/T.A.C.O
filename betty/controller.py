"""SENTINEL session controller. UI and tests drive poll(); only gRPC I/O uses a worker."""
from collections import deque
from copy import deepcopy
import logging
import time
import queue
import threading
from . import config, preferences, personalization
from .connection import TelemetryConnection
from .engine import Engine
from .profiles import prepare
from .recorder import Recorder
from .ships import ShipClasses, load_ship_db
from .sound import FakePlayer, MixerPlayer
from .state import GameState
from .intel import Snapshot, snapshot
from .jump_capture import JumpCapture
from .intel_network import Network, endpoint, current_scope
from .dashboard import Pilot, snapshot as pilot_snapshot
from .alerting import AlertMonitor, CUE_FILES, CUE_PREFIX, AlertView, AlertRow, ADVISORY

log = logging.getLogger('betty')


def scrub_frame(frame):
    """Record only fields used by warning rules; omit game/user identity, economy, location and missions."""
    out = {}
    v = frame.get('vehicle', {}).get('state')
    if isinstance(v, dict):
        keys = ['class_name', 'type', 'annunciators', 'flight', 'power', 'shields', 'health', 'master_mode']
        out['vehicle'] = {'state': {k:deepcopy(v[k]) for k in keys if k in v}}
        q = v.get('quantum_travel', {})
        if 'state' in q:
            out['vehicle']['state']['quantum_travel'] = {'state':q['state']}
    w = frame.get('weapons', {})
    if w:
        out['weapons'] = {k:deepcopy(w[k]) for k in ('weapons','countermeasures') if k in w}
    a = frame.get('actor', {})
    if a:
        out['actor'] = {'state': {k:a.get('state',{})[k] for k in ('locomotion','crew_role') if k in a.get('state',{})}, 'vitals': {k:deepcopy(a.get('vitals',{})[k]) for k in ('oxygen','health') if k in a.get('vitals',{})}}
    if 'game' in frame:
        out['game'] = {k:frame['game'][k] for k in ('state','menu_open') if k in frame['game']}
    return out


def demo_frame(elapsed):
    """Deterministic game-shaped test flight; never connects to the game."""
    # A calm baseline, then gear transition, inferred lock, inbound warning, fuel and terrain.
    t = elapsed % 40
    misl = ('MAJOR_FLASHING' if 8 <= t < 15 else
            'MAJOR_ON' if 5 <= t < 8 or 15 <= t < 17 else 'NOMINAL')
    diving = 25 <= t < 30
    return {'vehicle':{'state':{'name':'Anvil F8C Lightning (simulation)', 'class_name':'ANVL_Lightning_F8C', 'type':'VEHICLE_TYPE_SPACESHIP',
        'health':.87,'shields':{'level':.65,'faces':[.94,1.,.12 if 8<=t<15 else .65,.45]},'master_mode':{'mode':'VEHICLE_MASTER_MODE_SCM','spooled':True},
        'power':{'engines':True,'powerplants':True,'shield_generators':True,'weapons':True,'coolers':True,'life_support':True,'sensors':True,'gravity_generators':True,'shield_emitters':True},'doors':{'open_state':'DOOR_OPEN_STATE_CLOSED','lock_state':'DOOR_LOCK_STATE_LOCKED'},
        'annunciators':{'misl':'ANNUNCIATOR_STATE_'+misl,'prox':'ANNUNCIATOR_STATE_MAJOR_ON' if diving else 'ANNUNCIATOR_STATE_NOMINAL','thr':'ANNUNCIATOR_STATE_NOMINAL','qdrv':'ANNUNCIATOR_STATE_OFF','hit':'ANNUNCIATOR_STATE_NOMINAL'},
        'flight':{'state':{'is_landed':False,'gear':'VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED' if t<4 else 'VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED'},'settings':{'ifcs_coupled':{'enabled':True,'active':True}}, 'instruments':{'heading':(t*9)%360,'speed':130 if diving else 120,'radar_altitude':max(35,175-(t-25)*30) if diving else 1200,'altitude':1800,'vertical_speed_indicator':-30 if diving else 0,'hydrogen_fuel':.12 if 17<=t<24 else .85,'quantum_fuel':.72,'atmospheric_density':.5,'boost':{'reserves':.82,'critical':False}}}}}, 'weapons':{'preset_name':'Simulation group','weapons':[{'name':'Simulated repeater','is_powered':True,'ready_to_fire':True,'contained_in_preset':True},{'name':'Simulated cannon','is_powered':True,'ready_to_fire':False,'contained_in_preset':False}],'countermeasures':[{'type':'COUNTERMEASURE_TYPE_DECOY','amount':28},{'type':'COUNTERMEASURE_TYPE_NOISE','amount':10}]}, 'actor':{'state':{'locomotion':'ACTOR_LOCOMOTION_STATE_SEATED','crew_role':'ACTOR_CREW_ROLE_PILOT','player_name':'Simulation Pilot'},'vitals':{'oxygen':{'current':99,'max':100},'health':{'current':100,'max':100},'hunger':{'current':82,'max':100},'thirst':{'current':71,'max':100},'heart_rate':76}},'game':{'state':'GAME_STATE_IN_GAME'}}


class Controller:
    def __init__(self, base_settings=None, player=None, preferences_path=None):
        self.base_settings = base_settings or config.load_settings()
        self.ui_state = config.load_ui_state()
        self.preferences_path=preferences_path
        self.prefs=preferences.load(preferences_path)
        self._managed_audio=player is None
        self._audio_check_at=time.monotonic()+5
        self._audio_thread=None
        self._audio_results=queue.Queue()
        self._audio_lock=threading.Lock()
        self._audio_closed=False
        self.audio_error = ''
        self.audio_notice = ''
        self.output = self.prefs['output']
        if player is not None:
            self.player = player
        else:
            try:
                self.player = self._new_player(self.output)
            except Exception as exc:
                log.warning('Audio output unavailable: %s',type(exc).__name__)
                try:
                    if self.output=='System default':raise exc
                    self.player=self._new_player('System default');self.output='System default'
                    self.audio_notice='Saved playback device unavailable. Using system default.'
                except Exception:
                    self.player = FakePlayer(history_limit=128)
                    self.audio_error = 'No audio output. Select a playback device in Settings.'
        self.profile_context=('','Any seat');self.active_profile=None
        self.player.set_master(self.ui_state['master']/100)
        self._apply_mixer()
        for name, value in self.ui_state['volumes'].items(): self.player.set_volume(name,value/100)
        for name in self.ui_state['mutes']: self.player.set_mute(name,True)
        self.history = deque(maxlen=150)
        self.conn = None
        self.mode = 'Offline'
        self.last_frame = None
        self.processed_frames=0;self.stale_frames=0;self.processing_lag_ms=None
        self.demo_started = None
        self.last_demo = None
        self.version = '5.0'
        self.recorder = None
        self.jump_capture = JumpCapture()
        self.network = Network()
        if self.prefs['intel_lookup']:self.network.enable(self.prefs['intel_origin'])
        self.configure(self.prefs['profile'])

    def _new_player(self, output):
        return MixerPlayer(config.app_path('sounds'),config.app_path('cache'),output=output)

    def save_preferences(self, **changes):
        updated={**self.prefs,**changes};preferences.save(updated,self.preferences_path);self.prefs=preferences.load(self.preferences_path);self._apply_mixer()

    def _apply_mixer(self):
        self.active_profile=personalization.resolve(self.prefs['vehicle_profiles'],*self.profile_context)
        self.player.bus_gains={k:v/100 for k,v in self.prefs['audio_buses'].items()}
        self.player.profile_gains={k:v/100 for k,v in self.active_profile['gains'].items()} if self.active_profile else {}

    def set_intel_lookup(self, enabled, origin=None):
        origin=endpoint(self.prefs['intel_origin'] if origin is None else origin)
        self.save_preferences(intel_lookup=bool(enabled),intel_origin=origin)
        if enabled:self.network.enable(origin)
        else:self.network.disable()

    def select_output(self, output):
        if self.mode!='Offline':raise ValueError('Disconnect before changing the audio output.')
        if self._audio_thread is not None and self._audio_thread.is_alive():raise ValueError('Audio recovery is running. Please retry in a moment.')
        self._accept_audio_recovery()
        if output==self.output and not self.audio_error and isinstance(self.player,MixerPlayer):
            self.save_preferences(output=output);self.audio_notice='';return
        # Open the replacement before closing the current stream. A failed selection leaves the old player intact.
        replacement=self._new_player(output)
        try:self.save_preferences(output=output)
        except Exception:replacement.close();raise
        old=self.player
        replacement.set_master(old.master)
        for name,value in old.volumes.items():replacement.set_volume(name,value)
        for name in old.mutes:replacement.set_mute(name,True)
        self.player=replacement;self._apply_mixer();self.output=output;self.audio_error='';self.audio_notice='';self._audio_check_at=time.monotonic()+5;self._warm_audio();self._reset_engine()
        try:
            old.stop()
            if hasattr(old,'close'):old.close()
        except Exception:log.warning('Previous output could not be closed cleanly.')

    def set_experimental(self, enabled):
        if self.mode!='Offline':raise ValueError('Disconnect before changing warning rules.')
        self.save_preferences(experimental=bool(enabled));self.configure(self.version)

    def configure(self, version):
        self.version=version
        self.settings,self.fields,self.schema=prepare(self.base_settings,version,experimental=self.prefs['experimental'])
        # Ship tables and descriptors are static for the configured session. Reset only
        # runtime state after disconnect or frame gaps, not the database on every reset.
        self._ship_table=config.load_ship_classes();self._weapon_names=config.load_weapon_names()
        self._ship_classes=ShipClasses(self._ship_table,self.settings['ship_classes'],load_ship_db(config.ship_db_path()))
        self._warm_audio()
        self._reset_engine()
        self.recorder=Recorder(config.app_path('Recorder'), self.schema.source.rsplit('/',1)[-1])

    def _critical_sounds(self):
        names=('pull_up','missile','chaff','lock','terrain','sink_rate','pilot_online','hull_critical','shield_critical','oxygen_critical','health_critical')
        return [self.settings['alerts'][n]['sound'] for n in names if n in self.settings['alerts']]+list(CUE_FILES.values())

    def _warm_audio(self):
        if hasattr(self.player,'preload'):self.player.preload(self._critical_sounds())

    def _accept_audio_recovery(self):
        try:replacement=self._audio_results.get_nowait()
        except queue.Empty:return
        if replacement is None:return  # failed attempt; retry on the next bounded interval
        old=self.player
        replacement.set_master(old.master)
        for name,value in old.volumes.items():replacement.set_volume(name,value)
        for name in old.mutes:replacement.set_mute(name,True)
        self.player=replacement;self._apply_mixer();self.engine.player=replacement
        self.audio_error='';self.audio_notice='Selected audio output recovered.'
        # Do not recreate the engine or replay an obsolete warning. Its active loop
        # will resume on the next tick and existing warning cooldowns are retained.
        log.info('audio output recovered')

    def _poll_audio(self):
        if not self._managed_audio or self._audio_closed:return
        # Only adopt a result after the worker finishes, so a manual selection
        # or a later retry cannot race a result still being enqueued.
        if self._audio_thread is not None and self._audio_thread.is_alive():return
        self._accept_audio_recovery()
        now=time.monotonic()
        if now<self._audio_check_at:return
        self._audio_check_at=now+5
        stream=getattr(self.player,'stream',None)
        try:active=stream is not None and stream.active
        except Exception:active=False
        if active:return
        self.audio_error='Audio output unavailable. Retrying the selected device…'
        # Device open/close can block in the host driver. Do it off the telemetry/Tk
        # thread and retry the selected endpoint only, never silently reroute live audio.
        self._audio_check_at=now+10
        old=self.player;output=self.output;warm=self._critical_sounds()
        def recover():
            replacement=None
            try:
                if hasattr(old,'close'):old.close()
                replacement=self._new_player(output)
                if hasattr(replacement,'preload'):replacement.preload(warm)
            except Exception:
                if replacement is not None and hasattr(replacement,'close'):
                    try:replacement.close()
                    except Exception:pass
                replacement=None
            with self._audio_lock:
                if not self._audio_closed:
                    self._audio_results.put(replacement);return
            if replacement is not None and hasattr(replacement,'close'):
                try:replacement.close()
                except Exception:pass
        self._audio_thread=threading.Thread(target=recover,daemon=True,name='audio-recovery');self._audio_thread.start()

    def _reset_engine(self):
        self.player.stop()
        self.last_misl = None
        self.intel = Snapshot()
        self.pilot = Pilot()
        self.profile_context=('','Any seat');self._apply_mixer()
        c=self.settings['connection']; e=self.settings['engine']
        self.state=GameState(self.fields,stale_after_s=c['stale_after_seconds'],missing_after_s=e['missing_field_after_seconds'],schema=self.schema,spike_filter=self.settings.get('spike_filter'),wing_guns=self._ship_table.get('wing_guns',{}),weapon_names=self._weapon_names)
        self.state.full_frame = self.version == '5.0'
        self.alert_monitor=AlertMonitor();self.alert_view=None
        self.engine=Engine(self.settings,self.player,self._ship_classes)
        self.engine.on_change=lambda name,active,approx,t: self.history.appendleft((t,name,active,approx,self.mode))

    def start_live(self, version, passphrase, port=2942):
        self.stop(); self.configure(version)
        self.conn=TelemetryConnection(self.schema,port=port,passphrase=passphrase if version=='5.0' else '',require_auth=version=='5.0').start()
        self.mode='Live'
        self.processed_frames=0;self.stale_frames=0;self.processing_lag_ms=None

    def start_demo(self, now=None):
        self.stop(); self.configure('5.0'); self.mode='Simulation'
        self.processed_frames=0;self.stale_frames=0;self.processing_lag_ms=None
        self.demo_started=time.time() if now is None else now
        self.last_demo=None

    def start_jump_capture(self):
        if not self.can_capture_jump():
            raise ValueError('Connect to live 5.0 telemetry before starting a jump capture.')
        self.jump_capture.start()

    def can_capture_jump(self):
        return (self.mode == 'Live' and self.version == '5.0' and self.conn is not None
                and self.conn.status == 'CONNECTED' and self.last_frame is not None)

    def manual_report_context(self):
        if not self.can_capture_jump():return None
        if time.time()-self.last_frame>self.settings['connection']['stale_after_seconds']:return None
        return current_scope(self.intel)

    def report_manual(self,kind,expected):
        current=self.manual_report_context()
        if not current or current!=expected:raise ValueError('Live location changed or telemetry is stale. Please retry.')
        self.network.manual_report(self.intel,kind)

    def stop(self):
        self.jump_capture.stop('session stopped')
        self.network.clear_session()
        if self.conn is not None:
            self.conn.stop(); self.conn=None
        if self.recorder and self.recorder.active: self.recorder.stop()
        self.mode='Offline'; self.last_frame=None; self.demo_started=None
        self._reset_engine()

    def poll(self, now=None):
        now=time.time() if now is None else now
        self._poll_audio()
        if self.mode == 'Offline':
            self.player.update(now); return
        raw=[]
        if self.mode == 'Simulation':
            if self.last_demo is None or now-self.last_demo>=.045:
                raw=[(now,demo_frame(now-self.demo_started))]; self.last_demo=now
        elif self.conn:
            if isinstance(self.conn,TelemetryConnection):self.conn.check_stalled()
            for i in range(40):
                item=self.conn.get(0)
                if item is None: break
                raw.append(item)
        for t,frame in raw:
            if now-t>self.settings['connection']['stale_after_seconds']:
                self.stale_frames+=1;continue
            self.processed_frames+=1
            self.processing_lag_ms=max(0,(now-t)*1000)
            # Never continue a session's alerts on the first frame after a long gap.
            gap = self.last_frame is not None and t-self.last_frame>self.settings['connection']['stale_after_seconds']
            if gap:
                self.network.clear_session()
                self._reset_engine()
            self.last_frame=t
            self.state.update(frame,t)
            self.pilot=pilot_snapshot(frame) if self.version=='5.0' else Pilot()
            if self.version == '5.0' and self.mode == 'Live':
                if self.jump_capture.active:
                    self.jump_capture.observe(frame, gap=gap)
                prior=self.intel
                self.intel=snapshot(frame,prior)
                self.network.observe(frame,self.intel,t)
                if (prior.game_state,prior.quantum_state)!=(self.intel.game_state,self.intel.quantum_state):
                    # Only known enums; no destination name/ID, shard or raw frame.
                    log.info('Intel telemetry game=%s quantum=%s',self.intel.game_state or 'not supplied',
                             self.intel.quantum_state or 'not supplied')
            misl = self.state.get('missile_light')
            if misl != self.last_misl:
                # Local diagnostic only: a raw enum transition, not identity or targeting data.
                if self.mode == 'Live':
                    log.info('MISL state: %s -> %s', self.last_misl or 'NO DATA', misl or 'NO DATA')
                self.last_misl = misl
            if self.recorder and self.recorder.active: self.recorder.add(t,scrub_frame(frame))
            identity=personalization.context(frame,self.pilot)
            if identity!=self.profile_context:
                self.profile_context=identity;self._apply_mixer()
            self.engine.tick(self.state,t)
        if self.jump_capture.active and self.mode == 'Live' and self.conn:
            self.jump_capture.transport(self.conn.status, self.last_frame is not None and
                                        now-self.last_frame<=self.settings['connection']['stale_after_seconds'])
        if self.mode != 'Live' or (self.conn and self.conn.status != 'CONNECTED'):
            self.intel = Snapshot()
            if self.mode!='Simulation':
                self.pilot=Pilot()
                if self.profile_context!=('','Any seat'):
                    self.profile_context=('','Any seat');self._apply_mixer()
        if self.last_frame is not None and now-self.last_frame>self.settings['connection']['stale_after_seconds']:
            self.last_frame=None;self.processing_lag_ms=None;self._reset_engine()
        elif self.last_frame is not None and not raw:
            self.state.tick(now); self.engine.tick(self.state,now)
        self.network.tick(self.intel.destination, self.mode=='Live' and self.version=='5.0'
                          and self.conn is not None and self.conn.status=='CONNECTED'
                          and self.last_frame is not None, current=current_scope(self.intel) if self.prefs['current_intel'] else None)
        receiving=self.last_frame is not None and (self.mode=='Simulation' or
            self.mode=='Live' and self.conn is not None and self.conn.status=='CONNECTED'
            and self.intel.game_state not in ('LOADING','FRONT_END'))
        self.alert_view=self.alert_monitor.update(self.engine,now,self.prefs,self.player,receiving=receiving)
        if (receiving and self.mode=='Live' and self.prefs['current_intel'] and self.prefs['alert_info'] and
                self.alert_view is None and self.network.current_notice and time.monotonic()<self.network.current_notice_until):
            self.alert_view=AlertView((AlertRow('intel_escalation',ADVISORY,'LOCAL RISK INCREASED',
                                               self.network.current_notice+' • Intel Network reports'),))

    def preview_alert_cue(self,level):
        if self.mode!='Offline':raise ValueError('Disconnect or stop simulation before previewing sounds.')
        if level not in CUE_FILES:raise ValueError('Unknown alert cue.')
        name='preview_'+CUE_PREFIX+level
        self.player.set_volume(name,self.prefs['alert_volume']/100)
        self.player.play_once(name,CUE_FILES[level],time.time())

    def preview(self,name):
        if self.mode!='Offline': raise ValueError('Disconnect or stop simulation before previewing sounds.')
        sound=self.settings['alerts'][name]['sound']
        if name=='weapon_inop': sound=['weapons/size_5.wav','weapons/m7a.wav','weapons/inop.wav']
        preview='preview_'+name
        self.player.set_volume(preview,self.player.volumes.get(name,1.0))
        self.player.play_once(preview,sound,time.time())

    def volume(self, name, pct):
        pct=round(float(pct))
        if name=='master': self.ui_state['master']=pct; self.player.set_master(pct/100)
        else: self.ui_state['volumes'][name]=pct; self.player.set_volume(name,pct/100)
        config.save_ui_state(self.ui_state)

    def mute(self,name,enabled):
        self.player.set_mute(name,enabled)
        self.ui_state['mutes']=sorted(self.player.mutes)
        config.save_ui_state(self.ui_state)

    def close(self):
        self.network.disable()
        with self._audio_lock:
            self._audio_closed=True
            try:pending=self._audio_results.get_nowait()
            except queue.Empty:pending=None
        if pending is not None and hasattr(pending,'close'):
            try:pending.close()
            except Exception:pass
        self.stop()
        if hasattr(self.player,'close'):
            try:self.player.close()
            except Exception:log.warning('Audio driver did not close cleanly.')
