"""Frozen external updater and Windows uninstaller. Never terminates the running app."""
import argparse
from contextlib import nullcontext
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from betty.updater import APP, install_update, _check_install
from betty.installation import (windows_paths, WindowsRegistration, read_marker, registered, install_lock,
                               uninstall_copy, _same, launch_app, relocate_copy, rollback_relocation, finish_relocation)


def wait_for_exit(pid):
    if pid == 0: return  # used by the package smoke test, no running installation
    if os.name != 'nt': raise OSError('External updater is Windows-only.')
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]; k.OpenProcess.restype=wintypes.HANDLE
    k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]; k.WaitForSingleObject.restype=wintypes.DWORD
    k.CloseHandle.argtypes=[wintypes.HANDLE]; k.CloseHandle.restype=wintypes.BOOL
    handle=k.OpenProcess(0x00100000,False,pid)  # SYNCHRONIZE only, no process termination
    if not handle:
        if ctypes.get_last_error()==87: return
        raise OSError('Could not wait for SENTINEL to close.')
    try:
        if k.WaitForSingleObject(handle,60000)!=0:
            raise OSError('SENTINEL is still running; close it and retry.')
    finally:k.CloseHandle(handle)


def message(text,title,flags=0x40):
    return ctypes.windll.user32.MessageBoxW(None,text,title,flags)


