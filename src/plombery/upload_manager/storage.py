"""On-disk storage for uploaded stage scripts.

Each UI-created pipeline owns a directory ``uploaded_pipelines/<pipeline_id>/``
holding its stage files. The old flat ``uploaded_pipelines/<id>.py`` layout and
JSON manifest are gone -- pipeline/stage metadata now lives in the DB
(``pipeline_definitions`` / ``pipeline_stages``)."""

import os
import re
import shutil
from pathlib import Path

from plombery.config import settings
from plombery.exceptions import InvalidDataPath

_UPLOAD_DIR_NAME = "uploaded_pipelines"

# Characters allowed in pipeline/trigger ids. The ': ' substring is forbidden
# because get_job_id uses it as a separator (pipeline/_utils.py).
_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")

# Resolved once at import, mirroring data_storage._base_data_path.
_upload_base = (settings.data_path / _UPLOAD_DIR_NAME).absolute()


def is_valid_id(value: str) -> bool:
    return bool(value) and bool(_ID_PATTERN.match(value)) and ": " not in value


def upload_base() -> Path:
    _upload_base.mkdir(parents=True, exist_ok=True)
    return _upload_base


def _assert_within_upload_base(path: Path) -> None:
    try:
        # Resolve both sides so Windows 8.3 short-name vs long-name forms of the
        # same directory compare equal.
        path.resolve().relative_to(_upload_base.resolve())
    except ValueError:
        raise InvalidDataPath(path)


def pipeline_dir(pipeline_id: str) -> Path:
    path = _upload_base / pipeline_id
    _assert_within_upload_base(path)
    return path


def stage_file_path(pipeline_id: str, stored_filename: str) -> Path:
    path = pipeline_dir(pipeline_id) / stored_filename
    _assert_within_upload_base(path)
    return path


def store_stage_file(pipeline_id: str, stored_filename: str, source: str) -> Path:
    path = stage_file_path(pipeline_id, stored_filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(source, encoding="utf-8")
    os.replace(tmp, path)  # atomic on POSIX and Windows
    return path


def delete_stage_file(pipeline_id: str, stored_filename: str) -> None:
    path = stage_file_path(pipeline_id, stored_filename)
    if path.exists():
        path.unlink()


def delete_pipeline_dir(pipeline_id: str) -> None:
    directory = pipeline_dir(pipeline_id)
    if directory.exists():
        shutil.rmtree(directory)
