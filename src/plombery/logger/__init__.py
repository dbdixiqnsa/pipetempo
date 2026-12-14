import json
import logging
from typing import Optional, TextIO

from plombery.logger.formatter import JsonFormatter
from plombery.logger.web_socket_handler import queue_handler
from plombery.orchestrator.data_storage import get_logs_filename
from plombery.pipeline.context import task_context, run_context, pipeline_context


class _PipeLogHandler(logging.Handler):
    """Write each record to ``stream`` as a ``{type: log, run_id, line}``
    JSON-lines message. ``line`` is the same JSONL the file handler writes,
    so the parent can relay it verbatim as ``logs.<run_id>`` (the frontend
    JSON.parse's it)."""

    def __init__(self, stream: TextIO, run_id: int, formatter: JsonFormatter):
        super().__init__()
        self._stream = stream
        self._run_id = run_id
        self.setFormatter(formatter)

    def close(self):
        # Deliberately a no-op: this handler does NOT own the stream (it's the
        # worker's stdout/pipe). Closing it here would break the parent<-worker
        # protocol mid-run. The default logging.Handler.close() is also a no-op,
        # but we state it explicitly because it is load-bearing for the subprocess.
        pass

    def emit(self, record):
        try:
            line = self.format(record)
            self._stream.write(
                json.dumps({"type": "log", "run_id": self._run_id, "line": line}) + "\n"
            )
            self._stream.flush()
        except Exception:  # noqa: BLE001 - logging must never crash the run
            pass


def get_logger(stream: Optional[TextIO] = None) -> logging.LoggerAdapter:
    """Get a logger for a task or pipeline. This function uses contexts
    so it must be called within a task function or within the internal
    functions that run a pipeline.

    Args:
        stream: optional text stream the logger should also write each
            formatted log line to (JSON-lines). Used by the subprocess
            ``PipeSink`` to relay logs to the parent process over a pipe.
            When ``None`` (in-process runs) the module-level websocket
            queue handler is used instead.

    Returns:
        Logger: a logger instance
    """

    pipeline = pipeline_context.get()
    task = task_context.get(None)
    pipeline_run = run_context.get()

    filename = get_logs_filename(pipeline_run.id)

    json_formatter = JsonFormatter(pipeline=pipeline.id, task=task.id if task else None)

    json_handler = logging.FileHandler(filename)
    json_handler.setFormatter(json_formatter)

    if stream is not None:
        stream_handler = _PipeLogHandler(stream, pipeline_run.id, json_formatter)
    else:
        # queue_handler is a process-wide singleton; each in-process run
        # overwrites its formatter. Assumes serialized in-process runs.
        stream_handler = queue_handler
        stream_handler.setFormatter(json_formatter)

    # Create a logger that's unique for each pipeline run
    # and not simply for each pipeline, otherwise successive
    # runs will always use the same log file because
    # `json_handler` wouldn't be added the logger, because,
    # in turn, `logger` is always the same instance.
    #
    # This fixes issue #131:
    #   https://github.com/lucafaggianelli/plombery/issues/131
    logger_name = f"plombery.{pipeline_run.id}"

    # On top of that, create 2 different loggers: 1 for pipelines and
    # 1 for tasks and be sure they're not in a parent-child
    # relationships otherwise it will generate double logs
    if task:
        logger_name += f"-{task.id}"

    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.DEBUG)

    # The `getLogger` returns a previously created logger
    # if any, so be sure not to re-add the same handlers again
    if not logger.handlers:
        logger.addHandler(json_handler)
        logger.addHandler(stream_handler)

    extra_log_info = {
        "pipeline": pipeline.id,
        "run_id": pipeline_run.id,
        "task": task.id if task else None,
    }

    return logging.LoggerAdapter(logger, extra_log_info)


def close_logger(logger: logging.LoggerAdapter):
    """
    Close all the resources and file descriptors opened by the logger.
    Solves issue 491: https://github.com/lucafaggianelli/plombery/issues/491

    Args:
        logger (logging.LoggerAdapter): logger obtained with get_logger
    """
    for handler in logger.logger.handlers:
        logger.logger.removeHandler(handler)
        handler.close()
