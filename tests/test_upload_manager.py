import sys

import pytest

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

import plombery.upload_manager as um
from plombery import Pipeline, Trigger, task
from plombery.database import repository
from plombery.database.repository import count_active_runs
from plombery.exceptions import InvalidDataPath
from plombery.orchestrator import orchestrator
from plombery.pipeline.task import Task
from plombery.upload_manager import (
    UploadConflictError,
    UploadNotFoundError,
    create_pipeline,
    delete_pipeline,
    loader,
    reload_all_pipelines,
    storage,
)
from plombery.upload_manager.loader import UploadValidationError
from tests.upload_helpers import (
    IMPORT_FAIL_SOURCE,
    NO_TASK_SOURCE,
    REGISTER_PIPELINE_SOURCE,
    RELATIVE_IMPORT_SOURCE,
    SYNC_TASK,
    SYS_EXIT_SOURCE,
    SYNTAX_ERROR_SOURCE,
    TASK_WITH_INPUT,
    TWO_TASKS_SOURCE,
    VALID_STAGE,
)


@task
async def _noop():
    pass


def _pipeline_with_trigger(pid="up"):
    return Pipeline(
        id=pid,
        tasks=[_noop],
        triggers=[
            Trigger(id="tick", name="tick", schedule=IntervalTrigger(seconds=9999))
        ],
    )


# --------------------------------------------------------------------------
# Orchestrator unit behavior (unchanged by the new model) -- kept as regression
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pipeline_defaults_is_uploaded_false():
    pipeline = Pipeline(id="p", tasks=[_noop])
    assert pipeline.is_uploaded is False


@pytest.mark.asyncio
async def test_pipeline_is_uploaded_assignable():
    pipeline = Pipeline(id="p", tasks=[_noop])
    pipeline.is_uploaded = True
    assert pipeline.is_uploaded is True


@pytest.mark.asyncio
async def test_recorder_captures_without_registering():
    pipeline = Pipeline(id="rec", tasks=[_noop])
    with orchestrator.record() as declared:
        orchestrator.register_pipeline(pipeline)
    assert declared == [pipeline]
    assert orchestrator.get_pipeline("rec") is None  # not really registered


@pytest.mark.asyncio
async def test_pipelines_property_returns_copy():
    pipeline = Pipeline(id="cp", tasks=[_noop])
    orchestrator.register_pipeline(pipeline)
    snapshot = orchestrator.pipelines
    snapshot.clear()  # mutating the copy must not affect the registry
    assert orchestrator.get_pipeline("cp") is pipeline


@pytest.mark.asyncio
async def test_get_from_job_id_returns_none_on_miss():
    assert orchestrator.get_pipeline_from_job_id("missing") is None
    assert orchestrator.get_trigger_from_job_id("missing") is None


@pytest.mark.asyncio
async def test_unregister_removes_pipeline_jobs_and_triggers():
    orchestrator.scheduler.start()
    try:
        pipeline = _pipeline_with_trigger("unreg")
        orchestrator.register_pipeline(pipeline)

        assert orchestrator.get_job("unreg", "tick") is not None

        removed = orchestrator.unregister_pipeline("unreg")
        assert removed is True
        assert orchestrator.get_pipeline("unreg") is None
        assert orchestrator.get_job("unreg", "tick") is None
        assert "unreg" not in orchestrator.pipelines
    finally:
        try:
            orchestrator.scheduler.shutdown(wait=False)
        except Exception:
            pass
        orchestrator.scheduler = AsyncIOScheduler()


@pytest.mark.asyncio
async def test_unregister_missing_returns_false():
    assert orchestrator.unregister_pipeline("nope") is False


@pytest.mark.asyncio
async def test_count_active_runs_zero_when_none(app):
    app.start()  # creates the in-memory DB tables (TESTING=true)
    assert count_active_runs("has_no_runs") == 0


# --------------------------------------------------------------------------
# id validation + source validation (loader)
# --------------------------------------------------------------------------


