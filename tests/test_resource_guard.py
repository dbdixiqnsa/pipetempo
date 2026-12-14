import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
import psutil
from fastapi.testclient import TestClient

from plombery.api import app
from plombery.config import settings
from plombery.database.repository import create_pipeline_run
from plombery.database.schemas import PipelineRunCreate
from plombery.upload_manager import create_pipeline


def test_manual_start_above_previous_capacity(monkeypatch):
    from plombery.orchestrator import orchestrator

    pipe = create_pipeline(id="busy-script")
    with TestClient(app) as client:
        submit = Mock()
        monkeypatch.setattr(orchestrator.scheduler._lookup_executor("default"), "submit_job", submit)
        for _ in range(5):
            create_pipeline_run(PipelineRunCreate(
                pipeline_id=pipe.id, trigger_id="timer", start_time=datetime.now(timezone.utc),
                status="running",
            ))
        response = client.post(f"/api/pipelines/{pipe.id}/run", json={})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "pending"
        submit.assert_called_once()


def test_pressure_recovers_only_after_headroom_returns():
    from plombery.orchestrator.resources import Pressure

    pressure = Pressure()
    limits = settings.resource_limits
    pressure.update(cpu=90, memory=40, limits=limits, now=10)
    assert pressure.cpu_high and not pressure.memory_high
    pressure.update(cpu=82, memory=90, limits=limits, now=12)
    assert pressure.cpu_high and pressure.memory_high
    pressure.update(cpu=60, memory=60, limits=limits, now=13)
    assert pressure.cpu_high and pressure.memory_high
    pressure.update(cpu=60, memory=60, limits=limits, now=20)
    assert not pressure.cpu_high and not pressure.memory_high


def test_cgroup_quota_and_memory_are_measured_against_the_container(tmp_path, monkeypatch):
    from collections import namedtuple
    from plombery.orchestrator import resources

    sampler = resources.SystemSampler()
    sampler.groups = [tmp_path]
    (tmp_path / "cpu.max").write_text("50000 100000")
    (tmp_path / "cpu.stat").write_text("usage_usec 1000")
    (tmp_path / "memory.current").write_text("900")
    (tmp_path / "memory.max").write_text("1000")
    monkeypatch.setattr(resources.psutil, "virtual_memory", lambda: Mock(total=8000, available=7000))
    times = namedtuple("Times", ["user", "idle"])(10, 90)
    monkeypatch.setattr(resources.psutil, "cpu_times", lambda: times)
    monkeypatch.setattr(resources.time, "monotonic", lambda: 10)
    sampler.sample()
    (tmp_path / "cpu.stat").write_text("usage_usec 451000")
    monkeypatch.setattr(resources.time, "monotonic", lambda: 11)
    assert sampler.sample() == resources.Usage(90.0, 90.0, 1000)


def test_high_memory_and_cpu_allow_manual_start(monkeypatch):
    from plombery.orchestrator import orchestrator
    from plombery.orchestrator.resources import MIB, Usage, resource_guard

    monkeypatch.setattr(resource_guard.sampler, "sample", lambda: Usage(98, 97, 8192 * MIB))
    pipe = create_pipeline(id="pressure")
    with TestClient(app) as client:
        monkeypatch.setattr(orchestrator.scheduler._lookup_executor("default"), "submit_job", Mock())
        response = client.post(f"/api/pipelines/{pipe.id}/run", json={})
        assert response.status_code == 200, response.text
        resources = client.get("/api/resources").json()
        assert resources["cpu_high"] and resources["memory_high"]
        assert resources["accepting_runs"] and resources["max_concurrent_runs"] is None


@pytest.mark.asyncio
async def test_critical_host_pressure_keeps_workers_within_their_own_budgets(monkeypatch):
    from plombery.orchestrator.resources import MIB, ResourceGuard, Usage

    guard = ResourceGuard()
    monkeypatch.setattr(guard.sampler, "sample", lambda: Usage(10, 97, 8192 * MIB))
    for rid, rss in [(1, 80), (2, 160)]:
        proc = Mock(memory_budget=1024 * MIB)
        proc.poll.return_value = None
        worker = Mock(process=proc)
        worker.inspect.return_value = rss * MIB
        guard.workers[rid] = worker
    await guard.check_workers()
    await guard.check_workers()
    guard.workers[1].process.kill.assert_not_called()
    guard.workers[2].process.kill.assert_not_called()


@pytest.mark.skipif(sys.platform not in ("win32", "linux"), reason="native worker memory limits")
def test_kernel_rejects_a_reservation_above_the_worker_budget(tmp_path):
    # Reserve virtual space in a disposable process. No physical RAM stress test.
    code = """
import ctypes, mmap, os, psutil
from plombery.worker.limits import apply_worker_limits
current = psutil.Process().memory_info().vms
job = apply_worker_limits(current + 8 * 1024**2)
try:
    if os.name == "nt":
        # Memory mapped sections can be shared. A job limit accounts private
        # committed virtual memory. VirtualAlloc does not touch physical pages.
        allocate = ctypes.WinDLL("kernel32", use_last_error=True).VirtualAlloc
        allocate.restype = ctypes.c_void_p
        if not allocate(None, ctypes.c_size_t(32 * 1024**2), 0x3000, 4):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        reservation = mmap.mmap(-1, 32 * 1024**2)
except (MemoryError, OSError):
    print("limited", flush=True)
"""
    src = str(Path(__file__).resolve().parents[1] / "src")
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, env={**os.environ, "PYTHONPATH": src},
        capture_output=True, text=True, timeout=15,
    )
    assert "limited" in result.stdout, result.stderr


@pytest.mark.skipif(not hasattr(psutil.Process, "cpu_affinity"), reason="CPU affinity unavailable")
def test_busy_and_recovered_cpu_masks_on_a_real_idle_worker():
    from plombery.orchestrator.resources import TrackedWorker
    from plombery.orchestrator.service_process import WorkerProcess

    proc = WorkerProcess([sys.executable, "-c", "import time; time.sleep(8)"])
    try:
        worker = TrackedWorker(proc)
        original = worker.root.cpu_affinity()
        assert worker.inspect(True) > 0
        assert worker.root.cpu_affinity() == original[:max(1, (len(original) + 3) // 4)]
        worker.inspect(False)
        assert worker.root.cpu_affinity() == original
    finally:
        proc.kill()
        proc.wait(timeout=10)
