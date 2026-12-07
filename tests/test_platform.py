"""The macOS gate must refuse this host unless a test patches it."""

from __future__ import annotations

import platform

import pytest

from tidy.cli import main
from tidy.platform_gate import is_supported_macos, macos_product_version, require_macos_13


def test_unpatched_gate_refuses_non_macos(capsys):
    if platform.system() == "Darwin" and is_supported_macos():
        pytest.skip("this host is macOS 13 or later")
    assert macos_product_version() is None or not is_supported_macos()
    with pytest.raises(SystemExit) as caught:
        require_macos_13()
    assert caught.value.code == 1
    error = capsys.readouterr().err
    assert "macOS 13" in error
    assert "No files were scanned or changed." in error


def test_unpatched_main_does_not_dispatch(monkeypatch):
    if is_supported_macos():
        pytest.skip("this host is macOS 13 or later")

    def explode(*_args, **_kwargs):
        raise AssertionError("tidy continued past the platform gate")

    monkeypatch.setattr("tidy.cli.app", explode)
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 1


def test_linux_version_check_does_not_shell_out(monkeypatch):
    if platform.system() == "Darwin":
        pytest.skip("sw_vers is a macOS fallback")

    def explode(*_args, **_kwargs):
        raise AssertionError("version check should not spawn a process off macOS")

    monkeypatch.setattr("tidy.platform_gate.subprocess.run", explode)
    assert macos_product_version() is None
    assert is_supported_macos() is False


@pytest.mark.parametrize(
    ("version", "supported"),
    [
        ("13.0", True),
        ("13.6.7", True),
        ("14.2.1", True),
        ("15", True),
        ("12.7.6", False),
        ("10.15.7", False),
    ],
)
def test_version_threshold(monkeypatch, version, supported):
    monkeypatch.setattr("tidy.platform_gate.macos_product_version", lambda: version)
    assert is_supported_macos() is supported
    if supported:
        require_macos_13()
    else:
        with pytest.raises(SystemExit):
            require_macos_13()


def test_missing_version_is_unsupported(monkeypatch):
    monkeypatch.setattr("tidy.platform_gate.macos_product_version", lambda: None)
    assert is_supported_macos() is False
    with pytest.raises(SystemExit):
        require_macos_13()
