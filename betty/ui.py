"""REDLINE SENTINEL desktop control surface. Original aviation-inspired interface."""
import os
import sys
import time
import math
import queue
import tempfile
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from . import config, preferences, preflight, personalization
from .sound import output_devices
from .tray import Tray
from .performance import Metrics
from .controller import Controller
from .credentials import CredentialStore, ReportingKeyStore
from . import updater, intel, intel_fetch
from .overlay import OverlayManager, AVAILABLE as OVERLAY_AVAILABLE, CORNERS, PREVIEW_SECONDS, monitors, placement
from .version import VERSION
from .hologram import Hologram, shield_color
from .cockpit import Cockpit, PAGES as MFD_PAGES
from .dashboard import Pilot, VehicleSystems, POWER_GROUPS, SHIELD_FACES
from .intel_network import MANUAL_KINDS
from .alerting import CATALOGUE as ALERT_CATALOGUE, LEVELS, LEVEL_NAMES, COLORS

BG='#101216'; PANEL='#191c22'; PANEL2='#21252c'; TEXT='#eceff2'; MUTED='#a3aab4'; RED='#d95151'; GREEN='#67d6a5'; GOLD='#efb15c'; BORDER='#323741'
NICE={'missile':'Incoming missile warning','lock':'Radar lock (MISL)','chaff':'Chaff / flares','hit':'Under attack','weapon_inop':'Weapon INOP','systems':'Ship systems online / offline','pilot_online':'Pilot seat online • tone','bingo_fuel':'Bingo hydrogen fuel','bingo_quantum':'Bingo quantum fuel','hull_critical':'Hull critical • tone','shield_critical':'Shields critical • tone','oxygen_critical':'Oxygen critical • tone','health_critical':'Health critical • tone','power_fault':'Power system caution','cooling_fault':'Cooling system caution','radar_fault':'Radar / sensors caution','shield_fault':'Shield system caution','weapon_fault':'Weapon system caution','quantum_fault':'Quantum drive caution'}

def nice(name): return NICE.get(name,name.replace('_',' ').capitalize())

def label(parent,text='',size=11,fg=TEXT,bg=PANEL,bold=False): return tk.Label(parent,text=text,font=('Segoe UI',size,'bold' if bold else 'normal'),fg=fg,bg=bg,anchor='w')

def button(parent,text,command,primary=False):
    return tk.Button(parent,text=text,command=command,font=('Segoe UI',10,'bold'),bg=RED if primary else PANEL2,fg='white',activebackground='#a83b3b' if primary else BORDER,activeforeground='white',relief='flat',bd=0,highlightthickness=0,padx=15,pady=9,cursor='hand2')

def card(parent): return tk.Frame(parent,bg=PANEL,highlightcolor=BORDER,highlightbackground=BORDER,highlightthickness=1)


class BootSplash:
    """Short animated avionics boot sequence; the dashboard is only shown when ready."""
    def __init__(self,root):
        self.root=root;self.started=time.monotonic();root.withdraw()
        self.window=tk.Toplevel(root);self.window.overrideredirect(True);self.window.configure(bg=BG)
        w,h=540,310;x=(root.winfo_screenwidth()-w)//2;y=(root.winfo_screenheight()-h)//2
        self.window.geometry(f'{w}x{h}+{x}+{y}');self.window.lift()
        self.canvas=tk.Canvas(self.window,width=w,height=h,bg=BG,highlightthickness=1,highlightbackground=BORDER);self.canvas.pack(fill='both',expand=True)
        c=self.canvas;c.create_rectangle(0,0,w,5,fill=RED,outline='')
        cx,cy=111,143
        for radius in (22,43,65,84): c.create_oval(cx-radius,cy-radius,cx+radius,cy+radius,outline='#343940',width=1)
        c.create_line(cx-90,cy,cx+90,cy,fill='#343940');c.create_line(cx,cy-90,cx,cy+90,fill='#343940')
        c.create_arc(cx-84,cy-84,cx+84,cy+84,start=20,extent=86,style='arc',outline=RED,width=3)
        self.sweep=c.create_line(cx,cy,cx+84,cy,fill=RED,width=3)
        c.create_oval(cx-4,cy-4,cx+4,cy+4,fill='white',outline='')
        c.create_text(222,69,text='REDLINE',anchor='w',fill=RED,font=('Segoe UI',13,'bold'))
        c.create_text(220,103,text='SENTINEL',anchor='w',fill=TEXT,font=('Segoe UI',31,'bold'))
        c.create_text(222,137,text='Spacecraft warning system',anchor='w',fill=MUTED,font=('Segoe UI',11))
        c.create_text(222,163,text=f'VERSION {VERSION}',anchor='w',fill=MUTED,font=('Consolas',10))
        c.create_rectangle(28,255,512,262,fill=PANEL2,outline='')
        self.progress=c.create_rectangle(28,255,29,262,fill=RED,outline='')
        self.status=c.create_text(28,239,text='Initializing local systems…',anchor='w',fill=TEXT,font=('Segoe UI',10))
        c.create_text(28,283,text='LOCAL TELEMETRY  /  READ ONLY',anchor='w',fill=MUTED,font=('Consolas',9))
        self.anim=None; self._animate(); self.window.update_idletasks()

    def _animate(self):
        a=(time.monotonic()-self.started)*4.8
        self.canvas.coords(self.sweep,111,143,111+84*math.cos(a),143+84*math.sin(a))
        self.anim=self.window.after(30,self._animate)

    def stage(self,text,fraction):
        self.canvas.itemconfigure(self.status,text=text)
        self.canvas.coords(self.progress,28,255,28+484*max(0,min(1,fraction)),262)
        self.window.update_idletasks()

    def finish(self,minimum=1.15):
        self.stage('Systems online',1)
        delay=max(0,int((minimum-(time.monotonic()-self.started))*1000))
        def close():
            if self.anim is not None: self.window.after_cancel(self.anim)
            self.window.destroy()
        self.window.after(delay,close);self.root.wait_window(self.window);self.root.deiconify()


