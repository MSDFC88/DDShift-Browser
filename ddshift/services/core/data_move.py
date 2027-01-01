"""把数据目录搬到新位置。

面板窗口和守护进程正占用数据目录里的文件（浏览器配置、缓存、数据库），
所以真正复制放在一个独立的后台小进程里做：等守护进程退出、结束面板和浏览器窗口后
再复制，复制完写 data-location.txt 指针并重新打开 DD Shift。

只用标准库，可以直接用 `python data_move.py src dst pointer daemon_pid root [relaunch_exe]` 运行。
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# 运行期的临时文件，不用复制
IGNORE_PATTERNS = ("daemon.pid", "*.lock", "manager-port", "manager-version", "lockfile", "Singleton*", "*.tmp")
COPY_ATTEMPTS = 30
COPY_DELAY = 1.0
_WIN_FLAGS = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
# taskkill / powershell 单独用 CREATE_NO_WINDOW：DETACHED_PROCESS 和 CREATE_NO_WINDOW 不能同时给，否则还是会闪黑框
_CREATE_NO_WINDOW = 0x08000000
# 后台搬移进程的 pid：守护进程退出时会清理安装目录下的残留进程，要放过它
_PROTECTED_PIDS: set[int] = set()


def protected_pids() -> set[int]:
    return set(_PROTECTED_PIDS)


def _ignored(name: str) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in IGNORE_PATTERNS)


def copy_data_tree(src: Path, dst: Path, attempts: int = COPY_ATTEMPTS, delay: float = COPY_DELAY, log=None) -> None:
    """把 src 下的所有文件复制到 dst；被短暂占用的文件（PermissionError）等一会儿重试。"""
    src = Path(src)
    dst = Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[Path, Path]] = []
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if not _ignored(d)]
        rel = Path(root).relative_to(src)
        target_dir = dst / rel
        target_dir.mkdir(parents=True, exist_ok=True)
        for name in files:
            if not _ignored(name):
                pending.append((Path(root) / name, target_dir / name))
    last_errors: list[str] = []
    for attempt in range(max(1, attempts)):
        failed: list[tuple[Path, Path]] = []
        last_errors = []
        for source, target in pending:
            try:
                shutil.copy2(source, target)
            except PermissionError as exc:
                failed.append((source, target))
                last_errors.append(f"{source}: {exc}")
            except OSError as exc:
                raise OSError(f"{source}: {exc}") from exc
        if not failed:
            return
        pending = failed
        if log is not None:
            log(f"copy retry {attempt + 1}: {len(failed)} files locked")
        time.sleep(delay)
    raise OSError("以下文件无法复制：" + "; ".join(last_errors[:5]))


def write_pointer(pointer: Path, target: Path) -> None:
    pointer = Path(pointer)
    tmp = pointer.with_name(pointer.name + ".tmp")
    tmp.write_text(str(target), encoding="utf-8")
    os.replace(tmp, pointer)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            if k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == 259  # STILL_ACTIVE
            return False
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_for_exit(pid: int, timeout: float) -> None:
    """等进程自己退出，超时还没退就强制结束。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and _pid_alive(pid):
        time.sleep(0.2)
    if not _pid_alive(pid):
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False,
                           creationflags=_CREATE_NO_WINDOW)
        else:
            os.kill(pid, 9)
    except OSError:
        pass


def kill_locked_app_processes(src: Path, log=None) -> None:
    """结束用 src 作数据目录的 chrome 进程（面板窗口、浏览器窗口），释放文件占用。"""
    if sys.platform != "win32" or os.environ.get("DDSHIFT_MOVE_SKIP_KILL") == "1":
        return
    env = os.environ.copy()
    env["DDSHIFT_MOVE_SRC"] = str(src)
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
        "Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($env:DDSHIFT_MOVE_SRC, "
        "[StringComparison]::OrdinalIgnoreCase) -ge 0 } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                       env=env, capture_output=True, timeout=60, check=False,
                       creationflags=_CREATE_NO_WINDOW)
    except Exception as exc:  # noqa: BLE001
        if log is not None:
            log(f"kill chrome failed: {exc}")


def _relaunch(relaunch_exe: str, root: Path, log) -> None:
    if not relaunch_exe or not Path(relaunch_exe).is_file():
        return
    # 不能把旧数据目录的 DDSHIFT_DATA_DIR 传给启动器，否则它不会读 data-location.txt
    env = {k: v for k, v in os.environ.items() if k != "DDSHIFT_DATA_DIR"}
    try:
        subprocess.Popen([relaunch_exe], cwd=str(root), env=env, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=_WIN_FLAGS if sys.platform == "win32" else 0)
        log("relaunched")
    except OSError as exc:
        log(f"relaunch failed: {exc}")


def run_helper(argv: list[str]) -> int:
    """argv: src dst pointer daemon_pid root [relaunch_exe]"""
    src = Path(argv[0])
    dst = Path(argv[1])
    pointer = Path(argv[2])
    daemon_pid = int(argv[3]) if len(argv) > 3 and argv[3].isdigit() else 0
    root = Path(argv[4]) if len(argv) > 4 else Path(".")
    relaunch_exe = argv[5] if len(argv) > 5 else ""
    log_path = Path(tempfile.gettempdir()) / "ddshift-data-move.log"

    def log(msg: str) -> None:
        try:
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + msg + "\n")
        except OSError:
            pass

    try:
        log_path.write_text("", encoding="utf-8")
    except OSError:
        pass

    ok = False
    try:
        log(f"move start {src} -> {dst}")
        wait_for_exit(daemon_pid, 20.0)
        kill_locked_app_processes(src, log)
        time.sleep(0.5)
        copy_data_tree(src, dst, log=log)
        src_db = src / "ddshift.db"
        if src_db.is_file():
            dst_db = dst / "ddshift.db"
            if not dst_db.is_file() or dst_db.stat().st_size != src_db.stat().st_size:
                raise OSError("数据库没有复制成功")
        write_pointer(pointer, dst)
        log("move ok")
        ok = True
    except Exception as exc:  # noqa: BLE001
        log(f"move failed: {exc}")
    _relaunch(relaunch_exe, root, log)
    return 0 if ok else 1


def schedule_move(src: Path, target: Path, root: Path, daemon_pid: int) -> None:
    """启动独立的后台搬移进程，它会等当前守护进程退出后再动手。"""
    launcher_exe = Path(root) / "DD Shift.exe"
    args = [sys.executable, str(Path(__file__).resolve()), str(src), str(target),
            str(Path(root) / "data-location.txt"), str(daemon_pid), str(root),
            str(launcher_exe) if launcher_exe.is_file() else ""]
    child = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True, creationflags=_WIN_FLAGS if sys.platform == "win32" else 0)
    _PROTECTED_PIDS.add(child.pid)
    return child


if __name__ == "__main__":
    raise SystemExit(run_helper(sys.argv[1:]))
