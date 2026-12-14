import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Dict, Optional
from datetime import datetime, timezone
import inspect

if TYPE_CHECKING:
    from plombery.orchestrator.sinks import RunSink

from pydantic import BaseModel

from plombery.constants import MANUAL_TRIGGER_ID
from plombery.exceptions import InvalidDataPath
from plombery.logger import close_logger, get_logger
from plombery.notifications import notification_manager
from plombery.utils import run_all_coroutines
from plombery.websocket import sio
from plombery.database.models import PipelineRun
from plombery.database.repository import (
    count_active_runs,
    create_pipeline_run,
    get_pipeline_run,
    update_pipeline_run,
)
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator.data_storage import get_logs_filename, store_task_output
from plombery.orchestrator.service_process import WorkerProcess
from plombery.orchestrator.resources import resource_guard
from plombery.pipeline.pipeline import Pipeline, Trigger, Task
from plombery.pipeline.context import pipeline_context, run_context
from plombery.schemas import PipelineRunStatus, PipelineType, TaskRun

# Supervision timing bounds. The supervisor must never block forever on a
# killed/abandoned child; these are safety bounds, not expected waits.
# Safety bound for reaping the worker after its stdout EOFs. A killed/exited
# child reaps near-instantly; this just guards against a wedged wait().
_WORKER_REAP_TIMEOUT = 2.0
_LIVE_LINE_LIMIT = 256 * 1024
_LIVE_QUEUE_SIZE = 64


def utcnow():
    return datetime.now(tz=timezone.utc)


def _on_pipeline_start(pipeline: Pipeline, trigger: Optional[Trigger], params):
    now = utcnow()
    pipeline_run = create_pipeline_run(
        PipelineRunCreate(
            start_time=now,
            scheduled_for=now if pipeline.pipeline_type == PipelineType.SCRIPT else None,
            pipeline_id=pipeline.id,
            trigger_id=trigger.id if trigger else MANUAL_TRIGGER_ID,
            status=(PipelineRunStatus.PENDING if pipeline.pipeline_type == PipelineType.SERVICE
                    else PipelineRunStatus.RUNNING),
            input_params=params,
            reason="scheduled",
        )
    )

    _send_pipeline_event(pipeline, pipeline_run)

    return pipeline_run


def _on_pipeline_status_changed(
    pipeline: Pipeline, pipeline_run: PipelineRun, status: PipelineRunStatus
):
    update_pipeline_run(pipeline_run, utcnow(), status)

    _send_pipeline_event(pipeline, pipeline_run)

    return pipeline_run


def _send_pipeline_event(
    pipeline: Pipeline, pipeline_run: PipelineRun, notify: bool = True
):
    run_payload = dict(
        id=pipeline_run.id,
        status=pipeline_run.status,
        start_time=pipeline_run.start_time.isoformat(),
        duration=pipeline_run.duration,
    )

    emit_coro = sio.emit(
        "run-update",
        dict(
            run=run_payload,
            pipeline=pipeline_run.pipeline_id,
            trigger=pipeline_run.trigger_id,
        ),
    )

    coros = [emit_coro]
    if notify:
        coros.insert(0, notification_manager.notify(pipeline, pipeline_run))

    run_all_coroutines(coros)


