import sys

from . import fetch

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "fetch":
    fetch.run(sys.argv[2:])
else:
    from . import build, gates  # noqa: F401

    {"build": build.main, "gates": gates.main}.get(cmd, lambda *a: print(__doc__))(*sys.argv[2:])
