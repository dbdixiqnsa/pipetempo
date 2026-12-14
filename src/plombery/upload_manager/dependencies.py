"""Auto-install missing third-party dependencies for uploaded pipeline scripts.

When a user uploads a script whose imports aren't installed in the running
environment, the dry-run exec would fail (often the script itself swallows the
ModuleNotFoundError and calls sys.exit, so a naive "install on error + retry"
can't see what's missing). Instead, AST-scan the script's imports up front,
install any missing packages via pip, invalidate the import caches, then
proceed with the dry-run exec.

Runs on every upload. The deployment is single-user localhost where arbitrary
code execution in-process is already an accepted property of the upload feature,
so installing the script's own dependencies is in scope. Installed packages
persist in the environment, so they survive restarts.
"""

import ast
import importlib
import importlib.util
import logging
import subprocess
import sys
from typing import List

logger = logging.getLogger(__name__)

# Map import names to their pip package names for common mismatches
# (the import identifier differs from the distribution name).
IMPORT_TO_PACKAGE = {
    "PIL": "Pillow",
    "cv2": "opencv-python",
    "yaml": "PyYAML",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
    "skimage": "scikit-image",
    "jwt": "PyJWT",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "attr": "attrs",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "serial": "pyserial",
    "usb": "pyusb",
    "magic": "python-magic",
    "fitz": "PyMuPDF",
    "win32com": "pywin32",
    "OpenSSL": "pyOpenSSL",
    "Crypto": "pycryptodome",
    "jose": "python-jose",
}


def extract_imported_modules(source: str) -> List[str]:
    """Return the sorted top-level module names imported by the source.

    Covers `import X` / `import X.Y` and absolute `from X import Y` /
    `from X.Y import Z`. Relative imports (level > 0) are excluded -- they are
    already rejected by validate_source.
    """
    tree = ast.parse(source)
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif (
            isinstance(node, ast.ImportFrom) and (node.level or 0) == 0 and node.module
        ):
            modules.add(node.module.split(".")[0])
    return sorted(modules)


def find_missing(modules: List[str]) -> List[str]:
    """Return the subset of module names not importable in this environment."""
    missing = []
    for module in modules:
        try:
            if importlib.util.find_spec(module) is None:
                missing.append(module)
        except (ModuleNotFoundError, ValueError):
            missing.append(module)
    return missing


def install_missing(modules: List[str]) -> List[str]:
    """pip-install each missing module's package; return the packages installed."""
    installed = []
    for module in modules:
        package = IMPORT_TO_PACKAGE.get(module, module)
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--no-input",
                    package,
                ],
                capture_output=True,
                text=True,
                timeout=300,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
            logger.warning("pip install %s (%s) failed: %r", module, package, exc)
            continue
        if result.returncode == 0:
            installed.append(package)
        else:
            logger.warning(
                "pip install %s (%s) failed (rc=%d): %s",
                module,
                package,
                result.returncode,
                (result.stderr or "")[-400:],
            )
    # The running process caches sys.path lookups; invalidate so the freshly
    # installed packages are discoverable by the subsequent exec.
    importlib.invalidate_caches()
    return installed


def ensure_dependencies(source: str) -> List[str]:
    """Install any missing third-party imports referenced by the source.

    Stdlib and already-installed modules are skipped. Returns the list of pip
    packages installed (empty if none were missing). A syntax error in the
    source yields an empty list -- validate_source reports it cleanly.
    """
    try:
        modules = extract_imported_modules(source)
    except SyntaxError:
        return []
    missing = find_missing(modules)
    if not missing:
        return []
    logger.info(
        "Auto-installing missing dependencies for uploaded pipeline: %s", missing
    )
    installed = install_missing(missing)
    if installed:
        logger.info("Installed dependencies: %s", installed)
    still_missing = find_missing(missing)
    if still_missing:
        logger.warning("Could not install (import will likely fail): %s", still_missing)
    return installed