class SentinelWindow:
    def __init__(self,root,controller,credential_store=None,enable_updates=True,reporting_store=None):
        self.root,self.c=root,controller
        self.tray=Tray(); self.closing=False; self.preflight_heard=False; self.preflight_played=False
        self.preflight_next=0;self._preflight_sounds=None
        self._after_id=None;self._last_render=0;self._active_snapshot=None;self._history_snapshot=None
        self.metrics=Metrics();self.metrics_next=0
        self.overlay=OverlayManager();self.overlay_next=0
        self.catalogue_path=Path(config.app_path('intel_catalogue.json'))
        self.catalogue=intel.load_catalogue(self.catalogue_path)
        self.catalogue_results=queue.Queue();self.catalogue_busy=False;self.catalogue_message=''
        self.jump_saved=False

        self.credential_store=credential_store or CredentialStore()
        self.reporting_store=reporting_store or ReportingKeyStore()
        self._key_save_after=None
        self.update_enabled=enable_updates and updater.can_update(config.APP_DIR)
        self.update_queue=queue.Queue(); self.available_update=None; self.update_busy=False; self.update_installing=False
        self.dashboard_layout=controller.prefs['dashboard_layout'];self.cockpit=None
        root.title('REDLINE SENTINEL');root.configure(bg=BG);root.geometry('1180x800');root.minsize(1000,720)
        style=ttk.Style(root);style.theme_use('clam')
        style.configure('TCheckbutton',background=PANEL,foreground=TEXT,font=('Segoe UI',10));style.map('TCheckbutton',background=[('active',PANEL2)],foreground=[('active',TEXT)])
        style.configure('TCombobox',fieldbackground=PANEL2,background=PANEL2,foreground=TEXT,selectbackground=PANEL2,selectforeground=TEXT,arrowcolor=TEXT)
        style.map('TCombobox',fieldbackground=[('readonly',PANEL2)],foreground=[('readonly',TEXT)],selectbackground=[('readonly',PANEL2)],selectforeground=[('readonly',TEXT)])
        style.configure('Vertical.TScrollbar',background=PANEL2,troughcolor=BG,bordercolor=BG,arrowcolor=MUTED)
        sidebar=tk.Frame(root,bg='#14171c',width=210);sidebar.pack(side='left',fill='y');sidebar.pack_propagate(False)
        brand=tk.Frame(sidebar,bg='#14171c');brand.pack(fill='x',padx=20,pady=(26,30))
        label(brand,'REDLINE',11,RED,'#14171c',True).pack(anchor='w');label(brand,'SENTINEL',22,TEXT,'#14171c',True).pack(anchor='w')
        self.nav={}
        for page in ('Dashboard','Systems','Warning library','SENTINEL ALERT','Connection','Pre-flight','Settings','Intel','Performance','Recordings','Updates','About'):
            b=button(sidebar,page,lambda p=page:self.show(p));b.configure(anchor='w',bg='#14171c');b.pack(fill='x',padx=13,pady=3);self.nav[page]=b
        label(sidebar,'GAME / READ ONLY',9,MUTED,'#14171c',True).pack(side='bottom',anchor='w',padx=20,pady=22)
        main=tk.Frame(root,bg=BG);main.pack(side='left',fill='both',expand=True)
        top=tk.Frame(main,bg=BG);top.pack(fill='x',padx=26,pady=(20,15))
        self.heading=label(top,'Dashboard',22,TEXT,BG,True);self.heading.pack(side='left')
        self.status=label(top,'●  OFFLINE',11,MUTED,BG,True);self.status.pack(side='right')
        self.layout_button=button(top,'Try cockpit (experimental)',self.toggle_dashboard_layout)
        footer=tk.Frame(main,bg=BG);footer.pack(side='bottom',fill='x',padx=26,pady=(0,12))
        self.stop_btn=button(footer,'Disconnect / stop',self.stop);self.stop_btn.pack(side='right')
        self.detail=label(footer,'Ready',10,MUTED,BG);self.detail.pack(side='left',fill='x',expand=True)
        self.content=tk.Frame(main,bg=BG);self.content.pack(fill='both',expand=True,padx=26,pady=(0,8))
        self.pages={};self.page='';self.widgets={};self.build_dashboard();self.build_systems();self.build_library();self.build_alert_settings();self.build_connection();self.build_preflight();self.build_settings();self.build_intel();self.build_performance();self.build_recordings();self.build_updates();self.build_about();self.show('Dashboard')
        root.protocol('WM_DELETE_WINDOW',self.request_close);self.refresh()
        if self.update_enabled: root.after(1000,self.check_updates)

    def page_frame(self,name):
        p=tk.Frame(self.content,bg=BG);self.pages[name]=p;return p

    def show(self,name):
        if self.page: self.pages[self.page].pack_forget()
        self.page=name;self.pages[name].pack(fill='both',expand=True)
        if name=='Dashboard':
            self._apply_dashboard_layout();self.layout_button.pack(side='right',padx=(0,12))
        else:
            self.layout_button.pack_forget();self.heading.config(text=name)
        for n,b in self.nav.items(): b.configure(bg='#302024' if n==name else '#14171c',fg=RED if n==name else TEXT)
        self._last_render=0
        if name=='Pre-flight':self.refresh_preflight()
        if name=='Performance':self.metrics_next=0;self.metrics.previous=None
        self.render_current()

    def build_dashboard(self):
        self.dashboard_host=self.page_frame('Dashboard')
        self.dashboard_classic=tk.Frame(self.dashboard_host,bg=BG);p=self.dashboard_classic
        top=tk.Frame(p,bg=BG);top.pack(fill='x',pady=(0,10));top.columnconfigure(0,weight=5);top.columnconfigure(1,weight=4)
        vehicle=card(top);vehicle.grid(row=0,column=0,sticky='nsew',padx=(0,8))
        label(vehicle,'VEHICLE',9,MUTED,PANEL,True).pack(anchor='w',padx=13,pady=(10,3))
        body=tk.Frame(vehicle,bg=PANEL);body.pack(fill='both',expand=True,padx=12,pady=(0,8))
        self.schematic=Hologram(body);self.schematic.configure(height=164);self.schematic.pack(side='left',fill='both',expand=True,padx=(0,10))
        identity=tk.Frame(body,bg=PANEL);identity.pack(side='left',fill='both',expand=True)
        self.ship=label(identity,'No vehicle connected',15,TEXT,PANEL,True)
        self.ship.configure(wraplength=190,justify='left');self.ship.pack(fill='x',pady=(4,4))
        self.context=label(identity,'Connect to Star Citizen',9,MUTED);self.context.configure(wraplength=180,justify='left');self.context.pack(fill='x')
        self.misl_status=label(identity,'MISL: no telemetry',9,MUTED);self.misl_status.configure(wraplength=180,justify='left');self.misl_status.pack(fill='x',pady=(6,0))
        button(identity,'Vehicle systems',lambda:self.show('Systems')).pack(anchor='w',pady=(6,0))
        pilot=card(top);pilot.grid(row=0,column=1,sticky='nsew')
        label(pilot,'PLAYER VITALS',9,MUTED,PANEL,True).pack(anchor='w',padx=13,pady=(10,2))
        self.pilot_name=label(pilot,'Player not reported',15,TEXT,PANEL,True)
        self.pilot_name.configure(wraplength=250,justify='left');self.pilot_name.pack(anchor='w',padx=13)
        gauges=tk.Frame(pilot,bg=PANEL);gauges.pack(fill='x',padx=13,pady=(5,2))
        self.vital_values={};self.vital_bars={};self.vital_last={}
        for i,(name,caption) in enumerate((('health','Health'),('food','Food'),('water','Water'),('oxygen','Oxygen'))):
            col=i%2;row=i//2;gauges.columnconfigure(col,weight=1,uniform='vitals')
            slot=tk.Frame(gauges,bg=PANEL);slot.grid(row=row,column=col,sticky='ew',padx=(0,10 if col==0 else 0),pady=(0,5))
            header=tk.Frame(slot,bg=PANEL);header.pack(fill='x')
            label(header,caption,9,MUTED).pack(side='left')
            val=label(header,'—',10,TEXT,PANEL,True);val.pack(side='right');self.vital_values[name]=val
            bar=tk.Canvas(slot,width=120,height=5,bg=PANEL2,highlightthickness=0);bar.pack(fill='x')
            item=bar.create_rectangle(0,0,0,5,fill=GREEN,outline='');self.vital_bars[name]=(bar,item)
            bar.bind('<Configure>',lambda _,n=name:self.draw_vital(n,self.vital_last.get(n)))
        self.bio_status=label(pilot,'Heart rate: —  •  Stamina unavailable',9,MUTED)
        self.bio_status.configure(wraplength=270,justify='left');self.bio_status.pack(fill='x',padx=13,pady=(0,8))
        actions=tk.Frame(p,bg=BG);actions.pack(fill='x',pady=(0,8))
        button(actions,'Connection',lambda:self.show('Connection'),True).pack(side='left')
        button(actions,'Simulation',self.demo).pack(side='left',padx=6)
        button(actions,'Pre-flight',lambda:self.show('Pre-flight')).pack(side='left')
        self.report_button=button(actions,'Report incident',self.manual_incident,True);self.report_button.pack(side='right')
        self.report_line=label(p,'',9,MUTED,BG);self.report_line.configure(wraplength=700,justify='left');self.report_line.pack(fill='x',pady=(0,6))
        metrics=tk.Frame(p,bg=BG);metrics.pack(fill='x',pady=(0,12))
        for i,(name,caption) in enumerate([('speed','SPEED'),('radar_altitude','RADAR ALTITUDE'),('vertical_speed','VERTICAL SPEED'),('hydrogen_fuel','HYDROGEN'),('quantum_fuel','QUANTUM'),('shield_level','SHIELDS'),('hull_health','HULL'),('fps','TELEMETRY')]):
            col=i%4;row=i//4;metrics.columnconfigure(col,weight=1,uniform='metric')
            box=card(metrics);box.grid(row=row,column=col,sticky='nsew',padx=(0,8 if col<3 else 0),pady=(0,8));label(box,caption,9,MUTED).pack(anchor='w',padx=13,pady=(7,1));v=label(box,'—',18,TEXT,PANEL,True);v.pack(anchor='w',padx=13,pady=(0,7));self.widgets[name]=v
        lower=tk.Frame(p,bg=BG);lower.pack(fill='both',expand=True);lower.columnconfigure(0,weight=4);lower.columnconfigure(1,weight=5);lower.rowconfigure(0,weight=1)
        active=card(lower);active.grid(row=0,column=0,sticky='nsew',padx=(0,10));label(active,'ACTIVE WARNINGS',10,MUTED,PANEL,True).pack(anchor='w',padx=15,pady=12)
        self.active=tk.Listbox(active,bg=PANEL,fg=GOLD,highlightthickness=0,bd=0,selectbackground=PANEL2,font=('Segoe UI',11),height=3);self.active.pack(fill='both',expand=True,padx=13,pady=(0,9))
        hist=card(lower);hist.grid(row=0,column=1,sticky='nsew');label(hist,'SESSION EVENT LOG',10,MUTED,PANEL,True).pack(anchor='w',padx=15,pady=12)
        self.history=tk.Listbox(hist,bg=PANEL,fg=TEXT,highlightthickness=0,bd=0,selectbackground=PANEL2,font=('Segoe UI',10),height=3);self.history.pack(fill='both',expand=True,padx=13,pady=(0,9))

    def _apply_dashboard_layout(self):
        if self.dashboard_layout=='cockpit':
            if self.cockpit is None:
                self.cockpit=Cockpit(self.dashboard_host,self,self.schematic.catalogue)
            self.dashboard_classic.pack_forget()
            if self.cockpit.winfo_manager()!='pack':self.cockpit.pack(fill='both',expand=True)
            self.heading.config(text='Cockpit (experimental)')
            self.layout_button.config(text='Classic dashboard')
        else:
            if self.cockpit is not None:self.cockpit.pack_forget()
            if self.dashboard_classic.winfo_manager()!='pack':self.dashboard_classic.pack(fill='both',expand=True)
            self.heading.config(text='Dashboard')
            self.layout_button.config(text='Try cockpit (experimental)')

    def toggle_dashboard_layout(self):
        self.set_dashboard_layout('classic' if self.dashboard_layout=='cockpit' else 'cockpit')

    def set_dashboard_layout(self,layout,persist=True):
        if layout not in ('classic','cockpit'):raise ValueError('Unknown dashboard layout')
        if persist:
            try:self.c.save_preferences(dashboard_layout=layout)
            except OSError:
                messagebox.showerror('Dashboard layout','Could not save your layout preference.',parent=self.root)
                return False
        self.dashboard_layout=layout
        if self.page=='Dashboard':
            self._apply_dashboard_layout()
            self.render_current()
        return True

    def build_systems(self):
        p=self.page_frame('Systems')
        self.systems_identity=label(p,'No vehicle connected',16,TEXT,BG,True)
        self.systems_identity.pack(anchor='w',pady=(0,8))
        summary=tk.Frame(p,bg=BG);summary.pack(fill='x',pady=(0,10))
        self.systems_gauges={}
        for i,(key,title) in enumerate((('hull','HULL'),('shield','SHIELDS'),('hydrogen','HYDROGEN'),('quantum','QUANTUM'),('boost','BOOST'))):
            summary.columnconfigure(i,weight=1,uniform='systems')
            panel=card(summary);panel.grid(row=0,column=i,sticky='nsew',padx=(0,6 if i<4 else 0))
            label(panel,title,9,MUTED).pack(anchor='w',padx=10,pady=(8,0))
            v=label(panel,'—',17,TEXT,PANEL,True);v.pack(anchor='w',padx=10,pady=(2,8));self.systems_gauges[key]=v
        details=tk.Frame(p,bg=BG);details.pack(fill='x',pady=(0,10));details.columnconfigure(0,weight=1);details.columnconfigure(1,weight=1)
        power=card(details);power.grid(row=0,column=0,sticky='nsew',padx=(0,8))
        label(power,'SYSTEM POWER',10,MUTED,PANEL,True).pack(anchor='w',padx=12,pady=(8,4))
        self.systems_power={}
        for key,title in POWER_GROUPS:
            row=tk.Frame(power,bg=PANEL);row.pack(fill='x',padx=12,pady=1)
            label(row,title,10,TEXT).pack(side='left')
            item=label(row,'—',10,MUTED,PANEL,True);item.pack(side='right');self.systems_power[key]=item
        right=card(details);right.grid(row=0,column=1,sticky='nsew')
        label(right,'SHIELD FACES',10,MUTED,PANEL,True).pack(anchor='w',padx=12,pady=(8,2))
        self.systems_shields=[]
        for _ in range(4):
            row=tk.Frame(right,bg=PANEL);row.pack(fill='x',padx=12,pady=1)
            title=label(row,'—',10,MUTED);title.pack(side='left')
            value=label(row,'—',10,MUTED,PANEL,True);value.pack(side='right')
            self.systems_shields.append((title,value))
        line=tk.Frame(right,bg=BORDER,height=1);line.pack(fill='x',padx=12,pady=5)
        self.systems_misc={}
        for key,title in (('decoys','Decoys / flares'),('noise','Noise / chaff'),('doors','Doors'),('locks','Door locks')):
            row=tk.Frame(right,bg=PANEL);row.pack(fill='x',padx=12,pady=1)
            label(row,title,10,TEXT).pack(side='left')
            val=label(row,'—',10,MUTED,PANEL,True);val.pack(side='right');self.systems_misc[key]=val
        weapons=card(p);weapons.pack(fill='both',expand=True)
        head=tk.Frame(weapons,bg=PANEL);head.pack(fill='x',padx=12,pady=(8,4))
        label(head,'WEAPON READINESS',10,MUTED,PANEL,True).pack(side='left')
        self.systems_preset=label(head,'Preset —',10,MUTED);self.systems_preset.pack(side='right')
        table=tk.Frame(weapons,bg=PANEL);table.pack(fill='both',expand=True,padx=12,pady=(0,8))
        style=ttk.Style(self.root)
        style.configure('Systems.Treeview',background=PANEL2,fieldbackground=PANEL2,foreground=TEXT,rowheight=24,borderwidth=0)
        style.configure('Systems.Treeview.Heading',background=PANEL,foreground=MUTED,font=('Segoe UI',9,'bold'))
        self.systems_weapons=ttk.Treeview(table,columns=('name','power','ready','preset'),show='headings',height=3,style='Systems.Treeview')
        for col,title,w in (('name','Weapon',270),('power','Power',75),('ready','Ready',75),('preset','In preset',85)):
            self.systems_weapons.heading(col,text=title);self.systems_weapons.column(col,width=w,minwidth=60,stretch=col=='name',anchor='w' if col=='name' else 'center')
        scroll=ttk.Scrollbar(table,orient='vertical',command=self.systems_weapons.yview);self.systems_weapons.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');self.systems_weapons.pack(fill='both',expand=True)
        self._systems_rows=None

    def render_systems(self,receiving):
        pilot=self.c.pilot if receiving and self.c.version=='5.0' else Pilot()
        systems=pilot.systems
        identity=pilot.vehicle or pilot.model
        title=identity or ('Vehicle identity not reported' if pilot.seated else 'No vehicle connected')
        if receiving and self.c.version!='5.0':title='Detailed systems require 5.0 telemetry'
        if identity and pilot.kind not in ('','UNSPECIFIED'):title+='  •  '+pilot.kind
        self._set(self.systems_identity,text=title)
        for key,v in self.systems_gauges.items():
            value=getattr(systems,key)
            self._set(v,text='—' if value is None else f'{value*100:.0f}%',fg=MUTED if value is None else shield_color(value))
        for i,(key,_) in enumerate(POWER_GROUPS):
            value=systems.power[i] if i<len(systems.power) else None
            self._set(self.systems_power[key],text='ON' if value is True else 'OFF' if value is False else '—',fg=GREEN if value is True else GOLD if value is False else MUTED)
        names=SHIELD_FACES.get(len(systems.faces),())
        for i,(title,value) in enumerate(self.systems_shields):
            if i>=len(names):
                self._set(title,text='Not reported' if i==0 and not names else '');self._set(value,text='')
            else:
                reading=systems.faces[i];self._set(title,text=names[i])
                self._set(value,text='—' if reading is None else f'{reading*100:.0f}%',fg=MUTED if reading is None else shield_color(reading))
        for key,v in self.systems_misc.items():
            value=getattr(systems,key)
            self._set(v,text='—' if value is None or value in ('','UNSPECIFIED') else str(value).replace('OPENED','OPEN'),fg=MUTED if value is None or value in ('','UNSPECIFIED') else TEXT)
        self._set(self.systems_preset,text='Preset: '+(systems.preset or '—'))
        if systems.weapons!=self._systems_rows:
            self._systems_rows=systems.weapons
            self.systems_weapons.delete(*self.systems_weapons.get_children())
            def flag(x,yes,no):return yes if x is True else no if x is False else '—'
            for item in systems.weapons:
                self.systems_weapons.insert('','end',values=(item.name,flag(item.powered,'ON','OFF'),flag(item.ready,'YES','NO'),flag(item.active,'YES','NO')))
            if not systems.weapons:self.systems_weapons.insert('','end',values=('Weapons not reported','—','—','—'))

    def draw_vital(self,name,value):
        self.vital_last[name]=value
        bar,item=self.vital_bars[name]
        bar.coords(item,0,0,bar.winfo_width()*(value or 0),5)
        bar.itemconfigure(item,fill=RED if value is not None and value<.2 else GOLD if value is not None and value<.45 else GREEN)

    def manual_incident(self):
        c=self.c;network=c.network
        if not network.share:
            self.show('Intel')
            messagebox.showinfo('Intel reporting','Enable incident reporting with an issued reporting key, then return to the dashboard.',parent=self.root)
            return
        expected=c.manual_report_context()
        if not expected:
            messagebox.showinfo('Report incident','Live 5.0 telemetry with a known system and shard is required.',parent=self.root);return
        snap=c.intel
        window=tk.Toplevel(self.root);window.title('Report incident');window.configure(bg=PANEL);window.transient(self.root);window.resizable(False,False)
        label(window,'Report an observed incident',17,TEXT,PANEL,True).pack(anchor='w',padx=20,pady=(18,5))
        scope_name=(snap.current_system_name or snap.current_system_id)
        if expected.location:scope_name+=' / '+(snap.current_location_name or expected.location)
        else:scope_name+=' / system-only (no exact location ID)'
        where=label(window,scope_name,11,TEXT,PANEL,True);where.configure(wraplength=415,justify='left');where.pack(fill='x',padx=20,pady=(2,8))
        note=label(window,'Submit only an incident you observed at this current location. Manual observations are unverified and expire after 15 minutes. Your handle is not sent.',10,MUTED)
        note.configure(wraplength=415,justify='left');note.pack(fill='x',padx=20,pady=(0,10))
        values=tuple(MANUAL_KINDS.values());kind=tk.StringVar(value=values[0])
        ttk.Combobox(window,state='readonly',textvariable=kind,values=values).pack(fill='x',padx=20,pady=(0,10))
        actions=tk.Frame(window,bg=PANEL);actions.pack(fill='x',padx=20,pady=(0,18))
        def submit():
            selected=next(k for k,v in MANUAL_KINDS.items() if v==kind.get())
            try:c.report_manual(selected,expected)
            except ValueError as exc:messagebox.showwarning('Report incident',str(exc),parent=window);return
            window.destroy();self.render_dashboard(c.last_frame is not None,c.conn)
        button(actions,'Submit report',submit,True).pack(side='right')
        button(actions,'Cancel',window.destroy).pack(side='right',padx=8)
        window.update_idletasks();window.grab_set()

    def build_library(self):
        p=self.page_frame('Warning library');top=card(p);top.pack(fill='x',pady=(0,12));row=tk.Frame(top,bg=PANEL);row.pack(fill='x',padx=15,pady=12)
        label(row,'Master volume',11,TEXT,PANEL,True).pack(side='left');self.master_text=label(row,f"{self.c.ui_state['master']}%",11);self.master_text.pack(side='right');self.slider(row,self.c.ui_state['master'],lambda v:(self.master_text.config(text=f'{round(float(v))}%'),self.c.volume('master',v)),220).pack(side='right',padx=12)
        label(top,'TurboSock / SC Betty voice pack  •  Offline WAV  •  Preview when disconnected',10,MUTED).pack(anchor='w',padx=15,pady=(0,10))
        filters=tk.Frame(p,bg=BG);filters.pack(fill='x',pady=(0,8));label(filters,'Find warning',10,MUTED,BG).pack(side='left',padx=(0,10));self.search=tk.StringVar();entry=tk.Entry(filters,textvariable=self.search,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief='flat',font=('Segoe UI',11));entry.pack(side='left',ipady=6,fill='x',expand=True);button(filters,'Stop preview',lambda:self.c.player.stop() if self.c.mode=='Offline' else None).pack(side='right',padx=(10,0))
        holder=tk.Frame(p,bg=BG);holder.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(holder,bg=BG,highlightthickness=0);scroll=ttk.Scrollbar(holder,orient='vertical',command=self.canvas.yview);self.canvas.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');self.canvas.pack(side='left',fill='both',expand=True)
        self.alerts_frame=tk.Frame(self.canvas,bg=BG);self.win=self.canvas.create_window((0,0),window=self.alerts_frame,anchor='nw');self.alerts_frame.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')));self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(self.win,width=e.width))
        self.canvas.bind_all('<MouseWheel>',lambda e:self.canvas.yview_scroll(-int(e.delta/120),'units') if self.page=='Warning library' else None);self.search.trace_add('write',lambda *_:self.render_rows());self.render_rows()

    def slider(self,parent,val,callback,length=110):
        s=tk.Scale(parent,from_=0,to=100,orient='horizontal',showvalue=False,bg=PANEL,fg=TEXT,troughcolor=PANEL2,activebackground=RED,highlightthickness=0,bd=0,length=length,sliderlength=15);s.set(min(100,val));s.configure(command=callback);return s

    def render_rows(self):
        for child in self.alerts_frame.winfo_children():child.destroy()
        q=self.search.get().strip().lower();self.preview_buttons=[];p=self.c.settings['engine']['priority']
        for n in p:
            if q and q not in nice(n).lower() and q not in n:continue
            cfg=self.c.settings['alerts'][n];r=card(self.alerts_frame);r.pack(fill='x',pady=(0,5));r.columnconfigure(0,weight=1)
            label(r,nice(n),11,TEXT,PANEL,True).grid(row=0,column=0,sticky='w',padx=12,pady=8)
            label(r,('EXPERIMENTAL' if cfg.get('enabled') else 'EXPERIMENTAL • OFF') if cfg.get('experimental') else 'PREVIEW ONLY' if not cfg.get('enabled',True) else 'LOOP' if cfg.get('loop') else 'VOICE / TONE',9,MUTED).grid(row=0,column=1,padx=8)
            muted=tk.BooleanVar(value=n in self.c.player.mutes);ttk.Checkbutton(r,text='Mute',variable=muted,command=lambda n=n,v=muted:self.c.mute(n,v.get())).grid(row=0,column=2,padx=5)
            value=self.c.ui_state['volumes'].get(n,100);vlabel=label(r,f'{value}%',10,MUTED);vlabel.grid(row=0,column=4,padx=6)
            self.slider(r,value,lambda v,n=n,l=vlabel:(l.config(text=f'{round(float(v))}%'),self.c.volume(n,v))).grid(row=0,column=3,padx=5)
            b=button(r,'Preview',lambda n=n:self.preview(n));b.grid(row=0,column=5,padx=10,pady=5);self.preview_buttons.append(b)

    def build_connection(self):
        p=self.page_frame('Connection');form=card(p);form.pack(fill='x',pady=(0,12));label(form,'Game telemetry',17,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(18,8))
        self.profile=tk.StringVar(value=self.c.prefs['profile']);self.passphrase=tk.StringVar(value=self.credential_store.load());self.port=tk.StringVar(value=str(self.c.prefs['port']))
        self.remember=tk.BooleanVar(value=self.credential_store.available)
        for caption,var,kind in [('Protocol profile',self.profile,'combo'),('Port (localhost)',self.port,'text'),('Telemetry passphrase',self.passphrase,'secret')]:
            r=tk.Frame(form,bg=PANEL);r.pack(fill='x',padx=18,pady=6);label(r,caption,11).pack(anchor='w',pady=(0,5))
            if kind=='combo': ttk.Combobox(r,textvariable=var,values=['5.0','4.10'],state='readonly',font=('Segoe UI',11)).pack(fill='x',ipady=4)
            else: tk.Entry(r,textvariable=var,show='•' if kind=='secret' else '',bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief='flat',font=('Segoe UI',12)).pack(fill='x',ipady=7)
        remember_row=tk.Frame(form,bg=PANEL);remember_row.pack(fill='x',padx=18,pady=4)
        check=ttk.Checkbutton(remember_row,text='Remember passphrase on this Windows account',variable=self.remember,command=self.remember_changed);check.pack(side='left')
        if not self.credential_store.available: check.configure(state='disabled')
        button(remember_row,'Forget saved passphrase',self.forget_passphrase).pack(side='right')
        self.instructions=label(form,'',11,MUTED);self.instructions.configure(justify='left',wraplength=730);self.instructions.pack(fill='x',padx=18,pady=10);self.profile.trace_add('write',lambda *_:self.instruct());self.instruct()
        actions=tk.Frame(form,bg=PANEL);actions.pack(fill='x',padx=18,pady=(4,18));button(actions,'Connect to game',self.connect,True).pack(side='left');button(actions,'Run simulation',self.demo).pack(side='left',padx=8)
        note=card(p);note.pack(fill='x');label(note,'Connection diagnostics',13,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(14,4));self.connection_msg=label(note,'Offline',11,MUTED);self.connection_msg.configure(wraplength=730,justify='left');self.connection_msg.pack(fill='x',padx=18,pady=(0,15))

    def instruct(self):
        value=self.profile.get();self.instructions.config(text=('Star Citizen 5.0: enable telemetry in the game installation user.cfg with server.game.telemetry.enabled = 1. Restart the launcher and game. Copy the passphrase from Options > Comms. No trigger actions are needed.' if value=='5.0' else 'Legacy 4.10: set the Windows user environment variable GRPC_CLIENT_SERVER_ENABLED=true and restart the launcher/game. Uses the bundled 4.10 schema. No passphrase.'))

    def build_settings(self):
        page=self.page_frame('Settings')
        tabs=ttk.Notebook(page);tabs.pack(fill='both',expand=True)
        sections={}
        for name in ('General','Audio mixer','Vehicle profiles','Overlay layout'):
            sections[name]=tk.Frame(tabs,bg=BG);tabs.add(sections[name],text=name)
        p=sections['General'];r=card(p);r.pack(fill='x',pady=(8,12))
        label(r,'Startup and background',16,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(15,5))
        self.auto_connect=tk.BooleanVar(value=self.c.prefs['auto_connect'])
        self.close_to_tray=tk.BooleanVar(value=self.c.prefs['close_to_tray'])
        ttk.Checkbutton(r,text='Automatically connect to local telemetry on startup',variable=self.auto_connect,command=self.save_startup_settings).pack(anchor='w',padx=18,pady=5)
        t=ttk.Checkbutton(r,text='Close window to system tray (keeps warnings running)',variable=self.close_to_tray,command=self.save_startup_settings);t.pack(anchor='w',padx=18,pady=5)
        if not self.tray.available:t.configure(state='disabled')
        self.startup_registration=None;self.launch_at_login=tk.BooleanVar(value=False)
        if os.name=='nt' and getattr(sys,'frozen',False):
            try:
                from . import installation
                paths=installation.windows_paths()
                reg=installation.WindowsRegistration(paths)
                if Path(config.APP_DIR).resolve()==paths.root.resolve() and reg.matches(installation.read_marker(paths.root)):
                    self.launch_at_login.set(reg.startup_enabled());self.startup_registration=reg
            except (OSError,ValueError):pass
        startup=ttk.Checkbutton(r,text='Launch SENTINEL when I sign in to Windows (installed copies)',variable=self.launch_at_login,command=self.set_launch_at_login)
        startup.pack(anchor='w',padx=18,pady=5)
        if self.startup_registration is None:startup.configure(state='disabled')
        ar=tk.Frame(r,bg=PANEL);ar.pack(fill='x',padx=18,pady=(4,14))
        self.tray_btn=button(ar,'Minimize to tray',self.hide_to_tray);self.tray_btn.pack(side='left');self.tray_btn.configure(state='normal' if self.tray.available else 'disabled')
        button(ar,'Exit SENTINEL',self.close).pack(side='left',padx=8)
        r=card(sections['Audio mixer']);r.pack(fill='x',pady=(8,8));label(r,'Audio output',16,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(15,4))
        self.output=tk.StringVar(value=self.c.output)
        self.output_combo=ttk.Combobox(r,textvariable=self.output,state='readonly');self.output_combo.pack(fill='x',padx=18,pady=5,ipady=4)
        ar=tk.Frame(r,bg=PANEL);ar.pack(fill='x',padx=18,pady=(4,8));button(ar,'Refresh devices',self.refresh_devices).pack(side='left');self.apply_output_btn=button(ar,'Apply output',self.apply_output,True);self.apply_output_btn.pack(side='left',padx=8)
        self.audio_status=label(r,self.c.audio_error or self.c.audio_notice or 'Separate output for SENTINEL warnings.',10,MUTED);self.audio_status.configure(wraplength=690,justify='left');self.audio_status.pack(fill='x',padx=18,pady=(0,12))
        self.refresh_devices()
        self.build_mixer(sections['Audio mixer'])
        self.build_vehicle_profiles(sections['Vehicle profiles'])
        self.build_overlay_settings(sections['Overlay layout'])
        r=card(p);r.pack(fill='x');label(r,'Experimental malfunction warnings',16,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(15,4))
        self.experimental=tk.BooleanVar(value=self.c.prefs['experimental'])
        self.experimental_check=ttk.Checkbutton(r,text='Enable six new 5.0 system cautions',variable=self.experimental,command=self.apply_experimental);self.experimental_check.pack(anchor='w',padx=18,pady=4)
        note=label(r,'Power, cooling, radar, shield, weapon and quantum drive major indicators. Original electronic tones; unverified in live flight. Disabled by default.',10,MUTED);note.configure(wraplength=680,justify='left');note.pack(fill='x',padx=18,pady=(2,14))

    def _gain_controls(self,parent,values):
        controls={}
        for group,title in personalization.BUSES.items():
            row=tk.Frame(parent,bg=PANEL);row.pack(fill='x',padx=15,pady=2)
            label(row,title,10).pack(side='left')
            var=tk.IntVar(value=values.get(group,100));controls[group]=var
            spin=tk.Spinbox(row,from_=0,to=100,increment=5,textvariable=var,width=5,
                bg=PANEL2,fg=TEXT,buttonbackground=PANEL2,relief='flat',state='readonly',readonlybackground=PANEL2)
            spin.pack(side='right');label(row,'%',10,MUTED).pack(side='right',padx=6)
        return controls

    def build_mixer(self,parent):
        r=card(parent);r.pack(fill='x',pady=(0,8))
        label(r,'Audio channels',15,TEXT,PANEL,True).pack(anchor='w',padx=15,pady=(10,4))
        label(r,'Channel levels multiply the master, warning and active vehicle profile levels.',10,MUTED).pack(anchor='w',padx=15,pady=(0,4))
        self.bus_vars=self._gain_controls(r,self.c.prefs['audio_buses'])
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=15,pady=8)
        button(row,'Apply mixer',self.apply_mixer,True).pack(side='left')
        button(row,'Restore 100%',lambda:[v.set(100) for v in self.bus_vars.values()]).pack(side='left',padx=8)
        button(row,'Warning library / previews',lambda:self.show('Warning library')).pack(side='left')
        self.mixer_status=label(r,'',10,GREEN);self.mixer_status.pack(anchor='w',padx=15,pady=(0,5))

    def apply_mixer(self):
        try:
            self.c.save_preferences(audio_buses={k:v.get() for k,v in self.bus_vars.items()})
            self.mixer_status.config(text='Mixer levels saved.')
        except (OSError,tk.TclError):messagebox.showwarning('Audio mixer','Could not save mixer levels.',parent=self.root)

    def build_vehicle_profiles(self,parent):
        r=card(parent);r.pack(fill='both',expand=True,pady=8)
        label(r,'Vehicle & seat audio profile',15,TEXT,PANEL,True).pack(anchor='w',padx=15,pady=(10,4))
        self.active_profile_status=label(r,'Active: Default',10,MUTED)
        self.active_profile_status.pack(fill='x',padx=15,pady=(0,4))
        self.profile_model=tk.StringVar();self.profile_role=tk.StringVar(value='Any seat')
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=15,pady=4)
        label(row,'Saved profiles',10).pack(side='left',padx=(0,8))
        self.profile_choice=tk.StringVar()
        self.profile_combo=ttk.Combobox(row,textvariable=self.profile_choice,state='readonly')
        self.profile_combo.pack(side='left',fill='x',expand=True)
        self.profile_combo.bind('<<ComboboxSelected>>',lambda _:self.load_vehicle_profile())
        button(row,'Use current vehicle',self.use_current_vehicle).pack(side='left',padx=(8,0))
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=15,pady=4)
        label(row,'Vehicle class',10).pack(side='left',padx=(0,8))
        tk.Entry(row,textvariable=self.profile_model,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief='flat').pack(side='left',fill='x',expand=True,ipady=5)
        ttk.Combobox(row,textvariable=self.profile_role,values=personalization.ROLES,state='readonly',width=14).pack(side='left',padx=(8,0))
        label(r,'Blank class = seat-wide profile. Edit class/seat and save to duplicate the current levels.',10,MUTED).pack(anchor='w',padx=15,pady=(0,4))
        self.profile_vars=self._gain_controls(r,{})
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=15,pady=8)
        button(row,'Save profile',self.save_vehicle_profile,True).pack(side='left')
        button(row,'Delete selected',self.delete_vehicle_profile).pack(side='left',padx=8)
        button(row,'New / reset',self.reset_vehicle_profile).pack(side='left')
        self.refresh_vehicle_profiles()

    def refresh_vehicle_profiles(self):
        rows=self.c.prefs['vehicle_profiles']
        labels=[f"{p['model'] or 'All vehicles'}  /  {p['role']}" for p in rows]
        self.profile_combo.configure(values=labels)
        self.profile_choice.set('')

    def load_vehicle_profile(self):
        index=self.profile_combo.current()
        if index<0:return
        p=self.c.prefs['vehicle_profiles'][index];self.profile_model.set(p['model']);self.profile_role.set(p['role'])
        for k,var in self.profile_vars.items():var.set(p['gains'][k])

    def use_current_vehicle(self):
        model,role=self.c.profile_context
        if not model:
            messagebox.showinfo('Vehicle profiles','Enter a vehicle seat with live telemetry or run the simulation first.',parent=self.root);return
        self.profile_model.set(model);self.profile_role.set(role)
        self.profile_choice.set('')
        p=personalization.resolve(self.c.prefs['vehicle_profiles'],model,role)
        for k,var in self.profile_vars.items():var.set(p['gains'][k] if p else 100)

    def reset_vehicle_profile(self):
        self.profile_choice.set('');self.profile_model.set('');self.profile_role.set('Any seat')
        for v in self.profile_vars.values():v.set(100)

    def save_vehicle_profile(self):
        raw={'model':self.profile_model.get(),'role':self.profile_role.get(),
             'gains':{k:v.get() for k,v in self.profile_vars.items()}}
        cleaned=personalization.clean_profiles([raw])
        if not cleaned or (not cleaned[0]['model'] and cleaned[0]['role']=='Any seat'):
            messagebox.showwarning('Vehicle profiles','Choose a class or a specific seat. Use Audio mixer for the default.',parent=self.root);return
        entry=cleaned[0]
        rows=[p for p in self.c.prefs['vehicle_profiles'] if (p['model'],p['role'])!=(entry['model'],entry['role'])]
        if len(rows)>=64:messagebox.showwarning('Vehicle profiles','Maximum 64 profiles.',parent=self.root);return
        try:
            self.c.save_preferences(vehicle_profiles=rows+[entry]);self.refresh_vehicle_profiles()
            self.profile_combo.current(len(rows))
        except OSError:messagebox.showwarning('Vehicle profiles','Could not save profile.',parent=self.root)

    def delete_vehicle_profile(self):
        i=self.profile_combo.current()
        if i<0:return
        rows=list(self.c.prefs['vehicle_profiles']);rows.pop(i)
        try:self.c.save_preferences(vehicle_profiles=rows);self.refresh_vehicle_profiles();self.reset_vehicle_profile()
        except OSError:messagebox.showwarning('Vehicle profiles','Could not remove profile.',parent=self.root)

    def build_overlay_settings(self,parent):
        for prefix,title in (('intel','Destination intelligence'),('alert','Warning popups')):
            r=card(parent);r.pack(fill='x',pady=(8,0))
            label(r,title,15,TEXT,PANEL,True).pack(anchor='w',padx=15,pady=(10,4))
            button(r,'Edit placement and display',lambda p=prefix:self.edit_overlay(p),True).pack(anchor='w',padx=15,pady=(4,10))
        label(parent,'Custom positions are relative to the selected display or game window.\nLive overlays remain click-through and only appear with Star Citizen focused.',10,MUTED,BG).pack(anchor='w',padx=8,pady=10)

    def edit_overlay(self,prefix):
        prefs=self.c.prefs
        win=tk.Toplevel(self.root);win.title('Overlay layout / '+prefix.title());win.configure(bg=PANEL);win.resizable(False,False)
        win.transient(self.root);win.grab_set()
        displays=monitors();monitor=tk.StringVar(value=prefs[prefix+'_monitor'])
        choices=['Game window',*displays]
        if monitor.get() not in choices:choices.append(monitor.get())
        row=tk.Frame(win,bg=PANEL);row.pack(fill='x',padx=12,pady=8)
        label(row,'Display',10).pack(side='left');combo=ttk.Combobox(row,values=choices,textvariable=monitor,state='readonly',width=24);combo.pack(side='left',padx=8)
        scale=tk.IntVar(value=prefs[prefix+'_scale']);opacity=tk.IntVar(value=prefs[prefix+'_opacity'])
        canvas=tk.Canvas(win,width=540,height=304,bg='#101820',highlightthickness=1,highlightbackground=BORDER);canvas.pack(padx=12,pady=4)
        anchor=prefs[prefix+'_corner']
        xy=list(prefs[prefix+'_position'] or (0 if 'left' in anchor.lower() else 1000,0 if anchor.lower().startswith('top') else 500 if anchor.lower().startswith('mid') else 1000))
        # Actual logical size, scaled to the editor's fitted display rectangle.
        layout=[0,0,540,304];bounds=[0,0,0,0];factor=[1]
        height=255 if prefix=='alert' else 350
        def draw(*_):
            canvas.delete('all')
            actual=displays.get(monitor.get(),(0,0,1920,1080))
            w,h=actual[2]-actual[0],actual[3]-actual[1]
            f=min(540/w,304/h);factor[0]=f
            ox=(540-w*f)/2;oy=(304-h*f)/2;layout[:]=[ox,oy,w,h]
            canvas.create_rectangle(ox,oy,ox+w*f,oy+h*f,outline='#557080',fill='#14232b')
            for n in range(1,4):
                canvas.create_line(ox+w*f*n/4,oy,ox+w*f*n/4,oy+h*f,fill='#25404a')
                canvas.create_line(ox,oy+h*f*n/4,ox+w*f,oy+h*f*n/4,fill='#25404a')
            rect=placement((0,0,w,h),xy,scale.get(),height)
            if not rect:return
            x,y,rw,rh=rect;bounds[:]=[ox+x*f,oy+y*f,rw*f,rh*f]
            x,y,rw,rh=bounds;color=RED if prefix=='alert' else '#63c9d6'
            canvas.create_rectangle(x,y,x+rw,y+rh,fill='#29333a',outline=color,width=2)
            canvas.create_text(x+rw/2,y+rh/2,text='WARNING' if prefix=='alert' else 'INTEL',fill=color,font=('Segoe UI',9,'bold'))
        drag=[0,0]
        def press(e):
            x,y,rw,rh=bounds;drag[:]=[e.x-x,e.y-y] if x<=e.x<=x+rw and y<=e.y<=y+rh else [rw/2,rh/2]
            move(e)
        def move(e):
            ox,oy,w,h=layout;f=factor[0];_,_,rw,rh=bounds
            xy[:]=[max(0,min(1000,round((e.x-drag[0]-ox-12*f)*1000/max(1,(w-24)*f-rw)))),
                   max(0,min(1000,round((e.y-drag[1]-oy-12*f)*1000/max(1,(h-24)*f-rh))))]
            draw()
        canvas.bind('<Button-1>',press);canvas.bind('<B1-Motion>',move);combo.bind('<<ComboboxSelected>>',draw)
        row=tk.Frame(win,bg=PANEL);row.pack(fill='x',padx=12,pady=8)
        for title,var,lo,hi in [('Scale %',scale,70,160),('Opacity %',opacity,50,100)]:
            label(row,title,10).pack(side='left',padx=(0,5))
            tk.Spinbox(row,from_=lo,to=hi,increment=5,width=5,textvariable=var,state='readonly',command=draw).pack(side='left',padx=(0,10))
        def save(custom=True):
            try:self.c.save_preferences(**{prefix+'_position':tuple(xy) if custom else None,
                prefix+'_monitor':monitor.get(),prefix+'_scale':scale.get(),prefix+'_opacity':opacity.get()})
            except (OSError,tk.TclError):messagebox.showwarning('Overlay','Could not save placement.',parent=win);return
            getattr(self,prefix+'_scale').set(scale.get());getattr(self,prefix+'_opacity').set(opacity.get())
            self.overlay_next=0;win.destroy()
        row=tk.Frame(win,bg=PANEL);row.pack(fill='x',padx=12,pady=(0,10))
        button(row,'Save layout',save,True).pack(side='left')
        button(row,'Use preset anchor',lambda:save(False)).pack(side='left',padx=8)
        button(row,'Cancel',win.destroy).pack(side='right');draw()
        return win

    def set_launch_at_login(self):
        reg=self.startup_registration
        if reg is None:return
        try:reg.set_startup(self.launch_at_login.get())
        except (OSError,ValueError) as exc:
            self.launch_at_login.set(not self.launch_at_login.get())
            messagebox.showwarning('Windows startup',str(exc),parent=self.root)

    def save_startup_settings(self):
        try:self.c.save_preferences(auto_connect=self.auto_connect.get(),close_to_tray=self.close_to_tray.get())
        except OSError:
            self.auto_connect.set(self.c.prefs['auto_connect']);self.close_to_tray.set(self.c.prefs['close_to_tray']);messagebox.showerror('Settings','Could not save preferences.',parent=self.root)

    def refresh_devices(self):
        try: choices=['System default',*output_devices()]
        except Exception: choices=['System default']
        if self.c.output not in choices:choices.append(self.c.output)
        self.output_combo.configure(values=choices)
        if self.output.get() not in choices:self.output.set(self.c.output)

    def apply_output(self):
        if self.update_installing:return
        try:self.c.select_output(self.output.get())
        except Exception as exc:
            self.audio_status.config(text=str(exc) if isinstance(exc,ValueError) else 'Could not open this playback device. Previous output retained.',fg=GOLD);self.output.set(self.c.output);return
        self.preflight_heard=False;self.preflight_played=False;self.audio_status.config(text='Playback output selected. Verify it in Pre-flight.',fg=GREEN)

    def apply_experimental(self):
        if self.update_installing:return
        try:self.c.set_experimental(self.experimental.get());self._preflight_sounds=None;self.render_rows()
        except (ValueError,OSError) as exc:self.experimental.set(self.c.prefs['experimental']);messagebox.showwarning('Warnings',str(exc),parent=self.root)

    def build_preflight(self):
        p=self.page_frame('Pre-flight');r=card(p);r.pack(fill='x',pady=(0,12))
        label(r,'Pre-flight systems check',18,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(16,4))
        label(r,'Local diagnostics only. No interaction with the game controls.',10,MUTED).pack(anchor='w',padx=18,pady=(0,10))
        self.preflight_values={}
        for name,caption in [('telemetry','Telemetry link'),('audio','Audio stream'),('sounds','Warning sound files'),('warning_engine','Warning engine'),('engine_test','Simulated warning test'),('heard','Speaker confirmation')]:
            row=tk.Frame(r,bg=PANEL2);row.pack(fill='x',padx=18,pady=3)
            label(row,caption,11,TEXT,PANEL2).pack(side='left',padx=12,pady=8)
            val=label(row,'NOT TESTED',10,MUTED,PANEL2,True);val.pack(side='right',padx=12);self.preflight_values[name]=val
        ar=tk.Frame(r,bg=PANEL);ar.pack(fill='x',padx=18,pady=14)
        button(ar,'Run self-test',self.run_preflight,True).pack(side='left');self.test_tone_btn=button(ar,'Play test tone',self.test_tone);self.test_tone_btn.pack(side='left',padx=8)
        self.heard_btn=button(ar,'Confirm heard',self.confirm_heard);self.heard_btn.pack(side='left');self.heard_btn.configure(state='disabled')
        label(p,'The audible test is available only while disconnected. A simulated test never proves live game compatibility.',10,MUTED,BG).pack(anchor='w')

    def run_preflight(self):
        try:passed=preflight.engine_test()
        except Exception:passed=False
        self.preflight_values['engine_test'].config(text='PASS (SIMULATED)' if passed else 'FAILED',fg=GREEN if passed else RED)
        self.refresh_preflight()

    def refresh_preflight(self,scan=True):
        if not hasattr(self,'preflight_values'):return
        if scan or self._preflight_sounds is None:self._preflight_sounds=preflight.check_sound_files(self.c.settings)
        for key,value in preflight.checks(self.c,self._preflight_sounds).items():
            self._set(self.preflight_values[key],text=value,fg=GREEN if value in ('READY','LIVE') or key=='warning_engine' else GOLD)
        self._set(self.preflight_values['heard'],text='CONFIRMED' if self.preflight_heard else 'AWAITING CONFIRMATION' if self.preflight_played else 'NOT TESTED',fg=GREEN if self.preflight_heard else MUTED)
        self._set(self.test_tone_btn,state='normal' if self.c.mode=='Offline' and self.preflight_values['audio'].cget('text')=='READY' else 'disabled')
        self._set(self.heard_btn,state='normal' if self.preflight_played and not self.preflight_heard and self.c.mode=='Offline' else 'disabled')

    def test_tone(self):
        if self.c.mode!='Offline' or preflight.checks(self.c)['audio']!='READY':return
        self.c.player.stop();self.c.player.play_once('preflight','sentinel/pilot_online.wav',time.time())
        self.preflight_played=True;self.preflight_heard=False;self.refresh_preflight()

    def confirm_heard(self):
        if self.preflight_played and self.c.mode=='Offline':self.preflight_heard=True;self.refresh_preflight()

    def auto_connect_startup(self):
        if self.c.mode!='Offline' or self.update_installing:return
        args=preferences.auto_connection(self.c.prefs,self.credential_store.load())
        if args is None:return
        try:self.c.start_live(*args);self._preflight_sounds=None;self.render_rows();self.refresh()
        except (OSError,ValueError):self.show('Connection');self.connection_msg.config(text='Automatic connection unavailable. Check your connection settings.')

    def hide_to_tray(self):
        if not self.tray.available:return
        try:self.tray.start()
        except Exception:messagebox.showwarning('System tray','Could not create the tray icon. SENTINEL remains open.',parent=self.root)

    def request_close(self):
        if self.c.prefs['close_to_tray'] and self.tray.available and not self.update_installing:self.hide_to_tray()
        else:self.close()

    def poll_tray(self):
        for command in self.tray.drain():
            if command=='ready':self.root.withdraw()
            elif command=='restore':self.root.deiconify();self.root.lift()
            elif command=='exit':self.close();return False
            elif command=='error':self.root.deiconify();messagebox.showwarning('System tray','Tray icon unavailable; SENTINEL remains open.',parent=self.root)
        return True

    def build_alert_settings(self):
        p=self.page_frame('SENTINEL ALERT');r=card(p);r.pack(fill='x',pady=(0,8))
        prefs=self.c.prefs
        label(r,'IN-GAME WARNING POPUPS',15,TEXT,PANEL,True).pack(anchor='w',padx=14,pady=(10,3))
        self.alert_enabled=tk.BooleanVar(value=prefs['alert_overlay'])
        self.alert_info=tk.BooleanVar(value=prefs['alert_info'])
        self.alert_corner=tk.StringVar(value=prefs['alert_corner'])
        self.alert_scale=tk.IntVar(value=prefs['alert_scale'])
        self.alert_opacity=tk.IntVar(value=prefs['alert_opacity'])
        self.alert_volume=tk.IntVar(value=prefs['alert_volume'])
        toggles=tk.Frame(r,bg=PANEL);toggles.pack(fill='x',padx=14,pady=4)
        self.alert_enable_check=ttk.Checkbutton(toggles,text='Enable warning overlay',variable=self.alert_enabled,command=self.save_alert_settings)
        self.alert_enable_check.pack(side='left')
        ttk.Checkbutton(toggles,text='Include brief advisories',variable=self.alert_info,command=self.save_alert_settings).pack(side='left',padx=16)
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=14,pady=(4,6))
        label(row,'Position',10,MUTED).pack(side='left',padx=(0,5))
        combo=ttk.Combobox(row,textvariable=self.alert_corner,values=CORNERS,state='readonly',width=13)
        combo.pack(side='left',padx=(0,13));combo.bind('<<ComboboxSelected>>',lambda _:self.reset_overlay_anchor('alert'))
        for title,var,low,high in [('Scale %',self.alert_scale,70,160),('Opacity %',self.alert_opacity,50,100)]:
            label(row,title,10,MUTED).pack(side='left',padx=(0,5))
            tk.Spinbox(row,from_=low,to=high,increment=5,textvariable=var,width=5,command=self.save_alert_settings,
                       bg=PANEL2,fg=TEXT,buttonbackground=PANEL2,relief='flat',state='readonly',readonlybackground=PANEL2).pack(side='left',padx=(0,10))
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=14,pady=(2,6))
        self.alert_preview_level=tk.StringVar(value=LEVEL_NAMES[LEVELS[0]])
        ttk.Combobox(row,values=tuple(LEVEL_NAMES.values()),textvariable=self.alert_preview_level,state='readonly',width=18).pack(side='left',padx=(0,7))
        self.alert_preview_button=button(row,'Preview popup (30s)',self.preview_alert_overlay,True);self.alert_preview_button.pack(side='left')
        self.alert_hide_button=button(row,'Hide preview',self.overlay.stop_alert_preview);self.alert_hide_button.pack(side='left',padx=7)
        self.alert_status=label(r,'',10,MUTED);self.alert_status.configure(wraplength=660,justify='left');self.alert_status.pack(fill='x',padx=14,pady=(0,8))

        r=card(p);r.pack(fill='x',pady=(0,8))
        label(r,'SUPPLEMENTAL ELECTRONIC CUES',15,TEXT,PANEL,True).pack(anchor='w',padx=14,pady=(10,3))
        hint=label(r,'Optional one-shots. Betty and existing sounds retain priority; a busy warning channel skips the extra cue.',10,MUTED)
        hint.configure(wraplength=650,justify='left');hint.pack(fill='x',padx=14,pady=(0,4))
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=14,pady=4)
        self.alert_cues={}
        for level in LEVELS:
            var=tk.BooleanVar(value=level in prefs['alert_cues']);self.alert_cues[level]=var
            ttk.Checkbutton(row,text=LEVEL_NAMES[level].title(),variable=var,command=self.save_alert_settings).pack(side='left',padx=(0,12))
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=14,pady=(0,9))
        label(row,'Cue volume %',10,MUTED).pack(side='left',padx=(0,6))
        tk.Spinbox(row,from_=0,to=100,increment=5,textvariable=self.alert_volume,width=5,command=self.save_alert_settings,
                   bg=PANEL2,fg=TEXT,buttonbackground=PANEL2,relief='flat',state='readonly',readonlybackground=PANEL2).pack(side='left',padx=(0,10))
        self.alert_sound_button=button(row,'Play selected test tone',self.preview_alert_sound);self.alert_sound_button.pack(side='left')

        r=card(p);r.pack(fill='both',expand=True)
        label(r,'POPUP FILTER',14,TEXT,PANEL,True).pack(anchor='w',padx=14,pady=(8,2))
        label(r,'Click individual rows to show or hide them. This does not mute Betty.',10,MUTED).pack(anchor='w',padx=14,pady=(0,4))
        body=tk.Frame(r,bg=PANEL);body.pack(fill='both',expand=True,padx=14,pady=(0,8))
        scroll=ttk.Scrollbar(body,orient='vertical');scroll.pack(side='right',fill='y')
        self.alert_list=tk.Listbox(body,selectmode='multiple',exportselection=False,bg=PANEL2,fg=TEXT,
                                  selectbackground='#30434c',selectforeground=TEXT,highlightthickness=0,bd=0,
                                  font=('Segoe UI',10),height=6,yscrollcommand=scroll.set)
        self.alert_list.pack(side='left',fill='both',expand=True);scroll.configure(command=self.alert_list.yview)
        self.alert_names=tuple(ALERT_CATALOGUE)
        for i,name in enumerate(self.alert_names):
            level,title,_=ALERT_CATALOGUE[name];self.alert_list.insert('end',LEVEL_NAMES[level]+'  /  '+title)
            self.alert_list.itemconfigure(i,foreground='#'+COLORS[level])
            if name not in prefs['alert_disabled']:self.alert_list.selection_set(i)
        self.alert_list.bind('<<ListboxSelect>>',lambda _:self.save_alert_settings())
        if not OVERLAY_AVAILABLE:self.alert_enable_check.configure(state='disabled')

    def reset_overlay_anchor(self,prefix):
        try:self.c.save_preferences(**{prefix+'_position':None})
        except OSError:return
        getattr(self,'save_'+prefix+'_settings')()

    def save_alert_settings(self):
        selection=set(self.alert_list.curselection())
        try:
            self.c.save_preferences(alert_overlay=self.alert_enabled.get(),alert_info=self.alert_info.get(),
                alert_corner=self.alert_corner.get(),alert_scale=self.alert_scale.get(),alert_opacity=self.alert_opacity.get(),
                alert_disabled=tuple(n for i,n in enumerate(self.alert_names) if i not in selection),
                alert_cues=tuple(level for level,var in self.alert_cues.items() if var.get()),alert_volume=self.alert_volume.get())
        except (OSError,tk.TclError):
            messagebox.showwarning('SENTINEL ALERT','Could not save your alert settings.',parent=self.root)
            return
        self.overlay_next=0
        self.render_alert_settings()

    def selected_alert_level(self):
        return next((level for level,name in LEVEL_NAMES.items() if name==self.alert_preview_level.get()),LEVELS[0])

    def preview_alert_overlay(self):
        if self.c.mode!='Offline':return
        self.overlay.preview_alert(self.selected_alert_level());self.overlay_next=0;self.render_alert_settings()

    def preview_alert_sound(self):
        try:
            if self.c.audio_error:raise ValueError(self.c.audio_error)
            self.c.preview_alert_cue(self.selected_alert_level())
        except (ValueError,OSError) as exc:messagebox.showwarning('Test tone',str(exc),parent=self.root)

    def render_alert_settings(self):
        offline=self.c.mode=='Offline' and not self.update_installing
        self._set(self.alert_preview_button,state='normal' if offline and OVERLAY_AVAILABLE else 'disabled')
        self._set(self.alert_hide_button,state='normal' if offline and OVERLAY_AVAILABLE else 'disabled')
        self._set(self.alert_sound_button,state='normal' if offline else 'disabled')
        status=self.overlay.alert_status if OVERLAY_AVAILABLE else 'Native overlay requires Windows.'
        if time.monotonic()<self.overlay.alert_preview_until:status+=' • Alt-Tab to Star Citizen within 30 seconds.'
        self._set(self.alert_status,text=status+' • Borderless / windowed mode.')

    def build_intel(self):
        page=self.page_frame('Intel')
        self.intel_canvas=tk.Canvas(page,bg=BG,highlightthickness=0,width=1,height=1)
        scroll=ttk.Scrollbar(page,orient='vertical',command=self.intel_canvas.yview)
        scroll.pack(side='right',fill='y');self.intel_canvas.pack(side='left',fill='both',expand=True)
        self.intel_canvas.configure(yscrollcommand=scroll.set)
        p=tk.Frame(self.intel_canvas,bg=BG)
        inner=self.intel_canvas.create_window((0,0),window=p,anchor='nw')
        p.bind('<Configure>',lambda _:self.intel_canvas.configure(scrollregion=self.intel_canvas.bbox('all')))
        wrap_labels=[]
        def resize(event):
            self.intel_canvas.itemconfigure(inner,width=event.width)
            for widget in wrap_labels:widget.configure(wraplength=max(200,event.width-40))
        self.intel_canvas.bind('<Configure>',resize)
        page.bind_all('<MouseWheel>',lambda e:self.intel_canvas.yview_scroll(-int(e.delta/120),'units') if self.page=='Intel' else None,add='+')
        r=card(p);r.pack(fill='x',pady=(0,12))
        label(r,'SENTINEL INTEL  /  QUANTUM DESTINATION',15,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(14,4))
        note=label(r,'Click-through overlay for Star Citizen in borderless or windowed mode. Shows during quantum travel or at a known gateway with the game focused. No injection or focus stealing.',10,MUTED)
        note.configure(wraplength=650,justify='left');wrap_labels.append(note);note.pack(fill='x',padx=18,pady=(0,9))
        self.intel_enabled=tk.BooleanVar(value=self.c.prefs['intel_overlay'])
        self.intel_check=ttk.Checkbutton(r,text='Enable in-game destination overlay',variable=self.intel_enabled,command=self.save_intel_settings)
        self.intel_check.pack(anchor='w',padx=18,pady=4)
        self.intel_corner=tk.StringVar(value=self.c.prefs['intel_corner'])
        self.intel_scale=tk.IntVar(value=self.c.prefs['intel_scale'])
        self.intel_opacity=tk.IntVar(value=self.c.prefs['intel_opacity'])
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=18,pady=6)
        label(row,'Position',10,MUTED).pack(side='left',padx=(0,8))
        combo=ttk.Combobox(row,textvariable=self.intel_corner,values=CORNERS,state='readonly',width=15)
        combo.pack(side='left',padx=(0,20));combo.bind('<<ComboboxSelected>>',lambda _:self.reset_overlay_anchor('intel'))
        for title,var,low,high in [('Scale %',self.intel_scale,70,160),('Opacity %',self.intel_opacity,50,100)]:
            label(row,title,10,MUTED).pack(side='left',padx=(0,5))
            spin=tk.Spinbox(row,from_=low,to=high,increment=5,textvariable=var,width=5,command=self.save_intel_settings,bg=PANEL2,fg=TEXT,insertbackground=TEXT,buttonbackground=PANEL2,relief='flat',state='readonly',readonlybackground=PANEL2)
            spin.pack(side='left',padx=(0,15))
        actions=tk.Frame(r,bg=PANEL);actions.pack(fill='x',padx=18,pady=(2,9))
        self.intel_preview_btn=button(actions,f'Preview overlay ({PREVIEW_SECONDS}s)',self.preview_intel,True);self.intel_preview_btn.pack(side='left')
        self.gateway_preview_btn=button(actions,'Preview gateway',lambda:self.preview_intel(True));self.gateway_preview_btn.pack(side='left',padx=8)
        button(actions,'Hide preview',self.overlay.stop_preview).pack(side='left')
        self.intel_status=label(r,'',10,MUTED);self.intel_status.configure(wraplength=650,justify='left');wrap_labels.append(self.intel_status);self.intel_status.pack(fill='x',padx=18,pady=(0,14))
        if not OVERLAY_AVAILABLE:
            self.intel_check.configure(state='disabled');self.intel_preview_btn.configure(state='disabled');self.gateway_preview_btn.configure(state='disabled')
        r=card(p);r.pack(fill='x',pady=(0,12))
        label(r,'Intel Network',15,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(14,4))
        note=label(r,'Risk lookup is public and on by default for live destinations. Lookups send destination IDs and a pseudonymous shard digest; uncheck below to stop all Intel Network requests. Reporting is separate, off by default, and requires a pilot key.',10,MUTED)
        note.configure(wraplength=650,justify='left');wrap_labels.append(note);note.pack(fill='x',padx=18,pady=(0,8))
        self.current_intel=tk.BooleanVar(value=self.c.prefs['current_intel'])
        ttk.Checkbutton(r,text='Monitor current location risk (sends current system/location IDs + shard digest)',variable=self.current_intel,
                        command=self.save_current_intel).pack(anchor='w',padx=18,pady=4)
        label(r,'Risk increases are visual advisories when SENTINEL ALERT advisories are enabled.',10,MUTED).pack(anchor='w',padx=18,pady=(0,4))
        self.network_lookup=tk.BooleanVar(value=self.c.prefs['intel_lookup'])
        self.network_lookup_check=ttk.Checkbutton(r,text='Retrieve risk automatically (no key required)',variable=self.network_lookup,command=self.toggle_lookup)
        self.network_lookup_check.pack(anchor='w',padx=18,pady=4)
        fields=tk.Frame(r,bg=PANEL);fields.pack(fill='x',padx=18,pady=4);fields.columnconfigure(1,weight=1)
        self.network_origin=tk.StringVar(value=self.c.prefs['intel_origin'])
        self.network_key=tk.StringVar(value=self.reporting_store.load(self.c.prefs['intel_origin']))
        label(fields,'API origin',10,MUTED).grid(row=0,column=0,sticky='w',padx=(0,10),pady=4)
        self.network_origin_entry=tk.Entry(fields,textvariable=self.network_origin,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief='flat')
        self.network_origin_entry.grid(row=0,column=1,sticky='ew',ipady=6)
        button(fields,'Apply',self.apply_network_origin).grid(row=0,column=2,padx=(8,0))
        label(fields,'Reporting key',10,MUTED).grid(row=1,column=0,sticky='w',padx=(0,10),pady=4)
        self.network_key_entry=tk.Entry(fields,textvariable=self.network_key,show='•',bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief='flat')
        self.network_key_entry.grid(row=1,column=1,sticky='ew',ipady=6)
        self.forget_key_button=button(fields,'Forget key',self.forget_reporting_key);self.forget_key_button.grid(row=1,column=2,padx=(8,0))
        self.key_hint=label(r,'Reporting key is saved securely for this Windows account. Reporting itself is session-only.' if self.reporting_store.available else 'Secure key storage is unavailable on this device.',9,MUTED)
        self.key_hint.configure(wraplength=650,justify='left');wrap_labels.append(self.key_hint);self.key_hint.pack(fill='x',padx=18,pady=(0,4))
        self.network_key.trace_add('write',self.schedule_reporting_key_save)
        self.network_key_entry.bind('<FocusOut>',lambda _:self.persist_reporting_key())
        self.network_coverage=tk.BooleanVar(value=False)
        self.network_coverage_check=ttk.Checkbutton(r,text='Also share system-level coverage (optional)',variable=self.network_coverage)
        self.network_coverage_check.pack(anchor='w',padx=18,pady=4)
        self.network_button=button(r,'Enable incident reporting',self.toggle_reporting,True);self.network_button.pack(anchor='w',padx=18,pady=6)
        self.network_status=label(r,'',10,MUTED);self.network_status.configure(wraplength=650,justify='left');wrap_labels.append(self.network_status);self.network_status.pack(fill='x',padx=18,pady=(0,12))
        r=card(p);r.pack(fill='x',pady=(0,12))
        label(r,'Jump-point diagnostics',15,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(14,4))
        note=label(r,'Enable Game Telemetry Debug Info, start before targeting a jump gate, then stop after arriving in the new system. Records location names/IDs, quantum and loading states and anonymous shard labels. No uploads. Only Save report writes a file; closing SENTINEL discards unsaved data.',10,MUTED)
        note.configure(wraplength=650,justify='left');wrap_labels.append(note);note.pack(fill='x',padx=18,pady=(0,6))
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=18,pady=6)
        self.jump_button=button(row,'Start jump capture',self.toggle_jump_capture,True);self.jump_button.pack(side='left')
        self.jump_export=button(row,'Save report…',self.save_jump_report);self.jump_export.pack(side='left',padx=8)
        self.jump_status=label(r,'',10,MUTED);self.jump_status.configure(wraplength=650,justify='left');wrap_labels.append(self.jump_status);self.jump_status.pack(fill='x',padx=18,pady=(0,12))
        r=card(p);r.pack(fill='x',pady=(0,12))
        label(r,'Destination catalogue',15,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(14,4))
        msg=label(r,'Download public UEX location data and match names locally. No player telemetry is sent. Ambiguous or unmatched locations stay unknown.',10,MUTED)
        msg.configure(wraplength=650,justify='left');wrap_labels.append(msg);msg.pack(fill='x',padx=18,pady=(0,5))
        row=tk.Frame(r,bg=PANEL);row.pack(fill='x',padx=18,pady=6)
        self.catalogue_button=button(row,'Download / refresh catalogue',self.refresh_catalogue);self.catalogue_button.pack(side='left')
        self.catalogue_label=label(r,'',10,MUTED);self.catalogue_label.configure(wraplength=650,justify='left');wrap_labels.append(self.catalogue_label);self.catalogue_label.pack(fill='x',padx=18,pady=(0,12))
        r=card(p);r.pack(fill='x')
        label(r,'Current telemetry',15,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(14,4))
        self.intel_details=label(r,'',11,TEXT);self.intel_details.configure(wraplength=650,justify='left');wrap_labels.append(self.intel_details);self.intel_details.pack(fill='x',padx=18,pady=(0,8))
        self.intel_copy_ids=button(r,'Copy risk rule record IDs',self.copy_intel_rule_ids);self.intel_copy_ids.pack(anchor='w',padx=18,pady=(0,8))
        self.intel_diagnostic=label(r,'',10,MUTED);self.intel_diagnostic.configure(wraplength=650,justify='left');wrap_labels.append(self.intel_diagnostic);self.intel_diagnostic.pack(fill='x',padx=18,pady=(0,8))
        hint=label(r,'Shard fields require Game Telemetry Debug Info in Star Citizen. Gateway context is a mapped route, not a confirmed active jump. Unreported or expired risk stays UNKNOWN.',10,MUTED)
        hint.configure(wraplength=650,justify='left');wrap_labels.append(hint);hint.pack(fill='x',padx=18,pady=(0,12))

    def save_current_intel(self):
        try:self.c.save_preferences(current_intel=self.current_intel.get())
        except OSError:self.current_intel.set(self.c.prefs['current_intel'])

    def toggle_lookup(self):
        try:self.c.set_intel_lookup(self.network_lookup.get())
        except (OSError,ValueError):
            self.network_lookup.set(self.c.prefs['intel_lookup'])
            messagebox.showwarning('Intel Network','Could not save lookup preference.',parent=self.root)
        if not self.c.network.enabled:self.network_coverage.set(False)
        self.render_intel()

    def apply_network_origin(self):
        from .intel_network import endpoint
        try:origin=endpoint(self.network_origin.get())
        except ValueError as exc:
            messagebox.showwarning('Intel Network',str(exc),parent=self.root);return
        if origin==self.c.prefs['intel_origin']:
            self.network_origin.set(origin);return
        if not messagebox.askyesno('Change Intel API',f'Use {origin} for automatic risk lookups? This changes the recipient of destination IDs and shard digests. Any active reporting key will be cleared.',parent=self.root):
            self.network_origin.set(self.c.prefs['intel_origin']);return
        try:self.c.set_intel_lookup(self.network_lookup.get(),origin)
        except (OSError,ValueError):
            messagebox.showwarning('Intel Network','Could not save API origin.',parent=self.root);return
        self.network_origin.set(origin);self.network_key.set('');self.persist_reporting_key();self.network_coverage.set(False)
        self.render_intel()

    def toggle_reporting(self):
        network=self.c.network
        if network.share:
            network.disable_reporting();self.network_coverage.set(False)
        else:
            if not network.enabled:return
            if self.network_origin.get().rstrip('/')!=network.origin:
                messagebox.showwarning('Intel Network','Apply your API origin before enabling reporting.',parent=self.root);return
            if not messagebox.askyesno('Intel reporting consent','Contribute inferred major radar-lock and missile incidents and optionally submit explicit manual observations to the configured API? Reports include current system/location, shard digest and receipt time; they expire after 15 minutes. No player handle, raw telemetry or telemetry passphrase is sent. If system coverage is checked, share your current system and shard digest every 60 seconds while live in a vehicle; no location or coordinate is included. Coverage expires after 150 seconds and is not stored on disk. The reporting key is saved securely for this Windows account, but consent is not saved. Enable for this app session?',parent=self.root):return
            try:network.enable_reporting(self.network_key.get(),self.network_coverage.get())
            except ValueError as exc:
                messagebox.showwarning('Intel Network',str(exc),parent=self.root);return
            self.persist_reporting_key()
        self.render_intel()

    def schedule_reporting_key_save(self,*_):
        if self._key_save_after is not None:self.root.after_cancel(self._key_save_after)
        self._key_save_after=self.root.after(500,self.persist_reporting_key)

    def persist_reporting_key(self):
        if self._key_save_after is not None:
            self.root.after_cancel(self._key_save_after);self._key_save_after=None
        if not self.reporting_store.available:return
        from .intel_network import KEY
        value=self.network_key.get().strip()
        origin=self.c.prefs['intel_origin']
        try:
            if KEY.fullmatch(value):
                if self.reporting_store.load(origin)!=value:self.reporting_store.save(origin,value)
                msg='Reporting key saved securely. Reporting consent is session-only.'
            else:
                self.reporting_store.forget()
                msg='Enter an issued key to save it securely.' if value else 'No reporting key saved.'
            self._set(self.key_hint,text=msg,fg=MUTED)
        except (OSError,ValueError):
            self._set(self.key_hint,text='Windows could not save or remove the reporting key. Try again.',fg=RED)

    def forget_reporting_key(self):
        self.c.network.disable_reporting()
        self.network_coverage.set(False);self.network_key.set('');self.persist_reporting_key()
        self.render_intel()

    def render_network(self):
        network=self.c.network
        self._set(self.network_button,text='Disable incident reporting' if network.share else 'Enable incident reporting',
                  state='normal' if network.enabled else 'disabled')
        self._set(self.network_key_entry,state='normal' if not network.share else 'disabled')
        self._set(self.network_coverage_check,state='normal' if network.enabled and not network.share else 'disabled')
        status=network.status
        if network.enabled:status+= ' • Reporting: '+network.report_status if network.share else ' • Public lookup only'
        if network.share:status+=' • Manual: '+network.manual_status
        if network.share and network.coverage:status+=' • Coverage: '+network.heartbeat_status
        self._set(self.network_status,text=status,fg=RED if 'unavailable' in status.casefold() else GREEN if status.startswith('Live Intel') else MUTED)

    def toggle_jump_capture(self):
        capture=self.c.jump_capture
        if capture.active:
            capture.stop()
        else:
            if not self.c.can_capture_jump():return
            replace=' The previous unsaved capture will be discarded.' if capture.started is not None and not self.jump_saved else ''
            if not messagebox.askyesno('Jump-point diagnostic capture',
                'Capture up to 45 minutes of live 5.0 telemetry? The report includes in-game location names and IDs, travel states and per-capture shard aliases, but no player handle, actual shard ID/name or passphrase. It stays in memory until you save it. Review before sharing.'+replace,parent=self.root):return
            try:self.c.start_jump_capture()
            except ValueError as exc:
                messagebox.showwarning('Jump-point diagnostics',str(exc),parent=self.root);return
            self.jump_saved=False
        self.render_intel()

    def save_jump_report(self):
        capture=self.c.jump_capture
        if capture.active or capture.started is None:return
        folder=Path(self.c.recorder.folder)
        try:folder.mkdir(parents=True,exist_ok=True)
        except OSError:folder=Path.home()
        path=filedialog.asksaveasfilename(parent=self.root,title='Save jump-point observation',
            defaultextension='.json',initialdir=str(folder),initialfile='sentinel-jump-test.json',
            filetypes=[('JSON report','*.json'),('All files','*.*')])
        if not path:return
        try:Path(path).write_text(capture.report_text(),encoding='utf-8')
        except (OSError,ValueError):
            messagebox.showwarning('Jump-point diagnostics','Could not save report. Your capture is still available; choose another location.',parent=self.root);return
        self.jump_saved=True
        self.render_intel()

    def render_jump_capture(self):
        capture=self.c.jump_capture
        ready=self.c.can_capture_jump()
        self._set(self.jump_button,text='Stop jump capture' if capture.active else 'Start jump capture',
                  state='normal' if capture.active or ready else 'disabled')
        self._set(self.jump_export,state='normal' if capture.started is not None and not capture.active else 'disabled')
        if capture.started is None:
            text='Ready to capture (45-minute limit).' if ready else 'Connect to live Star Citizen using the 5.0 profile. Enable Game Telemetry Debug Info for shard comparison.'
        else:
            seconds=int(capture.elapsed())
            stats=f'{seconds//60:02d}:{seconds%60:02d} • {capture.frames:,} frames • {len(capture.entries):,} entries'
            text=('Recording • '+stats if capture.active else f'Capture ended ({capture.reason}) • '+stats+
                  (' • Report saved' if self.jump_saved else ' • Save report before closing SENTINEL.'))
        self._set(self.jump_status,text=text,fg=RED if capture.active else GREEN if self.jump_saved else MUTED)

    def save_intel_settings(self):
        try:
            self.c.save_preferences(intel_overlay=self.intel_enabled.get(),intel_corner=self.intel_corner.get(),
                                    intel_scale=self.intel_scale.get(),intel_opacity=self.intel_opacity.get())
        except (OSError,tk.TclError):
            messagebox.showwarning('Intel settings','Could not save overlay settings.',parent=self.root)
            return
        if not self.c.prefs['intel_overlay']:self.overlay.hide()
        self.overlay_next=0
        self.render_intel()

    def preview_intel(self,gateway=False):
        self.overlay.preview(gateway)
        self.overlay_next=0
        self.render_intel()

    def refresh_catalogue(self):
        if self.catalogue_busy:return
        if not messagebox.askyesno('Public UEX catalogue','Download public location records from UEX? Requests contain no player telemetry. This bulk catalogue is cached locally; existing data is retained if refresh fails.',parent=self.root):return
        self.catalogue_busy=True;self.catalogue_message='Downloading public location data…';self.render_intel()
        def work():
            try:
                catalogue=intel_fetch.download_catalogue()
                intel.save_catalogue(self.catalogue_path,catalogue)
                self.catalogue_results.put(catalogue)
            except Exception:
                self.catalogue_results.put(None)
        threading.Thread(target=work,daemon=True,name='public-intel-catalogue').start()

    def poll_intel(self,now):
        try:
            result=self.catalogue_results.get_nowait()
        except queue.Empty:pass
        else:
            self.catalogue_busy=False
            if result is not None:
                self.catalogue=result;self.catalogue_message='Catalogue refreshed.'
            else:self.catalogue_message='Refresh failed; existing cache retained. Try again later.'
        if now>=self.overlay_next:
            self.overlay_next=now+.10
            destination=self.c.intel.destination
            self.overlay.tick(destination,self.catalogue,self.c.prefs,self.c.network.result_for(destination),
                              warning=self.c.alert_view if self.c.mode=='Live' else None,
                              alert_preview_allowed=self.c.mode=='Offline')

    def copy_intel_rule_ids(self):
        # User-initiated local copy, no shard ID, account data or coordinates.
        snap=self.c.intel
        rows=[('Current system',snap.current_system_id),('Current location',snap.current_location_id),
              ('Current gateway',snap.current_gate_id)]
        if snap.destination:
            rows.extend([('Destination system',snap.destination.system_id),('Destination location',snap.destination.id)])
        value='\n'.join(f'{name}: {ident}' for name,ident in rows if ident)
        if value:
            self.root.clipboard_clear();self.root.clipboard_append(value)

    def render_intel(self):
        self.render_jump_capture()
        self.render_network()
        enabled=self.c.prefs['intel_overlay']
        preview=time.monotonic()<self.overlay.preview_until
        status=('Native Windows overlay unavailable on this platform.' if not OVERLAY_AVAILABLE else
                self.overlay.error or (f'{self.overlay.status}. Alt-Tab to Star Citizen within {PREVIEW_SECONDS} seconds.' if preview else
                'Overlay disabled.' if not enabled else
                'Intel requires the 5.0 telemetry profile.' if self.c.version!='5.0' else
                'Waiting for live Star Citizen telemetry.' if self.c.mode!='Live' or self.c.last_frame is None else
                self.overlay.status))
        self._set(self.intel_status,text=status)
        count=len(self.catalogue.locations)
        cache=f'{count} public locations cached' if count else 'No location catalogue downloaded'
        if count:
            cache+=f' • Updated {time.strftime("%Y-%m-%d",time.localtime(self.catalogue.updated))}' if self.catalogue.updated else ' • Date unknown'
            if self.catalogue.stale:cache+=' • Stale (refresh recommended)'
        self._set(self.catalogue_label,text=cache+('  /  '+self.catalogue_message if self.catalogue_message else ''))
        self._set(self.catalogue_button,state='disabled' if self.catalogue_busy else 'normal')
        s=self.c.intel
        details=f'Destination: {s.destination.display_name if s.destination else "—"}  |  Phase: {s.destination.phase if s.destination else s.quantum_state or "Not supplied"}\nShard name: {s.shard_name or "Unknown"}\nShard ID: {s.shard_id or "Unknown"}'
        live=self.c.network.result_for(s.destination)
        if live:
            details+=f'\nIntel data: {"CACHED / unavailable or stale" if live.cached else "Live"} • received {live.age_seconds}s ago'
            details+=f'\nSystem risk: {intel.minimum_label(live.system.effective_level,live.system.minimum_level)} | Destination risk: {intel.minimum_label(live.location.effective_level,live.location.minimum_level)}'
            details+=f'\nSystem coverage: {intel.coverage_label(live.system)} (active reporting credentials, not safe status)'
            details+=f'\nManual observations: system {live.system.manual_total} | destination {live.location.manual_total} (unverified)'
        if self.c.prefs['current_intel']:
            current=self.c.network.current_result()
            if current:
                risk=current.location if s.current_location_id else current.system
                age=min((a for a in (risk.last_age_seconds,risk.manual_last_age_seconds) if a is not None),default=None)
                details+=f'\nCurrent risk: {risk.effective_level} • {"CACHED" if current.cached else "Live"}'
                if age is not None:details+=f' • Last report {age+current.age_seconds}s ago'
            else:details+='\nCurrent risk: waiting for eligible live Intel'
        if s.current_system_id:
            details+=f'\nCurrent system: {s.current_system_name or s.current_system_id} | Current location: {s.current_location_name or "Not supplied"}'
            details+=f'\nCurrent system record: {s.current_system_id} | Current location record: {s.current_location_id or "Not supplied"}'
        if s.destination and s.destination.id:
            details+=f'\nDestination record: {s.destination.system_id or "Unknown system"} / {s.destination.id}'
        elif s.destination:
            details+='\nNo exact destination ID supplied by CIG. System risk only; use jump-point diagnostics to capture missing targets.'
        self._set(self.intel_details,text=details)
        self._set(self.intel_copy_ids,state='normal' if s.current_system_id or (s.destination and s.destination.id) else 'disabled')
        self._set(self.intel_diagnostic,text=f"Last Intel: {self.overlay.last_live}\nLast preview: {self.overlay.last_preview}")


    def build_performance(self):
        p=self.page_frame('Performance');r=card(p);r.pack(fill='x')
        label(r,'Performance diagnostics',18,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(16,5))
        label(r,'Local process metrics. No game FPS measurement or uploads.',10,MUTED).pack(anchor='w',padx=18,pady=(0,12))
        body=tk.Frame(r,bg=PANEL);body.pack(fill='x',padx=18,pady=(0,18));body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=1)
        self.metric_values={}
        fields=[('cpu','CPU (one logical core)'),('ram','Memory (working set)'),('hz','Live telemetry rate'),('queue','Queued frames'),('received','Received / processed'),('drops','Dropped / stale frames'),('lag','Frame processing delay'),('latency','Audio output latency (estimate)'),('underflows','Audio underruns'),('cache','Cached audio')]
        for i,(name,caption) in enumerate(fields):
            b=card(body);b.grid(row=i//2,column=i%2,sticky='nsew',padx=4,pady=4)
            label(b,caption,10,MUTED).pack(anchor='w',padx=12,pady=(8,0));v=label(b,'—',17,TEXT,PANEL,True);v.pack(anchor='w',padx=12,pady=(0,8));self.metric_values[name]=v
        label(p,'Telemetry and warning processing continue at the normal cadence while the app is hidden.',10,MUTED,BG).pack(anchor='w',pady=8)

    def refresh_metrics(self):
        m=self.metrics.sample(self.c)
        def fmt(key,unit,precision=1):return '—' if m[key] is None else f"{m[key]:.{precision}f} {unit}"
        values={'cpu':fmt('cpu_percent','%'),'ram':fmt('ram_mib','MiB'),'hz':fmt('telemetry_hz','Hz'),
                'queue':str(m['queued']),'received':f"{m['received']} / {m['processed']}" if m['mode']=='Live' else '—',
                'drops':f"{m['dropped']} / {m['stale']}" if m['mode']=='Live' else '—',
                'lag':fmt('processing_lag_ms','ms'),'latency':fmt('audio_latency_ms','ms'),
                'underflows':str(m['audio_underflows']) if m['audio_underflows'] is not None else '—','cache':fmt('cache_mib','MiB')}
        for name,value in values.items():self._set(self.metric_values[name],text=value)

    def build_recordings(self):
        p=self.page_frame('Recordings');r=card(p);r.pack(fill='x');label(r,'Local diagnostic recording',17,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(16,5));txt=label(r,'Opt-in only. Records warning-relevant fields, not player handle, location, balance or contracts. Files remain on your PC. Review them before sharing.',11,MUTED);txt.configure(wraplength=720,justify='left');txt.pack(fill='x',padx=18,pady=(0,14));self.rec_status=label(r,'Not recording',11,GREEN);self.rec_status.pack(anchor='w',padx=18);a=tk.Frame(r,bg=PANEL);a.pack(fill='x',padx=18,pady=16);self.rec_btn=button(a,'Start recording',self.record,True);self.rec_btn.pack(side='left');button(a,'Open folder',self.open_folder).pack(side='left',padx=8);button(a,'Copy vehicle diagnostics',self.copy_vehicle_diagnostics).pack(side='left',padx=8)

    def build_updates(self):
        p=self.page_frame('Updates');r=card(p);r.pack(fill='x')
        label(r,'SENTINEL updates',17,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(18,4))
        label(r,f'Installed version  {VERSION}',11,MUTED).pack(anchor='w',padx=18,pady=(0,8))
        self.update_status=label(r,'Checking is available in the packaged Windows build.' if not self.update_enabled else 'Ready to check the preview channel.',11,TEXT,PANEL)
        self.update_status.configure(wraplength=680,justify='left');self.update_status.pack(fill='x',padx=18,pady=10)
        self.update_progress=ttk.Progressbar(r,orient='horizontal',mode='determinate',maximum=100);self.update_progress.pack(fill='x',padx=18,pady=7)
        actions=tk.Frame(r,bg=PANEL);actions.pack(fill='x',padx=18,pady=(6,18))
        self.check_button=button(actions,'Check for updates',self.check_updates);self.check_button.pack(side='left')
        self.install_button=button(actions,'Download + install',self.install_new,True);self.install_button.pack(side='left',padx=10)
        self._set(self.install_button,state='disabled'); self._set(self.check_button,state='normal' if self.update_enabled else 'disabled')
        disclaimer=label(r,'Preview builds are unsigned. Downloads are checked against GitHub release SHA-256 metadata. Updates run only after you confirm, with the old installation retained as a backup.',10,MUTED)
        disclaimer.configure(wraplength=680,justify='left');disclaimer.pack(fill='x',padx=18,pady=(0,12))
        self.install_pc_button=None
        if self.update_enabled:
            from .installation import windows_paths, WindowsRegistration, registered, _same
            try:
                paths=windows_paths()
                managed=_same(config.APP_DIR,paths.root) and registered(paths,WindowsRegistration(paths))
                label(r,'Installation location',11,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(4,0))
                location=label(r,str(config.APP_DIR),10,MUTED)
                location.configure(wraplength=680,justify='left');location.pack(fill='x',padx=18,pady=(0,8))
                self.install_pc_button=button(r,'Move installation' if managed else 'Install SENTINEL on this PC',
                                              self.move_installation if managed else self.install_on_pc)
                self.install_pc_button.pack(anchor='w',padx=18,pady=(0,14))
            except (OSError,ValueError):pass

    def move_installation(self):
        if self.c.mode!='Offline' or self.update_busy or self.update_installing:return
        from .installation import windows_paths, launch_relocator
        from .install_ui import choose_move
        try:
            dest=choose_move(self.root,windows_paths())
            if not dest:return
            if self.c.mode!='Offline' or self.update_busy or self.update_installing:return
            launch_relocator(config.APP_DIR,dest)
        except (OSError,ValueError) as exc:
            messagebox.showwarning('Move SENTINEL',str(exc),parent=self.root);return
        self.close()


    def install_on_pc(self):
        if self.c.mode!='Offline' or self.update_busy or self.update_installing:return
        from .installation import launch_app
        try:launch_app(config.APP_DIR,('--install',))
        except OSError:
            messagebox.showwarning('SENTINEL Setup','Could not open the installation wizard.',parent=self.root);return
        self.close()


    def check_updates(self):
        if not self.update_enabled or self.update_busy: return
        self.update_busy=True;self._set(self.check_button,state='disabled');self._set(self.install_button,state='disabled');self.update_status.config(text='Checking official GitHub preview releases…')
        def work():
            try: self.update_queue.put(('checked',updater.check_for_update()))
            except Exception: self.update_queue.put(('error','Could not check for updates. Check your internet connection and try again.'))
        threading.Thread(target=work,daemon=True,name='update-check').start()

    def install_new(self):
        if self.update_busy or not self.available_update or self.c.mode!='Offline': return
        update=self.available_update
        if not messagebox.askyesno('Install preview update',f'Download and install {update.version}? SENTINEL will close and restart. The unsigned preview is checked using GitHub SHA-256 metadata. Your settings and recordings are preserved and the previous installation is backed up.',parent=self.root): return
        self.update_busy=True;self.update_installing=True;self._set(self.check_button,state='disabled');self._set(self.install_button,state='disabled');self.update_progress['value']=0
        self.update_status.config(text=f'Downloading {update.version}…')
        def work():
            try:
                path=Path(tempfile.mkdtemp(prefix='sentinel-update-'))/'update.zip'
                updater.download_update(update,path,lambda done,total:self.update_queue.put(('progress',done*100/total)))
                self.update_queue.put(('downloaded',(path,update)))
            except Exception: self.update_queue.put(('error','Download or integrity verification failed. No files were replaced.'))
        threading.Thread(target=work,daemon=True,name='update-download').start()

    def poll_updates(self):
        while True:
            try: kind,value=self.update_queue.get_nowait()
            except queue.Empty: break
            if kind=='progress': self.update_progress['value']=value;continue
            self.update_busy=False
            if kind=='checked':
                self.available_update=value
                self.update_status.config(text=f'Update {value.version} available. Disconnect before installing.' if value else 'No newer verified preview is available.')
                if value and self.page!='Updates': self.nav['Updates'].configure(text='Updates  •  NEW')
            elif kind=='error':
                self.update_installing=False;self.update_status.config(text=value)
            elif kind=='downloaded':
                path,update=value
                try:
                    if self.c.mode!='Offline': raise ValueError('Disconnect first.')
                    updater.launch_helper(config.APP_DIR,path,update)
                except Exception:
                    self.update_installing=False;self.update_status.config(text='Could not start the updater. Your current installation is unchanged.')
                else:
                    self.root.after_idle(self.close);return
        self._set(self.check_button,state='normal' if self.update_enabled and not self.update_busy else 'disabled')
        self._set(self.install_button,state='normal' if self.available_update and not self.update_busy and not self.update_installing and self.c.mode=='Offline' else 'disabled')
        if self.install_pc_button:self._set(self.install_pc_button,state='normal' if not self.update_busy and not self.update_installing and self.c.mode=='Offline' else 'disabled')

    def build_about(self):
        p=self.page_frame('About');r=card(p);r.pack(fill='x');label(r,'REDLINE SENTINEL',20,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(18,4));text=('v'+VERSION+' rebuild preview\n\nBased on SC Betty by TurboSock (MIT). Voice and original warning tones: TurboSock / SC Betty (CC BY 4.0). Additional system tones are original SENTINEL assets.\n\nStar Citizen 5.0 protocol definitions from CIG StarDeck, under the Star Citizen Developer Terms and Licence. Independent, free, non-commercial fan tool. Not endorsed or supported by RSI or CIG.\n\nNo game commands, process injection, or memory reading. Player flight testing confirmed MAJOR_ON = radar lock and MAJOR_FLASHING = active missile. Minor states follow the same steady/flashing mapping provisionally. The dashboard shows the raw MISL state. Combined mode is available in settings.toml. Read the included license notices.\n\nSupport / privacy: repository issues for general questions; contact the repository owner privately for sensitive material. Never share a passphrase or raw personal telemetry.')
        l=label(r,text,11,MUTED);l.configure(wraplength=730,justify='left');l.pack(fill='x',padx=18,pady=(0,18))

    def connect(self):
        if self.update_installing: return
        value=self.passphrase.get()
        try:
            self.c.start_live(self.profile.get(),value,int(self.port.get()))
        except Exception as e:
            messagebox.showerror('Connection',str(e),parent=self.root);return
        try:self.c.save_preferences(profile=self.profile.get(),port=int(self.port.get()))
        except OSError:messagebox.showwarning('Connection','Connection started, but settings could not be saved.',parent=self.root)
        if self.profile.get()=='5.0':
            try:
                if self.remember.get() and self.credential_store.available: self.credential_store.save(value)
                else: self.credential_store.forget();self.passphrase.set('')
            except (OSError,ValueError):
                messagebox.showwarning('Passphrase','Connection started, but Windows could not save the passphrase.',parent=self.root)
        self._preflight_sounds=None;self.render_rows();self.show('Dashboard');self.refresh()

    def remember_changed(self):
        if not self.remember.get(): self.forget_passphrase(clear_field=False)

    def forget_passphrase(self,clear_field=True):
        try:
            self.credential_store.forget();self.remember.set(False)
            if clear_field: self.passphrase.set('')
        except OSError:
            messagebox.showwarning('Passphrase','Windows could not remove the saved passphrase.',parent=self.root)

    def demo(self):
        if self.update_installing: return
        self.c.start_demo();self._preflight_sounds=None;self.render_rows();self.show('Dashboard');self.refresh()
    def stop(self): self.c.stop();self.overlay.stop_preview();self.overlay.stop_alert_preview();self.refresh()
    def preview(self,n):
        try:
            if self.c.audio_error: raise ValueError(self.c.audio_error)
            self.c.preview(n)
        except ValueError as e: messagebox.showinfo('Preview',str(e),parent=self.root)
    def record(self):
        if self.c.recorder.active:self.c.recorder.stop()
        elif self.c.mode=='Offline':messagebox.showinfo('Recorder','Connect to a game or run a simulation first.',parent=self.root)
        else:self.c.recorder.start()
    def copy_vehicle_diagnostics(self):
        # Explicit clipboard action; no log, network upload or player identifiers.
        import json
        from .dashboard import vehicle_diagnostics
        c=self.c
        if c.last_frame is None:
            messagebox.showinfo('Vehicle diagnostics','Connect to live telemetry and sit in the vehicle first.',parent=self.root);return
        frame={key:value[0] for key,value in c.state.sections.items() if key in ('actor','vehicle') and c.state.now-value[1]<=c.state.stale_after_s}
        data=vehicle_diagnostics(frame)
        self.root.clipboard_clear();self.root.clipboard_append(json.dumps(data,indent=2))
        messagebox.showinfo('Vehicle diagnostics','Copied vehicle and seat fields. Review the clipboard before sharing; nothing was uploaded.',parent=self.root)

    def open_folder(self):
        path=self.c.recorder.folder;os.makedirs(path,exist_ok=True)
        if hasattr(os,'startfile'):os.startfile(path)
        else:messagebox.showinfo('Recorded files',path,parent=self.root)
    def close(self):
        if self.closing:return
        self.closing=True
        self.persist_reporting_key()
        if self._after_id is not None:
            try:self.root.after_cancel(self._after_id)
            except tk.TclError:pass
        self.overlay.close();self.tray.stop();self.c.close();self.root.destroy()

    @staticmethod
    def _set(widget, **properties):
        """Avoid Tcl calls for values that have not changed."""
        cache=getattr(widget,'_sentinel_properties',None)
        if cache is None:cache={};widget._sentinel_properties=cache
        changed={k:v for k,v in properties.items() if cache.get(k)!=v}
        if changed:widget.config(**changed);cache.update(changed)

    def refresh(self, automatic=False):
        # Exactly one heartbeat chain. Explicit refreshes from tests/actions cancel
        # the pending scheduled callback instead of creating parallel chains.
        if self._after_id is not None:
            try:self.root.after_cancel(self._after_id)
            except tk.TclError:pass
            self._after_id=None
        if self.closing or not self.poll_tray():return
        try:self.c.poll()
        except Exception as e:
            self.c.stop();self.overlay.hide();self._set(self.detail,text='Session error: '+str(e)[:110])
            self._after_id=self.root.after(500,lambda:self.refresh(True));return
        self.poll_updates()
        now=time.monotonic()
        self.poll_intel(now)
        hidden=self.root.state() in ('withdrawn','iconic')
        # Do not slow the 50-ms live/simulation warning heartbeat. Drawing is capped
        # at 10 Hz, and a hidden window does no periodic dashboard/widget work.
        if not automatic or (not hidden and now-self._last_render>=.1):
            self.render_current();self._last_render=now
        delay=50 if self.c.mode!='Offline' else 150
        self._after_id=self.root.after(delay,lambda:self.refresh(True))

    def render_current(self):
        c=self.c;mode=c.mode;receiving=c.last_frame is not None;conn=c.conn
        state='SIMULATION' if mode=='Simulation' else ('LIVE' if receiving else ('STALE' if conn and conn.status=='CONNECTED' else conn.status if conn else 'OFFLINE'))
        self._set(self.status,text='●  '+state,fg=GOLD if mode=='Simulation' else GREEN if receiving else RED if state in ('AUTH REQUIRED','ERROR','INCOMPATIBLE') else MUTED)
        msg=c.audio_error or ('No recent telemetry frames; warnings paused.' if state=='STALE' else conn.detail if conn else 'Simulated test flight; not connected to Star Citizen' if mode=='Simulation' else 'Ready to connect')
        self._set(self.detail,text=msg)
        if self.page=='Connection':self._set(self.connection_msg,text=conn.detail if conn else 'Not connected to the game')
        if self.page=='Dashboard':
            if self.dashboard_layout=='cockpit' and self.cockpit is not None:self.cockpit.refresh(c,receiving)
            else:self.render_dashboard(receiving,conn)
        if self.page=='Systems':self.render_systems(receiving)
        if self.page=='Warning library':
            for b in self.preview_buttons:self._set(b,state='normal' if mode=='Offline' else 'disabled')
        if self.page=='Recordings':
            self._set(self.rec_btn,text='Stop recording' if c.recorder.active else 'Start recording')
            self._set(self.rec_status,text=f'Recording: {c.recorder.frames} frames' if c.recorder.active else f'Last recording: {c.recorder.frames} frames' if c.recorder.frames else 'Not recording')
        if self.page=='Settings':
            profile=c.active_profile
            self._set(self.active_profile_status,text='Active: '+(f"{profile['model'] or 'All vehicles'} / {profile['role']}" if profile else 'Default'))
            offline=(mode=='Offline' and not self.update_installing)
            self._set(self.apply_output_btn,state='normal' if offline else 'disabled');self._set(self.experimental_check,state='normal' if offline else 'disabled')
        if self.page=='Pre-flight' and time.monotonic()>=self.preflight_next:
            self.preflight_next=time.monotonic()+1;self.refresh_preflight(scan=False)
        if self.page=='Intel':self.render_intel()
        if self.page=='SENTINEL ALERT':self.render_alert_settings()
        if self.page=='Performance' and time.monotonic()>=self.metrics_next:
            self.metrics_next=time.monotonic()+1;self.refresh_metrics()

    def render_dashboard(self,receiving,conn):
        c=self.c
        pilot=c.pilot if receiving else Pilot()
        from .vehicle_identity import reported_identity
        # The 5.0 contract is a complete frame. Do not recover a past vehicle
        # from a missing current vehicle section or guess from a generic seat.
        if receiving and c.version=='5.0':
            vehicle=pilot.vehicle or pilot.model
            model=pilot.model
        elif receiving:
            model=reported_identity(c.state.get('ship_model') or '')
            vehicle=reported_identity(c.state.get('ship_name') or '') or model
        else:vehicle=model=''
        seated_missing=bool(receiving and not vehicle and (pilot.seated or c.state.get('locomotion')=='SEATED'))
        vehicle_type=(pilot.kind or c.state.get('vehicle_type')) if receiving and vehicle else ''
        if vehicle and c.mode=='Simulation':vehicle=vehicle.removesuffix(' (simulation)')
        self._set(self.ship,text=vehicle or ('Seated / vehicle not reported' if seated_missing else 'On foot / no vehicle' if receiving else 'No vehicle connected'))
        context=' • '.join(x for x in (pilot.manufacturer,vehicle_type if vehicle_type!='UNSPECIFIED' else '',c.state.get('crew_role') or c.state.get('locomotion') if receiving else '',c.state.get('master_mode') if receiving else '') if x)
        self._set(self.context,text=(' • '.join(x for x in (context,'Vehicle identity not supplied by CIG') if x) if seated_missing else context or 'Connect to Star Citizen'))
        self.schematic.set_vehicle(model,vehicle,seated_without_identity=seated_missing,heading=pilot.systems.heading,shields=pilot.systems.faces)
        self._set(self.pilot_name,text=pilot.name or ('Player not reported' if receiving else 'No player connected'))
        for name,val in self.vital_values.items():
            value=getattr(pilot,name)
            self._set(val,text='—' if value is None else f'{value*100:.0f}%')
            if name not in self.vital_last or value!=self.vital_last[name]:self.draw_vital(name,value)
        self._set(self.bio_status,text=f"Heart rate: {f'{pilot.heart:.0f} BPM' if pilot.heart else '—'}  •  Stamina unavailable")
        current=c.manual_report_context()
        self._set(self.report_button,state='normal' if not c.network.share or (current and c.network.manual_context==current) else 'disabled')
        if c.network.share:
            where=(c.intel.current_location_name or c.intel.current_location_id or c.intel.current_system_name or c.intel.current_system_id) if current else ''
            report_line=f"{where or 'Live location required'}  •  {c.network.manual_status}"
        else:report_line='Intel reports: enable reporting with an issued key.'
        self._set(self.report_line,text=report_line)
        misl=c.state.get('missile_light') if receiving else None
        states=c.settings['states']
        if states['missile_mode']=='combined': warning_mode='Combined warning'
        elif set(states['missile_lock'])=={'MINOR_ON','MAJOR_ON'} and set(states['missile_inbound'])=={'MINOR_FLASHING','MAJOR_FLASHING'}: warning_mode='Steady / flashing split'
        else: warning_mode='Custom MISL split'
        self._set(self.misl_status,text=f"MISL: {misl or 'NO DATA'}  •  {warning_mode}",fg=GOLD if misl in states['light_on'] else MUTED)
        for name,w in self.widgets.items():
            v=c.state.get(name) if receiving else None
            if name=='fps':v=(conn.fps() if conn else 20) if receiving else None
            if v is None or not isinstance(v,(int,float)):s='—'
            elif name in ('hydrogen_fuel','quantum_fuel','shield_level','hull_health'):s=f'{v*100:.0f}%'
            elif name=='radar_altitude':s=f'{v:,.0f} m'
            elif name=='fps':s=f'{v:.0f} Hz'
            else:s=f'{v:,.0f} m/s'
            self._set(w,text=s)
        active=tuple(c.engine.active_alerts()) if receiving else ()
        snapshot=(receiving,active)
        if snapshot!=self._active_snapshot:
            self._active_snapshot=snapshot;self.active.delete(0,'end');self._set(self.active,fg=GOLD if active else MUTED)
            if active:self.active.insert('end',*(nice(n) for n in active))
            else:self.active.insert('end','No active warnings' if receiving else 'Waiting for telemetry')
        history=tuple(c.history)[:40]
        if history!=self._history_snapshot:
            self._history_snapshot=history;self.history.delete(0,'end')
            if history:self.history.insert('end',*(f"{time.strftime('%H:%M:%S',time.localtime(t))}  {'ON' if a else 'OFF'}  {nice(n)}{' (sim)' if m=='Simulation' else ''}" for t,n,a,approx,m in history))


def run(startup_smoke=False,ready_path=None):
    root = tk.Tk()
    if not startup_smoke:
        splash=BootSplash(root);splash.stage('Loading telemetry and audio…',.35);root.update()
        c = Controller()
        splash.stage('Loading warning library…',.7);root.update()
        window=SentinelWindow(root, c)
        splash.finish()
        if ready_path is not None:
            pending=ready_path.with_name(ready_path.name+".tmp")
            with pending.open("x",encoding="utf-8") as ready:ready.write("SENTINEL_READY")
            pending.replace(ready_path)
        root.after(100,window.auto_connect_startup)
        root.mainloop()
        return 0

    # Exercise the same desktop startup, settings, descriptors, audio initialization,
    # UI construction and simulation as the normal launcher. Never connect to a game.
    errors = []
    root.report_callback_exception = lambda exc, value, tb: errors.append(value)
    c = None
    try:
        splash=BootSplash(root);splash.stage('Loading telemetry and audio…',.35);root.update()
        c = Controller()
        splash.stage('Loading warning library…',.7);root.update()
        window = SentinelWindow(root, c, enable_updates=False)
        splash.finish()
        root.update_idletasks()
        root.update()
        if 'OFFLINE' not in window.status.cget('text'):
            raise RuntimeError('Startup did not reach the offline dashboard')
        window.set_dashboard_layout('classic',persist=False)
        window.demo()
        deadline = time.monotonic() + 0.75
        while time.monotonic() < deadline:
            root.update()
            if errors:
                raise RuntimeError('Desktop callback failed') from errors[0]
            time.sleep(0.025)
        if c.last_frame is None or 'SIMULATION' not in window.status.cget('text'):
            raise RuntimeError('Startup smoke test did not receive simulated telemetry')
        if getattr(sys,'frozen',False):
            from .hologram import _holo_raster
            if _holo_raster is None:raise RuntimeError('Packaged native hologram renderer unavailable')
            if window.schematic.status!='ready' or window.schematic.photo is None:
                raise RuntimeError('Packaged F8C hologram failed to render')
            window.schematic.set_vehicle('RSI_Ursa_Rover','Ursa');root.update_idletasks()
            if window.schematic.status!='unavailable':raise RuntimeError('Missing vehicle hologram banner failed')
        # The experimental MFD must switch without resetting the running session.
        engine=c.engine;player=c.player
        window.set_dashboard_layout('cockpit',persist=False)
        display=window.cockpit.display
        frozen=getattr(sys,'frozen',False)
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            root.update()
            if errors:raise RuntimeError('Cockpit callback failed') from errors[0]
            if display.draw_count and display.data.hull==87 and (not frozen or display.holo.photo is not None):break
            time.sleep(.025)
        if display.data.mode!='SIMULATION' or display.data.hull!=87 or display.draw_count==0:
            raise RuntimeError('Cockpit telemetry failed to render')
        if getattr(sys,'frozen',False) and (display.holo.status!='ready' or display.holo.photo is None):
            raise RuntimeError('Cockpit hologram failed to render')
        if frozen:
            # The packaged renderer must advance heading while reusing the same
            # depth-tested projection, rather than rerasterizing on every turn.
            holo=display.holo;projection=holo.layer
            initial=holo.displayed[-2];deadline=time.monotonic()+2
            while time.monotonic()<deadline:
                root.update()
                if errors:raise RuntimeError('Cockpit motion callback failed') from errors[0]
                if holo.displayed is not None and holo.displayed[-2]!=initial:break
                time.sleep(.015)
            if projection is None or holo.layer is not projection or holo.displayed is None or holo.displayed[-2]==initial:
                raise RuntimeError('Cockpit cached heading animation failed')
        for page in MFD_PAGES:
            window.cockpit.select(page);root.update_idletasks();root.update()
            if errors or display.page!=page:raise RuntimeError('MFD page failed: '+page)
        window.set_dashboard_layout('classic',persist=False);root.update_idletasks();root.update()
        if errors or c.engine is not engine or c.player is not player or c.mode!='Simulation':
            raise RuntimeError('Dashboard layout switch interrupted simulation')
        window.show('Systems');root.update_idletasks();root.update()
        if window.systems_gauges['hull'].cget('text')!='87%' or not window.systems_weapons.get_children():
            raise RuntimeError('Simulated vehicle systems did not populate')
        window.show('Pre-flight');window.run_preflight()
        if window.preflight_values['engine_test'].cget('text')!='PASS (SIMULATED)':raise RuntimeError('Pre-flight self-test failed')
        window.show('Performance');root.update_idletasks();root.update()
        if not window.metric_values['ram'].cget('text'):raise RuntimeError('Performance page did not initialize')
        window.show('Intel');root.update_idletasks();root.update()
        if 'Destination:' not in window.intel_details.cget('text'):
            raise RuntimeError('Intel page failed to initialize')
        if c.network.enabled!=c.prefs['intel_lookup'] or c.network.share or c.network.token:
            raise RuntimeError('Risk lookup preference or reporting default not respected')
        if window.jump_button.cget('state')!='disabled' or window.jump_export.cget('state')!='disabled':
            raise RuntimeError('Jump diagnostics must be unavailable during simulation')
        window.show('SENTINEL ALERT');root.update_idletasks();root.update()
        if window.alert_list.size()!=len(ALERT_CATALOGUE) or not window.alert_status.cget('text'):
            raise RuntimeError('SENTINEL ALERT settings failed to initialize')
        if window.alert_preview_button.cget('state')!='disabled' or window.alert_sound_button.cget('state')!='disabled':
            raise RuntimeError('Alert previews must be disabled during simulation')
        if OVERLAY_AVAILABLE:
            from .overlay import native_smoke
            native_smoke()
            print('Native overlay painted; layered/topmost/no-activate flags, pointer transparency and hide verified.')
        window.show('Settings');root.update_idletasks();root.update()
        window.use_current_vehicle()
        if window.profile_model.get()!='anvl_lightning_f8c' or window.profile_role.get()!='Pilot':
            raise RuntimeError('Vehicle personalization context failed')
        editor=window.edit_overlay('alert');root.update_idletasks();root.update()
        editor.destroy()
        if errors:raise RuntimeError('Overlay layout editor callback failed') from errors[0]
        if window.tray.available:
            window.tray.start()
            deadline=time.monotonic()+8
            while not window.tray.ready and time.monotonic()<deadline:
                time.sleep(.025)
            if not window.tray.ready:raise RuntimeError('Packaged tray icon failed to initialize')
            window.poll_tray();root.update_idletasks()
            if root.state()!='withdrawn':raise RuntimeError('Tray did not hide the window')
            window.tray.post('restore');window.poll_tray();root.update_idletasks()
            if root.state()=='withdrawn':raise RuntimeError('Tray did not restore the window')
            window.tray.stop()
        window.show('Warning library')
        root.update_idletasks()
        root.update()
        if errors:
            raise RuntimeError('Warning library callback failed') from errors[0]
        if len(window.preview_buttons) < 20:
            raise RuntimeError('Warning library did not load')
        return 0
    finally:
        try:
            if c is not None:
                if "window" in locals():window.overlay.close();window.tray.stop()
                c.close()
        finally:
            root.destroy()
