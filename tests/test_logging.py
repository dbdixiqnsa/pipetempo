from asyncio import sleep
import json
import logging
import pytest
from fastapi.testclient import TestClient

from plombery import get_app
from plombery import _Plombery as Plombery
from plombery.database.repository import create_pipeline_run
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator import orchestrator
from plombery.orchestrator.data_storage import read_logs_file
from plombery.orchestrator.executor import run, utcnow
from plombery.orchestrator.sinks import InProcessSink
from plombery.schemas import PipelineRunStatus
from .pipeline_1 import pipeline1


def test_access_log_hides_only_successful_root_probes(caplog, monkeypatch):
    logger = logging.getLogger("uvicorn.access")
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    monkeypatch.setattr(logger, "propagate", False)
    requests = [
        ("HEAD", "/", 200),
        ("HEAD", "/", 503),
        ("GET", "/", 200),
        ("HEAD", "/api/resources", 200),
        ("HEAD", "/?check=1", 200),
    ]
    with TestClient(get_app()), caplog.at_level(logging.INFO, logger=logger.name):
        for method, target, status in requests:
            logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:12345", method, target, "1.1", status)
        logger.info("custom access message")

    messages = [r.getMessage() for r in caplog.records if r.name == logger.name]
    assert messages == [
        f'127.0.0.1:12345 - "{method} {target} HTTP/1.1" {status}'
        for method, target, status in requests[1:]
    ] + ["custom access message"]


def _clean_log_message(log):
    del log["timestamp"]
    return log


def get_parsed_logs(run_id: int):
    logs = read_logs_file(run_id)
    return [
        json.loads(log, object_hook=_clean_log_message) for log in logs.splitlines()
    ]


@pytest.mark.asyncio
async def test_pipeline_logs_are_correclty_captured(app: Plombery):
    app.start()
    orchestrator.register_pipeline(pipeline1)

    # Drive ``run()`` directly: execute_pipeline now supervises a subprocess
    # worker that can only resolve composite (DB) pipelines, which pipeline1 is
    # not. The log-format behaviour lives in run() (via the per-run logger), so
    # exercising it in-process is the faithful unit test.
    pipeline_run = create_pipeline_run(
        PipelineRunCreate(
            start_time=utcnow(),
            pipeline_id=pipeline1.id,
            trigger_id="_manual",
            status=PipelineRunStatus.RUNNING,
            input_params=None,
            reason="test",
        )
    )

    await run(pipeline1, pipeline_run=pipeline_run, sink=InProcessSink())

    logs = get_parsed_logs(pipeline_run.id)

    # Use the actual run id (the shared in-memory DB means it isn't always 1).
    rid = pipeline_run.id
    assert logs == [
        {
            "level": "INFO",
            "loggerName": f"plombery.{rid}",
            "message": f"正在执行流水线 `pipeline1` 运行 #{rid},由触发器 `_manual` 触发",
            "pipeline": "pipeline1",
            "task": None,
        },
        {
            "level": "INFO",
            "message": "正在执行任务 pipe_1_task_1",
            "loggerName": f"plombery.{rid}",
            "pipeline": "pipeline1",
            "task": "pipe_1_task_1",
        },
        {
            "level": "DEBUG",
            "message": "a debug log",
            "loggerName": f"plombery.{rid}-pipe_1_task_1",
            "pipeline": "pipeline1",
            "task": "pipe_1_task_1",
        },
        {
            "level": "INFO",
            "message": "an info log",
            "loggerName": f"plombery.{rid}-pipe_1_task_1",
            "pipeline": "pipeline1",
            "task": "pipe_1_task_1",
        },
        {
            "level": "WARNING",
            "message": "a warning log",
            "loggerName": f"plombery.{rid}-pipe_1_task_1",
            "pipeline": "pipeline1",
            "task": "pipe_1_task_1",
        },
        {
            "level": "ERROR",
            "message": "an error log",
            "loggerName": f"plombery.{rid}-pipe_1_task_1",
            "pipeline": "pipeline1",
            "task": "pipe_1_task_1",
        },
        {
            "level": "CRITICAL",
            "message": "a critical log",
            "loggerName": f"plombery.{rid}-pipe_1_task_1",
            "pipeline": "pipeline1",
            "task": "pipe_1_task_1",
        },
    ]