async def run(
    pipeline: Pipeline,
    trigger: Optional[Trigger] = None,
    params: Optional[Dict[str, Any]] = None,
    pipeline_run: Optional[PipelineRun] = None,
    task_timings: Optional[Dict[str, Any]] = None,
    sink: Optional["RunSink"] = None,
):
    """
    This is the function that actually runs the pipeline, running all its tasks.

    `pipeline_run` is REQUIRED: it is supplied by the caller (the supervisor in
    production, the test in tests); the caller owns creating the run record and
    setting the initial RUNNING status -- ``run()`` must never create a DB row
    itself. `sink` (default InProcessSink) receives every status change and
    task result.
    """
    from plombery.orchestrator.sinks import InProcessSink
    from plombery.orchestrator import orchestrator

    if sink is None:
        sink = InProcessSink()

    if pipeline_run is None:
        raise TypeError(
            "run() requires a pipeline_run; the caller must create the run "
            "record and set the initial RUNNING status."
        )

    if orchestrator.get_pipeline(pipeline.id) is None:
        return

    pipeline_run.tasks_run = []

    pipeline_token = pipeline_context.set(pipeline)
    run_token = run_context.set(pipeline_run)

    logger = get_logger(stream=sink.log_stream)

    logger.info(
        "正在执行流水线 `%s` 运行 #%d,由触发器 `%s` 触发",
        pipeline.id,
        pipeline_run.id,
        pipeline_run.trigger_id,
    )

    pipeline_params: Optional[BaseModel] = None

    if pipeline.params:
        pipeline_params = (
            trigger.params if trigger else pipeline.params(**(params or {}))
        )
    elif (trigger and trigger.params) or params:
        logger.warning("该流水线不支持输入参数")

    flowing_data = None

    for task in pipeline.tasks:
        # A task-aware adapter over the same per-run logger: it only changes the
        # `task` carried on each LogRecord (read by JsonFormatter), so framework
        # logs about this task ("正在执行任务 …", delay/start-at waits, errors)
        # are tagged with the task id -- otherwise the run-log "任务" column is
        # empty for stages that don't log inside their @task.
        task_logger = logging.LoggerAdapter(
            logger.logger, dict(logger.extra, task=task.id)
        )
        task_logger.info("正在执行任务 %s", task.id)

        gate = (task_timings or {}).get(task.id)
        if gate and gate.enabled:
            # start_at is EXCLUSIVE over delay: if an absolute start time is set,
            # wait until it (delay is ignored); otherwise apply the delay. So a
            # task never runs later than its start_at, and a long delay cannot
            # push execution past the scheduled moment.
            if gate.start_at is not None:
                aware = (
                    gate.start_at
                    if gate.start_at.tzinfo
                    else gate.start_at.replace(tzinfo=timezone.utc)
                )
                wait = (aware - utcnow()).total_seconds()
                if wait > 0:
                    task_logger.info("任务 %s 等待至开始时刻 %s", task.id, aware)
                    await asyncio.sleep(wait)
            elif gate.delay_seconds:
                task_logger.info("任务 %s 延迟 %.1f 秒", task.id, gate.delay_seconds)
                await asyncio.sleep(gate.delay_seconds)

        task_run = TaskRun(task_id=task.id)

        task_start_time = utcnow()

        try:
            flowing_data = await _execute_task(task, flowing_data, pipeline_params)
            task_run.status = PipelineRunStatus.COMPLETED
        except Exception as e:
            if isinstance(e, MemoryError):
                task_logger.error("内存分配失败，请检查运行的内存配额和任务的数据量", exc_info=e)
            else:
                task_logger.error(str(e), exc_info=e)
            flowing_data = None
            task_run.status = PipelineRunStatus.FAILED
        finally:
            task_run.duration = (utcnow() - task_start_time).total_seconds() * 1000

            try:
                task_run.has_output = store_task_output(
                    pipeline_run.id, task.id, flowing_data
                )
            except InvalidDataPath as error:
                task_logger.error("无法存储任务输出,因为路径无效", exc_info=error)

            pipeline_run.tasks_run.append(task_run)
            sink.on_task_result(pipeline, pipeline_run, task_run)

            if task_run.status == PipelineRunStatus.FAILED:
                # A task failed so the entire pipeline failed
                sink.on_status(pipeline, pipeline_run, PipelineRunStatus.FAILED)
                break

    else:
        if pipeline.pipeline_type == PipelineType.SERVICE:
            logger.error("服务入口已返回，工作进程即将退出。请让服务阶段持续在前台运行。")
            sink.on_status(pipeline, pipeline_run, PipelineRunStatus.FAILED)
        else:
            sink.on_status(pipeline, pipeline_run, PipelineRunStatus.COMPLETED)

    pipeline_context.reset(pipeline_token)
    run_context.reset(run_token)
    close_logger(logger)


@dataclass
class TaskFunctionSignature:
    has_positional_args: bool = False
    has_params_arg: bool = False


