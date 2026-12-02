"""
ChildZombieReaper 僵尸子进程回收单元测试

仅 POSIX（且存在 /proc）环境执行；Windows 无僵尸进程概念，整体跳过。
"""

import os
import subprocess
import sys
import time

import pytest

from ErisPulse.CLI.utils.child_reaper import ChildZombieReaper

pytestmark = pytest.mark.skipif(
    os.name != "posix" or not os.path.isdir("/proc"),
    reason="僵尸进程回收仅 POSIX + /proc 环境可验证",
)


def _read_state(pid: int) -> str | None:
    """读取 /proc/<pid>/stat 的进程状态字段；进程不存在返回 None"""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    close = data.rfind(")")
    if close < 0:
        return None
    fields = data[close + 1:].split()
    return fields[0] if fields else None


def _wait_zombie(pid: int, timeout: float = 5.0) -> bool:
    """轮询等待 pid 进入僵尸态"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _read_state(pid) == "Z":
            return True
        time.sleep(0.05)
    return False


class TestChildZombieReaper:
    """ChildZombieReaper 行为契约"""

    def test_scan_once_reaps_exited_child(self) -> None:
        """已退出且无人回收的直接子进程被 scan_once 回收"""
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        assert _wait_zombie(proc.pid), "子进程应先进入僵尸态"

        reaper = ChildZombieReaper()
        reaped = reaper.scan_once()

        assert proc.pid in reaped
        assert _read_state(proc.pid) is None, "回收后 pid 应从进程表消失"

    def test_skip_pid_preserves_exit_code(self) -> None:
        """skip_pid 命中的子进程不被回收，Popen.wait 仍拿到真实退出码"""
        proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(42)"])
        assert _wait_zombie(proc.pid)

        reaper = ChildZombieReaper(skip_pid=lambda: proc.pid)
        reaped = reaper.scan_once()

        assert proc.pid not in reaped
        assert _read_state(proc.pid) == "Z", "跳过的 pid 应保持僵尸态"
        assert proc.wait() == 42

    def test_scan_once_without_zombies_returns_empty(self) -> None:
        """无僵尸直接子进程时返回空列表"""
        reaper = ChildZombieReaper()
        reaper.scan_once()
        assert reaper.scan_once() == []

    def test_start_stop_lifecycle(self) -> None:
        """start/stop 幂等；停止后内部线程置空"""
        reaper = ChildZombieReaper(skip_pid=lambda: None)
        reaper.start()
        reaper.start()
        assert reaper._thread is not None
        reaper.stop()
        reaper.stop()
        assert reaper._thread is None
