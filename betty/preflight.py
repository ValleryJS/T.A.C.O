"""Local pre-flight readiness, not a claim of real speaker playback or flight safety."""
import wave
from . import config
from .sound import MixerPlayer


def checks(controller):
    c=controller
    telemetry='SIMULATION' if c.mode=='Simulation' and c.last_frame is not None else 'LIVE' if c.mode=='Live' and c.last_frame is not None else 'WAITING'
    if c.conn and c.conn.status in ('AUTH REQUIRED','ERROR','INCOMPATIBLE'): telemetry=c.conn.status
    stream=getattr(c.player,'stream',None)
    try: audio='READY' if isinstance(c.player,MixerPlayer) and stream is not None and stream.active else 'UNAVAILABLE'
    except Exception: audio='UNAVAILABLE'
    if audio=='READY' and c.player.master<=0: audio='MUTED'
    missing=0
    for a in c.settings['alerts'].values():
        if not a.get('enabled',True):continue
        try:
            with wave.open(config.app_path('sounds',a['sound']),'rb') as w:
                if w.getnframes()<=0 or w.getsampwidth() not in (1,2,3,4): missing+=1
        except (OSError,EOFError,wave.Error): missing+=1
    bad=sum(1 for n in c.engine.tracks if not c.engine.tracks[n].available) # live availability learned by the engine
    return {'telemetry':telemetry,'audio':audio,'sounds':'READY' if not missing else f'{missing} INVALID / MISSING',
            'warning_engine':f'{len(c.engine.tracks)} ENABLED / {bad} UNAVAILABLE'}


def engine_test():
    """Exercise the isolated real engine on synthetic frames; never touch a live player."""
    from .controller import demo_frame
    from .profiles import prepare
    from .state import GameState
    from .engine import Engine
    from .sound import FakePlayer
    settings,fields,schema=prepare(config.load_settings(),'5.0',experimental=True)
    player=FakePlayer(.1);state=GameState(fields,schema=schema);state.full_frame=True
    engine=Engine(settings,player)
    for i in range(310):
        t=i/10
        frame=demo_frame(t)
        if 19<=t<24:frame['vehicle']['state']['annunciators']['cool']='ANNUNCIATOR_STATE_MAJOR_ON'
        state.update(frame,t);engine.tick(state,t)
    played={name for _,kind,name in player.calls if kind in ('play','loop')}
    return {'pilot_online','lock','missile','pull_up','cooling_fault'} <= played
