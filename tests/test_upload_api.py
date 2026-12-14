"""HTTP API tests for the composite-pipeline model: create pipeline, upload
stage scripts, reorder, note, delete; plus error handling."""
from fastapi.testclient import TestClient
import pytest

from plombery import _Plombery as Plombery
from plombery.api import app as fastapi_app
from tests.upload_helpers import (
    IMPORT_FAIL_SOURCE,
    REGISTER_PIPELINE_SOURCE,
    SYNC_TASK,
    SYS_EXIT_SOURCE,
    TWO_TASKS_SOURCE,
    VALID_STAGE,
)

client = TestClient(fastapi_app)


def _create(client: TestClient, pid: str = "p1", **fields):
    body = {"id": pid, **fields}
    return client.post("/api/pipelines/", json=body)


def _add_stage(
    client: TestClient,
    pid: str,
    source: str = VALID_STAGE,
    filename: str = "stage.py",
    note: str | None = None,
):
    files = {"file": (filename, source.encode("utf-8"), "text/x-python")}
    data = {"note": note} if note is not None else None
    return client.post(f"/api/pipelines/{pid}/stages", files=files, data=data)


# --------------------------------------------------------------------------
# create / list
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_endpoint_registers(app: Plombery):
    response = _create(client, "p1", name="P1")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["id"] == "p1"
    assert body["name"] == "P1"
    assert body["is_uploaded"] is True
    assert body["tasks"] == []
    assert body["pipeline_type"] == "script"


def test_service_type_survives_reassembly_and_can_be_edited_while_idle():
    response = _create(client, "svc", pipeline_type="service")
    assert response.json()["pipeline_type"] == "service"
    assert _add_stage(client, "svc").status_code == 201
    assert client.get("/api/pipelines/svc").json()["pipeline_type"] == "service"
    assert client.patch("/api/pipelines/svc", json={"pipeline_type": "script"}).json()[
        "pipeline_type"
    ] == "script"
    assert _create(client, "invalid", pipeline_type="other").status_code == 422


def test_existing_pipeline_gets_script_type_on_upgrade(tmp_path, monkeypatch):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from plombery.config import settings

    db_url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", db_url)
    ini = Path(__file__).resolve().parents[1] / "src/plombery/alembic/alembic.ini"
    config = Config(str(ini))
    command.upgrade(config, "b2a4c6d8e0f1")
    engine = create_engine(db_url)
    try:
        with engine.begin() as db:
            db.execute(text("INSERT INTO pipeline_definitions (id) VALUES ('old')"))
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert db.execute(text("SELECT pipeline_type FROM pipeline_definitions WHERE id='old'")).scalar_one() == "script"
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_create_endpoint_lists(app: Plombery):
    _create(client, "p1")
    ids = [p["id"] for p in client.get("/api/pipelines/").json()]
    assert "p1" in ids


@pytest.mark.asyncio
async def test_create_endpoint_rejects_bad_id(app: Plombery):
    response = _create(client, "bad id!")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_endpoint_rejects_collision(app: Plombery):
    _create(client, "p1")
    response = _create(client, "p1")
    assert response.status_code == 409


# --------------------------------------------------------------------------
# stages: upload / list / note / reorder / delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_stage_endpoint(app: Plombery):
    _create(client, "p1")
    response = _add_stage(client, "p1", VALID_STAGE, "hello.py", note="first")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["task_name"] == "hello"
    assert body["note"] == "first"
    assert body["status"] == "ok"
    assert body["task_id"] == f"stage_{body['id']}"


@pytest.mark.asyncio
async def test_upload_stage_appears_in_pipeline(app: Plombery):
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE, "hello.py")
    pipe = client.get("/api/pipelines/p1").json()
    assert len(pipe["tasks"]) == 1
    assert pipe["tasks"][0]["id"].startswith("stage_")


