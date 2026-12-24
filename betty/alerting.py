"""Presentation and optional supplemental cues for already-confirmed alerts.

No new warning rules, game actions, telemetry fields, or remote reports. The
existing engine is authoritative. Extra cues never interrupt voice or loops.
"""
from dataclasses import dataclass

# Severity is a UI classification, not a change to the warning engine priority.
CRITICAL = 'critical'
CAUTION = 'caution'
ADVISORY = 'advisory'
LEVELS = (CRITICAL, CAUTION, ADVISORY)
LEVEL_NAMES = {CRITICAL:'MASTER WARNING', CAUTION:'MASTER CAUTION', ADVISORY:'ADVISORY'}
COLORS = {CRITICAL:'ff6969', CAUTION:'efb15c', ADVISORY:'83d3df'}
CUE_FILES = {level:f'sentinel/alerts/{name}.wav' for level,name in
             ((CRITICAL,'master_warning'),(CAUTION,'master_caution'),(ADVISORY,'advisory'))}
CUE_PREFIX = 'sentinel_alert_'
INFO_SECONDS = 3.0
CUE_EXPIRY = 2.5
CUE_COOLDOWN = 3.0
MAX_ROWS = 3


# Explicit selection: ordinary engine status confirmations are not warnings.
# Shield/hull/oxygen/health use their existing validated rule thresholds.
CATALOGUE = {
    'pull_up':(CRITICAL,'PULL UP','Terrain impact risk'),
    'missile':(CRITICAL,'INCOMING MISSILE','MISL inbound alert (inferred)'),
    'terrain':(CRITICAL,'TERRAIN','Terrain proximity warning'),
    'drives_critical':(CRITICAL,'PRIMARY DRIVES CRITICAL','Major propulsion indication'),
    'hull_critical':(CRITICAL,'HULL CRITICAL','Hull integrity below threshold'),
    'shield_critical':(CRITICAL,'SHIELDS CRITICAL','Shield integrity below threshold'),
    'oxygen_critical':(CRITICAL,'OXYGEN CRITICAL','Oxygen below threshold'),
    'health_critical':(CRITICAL,'HEALTH CRITICAL','Health below threshold'),
    'hit':(CRITICAL,'UNDER ATTACK','Hit indication reported'),
    'lock':(CAUTION,'RADAR LOCK','MISL lock alert (inferred)'),
    'sink_rate':(CAUTION,'SINK RATE','Excessive measured descent'),
    'too_low_gear':(CAUTION,'DEPLOY LANDING GEAR','Low and slow with gear retracted'),
    'surfaces_warning':(CAUTION,'CONTROL SURFACES','Control surface warning'),
    'drives_damaged':(CAUTION,'PRIMARY DRIVES DAMAGED','Minor propulsion indication'),
    'weapon_inop':(CAUTION,'WEAPON INOP','Weapon loss detected'),
    'power_fault':(CAUTION,'POWER SYSTEM','Major annunciator (experimental)'),
    'cooling_fault':(CAUTION,'COOLING SYSTEM','Major annunciator (experimental)'),
    'radar_fault':(CAUTION,'RADAR / SENSORS','Major annunciator (experimental)'),
    'shield_fault':(CAUTION,'SHIELD SYSTEM','Major annunciator (experimental)'),
    'weapon_fault':(CAUTION,'WEAPON SYSTEM','Major annunciator (experimental)'),
    'quantum_fault':(CAUTION,'QUANTUM DRIVE','Major annunciator (experimental)'),
    'bingo_fuel':(CAUTION,'BINGO HYDROGEN','Hydrogen fuel below threshold'),
    'bingo_quantum':(CAUTION,'BINGO QUANTUM','Quantum fuel below threshold'),
    'boost_low':(CAUTION,'BOOST LOW','Boost reserve warning'),
    'flares_out':(CAUTION,'BINGO FLARES','No decoys remaining'),
    'chaff_out':(CAUTION,'BINGO CHAFF','No noise charges remaining'),
    'flares_low':(CAUTION,'FLARES LOW','Decoy reserve warning'),
    'chaff_low':(CAUTION,'CHAFF LOW','Noise charge reserve warning'),
    'proximity':(CAUTION,'PROXIMITY','Proximity indication reported'),
    'touchdown':(ADVISORY,'TOUCHDOWN','Landing confirmed'),
    'takeoff':(ADVISORY,'TAKEOFF','Takeoff confirmed'),
    'gear_up':(ADVISORY,'LANDING GEAR UP','Gear retraction confirmed'),
    'gear_down':(ADVISORY,'LANDING GEAR DOWN','Gear deployment confirmed'),
    'quantum_complete':(ADVISORY,'QUANTUM COMPLETE','Quantum travel ended'),
}


