"""Small first-run and relocation dialogs for packaged Windows installations."""
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path

from .installation import (PRODUCT, PORTABLE_MARKER, install_copy, install_lock, launch_app,
                           registered, destination_paths, required_space, available_space,
                           windows_paths)
from .version import VERSION

BG='#101216';FG='#eceff2';MUTED='#a3aab4';RED='#d95151'


def text(parent,value,size=10,color=MUTED,bold=False):
    return tk.Label(parent,text=value,fg=color,bg=BG,anchor='w',justify='left',
                    wraplength=560,font=('Segoe UI',size,'bold' if bold else 'normal'))


def action(parent,value,command,primary=False):
    return tk.Button(parent,text=value,command=command,bg=RED if primary else '#24282f',fg=FG,
                     activebackground='#bd4040' if primary else '#343a42',activeforeground=FG,
                     relief='flat',padx=18,pady=8,font=('Segoe UI',11,'bold' if primary else 'normal'))


def place(window,parent=None):
    window.update_idletasks()
    w=max(620,window.winfo_reqwidth()+8);h=max(window.winfo_reqheight()+16,280)
    x=(parent.winfo_rootx()+(parent.winfo_width()-w)//2 if parent else (window.winfo_screenwidth()-w)//2)
    y=(parent.winfo_rooty()+(parent.winfo_height()-h)//2 if parent else (window.winfo_screenheight()-h)//2)
    window.geometry(f'{w}x{h}+{max(0,x)}+{max(0,y)}')
    window.resizable(False,False)


def human_bytes(value):
    return f'{value/1024**3:.2f} GB' if value>=1024**3 else f'{value/1024**2:.0f} MB'


class LocationPicker:
    def __init__(self,parent,source,paths,move=False):
        self.parent,self.source,self.paths=parent,Path(source),paths
        self.required=required_space(source,move)
        self.default=windows_paths(default=True).root if move else paths.root
        self.var=tk.StringVar(value='' if move else str(self.default))
        text(parent,'Destination folder',11,FG,True).pack(fill='x',pady=(12,4))
        row=tk.Frame(parent,bg=BG);row.pack(fill='x')
        self.entry=tk.Entry(row,textvariable=self.var,bg='#24282f',fg=FG,insertbackground=FG,
                            relief='flat',font=('Segoe UI',10))
        self.entry.pack(side='left',fill='x',expand=True,ipady=8)
        self.browse_button=action(row,'Browse…',self.browse);self.browse_button.pack(side='left',padx=(8,0))
        self.default_button=action(row,'Default',lambda:self.var.set(str(self.default)));self.default_button.pack(side='left',padx=(8,0))
        self.info=text(parent,'',10);self.info.pack(fill='x',pady=(6,0))
        text(parent,'Choose a new, dedicated folder. Browse selects its parent folder.',9).pack(fill='x')
        self.var.trace_add('write',lambda *_:self.refresh())
        self.refresh()

    def browse(self):
        parent=Path(self.var.get()).parent if self.var.get() else self.source.parent
        choice=filedialog.askdirectory(parent=self.parent.winfo_toplevel(),initialdir=str(parent) if parent.is_dir() else None,
                                       title='Select the parent folder for REDLINE SENTINEL')
        if choice:self.var.set(str(Path(choice)/PRODUCT))

    def destination(self):
        dest=destination_paths(self.source,self.paths,self.var.get())
        free=available_space(dest.root)
        if free<self.required:raise OSError('Not enough free disk space.')
        return dest

    def refresh(self):
        try:
            dest=destination_paths(self.source,self.paths,self.var.get())
            free=available_space(dest.root)
            self.info.config(text=f'Required: {human_bytes(self.required)}   •   Available: {human_bytes(free)}',
                             fg=MUTED if free>=self.required else '#ff938e')
        except (OSError,ValueError) as exc:
            self.info.config(text=f'Required: {human_bytes(self.required)}   •   {exc}',fg=MUTED)

    def enable(self,enabled):
        for widget in (self.entry,self.browse_button,self.default_button):
            widget.config(state='normal' if enabled else 'disabled')


def make_body(root):
    root.configure(bg=BG);root.lift()
    tk.Frame(root,bg=RED,height=4).pack(fill='x')
    body=tk.Frame(root,bg=BG);body.pack(fill='both',expand=True,padx=24,pady=20)
    text(body,'REDLINE SENTINEL',12,RED,True).pack(fill='x')
    return body


def show_setup(source,paths,registration):
    root=tk.Tk();root.title('REDLINE SENTINEL Setup')
    body=make_body(root)
    existing=registered(paths,registration)
    text(body,'Open installed SENTINEL' if existing else 'Install SENTINEL',25,FG,True).pack(fill='x',pady=(5,8))
    text(body,'SENTINEL is already installed on this computer. Open it to receive updates.' if existing else
         'Install for your Windows account. Settings and recordings carry over, and you can uninstall from Windows Settings.').pack(fill='x')
    desktop=tk.BooleanVar(value=True)
    picker=None
    if existing:text(body,str(paths.root),10,FG).pack(fill='x',pady=(13,8))
    else:
        picker=LocationPicker(body,source,paths)
        ttk.Checkbutton(body,text='Create desktop shortcut',variable=desktop).pack(anchor='w',pady=8)
    text(body,'Version '+VERSION+'  |  Unsigned preview • No admin rights needed',9).pack(fill='x',pady=(8,0))
    status=text(body,'',10,FG);status.pack(fill='x',pady=(8,0))
    progress=ttk.Progressbar(body,mode='indeterminate')
    controls=tk.Frame(body,bg=BG);controls.pack(side='bottom',fill='x',pady=(10,0))
    result={'run':False,'busy':False}
    events=queue.Queue()
    def close():
        if not result['busy']:root.destroy()
    def portable():
        try:(source/PORTABLE_MARKER).write_text('portable\n',encoding='utf-8')
        except OSError:pass
        result['run']=True;root.destroy()
    def finished():
        try:out=events.get_nowait()
        except queue.Empty:root.after(60,finished);return
        progress.stop();progress.pack_forget();result['busy']=False
        if isinstance(out,Exception):
            status.config(text=str(out),fg='#ff938e');primary.config(state='normal');secondary.config(state='normal')
            picker.enable(True);place(root);return
        try:launch_app(out)
        except OSError:
            messagebox.showinfo('SENTINEL Setup','Installation is complete. Open REDLINE SENTINEL from the Start menu.',parent=root)
        root.destroy()
    def start():
        if existing:
            try:launch_app(paths.root);root.destroy()
            except OSError:status.config(text='Could not open installed SENTINEL.',fg='#ff938e')
            return
        try:dest=picker.destination()
        except (OSError,ValueError) as exc:
            messagebox.showwarning('SENTINEL Setup',str(exc),parent=root);return
        wanted=desktop.get();result['busy']=True
        primary.config(state='disabled');secondary.config(state='disabled');picker.enable(False)
        status.config(text='Installing files and Windows shortcuts…',fg=FG)
        progress.pack(fill='x',pady=(4,0));progress.start(12);place(root)
        def work():
            try:
                with install_lock(paths):root_path=install_copy(source,dest,registration.at(dest),wanted)
                events.put(root_path)
            except Exception as exc:events.put(exc)
        threading.Thread(target=work,daemon=True,name='sentinel-install').start()
        root.after(60,finished)
    primary=action(controls,'Open SENTINEL' if existing else 'Install',start,True);primary.pack(side='right')
    secondary=action(controls,'Continue portable',portable);secondary.pack(side='right',padx=8)
    root.protocol('WM_DELETE_WINDOW',close);place(root);root.mainloop()
    return result['run']


def choose_move(parent,paths):
    root=tk.Toplevel(parent);root.title('Move REDLINE SENTINEL');root.transient(parent)
    body=make_body(root)
    text(body,'Move installation',25,FG,True).pack(fill='x',pady=(5,8))
    text(body,'Current location: '+str(paths.root),10,FG).pack(fill='x')
    text(body,'SENTINEL will close, copy the installation and restart from the new folder. Settings, custom sounds, recordings and shortcuts move with it.').pack(fill='x',pady=(8,0))
    result=[]
    try:picker=LocationPicker(body,paths.root,paths,move=True)
    except Exception:root.destroy();raise
    controls=tk.Frame(body,bg=BG);controls.pack(fill='x',pady=(18,0))
    def confirm():
        try:dest=picker.destination()
        except (OSError,ValueError) as exc:
            messagebox.showwarning('Move SENTINEL',str(exc),parent=root);return
        result.append(dest.root);root.destroy()
    action(controls,'Move and restart',confirm,True).pack(side='right')
    action(controls,'Cancel',root.destroy).pack(side='right',padx=8)
    place(root,parent);root.grab_set();parent.wait_window(root)
    return result[0] if result else None
