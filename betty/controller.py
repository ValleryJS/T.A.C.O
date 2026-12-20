"""SENTINEL session controller. UI and tests drive poll(); only gRPC I/O uses a worker."""
from collections import deque
from copy import deepcopy
import logging
import time
from . import config, preferences
from .connection import TelemetryConnection
from .engine import Engine
from .profiles import prepare
from .recorder import Recorder
from .ships import ShipClasses, load_ship_db
from .sound import FakePlayer, MixerPlayer, check_sounds
from .state import GameState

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
        'health':.87,'shields':{'level':.65},'master_mode':{'mode':'VEHICLE_MASTER_MODE_SCM','spooled':True},
        'power':{'engines':True,'powerplants':True,'shield_generators':True,'weapons':True,'coolers':True,'life_support':True,'sensors':True},
        'annunciators':{'misl':'ANNUNCIATOR_STATE_'+misl,'prox':'ANNUNCIATOR_STATE_MAJOR_ON' if diving else 'ANNUNCIATOR_STATE_NOMINAL','thr':'ANNUNCIATOR_STATE_NOMINAL','qdrv':'ANNUNCIATOR_STATE_OFF','hit':'ANNUNCIATOR_STATE_NOMINAL'},
        'flight':{'state':{'is_landed':False,'gear':'VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED' if t<4 else 'VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED'},'settings':{'ifcs_coupled':{'enabled':True,'active':True}}, 'instruments':{'speed':130 if diving else 120,'radar_altitude':max(35,175-(t-25)*30) if diving else 1200,'altitude':1800,'vertical_speed_indicator':-30 if diving else 0,'hydrogen_fuel':.12 if 17<=t<24 else .85,'quantum_fuel':.72,'atmospheric_density':.5,'boost':{'reserves':.82,'critical':False}}}}}, 'actor':{'state':{'locomotion':'ACTOR_LOCOMOTION_STATE_SEATED','crew_role':'ACTOR_CREW_ROLE_PILOT'},'vitals':{'oxygen':{'current':99,'max':100},'health':{'current':100,'max':100}}},'game':{'state':'GAME_STATE_IN_GAME'}}


class Controller:
    def __init__(self, base_settings=None, player=None, preferences_path=None):
        self.base_settings = base_settings or config.load_settings()
        self.ui_state = config.load_ui_state()
        self.preferences_path=preferences_path
        self.prefs=preferences.load(preferences_path)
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
                    self.player = FakePlayer()
                    self.audio_error = 'No audio output. Select a playback device in Settings.'
        self.player.set_master(self.ui_state['master']/100)
        for name, value in self.ui_state['volumes'].items(): self.player.set_volume(name,value/100)
        for name in self.ui_state['mutes']: self.player.set_mute(name,True)
        self.history = deque(maxlen=150)
        self.conn = None
        self.mode = 'Offline'
        self.last_frame = None
        self.demo_started = None
        self.last_demo = None
        self.version = '5.0'
        self.recorder = None
        self.configure(self.prefs['profile'])

    def _new_player(self, output):
        return MixerPlayer(config.app_path('sounds'),config.app_path('cache'),output=output)

    def save_preferences(self, **changes):
        updated={**self.prefs,**changes};preferences.save(updated,self.preferences_path);self.prefs=preferences.load(self.preferences_path)

    def select_output(self, output):
        if self.mode!='Offline':raise ValueError('Disconnect before changing the audio output.')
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
        self.player=replacement;self.output=output;self.audio_error='';self.audio_notice='';self._reset_engine()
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
        self._reset_engine()
        self.recorder=Recorder(config.app_path('Recorder'), self.schema.source.rsplit('/',1)[-1])

    def _reset_engine(self):
        self.player.stop()
        self.last_misl = None
        c=self.settings['connection']; e=self.settings['engine']
        self.state=GameState(self.fields,stale_after_s=c['stale_after_seconds'],missing_after_s=e['missing_field_after_seconds'],schema=self.schema,spike_filter=self.settings.get('spike_filter'),wing_guns=config.load_ship_classes().get('wing_guns',{}),weapon_names=config.load_weapon_names())
        self.state.full_frame = self.version == '5.0'
        self.engine=Engine(self.settings,self.player,ShipClasses(config.load_ship_classes(),self.settings['ship_classes'],load_ship_db(config.ship_db_path())))
        self.engine.on_change=lambda name,active,approx,t: self.history.appendleft((t,name,active,approx,self.mode))

    def start_live(self, version, passphrase, port=2942):
        self.stop(); self.configure(version)
        self.conn=TelemetryConnection(self.schema,port=port,passphrase=passphrase if version=='5.0' else '',require_auth=version=='5.0').start()
        self.mode='Live'

    def start_demo(self, now=None):
        self.stop(); self.configure('5.0'); self.mode='Simulation'
        self.demo_started=time.time() if now is None else now
        self.last_demo=None

    def stop(self):
        if self.conn is not None:
            self.conn.stop(); self.conn=None
        if self.recorder and self.recorder.active: self.recorder.stop()
        self.mode='Offline'; self.last_frame=None; self.demo_started=None
        self._reset_engine()

    def poll(self, now=None):
        now=time.time() if now is None else now
        if self.mode == 'Offline':
            self.player.update(now); return
        raw=[]
        if self.mode == 'Simulation':
            if self.last_demo is None or now-self.last_demo>=.045:
                raw=[(now,demo_frame(now-self.demo_started))]; self.last_demo=now
        elif self.conn:
            for i in range(40):
                item=self.conn.get(0)
                if item is None: break
                raw.append(item)
        for t,frame in raw:
            if now-t>self.settings['connection']['stale_after_seconds']: continue
            # Never continue a session's alerts on the first frame after a long gap.
            if self.last_frame is not None and t-self.last_frame>self.settings['connection']['stale_after_seconds']:
                self._reset_engine()
            self.last_frame=t
            self.state.update(frame,t)
            misl = self.state.get('missile_light')
            if misl != self.last_misl:
                # Local diagnostic only: a raw enum transition, not identity or targeting data.
                if self.mode == 'Live':
                    log.info('MISL state: %s -> %s', self.last_misl or 'NO DATA', misl or 'NO DATA')
                self.last_misl = misl
            if self.recorder and self.recorder.active: self.recorder.add(t,scrub_frame(frame))
            self.engine.tick(self.state,t)
        if self.last_frame is not None and now-self.last_frame>self.settings['connection']['stale_after_seconds']:
            self.last_frame=None; self._reset_engine()
        elif self.last_frame is not None and not raw:
            self.state.tick(now); self.engine.tick(self.state,now)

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
        self.stop()
        if hasattr(self.player,'close'): self.player.close()
