from __future__ import annotations

import importlib.metadata
import sys

import pytest

import build_windows


@pytest.fixture
def version_inputs(tmp_path, monkeypatch):
    for attribute, relative_path in (
        ("ENTRY_POINT", "main.py"),
        ("ICON", "resources/icons/sam.ico"),
        ("VERSION_FILE", "version_info.txt"),
        ("INNO_SCRIPT", "SAM Preparation.iss"),
        ("REQUIREMENTS", "requirements.txt"),
        ("PORTABLE_LAUNCHER_SOURCE", "installer/Launch-Portable.bat"),
        ("PORTABLE_README_SOURCE", "installer/PORTABLE_README.ar.txt"),
    ):
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder", encoding="utf-8")
        monkeypatch.setattr(build_windows, attribute, path)

    resources = tmp_path / "resources"
    for relative_path in ("images/sam_splash.png", "audio/splash.wav"):
        path = resources / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder", encoding="utf-8")
    monkeypatch.setattr(build_windows, "RESOURCES", resources)
    return build_windows.VERSION_FILE


@pytest.mark.parametrize("quote", ["'", '"'])
def test_validate_inputs_accepts_string_struct_versions(version_inputs, quote):
    version_inputs.write_text(
        "VSVersionInfo(kids=[StringFileInfo([StringTable("
        f"{quote}040904B0{quote}, ["
        f"StringStruct({quote}FileVersion{quote}, {quote}1.0.0.0{quote}),"
        f"StringStruct({quote}ProductVersion{quote}, {quote}1.0.0.0{quote})"
        "])])])",
        encoding="utf-8",
    )

    build_windows.validate_inputs()


@pytest.mark.parametrize("field", ["FileVersion", "ProductVersion"])
def test_validate_inputs_rejects_wrong_string_struct_version(version_inputs, field):
    content = (
        "VSVersionInfo(kids=[StringFileInfo([StringTable('040904B0', ["
        "StringStruct('FileVersion', '1.0.0.0'),"
        "StringStruct('ProductVersion', '1.0.0.0')"
        "])])])"
    )
    content = content.replace(
        f"StringStruct('{field}', '1.0.0.0')",
        f"StringStruct('{field}', '9.9.9.9')",
    )
    version_inputs.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=field):
        build_windows.validate_inputs()


@pytest.fixture
def dependency_setup(tmp_path, monkeypatch):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("reportlab>=4.4,<5\n", encoding="utf-8")
    installed_versions = {"reportlab": "4.4.0"}
    monkeypatch.setattr(build_windows, "REQUIREMENTS", requirements)
    monkeypatch.setattr(build_windows, "REQUIRED_MODULES", ("reportlab",))
    monkeypatch.setattr(build_windows.importlib.util, "find_spec", lambda module: object())
    monkeypatch.setattr(
        importlib.metadata,
        "version",
        lambda distribution: installed_versions[distribution],
    )
    return requirements, installed_versions


@pytest.fixture
def pip_calls(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))

    monkeypatch.setattr(build_windows.subprocess, "run", fake_run)
    return calls


@pytest.mark.parametrize("installed_version", ["4.3.1", "5.0.0"])
def test_skip_install_rejects_version_outside_specifier(
    dependency_setup, pip_calls, installed_version
):
    _, installed_versions = dependency_setup
    installed_versions["reportlab"] = installed_version

    with pytest.raises(RuntimeError) as error:
        build_windows.ensure_dependencies(skip_install=True)

    message = str(error.value)
    assert "reportlab" in message
    assert installed_version in message
    assert ">=4.4" in message
    assert "<5" in message
    assert pip_calls == []


def test_satisfying_version_passes_without_installing(dependency_setup, pip_calls, capsys):
    build_windows.ensure_dependencies(skip_install=True)

    assert "Build dependencies are available." in capsys.readouterr().out
    assert pip_calls == []


def test_version_mismatch_installs_requirements_when_allowed(
    dependency_setup, pip_calls
):
    requirements, installed_versions = dependency_setup
    installed_versions["reportlab"] = "4.3.1"

    build_windows.ensure_dependencies(skip_install=False)

    assert pip_calls == [
        (
            [sys.executable, "-m", "pip", "install", "-r", str(requirements)],
            {"cwd": build_windows.ROOT, "check": True},
        )
    ]


def test_skip_install_preserves_missing_module_error(
    dependency_setup, pip_calls, monkeypatch
):
    monkeypatch.setattr(build_windows.importlib.util, "find_spec", lambda module: None)

    with pytest.raises(RuntimeError, match="Missing build dependencies: reportlab"):
        build_windows.ensure_dependencies(skip_install=True)

    assert pip_calls == []


def test_missing_module_installs_requirements_when_allowed(
    dependency_setup, pip_calls, monkeypatch
):
    requirements, _ = dependency_setup
    monkeypatch.setattr(build_windows.importlib.util, "find_spec", lambda module: None)

    build_windows.ensure_dependencies(skip_install=False)

    assert pip_calls == [
        (
            [sys.executable, "-m", "pip", "install", "-r", str(requirements)],
            {"cwd": build_windows.ROOT, "check": True},
        )
    ]
