"""Loader for uploaded stage scripts.

A stage script defines exactly ONE ``@task`` and must NOT call
``register_pipeline`` -- the pipeline is assembled by the upload_manager from
many such stages. This module execs a script in an isolated module, captures
its single ``@task`` (rejecting scripts that try to register a pipeline), and
returns the Task. The module is kept in ``sys.modules`` so the task's closure
stays alive for the lifetime of the server.
"""

import ast
import importlib.util
import sys

from plombery.orchestrator import orchestrator
from plombery.pipeline.task import Task


class UploadValidationError(Exception):
    """Raised when an uploaded script fails validation (maps to HTTP 422)."""


def _has_relative_imports(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.level or 0) > 0:
            return True
    return False


def validate_source(source: str) -> None:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise UploadValidationError(f"Invalid Python syntax: {exc.msg}") from exc

    if _has_relative_imports(tree):
        raise UploadValidationError(
            "Relative imports (e.g. 'from . import x') are not allowed in uploaded scripts"
        )


def load_declared_task(source: str, module_name: str) -> Task:
    """Exec ``source`` in a fresh module and return the single ``@task`` it defines.

    Requirements enforced here:
      * the script must not call ``register_pipeline`` (captured by the recorder
        and rejected -- a stage belongs to an externally-assembled pipeline);
      * the script must define exactly one ``@task``.

    On success the module is left in ``sys.modules`` (so the task closure stays
    alive); on any failure it is removed.
    """
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(module_name, loader=None)
    )
    module.__name__ = module_name
    module.__file__ = f"<uploaded:{module_name}>"
    sys.modules[module_name] = module

    with orchestrator.record() as recorded_pipelines:
        try:
            exec(compile(source, module.__file__, "exec"), module.__dict__)
        except SystemExit as exc:
            # The uploaded script called sys.exit() at import time -- usually a
            # missing optional dependency it guards with try/except + sys.exit.
            sys.modules.pop(module_name, None)
            raise UploadValidationError(
                f"The uploaded script called sys.exit({exc.code}) during import "
                "(often a missing dependency or a top-level sys.exit())."
            ) from exc
        except Exception as exc:
            # Any other import-time failure (ModuleNotFoundError, runtime error at
            # module scope, SyntaxError that escaped ast.parse, etc.).
            sys.modules.pop(module_name, None)
            raise UploadValidationError(
                f"The uploaded script failed to import: {exc!r}"
            ) from exc

    if recorded_pipelines:
        sys.modules.pop(module_name, None)
        raise UploadValidationError(
            "A stage script must not call register_pipeline; define exactly one "
            "@task instead. The pipeline is assembled from multiple stages."
        )

    tasks = [v for v in module.__dict__.values() if isinstance(v, Task)]
    if len(tasks) != 1:
        sys.modules.pop(module_name, None)
        raise UploadValidationError(
            f"An uploaded stage script must define exactly 1 @task, got {len(tasks)}"
        )

    return tasks[0]
