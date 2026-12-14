"""Upload manager: UI-created composite pipelines assembled from uploaded
@task stage scripts.

This replaces the legacy "one uploaded file = one pipeline (register_pipeline)"
model. A pipeline is created in the UI (a ``pipeline_definitions`` row), then
one or more stage scripts are uploaded; each defines exactly one ``@task`` and
becomes one task in the assembled pipeline, run top-to-bottom. Per-stage timing
(delay / start_at) and pipeline-level schedules reuse the existing
``task_timing`` / ``pipeline_schedules`` tables.
"""

import hashlib
import logging
import sys
import threading
import uuid
from datetime import datetime, timezone
from typing import Optional

from plombery.database import repository
from plombery.orchestrator import orchestrator
from plombery.orchestrator.data_storage import delete_run_data
from plombery.pipeline.pipeline import Pipeline
from plombery.schemas import PipelineType
from plombery.pipeline.task import Task
from plombery.upload_manager import loader, storage
from plombery.upload_manager.dependencies import ensure_dependencies
from plombery.upload_manager.loader import (
    UploadValidationError,
    load_declared_task,
    validate_source,
)

logger = logging.getLogger(__name__)

# Per-stage import timeout at startup so a poison stage can't block the app.
_RELOAD_STAGE_TIMEOUT = 10


class UploadConflictError(Exception):
    """Raised on id collision or when active runs block a change (HTTP 409)."""


class UploadNotFoundError(Exception):
    """Raised when a pipeline/stage to modify is absent or not uploaded (HTTP 404)."""


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stage_task_id(stage_id: int) -> str:
    """Stable runnable ``Task.id`` for a stage; the key used by task-timing and
    run-output storage. Derived from the DB primary key so it never changes when
    the stage is drag-reordered (only ``order_index`` moves)."""
    return f"stage_{stage_id}"


def _ensure_no_active_runs(pipeline_id: str) -> None:
    if repository.count_active_runs(pipeline_id):
        raise UploadConflictError(
            f"Pipeline {pipeline_id!r} has active runs; wait for them to finish "
            "before modifying it"
        )


def _require_definition(pipeline_id: str):
    definition = repository.get_pipeline_definition(pipeline_id)
    if definition is None:
        raise UploadNotFoundError(pipeline_id)
    return definition


def _ensure_unique_name(name: str, exclude_id: Optional[str] = None) -> None:
    """Reject a name that another pipeline already uses (exact, case-sensitive).

    Empty/None names are allowed and skip the check.
    """
    if not name:
        return
    for pid, pipeline in orchestrator.pipelines.items():
        if pid == exclude_id:
            continue
        if (pipeline.name or "") == name:
            raise UploadConflictError(f"Pipeline name {name!r} is already in use")


# ---------------------------------------------------------------------------
# Stage loading + composite assembly
# ---------------------------------------------------------------------------


def _load_stage_task(stage) -> Task:
    """Read a stage's file from disk and load its single ``@task``. Raises on
    any failure (missing file, invalid source, import error, etc.)."""
    path = storage.stage_file_path(stage.pipeline_id, stage.stored_filename)
    if not path.exists():
        raise FileNotFoundError(f"stage file {path} is missing")
    source = path.read_text(encoding="utf-8")
    validate_source(source)
    return load_declared_task(source, stage.module_name)


def _load_stage_task_with_timeout(stage, timeout: float) -> Task:
    """Run ``_load_stage_task`` in a daemon worker thread; raise TimeoutError if
    it exceeds ``timeout``. Used at startup so a stage whose import hangs cannot
    block the whole application (the daemon thread is abandoned)."""
    box: dict = {"exc": None, "task": None}

    def _runner(s=stage):
        try:
            box["task"] = _load_stage_task(s)
        except BaseException as exc:  # noqa: BLE001
            box["exc"] = exc

    worker = threading.Thread(target=_runner, daemon=True)
    worker.start()
    worker.join(timeout=timeout)
    if worker.is_alive():
        raise TimeoutError(
            f"stage {stage.id} import exceeded {timeout:.0f}s timeout"
        )
    if box["exc"] is not None:
        raise box["exc"]
    return box["task"]


