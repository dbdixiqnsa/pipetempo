from fastapi import APIRouter

from plombery.database.repository import count_active_runs
from plombery.orchestrator.resources import MIB, resource_guard

router = APIRouter(tags=["Resources"])


@router.get("/resources")
async def get_resources():
    usage = resource_guard.sample()
    active = count_active_runs()
    pressure = resource_guard.pressure
    return {
        "cpu_percent": round(usage.cpu, 1),
        "memory_percent": round(usage.memory, 1),
        "active_runs": active,
        "queued_runs": 0,
        "max_concurrent_runs": None,
        "run_memory_limit_mb": resource_guard.memory_budget() // MIB,
        "cpu_high": pressure.cpu_high,
        "memory_high": pressure.memory_high,
        "accepting_runs": True,
    }