@dataclass(frozen=True)
class AlertRow:
    name:str
    severity:str
    title:str
    detail:str
    approximate:bool=False


@dataclass(frozen=True)
class AlertView:
    rows:tuple[AlertRow,...]
    extra:int=0
    preview:bool=False

    @property
    def severity(self):return self.rows[0].severity

    @property
    def height(self):return 37+len(self.rows)*65+23


def make_row(name,approximate=False):
    level,title,detail=CATALOGUE[name]
    return AlertRow(name,level,title,detail,approximate)


def example_view(level=CRITICAL):
    names={CRITICAL:('missile','shield_critical','bingo_fuel'),CAUTION:('lock','bingo_fuel'),ADVISORY:('gear_down',)}[level]
    return AlertView(tuple(make_row(n) for n in names),preview=True)


def choose_view(rows,prefs):
    disabled=prefs.get('alert_disabled',())
    selected=tuple(r for r in rows if r.name not in disabled and
                   (r.severity!=ADVISORY or prefs.get('alert_info',False)))
    return AlertView(selected[:MAX_ROWS],max(0,len(selected)-MAX_ROWS)) if selected else None


class AlertMonitor:
    """Bounded per-session display state fed only from the confirmed engine.

    Supplemental cues use the existing one-shot lane, and only when it and the
    warning loop are idle. The engine is free to preempt a cue on the next tick.
    A cue expires quickly; it never speaks for an old or muted warning.
    """
    def __init__(self):
        self.started={}
        self.last_level=None
        self.pending=None
        self.playing=None
        self.last_cue=-float('inf')

    def reset(self,player):
        if (player.voice_name or '').startswith(CUE_PREFIX):player.stop_voice()
        self.started.clear();self.last_level=None;self.pending=None;self.playing=None

    def update(self,engine,now,prefs,player,receiving=True):
        if not receiving:
            self.reset(player);return None
        active=tuple(n for n in engine.active_alerts() if n in CATALOGUE)
        self.started={n:self.started.get(n,now) for n in active}
        # PULL UP already gives the most urgent terrain instruction. Don't
        # clutter the popup with its own subsidiary warnings.
        redundant=set()
        if 'pull_up' in active:redundant.update(('terrain','sink_rate','too_low_gear'))
        if 'missile' in active:redundant.add('lock')
        rows=[make_row(n,engine.tracks[n].approximate) for n in active if n not in redundant and
              (CATALOGUE[n][0]!=ADVISORY or now-self.started[n]<INFO_SECONDS)]
        rows.sort(key=lambda r:LEVELS.index(r.severity))  # stable engine order within each level
        top=rows[0] if rows else None
        level=top.severity if top else None
        enabled=prefs.get('alert_cues',())
        # Only queue on escalation or a fresh episode, not continual polling.
        if level!=self.last_level:
            if level is not None and (self.last_level is None or LEVELS.index(level)<LEVELS.index(self.last_level)) and level in enabled and player.gain(top.name)>0:
                self.pending=(top.name,level,now+CUE_EXPIRY)
            else:self.pending=None
        self.last_level=level
        if self.playing:
            name,playing_level=self.playing
            if (player.voice_name or '')!=CUE_PREFIX+playing_level or not player.voice_busy(now):
                self.playing=None
            elif (name not in active or playing_level not in enabled or player.gain(name)<=0 or prefs.get('alert_volume',35)<=0 or player.loop_name is not None
                    or (level is not None and LEVELS.index(level)<LEVELS.index(playing_level))):
                player.stop_voice();self.playing=None
        if self.pending:
            name,pending_level,expiry=self.pending
            if now>=expiry or name not in active or level!=pending_level or pending_level not in enabled or player.gain(name)<=0 or prefs.get('alert_volume',35)<=0:
                self.pending=None
            elif player.loop_name is not None:
                # The original missile/lock warning already supplies an audible cue.
                self.pending=None
            elif not player.voice_busy(now) and now-self.last_cue>=CUE_COOLDOWN:
                cue=CUE_PREFIX+pending_level
                player.set_volume(cue,prefs.get('alert_volume',35)/100)
                player.play_once(cue,CUE_FILES[pending_level],now)
                self.playing=(name,pending_level);self.last_cue=now;self.pending=None
        return choose_view(rows,prefs)
