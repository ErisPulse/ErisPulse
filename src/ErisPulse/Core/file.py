"""
ErisPulse 文件资源管理模块

OneBot12 文件资源模型（upload_file / get_file）的框架默认实现：
文件动作先透传适配器，适配器返回 ``10002 Unsupported Action`` 时由本模块
FileManager 兜底，收 / 取闭环零配置可用（无需能力声明标记）。

框架签发的 file_id 形如 ``ep:<sha256>``（内容寻址，同内容同 id）；
平台原生 id 不带前缀，由产生它的适配器解析。``ep:`` 前缀的 id 无论
当前适配器是谁都由框架解析。

内置 local 后端（LocalFileBackend）：内容寻址 sha256 去重、配置目录
落盘（``ErisPulse.file.dir``）、配额上限（超限按最久未访问淘汰）、
TTL 过期惰性清理、原子写。后端注册表为框架内部接缝，不经 driver 类目、
不开公共 entry-points 组。

{!--< tips >!--}
1. 业务代码使用 ``sdk.file`` 门面或 ``adapter.Api.upload_file / get_file``
2. URL 下载经框架 HTTP 客户端（``sdk.client``），不直接依赖底层 HTTP 库
3. ``ErisPulse.file.enabled = false`` 时文件动作回到适配器透传
{!--< /tips >!--}
"""

import asyncio
import hashlib
import importlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, is_dataclass
from pathlib import Path
from typing import Any, ClassVar

from ..runtime.frame_config import get_file_config
from .Bases.config_schema import BaseConfig
from .Bases.errors import ClientError, FileError, FileNotFoundError
from .constants import (
    DEFAULT_FILE_BACKEND,
    DEFAULT_FILE_CLEANUP_INTERVAL_SECS,
    DEFAULT_FILE_DIR,
    DEFAULT_FILE_ENABLED,
    DEFAULT_FILE_INBOUND_PIN,
    DEFAULT_FILE_MAX_FILE_MB,
    DEFAULT_FILE_QUOTA_MB,
    DEFAULT_FILE_TTL_HOURS,
    FILE_DOWNLOAD_TIMEOUT_SECS,
    FILE_FRAG_MAX_SESSIONS,
    FILE_FRAG_SESSION_TTL_SECS,
    FILE_ID_PREFIX,
)
from .i18n import i18n
from .logger import logger

# 框架 file_id 的完整形态：ep: + 64 位小写十六进制 sha256
_FILE_ID_RE = re.compile(re.escape(FILE_ID_PREFIX) + r"[0-9a-f]{64}")
_BLOB_NAME_RE = re.compile(r"[0-9a-f]{64}")


@dataclass
class FileConfig(BaseConfig):
    """
    文件资源模型配置（``ErisPulse.file`` 节）

    框架默认文件后端的开关与本地存储参数；字段默认值与
    ``runtime/frame_config.py`` 的 ``DEFAULT_ERISPULSE_CONFIG["file"]``
    同源（``Core/constants.py`` 的 ``DEFAULT_FILE_*`` 常量）。
    """

    _schema_meta: ClassVar[dict] = {}

    enabled: bool = field(
        default=DEFAULT_FILE_ENABLED,
        metadata={
            "description": {"i18n": "core.file.cfg.enabled", "default": "enable the framework default file backend (false = file actions fall back to adapter passthrough)"},
            "required": False,
            "ui": {"widget": "switch", "group": "basic", "order": 1},
        },
    )
    dir: str = field(
        default=DEFAULT_FILE_DIR,
        metadata={
            "description": {"i18n": "core.file.cfg.dir", "default": "local backend storage directory (content-addressed sha256 dedup; relative to project root)"},
            "required": False,
            "ui": {"widget": "text", "group": "basic", "order": 2},
        },
    )
    quota_mb: int = field(
        default=DEFAULT_FILE_QUOTA_MB,
        metadata={
            "description": {"i18n": "core.file.cfg.quota_mb", "default": "storage quota in MB (0 = unlimited; least-recently-accessed files evicted when exceeded)"},
            "required": False,
            "ui": {"widget": "number", "group": "basic", "order": 3},
        },
    )
    ttl_hours: int = field(
        default=DEFAULT_FILE_TTL_HOURS,
        metadata={
            "description": {"i18n": "core.file.cfg.ttl_hours", "default": "file time-to-live in hours since last access (0 = never expires; lazy cleanup)"},
            "required": False,
            "ui": {"widget": "number", "group": "basic", "order": 4},
        },
    )
    cleanup_interval: float = field(
        default=DEFAULT_FILE_CLEANUP_INTERVAL_SECS,
        metadata={
            "description": {"i18n": "core.file.cfg.cleanup_interval", "default": "background cleanup interval in seconds (0 = disable scheduled cleanup; lazy cleanup still applies)"},
            "required": False,
            "ui": {"widget": "number", "group": "basic", "order": 5},
        },
    )
    inbound_pin: bool = field(
        default=DEFAULT_FILE_INBOUND_PIN,
        metadata={
            "description": {"i18n": "core.file.cfg.inbound_pin", "default": "prefetch inbound media on arrival (resolve media segments into the framework file backend and mint ep: file_ids when the event is constructed; off by default, resolution happens on demand at consumption)"},
            "required": False,
            "ui": {"widget": "switch", "group": "basic", "order": 6},
        },
    )
    max_file_mb: float = field(
        default=DEFAULT_FILE_MAX_FILE_MB,
        metadata={
            "description": {"i18n": "core.file.cfg.max_file_mb", "default": "per-file size limit in MB (0 = unlimited; larger files are rejected)"},
            "required": False,
            "ui": {"widget": "number", "group": "basic", "order": 7},
        },
    )


