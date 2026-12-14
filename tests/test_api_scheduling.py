"""REST API tests for schedules CRUD and task-timing endpoints (Task 8).

Uses a context-managed TestClient so FastAPI's lifespan startup runs, which:
  - calls setup_database() -> Base.metadata.create_all (tables exist)
  - calls orchestrator.start() (scheduler running, so add_schedule_job works)

The shared-cache in-memory SQLite (configured in pyproject.toml) lets the
AnyIO worker thread see the tables created during startup.
"""
from fastapi.testclient import TestClient

from plombery import Pipeline, task
from plombery.api import app as fastapi_app


def _build_pipeline():
    @task
    async def task_a(prev=None, params=None):
        return "A"

    @task
    async def task_b(prev=None, params=None):
        return (prev or "") + "B"

    return Pipeline(id="sched_pipe", tasks=[task_a, task_b])


def test_schedule_crud_and_task_timing():
    pipe = _build_pipeline()

    from plombery.orchestrator import orchestrator

    orchestrator._all_pipelines[pipe.id] = pipe
    pid = pipe.id
    first_task_id = pipe.tasks[0].id

    with TestClient(fastapi_app) as client:
        # --- create schedule ---
        r = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "daily9",
                "trigger_type": "cron",
                "config": {"hour": "9", "minute": "0"},
            },
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["trigger_id"] == "daily9"
        assert body["trigger_type"] == "cron"
        assert body["paused"] is False

        # --- list ---
        listed = client.get(f"/api/pipelines/{pid}/schedules").json()
        assert any(s["trigger_id"] == "daily9" for s in listed)

        # --- invalid cron config -> 422 ---
        bad = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "bad",
                "trigger_type": "cron",
                "config": {"minute": "zzz"},
            },
        )
        assert bad.status_code == 422

        # --- reserved id -> 422 ---
        reserved = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "_manual",
                "trigger_type": "cron",
                "config": {"minute": "0"},
            },
        )
        assert reserved.status_code == 422

        # --- duplicate id -> 422 ---
        dup = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "daily9",
                "trigger_type": "cron",
                "config": {"minute": "0"},
            },
        )
        assert dup.status_code == 422

        # --- patch (pause) ---
        patched = client.patch(
            f"/api/pipelines/{pid}/schedules/daily9",
            json={"paused": True},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["paused"] is True

        # --- patch with bad config -> 422 ---
        bad_patch = client.patch(
            f"/api/pipelines/{pid}/schedules/daily9",
            json={"config": {"minute": "zzz"}},
        )
        assert bad_patch.status_code == 422

        # --- patch unknown schedule -> 404 ---
        assert (
            client.patch(
                f"/api/pipelines/{pid}/schedules/nope", json={"paused": True}
            ).status_code
            == 404
        )

        # --- delete ---
        assert (
            client.delete(f"/api/pipelines/{pid}/schedules/daily9").status_code == 204
        )
        # second delete -> 404
        assert (
            client.delete(f"/api/pipelines/{pid}/schedules/daily9").status_code == 404
        )

        # --- task timing put (valid) ---
        r = client.put(
            f"/api/pipelines/{pid}/task-timing",
            json={"items": [{"task_id": first_task_id, "delay_seconds": 5}]},
        )
        assert r.status_code == 200, r.text

        # --- task timing put unknown task -> 422 ---
        bad_timing = client.put(
            f"/api/pipelines/{pid}/task-timing",
            json={"items": [{"task_id": "nope"}]},
        )
        assert bad_timing.status_code == 422

        # --- task timing get returns the row we just set ---
        got = client.get(f"/api/pipelines/{pid}/task-timing").json()
        assert any(
            t["task_id"] == first_task_id and t["delay_seconds"] == 5 for t in got
        )


def test_get_pipeline_includes_ui_schedule():
    # register a pipeline + create a schedule, then GET pipeline must include it
    # with is_ui_schedule=True
    pipe = _build_pipeline()
    # use a distinct id to avoid clashing with the previous test's registry entry
    pipe.id = "sched_pipe_get"

    from plombery.orchestrator import orchestrator

    orchestrator._all_pipelines[pipe.id] = pipe
    pid = pipe.id

    with TestClient(fastapi_app) as client:
        r = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "every5",
                "trigger_type": "interval",
                "config": {"minutes": 5},
            },
        )
        assert r.status_code == 201, r.text

        # single-pipeline GET includes the synthetic trigger, marked is_ui_schedule
        data = client.get(f"/api/pipelines/{pid}").json()
        assert any(
            t["id"] == "every5" and t.get("is_ui_schedule") is True
            for t in data["triggers"]
        ), data["triggers"]

        # list GET also includes it
        listed = client.get("/api/pipelines/").json()
        match = next((p for p in listed if p["id"] == pid), None)
        assert match is not None
        assert any(
            t["id"] == "every5" and t.get("is_ui_schedule") is True
            for t in match["triggers"]
        ), match["triggers"]


