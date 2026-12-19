import sys
from pathlib import Path

from betty.__main__ import setup_logging
from betty.ui import run


def main():
    setup_logging()
    args = sys.argv[1:]
    if args and args[0] == '--startup-smoke-test':
        if len(args) != 2:
            raise ValueError('Startup smoke test requires an output marker path')
        marker = Path(args[1])
        result = run(startup_smoke=True)
        if result == 0:
            marker.write_text('SENTINEL_STARTUP_OK\n', encoding='utf-8')
        return result
    return run()


if __name__ == '__main__':
    sys.exit(main())
