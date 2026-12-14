"""Validate per-task timing gates and load them with orphan filtering."""

import logging
from datetime import datetime
from typing import Optional

from plombery.database import repository
from plombery.pipeline.pipeline import Pipeline

_logger = logging.getLogger(__name__)

MAX_DELAY_SECONDS = 86400  # per-task cap (24h)
MAX_TOTAL_DELAY_SECONDS = 7 * 86400  # whole-pipeline cap (7 days)


class TaskTimingError(ValueError):
    """Raised when task-timing config is invalid (maps to HTTP 422)."""


def validate_task_timing(pipeline: Pipeline, items: list[dict]) -> None:
    task_ids = {t.id for t in pipeline.tasks}

    total_delay = 0.0
    for it in items:
        tid = it.get("task_id")
        if tid not in task_ids:
            raise TaskTimingError(f"未知任务 {tid!r}:不在流水线中")

        # A disabled gate has no runtime effect (the executor skips it), so its
        # values are not validated -- only structural existence is checked above.
        if not it.get("enabled", True):
            continue

        # start_at is EXCLUSIVE over delay (see executor): when start_at is set,
        # the delay never runs, so it must not count toward the caps. A negative
        # delay is always invalid input regardless.
        has_start_at = it.get("start_at") is not None
        delay = it.get("delay_seconds")
        if delay is not None:
            if delay < 0:
                raise TaskTimingError(f"任务 {tid} 的延迟不能为负")
            if not has_start_at:
                if delay > MAX_DELAY_SECONDS:
                    raise TaskTimingError(
                        f"任务 {tid} 的延迟超过上限 {MAX_DELAY_SECONDS} 秒"
                    )
                total_delay += delay
        if has_start_at:
            _ensure_tz_aware(it["start_at"], tid)

    if total_delay > MAX_TOTAL_DELAY_SECONDS:
        raise TaskTimingError(f"所有任务延迟总和超过上限 {MAX_TOTAL_DELAY_SECONDS} 秒")

    _check_start_at_ordering(pipeline, items)


def _ensure_tz_aware(start_at, task_id) -> datetime:
    if isinstance(start_at, datetime):
        dt = start_at
    else:
        try:
            dt = datetime.fromisoformat(str(start_at))
        except (ValueError, TypeError) as e:
            raise TaskTimingError(
                f"任务 {task_id} 的 start_at 无法解析: {start_at!r}"
            ) from e
    if dt.tzinfo is None:
        raise TaskTimingError(f"任务 {task_id} 的 start_at 必须带时区")
    return dt


def _check_start_at_ordering(pipeline: Pipeline, items: list[dict]) -> None:
    """Require every ``start_at`` to be non-decreasing along task order.

    Because ``start_at`` is exclusive over ``delay`` (see executor), a delay on
    an earlier task does NOT push a later task's start_at, so delays play no role
    here. We only require that a later task's absolute start time is not earlier
    than an earlier task's, preserving the intuitive top-to-bottom run order.
    Input here is already tz-aware (validated by the main ``validate_task_timing``
    loop), so plain ``datetime.fromisoformat`` is used.
    """
    by_task = {it["task_id"]: it for it in items}
    last_start_at: Optional[datetime] = None
    for task in pipeline.tasks:
        it = by_task.get(task.id)
        if not it:
            continue
        # Disabled gates have no runtime effect; don't let their (possibly stale)
        # start_at participate in the ordering check.
        if not it.get("enabled", True):
            continue
        start_at = it.get("start_at")
        if start_at is None:
            continue
        if isinstance(start_at, datetime):
            dt = start_at
        else:
            dt = datetime.fromisoformat(str(start_at))
        if last_start_at is not None and dt < last_start_at:
            raise TaskTimingError(
                f"任务的开始时间必须按顺序递增:{task.id} 的 start_at 早于前序任务的 start_at"
            )
        last_start_at = dt


def load_task_timings(pipeline) -> dict:
    """Return {task_id: TaskTiming row} for enabled gates whose task_id still
    exists in the pipeline. Orphan rows (task removed/renamed since the gate was
    set) are logged and dropped as defense-in-depth."""
    rows = repository.list_task_timing(pipeline.id)
    known = {t.id for t in pipeline.tasks}
    result = {}
    for row in rows:
        if not row.enabled:
            continue
        if row.task_id not in known:
            _logger.warning(
                "忽略孤儿任务时间门:流水线 %s 无任务 %s", pipeline.id, row.task_id
            )
            continue
        result[row.task_id] = row
    return result
