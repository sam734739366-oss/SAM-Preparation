"""Build, validate, and package SAM Preparation for 64-bit Windows.

The application is built as a windowed one-folder PyInstaller distribution.
Runtime data is directed to %LOCALAPPDATA%\\SAM Preparation by a PyInstaller
runtime hook and is never copied into the distribution or installer.

Examples:
    python build_windows.py --help
    python build_windows.py --skip-install
    python build_windows.py --clean
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent
RESOURCES = ROOT / "resources"
ICON = RESOURCES / "icons" / "sam.ico"
ENTRY_POINT = ROOT / "main.py"
VERSION_FILE = ROOT / "version_info.txt"
INNO_SCRIPT = ROOT / "SAM Preparation.iss"
REQUIREMENTS = ROOT / "requirements.txt"
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"
APP_DIR = DIST_DIR / "SAM Preparation"
OUTPUT_DIR = ROOT / "installer" / "Output"
PORTABLE_ZIP = OUTPUT_DIR / "SAM-Preparation-Portable.zip"
INSTALLER_EXE = OUTPUT_DIR / "SAM-Preparation-Setup.exe"
PORTABLE_LAUNCHER_SOURCE = ROOT / "installer" / "Launch-Portable.bat"
PORTABLE_README_SOURCE = ROOT / "installer" / "PORTABLE_README.ar.txt"
EXECUTABLE_NAME = "SAM Preparation.exe"
APP_VERSION = "1.0.0"
REQUIRED_MODULES = (
    "PIL", "PyInstaller", "PySide6", "openpyxl", "reportlab",
    "arabic_reshaper", "bidi",
)
DATA_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm"}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the SAM Preparation Windows app, portable ZIP, and Inno Setup installer."
    )
    parser.add_argument(
        "--clean", action="store_true",
        help="remove only this project's generated build/dist/package outputs before building",
    )
    parser.add_argument(
        "--skip-install", action="store_true",
        help="do not install requirements; fail clearly if a build dependency is missing",
    )
    return parser.parse_args()


def clean_outputs() -> None:
    """Remove generated artifacts only; never touch source or user data."""
    for path in (BUILD_DIR, APP_DIR):
        if path.is_symlink():
            raise RuntimeError(f"Refusing to clean a symbolic link: {path}")
        if path.exists():
            shutil.rmtree(path)
    for path in (PORTABLE_ZIP, INSTALLER_EXE):
        if path.is_symlink():
            raise RuntimeError(f"Refusing to clean a symbolic link: {path}")
        if path.exists():
            path.unlink()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print("Cleaned generated build, distribution, and SAM Preparation package outputs.")


def validate_inputs() -> None:
    for path, label in (
        (ENTRY_POINT, "application entry point"),
        (ICON, "Windows icon"),
        (VERSION_FILE, "version metadata"),
        (INNO_SCRIPT, "Inno Setup script"),
        (REQUIREMENTS, "requirements file"),
        (PORTABLE_LAUNCHER_SOURCE, "portable launcher"),
        (PORTABLE_README_SOURCE, "portable Arabic readme"),
    ):
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing or empty {label}: {path}")
    version_text = VERSION_FILE.read_text(encoding="utf-8")
    for field in ("FileVersion", "ProductVersion"):
        pattern = (
            rf"\bStringStruct\s*\(\s*(['\"]){field}\1\s*,\s*"
            rf"(['\"]){re.escape(APP_VERSION)}\.0\2\s*\)"
        )
        if re.search(pattern, version_text) is None:
            raise ValueError(
                f"version_info.txt must contain StringStruct({field!r}, {APP_VERSION + '.0'!r})"
            )
    if not (RESOURCES / "images" / "sam_splash.png").is_file():
        raise FileNotFoundError("Missing splash image")
    if not (RESOURCES / "audio" / "splash.wav").is_file():
        raise FileNotFoundError("Missing splash audio")


def find_incompatible_requirements() -> list[str]:
    incompatible = []
    for raw_line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        installed_version = importlib.metadata.version(requirement.name)
        if installed_version not in requirement.specifier:
            incompatible.append(
                f"{requirement.name} {installed_version} (requires {requirement.specifier})"
            )
    return incompatible


def ensure_dependencies(skip_install: bool) -> None:
    missing = [module for module in REQUIRED_MODULES if importlib.util.find_spec(module) is None]
    if missing:
        if skip_install:
            raise RuntimeError(
                "Missing build dependencies: " + ", ".join(missing)
                + ". Install requirements.txt or rerun without --skip-install."
            )
        print("Installing requirements: " + ", ".join(missing))
    else:
        incompatible = find_incompatible_requirements()
        if not incompatible:
            print("Build dependencies are available.")
            return
        if skip_install:
            raise RuntimeError(
                "Incompatible build dependencies: " + "; ".join(incompatible)
                + ". Install requirements.txt or rerun without --skip-install."
            )
        print("Installing requirements: " + "; ".join(incompatible))
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS)],
        cwd=ROOT,
        check=True,
    )


def validate_resources() -> None:
    subprocess.run(
        [sys.executable, str(RESOURCES / "generate_assets.py"), "--check"],
        cwd=ROOT,
        check=True,
    )


def write_runtime_hook() -> Path:
    """Set a stable per-user data location before the application starts."""
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    hook = BUILD_DIR / "sam_runtime_data_hook.py"
    hook.write_text(
        "# Generated by build_windows.py. Keep writable data outside the executable.\n"
        "import os\n"
        "from pathlib import Path\n"
        "\n"
        "if not os.environ.get('SAM_DATA_DIR'):\n"
        "    base = os.environ.get('LOCALAPPDATA') or os.environ.get('USERPROFILE')\n"
        "    if not base:\n"
        "        base = str(Path.home() / 'AppData' / 'Local')\n"
        "    os.environ['SAM_DATA_DIR'] = str(Path(base) / 'SAM Preparation')\n",
        encoding="utf-8",
    )
    return hook


def run_pyinstaller(clean: bool) -> None:
    hook = write_runtime_hook()
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--windowed",
        "--onedir",
        "--name", "SAM Preparation",
        "--icon", str(ICON),
        "--version-file", str(VERSION_FILE),
        "--add-data", f"{RESOURCES};resources",
        "--runtime-hook", str(hook),
        "--collect-submodules", "sam_core",
        "--collect-submodules", "sam_ui",
        "--paths", str(ROOT),
        "--paths", str(ROOT / "sam_core"),
        "--distpath", str(DIST_DIR),
        "--workpath", str(BUILD_DIR / "SAM Preparation"),
        "--specpath", str(BUILD_DIR),
    ]
    if clean:
        command.append("--clean")
    command.append(str(ENTRY_POINT))
    print("Running PyInstaller:")
    print(" ".join(f'"{part}"' if " " in part else part for part in command))
    subprocess.run(command, cwd=ROOT, check=True)
    executable = APP_DIR / EXECUTABLE_NAME
    if not executable.is_file() or executable.stat().st_size == 0:
        raise RuntimeError(f"PyInstaller did not create the expected executable: {executable}")
    internal = APP_DIR / "_internal"
    if not internal.is_dir():
        raise RuntimeError("PyInstaller one-folder output is missing its _internal directory")


def verify_distribution() -> None:
    leaked_data = [
        path for path in APP_DIR.rglob("*")
        if path.is_file() and (path.suffix.lower() in DATA_SUFFIXES or path.name.endswith("-journal"))
    ]
    if leaked_data:
        raise RuntimeError("Runtime database files must not be bundled: " + ", ".join(map(str, leaked_data)))
    for required in (
        EXECUTABLE_NAME,
        "_internal/resources/images/sam_logo.svg",
        "_internal/resources/icons/sam.ico",
        "_internal/resources/audio/splash.wav",
        "_internal/resources/fonts/Cairo.ttf",
        "_internal/resources/fonts/OFL.txt",
    ):
        path = APP_DIR / required
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Packaged application is missing: {path}")
    print("Verified one-folder output, embedded resources, and absence of runtime databases.")


def create_portable_zip() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    launcher = APP_DIR / PORTABLE_LAUNCHER_SOURCE.name
    shutil.copy2(PORTABLE_LAUNCHER_SOURCE, launcher)
    shutil.copy2(PORTABLE_README_SOURCE, APP_DIR / PORTABLE_README_SOURCE.name)
    temporary = PORTABLE_ZIP.with_suffix(".zip.tmp")
    if temporary.exists():
        temporary.unlink()
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(APP_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, (Path(APP_DIR.name) / path.relative_to(APP_DIR)).as_posix())
    temporary.replace(PORTABLE_ZIP)
    with zipfile.ZipFile(PORTABLE_ZIP) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise RuntimeError(f"Portable ZIP checksum failure: {bad}")
        names = set(archive.namelist())
        expected = f"{APP_DIR.name}/{EXECUTABLE_NAME}"
        portable_files = (
            f"{APP_DIR.name}/{PORTABLE_LAUNCHER_SOURCE.name}",
            f"{APP_DIR.name}/{PORTABLE_README_SOURCE.name}",
        )
        if expected not in names or any(name not in names for name in portable_files):
            raise RuntimeError("Portable ZIP does not contain the executable, launcher, and Arabic readme")
    print(f"Portable ZIP created and verified: {PORTABLE_ZIP}")


def find_inno_compiler() -> Path | None:
    for executable in ("ISCC.exe", "ISCC.com"):
        found = shutil.which(executable)
        if found:
            return Path(found)
    candidates = (
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    )
    return next((path for path in candidates if path.is_file()), None)


def create_installer() -> bool:
    compiler = find_inno_compiler()
    if compiler is None:
        print(
            "LIMITATION: Inno Setup compiler (ISCC.exe/ISCC.com) was not found in PATH or "
            "common installation paths. No installer was fabricated. The verified portable ZIP "
            f"and {INNO_SCRIPT.name} are ready; install Inno Setup 6 and rerun this build."
        )
        return False
    command = [
        str(compiler),
        f"/O{OUTPUT_DIR}",
        "/FSAM-Preparation-Setup",
        str(INNO_SCRIPT),
    ]
    print("Running Inno Setup compiler: " + " ".join(f'"{part}"' for part in command))
    subprocess.run(command, cwd=ROOT, check=True)
    if not INSTALLER_EXE.is_file() or INSTALLER_EXE.stat().st_size == 0:
        raise RuntimeError(f"Inno Setup did not create the expected installer: {INSTALLER_EXE}")
    print(f"Installer created: {INSTALLER_EXE}")
    return True


def main() -> int:
    arguments = parse_arguments()
    try:
        if arguments.clean:
            clean_outputs()
        validate_inputs()
        ensure_dependencies(arguments.skip_install)
        validate_resources()
        run_pyinstaller(arguments.clean)
        verify_distribution()
        create_portable_zip()
        installer_created = create_installer()
        data_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SAM Preparation"
        print(f"User data location (not bundled): {data_dir}")
        print(f"Application build and portable ZIP completed for version {APP_VERSION}.")
        if not installer_created:
            print("Build exit code 2: application/ZIP succeeded, installer compiler unavailable.")
            return 2
        print("Windows application, portable ZIP, and installer completed.")
        return 0
    except (FileNotFoundError, RuntimeError, ValueError, subprocess.CalledProcessError, OSError) as error:
        print(f"BUILD FAILED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
