import argparse
import json
import os
import sys
import threading
from datetime import datetime

from plombery.worker import run_worker


def main() -> None:
    p = argparse.ArgumentParser(prog="plombery.worker")
    p.add_argument("--pipeline-id", required=True)
    p.add_argument("--run-id", type=int, required=True)
    p.add_argument("--trigger-id", required=True)
    p.add_argument("--params", default="{}")
    p.add_argument("--data-path", required=True)
    p.add_argument("--database-url", required=True)
    p.add_argument("--reason", default="api")
    p.add_argument("--scheduled-for", type=datetime.fromisoformat)
    p.add_argument("--supervisor-pid", "--service-supervisor", type=int)
    p.add_argument(
        "--apply-task-timing", dest="apply_task_timing", action="store_true"
    )
    p.add_argument(
        "--no-apply-task-timing", dest="apply_task_timing", action="store_false"
    )
    p.set_defaults(apply_task_timing=True)
    args = p.parse_args()

    if args.supervisor_pid:
        from plombery.orchestrator.service_process import watch_supervisor
        watch_supervisor(args.supervisor_pid)

    if "PLOMBERY_RUN_MEMORY_BYTES" in os.environ:
        from plombery.worker.limits import apply_worker_limits

        try:
            # Keep the Windows job handle alive until the worker exits.
            _job = apply_worker_limits(int(os.environ["PLOMBERY_RUN_MEMORY_BYTES"]))
        except Exception as exc:
            print(json.dumps({"type": "error", "message": f"无法设置工作进程资源限制：{exc}"}), flush=True)
            sys.exit(1)

    rc = run_worker(
        pipeline_id=args.pipeline_id,
        run_id=args.run_id,
        trigger_id=args.trigger_id,
        params=json.loads(args.params) if args.params else None,
        data_path=args.data_path,
        database_url=args.database_url,
        reason=args.reason,
        scheduled_for=args.scheduled_for,
        apply_task_timing=args.apply_task_timing,
    )
    if args.supervisor_pid:
        # The terminal protocol message asks the supervisor to reap the whole
        # tree while its root still exists (also covers an early stage return).
        threading.Event().wait()
    sys.exit(rc)


if __name__ == "__main__":
    main()
