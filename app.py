#!/usr/bin/python3
r"""
Minimal entry point to run PipeTempo from the project root,
without relying on the `examples/` template.

Usage (from the project root):

    python app.py

Then open http://localhost:8000

注意：本入口不再注册任何内置流水线。所有流水线通过 Web UI 的"导入"按钮上传。
"""

import os
import sys
from pathlib import Path

# 让本地的 src/ 布局无需手动 export PYTHONPATH 即可作为 `plombery` 导入。
# 这里既改 sys.path(本进程),也把 PYTHONPATH 写进环境变量 —— uvicorn 的
# --reload 会派生一个全新解释器的 worker 子进程,它继承环境变量而非内存里的
# sys.path,所以必须同时设这两个,子进程才能解析到 `plombery`。
_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
_existing_pp = os.environ.get("PYTHONPATH", "")
if _SRC_DIR not in _existing_pp.split(os.pathsep):
    os.environ["PYTHONPATH"] = _SRC_DIR + (
        os.pathsep + _existing_pp if _existing_pp else ""
    )

from plombery import get_app


if __name__ == "__main__":
    import uvicorn

    # `reload_dirs` points at the local plombery package so editing
    # src/plombery hot-reloads the running app.
    uvicorn.run("plombery:get_app", factory=True, reload=True, reload_dirs="src")
