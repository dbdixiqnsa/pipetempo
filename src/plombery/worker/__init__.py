"""Subprocess worker: runs ONE pipeline run in isolation so the parent can
hard-kill it. Reconstructs the composite pipeline from DB + disk, then runs
``executor.run()`` with a ``PipeSink`` whose JSON-lines output the parent
supervisor reads.

Protocol (one JSON object per line on stdout):
  {type: status, run_id, status}
  {type: task_result, run_id, task_id, duration, has_output, status}
  {type: log, run_id, line}      # line is a JSONL log record
  {type: done, run_id}
  {type: error, run_id, message, traceback}
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Optional, TextIO


def run_worker(
    *,
    pipeline_id: str,
    run_id: int,
    trigger_id: str,
    params: Optional[Any],
    data_path: str,
    database_url: str,
    reason: str = "api",
    scheduled_for: Optional[datetime] = None,
    apply_task_timing: bool = True,
    stream: Optional[TextIO] = None,
) -> int:
    """Run one pipeline in this process. Returns the process exit code.

    Sets DATA_PATH / DATABASE_URL in the environment BEFORE importing plombery
    so ``settings`` (a singleton built at import) resolves to the parent's
    shared DB + data directory."""
    os.environ["DATA_PATH"] = str(data_path)
    os.environ["DATABASE_URL"] = database_url

    # When running as a real subprocess (no explicit stream), the protocol goes
    # to the real fd 1; redirect Python-level stdout to devnull so stray
    # print() inside task code cannot corrupt the JSON-lines the parent parses.
    # When a stream is passed (unit tests), use it directly and leave the
    # process's stdout untouched.
    devnull = None
    if stream is None:
        proto_stream = sys.stdout
        devnull = open(os.devnull, "w")
        sys.stdout = devnull
    else:
        proto_stream = stream

    def emit(message: dict) -> None:
        if message.get("type") == "error":
            # Terminal records must fit the supervisor's bounded line reader.
            message["message"] = message["message"][:4096]
            if "traceback" in message:
                message["traceback"] = message["traceback"][-12288:]
        proto_stream.write(json.dumps(message) + "\n")
        proto_stream.flush()

    try:
        from plombery.upload_manager import rebuild_composite_pipeline
        from plombery.scheduling.timing import load_task_timings
        from plombery.orchestrator.executor import run, utcnow
        from plombery.orchestrator.sinks import PipeSink

        pipeline = rebuild_composite_pipeline(pipeline_id)
        if pipeline is None:
            emit(
                {
                    "type": "error",
                    "run_id": run_id,
                    "message": f"pipeline {pipeline_id!r} not found",
                }
            )
            return 1

        placeholder_run = SimpleNamespace(
            id=run_id,
            trigger_id=trigger_id,
            scheduled_for=scheduled_for,
            status="running",
            start_time=utcnow(),
            tasks_run=[],
            input_params=params,
            reason=reason,
        )
        timings = load_task_timings(pipeline) if apply_task_timing else {}
        sink = PipeSink(proto_stream)

        if pipeline.pipeline_type == "service":
            emit({"type": "status", "run_id": run_id, "status": "running"})
        asyncio.run(
            run(
                pipeline,
                trigger=None,
                params=params,
                pipeline_run=placeholder_run,
                task_timings=timings,
                sink=sink,
            )
        )
        emit({"type": "done", "run_id": run_id})
        return 0
    except BaseException as exc:  # noqa: BLE001 - report any failure to parent
        emit(
            {
                "type": "error",
                "run_id": run_id,
                "message": str(exc),
                "traceback": traceback.format_exc(),
            }
        )
        return 1
    finally:
        if devnull is not None:
            sys.stdout = proto_stream
            devnull.close()