class BaseFileBackend(ABC):
    """
    文件后端基类

    文件后端负责字节内容的落盘与按 file_id 解析。子类实现
    ``store`` / ``resolve`` / ``cleanup`` 三个异步方法，经
    :func:`register_file_backend` 注册后由 FileManager 调度。
    """

    name: ClassVar[str] = ""
    ConfigClass: type | None = None

    @abstractmethod
    async def store(self, *, data: bytes, name: str) -> str:
        """
        存储文件内容并签发 file_id

        :param data: 文件字节内容
        :param name: 文件名
        :return: 框架 file_id（``ep:`` 前缀）
        :raises FileError: 写入失败 / 配额超限
        """

    @abstractmethod
    async def resolve(self, file_id: str, type: str) -> "dict[str, Any]":
        """
        按 file_id 解析文件

        :param file_id: 框架签发的 file_id
        :param type: 获取方式（``path`` / ``data``）
        :return: ``{name, sha256, path 或 data}``
        :raises ValueError: 不支持的获取方式
        :raises FileNotFoundError: file_id 未登记或已被清理
        :raises FileError: 读取失败
        """

    @abstractmethod
    async def cleanup(self) -> int:
        """
        清理过期与超配额文件

        :return: 本次清理移除的文件数
        """


class LocalFileBackend(BaseFileBackend):
    """
    本地文件后端（内置，注册名 ``local``）

    内容寻址存储：``<dir>/<sha256>`` 为内容 blob，``<dir>/<sha256>.json``
    为元数据（name / size / created / accessed）。同内容重复上传返回同一
    file_id；写入经同目录临时文件 + 原子替换。配额超限按最久未访问淘汰，
    TTL 按最后访问时间惰性过期（``ttl_hours = 0`` 永不过期，
    ``quota_mb = 0`` 不限容量）。
    """

    name: ClassVar[str] = "local"
    ConfigClass: type | None = FileConfig

    def __init__(self) -> None:
        """初始化本地后端（无 I/O；存储目录在首次操作时创建）"""
        self._lock = threading.Lock()

    async def store(self, *, data: bytes, name: str) -> str:
        """
        存储文件内容并签发 ``ep:<sha256>`` file_id（同内容去重）

        :param data: 文件字节内容
        :param name: 文件名
        :return: 框架 file_id
        :raises FileError: 写入失败 / 单文件超出配额上限
        """
        return await asyncio.to_thread(self._store_sync, data, name)

    async def resolve(self, file_id: str, type: str) -> "dict[str, Any]":
        """
        按框架 file_id 解析本地文件

        :param file_id: ``ep:<sha256>`` 形态的 file_id
        :param type: 获取方式（``path`` / ``data``）
        :return: ``{name, sha256, path 或 data}``
        :raises ValueError: 不支持的获取方式（含 ``url``——本地后端不产出 URL）
        :raises FileNotFoundError: file_id 未登记或已被清理
        :raises FileError: id 形态非法 / 读取失败
        """
        return await asyncio.to_thread(self._resolve_sync, file_id, type)

    async def cleanup(self) -> int:
        """
        清理过期与超配额文件

        :return: 本次清理移除的文件数
        """
        return await asyncio.to_thread(self._cleanup_sync)

    # ==================== 内部实现 ====================

    def _settings(self) -> "tuple[Path, int, float]":
        """{!--< internal-use >!--} 读取配置：存储目录 / 配额字节数 / TTL 秒数"""
        cfg = get_file_config()
        directory = Path(str(cfg.get("dir", DEFAULT_FILE_DIR))).expanduser()
        quota_mb = float(cfg.get("quota_mb", DEFAULT_FILE_QUOTA_MB) or 0)
        ttl_hours = float(cfg.get("ttl_hours", DEFAULT_FILE_TTL_HOURS) or 0)
        return directory, int(quota_mb * 1024 * 1024), ttl_hours * 3600.0

    def _store_sync(self, data: bytes, name: str) -> str:
        """{!--< internal-use >!--} 同步存储：过期清理 → 去重 → 配额淘汰 → 原子写"""
        directory, quota_bytes, ttl_secs = self._settings()
        directory.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()
        file_id = FILE_ID_PREFIX + digest
        now = time.time()
        with self._lock:
            self._expire(directory, ttl_secs, now)
            blob = directory / digest
            if blob.is_file():
                self._write_meta(directory, digest, name=name, size=len(data), now=now)
                return file_id
            if quota_bytes > 0 and len(data) > quota_bytes:
                raise FileError(
                    i18n.t("core.file.quota_exceeded", size=len(data), quota=quota_bytes)
                )
            self._evict(directory, quota_bytes, len(data))
            try:
                self._atomic_write(blob, data)
            except OSError as e:
                logger.warning(i18n.t("core.file.write_failed", path=str(blob), error=e))
                raise FileError(i18n.t("core.file.write_failed", path=str(blob), error=e)) from e
            self._write_meta(directory, digest, name=name, size=len(data), now=now)
        return file_id

    def _resolve_sync(self, file_id: str, type: str) -> "dict[str, Any]":
        """{!--< internal-use >!--} 同步解析：校验 id → 读内容 / 路径 → 刷新访问时间"""
        if type not in ("path", "data"):
            raise ValueError(f"unsupported get_file type: {type!r}")
        if not _FILE_ID_RE.fullmatch(file_id):
            raise FileError(f"invalid framework file id: {file_id!r}")
        digest = file_id[len(FILE_ID_PREFIX):]
        directory, _, _ = self._settings()
        blob = directory / digest
        if not blob.is_file():
            raise FileNotFoundError(file_id)
        meta = self._read_meta(directory, digest)
        result: dict[str, Any] = {"name": str(meta.get("name") or digest), "sha256": digest}
        if type == "data":
            try:
                result["data"] = blob.read_bytes()
            except OSError as e:
                raise FileError(i18n.t("core.file.read_failed", path=str(blob), error=e)) from e
        else:
            result["path"] = str(blob.resolve())
        self._touch(directory, digest, meta)
        return result

    def _cleanup_sync(self) -> int:
        """{!--< internal-use >!--} 同步清理：TTL 过期 + 配额淘汰"""
        directory, quota_bytes, ttl_secs = self._settings()
        if not directory.is_dir():
            return 0
        now = time.time()
        with self._lock:
            removed = self._expire(directory, ttl_secs, now)
            removed += self._evict(directory, quota_bytes, 0)
        return removed

    def _blobs(self, directory: Path) -> "list[Path]":
        """{!--< internal-use >!--} 列出内容 blob（按 sha256 文件名识别，排除元数据与临时文件）"""
        try:
            return [
                p
                for p in directory.iterdir()
                if p.is_file() and _BLOB_NAME_RE.fullmatch(p.name)
            ]
        except OSError as e:
            logger.warning(i18n.t("core.file.cleanup_failed", path=str(directory), error=e))
            return []

    def _read_meta(self, directory: Path, digest: str) -> dict:
        """{!--< internal-use >!--} 读取元数据（缺失 / 损坏时返回空表，debug 留痕）"""
        meta_path = directory / f"{digest}.json"
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError) as e:
            logger.debug(f"file meta read failed for {digest}: {e!r}")
            return {}

    def _write_meta(self, directory: Path, digest: str, *, name: str, size: int, now: float) -> None:
        """{!--< internal-use >!--} 写入元数据（保留 created；失败 warning 留痕，不阻断内容写入）"""
        meta_path = directory / f"{digest}.json"
        old = self._read_meta(directory, digest)
        meta = {
            "name": name,
            "size": size,
            "created": float(old.get("created", now)),
            "accessed": now,
        }
        try:
            self._atomic_write(meta_path, json.dumps(meta).encode("utf-8"))
        except OSError as e:
            logger.warning(i18n.t("core.file.meta_write_failed", path=str(meta_path), error=e))

    def _touch(self, directory: Path, digest: str, meta: dict) -> None:
        """{!--< internal-use >!--} 刷新最后访问时间（TTL 与 LRU 淘汰的依据）"""
        self._write_meta(
            directory,
            digest,
            name=str(meta.get("name") or digest),
            size=int(meta.get("size", 0)),
            now=time.time(),
        )

    def _atomic_write(self, path: Path, payload: bytes) -> None:
        """{!--< internal-use >!--} 同目录临时文件 + 原子替换写入（失败清理临时文件并抛 OSError）"""
        tmp: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=str(path.parent), prefix=f"{path.name}.", suffix=".tmp", delete=False
            ) as fh:
                tmp = Path(fh.name)
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            tmp.replace(path)
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink(missing_ok=True)

    def _expire(self, directory: Path, ttl_secs: float, now: float) -> int:
        """{!--< internal-use >!--} 移除超过 TTL 未访问的文件（ttl_secs <= 0 时不清理）"""
        if ttl_secs <= 0:
            return 0
        removed = 0
        for blob in self._blobs(directory):
            meta = self._read_meta(directory, blob.name)
            try:
                accessed = float(meta.get("accessed", 0)) if meta else blob.stat().st_mtime
            except OSError as e:
                logger.debug(f"file stat failed for {blob.name}: {e!r}")
                continue
            if now - accessed > ttl_secs:
                removed += int(self._remove_entry(directory, blob.name))
        return removed

    def _evict(self, directory: Path, quota_bytes: int, incoming: int) -> int:
        """{!--< internal-use >!--} 配额淘汰：为 incoming 字节腾出空间，按最久未访问优先移除"""
        if quota_bytes <= 0:
            return 0
        entries: list[tuple[float, str, int]] = []
        total = 0
        for blob in self._blobs(directory):
            try:
                size = blob.stat().st_size
                mtime = blob.stat().st_mtime
            except OSError as e:
                logger.debug(f"file stat failed for {blob.name}: {e!r}")
                continue
            meta = self._read_meta(directory, blob.name)
            accessed = float(meta.get("accessed", 0)) if meta else mtime
            entries.append((accessed, blob.name, size))
            total += size
        entries.sort()
        removed = 0
        for _, digest, size in entries:
            if total + incoming <= quota_bytes:
                break
            if self._remove_entry(directory, digest):
                total -= size
                removed += 1
        return removed

    def _remove_entry(self, directory: Path, digest: str) -> bool:
        """{!--< internal-use >!--} 移除内容 blob 与元数据（幂等；失败 warning 留痕）"""
        ok = True
        for path in (directory / digest, directory / f"{digest}.json"):
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                logger.warning(i18n.t("core.file.cleanup_failed", path=str(path), error=e))
                ok = False
        return ok


