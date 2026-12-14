"""Host resource metrics and per-worker runtime budgets."""

import asyncio
import logging
import math
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

from plombery.config import settings

MIB = 1024 * 1024
SAMPLE_SECONDS = 1
RECOVERY_SECONDS = 5
logger = logging.getLogger(__name__)


def _pressure(value, threshold, active, low_since, now):
    if value >= threshold:
        return True, None
    if not active or value > threshold - 5:
        return active, None
    if low_since is None:
        low_since = now
    return now - low_since < RECOVERY_SECONDS, low_since


class Pressure:
    def __init__(self):
        self.cpu_high = self.memory_high = False
        self._cpu_low_since = self._memory_low_since = None

    def update(self, cpu, memory, limits, now):
        self.cpu_high, self._cpu_low_since = _pressure(
            cpu, limits.cpu_high_percent, self.cpu_high, self._cpu_low_since, now
        )
        self.memory_high, self._memory_low_since = _pressure(
            memory, limits.memory_high_percent, self.memory_high, self._memory_low_since, now
        )


def _cgroup_dirs():
    """Visible cgroup v2 ancestors, including Docker's private namespace root."""
    root = Path("/sys/fs/cgroup")
    if sys.platform != "linux" or not (root / "cgroup.controllers").exists():
        return ()
    group = root
    for line in Path("/proc/self/cgroup").read_text().splitlines():
        if line.startswith("0::"):
            candidate = (root / line[3:].lstrip("/")).resolve()
            if root in candidate.parents and candidate.is_dir():
                group = candidate
            break
    return (group, *(p for p in group.parents if p == root or root in p.parents))


def _read(path):
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""


@dataclass(frozen=True)
class Usage:
    cpu: float
    memory: float
    total_memory: int


class SystemSampler:
    def __init__(self):
        self.groups = _cgroup_dirs()
        self.previous = {}
        self.timestamp = None
        self.latest = None

    def sample(self):
        now = time.monotonic()
        if self.timestamp is not None and now - self.timestamp < SAMPLE_SECONDS:
            return self.latest

        vm = psutil.virtual_memory()
        total = vm.total
        memory = 100 * (1 - vm.available / vm.total)
        times = psutil.cpu_times()
        # Linux already includes guest times in user/nice.
        ticks = sum(times) - getattr(times, "guest", 0) - getattr(times, "guest_nice", 0)
        idle = times.idle + getattr(times, "iowait", 0)
        counters = {"host": (ticks - idle, ticks)}
        for group in self.groups:
            maximum = _read(group / "memory.max")
            current = _read(group / "memory.current")
            if maximum.isdecimal() and int(maximum) > 0 and current:
                total = min(total, int(maximum))
                stat = dict(line.split() for line in _read(group / "memory.stat").splitlines())
                working_set = max(0, int(current) - int(stat.get("inactive_file", 0)))
                memory = max(memory, 100 * working_set / int(maximum))
            quota = _read(group / "cpu.max").split()
            if quota and quota[0] != "max":
                stat = dict(line.split() for line in _read(group / "cpu.stat").splitlines())
                if "usage_usec" in stat:
                    capacity = int(quota[0]) / int(quota[1])
                    counters[(group, capacity)] = (int(stat["usage_usec"]), now * capacity * 1e6)

        cpu = 0.0
        for key, (used, capacity) in counters.items():
            if key in self.previous:
                old_used, old_capacity = self.previous[key]
                if capacity > old_capacity:
                    cpu = max(cpu, 100 * (used - old_used) / (capacity - old_capacity))
        self.previous = counters
        self.timestamp = now
        self.latest = Usage(min(cpu, 100), memory, total)
        return self.latest


def _set_affinity(process, cpus):
    # Linux affinity is per thread. Existing BLAS pools must be adjusted too.
    if sys.platform == "linux":
        for thread in process.threads():
            try:
                if os.sched_getaffinity(thread.id) != set(cpus):
                    os.sched_setaffinity(thread.id, cpus)
            except ProcessLookupError:
                continue
    elif hasattr(process, "cpu_affinity") and process.cpu_affinity() != cpus:
        process.cpu_affinity(cpus)


class TrackedWorker:
    def __init__(self, process):
        self.process = process
        self.root = psutil.Process(process.pid)
        self.cpus = self.root.cpu_affinity() if hasattr(self.root, "cpu_affinity") else []
        self.restricted = False
        self.affinity_warning = False

    def inspect(self, high_cpu):
        if self.process.poll() is not None or not self.root.is_running():
            return 0
        memory = 0
        cpus = self.cpus[:max(1, math.ceil(len(self.cpus) / 4))] if high_cpu else self.cpus
        for proc in [self.root, *self.root.children(recursive=True)]:
            try:
                memory += proc.memory_info().rss
                if cpus and (high_cpu or self.restricted):
                    try:
                        _set_affinity(proc, cpus)
                    except (OSError, psutil.AccessDenied) as exc:
                        if not self.affinity_warning:
                            logger.warning("无法调整工作进程 %s 的 CPU 范围：%s", proc.pid, exc)
                            self.affinity_warning = True
            except psutil.NoSuchProcess:
                continue
        self.restricted = high_cpu
        return memory


class ResourceGuard:
    def __init__(self):
        self.sampler = SystemSampler()
        self.pressure = Pressure()
        self.workers = {}
        self.monitor = None
        self.keep_sampling = False

    def sample(self):
        usage = self.sampler.sample()
        self.pressure.update(usage.cpu, usage.memory, settings.resource_limits, time.monotonic())
        return usage

    def memory_budget(self):
        return settings.resource_limits.max_run_memory_mb * MIB

    def track(self, run_id, process):
        self.workers[run_id] = TrackedWorker(process)
        self._ensure_monitor()

    def _ensure_monitor(self):
        if self.monitor is None:
            self.monitor = asyncio.create_task(self._monitor())

    def start(self):
        self.keep_sampling = True
        self._ensure_monitor()

    async def close(self):
        self.keep_sampling = False
        if self.monitor is not None:
            self.monitor.cancel()
            await asyncio.gather(self.monitor, return_exceptions=True)
            self.monitor = None

    def untrack(self, run_id):
        self.workers.pop(run_id, None)
        if not self.workers and not self.keep_sampling and self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None

    async def _monitor(self):
        while True:
            try:
                await self.check_workers()
            except Exception:
                logger.exception("资源采样失败，将在下个采样周期重试")
            await asyncio.sleep(SAMPLE_SECONDS)

    async def check_workers(self):
        self.sample()
        for rid, worker in list(self.workers.items()):
            proc = worker.process
            if proc.poll() is not None:
                continue
            try:
                rss = await asyncio.to_thread(worker.inspect, self.pressure.cpu_high)
            except psutil.NoSuchProcess:
                continue
            except (OSError, psutil.AccessDenied) as exc:
                await self._terminate(rid, proc, f"无法监控工作进程资源：{exc}")
                continue
            if self.workers.get(rid) is not worker or proc.poll() is not None:
                continue
            if rss > proc.memory_budget:
                await self._terminate(rid, proc, f"进程树占用 {rss // MIB} MiB，超过上限 {proc.memory_budget // MIB} MiB")

    async def _terminate(self, run_id, process, reason):
        worker = self.workers.get(run_id)
        if worker is None or worker.process is not process or process.poll() is not None:
            return
        process.resource_failure = f"资源保护：{reason}"
        logger.warning("运行 #%s %s", run_id, process.resource_failure)
        try:
            await asyncio.to_thread(process.kill)
        except Exception:
            logger.exception("终止运行 #%s 失败", run_id)


resource_guard = ResourceGuard()