def test_is_valid_id_accepts_clean_ids():
    assert storage.is_valid_id("my-pipeline_1")
    assert storage.is_valid_id("abc")


def test_is_valid_id_rejects_bad_ids():
    assert not storage.is_valid_id("a:b")
    assert not storage.is_valid_id("a: b")
    assert not storage.is_valid_id("../etc")
    assert not storage.is_valid_id("")
    assert not storage.is_valid_id("has space")


def test_validate_source_accepts_valid():
    loader.validate_source(VALID_STAGE)  # no exception


def test_validate_source_rejects_syntax_error():
    with pytest.raises(UploadValidationError, match="syntax"):
        loader.validate_source(SYNTAX_ERROR_SOURCE)


def test_validate_source_rejects_relative_imports():
    with pytest.raises(UploadValidationError, match="Relative"):
        loader.validate_source(RELATIVE_IMPORT_SOURCE)


# --------------------------------------------------------------------------
# load_declared_task -- collect exactly one @task, no register_pipeline
# --------------------------------------------------------------------------


def test_load_declared_task_returns_the_one_task():
    t = loader.load_declared_task(VALID_STAGE, "_t_valid")
    assert isinstance(t, Task)
    assert t.id == "hello"


def test_load_declared_task_rejects_zero_tasks():
    with pytest.raises(UploadValidationError, match="exactly 1"):
        loader.load_declared_task(NO_TASK_SOURCE, "_t_none")


def test_load_declared_task_rejects_two_tasks():
    with pytest.raises(UploadValidationError, match="exactly 1"):
        loader.load_declared_task(TWO_TASKS_SOURCE, "_t_two")


def test_load_declared_task_rejects_register_pipeline():
    with pytest.raises(UploadValidationError, match="register_pipeline"):
        loader.load_declared_task(REGISTER_PIPELINE_SOURCE, "_t_rp")


def test_load_declared_task_rejects_sys_exit():
    with pytest.raises(UploadValidationError, match="sys.exit"):
        loader.load_declared_task(SYS_EXIT_SOURCE, "_t_sysexit")


def test_load_declared_task_rejects_import_error():
    with pytest.raises(UploadValidationError, match="failed to import"):
        loader.load_declared_task(IMPORT_FAIL_SOURCE, "_t_importfail")


def test_load_declared_task_does_not_register_a_pipeline():
    loader.load_declared_task(VALID_STAGE, "_t_noreg")
    assert orchestrator.pipelines == {}


# --------------------------------------------------------------------------
# storage -- per-pipeline directory layout
# --------------------------------------------------------------------------


def test_pipeline_dir_rejects_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_upload_base", tmp_path / "up")
    with pytest.raises(InvalidDataPath):
        storage.pipeline_dir("../../etc")