# 后端注册表：注册名 -> 后端类
_REGISTRY: "dict[str, type[BaseFileBackend]]" = {}


def register_file_backend(name: str, backend_cls: "type[BaseFileBackend]") -> None:
    """
    注册文件后端

    文件模型是 OB12 标准动作，本模块提供适配器返回 10002 时的默认实现。

    :param name: 后端注册名
    :param backend_cls: 文件后端类（BaseFileBackend 子类）
    :raises TypeError: 声明的 ``ConfigClass`` 不是 dataclass 时
    """
    config_class = getattr(backend_cls, "ConfigClass", None)
    if config_class is not None and not (isinstance(config_class, type) and is_dataclass(config_class)):
        raise TypeError(
            f"file backend {name!r}: ConfigClass must be a dataclass, got {config_class!r}"
        )
    _REGISTRY[name.lower()] = backend_cls


def get_registered_file_backends() -> "list[str]":
    """
    列出已注册的文件后端名

    :return: 后端名列表
    """
    return sorted(_REGISTRY)


# 内置 local 后端注册
register_file_backend("local", LocalFileBackend)


class FileManager:
    """
    文件资源管理器（``sdk.file`` 单例）

    OB12 文件模型的框架默认入口：``store`` 接收 url / path / data 三种
    来源并签发 ``ep:<sha256>`` file_id，``resolve`` 按 file_id 解析回
    文件内容或路径。URL 下载经框架 HTTP 客户端；本地路径读取前校验
    目标为常规文件。
    """

    def __init__(self) -> None:
        """初始化文件管理器（无 I/O；后端在首次操作时实例化）"""
        self._backend_instance: BaseFileBackend | None = None
        self._frag_sessions: dict[str, dict[str, Any]] = {}
        self._frag_lock = threading.Lock()
        self._cleanup_task: asyncio.Task[None] | None = None

    @property
    def enabled(self) -> bool:
        """
        框架默认文件后端是否启用（``ErisPulse.file.enabled``）

        :return: 启用状态
        """
        return bool(get_file_config().get("enabled", DEFAULT_FILE_ENABLED))

    async def store(
        self,
        *,
        type: str,
        name: str,
        url: str | None = None,
        path: str | None = None,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        sha256: str | None = None,
    ) -> str:
        """
        存储文件并签发框架 file_id（``ep:<sha256>``，同内容同 id）

        :param type: 来源方式（``url`` / ``path`` / ``data``）
        :param name: 文件名
        :param url: 文件 URL（``type="url"`` 时必须传入）
        :param path: 本地文件路径（``type="path"`` 时必须传入）
        :param data: 文件字节内容（``type="data"`` 时必须传入）
        :param headers: 下载 URL 时附加的 HTTP 请求头（可选）
        :param sha256: 期望的 SHA256 校验和（可选，不匹配时拒绝存储）
        :return: 框架 file_id
        :raises ValueError: 来源方式未知 / 必填来源缺失 / name 为空
        :raises FileNotFoundError: 本地源路径不存在
        :raises FileError: 后端禁用 / 下载失败 / 校验和不匹配 / 写入失败 / 配额超限 / 单文件超出大小上限
        """
        if not self.enabled:
            raise FileError(i18n.t("core.file.disabled"))
        if not str(name):
            raise ValueError("upload_file requires a non-empty name")
        limit_bytes = self._max_file_bytes()
        payload = await self._acquire(
            type=type,
            url=url,
            path=path,
            data=data,
            headers=headers,
            max_bytes=limit_bytes,
        )
        if limit_bytes > 0 and len(payload) > limit_bytes:
            raise FileError(
                i18n.t("core.file.max_file_exceeded", size=len(payload), limit=limit_bytes)
            )
        digest = hashlib.sha256(payload).hexdigest()
        if sha256 is not None and str(sha256).lower() != digest:
            raise FileError(i18n.t("core.file.sha256_mismatch", expected=sha256, actual=digest))
        return await self._backend().store(data=payload, name=str(name))

    async def resolve(self, file_id: str, type: str = "data") -> "dict[str, Any]":
        """
        按框架 file_id 解析文件

        :param file_id: ``ep:<sha256>`` 形态的框架 file_id
        :param type: 获取方式（``path`` / ``data``，默认 ``data``）
        :return: ``{name, sha256, path 或 data}``
        :raises ValueError: 不支持的获取方式
        :raises FileNotFoundError: file_id 未登记或已被清理
        :raises FileError: 后端禁用 / 非框架 id / 读取失败
        """
        if not self.enabled:
            raise FileError(i18n.t("core.file.disabled"))
        fid = str(file_id)
        if not fid.startswith(FILE_ID_PREFIX):
            raise FileError(f"not a framework file id: {fid!r}")
        return await self._backend().resolve(fid, type)

    async def cleanup(self) -> int:
        """
        清理过期与超配额文件

        :return: 本次清理移除的文件数
        :raises FileError: 后端不可用
        """
        return await self._backend().cleanup()

    def start_cleanup_scheduler(self, interval: float | None = None) -> bool:
        """
        启动周期清理后台任务（需在运行中的事件循环内调用）

        间隔取自 ``ErisPulse.file.cleanup_interval``（秒，0 禁用）或显式
        ``interval`` 参数；每轮重新读取配置，支持运行期调整间隔或在置 0 后
        于下一轮退出。已存在运行中的清理任务时不重复创建。

        :param interval: 显式清理间隔（秒）；None 时读取配置
        :return: 是否成功启动新任务
        """
        if self._cleanup_task is not None and not self._cleanup_task.done():
            return False
        if not self.enabled:
            return False
        if interval is None:
            raw_interval = get_file_config().get(
                "cleanup_interval", DEFAULT_FILE_CLEANUP_INTERVAL_SECS
            )
            try:
                interval = float(raw_interval)
            except (TypeError, ValueError):
                interval = DEFAULT_FILE_CLEANUP_INTERVAL_SECS
        if interval <= 0:
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        self._cleanup_task = loop.create_task(
            self._cleanup_loop(), name="ErisPulse-FileCleanup"
        )
        return True

    async def stop_cleanup_scheduler(self) -> None:
        """停止周期清理后台任务（幂等）"""
        task = self._cleanup_task
        self._cleanup_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                return

    async def _cleanup_loop(self) -> None:
        """{!--< internal-use >!--} 周期清理循环（异常留痕后继续下一轮）"""
        try:
            while True:
                cfg = get_file_config()
                try:
                    interval = float(
                        cfg.get("cleanup_interval", DEFAULT_FILE_CLEANUP_INTERVAL_SECS)
                        or 0
                    )
                except (TypeError, ValueError):
                    interval = DEFAULT_FILE_CLEANUP_INTERVAL_SECS
                if interval <= 0:
                    break
                await asyncio.sleep(max(0.0, interval))
                cfg = get_file_config()
                if not bool(cfg.get("enabled", DEFAULT_FILE_ENABLED)):
                    continue
                try:
                    removed = await self.cleanup()
                    if removed > 0:
                        logger.debug(
                            i18n.t("core.file.cleanup_removed", count=removed)
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.warning(
                        i18n.t(
                            "core.file.cleanup_failed",
                            path=str(cfg.get("dir", DEFAULT_FILE_DIR)),
                            error=e,
                        )
                    )
        except asyncio.CancelledError:
            return
        finally:
            if self._cleanup_task is asyncio.current_task():
                self._cleanup_task = None

    def frag_prepare(self, name: str, total_size: int) -> str:
        """
        创建分片上传会话并返回会话 id

        :param name: 文件名
        :param total_size: 完整文件大小（字节）
        :return: 会话 id（``epfrag:<hex>``，仅供 transfer / finish 使用）
        :raises FileError: 后端禁用
        :raises ValueError: name 为空或 total_size 为负
        """
        if not self.enabled:
            raise FileError(i18n.t("core.file.disabled"))
        if not str(name):
            raise ValueError("upload_file_fragmented requires a non-empty name")
        if int(total_size) < 0:
            raise ValueError("total_size must be non-negative")
        limit_bytes = self._max_file_bytes()
        if limit_bytes > 0 and int(total_size) > limit_bytes:
            raise FileError(
                i18n.t(
                    "core.file.max_file_exceeded",
                    size=int(total_size),
                    limit=limit_bytes,
                )
            )
        with self._frag_lock:
            self._evict_frag_sessions()
            if len(self._frag_sessions) >= FILE_FRAG_MAX_SESSIONS:
                oldest = min(self._frag_sessions, key=lambda k: self._frag_sessions[k]["created"])
                del self._frag_sessions[oldest]
            session = "epfrag:" + uuid.uuid4().hex
            self._frag_sessions[session] = {
                "name": str(name),
                "total_size": int(total_size),
                "buf": bytearray(),
                "created": time.time(),
            }
        return session

    def frag_transfer(self, session: str, offset: int, data: bytes) -> None:
        """
        向分片会话按偏移追加一片（偏移须与已接收字节连续）

        :param session: prepare 返回的会话 id
        :param offset: 本次分片字节偏移
        :param data: 本次分片数据
        :raises FileError: 会话未知/过期、偏移不连续、超出声明总大小
        """
        with self._frag_lock:
            sess = self._frag_session(session)
            received = len(sess["buf"])
            if int(offset) != received:
                raise FileError(
                    i18n.t("core.file.frag_offset_invalid", offset=offset, received=received)
                )
            sess["buf"].extend(data)
            if len(sess["buf"]) > sess["total_size"]:
                raise FileError(
                    i18n.t(
                        "core.file.frag_size_mismatch",
                        actual=len(sess["buf"]),
                        expected=sess["total_size"],
                    )
                )

    async def frag_finish(self, session: str, sha256: str) -> str:
        """
        结束分片会话：校验总大小与 SHA256 后存储并签发框架 file_id

        :param session: prepare 返回的会话 id
        :param sha256: 整个文件的 SHA256（全小写十六进制）
        :return: 框架 file_id（``ep:<sha256>``）
        :raises FileError: 会话未知/过期、总大小不符、校验和不匹配、存储失败
        """
        with self._frag_lock:
            sess = self._frag_session(session)
            if len(sess["buf"]) != sess["total_size"]:
                raise FileError(
                    i18n.t(
                        "core.file.frag_size_mismatch",
                        actual=len(sess["buf"]),
                        expected=sess["total_size"],
                    )
                )
            payload = bytes(sess["buf"])
            name = sess["name"]
        file_id = await self.store(
            type="data", name=name, data=payload, sha256=sha256
        )
        with self._frag_lock:
            self._frag_sessions.pop(str(session), None)
        return file_id

    async def frag_get_prepare(self, file_id: str) -> "dict[str, Any]":
        """
        分片下载准备：返回框架文件的 name / total_size / sha256

        :param file_id: 框架 file_id（``ep:<sha256>``）
        :return: ``{name, total_size, sha256}``
        :raises FileError: 后端禁用 / 非框架 id
        :raises FileNotFoundError: file_id 未登记或已被清理
        """
        try:
            info = await self.resolve(file_id, "path")
        except ValueError:
            data_info = await self.resolve(file_id, "data")
            return {
                "name": data_info["name"],
                "total_size": len(data_info["data"]),
                "sha256": data_info["sha256"],
            }
        blob = Path(str(info["path"]))
        try:
            total_size = blob.stat().st_size
        except OSError as e:
            raise FileError(
                i18n.t("core.file.read_failed", path=str(blob), error=e)
            ) from e
        return {
            "name": info["name"],
            "total_size": total_size,
            "sha256": info["sha256"],
        }

    async def frag_get_transfer(self, file_id: str, offset: int, size: int) -> bytes:
        """
        分片下载传输：按偏移取一片（最后一片可小于 size）

        本地路径后端按偏移 seek/read 读取所需区间；不支持 ``path`` 方式的
        后端回退到全量 ``data``。

        :param file_id: 框架 file_id
        :param offset: 字节偏移
        :param size: 本次请求字节数
        :return: 本次分片字节
        :raises FileError: 后端禁用 / 非框架 id / 偏移越界
        :raises FileNotFoundError: file_id 未登记或已被清理
        """
        start = int(offset)
        want = max(0, int(size))
        try:
            info = await self.resolve(file_id, "path")
        except ValueError:
            payload = (await self.resolve(file_id, "data"))["data"]
            if start < 0 or start > len(payload):
                raise FileError(
                    i18n.t(
                        "core.file.frag_offset_invalid",
                        offset=start,
                        received=len(payload),
                    )
                ) from None
            return payload[start : start + want]
        blob = Path(str(info["path"]))
        try:
            total = blob.stat().st_size
            if start < 0 or start > total:
                raise FileError(
                    i18n.t(
                        "core.file.frag_offset_invalid",
                        offset=start,
                        received=total,
                    )
                )
            with blob.open("rb") as fh:
                fh.seek(start)
                return fh.read(want)
        except FileError:
            raise
        except OSError as e:
            raise FileError(
                i18n.t("core.file.read_failed", path=str(blob), error=e)
            ) from e

    def _frag_session(self, session: str) -> "dict[str, Any]":
        """{!--< internal-use >!--} 取未过期分片会话（调用方持锁）"""
        self._evict_frag_sessions()
        sess = self._frag_sessions.get(str(session))
        if sess is None:
            raise FileError(i18n.t("core.file.frag_session_unknown", session=session))
        return sess

    def _evict_frag_sessions(self) -> None:
        """{!--< internal-use >!--} 淘汰过期分片会话（调用方持锁）"""
        now = time.time()
        expired = [
            k for k, v in self._frag_sessions.items() if now - v["created"] > FILE_FRAG_SESSION_TTL_SECS
        ]
        for key in expired:
            del self._frag_sessions[key]

    def _backend(self) -> BaseFileBackend:
        """{!--< internal-use >!--} 取默认文件后端实例（首次调用时从注册表实例化）"""
        if self._backend_instance is None:
            cls = _REGISTRY.get(DEFAULT_FILE_BACKEND)
            if cls is None:
                raise FileError(
                    i18n.t(
                        "core.file.backend_unknown",
                        backend=DEFAULT_FILE_BACKEND,
                        available=", ".join(sorted(_REGISTRY)),
                    )
                )
            self._backend_instance = cls()
        return self._backend_instance

    def _max_file_bytes(self) -> int:
        """{!--< internal-use >!--} 读取单文件大小上限（字节；0 = 不限）"""
        raw = get_file_config().get("max_file_mb", DEFAULT_FILE_MAX_FILE_MB)
        try:
            max_file_mb = float(raw or 0)
        except (TypeError, ValueError):
            max_file_mb = DEFAULT_FILE_MAX_FILE_MB
        return int(max_file_mb * 1024 * 1024) if max_file_mb > 0 else 0

    @staticmethod
    def _parse_content_length(headers: Any) -> int | None:
        """{!--< internal-use >!--} 从响应头取 Content-Length（兼容大小写键）"""
        if headers is None:
            return None
        value: Any = None
        try:
            value = headers.get("content-length")
        except Exception:
            value = None
        if value is None:
            try:
                for key, item in headers.items():
                    if str(key).lower() == "content-length":
                        value = item
                        break
            except Exception:
                value = None
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _read_path_limited(source: Path, max_bytes: int) -> bytes:
        """{!--< internal-use >!--} 分块读取本地文件并在超限时提前拒绝"""
        try:
            size = source.stat().st_size
            if max_bytes > 0 and size > max_bytes:
                raise FileError(
                    i18n.t("core.file.max_file_exceeded", size=size, limit=max_bytes)
                )
            chunks: list[bytes] = []
            total = 0
            with source.open("rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if max_bytes > 0 and total > max_bytes:
                        raise FileError(
                            i18n.t(
                                "core.file.max_file_exceeded",
                                size=total,
                                limit=max_bytes,
                            )
                        )
                    chunks.append(chunk)
            return b"".join(chunks)
        except FileError:
            raise
        except OSError as e:
            raise FileError(
                i18n.t("core.file.read_failed", path=str(source), error=e)
            ) from e

    async def _acquire(
        self,
        *,
        type: str,
        url: str | None,
        path: str | None,
        data: bytes | None,
        headers: dict[str, str] | None,
        max_bytes: int = 0,
    ) -> bytes:
        """{!--< internal-use >!--} 按来源方式取得文件字节（url 下载 / path 读取 / data 直传）"""
        if type == "data":
            if data is None:
                raise ValueError("upload_file(type='data') requires data")
            if not isinstance(data, (bytes, bytearray, memoryview)):
                raise ValueError("upload_file data must be bytes")
            size = len(data)
            if max_bytes > 0 and size > max_bytes:
                raise FileError(
                    i18n.t("core.file.max_file_exceeded", size=size, limit=max_bytes)
                )
            return bytes(data)
        if type == "path":
            if not path:
                raise ValueError("upload_file(type='path') requires path")
            source = Path(str(path)).expanduser().resolve()
            if not source.is_file():
                raise FileNotFoundError(str(source))
            return self._read_path_limited(source, max_bytes)
        if type == "url":
            if not url:
                raise ValueError("upload_file(type='url') requires url")
            return await self._download(str(url), headers, max_bytes)
        raise ValueError(f"unsupported upload_file type: {type!r}")

    async def _download(
        self, url: str, headers: dict[str, str] | None, max_bytes: int = 0
    ) -> bytes:
        """{!--< internal-use >!--} 经框架 HTTP 客户端流式下载 URL 内容（边读边校验大小上限）"""
        client: Any = importlib.import_module("ErisPulse.Core").client
        stream: Any = getattr(client, "stream", None)
        try:
            if callable(stream):
                stream_cm: Any = stream(
                    "GET", url, headers=headers, timeout=FILE_DOWNLOAD_TIMEOUT_SECS
                )
                async with stream_cm as resp:
                    if int(resp.status) >= 400:
                        raise FileError(
                            i18n.t(
                                "core.file.download_failed",
                                url=url,
                                error=f"HTTP {resp.status}",
                            )
                        )
                    declared = self._parse_content_length(
                        getattr(resp, "headers", None)
                    )
                    if max_bytes > 0 and declared is not None and declared > max_bytes:
                        raise FileError(
                            i18n.t(
                                "core.file.max_file_exceeded",
                                size=declared,
                                limit=max_bytes,
                            )
                        )
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.iter_bytes():
                        if not chunk:
                            continue
                        total += len(chunk)
                        if max_bytes > 0 and total > max_bytes:
                            raise FileError(
                                i18n.t(
                                    "core.file.max_file_exceeded",
                                    size=total,
                                    limit=max_bytes,
                                )
                            )
                        chunks.append(chunk)
                    return b"".join(chunks)
            resp = await client.get(
                url, headers=headers, timeout=FILE_DOWNLOAD_TIMEOUT_SECS
            )
            if resp.status >= 400:
                raise FileError(
                    i18n.t("core.file.download_failed", url=url, error=f"HTTP {resp.status}")
                )
            declared = self._parse_content_length(getattr(resp, "headers", None))
            if max_bytes > 0 and declared is not None and declared > max_bytes:
                raise FileError(
                    i18n.t(
                        "core.file.max_file_exceeded",
                        size=declared,
                        limit=max_bytes,
                    )
                )
            payload = await resp.read()
            if max_bytes > 0 and len(payload) > max_bytes:
                raise FileError(
                    i18n.t(
                        "core.file.max_file_exceeded",
                        size=len(payload),
                        limit=max_bytes,
                    )
                )
            return payload
        except FileError:
            raise
        except ClientError as e:
            logger.warning(i18n.t("core.file.download_failed", url=url, error=e))
            raise FileError(i18n.t("core.file.download_failed", url=url, error=e)) from e


file = FileManager()

__all__ = [
    "BaseFileBackend",
    "FileConfig",
    "FileManager",
    "LocalFileBackend",
    "file",
    "get_registered_file_backends",
    "register_file_backend",
]
