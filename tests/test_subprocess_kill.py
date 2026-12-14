import subprocess
import sys
import os
import socket
import time
from pathlib import Path

import pytest

from plombery.orchestrator import orchestrator


def test_service_process_tree_exits_when_supervisor_exits(tmp_path):
    # The temporary supervisor exits without calling the platform shutdown hook.
    listener = (
        "import socket, time; from pathlib import Path; s=socket.socket(); "
        "s.bind(('127.0.0.1',0)); s.listen(); "
        "Path('port').write_text(str(s.getsockname()[1])); time.sleep(30)"
    )
    worker = (
        "import sys, subprocess; "
        "from plombery.orchestrator.service_process import watch_supervisor; "
        "watch_supervisor(int(sys.argv[1])); "
        f"subprocess.run([sys.executable, '-c', {listener!r}])"
    )
    supervisor = (
        "import os, sys; from plombery.orchestrator.service_process import WorkerProcess; "
        f"worker=WorkerProcess([sys.executable, '-c', {worker!r}, str(os.getpid())]); "
        "sys.stdin.readline()"
    )
    src = str(Path(__file__).resolve().parents[1] / "src")
    with subprocess.Popen(
        [sys.executable, "-c", supervisor], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": src}, stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as owner:
        try:
            deadline = time.monotonic() + 15
            port_file = tmp_path / "port"
            while not port_file.exists() or not port_file.stat().st_size:
                assert time.monotonic() < deadline
                time.sleep(0.05)
            address = ("127.0.0.1", int(port_file.read_text()))
            with socket.create_connection(address, timeout=1):
                pass
        finally:
            owner.stdin.close()
            owner.wait(timeout=5)
    deadline = time.monotonic() + 5
    while True:
        try:
            with socket.socket() as replacement:
                replacement.bind(address)
                replacement.listen()
            return
        except OSError:
            assert time.monotonic() < deadline, "orphan service still owns the port"
            time.sleep(0.1)


def test_registry_register_unregister_and_request_stop():
    class _FakeProc:
        def __init__(self):
            self.killed = False
            self.returncode = None

        def kill(self):
            self.killed = True

    proc = _FakeProc()
    orchestrator.register_running_subprocess(5, proc)
    assert orchestrator.request_stop(5) is True
    assert proc.killed is True
    # request_stop removed it from the registry
    assert orchestrator.request_stop(5) is False


def test_cancelled_runs_flag():
    orchestrator.cancelled_runs.add(9)
    assert orchestrator.is_cancelled(9) is True
    orchestrator.cancelled_runs.discard(9)
    assert orchestrator.is_cancelled(9) is False


def test_request_stop_hard_kills_a_cpu_bound_subprocess():
    """The crux: a tight `while True` loop (no await, no syscall) must be
    killed promptly by proc.kill(). Proves SIGKILL/TerminateProcess reaches
    genuinely CPU-bound code. Uses subprocess.Popen (what the supervisor
    actually registers) so the test mirrors production."""
    proc = subprocess.Popen(
        [sys.executable, "-c", "while True: pass"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        orchestrator.register_running_subprocess(4242, proc)
        assert orchestrator.request_stop(4242) is True
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pytest.fail("subprocess was not killed within 5s")
        assert proc.returncode is not None  # terminated, not None
    finally:
        if proc.returncode is None:
            proc.kill()
            proc.wait()
