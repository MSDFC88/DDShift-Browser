"""No black console window may flash when the console-less background service spawns helpers.

The daemon runs under pythonw.exe (no console). Spawning a console-subsystem program such as
taskkill.exe or powershell.exe without CREATE_NO_WINDOW makes Windows allocate a fresh visible
console for it, which shows up as a black box flashing on screen (e.g. when quitting DD Shift).
"""

import subprocess
import sys
from unittest.mock import Mock

import pytest

from ddshift._platforms import windows as win_mod
from ddshift.services.core import data_move
from ddshift.services.routers import system_settings

CREATE_NO_WINDOW = 0x08000000
WIN_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only subprocess path")


@WIN_ONLY
def test_send_kill_hides_taskkill_console(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(win_mod.subprocess, "run", run)
    win_mod.WindowsPlatform().send_kill(4321)
    cmd = run.call_args.args[0]
    assert cmd == ["taskkill", "/F", "/T", "/PID", "4321"]
    assert run.call_args.kwargs["creationflags"] & CREATE_NO_WINDOW


def test_powershell_command_line_hides_console(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "chrome.exe --type=renderer\r\n", ""))
    monkeypatch.setattr(win_mod.subprocess, "run", run)
    assert win_mod._powershell_command_line(123) == "chrome.exe --type=renderer"
    assert run.call_args.args[0][0] == "powershell"
    assert run.call_args.kwargs["creationflags"] & CREATE_NO_WINDOW


@WIN_ONLY
def test_data_move_wait_for_exit_hides_taskkill_console(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(data_move, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(data_move.subprocess, "run", run)
    data_move.wait_for_exit(4321, 0)
    assert run.call_args.args[0] == ["taskkill", "/PID", "4321", "/F"]
    assert run.call_args.kwargs["creationflags"] & CREATE_NO_WINDOW


@WIN_ONLY
def test_kill_locked_app_processes_hides_powershell_console(monkeypatch, tmp_path):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.delenv("DDSHIFT_MOVE_SKIP_KILL", raising=False)
    monkeypatch.setattr(data_move.subprocess, "run", run)
    data_move.kill_locked_app_processes(tmp_path)
    cmd = run.call_args.args[0]
    assert cmd[0] == "powershell" and "-WindowStyle" in cmd
    assert run.call_args.kwargs["creationflags"] & CREATE_NO_WINDOW


@WIN_ONLY
def test_data_dir_picker_hides_powershell_console(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, r"C:\new-data", ""))
    monkeypatch.setattr(system_settings.subprocess, "run", run)
    result = system_settings.pick_data_dir()
    assert result["data"]["path"] == r"C:\new-data"
    cmd = run.call_args.args[0]
    assert cmd[0] == "powershell" and "-WindowStyle" in cmd
    assert run.call_args.kwargs["creationflags"] & CREATE_NO_WINDOW
