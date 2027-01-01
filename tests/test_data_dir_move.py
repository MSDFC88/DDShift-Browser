"""数据目录更改位置：排后台搬移、复制数据、写启动器指针、拒绝非法目标。"""

from __future__ import annotations

import os

import pytest
from fastapi import HTTPException

from ddshift.services.core import config, data_move
from ddshift.services.routers import system_settings as ss


def _old_data(tmp_path):
    old = tmp_path / "olddata"
    (old / "profiles" / "p1").mkdir(parents=True)
    (old / "ddshift.db").write_bytes(b"db")
    (old / "profiles" / "p1" / "Cookies").write_bytes(b"cookie")
    (old / "daemon.pid").write_text("123", encoding="utf-8")
    (old / "run").mkdir()
    (old / "run" / "panel.lock").write_text("lock", encoding="utf-8")
    return old


def test_move_data_dir_schedules_background_move(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", old)
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(ss.launcher, "stop_all_active", lambda **kw: None)
    calls = []
    monkeypatch.setattr(data_move, "schedule_move", lambda src, target, r, pid: calls.append((src, target, r, pid)))
    target = tmp_path / "newdata"

    res = ss.move_data_dir(ss.DataDirTarget(target=str(target)))

    assert res["data"]["data_dir"] == str(target.resolve())
    assert res["data"]["scheduled"] is True
    assert res["data"]["restart_required"] is True
    assert calls == [(old.resolve(), target.resolve(), root, os.getpid())]
    assert target.is_dir()
    assert not (root / "data-location.txt").exists()  # 指针由后台搬移进程在复制成功后写


def test_move_data_dir_rejects_bad_targets(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", old)
    monkeypatch.setattr(config, "ROOT", tmp_path / "app")
    for bad in (str(old), str(old / "inner"), str(tmp_path), "relative\\path", "   "):
        with pytest.raises(HTTPException) as exc:
            ss.move_data_dir(ss.DataDirTarget(target=bad))
        assert exc.value.status_code == 400
    assert not (tmp_path / "app" / "data-location.txt").exists()


def test_move_data_dir_reports_schedule_failure(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", old)
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(ss.launcher, "stop_all_active", lambda **kw: None)

    def _boom(*a, **kw):
        raise OSError("spawn failed")

    monkeypatch.setattr(data_move, "schedule_move", _boom)
    with pytest.raises(HTTPException) as exc:
        ss.move_data_dir(ss.DataDirTarget(target=str(tmp_path / "newdata")))
    assert exc.value.status_code == 500
    assert not (root / "data-location.txt").exists()


def test_copy_data_tree_copies_files_and_skips_transient_ones(tmp_path):
    old = _old_data(tmp_path)
    new = tmp_path / "newdata"

    data_move.copy_data_tree(old, new)

    assert (new / "ddshift.db").read_bytes() == b"db"
    assert (new / "profiles" / "p1" / "Cookies").read_bytes() == b"cookie"
    assert not (new / "daemon.pid").exists()
    assert not (new / "run" / "panel.lock").exists()


def test_copy_data_tree_fails_fast_on_permanent_error(tmp_path):
    old = _old_data(tmp_path)
    new = tmp_path / "newdata"
    new.mkdir()
    (new / "profiles").write_text("not a dir", encoding="utf-8")  # 目标里同名位置被文件占用，不是占用重试类错误

    with pytest.raises(OSError):
        data_move.copy_data_tree(old, new, attempts=3, delay=0)


def test_run_helper_copies_writes_pointer(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    pointer = root / "data-location.txt"
    new = tmp_path / "newdata"
    monkeypatch.setenv("DDSHIFT_MOVE_SKIP_KILL", "1")

    code = data_move.run_helper([str(old), str(new), str(pointer), "0", str(root), ""])

    assert code == 0
    assert pointer.read_text(encoding="utf-8") == str(new)
    assert (new / "ddshift.db").read_bytes() == b"db"
    assert (new / "profiles" / "p1" / "Cookies").read_bytes() == b"cookie"
    assert not (new / "daemon.pid").exists()


def test_run_helper_failure_keeps_pointer_unset(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    pointer = root / "data-location.txt"
    new = tmp_path / "newdata"
    (new / "ddshift.db").mkdir(parents=True)
    monkeypatch.setenv("DDSHIFT_MOVE_SKIP_KILL", "1")
    monkeypatch.setattr(data_move, "COPY_ATTEMPTS", 1)

    code = data_move.run_helper([str(old), str(new), str(pointer), "0", str(root), ""])

    assert code == 1
    assert not pointer.exists()


def test_schedule_move_protects_helper_pid(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    spawned = {}

    class _FakePopen:
        def __init__(self, args, **kwargs):
            self.pid = 42424
            spawned["args"] = list(args)

    monkeypatch.setattr(data_move.subprocess, "Popen", _FakePopen)
    monkeypatch.setattr(data_move, "_PROTECTED_PIDS", set())
    data_move.schedule_move(tmp_path / "old", tmp_path / "new", root, 123)

    assert 42424 in data_move.protected_pids()
    assert spawned["args"][1].endswith("data_move.py")
    assert str(tmp_path / "old") in spawned["args"] and str(tmp_path / "new") in spawned["args"]


def test_migrate_profile_paths_rewrites_old_data_dir(tmp_path, monkeypatch):
    import sqlite3

    from ddshift.services.core.db import migrations

    profiles = tmp_path / "newdata" / "profiles"
    profiles.mkdir(parents=True)
    monkeypatch.setattr(config, "PROFILES_DIR", profiles)
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE profiles (id TEXT PRIMARY KEY, user_data_dir TEXT)")
    conn.execute("INSERT INTO profiles VALUES (?,?)", ("pf_a", r"C:\Old\data\profiles\pf_a"))
    conn.execute("INSERT INTO profiles VALUES (?,?)", ("pf_b", str(profiles / "pf_b")))
    conn.execute("INSERT INTO profiles VALUES (?,?)", ("pf_c", r"D:\custom\pf_c"))

    migrations._migrate_profile_paths(conn)

    rows = dict(conn.execute("SELECT id, user_data_dir FROM profiles"))
    assert rows["pf_a"] == str(profiles / "pf_a")
    assert rows["pf_b"] == str(profiles / "pf_b")
    assert rows["pf_c"] == r"D:\custom\pf_c"
