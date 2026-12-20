"""Build an unsigned Windows portable preview from this source tree."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
import hashlib
import json
from betty.version import VERSION

ROOT=Path(__file__).resolve().parent
if len(sys.argv)>1 and sys.argv[1]!=VERSION:
    raise SystemExit('Build version must match betty/version.py')


def main():
    if sys.platform!='win32': raise SystemExit('Build on Windows: PyInstaller does not cross-compile.')
    subprocess.check_call([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--name','REDLINE SENTINEL','--exclude-module','grpc_tools','--hidden-import','logging.handlers','--hidden-import','pystray._win32','--distpath',str(ROOT/'dist'),'--workpath',str(ROOT/'build'),'--specpath',str(ROOT/'build'),str(ROOT/'launcher.pyw')],cwd=ROOT)
    # Independent helper: the main executable and its DLLs can be replaced only after it exits.
    subprocess.check_call([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onefile','--windowed','--name','SentinelUpdater','--distpath',str(ROOT/'dist'),'--workpath',str(ROOT/'build'),'--specpath',str(ROOT/'build'),str(ROOT/'updater_launcher.py')],cwd=ROOT)
    app=ROOT/'dist'/'REDLINE SENTINEL'
    shutil.copy2(ROOT/'dist'/'SentinelUpdater.exe',app/'SentinelUpdater.exe')
    (app/'sentinel-version.txt').write_text(VERSION,encoding='utf-8')
    (app/'defaults').mkdir(exist_ok=True)
    for name in ('settings.toml','field_map.toml','ship_classes.toml','weapon_names.toml'):
        shutil.copy2(ROOT/name,app/'defaults'/name)
    for name in ('settings.toml','field_map.toml','ship_classes.toml','weapon_names.toml','README.md','LICENSE','CREDITS.md','PRIVACY.md'):
        shutil.copy2(ROOT/name,app/name)
    for name in ('sounds','schema','data','third_party'):
        shutil.copytree(ROOT/name,app/name,dirs_exist_ok=True)
    release=ROOT/'release';release.mkdir(exist_ok=True)
    out=release/f'REDLINE-SENTINEL-v{VERSION}-windows.zip'
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for p in app.rglob('*'):
            if p.is_file():z.write(p,Path('REDLINE SENTINEL')/p.relative_to(app))
    # Test the exact archive delivered to users, not only the Python source or
    # the PyInstaller build step. An exception dialog or hung executable fails CI.
    try:
        with tempfile.TemporaryDirectory(prefix='sentinel-release-smoke-') as tmp:
            unpacked = Path(tmp)
            with zipfile.ZipFile(out) as z:
                z.extractall(unpacked)
            smoke_app = unpacked / 'REDLINE SENTINEL'
            marker = unpacked / 'startup.ok'
            subprocess.run([str(smoke_app / 'REDLINE SENTINEL.exe'),
                            '--startup-smoke-test', str(marker)],
                           cwd=smoke_app, check=True, timeout=60)
            if not marker.is_file() or marker.read_text(encoding='utf-8').strip() != 'SENTINEL_STARTUP_OK':
                raise RuntimeError('Packaged executable did not complete startup smoke test')
            # Test the actual frozen updater with a sacrificial previous-version layout.
            # This archive's bytes are used as the new release; exercise the directory swap,
            # retained backup, UI settings preservation, and re-launch of the exact result.
            old_version='0.0.0-alpha'
            (smoke_app/'sentinel-version.txt').write_text(old_version,encoding='utf-8')
            (smoke_app/'ui_state.json').write_text(json.dumps({'master':42,'mutes':['pilot_online'],'volumes':{}}),encoding='utf-8')
            (smoke_app/'Recorder').mkdir(exist_ok=True)
            (smoke_app/'Recorder'/'retained.jsonl').write_text('test recording',encoding='utf-8')
            job=unpacked/'update-job';job.mkdir()
            helper=job/'SentinelUpdater.exe';shutil.copy2(smoke_app/'SentinelUpdater.exe',helper)
            archive=job/'update.zip';shutil.copy2(out,archive)
            digest=hashlib.sha256(archive.read_bytes()).hexdigest()
            # Run the old executable during the update to exercise the helper's parent-process wait.
            running_marker=unpacked/'running.ok'
            running=subprocess.Popen([str(smoke_app/'REDLINE SENTINEL.exe'),'--startup-smoke-test',str(running_marker)],cwd=smoke_app)
            try:
                subprocess.run([str(helper),str(smoke_app),str(archive),VERSION,digest,str(running.pid),'--no-restart'],cwd=job,check=True,timeout=120)
                if running.wait(timeout=60)!=0 or not running_marker.is_file():
                    raise RuntimeError('Previous executable did not close cleanly before update')
            finally:
                if running.poll() is None: running.terminate();running.wait(timeout=10)
            if (smoke_app/'sentinel-version.txt').read_text(encoding='utf-8')!=VERSION or json.loads((smoke_app/'ui_state.json').read_text(encoding='utf-8'))['master']!=42 or (smoke_app/'Recorder'/'retained.jsonl').read_text(encoding='utf-8')!='test recording':
                raise RuntimeError('Packaged updater failed to preserve user state')
            if not any((p/'sentinel-version.txt').read_text(encoding='utf-8')==old_version for p in unpacked.glob('REDLINE SENTINEL.backup-*')):
                raise RuntimeError('Packaged updater failed to retain a backup')
            marker.unlink()
            subprocess.run([str(smoke_app/'REDLINE SENTINEL.exe'),'--startup-smoke-test',str(marker)],cwd=smoke_app,check=True,timeout=60)
            if not marker.is_file() or marker.read_text(encoding='utf-8').strip()!='SENTINEL_STARTUP_OK':
                raise RuntimeError('Updated executable did not reach the dashboard')
    except Exception:
        out.unlink(missing_ok=True)
        raise
    print('Packaged executable startup, simulation and in-place updater smoke tests passed.')
    print(out)

if __name__=='__main__':main()
