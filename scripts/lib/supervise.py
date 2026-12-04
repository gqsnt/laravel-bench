"""Reap detached server workers even when the container init does not reap."""

import ctypes
import os
import signal
import sys
from pathlib import Path


def main():
    pid_file, command = sys.argv[1:]
    libc = ctypes.CDLL(None, use_errno=True)
    # Linux PR_SET_CHILD_SUBREAPER. Orphaned grandchildren are adopted here.
    if libc.prctl(36, 1, 0, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))

    child = os.fork()
    if child == 0:
        os.execv(command, [command])

    def forward(signum, _):
        try:
            os.kill(child, signum)
        except ProcessLookupError:
            pass

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, forward)

    Path(pid_file).write_text(f"{child}\n")
    status = 0
    while True:
        try:
            pid, child_status = os.waitpid(-1, 0)
        except ChildProcessError:
            break
        if pid == child:
            status = os.waitstatus_to_exitcode(child_status)
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    raise SystemExit(main())
