from plombery.upload_manager import dependencies


def test_extract_imported_modules_simple():
    src = (
        "import os\n"
        "import pymysql\n"
        "from plombery import task\n"
        "from apscheduler.triggers.interval import IntervalTrigger\n"
    )
    assert dependencies.extract_imported_modules(src) == [
        "apscheduler",
        "os",
        "plombery",
        "pymysql",
    ]


def test_extract_takes_top_level_of_dotted_names():
    src = "import sqlalchemy.dialects.mysql\n"
    assert dependencies.extract_imported_modules(src) == ["sqlalchemy"]


def test_extract_ignores_relative_imports():
    src = "from . import helper\nimport sys\n"
    assert dependencies.extract_imported_modules(src) == ["sys"]


def test_find_missing_excludes_stdlib_and_installed():
    missing = dependencies.find_missing(
        ["os", "sys", "plombery", "definitely_not_a_real_module_xyz"]
    )
    assert "definitely_not_a_real_module_xyz" in missing
    assert "os" not in missing
    assert "sys" not in missing
    assert "plombery" not in missing  # installed (editable)


def test_import_to_package_mapping_for_known_mismatches():
    assert dependencies.IMPORT_TO_PACKAGE["PIL"] == "Pillow"
    assert dependencies.IMPORT_TO_PACKAGE["cv2"] == "opencv-python"
    assert dependencies.IMPORT_TO_PACKAGE["yaml"] == "PyYAML"
    assert dependencies.IMPORT_TO_PACKAGE["bs4"] == "beautifulsoup4"


def test_install_missing_maps_names_calls_pip_and_invalidates(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd[-1])  # package name is the last positional arg

        class R:
            returncode = 0
            stderr = ""

        return R()

    invalidated = []
    monkeypatch.setattr(dependencies.subprocess, "run", fake_run)
    monkeypatch.setattr(
        dependencies.importlib, "invalidate_caches", lambda: invalidated.append(True)
    )

    installed = dependencies.install_missing(["pymysql", "PIL"])

    assert installed == ["pymysql", "Pillow"]  # PIL mapped to Pillow
    assert calls == ["pymysql", "Pillow"]
    assert invalidated == [True]


def test_install_missing_skips_failed_installs(monkeypatch):
    def fake_run(cmd, **kwargs):

        class R:
            returncode = 1
            stderr = "no matching distribution"

        return R()

    monkeypatch.setattr(dependencies.subprocess, "run", fake_run)
    monkeypatch.setattr(dependencies.importlib, "invalidate_caches", lambda: None)
    assert dependencies.install_missing(["no_such_pkg_xyz"]) == []


def test_ensure_dependencies_noop_when_nothing_missing(monkeypatch):
    # os/sys are stdlib -> nothing to install, install_missing must not run.
    monkeypatch.setattr(
        dependencies, "install_missing", lambda mods: ["SHOULD_NOT_BE_CALLED"]
    )
    assert dependencies.ensure_dependencies("import os\nimport sys\n") == []


def test_ensure_dependencies_returns_empty_on_syntax_error():
    assert dependencies.ensure_dependencies("def broken(") == []


def test_ensure_dependencies_installs_only_missing(monkeypatch):
    # Only the fake module is missing; os/plombery are present.
    captured = {}

    def fake_install(mods):
        captured["mods"] = mods
        return mods  # pretend success

    monkeypatch.setattr(dependencies, "install_missing", fake_install)
    installed = dependencies.ensure_dependencies(
        "import os\nimport plombery\nimport definitely_not_installed_xyz\n"
    )
    assert captured["mods"] == ["definitely_not_installed_xyz"]
    assert installed == ["definitely_not_installed_xyz"]
