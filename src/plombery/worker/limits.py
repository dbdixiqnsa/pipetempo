"""Install OS limits inside the worker before importing any uploaded stage."""

import os
import sys
from pathlib import Path

import psutil


def apply_worker_limits(memory_bytes):
    process = psutil.Process()
    if os.name == "nt":
        import win32api
        import win32job

        job = win32job.CreateJobObject(None, "")
        kind = win32job.JobObjectExtendedLimitInformation
        info = win32job.QueryInformationJobObject(job, kind)
        info["BasicLimitInformation"]["LimitFlags"] |= (
            win32job.JOB_OBJECT_LIMIT_JOB_MEMORY | win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        info["JobMemoryLimit"] = memory_bytes
        win32job.SetInformationJobObject(job, kind, info)
        win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
        process.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        return job  # The worker owns this handle for its entire lifetime.

    if sys.platform == "linux":
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        cap = min(v for v in (soft, hard, memory_bytes) if v != resource.RLIM_INFINITY)
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        # Prefer reclaiming a worker over the scheduler during a kernel OOM.
        # Some orchestrators mount procfs read-only; RLIMIT_AS still applies.
        score = Path("/proc/self/oom_score_adj")
        try:
            if int(score.read_text()) < 500:
                score.write_text("500")
        except OSError:
            pass
    process.nice(max(process.nice(), 5))
