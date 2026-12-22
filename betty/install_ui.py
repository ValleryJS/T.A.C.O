"""A small first-run setup window, shown only for extracted Windows packages."""
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from .installation import PRODUCT, PORTABLE_MARKER, install_copy, install_lock, launch_app, registered
from .version import VERSION


def show_setup(source,paths,registration):
    root=tk.Tk();root.title('REDLINE SENTINEL Setup');root.resizable(False,False)
    root.configure(bg='#101216')
    w,h=560,410
    root.geometry(f'{w}x{h}+{max(0,(root.winfo_screenwidth()-w)//2)}+{max(0,(root.winfo_screenheight()-h)//2)}')
    root.lift()
    bg='#101216';fg='#eceff2';muted='#a3aab4'
    tk.Frame(root,bg='#d95151',height=4).pack(fill='x')
    body=tk.Frame(root,bg=bg);body.pack(fill='both',expand=True,padx=24,pady=20)
    def label(text,size=10,color=muted,bold=False):
        return tk.Label(body,text=text,fg=color,bg=bg,anchor='w',justify='left',
                        wraplength=505,font=('Segoe UI',size,'bold' if bold else 'normal'))
    label('REDLINE SENTINEL',12,'#d95151',True).pack(fill='x')
    existing=registered(paths,registration)
    label('Open installed SENTINEL' if existing else 'Install SENTINEL',25,fg,True).pack(fill='x',pady=(5,8))
    label('SENTINEL is already installed on this computer. Open it to receive updates.' if existing else
          'Install for your Windows account. Your current settings and recordings carry over, and you can uninstall from Windows Settings.').pack(fill='x')
    label(str(paths.root),10,fg).pack(fill='x',pady=(13,8))
    desktop=tk.BooleanVar(value=True)
    if not existing:
        ttk.Checkbutton(body,text='Create desktop shortcut',variable=desktop).pack(anchor='w',pady=4)
    label('Version '+VERSION+'  |  Unsigned preview • No admin rights needed',9).pack(fill='x',pady=(8,0))
    status=label('',10,fg);status.pack(fill='x',pady=(8,0))
    progress=ttk.Progressbar(body,mode='indeterminate');progress.pack(fill='x',pady=(4,0));progress.pack_forget()
    controls=tk.Frame(body,bg=bg);controls.pack(side='bottom',fill='x',pady=(10,0))
    result={'run':False,'busy':False}
    events=queue.Queue()
    def close():
        if not result['busy']:root.destroy()
    def portable():
        # Explicit choice; a later --install or Updates button can reopen setup.
        try:(source/PORTABLE_MARKER).write_text('portable\n',encoding='utf-8')
        except OSError:pass
        result['run']=True;root.destroy()
    def finished():
        try:out=events.get_nowait()
        except queue.Empty:root.after(60,finished);return
        progress.stop();progress.pack_forget();result['busy']=False
        if out is not None:
            status.config(text=str(out),fg='#ff938e');primary.config(state='normal');secondary.config(state='normal');return
        try:launch_app(paths.root)
        except OSError:
            messagebox.showinfo('SENTINEL Setup','Installation is complete. Open REDLINE SENTINEL from the Start menu.',parent=root)
        root.destroy()
    def start():
        if existing:
            try:launch_app(paths.root);root.destroy()
            except OSError:status.config(text='Could not open installed SENTINEL.',fg='#ff938e')
            return
        wanted=desktop.get();result['busy']=True
        primary.config(state='disabled');secondary.config(state='disabled')
        status.config(text='Installing files and Windows shortcuts…',fg=fg)
        progress.pack(fill='x',pady=(4,0));progress.start(12)
        def work():
            try:
                with install_lock(paths):install_copy(source,paths,registration,wanted)
                events.put(None)
            except Exception as exc:events.put(exc)
        threading.Thread(target=work,daemon=True,name='sentinel-install').start()
        root.after(60,finished)
    primary=tk.Button(controls,text='Open SENTINEL' if existing else 'Install',command=start,bg='#d95151',fg='white',
                      activebackground='#bd4040',activeforeground='white',relief='flat',padx=24,pady=9,font=('Segoe UI',11,'bold'))
    primary.pack(side='right')
    secondary=tk.Button(controls,text='Continue portable',command=portable,bg='#24282f',fg=fg,
                         relief='flat',padx=15,pady=9,font=('Segoe UI',10))
    secondary.pack(side='right',padx=8)
    root.protocol('WM_DELETE_WINDOW',close);root.mainloop()
    return result['run']
