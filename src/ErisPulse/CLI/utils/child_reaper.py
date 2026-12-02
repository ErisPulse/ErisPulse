"""
监督进程的子进程僵尸回收器

生态模块可能在框架进程内直接 spawn 子进程（pip / git / 日志管道等）且不
自行回收；子进程退出后成为僵尸进程，长驻部署下持续占用进程表。本回收器
由 ``epsdk run`` 监督进程持有，周期扫描 ``/proc`` 中自身的僵尸直接子进程
并逐个 ``waitpid`` 回收；``skip_pid`` 命中的进程被跳过（监督循环正在
``wait()`` 该进程以获取退出码）。

按 pid 精确回收、不使用 ``waitpid(-1)``，与 ``subprocess.Popen.wait()``
及 asyncio 子进程监视器互不影响；非 POSIX 或无 ``/proc`` 的环境 ``start()``
为空操作。
"""

import os
import threading
from collections.abc import Callable
from pathlib import Path

from ..console import console
from ..constants import CHILD_REAP_SCAN_INTERVAL_SECS
from ..i18n import i18n

__all__ = [
    "ChildZombieReaper",
]


class ChildZombieReaper:
    """
    周期回收僵尸直接子进程的后台守护线程

    :param skip_pid: 返回监督循环正在等待的子进程 pid（或 None）；回收器
        跳过该 pid，避免抢先回收导致退出码丢失
    """

    def __init__(self, skip_pid: Callable[[], int | None] | None = None) -> None:
        self._skip_pid = skip_pid
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """启动回收线程（重复调用幂等；非 POSIX 或无 ``/proc`` 时为空操作）"""
        if self._thread is not None or not self._available():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="child-zombie-reaper", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """停止回收线程（阻塞至线程退出；未启动时为空操作）"""
        if self._thread is None:
            return
        self._stop_event.set()
        self._thread.join()
        self._thread = None

    def scan_once(self) -> list[int]:
        """
        单次扫描并回收当前全部僵尸直接子进程

        :return: 本次回收的子进程 pid 列表（无僵尸时为空列表）
        """
        reaped: list[int] = []
        skip = self._skip_pid() if self._skip_pid is not None else None
        for pid, ppid, state in self._proc_entries():
            if state != "Z" or ppid != os.getpid() or pid == skip:
                continue
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                # 扫描与回收之间该子进程已被其它路径回收
                continue
            reaped.append(pid)
        if reaped:
            console.print(
                "[dim]"
                + i18n.t(
                    "cli.run.zombie_reaped",
                    count=len(reaped),
                    pids=", ".join(str(p) for p in reaped),
                )
                + "[/]"
            )
        return reaped

    @staticmethod
    def _available() -> bool:
        """回收器是否可用（POSIX 且存在 ``/proc``）"""
        return os.name == "posix" and Path("/proc").is_dir()

    @staticmethod
    def _proc_entries() -> list[tuple[int, int, str]]:
        """读取 ``/proc`` 下全部进程的 ``(pid, ppid, state)``；读取失败的条目跳过"""
        entries: list[tuple[int, int, str]] = []
        try:
            proc_dirs = list(Path("/proc").iterdir())
        except OSError:
            return entries
        for proc_dir in proc_dirs:
            if not proc_dir.name.isdigit():
                continue
            try:
                with (proc_dir / "stat").open("rb") as f:
                    data = f.read().decode("utf-8", "replace")
            except OSError:
                continue
            close = data.rfind(")")
            if close < 0:
                continue
            fields = data[close + 1:].split()
            if len(fields) < 2:
                continue
            entries.append((int(proc_dir.name), int(fields[1]), fields[0]))
        return entries

    def _run(self) -> None:
        """回收主循环：按扫描间隔周期执行 :meth:`scan_once`，stop 后退出"""
        while not self._stop_event.wait(CHILD_REAP_SCAN_INTERVAL_SECS):
            self.scan_once()
