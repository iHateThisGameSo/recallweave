"""Run one reviewed briefing on a private pipe; stdout is the reply channel."""
import ctypes
import json
import os
import signal
import sys


def stop_group(*_):
    os.killpg(os.getpgrp(), signal.SIGKILL)


def main():
    # The desktop starts a fresh process group. Kill descendants on desktop exit.
    signal.signal(signal.SIGTERM, stop_group)
    parent = int(sys.argv[1])
    if os.getpgrp() != os.getpid():
        return 2
    if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
        return 2
    if os.getppid() != parent:
        return 2
    request = json.load(sys.stdin)
    try:
        if request.get("operation") == "chat":
            from .orchestrator import run
            def emit(event):
                print(json.dumps(event, ensure_ascii=False), flush=True)
            emit({"answer": run(request, emit)})
            return 0
        if request["mode"] == "Offline":
            from .isolation import offline_worker
            offline_worker()
        from .providers import run
        answer = run(request["mode"], request["route"], request["context"],
                     model=request.get("model", "Auto"), effort=request.get("effort", "Auto"))
        print(json.dumps({"answer": answer}, ensure_ascii=False))
    except Exception as error:
        # Provider implementations must only expose sanitized, user-facing errors.
        print(json.dumps({"error": str(error) if isinstance(error, ValueError)
                          else "Provider unavailable. Check the selected account and connection."}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
