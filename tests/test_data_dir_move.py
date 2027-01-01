"""数据目录更改位置：复制数据、写启动器指针、拒绝非法目标。"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from ddshift.services.core import config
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


def test_move_data_dir_copies_and_writes_pointer(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", old)
    monkeypatch.setattr(config, "ROOT", root)
    target = tmp_path / "newdata"

    res = ss.move_data_dir(ss.DataDirTarget(target=str(target)))

    assert res["data"]["data_dir"] == str(target.resolve())
    assert res["data"]["restart_required"] is True
    assert (target / "ddshift.db").read_bytes() == b"db"
    assert (target / "profiles" / "p1" / "Cookies").read_bytes() == b"cookie"
    assert not (target / "daemon.pid").exists()
    assert not (target / "run" / "panel.lock").exists()
    assert (root / "data-location.txt").read_text(encoding="utf-8") == str(target.resolve())


def test_move_data_dir_rejects_bad_targets(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", old)
    monkeypatch.setattr(config, "ROOT", tmp_path / "app")
    for bad in (str(old), str(old / "inner"), str(tmp_path), "relative\\path", "   "):
        with pytest.raises(HTTPException) as exc:
            ss.move_data_dir(ss.DataDirTarget(target=bad))
        assert exc.value.status_code == 400
    assert not (tmp_path / "app" / "data-location.txt").exists()


def test_move_data_dir_failure_keeps_pointer_unset(tmp_path, monkeypatch):
    old = _old_data(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", old)
    monkeypatch.setattr(config, "ROOT", root)
    target = tmp_path / "newdata"
    target.mkdir()
    (target / "ddshift.db").mkdir()  # 目标里同名位置被目录占用，复制会失败

    with pytest.raises(HTTPException) as exc:
        ss.move_data_dir(ss.DataDirTarget(target=str(target)))

    assert exc.value.status_code == 500
    assert not (root / "data-location.txt").exists()
