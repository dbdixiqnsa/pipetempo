"""Sample stage-script source strings for tests.

In the new model a stage script defines exactly ONE ``@task`` and must NOT call
``register_pipeline`` (the pipeline is assembled by the UI/upload_manager from
many such stages). These fixtures mirror that convention.
"""

# A valid stage: exactly one @task, no register_pipeline.
VALID_STAGE = """
from plombery import task


@task
async def hello():
    return {"msg": "hi"}
"""

# A stage whose @task takes a positional arg -> previous stage's output flows in.
TASK_WITH_INPUT = """
from plombery import task


@task
async def echo(prev):
    return {"got": prev}
"""

# A synchronous @task (run in a worker thread by the executor).
SYNC_TASK = """
from plombery import task


@task
def sync_task():
    return {"ok": True}
"""

# No @task at all -> a stage must define exactly one.
NO_TASK_SOURCE = """
x = 1
"""

# Two @task in one file -> a stage must define exactly one.
TWO_TASKS_SOURCE = """
from plombery import task


@task
async def a():
    pass


@task
async def b():
    pass
"""

# Uses register_pipeline -> forbidden in a stage script.
REGISTER_PIPELINE_SOURCE = """
from plombery import task, register_pipeline


@task
async def hello():
    return {"msg": "hi"}


register_pipeline(id="hello_pl", tasks=[hello])
"""

RELATIVE_IMPORT_SOURCE = """
from . import helper
"""

SYNTAX_ERROR_SOURCE = """
def broken(
"""

# A stage that calls sys.exit() at import time (e.g. a missing optional dep it
# guards with try/except). Uses a name that can never be a real package so the
# sys.exit path fires deterministically regardless of what is installed.
SYS_EXIT_SOURCE = """
import sys
from plombery import task

try:
    import definitely_not_installed_module_xyz  # noqa: F401
except ModuleNotFoundError:
    print("Error: definitely_not_installed_module_xyz is required.")
    sys.exit(1)


@task
async def uses_x():
    return {"ok": True}
"""

# A stage that fails to import an uninstalled module at module scope.
IMPORT_FAIL_SOURCE = """
from plombery import task
import definitely_not_installed_module_xyz


@task
async def x():
    pass
"""

# Poison stage: blocks at import time so reload must time out and quarantine.
HANG_SOURCE = """
import time
from plombery import task

# Poison file: blocks at import time so reload must time out and quarantine.
time.sleep(30)


@task
async def hang():
    pass
"""
