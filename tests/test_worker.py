import io
import json
import pytest

from plombery.upload_manager import create_pipeline, add_stage
from tests.upload_helpers import VALID_STAGE


@pytest.mark.parametrize(
    ("pipeline_type", "expected_statuses"),
    [("script", ["completed"]), ("service", ["running", "failed"])],
)
def test_worker_runs_composite_pipeline_and_reports_done(clean_db_tables, pipeline_type, expected_statuses):
    # Seed a composite pipeline (definition + one stage) into the shared DB.
    create_pipeline(id="wpl", name="Worker PL", pipeline_type=pipeline_type)
    add_stage("wpl", VALID_STAGE, original_filename="hello.py", note="hello")

    from plombery.worker import run_worker
    from plombery.config import settings

    stream = io.StringIO()
    rc = run_worker(
        pipeline_id="wpl",
        run_id=123,
        trigger_id="_manual",
        params=None,
        data_path=str(settings.data_path.resolve()),
        database_url=settings.database_url,
        reason="test",
        apply_task_timing=False,
        stream=stream,
    )

    assert rc == 0
    messages = [json.loads(line) for line in stream.getvalue().splitlines()]
    types = [m["type"] for m in messages]
    assert "task_result" in types
    assert "status" in types
    assert messages[-1]["type"] == "done"
    statuses = [m["status"] for m in messages if m["type"] == "status"]
    assert statuses == expected_statuses


def test_worker_reports_error_when_pipeline_missing(clean_db_tables):
    from plombery.config import settings
    from plombery.worker import run_worker

    stream = io.StringIO()
    rc = run_worker(
        pipeline_id="nope",
        run_id=1,
        trigger_id="_manual",
        params=None,
        data_path=str(settings.data_path.resolve()),
        database_url=settings.database_url,
        apply_task_timing=False,
        stream=stream,
    )
    assert rc == 1
    msg = json.loads(stream.getvalue().splitlines()[-1])
    assert msg["type"] == "error"
