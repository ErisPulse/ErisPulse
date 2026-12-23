"""
配置原子写入单元测试

测试 ConfigManager 的原子写入机制（唯一临时文件 + fsync + os.replace）
与多实例共享配置目录检测（advisory lock 告警）功能

背景（BUG-036）：旧实现使用固定名 <config>.tmp 且 rename 前不 fsync，
多实例共享配置目录时互相 truncate/rename 争抢导致配置文件丢失（空文件/ENOENT）
"""

import importlib
import os
import subprocess
import sys
import tempfile
import threading
import tomllib as _toml
from pathlib import Path

import pytest

from ErisPulse.Core.config import ConfigManager
from ErisPulse.Core.constants import CONFIG_LOCK_FILE_NAME, CONFIG_WRITE_LOCK_FILE_NAME

# importlib.import_module 返回真实子模块（Core.config 包属性被全局 config 单例遮蔽）
config_module = importlib.import_module("ErisPulse.Core.config")

# 持锁子进程：对锁文件首字节加排他锁，打印 locked 后等待 stdin 一行再退出
_LOCK_HOLDER_SRC = """
import os
import sys

fd = os.open(sys.argv[1], os.O_RDWR)
if os.name == "nt":
    import msvcrt

    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_EX)
print("locked", flush=True)
sys.stdin.readline()
"""