def rebuild_composite_pipeline(
    pipeline_id: str, *, timeout: Optional[float] = None
) -> Optional[Pipeline]:
    """Reassemble the ``Pipeline`` for ``pipeline_id`` from its definition plus
    ordered stages, and swap it into the orchestrator.

    Each stage's ``@task`` is loaded fresh; a stage that fails to load is marked
    ``status=error`` (with ``last_error``) and excluded from the runnable task
    list -- the remaining stages still run. After swapping the object, UI
    schedule jobs are re-bound to it so scheduled runs never fire against a
    stale task list.

    Returns the new Pipeline, or None if the definition no longer exists.
    """
    definition = repository.get_pipeline_definition(pipeline_id)
    if definition is None:
        with orchestrator.mutations():
            orchestrator.unregister_pipeline(pipeline_id)
        return None

    stages = repository.list_stages(pipeline_id)
    tasks: list = []
    for stage in stages:
        try:
            if timeout is not None:
                loaded = _load_stage_task_with_timeout(stage, timeout)
            else:
                loaded = _load_stage_task(stage)
            # Mutate the loaded task in place (the @task wrapper closes over this
            # exact object and sets task_context to it at run time). Giving it the
            # stable stage id keeps log.task, run-output paths, task-timing and
            # pipeline.tasks all keyed by the same "stage_<id>".
            loaded.id = stage_task_id(stage.id)
            loaded.name = stage.note or stage.task_name
            tasks.append(loaded)
            if stage.status != "ok":
                repository.update_stage(
                    stage.id, {"status": "ok", "last_error": None}
                )
        except BaseException as exc:  # noqa: BLE001 - mark + exclude, never crash rebuild
            logger.warning(
                "Failed to load stage %s of pipeline %s: %r",
                stage.id,
                pipeline_id,
                exc,
            )
            if stage.status != "error" or (stage.last_error or "") != str(exc):
                repository.update_stage(
                    stage.id, {"status": "error", "last_error": str(exc)[:1000]}
                )

    pipeline = Pipeline(
        id=pipeline_id,
        tasks=tasks,
        name=definition.name,
        description=definition.description,
        pipeline_type=definition.pipeline_type,
    )
    pipeline.is_uploaded = True

    # Deferred import: scheduling.service imports upload_manager.storage, so a
    # top-level import here would create a circular dependency at module load.
    from plombery.scheduling.service import rebind_pipeline_schedules

    with orchestrator.mutations():
        # replace_pipeline keeps the pipeline at its original registry position
        # (unregister+register would move it to the end → list reorders after
        # every edit / stage change).
        orchestrator.replace_pipeline(pipeline)
        rebind_pipeline_schedules(pipeline)

    return pipeline


# ---------------------------------------------------------------------------
# Pipeline lifecycle
# ---------------------------------------------------------------------------


def create_pipeline(
    *, id: str, name: Optional[str] = None, description: Optional[str] = None,
    pipeline_type: PipelineType = PipelineType.SCRIPT,
) -> Pipeline:
    if not storage.is_valid_id(id):
        raise UploadValidationError(
            f"Pipeline id {id!r} must match [a-zA-Z0-9_-]+ and must not contain ': '"
        )

    with orchestrator.mutations():
        if (
            repository.get_pipeline_definition(id) is not None
            or orchestrator.get_pipeline(id) is not None
        ):
            raise UploadConflictError(f"Pipeline id {id!r} already exists")

        definition = dict(id=id, name=name, description=description, pipeline_type=pipeline_type)
        repository.create_pipeline_definition(**definition)
        pipeline = Pipeline(tasks=[], **definition)
        pipeline.is_uploaded = True
        orchestrator.register_pipeline(pipeline)

    return pipeline


def update_pipeline(
    pipeline_id: str, *, name=None, description=None, pipeline_type=None
) -> Pipeline:
    with orchestrator.mutations():
        definition = _require_definition(pipeline_id)
        if name:
            _ensure_unique_name(name, exclude_id=pipeline_id)
        patch = {}
        if pipeline_type is not None and pipeline_type != definition.pipeline_type:
            _ensure_no_active_runs(pipeline_id)
            patch["pipeline_type"] = pipeline_type
        if name is not None:
            patch["name"] = name
        if description is not None:
            patch["description"] = description
        if patch:
            repository.update_pipeline_definition(pipeline_id, patch)
        return rebuild_composite_pipeline(pipeline_id)


def delete_pipeline(pipeline_id: str) -> None:
    from plombery.scheduling.service import remove_schedule_job

    with orchestrator.mutations():
        pipeline = orchestrator.get_pipeline(pipeline_id)
        if pipeline is None or not getattr(pipeline, "is_uploaded", False):
            raise UploadNotFoundError(pipeline_id)

        _ensure_no_active_runs(pipeline_id)

        # Drop schedule jobs (composite pipelines have no inline triggers, so
        # unregister_pipeline only removes the registry entry).
        for row in repository.list_pipeline_schedules(pipeline_id):
            remove_schedule_job(pipeline_id, row.trigger_id)

        orchestrator.unregister_pipeline(pipeline_id)

        for run_id in repository.delete_pipeline_runs(pipeline_id):
            delete_run_data(run_id)

        repository.delete_pipeline_schedules(pipeline_id)
        repository.delete_task_timing(pipeline_id)
        stages = repository.list_stages(pipeline_id)
        for stage in stages:
            sys.modules.pop(stage.module_name, None)
        repository.delete_stages(pipeline_id)
        storage.delete_pipeline_dir(pipeline_id)
        repository.delete_pipeline_definition(pipeline_id)


# ---------------------------------------------------------------------------
# Stage lifecycle
# ---------------------------------------------------------------------------