def uninstall_start():
    paths=windows_paths();reg=WindowsRegistration(paths)
    if not _same(Path(sys.executable).parent,paths.root) or not registered(paths,reg):
        raise ValueError('This is not the registered SENTINEL uninstaller.')
    marker=read_marker(paths.root)
    if message('Remove the installed SENTINEL program?\n\nClose the app, including the tray icon, first. '
               'Your settings, recordings and saved telemetry passphrase will be retained. The original portable copy and prior rollback folders are not removed.',
               'Uninstall REDLINE SENTINEL',0x24)!=6:return 0
    # Run an independent copy outside the folder to be removed. The temp
    # directory is eligible for normal Windows temporary-file cleanup.
    job=Path(tempfile.mkdtemp(prefix='sentinel-uninstall-'))
    helper=job/'SentinelUninstaller.exe';shutil.copy2(sys.executable,helper)
    bootloader=0
    try:
        import psutil
        parent=psutil.Process(os.getppid())
        if _same(parent.exe(),sys.executable):bootloader=parent.pid
    except Exception:pass
    subprocess.Popen([str(helper),'--complete-uninstall',marker['id'],str(os.getpid()),str(bootloader)],
                     cwd=job,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'},close_fds=True)
    return 0


def uninstall_finish(ident,pid,parent_pid):
    wait_for_exit(pid);wait_for_exit(parent_pid)
    paths=windows_paths();reg=WindowsRegistration(paths)
    if _same(Path(sys.executable).parent,paths.root):raise ValueError('Uninstaller must run outside the installation.')
    with install_lock(paths):
        marker=read_marker(paths.root)
        if not marker or marker['id']!=ident or not registered(paths,reg):
            raise ValueError('The registered installation changed. Start uninstall again.')
        saved,leftover=uninstall_copy(paths,reg)
    msg=f'SENTINEL has been uninstalled. Your retained data is in:\n{saved}'
    if leftover:msg+=f'\n\nSome program files were locked and remain in:\n{leftover}'
    message(msg,'REDLINE SENTINEL Uninstall')
    return 0


def relocate_main(ident,destination,pid):
    wait_for_exit(pid)
    paths=windows_paths();reg=WindowsRegistration(paths)
    if _same(Path(sys.executable).parent,paths.root):raise ValueError('Relocator must run outside the installation.')
    with install_lock(paths):
        marker=read_marker(paths.root)
        if not marker or marker['id']!=ident or not registered(paths,reg):
            raise ValueError('The registered installation changed. Start the move again.')
        new,old=relocate_copy(paths,reg,destination)
    ready=Path(sys.executable).parent/('ready-'+uuid.uuid4().hex)
    try:
        proc=launch_app(new.root,('--relocation-ready',str(ready)))
    except OSError:
        with install_lock(paths):rollback_relocation(paths,reg,new,old)
        launch_app(paths.root)
        raise
    deadline=time.monotonic()+60
    while time.monotonic()<deadline and proc.poll() is None and not ready.is_file():
        time.sleep(.15)
    if ready.is_file() and ready.read_text(encoding='utf-8')=='SENTINEL_READY':
        ready.unlink(missing_ok=True)
        leftover=finish_relocation(old)
        if leftover:
            message(f'SENTINEL has moved to:\n{new.root}\n\nSome old files are locked and remain in:\n{leftover}','REDLINE SENTINEL')
        return 0
    if proc.poll() is not None:
        with install_lock(paths):rollback_relocation(paths,reg,new,old)
        launch_app(paths.root)
        raise OSError('The new dashboard did not start. The original installation was restored.')
    message(f'The installation was moved to:\n{new.root}\n\nStartup was not confirmed. Your old copy has been retained at:\n{old}','REDLINE SENTINEL',0x30)
    return 0


def managed_context(install):
    if os.name!='nt':return None,None
    paths=windows_paths()
    if not _same(install,paths.root):
        if read_marker(install):raise ValueError("This is an old installation copy. Open the registered SENTINEL instead.")
        return None,None
    reg=WindowsRegistration(paths)
    if not registered(paths,reg):raise ValueError('The installed app registration does not match.')
    return paths,reg


def update_main(argv):
    parser=argparse.ArgumentParser()
    parser.add_argument('install');parser.add_argument('archive');parser.add_argument('version');parser.add_argument('digest')
    parser.add_argument('pid',type=int);parser.add_argument('--no-restart',action='store_true');args=parser.parse_args(argv)
    install=Path(args.install).resolve()
    try:
        wait_for_exit(args.pid)
        paths,reg=managed_context(install)
        def lock():return install_lock(paths) if paths else nullcontext()
        def rollback(backup):
            failed=install.with_name(install.name+'.failed-update-'+uuid.uuid4().hex[:8])
            install.rename(failed)
            backup.rename(install)
            if reg:reg.refresh(read_marker(install),_check_install(install))
        with lock():
            backup=install_update(install,args.archive,args.version,args.digest)
            if reg:
                try:reg.refresh(read_marker(install),args.version)
                except Exception:
                    rollback(backup);raise
        if not args.no_restart:
            try:launch_app(install)
            except OSError:
                with lock():rollback(backup)
                raise
        try:Path(args.archive).unlink(missing_ok=True)
        except OSError:pass
        return 0
    except Exception as exc:
        if args.no_restart:print('Update failed:',type(exc).__name__,str(exc),file=sys.stderr)
        elif os.name=='nt':message('The update could not be completed. Your previous installation or backup has been retained. Close other SENTINEL instances and retry.','REDLINE SENTINEL Updater',0x10)
        return 1


def main():
    argv=sys.argv[1:]
    if argv and argv[0]=='--relocate':
        try:
            if os.name!='nt' or not getattr(sys,'frozen',False) or len(argv)!=4:raise ValueError('Invalid relocation request.')
            return relocate_main(argv[1],argv[2],int(argv[3]))
        except Exception as exc:
            if os.name=='nt':message('SENTINEL could not complete the move. Your installation or recovery copy has been retained.\n\n'+str(exc),'REDLINE SENTINEL Move',0x10)
            return 1
    if argv and argv[0] in ('--uninstall','--complete-uninstall'):
        try:
            if os.name!='nt' or not getattr(sys,'frozen',False):raise ValueError('The Windows packaged uninstaller is required.')
            if argv==['--uninstall']:return uninstall_start()
            if len(argv)==4 and argv[0]=='--complete-uninstall':
                return uninstall_finish(argv[1],int(argv[2]),int(argv[3]))
            raise ValueError('Invalid uninstall request.')
        except Exception as exc:
            if os.name=='nt':message('SENTINEL could not be uninstalled. Close the app and retry.\n\n'+str(exc),'REDLINE SENTINEL Uninstall',0x10)
            return 1
    return update_main(argv)


if __name__=='__main__':sys.exit(main())
