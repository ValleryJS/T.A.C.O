"""Build an unsigned Windows portable preview from this source tree."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parent
VERSION=sys.argv[1] if len(sys.argv)>1 else '0.1.2-alpha'


def main():
    if sys.platform!='win32': raise SystemExit('Build on Windows: PyInstaller does not cross-compile.')
    subprocess.check_call([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--windowed','--name','REDLINE SENTINEL','--exclude-module','grpc_tools','--hidden-import','logging.handlers','--distpath',str(ROOT/'dist'),'--workpath',str(ROOT/'build'),'--specpath',str(ROOT/'build'),str(ROOT/'launcher.pyw')],cwd=ROOT)
    app=ROOT/'dist'/'REDLINE SENTINEL'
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
    except Exception:
        out.unlink(missing_ok=True)
        raise
    print('Packaged executable startup and simulation smoke test passed.')
    print(out)

if __name__=='__main__':main()
