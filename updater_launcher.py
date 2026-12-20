"""Frozen external updater. Runs only after the parent process has exited."""
import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import uuid

from betty.updater import APP, install_update


def wait_for_exit(pid):
    if pid == 0: return  # used by the package smoke test, no running installation
    if os.name != 'nt': raise OSError('External updater is Windows-only.')
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]; k.OpenProcess.restype=wintypes.HANDLE
    k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]; k.WaitForSingleObject.restype=wintypes.DWORD
    k.CloseHandle.argtypes=[wintypes.HANDLE]; k.CloseHandle.restype=wintypes.BOOL
    handle=k.OpenProcess(0x00100000,False,pid)  # SYNCHRONIZE only, no process termination
    if not handle:
        if ctypes.get_last_error()==87: return  # parent already exited
        raise OSError('Could not wait for SENTINEL to close.')
    try:
        if k.WaitForSingleObject(handle,60000)!=0:
            raise OSError('SENTINEL is still running; close it and retry the update.')
    finally: k.CloseHandle(handle)


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('install'); parser.add_argument('archive'); parser.add_argument('version'); parser.add_argument('digest'); parser.add_argument('pid',type=int); parser.add_argument('--no-restart',action='store_true'); args=parser.parse_args()
    install=Path(args.install).resolve()
    try:
        wait_for_exit(args.pid)
        backup=install_update(install,args.archive,args.version,args.digest)
        if not args.no_restart:
            try:
                subprocess.Popen([str(install/APP)],cwd=install,env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'},close_fds=True)
            except OSError:
                failed=install.with_name(install.name+'.failed-update-'+uuid.uuid4().hex[:8])
                install.rename(failed); backup.rename(install)
                raise
        try: Path(args.archive).unlink(missing_ok=True)
        except OSError: pass  # the verified update already completed
        return 0
    except Exception as exc:
        # No credentials are passed to or read by the updater. Don't expose system details in its UI.
        if args.no_restart:
            print('Update failed:',type(exc).__name__,str(exc),file=sys.stderr)
        elif os.name=='nt':
            ctypes.windll.user32.MessageBoxW(None,'The update could not be completed. Your previous installation or backup has been retained. Close other SENTINEL instances and retry.','REDLINE SENTINEL Updater',0x10)
        return 1


if __name__=='__main__': sys.exit(main())