def check_task_signature(func: Callable) -> TaskFunctionSignature:
    """
    Check if a function signature declares positional args.

    This is meant to be used to check if a task function accepts data inputs from another task.

    The signature of the task run function should be:
    `def task_fn(previous_task_output: Any, params: Model):`

    Where the params argument is the Pipeline input params.
    """

    result = TaskFunctionSignature()

    for name, parameter in inspect.signature(func).parameters.items():
        if (
            parameter.kind == inspect.Parameter.POSITIONAL_ONLY
            or inspect.Parameter.VAR_POSITIONAL
        ) and name != "params":
            result.has_positional_args = True
        elif parameter.VAR_KEYWORD or (parameter.KEYWORD_ONLY and name == "params"):
            result.has_params_arg = True

    return result


async def _execute_task(
    task: Task,
    flowing_data,
    params: Optional[BaseModel] = None,
):
    result = check_task_signature(task.run)

    args = [flowing_data] if result.has_positional_args else []
    kwargs = {"params": params} if params and result.has_params_arg else {}

    result = await task.run(*args, **kwargs)

    return result


def _spawn_worker(pipeline, pipeline_run, params, apply_task_timing):
    """Spawn the plombery.worker subprocess for one run.

    Uses ``subprocess.Popen`` (not ``asyncio.create_subprocess_exec``) so it
    works under ANY event loop. uvicorn runs the server on a
    ``SelectorEventLoop`` on Windows when ``reload``/``workers`` is enabled, and
    that loop doesn't implement subprocess transports (``NotImplementedError``).
    A plain ``Popen`` + a reader thread avoids the dependency entirely; a Popen
    pipe also EOFs naturally when the child exits OR is kill()-ed, so the
    supervisor needs no watchdog."""
    from plombery.config import settings

    cmd = [
        sys.executable,
        "-m",
        "plombery.worker",
        "--pipeline-id",
        pipeline.id,
        "--run-id",
        str(pipeline_run.id),
        "--trigger-id",
        pipeline_run.trigger_id,
        "--params",
        json.dumps(params or {}),
        "--data-path",
        str(settings.data_path.resolve()),
        "--database-url",
        settings.database_url,
    ]
    if apply_task_timing:
        cmd.append("--apply-task-timing")
    else:
        cmd.append("--no-apply-task-timing")
    if pipeline_run.reason:
        cmd.extend(["--reason", pipeline_run.reason])
    if getattr(pipeline_run, "scheduled_for", None) is not None:
        cmd.extend(["--scheduled-for", pipeline_run.scheduled_for.isoformat()])
    memory_budget = resource_guard.memory_budget()
    cmd.extend(["--supervisor-pid", str(os.getpid())])
    return WorkerProcess(
        cmd,
        memory_budget=memory_budget,
        env={
            **os.environ,
            "DATA_PATH": str(settings.data_path.resolve()),
            "DATABASE_URL": settings.database_url,
            "PLOMBERY_RUN_MEMORY_BYTES": str(memory_budget),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )


def _persist_worker_error(pipeline_run, msg: dict, prefix="工作进程启动失败: ") -> None:
    """Persist a worker startup/existential error into the run's logs.jsonl
    and relay it live.

    A worker that dies BEFORE executor.run() (stage import crash, DB open
    failure, ...) reports {type: error, message, traceback}. The worker never
    created the run's log file, and without this the parent's bare FAILED
    transition leaves the run page's log area EMPTY -- the cause was previously
    swallowed here. The record matches JsonFormatter's JSONL shape so the
    frontend renders it like any other ERROR line.
    """
    message = msg.get("message") or "worker exited with an error"
    traceback_text = msg.get("traceback")
    text = f"{message}\n{traceback_text}" if traceback_text else message

    now = utcnow()
    record = {
        "level": "ERROR",
        "message": f"{prefix}{text}",
        "loggerName": "plombery.worker",
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z",
        "pipeline": pipeline_run.pipeline_id,
        "task": None,
    }
    line = json.dumps(record, default=str)
    try:
        logs_file = get_logs_filename(pipeline_run.id)
        logs_file.parent.mkdir(parents=True, exist_ok=True)
        with logs_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:  # noqa: BLE001 - log persistence must never break supervision
        pass
    run_all_coroutines([sio.emit(f"logs.{pipeline_run.id}", line)])


async def _handle_worker_message(pipeline, pipeline_run, msg):
    """Translate one worker protocol message into parent side effects.
    Returns the terminal PipelineRunStatus if this message is terminal, else None."""
    mtype = msg.get("type")

    if mtype == "status":
        status = PipelineRunStatus(msg["status"])
        if status == PipelineRunStatus.RUNNING:
            _on_pipeline_status_changed(pipeline, pipeline_run, status)
        if status in (
            PipelineRunStatus.COMPLETED,
            PipelineRunStatus.FAILED,
            PipelineRunStatus.CANCELLED,
        ):
            return status
        return None

    if mtype == "task_result":
        task_run = TaskRun(
            task_id=msg["task_id"],
            duration=msg.get("duration", 0) or 0,
            has_output=bool(msg.get("has_output", False)),
            status=PipelineRunStatus(msg["status"])
            if msg.get("status")
            else PipelineRunStatus.PENDING,
        )
        pipeline_run.tasks_run.append(task_run)
        # task_result is mid-run progress: only tasks_run is being flushed, the
        # run is still in flight, so persist the status explicitly as RUNNING
        # (no notification for mid-run progress).
        update_pipeline_run(pipeline_run, utcnow(), PipelineRunStatus.RUNNING)
        return None

    if mtype == "log":
        # Apply backpressure to the relay when a worker produces logs quickly.
        try:
            await sio.emit(f"logs.{pipeline_run.id}", msg["line"])
        except Exception:
            logging.getLogger(__name__).debug("Live log delivery failed", exc_info=True)
        return None

    if mtype == "error":
        _persist_worker_error(pipeline_run, msg)
        return PipelineRunStatus.FAILED

    return None


async def execute_pipeline(
    pipeline: Pipeline,
    trigger: Optional[Trigger] = None,
    params: Optional[Dict[str, Any]] = None,
    pipeline_run: Optional[PipelineRun] = None,
    apply_task_timing: bool = True,
):
    """Parent-side supervisor: run ``pipeline`` in an isolated, killable
    subprocess and relay its side effects back to the DB / Socket.IO / notify.

    The scheduler/tombstone/misfire behaviour is unchanged: this is still the
    function APScheduler calls and ``run_pipeline_now`` submits."""
    from plombery.orchestrator import orchestrator as _orchestrator

    if _orchestrator.get_pipeline(pipeline.id) is None:
        return

    if pipeline_run is None:
        with _orchestrator.mutations():
            pipeline = _orchestrator.get_pipeline(pipeline.id)
            if pipeline is None:
                return
            if pipeline.pipeline_type == PipelineType.SERVICE and count_active_runs(pipeline.id):
                return
            if trigger and trigger.params:
                params = trigger.params.model_dump(mode="json")
            pipeline_run = _on_pipeline_start(pipeline, trigger, params)
    else:
        if _orchestrator.is_cancelled(pipeline_run.id):
            _orchestrator.cancelled_runs.discard(pipeline_run.id)
            return
        if pipeline.pipeline_type != PipelineType.SERVICE:
            _on_pipeline_status_changed(pipeline, pipeline_run, PipelineRunStatus.RUNNING)

    try:
        proc = _spawn_worker(pipeline, pipeline_run, params, apply_task_timing)
        _orchestrator.register_running_subprocess(pipeline_run.id, proc)

        # A stop may have arrived in the window between _spawn_worker returning
        # and the registration above (the endpoint's request_stop would have
        # returned False and marked the run cancelled). Kill the proc now so the
        # reader-thread EOF path below finalises CANCELLED.
        if _orchestrator.is_cancelled(pipeline_run.id):
            try:
                proc.kill()
            except ProcessLookupError:
                pass

        # Pump the worker's stdout (JSON-lines protocol) from a background thread
        # into an asyncio.Queue. Popen + a thread (instead of
        # asyncio.create_subprocess_exec) works under any event loop — uvicorn
        # forces a SelectorEventLoop on Windows when reload/workers are enabled,
        # and that loop has no subprocess transport. A Popen pipe EOFs naturally
        # when the child exits OR is kill()-ed, so no watchdog is needed.
        loop = asyncio.get_running_loop()
        out_queue = asyncio.Queue()
        slots = threading.BoundedSemaphore(_LIVE_QUEUE_SIZE)
        pump_closed = threading.Event()

        def _schedule(item):
            try:
                loop.call_soon_threadsafe(out_queue.put_nowait, item)
            except RuntimeError:
                # Loop closed during shutdown — drop the line.
                pass

        def _pump_stdout():
            oversized = False
            try:
                # Bound both pending loop callbacks and buffered live records.
                # Full task logs are written to disk by the worker.
                for raw in iter(lambda: proc.stdout.readline(_LIVE_LINE_LIMIT + 1), ""):
                    if oversized or len(raw) > _LIVE_LINE_LIMIT:
                        oversized = not raw.endswith("\n")
                        continue
                    line = raw.strip()
                    if line:
                        while not slots.acquire(timeout=0.25):
                            if pump_closed.is_set():
                                return
                        _schedule(line)
            finally:
                _schedule(None)  # sentinel: stdout EOF (worker exited or was killed)

        def _drain_stderr():
            # Prevent the worker from blocking on a full stderr pipe.
            try:
                for _raw in iter(lambda: proc.stderr.read(8192), ""):
                    pass
            except Exception:
                pass

        stdout_thread = threading.Thread(target=_pump_stdout, daemon=True)
        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stdout_thread.start()
        stderr_thread.start()

        terminal_status = None
        try:
            while True:
                item = await out_queue.get()
                if item is None:
                    break  # stdout closed -> worker exited or was killed
                slots.release()
                try:
                    msg = json.loads(item)
                except json.JSONDecodeError:
                    continue  # stray non-JSON output (worker redirects task stdout to devnull)
                if not isinstance(msg, dict):
                    continue
                if _orchestrator.is_cancelled(pipeline_run.id):
                    continue
                status = await _handle_worker_message(pipeline, pipeline_run, msg)
                if status is not None:
                    terminal_status = status
                if isinstance(proc, WorkerProcess) and msg.get("type") in ("done", "error"):
                    # The worker keeps its process tree addressable until this
                    # acknowledgement, even if the stage forked and returned.
                    proc.kill()
            # Reap the exited child without blocking the loop.
            try:
                await asyncio.wait_for(
                    loop.run_in_executor(None, proc.wait),
                    timeout=_WORKER_REAP_TIMEOUT,
                )
            except asyncio.TimeoutError:
                pass  # service trees still alive are reaped in finally
        except asyncio.CancelledError:
            if isinstance(proc, WorkerProcess):
                proc.kill()
                await asyncio.to_thread(proc.wait)
                _on_pipeline_status_changed(pipeline, pipeline_run, PipelineRunStatus.CANCELLED)
                _orchestrator.cancelled_runs.discard(pipeline_run.id)
            raise
        finally:
            pump_closed.set()
            if isinstance(proc, WorkerProcess) and proc.poll() is None:
                proc.kill()
                await asyncio.to_thread(proc.wait)
            _orchestrator.unregister_running_subprocess(pipeline_run.id)

        # Killed or crashed before reporting a terminal status.
        if isinstance(proc, WorkerProcess) and proc.resource_failure:
            _persist_worker_error(pipeline_run, {"message": proc.resource_failure}, prefix="")
            _orchestrator.cancelled_runs.discard(pipeline_run.id)
            terminal_status = PipelineRunStatus.FAILED
        elif _orchestrator.is_cancelled(pipeline_run.id):
            _orchestrator.cancelled_runs.discard(pipeline_run.id)
            fresh = get_pipeline_run(pipeline_run.id)
            if fresh is not None and fresh.status == PipelineRunStatus.CANCELLED.value:
                return
            terminal_status = PipelineRunStatus.CANCELLED
        _on_pipeline_status_changed(
            pipeline, pipeline_run, terminal_status or PipelineRunStatus.FAILED
        )
    except Exception as exc:
        # Spawn failed or supervision blew up after RUNNING was committed.
        # Don't leave the run stuck RUNNING. If this was a stop, the watchdog
        # path already finalised CANCELLED; otherwise mark FAILED.
        # The inner finally (which unregisters the subprocess) has already run.
        if not _orchestrator.is_cancelled(pipeline_run.id):
            _persist_worker_error(pipeline_run, {"message": str(exc)})
            _on_pipeline_status_changed(pipeline, pipeline_run, PipelineRunStatus.FAILED)
        raise