def test_store_and_delete_stage_file(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_upload_base", tmp_path / "up")
    path = storage.store_stage_file("p1", "abc.py", "print('hi')")
    assert path.read_text(encoding="utf-8") == "print('hi')"
    storage.delete_stage_file("p1", "abc.py")
    assert not path.exists()


def test_delete_pipeline_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_upload_base", tmp_path / "up")
    storage.store_stage_file("p1", "a.py", "x")
    storage.store_stage_file("p1", "b.py", "y")
    assert storage.pipeline_dir("p1").exists()
    storage.delete_pipeline_dir("p1")
    assert not storage.pipeline_dir("p1").exists()


# --------------------------------------------------------------------------
# composite pipeline lifecycle: create / add / reorder / delete / rebuild
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_pipeline_registers_empty_pipeline(app):
    app.start()
    pipe = create_pipeline(id="p1", name="P1", description="d")
    assert pipe.id == "p1"
    assert pipe.tasks == []
    assert orchestrator.get_pipeline("p1") is pipe
    assert pipe.is_uploaded is True
    assert repository.get_pipeline_definition("p1") is not None


@pytest.mark.asyncio
async def test_create_pipeline_rejects_bad_id(app):
    with pytest.raises(UploadValidationError):
        create_pipeline(id="bad id!")


@pytest.mark.asyncio
async def test_create_pipeline_rejects_collision(app):
    app.start()
    create_pipeline(id="p1")
    with pytest.raises(UploadConflictError):
        create_pipeline(id="p1")


@pytest.mark.asyncio
async def test_add_stage_appends_task_and_rebuilds(app):
    app.start()
    create_pipeline(id="p1")
    stage = um.add_stage("p1", VALID_STAGE, "hello.py")
    assert stage.task_name == "hello"
    pipe = orchestrator.get_pipeline("p1")
    assert len(pipe.tasks) == 1
    assert pipe.tasks[0].id == um.stage_task_id(stage.id)


@pytest.mark.asyncio
async def test_add_stage_preserves_order(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "a.py")
    s2 = um.add_stage("p1", SYNC_TASK, "b.py")
    pipe = orchestrator.get_pipeline("p1")
    assert [t.id for t in pipe.tasks] == [
        um.stage_task_id(s1.id),
        um.stage_task_id(s2.id),
    ]


@pytest.mark.asyncio
async def test_add_stage_rejects_two_tasks_and_changes_nothing(app):
    app.start()
    create_pipeline(id="p1")
    with pytest.raises(UploadValidationError):
        um.add_stage("p1", TWO_TASKS_SOURCE, "two.py")
    assert orchestrator.get_pipeline("p1").tasks == []


@pytest.mark.asyncio
async def test_add_stage_rejects_register_pipeline(app):
    app.start()
    create_pipeline(id="p1")
    with pytest.raises(UploadValidationError):
        um.add_stage("p1", REGISTER_PIPELINE_SOURCE, "rp.py")


@pytest.mark.asyncio
async def test_reorder_changes_execution_order(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "a.py")
    s2 = um.add_stage("p1", SYNC_TASK, "b.py")
    um.reorder_stages("p1", [s2.id, s1.id])
    pipe = orchestrator.get_pipeline("p1")
    assert [t.id for t in pipe.tasks] == [
        um.stage_task_id(s2.id),
        um.stage_task_id(s1.id),
    ]


@pytest.mark.asyncio
async def test_delete_stage_rebuilds_without_it(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "a.py")
    s2 = um.add_stage("p1", SYNC_TASK, "b.py")
    um.delete_stage("p1", s1.id)
    pipe = orchestrator.get_pipeline("p1")
    assert [t.id for t in pipe.tasks] == [um.stage_task_id(s2.id)]


@pytest.mark.asyncio
async def test_update_stage_note_becomes_task_name(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "a.py", note="first")
    um.update_stage("p1", s1.id, note="changed")
    pipe = orchestrator.get_pipeline("p1")
    assert pipe.tasks[0].name == "changed"


@pytest.mark.asyncio
async def test_delete_pipeline_removes_everything(app):
    app.start()
    create_pipeline(id="p1")
    um.add_stage("p1", VALID_STAGE, "a.py")
    delete_pipeline("p1")
    assert orchestrator.get_pipeline("p1") is None
    assert repository.get_pipeline_definition("p1") is None
    assert repository.list_stages("p1") == []
    assert not storage.pipeline_dir("p1").exists()


@pytest.mark.asyncio
async def test_delete_pipeline_missing_raises(app):
    with pytest.raises(UploadNotFoundError):
        delete_pipeline("nope")


@pytest.mark.asyncio
async def test_reload_rebuilds_from_disk(app):
    app.start()
    create_pipeline(id="p1")
    um.add_stage("p1", VALID_STAGE, "a.py")
    # simulate restart: drop registry, keep disk + DB
    orchestrator._all_pipelines.clear()
    orchestrator._all_triggers.clear()
    assert orchestrator.get_pipeline("p1") is None

    reload_all_pipelines()
    pipe = orchestrator.get_pipeline("p1")
    assert pipe is not None
    assert pipe.is_uploaded is True
    assert len(pipe.tasks) == 1


@pytest.mark.asyncio
async def test_reload_marks_broken_stage_error_and_excludes_it(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "a.py")
    s2 = um.add_stage("p1", SYNC_TASK, "b.py")
    # corrupt s1's file on disk so re-import fails on the next reload
    storage.stage_file_path("p1", s1.stored_filename).write_text(
        "raise RuntimeError('boom')", encoding="utf-8"
    )
    orchestrator._all_pipelines.clear()
    orchestrator._all_triggers.clear()

    reload_all_pipelines()  # must not raise
    pipe = orchestrator.get_pipeline("p1")
    assert pipe is not None
    # s1 is broken -> excluded; only s2 remains runnable
    assert [t.id for t in pipe.tasks] == [um.stage_task_id(s2.id)]
    rows = {r.id: r for r in repository.list_stages("p1")}
    assert rows[s1.id].status == "error"


# --------------------------------------------------------------------------
# add_stage: same original filename REPLACES the stage in place (true delete
# of the old script); different filename still appends. Re-uploading a fixed
# script is the common workflow -- appending a stale second copy was a silent
# footgun (the pipeline kept running the old first copy).
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_stage_replaces_same_filename_in_place(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "sync.py", note="keepme")
    old_file = s1.stored_filename
    old_module = s1.module_name
    assert storage.stage_file_path("p1", old_file).exists()

    # Re-upload with the SAME original filename but different content/task.
    um.add_stage("p1", SYNC_TASK, "sync.py")

    # Still exactly one stage, SAME stage id (stable stage_<id>: timing and
    # run-output bindings survive the replacement).
    rows = repository.list_stages("p1")
    assert len(rows) == 1
    assert rows[0].id == s1.id
    assert rows[0].task_name == "sync_task"
    assert rows[0].note == "keepme"  # note preserved when not re-supplied
    # The OLD script file is truly deleted; the new one exists.
    assert not storage.stage_file_path("p1", old_file).exists()
    assert storage.stage_file_path("p1", rows[0].stored_filename).exists()
    assert rows[0].stored_filename != old_file
    # The OLD module namespace is gone.
    assert old_module not in sys.modules
    # The runnable pipeline uses the NEW task under the same stable task id.
    pipe = orchestrator.get_pipeline("p1")
    assert [t.id for t in pipe.tasks] == [um.stage_task_id(s1.id)]


@pytest.mark.asyncio
async def test_add_stage_replace_keeps_order_among_siblings(app):
    app.start()
    create_pipeline(id="p1")
    a = um.add_stage("p1", VALID_STAGE, "a.py")
    b = um.add_stage("p1", SYNC_TASK, "b.py")
    um.add_stage("p1", TASK_WITH_INPUT, "a.py")  # replace a in place
    pipe = orchestrator.get_pipeline("p1")
    assert [t.id for t in pipe.tasks] == [
        um.stage_task_id(a.id),
        um.stage_task_id(b.id),
    ]
    assert len(repository.list_stages("p1")) == 2


@pytest.mark.asyncio
async def test_add_stage_reupload_note_overwrites_when_supplied(app):
    app.start()
    create_pipeline(id="p1")
    um.add_stage("p1", VALID_STAGE, "a.py", note="old")
    um.add_stage("p1", SYNC_TASK, "a.py", note="new")
    rows = repository.list_stages("p1")
    assert len(rows) == 1
    assert rows[0].note == "new"


@pytest.mark.asyncio
async def test_add_stage_invalid_replacement_keeps_old_stage(app):
    app.start()
    create_pipeline(id="p1")
    s1 = um.add_stage("p1", VALID_STAGE, "a.py")
    old_file = s1.stored_filename
    with pytest.raises(UploadValidationError):
        um.add_stage("p1", NO_TASK_SOURCE, "a.py")
    rows = repository.list_stages("p1")
    assert len(rows) == 1
    assert rows[0].stored_filename == old_file
    assert storage.stage_file_path("p1", old_file).exists()
    assert orchestrator.get_pipeline("p1").tasks  # old stage still runnable
