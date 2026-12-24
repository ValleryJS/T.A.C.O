"""Local synthetic SENTINEL benchmark; no game, network, or physical audio device.
Run from the source root: python scripts/benchmark_performance.py --seconds 4
Requires a graphical display. CPU is process CPU milliseconds per wall second
(1000 = one fully occupied logical core); results depend on the machine.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from betty import config
from betty.controller import Controller, demo_frame
from betty.profiles import prepare
from betty.state import GameState
from betty.engine import Engine
from betty.sound import FakePlayer, MixerPlayer
from betty.ui import SentinelWindow


def run(seconds):
    results={}
    with tempfile.TemporaryDirectory() as d:
        c=Controller(player=FakePlayer(),preferences_path=Path(d)/'preferences.json')
        root=tk.Tk();win=SentinelWindow(root,c,enable_updates=False);root.update()
        original_insert=tk.Listbox.insert;original_delete=tk.Listbox.delete
        counts={'list_mutations':0}
        def insert(self,*args):counts['list_mutations']+=1;return original_insert(self,*args)
        def delete(self,*args):counts['list_mutations']+=1;return original_delete(self,*args)
        tk.Listbox.insert=insert;tk.Listbox.delete=delete
        try:
            for name in ('offline_visible','simulation_visible','simulation_hidden','library_offline'):
                c.stop();win.show('Dashboard');root.deiconify()
                if 'simulation' in name:c.start_demo(time.time()-8)
                if name=='simulation_hidden':root.withdraw()
                if name=='library_offline':win.show('Warning library')
                root.update();counts['list_mutations']=0;start=time.perf_counter();cpu=time.process_time()
                while time.perf_counter()-start<seconds:
                    root.update();time.sleep(.005)
                elapsed=time.perf_counter()-start
                results[name]={'cpu_ms_per_s':round((time.process_time()-cpu)*1000/elapsed,2),'list_mutations_per_s':round(counts['list_mutations']/elapsed,2)}
        finally:
            tk.Listbox.insert=original_insert;tk.Listbox.delete=original_delete;c.close();root.destroy()
        m=MixerPlayer(config.app_path('sounds'),str(Path(d)/'cache'),start_stream=False,rate=48000)
        import numpy as np
        out=np.empty((256,2),dtype=np.float32)
        for name in ('idle','loop'):
            if name=='loop':m.loop('missile','missile.wav',0)
            n=12000;start=time.perf_counter()
            for i in range(n):m._callback(out,256,None,None)
            results['mixer_'+name]={'microseconds_per_callback':round((time.perf_counter()-start)*1e6/n,2)}
        m.close()
        settings,fields,schema=prepare(config.load_settings(),'5.0',experimental=True)
        state=GameState(fields,schema=schema);state.full_frame=True;engine=Engine(settings,FakePlayer(.1));engine.on_change=lambda *args:None
        frames=[(i*.05,demo_frame(i*.05)) for i in range(5000)]
        start=time.process_time()
        for t,frame in frames:state.update(frame,t);engine.tick(state,t)
        results['engine']={'microseconds_per_frame':round((time.process_time()-start)*1e6/len(frames),2)}
    return results

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--seconds',type=float,default=4);args=parser.parse_args()
    print(json.dumps(run(args.seconds),indent=2))
