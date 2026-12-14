import io
import json
import logging

from plombery.logger import _PipeLogHandler
from plombery.logger.formatter import JsonFormatter
from plombery.orchestrator.sinks import PipeSink
from plombery.schemas import PipelineRunStatus


def test_pipe_sink_emits_status_and_task_result_as_jsonl():
    stream = io.StringIO()
    sink = PipeSink(stream)

    class _Run:
        id = 42

    class _TaskRun:
        task_id = "t1"
        duration = 12.5
        has_output = True
        status = None

    sink.on_status(None, _Run(), PipelineRunStatus.COMPLETED)
    sink.on_task_result(None, _Run(), _TaskRun())

    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert lines[0] == {
        "type": "status",
        "run_id": 42,
        "status": "completed",
    }
    assert lines[1]["type"] == "task_result"
    assert lines[1]["task_id"] == "t1"
    assert lines[1]["has_output"] is True


def test_pipe_log_handler_emits_jsonl_line():
    stream = io.StringIO()
    formatter = JsonFormatter(pipeline="p", task="t1")

    h = _PipeLogHandler(stream, run_id=7, formatter=formatter)
    record = logging.LogRecord(
        name="x", level=logging.INFO, pathname="", lineno=0, msg="hello %s", args=("world",), exc_info=None
    )
    h.emit(record)

    msg = json.loads(stream.getvalue().strip())
    assert msg["type"] == "log"
    assert msg["run_id"] == 7
    parsed = json.loads(msg["line"])
    assert parsed["message"] == "hello world"
    assert parsed["pipeline"] == "p"
    assert parsed["task"] == "t1"
