"""Own a pipeline worker and the processes it launches."""

import asyncio
import os
import signal
import subprocess
import threading
import time
from pathlib import Path


def _kill_tree(pid: int) -> None:
    if os.name == "nt":
        taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
        subprocess.run(
            [str(taskkill), "/PID", str(pid), "/T", "/F"],
            check=True, timeout=10, capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        os.killpg(pid, signal.SIGKILL)


class WorkerProcess(subprocess.Popen):
    def __init__(self, *args, **kwargs):
        self.finished = asyncio.Event()
        self.memory_budget = kwargs.pop("memory_budget", None)
        self.resource_failure = None
        super().__init__(
            *args, **kwargs, stdin=subprocess.DEVNULL, start_new_session=os.name != "nt"
        )

    def kill(self):
        if self.poll() is None:
            try:
                _kill_tree(self.pid)
            except (ProcessLookupError, subprocess.CalledProcessError):
                if self.poll() is None:
                    raise


def watch_supervisor(parent_pid: int):
    """Stop the service tree if the owning API process exits unexpectedly."""
    def on_exit():
        if os.name == "nt":
            import _winapi

            try:
                handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, parent_pid)
            except ProcessLookupError:
                pass
            except OSError as exc:
                if exc.winerror != 87:  # parent exited before OpenProcess
                    raise
            else:
                try:
                    _winapi.WaitForSingleObject(handle, _winapi.INFINITE)
                finally:
                    _winapi.CloseHandle(handle)
        else:
            while os.getppid() == parent_pid:
                time.sleep(0.5)
        try:
            _kill_tree(os.getpid())
        finally:
            os._exit(1)

    threading.Thread(target=on_exit, daemon=True).start()
