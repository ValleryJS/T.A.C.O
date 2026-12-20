"""REDLINE SENTINEL desktop control surface. Original aviation-inspired interface."""
import os
import time
import math
import queue
import tempfile
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from . import config
from .controller import Controller
from .credentials import CredentialStore
from . import updater
from .version import VERSION

BG='#101216'; PANEL='#191c22'; PANEL2='#21252c'; TEXT='#eceff2'; MUTED='#a3aab4'; RED='#d95151'; GREEN='#67d6a5'; GOLD='#efb15c'; BORDER='#323741'
NICE={'missile':'Incoming missile warning','lock':'Radar lock (MISL)','chaff':'Chaff / flares','hit':'Under attack','weapon_inop':'Weapon INOP','systems':'Ship systems online / offline','pilot_online':'Pilot seat online • tone','bingo_fuel':'Bingo hydrogen fuel','bingo_quantum':'Bingo quantum fuel','hull_critical':'Hull critical • tone','shield_critical':'Shields critical • tone','oxygen_critical':'Oxygen critical • tone','health_critical':'Health critical • tone'}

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
    def __init__(self,root,controller,credential_store=None,enable_updates=True):
        self.root,self.c=root,controller
        self.credential_store=credential_store or CredentialStore()
        self.update_enabled=enable_updates and updater.can_update(config.APP_DIR)
        self.update_queue=queue.Queue(); self.available_update=None; self.update_busy=False; self.update_installing=False
        root.title('REDLINE SENTINEL');root.configure(bg=BG);root.geometry('1180x760');root.minsize(1000,660)
        style=ttk.Style(root);style.theme_use('clam')
        style.configure('TCheckbutton',background=PANEL,foreground=TEXT,font=('Segoe UI',10));style.map('TCheckbutton',background=[('active',PANEL2)],foreground=[('active',TEXT)])
        style.configure('TCombobox',fieldbackground=PANEL2,background=PANEL2,foreground=TEXT,selectbackground=PANEL2,selectforeground=TEXT,arrowcolor=TEXT)
        style.map('TCombobox',fieldbackground=[('readonly',PANEL2)],foreground=[('readonly',TEXT)],selectbackground=[('readonly',PANEL2)],selectforeground=[('readonly',TEXT)])
        style.configure('Vertical.TScrollbar',background=PANEL2,troughcolor=BG,bordercolor=BG,arrowcolor=MUTED)
        sidebar=tk.Frame(root,bg='#14171c',width=210);sidebar.pack(side='left',fill='y');sidebar.pack_propagate(False)
        brand=tk.Frame(sidebar,bg='#14171c');brand.pack(fill='x',padx=20,pady=(26,30))
        label(brand,'REDLINE',11,RED,'#14171c',True).pack(anchor='w');label(brand,'SENTINEL',22,TEXT,'#14171c',True).pack(anchor='w')
        self.nav={}
        for page in ('Dashboard','Warning library','Connection','Recordings','Updates','About'):
            b=button(sidebar,page,lambda p=page:self.show(p));b.configure(anchor='w',bg='#14171c');b.pack(fill='x',padx=13,pady=3);self.nav[page]=b
        label(sidebar,'LOCAL / READ ONLY',9,MUTED,'#14171c',True).pack(side='bottom',anchor='w',padx=20,pady=22)
        main=tk.Frame(root,bg=BG);main.pack(side='left',fill='both',expand=True)
        top=tk.Frame(main,bg=BG);top.pack(fill='x',padx=26,pady=(20,15))
        self.heading=label(top,'Dashboard',22,TEXT,BG,True);self.heading.pack(side='left')
        self.status=label(top,'●  OFFLINE',11,MUTED,BG,True);self.status.pack(side='right')
        self.content=tk.Frame(main,bg=BG);self.content.pack(fill='both',expand=True,padx=26,pady=(0,12))
        footer=tk.Frame(main,bg=BG);footer.pack(fill='x',padx=26,pady=(0,16))
        self.detail=label(footer,'Ready',10,MUTED,BG);self.detail.pack(side='left',fill='x',expand=True)
        self.stop_btn=button(footer,'Disconnect / stop',self.stop);self.stop_btn.pack(side='right')
        self.pages={};self.page='';self.widgets={};self.build_dashboard();self.build_library();self.build_connection();self.build_recordings();self.build_updates();self.build_about();self.show('Dashboard')
        root.protocol('WM_DELETE_WINDOW',self.close);self.refresh()
        if self.update_enabled: root.after(1000,self.check_updates)

    def page_frame(self,name):
        p=tk.Frame(self.content,bg=BG);self.pages[name]=p;return p

    def show(self,name):
        if self.page: self.pages[self.page].pack_forget()
        self.page=name;self.pages[name].pack(fill='both',expand=True);self.heading.config(text=name)
        for n,b in self.nav.items(): b.configure(bg='#302024' if n==name else '#14171c',fg=RED if n==name else TEXT)

    def build_dashboard(self):
        p=self.page_frame('Dashboard');top=card(p);top.pack(fill='x',pady=(0,12))
        self.ship=label(top,'No spacecraft connected',20,TEXT,PANEL,True);self.ship.pack(anchor='w',padx=18,pady=(16,2))
        self.context=label(top,'Connect to Star Citizen or run a simulated flight.',10,MUTED);self.context.pack(anchor='w',padx=18,pady=(0,2))
        self.misl_status=label(top,'MISL: no telemetry',10,MUTED);self.misl_status.pack(anchor='w',padx=18,pady=(0,12))
        actions=tk.Frame(top,bg=PANEL);actions.pack(fill='x',padx=18,pady=(0,16))
        button(actions,'Configure connection',lambda:self.show('Connection'),True).pack(side='left');button(actions,'Run simulation',self.demo).pack(side='left',padx=8)
        metrics=tk.Frame(p,bg=BG);metrics.pack(fill='x',pady=(0,12))
        for i,(name,caption) in enumerate([('speed','SPEED'),('radar_altitude','RADAR ALTITUDE'),('vertical_speed','VERTICAL SPEED'),('hydrogen_fuel','HYDROGEN'),('quantum_fuel','QUANTUM'),('shield_level','SHIELDS'),('hull_health','HULL'),('fps','TELEMETRY')]):
            col=i%4;row=i//4;metrics.columnconfigure(col,weight=1,uniform='metric')
            box=card(metrics);box.grid(row=row,column=col,sticky='nsew',padx=(0,8 if col<3 else 0),pady=(0,8));label(box,caption,9,MUTED).pack(anchor='w',padx=13,pady=(10,1));v=label(box,'—',19,TEXT,PANEL,True);v.pack(anchor='w',padx=13,pady=(0,10));self.widgets[name]=v
        lower=tk.Frame(p,bg=BG);lower.pack(fill='both',expand=True);lower.columnconfigure(0,weight=4);lower.columnconfigure(1,weight=5);lower.rowconfigure(0,weight=1)
        active=card(lower);active.grid(row=0,column=0,sticky='nsew',padx=(0,10));label(active,'ACTIVE WARNINGS',10,MUTED,PANEL,True).pack(anchor='w',padx=15,pady=12)
        self.active=tk.Listbox(active,bg=PANEL,fg=GOLD,highlightthickness=0,bd=0,selectbackground=PANEL2,font=('Segoe UI',11),height=6);self.active.pack(fill='both',expand=True,padx=13,pady=(0,9))
        hist=card(lower);hist.grid(row=0,column=1,sticky='nsew');label(hist,'SESSION EVENT LOG',10,MUTED,PANEL,True).pack(anchor='w',padx=15,pady=12)
        self.history=tk.Listbox(hist,bg=PANEL,fg=TEXT,highlightthickness=0,bd=0,selectbackground=PANEL2,font=('Segoe UI',10),height=6);self.history.pack(fill='both',expand=True,padx=13,pady=(0,9))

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
            label(r,'PREVIEW ONLY' if not cfg.get('enabled',True) else 'LOOP' if cfg.get('loop') else 'VOICE / TONE',9,MUTED).grid(row=0,column=1,padx=8)
            muted=tk.BooleanVar(value=n in self.c.player.mutes);ttk.Checkbutton(r,text='Mute',variable=muted,command=lambda n=n,v=muted:self.c.mute(n,v.get())).grid(row=0,column=2,padx=5)
            value=self.c.ui_state['volumes'].get(n,100);vlabel=label(r,f'{value}%',10,MUTED);vlabel.grid(row=0,column=4,padx=6)
            self.slider(r,value,lambda v,n=n,l=vlabel:(l.config(text=f'{round(float(v))}%'),self.c.volume(n,v))).grid(row=0,column=3,padx=5)
            b=button(r,'Preview',lambda n=n:self.preview(n));b.grid(row=0,column=5,padx=10,pady=5);self.preview_buttons.append(b)

    def build_connection(self):
        p=self.page_frame('Connection');form=card(p);form.pack(fill='x',pady=(0,12));label(form,'Game telemetry',17,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(18,8))
        self.profile=tk.StringVar(value='5.0');self.passphrase=tk.StringVar(value=self.credential_store.load());self.port=tk.StringVar(value='2942')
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

    def build_recordings(self):
        p=self.page_frame('Recordings');r=card(p);r.pack(fill='x');label(r,'Local diagnostic recording',17,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(16,5));txt=label(r,'Opt-in only. Records warning-relevant fields, not player handle, location, balance or contracts. Files remain on your PC. Review them before sharing.',11,MUTED);txt.configure(wraplength=720,justify='left');txt.pack(fill='x',padx=18,pady=(0,14));self.rec_status=label(r,'Not recording',11,GREEN);self.rec_status.pack(anchor='w',padx=18);a=tk.Frame(r,bg=PANEL);a.pack(fill='x',padx=18,pady=16);self.rec_btn=button(a,'Start recording',self.record,True);self.rec_btn.pack(side='left');button(a,'Open folder',self.open_folder).pack(side='left',padx=8)

    def build_updates(self):
        p=self.page_frame('Updates');r=card(p);r.pack(fill='x')
        label(r,'SENTINEL updates',17,TEXT,PANEL,True).pack(anchor='w',padx=18,pady=(18,4))
        label(r,f'Installed version  {VERSION}',11,MUTED).pack(anchor='w',padx=18,pady=(0,8))
        self.update_status=label(r,'Checking is available in the portable Windows build.' if not self.update_enabled else 'Ready to check the preview channel.',11,TEXT,PANEL)
        self.update_status.configure(wraplength=680,justify='left');self.update_status.pack(fill='x',padx=18,pady=10)
        self.update_progress=ttk.Progressbar(r,orient='horizontal',mode='determinate',maximum=100);self.update_progress.pack(fill='x',padx=18,pady=7)
        actions=tk.Frame(r,bg=PANEL);actions.pack(fill='x',padx=18,pady=(6,18))
        self.check_button=button(actions,'Check for updates',self.check_updates);self.check_button.pack(side='left')
        self.install_button=button(actions,'Download + install',self.install_new,True);self.install_button.pack(side='left',padx=10)
        self.install_button.configure(state='disabled'); self.check_button.configure(state='normal' if self.update_enabled else 'disabled')
        disclaimer=label(r,'Preview builds are unsigned. Downloads are checked against GitHub release SHA-256 metadata. Updates run only after you confirm, with the old installation retained as a backup.',10,MUTED)
        disclaimer.configure(wraplength=680,justify='left');disclaimer.pack(fill='x',padx=18,pady=(0,12))

    def check_updates(self):
        if not self.update_enabled or self.update_busy: return
        self.update_busy=True;self.check_button.configure(state='disabled');self.install_button.configure(state='disabled');self.update_status.config(text='Checking official GitHub preview releases…')
        def work():
            try: self.update_queue.put(('checked',updater.check_for_update()))
            except Exception: self.update_queue.put(('error','Could not check for updates. Check your internet connection and try again.'))
        threading.Thread(target=work,daemon=True,name='update-check').start()

    def install_new(self):
        if self.update_busy or not self.available_update or self.c.mode!='Offline': return
        update=self.available_update
        if not messagebox.askyesno('Install preview update',f'Download and install {update.version}? SENTINEL will close and restart. The unsigned preview is checked using GitHub SHA-256 metadata. Your settings and recordings are preserved and the previous installation is backed up.',parent=self.root): return
        self.update_busy=True;self.update_installing=True;self.check_button.configure(state='disabled');self.install_button.configure(state='disabled');self.update_progress['value']=0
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
        self.check_button.configure(state='normal' if self.update_enabled and not self.update_busy else 'disabled')
        self.install_button.configure(state='normal' if self.available_update and not self.update_busy and not self.update_installing and self.c.mode=='Offline' else 'disabled')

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
        if self.profile.get()=='5.0':
            try:
                if self.remember.get() and self.credential_store.available: self.credential_store.save(value)
                else: self.credential_store.forget();self.passphrase.set('')
            except (OSError,ValueError):
                messagebox.showwarning('Passphrase','Connection started, but Windows could not save the passphrase.',parent=self.root)
        self.render_rows();self.show('Dashboard')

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
        self.c.start_demo();self.render_rows();self.show('Dashboard')
    def stop(self): self.c.stop()
    def preview(self,n):
        try:
            if self.c.audio_error: raise ValueError(self.c.audio_error)
            self.c.preview(n)
        except ValueError as e: messagebox.showinfo('Preview',str(e),parent=self.root)
    def record(self):
        if self.c.recorder.active:self.c.recorder.stop()
        elif self.c.mode=='Offline':messagebox.showinfo('Recorder','Connect to a game or run a simulation first.',parent=self.root)
        else:self.c.recorder.start()
    def open_folder(self):
        path=self.c.recorder.folder;os.makedirs(path,exist_ok=True)
        if hasattr(os,'startfile'):os.startfile(path)
        else:messagebox.showinfo('Recorded files',path,parent=self.root)
    def close(self):self.c.close();self.root.destroy()

    def refresh(self):
        try:self.c.poll()
        except Exception as e: self.c.stop();self.detail.config(text='Session error: '+str(e)[:110]);self.root.after(500,self.refresh);return
        self.poll_updates()
        c=self.c;mode=c.mode;receiving=c.last_frame is not None;conn=c.conn
        state='SIMULATION' if mode=='Simulation' else ('LIVE' if receiving else ('STALE' if conn and conn.status=='CONNECTED' else conn.status if conn else 'OFFLINE'))
        self.status.config(text='●  '+state,fg=GOLD if mode=='Simulation' else GREEN if receiving else RED if state in ('AUTH REQUIRED','ERROR','INCOMPATIBLE') else MUTED)
        msg=c.audio_error or ('No recent telemetry frames; warnings paused.' if state=='STALE' else conn.detail if conn else 'Simulated test flight; not connected to Star Citizen' if mode=='Simulation' else 'Ready to connect')
        self.detail.config(text=msg);self.connection_msg.config(text=conn.detail if conn else 'Not connected to the game')
        self.ship.config(text=(c.state.get('ship_name') or c.state.get('ship_model') or 'On foot / no spacecraft') if receiving else 'No spacecraft connected')
        self.context.config(text=f"{c.version}  •  {c.state.get('crew_role') or c.state.get('locomotion') or 'No crew role'}  •  {c.state.get('master_mode') or 'Unknown mode'}" if receiving else 'Connect to Star Citizen or run a simulated flight.')
        misl=c.state.get('missile_light') if receiving else None
        states=c.settings['states']
        if states['missile_mode']=='combined': warning_mode='Combined warning'
        elif set(states['missile_lock'])=={'MINOR_ON','MAJOR_ON'} and set(states['missile_inbound'])=={'MINOR_FLASHING','MAJOR_FLASHING'}: warning_mode='Steady / flashing split'
        else: warning_mode='Custom MISL split'
        self.misl_status.config(text=f"MISL: {misl or 'NO DATA'}  •  {warning_mode}",fg=GOLD if misl in states['light_on'] else MUTED)
        for name,w in self.widgets.items():
            v=c.state.get(name) if receiving else None
            if name=='fps':v=(conn.fps() if conn else 20) if receiving else None
            if v is None or not isinstance(v,(int,float)):s='—'
            elif name in ('hydrogen_fuel','quantum_fuel','shield_level','hull_health'):s=f'{v*100:.0f}%'
            elif name=='radar_altitude':s=f'{v:,.0f} m'
            elif name=='fps':s=f'{v:.0f} Hz'
            else:s=f'{v:,.0f} m/s'
            w.config(text=s)
        active=c.engine.active_alerts() if receiving else [];self.active.delete(0,'end');self.active.configure(fg=GOLD if active else MUTED)
        if active:
            for n in active:self.active.insert('end',nice(n))
        else:self.active.insert('end','No active warnings' if receiving else 'Waiting for telemetry')
        self.history.delete(0,'end')
        for t,n,a,approx,m in list(c.history)[:40]:self.history.insert('end',f"{time.strftime('%H:%M:%S',time.localtime(t))}  {'ON' if a else 'OFF'}  {nice(n)}{' (sim)' if m=='Simulation' else ''}")
        for b in self.preview_buttons:b.config(state='normal' if mode=='Offline' else 'disabled')
        self.rec_btn.config(text='Stop recording' if c.recorder.active else 'Start recording');self.rec_status.config(text=f'Recording: {c.recorder.frames} frames' if c.recorder.active else f'Last recording: {c.recorder.frames} frames' if c.recorder.frames else 'Not recording')
        self.root.after(50,self.refresh)


def run(startup_smoke=False):
    root = tk.Tk()
    if not startup_smoke:
        splash=BootSplash(root);splash.stage('Loading telemetry and audio…',.35);root.update()
        c = Controller()
        splash.stage('Loading warning library…',.7);root.update()
        SentinelWindow(root, c)
        splash.finish()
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
        window.demo()
        deadline = time.monotonic() + 0.75
        while time.monotonic() < deadline:
            root.update()
            if errors:
                raise RuntimeError('Desktop callback failed') from errors[0]
            time.sleep(0.025)
        if c.last_frame is None or 'SIMULATION' not in window.status.cget('text'):
            raise RuntimeError('Startup smoke test did not receive simulated telemetry')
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
                c.close()
        finally:
            root.destroy()
