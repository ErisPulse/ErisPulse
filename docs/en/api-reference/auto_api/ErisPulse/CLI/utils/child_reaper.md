# `ErisPulse.CLI.utils.child_reaper` 模块

---

## 模块概述


监督进程的子进程僵尸回收器

生态模块可能在框架进程内直接 spawn 子进程（pip / git / 日志管道等）且不
自行回收；子进程退出后成为僵尸进程，长驻部署下持续占用进程表。本回收器
由 ``epsdk run`` 监督进程持有，周期扫描 ``/proc`` 中自身的僵尸直接子进程
并逐个 ``waitpid`` 回收；``skip_pid`` 命中的进程被跳过（监督循环正在
``wait()`` 该进程以获取退出码）。

按 pid 精确回收、不使用 ``waitpid(-1)``，与 ``subprocess.Popen.wait()``
及 asyncio 子进程监视器互不影响；非 POSIX 或无 ``/proc`` 的环境 ``start()``
为空操作。

---

## 类列表


### `class ChildZombieReaper`

周期回收僵尸直接子进程的后台守护线程

- **skip_pid**: 返回监督循环正在等待的子进程 pid（或 None）；回收器

    跳过该 pid，避免抢先回收导致退出码丢失


#### 方法列表


##### `start() -> None`

启动回收线程（重复调用幂等；非 POSIX 或无 ``/proc`` 时为空操作）

---


##### `stop() -> None`

停止回收线程（阻塞至线程退出；未启动时为空操作）

---


##### `scan_once() -> list[int]`

单次扫描并回收当前全部僵尸直接子进程

**返回值**: 本次回收的子进程 pid 列表（无僵尸时为空列表）

---


##### `_available() -> bool`（staticmethod）

回收器是否可用（POSIX 且存在 ``/proc``）

---


##### `_proc_entries() -> list[tuple[int, int, str]]`（staticmethod）

读取 ``/proc`` 下全部进程的 ``(pid, ppid, state)``；读取失败的条目跳过

---


##### `_run() -> None`

回收主循环：按扫描间隔周期执行 :meth:`scan_once`，stop 后退出

---