def add_stage(
    pipeline_id: str,
    source: str,
    original_filename: str,
    note: Optional[str] = None,
):
    """Upload a stage script to a pipeline.

    If a stage of this pipeline already uses the SAME original filename, the
    upload REPLACES that stage in place: same stage row/id (so the stable
    ``stage_<id>`` -- and with it order, note, timing and run-output bindings
    -- survives) with a new stored file/module, and the OLD script file and
    module namespace are truly deleted. Re-uploading a fixed script is the
    common workflow; silently appending a second copy under the same filename
    kept the stale first copy running and the new one never executed.

    A different filename still appends a new stage.
    """
    _require_definition(pipeline_id)
    _ensure_no_active_runs(pipeline_id)

    token = uuid.uuid4().hex[:12]
    stored_filename = f"{token}.py"
    module_name = f"_plombery_stage_{token}"

    validate_source(source)
    ensure_dependencies(source)
    try:
        loaded = load_declared_task(source, module_name)
    except Exception:
        # Validation failed: drop the dry-run module so it can't accumulate.
        sys.modules.pop(module_name, None)
        raise

    existing = next(
        (
            s
            for s in repository.list_stages(pipeline_id)
            if s.original_filename == original_filename
        ),
        None,
    )

    if existing is not None:
        old_stored_filename = existing.stored_filename
        old_module_name = existing.module_name
        patch = {
            "stored_filename": stored_filename,
            "module_name": module_name,
            "task_name": loaded.id,
            "original_filename": original_filename,
            "content_sha256": _sha256(source),
            "status": "ok",
            "last_error": None,
            "uploaded_at": datetime.now(timezone.utc),
        }
        if note is not None:
            patch["note"] = note
        # The new script is validated and stored BEFORE anything of the old
        # one is touched, so a failure here can never leave the pipeline
        # without a loadable stage.
        storage.store_stage_file(pipeline_id, stored_filename, source)
        stage = repository.update_stage(existing.id, patch)
        # True deletion of the replaced script: file + module namespace.
        storage.delete_stage_file(pipeline_id, old_stored_filename)
        sys.modules.pop(old_module_name, None)
        rebuild_composite_pipeline(pipeline_id)  # re-loads into the same module_name
        return stage

    order_index = repository.next_stage_order(pipeline_id)
    storage.store_stage_file(pipeline_id, stored_filename, source)
    stage = repository.add_stage(
        pipeline_id=pipeline_id,
        order_index=order_index,
        task_name=loaded.id,
        note=note,
        stored_filename=stored_filename,
        original_filename=original_filename,
        module_name=module_name,
        content_sha256=_sha256(source),
        status="ok",
    )

    rebuild_composite_pipeline(pipeline_id)  # re-loads into the same module_name
    return stage


def update_stage(pipeline_id: str, stage_id: int, *, note: Optional[str] = None):
    stage = repository.get_stage(stage_id)
    if stage is None or stage.pipeline_id != pipeline_id:
        raise UploadNotFoundError(stage_id)

    patch = {}
    if note is not None:
        patch["note"] = note
    if patch:
        repository.update_stage(stage_id, patch)
        rebuild_composite_pipeline(pipeline_id)
    return repository.get_stage(stage_id)


def delete_stage(pipeline_id: str, stage_id: int) -> None:
    stage = repository.get_stage(stage_id)
    if stage is None or stage.pipeline_id != pipeline_id:
        raise UploadNotFoundError(stage_id)

    _ensure_no_active_runs(pipeline_id)
    stored_filename = stage.stored_filename
    module_name = stage.module_name

    repository.delete_stage(stage_id)
    storage.delete_stage_file(pipeline_id, stored_filename)
    sys.modules.pop(module_name, None)

    rebuild_composite_pipeline(pipeline_id)


def reorder_stages(pipeline_id: str, ordered_stage_ids: list) -> None:
    _require_definition(pipeline_id)
    _ensure_no_active_runs(pipeline_id)

    current_ids = {s.id for s in repository.list_stages(pipeline_id)}
    if set(ordered_stage_ids) != current_ids:
        raise UploadValidationError(
            "reorder list must contain exactly this pipeline's stage ids, once each"
        )

    repository.reorder_stages(pipeline_id, ordered_stage_ids)
    rebuild_composite_pipeline(pipeline_id)


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------


def reload_all_pipelines() -> None:
    """Reassemble every persisted composite pipeline at startup.

    Each stage import runs with a timeout (via rebuild) so a poison stage cannot
    block startup. Per-stage failures are marked in the DB and never raise here.
    """
    for definition in repository.list_pipeline_definitions():
        try:
            rebuild_composite_pipeline(
                definition.id, timeout=_RELOAD_STAGE_TIMEOUT
            )
        except Exception:  # noqa: BLE001 - never block startup
            logger.exception("Failed to reload pipeline %s", definition.id)