def test_get_pipeline_does_not_mutate_registered_pipeline():
    # Repeated GETs must NOT accumulate synthetic triggers on the shared
    # registered Pipeline object (model_copy-based merge is serialization-only).
    pipe = _build_pipeline()
    pipe.id = "sched_pipe_no_mut"

    from plombery.orchestrator import orchestrator

    orchestrator._all_pipelines[pipe.id] = pipe
    pid = pipe.id
    baseline_count = len(pipe.triggers)

    with TestClient(fastapi_app) as client:
        r = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "every7",
                "trigger_type": "interval",
                "config": {"minutes": 7},
            },
        )
        assert r.status_code == 201, r.text

        for _ in range(3):
            client.get(f"/api/pipelines/{pid}")
            client.get("/api/pipelines/")

    # the in-memory registry pipeline must be unchanged
    assert len(pipe.triggers) == baseline_count


def test_endpoints_404_for_unknown_pipeline():
    with TestClient(fastapi_app) as client:
        assert client.get("/api/pipelines/missing/schedules").status_code == 404
        assert (
            client.post(
                "/api/pipelines/missing/schedules",
                json={"trigger_id": "x", "trigger_type": "cron", "config": {"minute": "0"}},
            ).status_code
            == 404
        )
        assert client.get("/api/pipelines/missing/task-timing").status_code == 404
        assert (
            client.put(
                "/api/pipelines/missing/task-timing", json={"items": []}
            ).status_code
            == 404
        )


def test_daily_schedule_api_round_trip():
    """The REST endpoints must accept trigger_type='daily' with a times list:
    create echoes it, list includes it, patch updates it, and invalid input
    (empty / out-of-range times) yields 422. The endpoints delegate to
    build_aps_trigger, so this passes once 'daily' is registered there."""
    pipe = _build_pipeline()
    pipe.id = "sched_pipe_daily"

    from plombery.orchestrator import orchestrator

    orchestrator._all_pipelines[pipe.id] = pipe
    pid = pipe.id

    with TestClient(fastapi_app) as client:
        # --- create daily ---
        r = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "daily",
                "trigger_type": "daily",
                "config": {"times": ["09:00", "21:30"]},
            },
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["trigger_type"] == "daily"
        assert body["config"]["times"] == ["09:00", "21:30"]

        # --- list includes it ---
        listed = client.get(f"/api/pipelines/{pid}/schedules").json()
        assert any(
            s["trigger_id"] == "daily" and s["trigger_type"] == "daily"
            for s in listed
        )

        # --- patch update times (type preserved) ---
        patched = client.patch(
            f"/api/pipelines/{pid}/schedules/daily",
            json={"trigger_type": "daily", "config": {"times": ["10:00", "22:00"]}},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["config"]["times"] == ["10:00", "22:00"]

        # --- invalid: empty times -> 422 ---
        bad = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "bad",
                "trigger_type": "daily",
                "config": {"times": []},
            },
        )
        assert bad.status_code == 422

        # --- invalid: out-of-range time -> 422 ---
        bad2 = client.post(
            f"/api/pipelines/{pid}/schedules",
            json={
                "trigger_id": "bad2",
                "trigger_type": "daily",
                "config": {"times": ["09:00", "25:99"]},
            },
        )
        assert bad2.status_code == 422
