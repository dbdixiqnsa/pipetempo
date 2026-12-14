import asyncio
import logging
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, List, Optional, Set, Tuple

from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.job import Job
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger

from plombery.constants import MANUAL_TRIGGER_ID
from plombery.database.models import PipelineRun
from plombery.database.repository import (
    create_pipeline_run,
    get_active_run,
    list_unstarted_scripts,
    update_pipeline_run,
)
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator.executor import Pipeline, execute_pipeline, run, Trigger, utcnow
from plombery.pipeline._utils import get_job_id
from plombery.schemas import PipelineRunStatus, PipelineType
from plombery.orchestrator.service_process import WorkerProcess
from plombery.orchestrator.resources import resource_guard
from plombery.orchestrator import script_schedule

_logger = logging.getLogger(__name__)


class ServiceStartConflict(ValueError):
    pass


class _Orchestrator:
    _all_pipelines: Dict[str, Pipeline] = {}
    _all_triggers: Dict[str, Tuple[Pipeline, Trigger]] = {}
    _recorder: ContextVar[Optional[List[Pipeline]]] = ContextVar(
        "plombery_recorder", default=None
    )

    def __init__(self) -> None:
        self.scheduler = AsyncIOScheduler()
        self._lock = threading.RLock()
        self._running_subprocesses: Dict[int, Any] = {}
        self.cancelled_runs: Set[int] = set()

    def register_pipeline(self, pipeline: Pipeline):
        rec = self._recorder.get()
        if rec is not None:
            # Dry-run: capture the declared pipeline without registering it.
            rec.append(pipeline)
            return

        with self._lock:
            if pipeline.id in self._all_pipelines:
                _logger.warning("Pipeline %s already registered", pipeline.id)
                return

            self._all_pipelines[pipeline.id] = pipeline

            for trigger in pipeline.triggers:
                if trigger.paused:
                    continue

                job_id = get_job_id(pipeline.id, trigger.id)
                if self.scheduler.get_job(job_id):
                    continue
                self.bind_trigger(pipeline, trigger)

    def bind_trigger(self, pipeline, trigger):
        jid = get_job_id(pipeline.id, trigger.id)
        self._all_triggers[jid] = (pipeline, trigger)
        if pipeline.pipeline_type == PipelineType.SCRIPT:
            initial = script_schedule.first_fire(trigger, utcnow())
            trigger.next_fire_time = initial
            due = script_schedule.bind_cursor(pipeline, trigger, initial) if self.scheduler.running else initial
            script_schedule.arm(self.scheduler, pipeline, trigger, due)
        else:
            self.scheduler.add_job(
                id=jid, name=jid, func=execute_pipeline, trigger=trigger.schedule,
                kwargs=dict(pipeline=pipeline, trigger=trigger), coalesce=True,
                misfire_grace_time=60, max_instances=10_000,
            )

    def unbind_trigger(self, pipeline_id, trigger_id):
        jid = get_job_id(pipeline_id, trigger_id)
        self._all_triggers.pop(jid, None)
        if self.scheduler.get_job(jid):
            self.scheduler.remove_job(jid)

    def unregister_pipeline(self, pipeline_id: str) -> bool:
        """Remove a pipeline, its scheduler jobs and trigger entries.
        Returns True if the pipeline was present."""
        with self._lock:
            pipeline = self._all_pipelines.get(pipeline_id)
            if not pipeline:
                return False

            for trigger in pipeline.triggers:
                job_id = get_job_id(pipeline_id, trigger.id)
                self._all_triggers.pop(job_id, None)
                # Paused triggers were never scheduled; guard the removal.
                if self.scheduler.get_job(job_id):
                    self.scheduler.remove_job(job_id)

            self._all_pipelines.pop(pipeline_id, None)
            return True

    def replace_pipeline(self, pipeline: Pipeline) -> None:
        """Swap an updated Pipeline in at its existing registry slot, preserving
        insertion order. Unlike unregister+register (which appends to the end
        and reorders the pipeline list after every edit), assigning an existing
        dict key updates the value in place. Scheduler jobs are left untouched;
        callers manage schedules separately (e.g. rebind_pipeline_schedules).
        Used for uploaded/composite pipelines whose triggers come from the
        schedules table, not inline triggers."""
        with self._lock:
            self._all_pipelines[pipeline.id] = pipeline
            for trigger in pipeline.triggers:
                if trigger.paused:
                    continue
                jid = get_job_id(pipeline.id, trigger.id)
                if jid in self._all_triggers:
                    self._all_triggers[jid] = (pipeline, trigger)

    @contextmanager
    def record(self):
        """Dry-run context: register_pipeline calls are captured, not committed."""
        token = self._recorder.set([])
        try:
            yield self._recorder.get()
        finally:
            self._recorder.reset(token)

    @contextmanager
    def mutations(self):
        """Serialize registry mutations (reentrant: register/unregister also lock)."""
        with self._lock:
            yield

    def get_pipeline(self, pipeline_id: str):
        """Finds a registered pipeline by its ID,
        it returns None if the pipeline is not found"""
        return self._all_pipelines.get(pipeline_id)

    @property
    def pipelines(self):
        # Shallow copy so concurrent readers never see mid-mutation state.
        return dict(self._all_pipelines)

    def get_pipeline_from_job_id(self, job_id: str) -> Optional[Pipeline]:
        entry = self._all_triggers.get(job_id)
        return entry[0] if entry else None

    def get_trigger_from_job_id(self, job_id: str) -> Optional[Trigger]:
        entry = self._all_triggers.get(job_id)
        return entry[1] if entry else None

    def get_job(self, pipeline_id, trigger_id) -> Optional[Job]:
        return self.scheduler.get_job(get_job_id(pipeline_id, trigger_id))

    def register_running_subprocess(self, run_id: int, proc: Any) -> None:
        if isinstance(proc, WorkerProcess):
            try:
                resource_guard.track(run_id, proc)
            except Exception:
                proc.kill()
                proc.wait(timeout=10)
                raise
        self._running_subprocesses[run_id] = proc

    def unregister_running_subprocess(self, run_id: int) -> None:
        proc = self._running_subprocesses.pop(run_id, None)
        if isinstance(proc, WorkerProcess):
            resource_guard.untrack(run_id)
            proc.finished.set()

    def is_cancelled(self, run_id: int) -> bool:
        return run_id in self.cancelled_runs

    def request_stop(self, run_id: int) -> bool:
        """Hard-kill the subprocess running ``run_id``. Returns True if a
        process was found and signalled, False otherwise. The supervisor's
        ``proc.wait()`` then observes the exit and finalises the run as
        CANCELLED."""
        proc = self._running_subprocesses.get(run_id)
        if proc is None:
            return False
        if self.is_cancelled(run_id):
            return True
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        self.cancelled_runs.add(run_id)
        if not isinstance(proc, WorkerProcess):
            self.unregister_running_subprocess(run_id)
        return True

    async def stop_run_process(self, run_id: int) -> bool:
        proc = self._running_subprocesses.get(run_id)
        if not isinstance(proc, WorkerProcess):
            return self.request_stop(run_id)
        if not self.is_cancelled(run_id):
            self.cancelled_runs.add(run_id)
            try:
                await asyncio.to_thread(proc.kill)
            except Exception:
                self.cancelled_runs.discard(run_id)
                raise
        return True

    async def stop_workers(self):
        services = [
            (rid, proc) for rid, proc in self._running_subprocesses.items()
            if isinstance(proc, WorkerProcess)
        ]
        await asyncio.gather(*(self.stop_run_process(rid) for rid, _ in services))
        await asyncio.gather(*(proc.finished.wait() for _, proc in services))

    def start(self):
        # Code-defined triggers can be registered before database migrations.
        # Restore durable script wakeups once all pipeline definitions are loaded.
        if not self.scheduler.running:
            with self.mutations():
                for pipeline, trigger in self._all_triggers.values():
                    if pipeline.pipeline_type == PipelineType.SCRIPT:
                        due = script_schedule.bind_cursor(pipeline, trigger, trigger.next_fire_time)
                        script_schedule.arm(self.scheduler, pipeline, trigger, due)
        self.scheduler.start()
        script_ids = [p.id for p in self.pipelines.values() if p.pipeline_type == PipelineType.SCRIPT]
        self.submit_scheduled_runs(list_unstarted_scripts(script_ids))

    def submit_scheduled_runs(self, runs):
        for run in runs:
            try:
                self.submit_run(self._all_pipelines[run.pipeline_id], run)
            except Exception:
                _logger.exception("启动定时脚本 #%s 失败", run.id)

    def submit_run(self, pipeline, pipeline_run, apply_task_timing=True):
        try:
            executor: AsyncIOExecutor = self.scheduler._lookup_executor("default")
            job = Job(
                self.scheduler,
                id=f"run:{pipeline_run.id}",
                func=execute_pipeline,
                args=[],
                kwargs=dict(
                    pipeline=pipeline,
                    pipeline_run=pipeline_run,
                    params=pipeline_run.input_params,
                    apply_task_timing=apply_task_timing,
                ),
                max_instances=1,  # Each run has its own job ID.
                misfire_grace_time=None,
                trigger=DateTrigger(),
            )
            executor.submit_job(job, [utcnow()])
        except Exception:
            update_pipeline_run(pipeline_run, utcnow(), PipelineRunStatus.FAILED)
            raise

    def stop(self):
        self.scheduler.shutdown(wait=False)


orchestrator = _Orchestrator()


async def run_pipeline_now(
    pipeline: Pipeline,
    trigger: Optional[Trigger] = None,
    params: Any = None,
    reason: str = "api",
    apply_task_timing: bool = True,
) -> PipelineRun:
    trigger_id = trigger.id if trigger else MANUAL_TRIGGER_ID

    with orchestrator.mutations():
        pipeline = orchestrator.get_pipeline(pipeline.id) or pipeline
        if pipeline.pipeline_type == PipelineType.SERVICE:
            active = get_active_run(pipeline.id)
            if active:
                raise ServiceStartConflict(f"服务已有活动实例（运行 #{active.id}）")
            if not pipeline.tasks:
                raise ServiceStartConflict("请先上传可运行的服务阶段")
            apply_task_timing = False
        pipeline_run = create_pipeline_run(
            PipelineRunCreate(
                start_time=utcnow(),
                pipeline_id=pipeline.id,
                trigger_id=trigger_id,
                status=PipelineRunStatus.PENDING,
                input_params=trigger.params.model_dump(mode="json") if trigger and trigger.params else params,
                reason=reason,
            )
        )

    orchestrator.submit_run(pipeline, pipeline_run, apply_task_timing)
    return pipeline_run
