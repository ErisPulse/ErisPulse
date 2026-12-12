# `ErisPulse.Core.storage.postgres` 模块

---

## 模块概述


ErisPulse PostgreSQL 存储后端兼容垫片

实现位于独立包 ``ErisPulse-Storage-Postgres``（导入名 ``erispulse_storage_postgres``）；
本模块 re-export 其符号，保留 ``ErisPulse.Core.storage.postgres`` 旧导入路径。
独立包未安装时导入本模块抛 ImportError 并附安装指引。

---
