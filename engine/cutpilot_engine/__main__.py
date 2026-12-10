"""Start the engine. `python -m cutpilot_engine` runs a small supervisor that starts the server in a child process
and restarts it if it dies (a native crash in a GPU library, out of memory, ...). `--serve` runs the server itself."""
import subprocess
import sys
import time

from .config import HOST, LOG_DIR, PORT


def _log_file():
    return open(LOG_DIR / "engine.log", "a", encoding="utf-8", buffering=1)


def serve() -> None:
    import faulthandler

    import uvicorn
    # under pythonw (startup shortcut) there is no console: log to a file instead
    if sys.stdout is None or sys.stderr is None:
        f = _log_file()
        sys.stdout = sys.stdout or f
        sys.stderr = sys.stderr or f
    # a native crash (no Python traceback) still leaves a stack trace here
    faulthandler.enable(file=open(LOG_DIR / "engine-crash.log", "a", encoding="utf-8"), all_threads=True)
    uvicorn.run("cutpilot_engine.server:app", host=HOST, port=PORT, log_level="info")


def _port_busy() -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def supervise() -> None:
    if _port_busy():
        return  # an engine is already running
    log = _log_file()
    recent: list[float] = []
    while True:
        child = subprocess.Popen([sys.executable, "-m", "cutpilot_engine", "--serve"],
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        code = child.wait()
        if code == 0:
            return  # stopped on purpose
        now = time.time()
        recent = [t for t in recent if now - t < 60] + [now]
        log.write(f"\n=== {time.ctime()} engine exited with code {code}; restarting ({len(recent)} in the last minute)\n")
        if len(recent) > 5:
            log.write("Too many crashes in a minute: giving up. See engine-crash.log.\n")
            return
        time.sleep(1.5)


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    else:
        supervise()