class TestAtomicWrite:
    """原子写入测试类"""

    @pytest.fixture
    def config_dir(self):
        """创建临时配置目录"""
        with tempfile.TemporaryDirectory() as d:
            yield d

    @pytest.fixture
    def config_manager(self, config_dir):
        """创建配置管理器实例"""
        cfg = ConfigManager(config_file=os.path.join(config_dir, "config.toml"))
        yield cfg
        self._stop(cfg)

    @staticmethod
    def _stop(manager):
        if manager._write_timer:
            manager._write_timer.cancel()
        manager._watcher_stop.set()
        # 释放实例锁（Windows 下持有中的锁文件会阻止 TemporaryDirectory 清理）
        fd = getattr(manager, "_instance_lock_fd", None)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
            manager._instance_lock_fd = None

    def test_flush_writes_content(self, config_manager, config_dir):
        """测试 flush 后配置内容完整写入"""
        config_manager.setConfig("test.key", "hello")
        config_manager._flush_config()

        with open(os.path.join(config_dir, "config.toml"), encoding="utf-8") as f:
            doc = _toml.loads(f.read())
        assert doc["test"]["key"] == "hello"

    def test_no_tmp_residue_after_flush(self, config_manager, config_dir):
        """测试 flush 后无临时文件残留（含旧版固定名 config.toml.tmp）"""
        config_manager.setConfig("test.key", "value")
        config_manager._flush_config()

        leftovers = [p for p in os.listdir(config_dir) if p.endswith(".tmp")]
        assert leftovers == []
        assert not os.path.exists(os.path.join(config_dir, "config.toml.tmp"))

    def test_write_failure_preserves_original(self, config_manager, config_dir, monkeypatch):
        """测试写失败时原文件保持完整、无临时文件残留、脏键保留待重试"""
        config_manager.setConfig("keep.key", "old")
        config_manager._flush_config()
        original = Path(config_dir, "config.toml").read_text(encoding="utf-8")

        def boom(src, dst):
            raise OSError("simulated crash between write and replace")

        monkeypatch.setattr(config_module.os, "replace", boom)

        config_manager.setConfig("keep.key", "new")
        config_manager._flush_config()  # 内部捕获写失败，不抛出

        assert Path(config_dir, "config.toml").read_text(encoding="utf-8") == original
        assert [p for p in os.listdir(config_dir) if p.endswith(".tmp")] == []
        assert config_manager._dirty_keys, "写失败后脏键应保留，待下次 flush 重试"

    def test_concurrent_writers_never_corrupt(self, config_dir):
        """测试并发写入（模拟双实例）：任何时刻文件都是完整合法的 TOML"""
        cfg1 = ConfigManager(config_file=os.path.join(config_dir, "config.toml"))
        cfg2 = ConfigManager(config_file=os.path.join(config_dir, "config.toml"))
        barrier = threading.Barrier(2)

        def writer(manager, tag):
            barrier.wait()
            for i in range(20):
                manager.setConfig(f"{tag}.counter", i)
                manager._flush_config()

        t1 = threading.Thread(target=writer, args=(cfg1, "one"))
        t2 = threading.Thread(target=writer, args=(cfg2, "two"))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        text = Path(config_dir, "config.toml").read_text(encoding="utf-8")
        doc = _toml.loads(text)
        assert doc["one"]["counter"] in range(20)
        assert doc["two"]["counter"] in range(20)
        leftovers = [p for p in os.listdir(config_dir) if p.endswith(".tmp")]
        assert leftovers == []

        self._stop(cfg1)
        self._stop(cfg2)

    @pytest.fixture
    def nested_project(self, tmp_path):
        """真实布局的迷你项目：<root>/config/config.toml（锁/状态目录推导基准）"""
        cfg = ConfigManager(config_file=str(tmp_path / "config" / "config.toml"))
        yield tmp_path, cfg
        self._stop(cfg)

    def test_lock_file_created_and_held(self, nested_project):
        """测试初始化后在运行状态目录创建实例锁文件并持有"""
        root, cfg = nested_project
        assert (root / ".erispulse" / CONFIG_LOCK_FILE_NAME).exists()
        assert cfg._instance_lock_fd is not None

    def test_legacy_lock_file_cleaned(self, tmp_path):
        """测试旧版（config/ 内）锁文件残留被自动清除"""
        legacy = tmp_path / "config" / ".erispulse_config.lock"
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text("", encoding="utf-8")
        cfg = ConfigManager(config_file=str(tmp_path / "config" / "config.toml"))
        self._stop(cfg)
        assert not legacy.exists()
        assert (tmp_path / ".erispulse" / CONFIG_LOCK_FILE_NAME).exists()

    def test_config_gitignore_generated(self, nested_project):
        """测试配置目录自带 .gitignore（敏感配置全部不入库，含忽略文件自身）"""
        root, _cfg = nested_project
        gitignore = root / "config" / ".gitignore"
        assert gitignore.exists()
        lines = gitignore.read_text(encoding="utf-8").splitlines()
        assert "*" in lines
        assert "!.gitignore" not in lines  # 排除列表自身也不入库

    def test_config_gitignore_not_overwritten(self, tmp_path):
        """测试已有 .gitignore 不被覆盖（尊重用户自定义）"""
        gitignore = tmp_path / "config" / ".gitignore"
        gitignore.parent.mkdir(parents=True, exist_ok=True)
        gitignore.write_text("# custom rules\n", encoding="utf-8")
        cfg = ConfigManager(config_file=str(tmp_path / "config" / "config.toml"))
        self._stop(cfg)
        assert gitignore.read_text(encoding="utf-8") == "# custom rules\n"

    def test_multi_instance_detected_warning(self, config_dir, monkeypatch):
        """测试锁被其他实例占用时记录告警（不阻塞启动）"""
        warnings = []
        monkeypatch.setattr(
            ConfigManager,
            "_log_config_error",
            staticmethod(lambda msg, level="error": warnings.append((level, msg))),
        )

        first = ConfigManager(config_file=os.path.join(config_dir, "config.toml"))
        warnings.clear()
        second = ConfigManager(config_file=os.path.join(config_dir, "config.toml"))

        assert any(level == "warning" for level, _ in warnings), "第二个实例应触发多实例告警"

        self._stop(first)
        self._stop(second)

    def test_write_lock_file_created_and_released(self, nested_project):
        """落盘后在运行状态目录创建写入锁文件，且写完即释放"""
        root, cfg = nested_project
        cfg.setConfig("lock.key", "value")
        cfg._flush_config()

        lock_path = root / ".erispulse" / CONFIG_WRITE_LOCK_FILE_NAME
        assert lock_path.exists()
        assert cfg._write_lock_active is False

        fd = cfg._acquire_write_lock()
        assert fd is not None, "上一次落盘结束后写入锁应已释放"
        cfg._release_write_lock(fd)

    def test_write_waits_for_other_process_lock(self, nested_project):
        """另一进程持有写入锁期间本进程落盘等待，释放后再写入"""
        root, cfg = nested_project
        lock_path = root / ".erispulse" / CONFIG_WRITE_LOCK_FILE_NAME
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.touch()
        holder = subprocess.Popen(
            [sys.executable, "-c", _LOCK_HOLDER_SRC, str(lock_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            assert holder.stdout.readline().strip() == "locked"

            done = threading.Event()

            def write():
                cfg.setConfig("wait.key", "after-release", immediate=True)
                done.set()

            threading.Thread(target=write).start()
            assert not done.wait(0.8), "他进程持锁期间不应完成落盘"

            holder.stdin.write("go\n")
            holder.stdin.flush()
            assert done.wait(15), "锁释放后应完成落盘"
        finally:
            if holder.poll() is None:
                holder.kill()
            holder.wait()

        doc = _toml.loads(Path(cfg.CONFIG_FILE).read_text(encoding="utf-8"))
        assert doc["wait"]["key"] == "after-release"

    def test_write_lock_timeout_writes_without_lock(self, nested_project, monkeypatch):
        """写入锁等待超时：记 WARNING 并无锁继续落盘"""
        root, cfg = nested_project
        warnings = []
        monkeypatch.setattr(
            ConfigManager,
            "_log_config_error",
            staticmethod(lambda msg, level="error": warnings.append((level, msg))),
        )
        monkeypatch.setattr(config_module, "CONFIG_WRITE_LOCK_TIMEOUT_SECS", 0.05)

        def always_held(fd):
            raise OSError("lock held by another process")

        monkeypatch.setattr(ConfigManager, "_try_os_lock", staticmethod(always_held))

        cfg.setConfig("timeout.key", "value")
        cfg._flush_config()

        assert any(level == "warning" for level, _ in warnings)
        doc = _toml.loads(Path(cfg.CONFIG_FILE).read_text(encoding="utf-8"))
        assert doc["timeout"]["key"] == "value"
        assert cfg._write_lock_active is False

    def test_write_lock_reentrant_in_same_thread(self, nested_project, monkeypatch):
        """同线程重入写入锁：只获取一次，不因自持而等待"""
        _root, cfg = nested_project
        acquired = []
        original = ConfigManager._acquire_write_lock

        def tracking(manager):
            fd = original(manager)
            acquired.append(fd)
            return fd

        monkeypatch.setattr(ConfigManager, "_acquire_write_lock", tracking)
        with cfg._file_lock, cfg._write_lock():
            with cfg._write_lock():
                assert cfg._write_lock_active is True

        assert len(acquired) == 1
        assert cfg._write_lock_active is False

    def test_migrate_uses_atomic_write(self, config_dir):
        """测试旧版根目录 config.toml 迁移走原子写入（目标完整、旧文件删除）"""
        legacy = Path(config_dir, "legacy_root")
        legacy.mkdir()
        (legacy / "config.toml").write_text('[old]\nkey = "value"\n', encoding="utf-8")

        old_cwd = os.getcwd()
        os.chdir(legacy)
        try:
            cfg = ConfigManager(config_file="config/config.toml")
            try:
                new_file = legacy / "config" / "config.toml"
                assert new_file.exists()
                doc = _toml.loads(new_file.read_text(encoding="utf-8"))
                assert doc["old"]["key"] == "value"
                assert not (legacy / "config.toml").exists()
                tmp_leftovers = [
                    p.name for p in (legacy / "config").iterdir() if p.name.endswith(".tmp")
                ]
                assert tmp_leftovers == []
            finally:
                self._stop(cfg)
        finally:
            os.chdir(old_cwd)


class TestOsLockPlatformDispatch:
    """两个平台的文件锁实现各自可验证：当前平台走真实互斥，另一平台以假模块驱动"""

    def test_posix_branch_uses_flock(self, monkeypatch):
        import types
        from unittest.mock import Mock, call

        fake = types.ModuleType("fcntl")
        fake.LOCK_EX, fake.LOCK_NB, fake.LOCK_UN = 2, 4, 8
        fake.flock = Mock()
        monkeypatch.setitem(sys.modules, "fcntl", fake)

        ConfigManager._os_lock_posix(123, unlock=False)
        ConfigManager._os_lock_posix(123, unlock=True)

        assert fake.flock.call_args_list == [call(123, 6), call(123, 8)]

    def test_windows_branch_uses_byte_range_lock(self, monkeypatch):
        import types
        from unittest.mock import Mock, call

        fake = types.ModuleType("msvcrt")
        fake.LK_NBLCK, fake.LK_UNLCK = 1, 2
        fake.locking = Mock()
        monkeypatch.setitem(sys.modules, "msvcrt", fake)
        fd = os.open(os.devnull, os.O_RDWR)
        try:
            ConfigManager._os_lock_nt(fd, unlock=False)
            ConfigManager._os_lock_nt(fd, unlock=True)
        finally:
            os.close(fd)

        assert fake.locking.call_args_list == [call(fd, 1, 1), call(fd, 2, 1)]

    def test_dispatch_is_exclusive_until_unlocked(self, tmp_path):
        lock_path = tmp_path / "dispatch.lock"
        lock_path.write_bytes(b"0")
        first = os.open(str(lock_path), os.O_RDWR)
        second = os.open(str(lock_path), os.O_RDWR)
        try:
            ConfigManager._try_os_lock(first)
            with pytest.raises(OSError):
                ConfigManager._try_os_lock(second)
            ConfigManager._os_unlock(first)
            ConfigManager._try_os_lock(second)
            ConfigManager._os_unlock(second)
        finally:
            os.close(first)
            os.close(second)

    def test_unlock_failure_is_silent(self):
        """无效描述符解锁失败不抛出"""
        ConfigManager._os_unlock(-1)


class TestWriteLockRobustness:
    """写锁不可得（文件系统只读 / 平台不支持）时无锁继续落盘"""

    @pytest.fixture
    def nested_project(self, tmp_path):
        """真实布局的迷你项目：<root>/config/config.toml"""
        cfg = ConfigManager(config_file=str(tmp_path / "config" / "config.toml"))
        yield tmp_path, cfg
        TestAtomicWrite._stop(cfg)

    def test_lock_file_unopenable_writes_without_lock(self, nested_project, monkeypatch):
        root, cfg = nested_project
        real_open = os.open

        def failing_open(path, *args, **kwargs):
            if str(path).endswith(CONFIG_WRITE_LOCK_FILE_NAME):
                raise OSError("read-only filesystem")
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(config_module.os, "open", failing_open)

        cfg.setConfig("nolock.key", "value")
        cfg._flush_config()

        text = Path(cfg.CONFIG_FILE).read_text(encoding="utf-8")
        assert _toml.loads(text)["nolock"]["key"] == "value"
        assert cfg._write_lock_active is False

    def test_unsupported_lock_backend_writes_without_lock(self, nested_project, monkeypatch):
        def unsupported(fd):
            raise ValueError("file lock not supported on this filesystem")

        monkeypatch.setattr(ConfigManager, "_try_os_lock", staticmethod(unsupported))
        root, cfg = nested_project

        cfg.setConfig("nolock.key", "value")
        cfg._flush_config()

        text = Path(cfg.CONFIG_FILE).read_text(encoding="utf-8")
        assert _toml.loads(text)["nolock"]["key"] == "value"

    def test_release_ignores_close_errors(self, nested_project):
        _root, cfg = nested_project
        cfg._release_write_lock(-1)
