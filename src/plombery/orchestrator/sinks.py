"""Side-effect sinks for ``executor.run()``.

``run()`` used to be hard-wired to in-process side effects: write the
PipelineRun row, emit Socket.IO events, send notifications, stream logs via
the websocket handler. To run a pipeline in an isolated, killable subprocess
those side effects must instead flow over a pipe to the parent process.
``RunSink`` is the seam; ``InProcessSink`` keeps the legacy behaviour,
``PipeSink`` serialises everything as JSON-lines to a text stream.
"""
from __future__ import annotations

import json
from typing import Optional, TextIO

from plombery.pipeline.pipeline import Pipeline
from plombery.schemas import PipelineRunStatus, TaskRun


class RunSink:
    """Abstract side-effect sink used by ``executor.run()``.

    Attributes:
        log_stream: a text stream the per-run logger should also write each
            formatted log line to (JSON-lines), or ``None`` to use the legacy
            in-process websocket handler.
    """

    log_stream: Optional[TextIO] = None

    def on_status(self, pipeline: Pipeline, pipeline_run, status: PipelineRunStatus) -> None:
        raise NotImplementedError

    def on_task_result(self, pipeline: Pipeline, pipeline_run, task_run: TaskRun) -> None:
        """Called after a task's output is stored and the task_run appended."""
        raise NotImplementedError


class InProcessSink(RunSink):
    """Legacy in-process sink: DB rows + Socket.IO + notifications."""

    def on_status(self, pipeline, pipeline_run, status):
        # Local import avoids a circular import (executor imports sinks).
        from plombery.orchestrator.executor import _on_pipeline_status_changed

        _on_pipeline_status_changed(pipeline, pipeline_run, status)

    def on_task_result(self, pipeline, pipeline_run, task_run):
        # Storage + append already happened in run(); nothing extra in-process.
        pass


class PipeSink(RunSink):
    """Subprocess sink: serialise side effects as JSON-lines to ``stream``
    (the worker's protocol stream). Task outputs + the log FILE are still
    written to disk in the worker (shared filesystem); only status/task meta
    + each log line cross the pipe."""

    def __init__(self, stream: TextIO):
        self.stream = stream
        self.log_stream = stream

    def _write(self, message: dict) -> None:
        self.stream.write(json.dumps(message) + "\n")
        self.stream.flush()

    def on_status(self, pipeline, pipeline_run, status):
        self._write(
            {"type": "status", "run_id": pipeline_run.id, "status": status.value}
        )

    def on_task_result(self, pipeline, pipeline_run, task_run):
        self._write(
            {
                "type": "task_result",
                "run_id": pipeline_run.id,
                "task_id": task_run.task_id,
                "duration": task_run.duration,
                "has_output": task_run.has_output,
                "status": task_run.status.value if task_run.status else None,
            }
        )
