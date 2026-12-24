"""py -3 -m webui              the simulated instrument (no hardware is touched)
py -3 -m webui --hardware   the real one"""

from __future__ import annotations

import argparse
import pathlib
import sys
import threading
import webbrowser


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="webui", description="The desktop NMR instrument in a web page, on this computer only.")
    ap.add_argument("--hardware", action="store_true", help="use the Analog Discovery 3 (default: a simulated one)")
    ap.add_argument("--port", type=int, default=8397)
    ap.add_argument("--data", type=pathlib.Path, help="where runs are saved (default: measurements/ui_runs)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the page")
    a = ap.parse_args(argv)
    try:
        from . import runs
        from .instrument import Instrument
        from .server import Server
        from .session import Session
    except ImportError as exc:
        print(f"{exc}. The page needs numpy and scipy: py -3 -m pip install numpy scipy matplotlib")
        return 1
    session = Session(Instrument(hardware=a.hardware), runs.Library(a.data) if a.data else runs.Library())
    try:
        server = Server(session, a.port)
    except OSError as exc:
        print(f"port {a.port} is taken ({exc}): is the page already open? Another port: --port {a.port + 1}")
        return 1
    print(f"{'REAL INSTRUMENT' if a.hardware else 'Simulated instrument'}: {server.url}   (Ctrl+C stops)", flush=True)
    if not a.no_browser:
        threading.Timer(0.5, webbrowser.open, (server.url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if session.instrument.busy:
            print("stopping the run and putting the instrument in its safe state ...", flush=True)
        ok = session.close()
        server.server_close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