@pytest.mark.asyncio
async def test_upload_stage_to_missing_pipeline_404(app: Plombery):
    response = _add_stage(client, "ghost", VALID_STAGE)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_upload_stage_rejects_two_tasks(app: Plombery):
    _create(client, "p1")
    response = _add_stage(client, "p1", TWO_TASKS_SOURCE)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_upload_stage_rejects_register_pipeline(app: Plombery):
    _create(client, "p1")
    response = _add_stage(client, "p1", REGISTER_PIPELINE_SOURCE)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_upload_stage_rejects_oversize(app: Plombery, monkeypatch):
    from plombery.config import settings

    monkeypatch.setattr(settings, "max_upload_size", 10)
    _create(client, "p1")
    response = _add_stage(client, "p1", VALID_STAGE)
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_upload_stage_rejects_non_utf8(app: Plombery):
    _create(client, "p1")
    response = client.post(
        "/api/pipelines/p1/stages",
        files={"file": ("pipe.py", b"\xff\xfe\x00invalid", "text/x-python")},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_upload_stage_rejects_sys_exit(app: Plombery, monkeypatch):
    monkeypatch.setattr("plombery.upload_manager.ensure_dependencies", lambda src: [])
    _create(client, "p1")
    response = _add_stage(client, "p1", SYS_EXIT_SOURCE)
    assert response.status_code == 422
    assert "sys.exit" in response.json()["detail"]


@pytest.mark.asyncio
async def test_upload_stage_rejects_import_error(app: Plombery, monkeypatch):
    monkeypatch.setattr("plombery.upload_manager.ensure_dependencies", lambda src: [])
    _create(client, "p1")
    response = _add_stage(client, "p1", IMPORT_FAIL_SOURCE)
    assert response.status_code == 422
    assert "failed to import" in response.json()["detail"]


@pytest.mark.asyncio
async def test_upload_stage_invokes_auto_install(app: Plombery, monkeypatch):
    called = {"n": 0}

    def spy(source):
        called["n"] += 1
        return []

    monkeypatch.setattr("plombery.upload_manager.ensure_dependencies", spy)
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE)
    assert called["n"] == 1


@pytest.mark.asyncio
async def test_list_stages_endpoint(app: Plombery):
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE, "a.py")
    _add_stage(client, "p1", VALID_STAGE, "b.py")
    stages = client.get("/api/pipelines/p1/stages").json()
    assert len(stages) == 2
    assert [s["order_index"] for s in stages] == [0, 1]


@pytest.mark.asyncio
async def test_reorder_endpoint(app: Plombery):
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE, "a.py")
    _add_stage(client, "p1", VALID_STAGE, "b.py")
    stages = client.get("/api/pipelines/p1/stages").json()
    ids = [s["id"] for s in stages]
    response = client.post(
        "/api/pipelines/p1/stages/reorder", json={"order": list(reversed(ids))}
    )
    assert response.status_code == 200, response.text
    reordered = [s["id"] for s in response.json()]
    assert reordered == list(reversed(ids))


@pytest.mark.asyncio
async def test_reorder_rejects_wrong_ids(app: Plombery):
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE, "a.py")
    response = client.post(
        "/api/pipelines/p1/stages/reorder", json={"order": [999]}
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_update_stage_note_endpoint(app: Plombery):
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE, "a.py")
    stage_id = client.get("/api/pipelines/p1/stages").json()[0]["id"]
    response = client.patch(
        f"/api/pipelines/p1/stages/{stage_id}", json={"note": "renamed"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["note"] == "renamed"


@pytest.mark.asyncio
async def test_delete_stage_endpoint(app: Plombery):
    _create(client, "p1")
    _add_stage(client, "p1", VALID_STAGE, "a.py")
    stage_id = client.get("/api/pipelines/p1/stages").json()[0]["id"]
    response = client.delete(f"/api/pipelines/p1/stages/{stage_id}")
    assert response.status_code == 204
    assert client.get("/api/pipelines/p1/stages").json() == []


# --------------------------------------------------------------------------
# pipeline delete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_endpoint(app: Plombery):
    with TestClient(fastapi_app) as ctx_client:
        _create(ctx_client, "p1")
        _add_stage(ctx_client, "p1", VALID_STAGE, "a.py")
        response = ctx_client.delete("/api/pipelines/p1")
        assert response.status_code == 204
        assert all(
            p["id"] != "p1" for p in ctx_client.get("/api/pipelines/").json()
        )


@pytest.mark.asyncio
async def test_delete_code_defined_returns_404(app: Plombery):
    from plombery import Pipeline, task

    @task
    async def t():
        pass

    app.register_pipeline(Pipeline(id="code_pl", tasks=[t]))
    response = client.delete("/api/pipelines/code_pl")
    assert response.status_code == 404


# --------------------------------------------------------------------------
# re-upload with the same filename replaces the stage (not append)
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reupload_same_filename_replaces_stage(app: Plombery):
    _create(client, "p1")
    r1 = _add_stage(client, "p1", VALID_STAGE, "stage.py")
    assert r1.status_code == 201, r1.text
    stage_id = r1.json()["id"]

    r2 = _add_stage(client, "p1", SYNC_TASK, "stage.py")
    assert r2.status_code == 201, r2.text

    stages = client.get(f"/api/pipelines/p1/stages").json()
    assert len(stages) == 1  # replaced, not appended
    assert stages[0]["id"] == stage_id
    assert stages[0]["task_name"] == "sync_task"
