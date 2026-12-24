import os
import sys
from pathlib import Path


def main():
    args = sys.argv[1:]
    if args and args[0] == '--installation-smoke-test':
        if len(args)!=2:raise ValueError('Installation smoke test requires an output marker path')
        from betty.installation import smoke_test
        smoke_test(Path(sys.executable).parent,Path(args[1]))
        return 0
    from betty.__main__ import setup_logging
    from betty.ui import run
    if args and args[0] == '--startup-smoke-test':
        if len(args) != 2:
            raise ValueError('Startup smoke test requires an output marker path')
        setup_logging()
        marker = Path(args[1])
        result = run(startup_smoke=True)
        if result == 0:
            marker.write_text('SENTINEL_STARTUP_OK\n', encoding='utf-8')
        return result

    # Source runs stay in their working tree. Frozen Windows packages offer
    # installation on first launch, before creating application state.
    if os.name=='nt' and getattr(sys,'frozen',False):
        from betty.installation import first_run, installed_launch_lock, windows_paths, _same
        source=Path(sys.executable).parent
        try:
            if '--portable' not in args or _same(source,windows_paths().root):
                if not first_run(source,force='--install' in args):return 0
            with installed_launch_lock(source):
                setup_logging()
                ready=None
                if args and args[0]=='--relocation-ready':
                    if len(args)!=2:raise ValueError('Invalid relocation startup request.')
                    ready=Path(args[1])
                return run(ready_path=ready)
        except (OSError,ValueError) as exc:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(exc),'REDLINE SENTINEL',0x10)
            return 1
    setup_logging()
    return run()


if __name__ == '__main__':
    sys.exit(main())
