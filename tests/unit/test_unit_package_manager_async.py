"""
PackageManager 异步包装方法单元测试

覆盖：远程包列表 / PyPI 版本查询经线程池执行器委托同步实现；同步实现抛错时
返回 None / 空列表，不向外抛。
"""

from unittest.mock import patch

import pytest

from ErisPulse.CLI.utils import PackageManager


@pytest.fixture
def pm():
    return PackageManager()


class TestAsyncWrappers:
    """异步方法仅做执行器委托与异常兜底，逻辑由同步实现承担"""

    async def test_fetch_remote_packages_delegates_to_executor(self, pm):
        with patch.object(pm, "_fetch_remote_packages_sync", return_value={"modules": {}}) as sync:
            assert await pm._fetch_remote_packages("https://example.com/list.json") == {"modules": {}}

        sync.assert_called_once_with("https://example.com/list.json")

    async def test_fetch_remote_packages_failure_returns_none(self, pm):
        with patch.object(pm, "_fetch_remote_packages_sync", side_effect=RuntimeError("offline")):
            assert await pm._fetch_remote_packages("https://example.com/list.json") is None

    async def test_get_pypi_package_version_delegates_to_executor(self, pm):
        with patch.object(pm, "_get_pypi_version_sync", return_value="2.13.0") as sync:
            version = await pm._get_pypi_package_version("ErisPulse", force_refresh=True)

        assert version == "2.13.0"
        sync.assert_called_once_with("ErisPulse")

    async def test_get_pypi_package_version_failure_returns_none(self, pm):
        with patch.object(pm, "_get_pypi_version_sync", side_effect=RuntimeError("offline")):
            version = await pm._get_pypi_package_version("ErisPulse", force_refresh=True)

        assert version is None

    async def test_get_pypi_versions_delegates_to_executor(self, pm):
        versions = [{"version": "2.13.0"}, {"version": "2.12.3"}]
        with patch.object(pm, "_get_pypi_versions_sync", return_value=versions) as sync:
            assert await pm.get_pypi_versions() == versions

        sync.assert_called_once_with()

    async def test_get_pypi_versions_failure_returns_empty(self, pm):
        with (
            patch.object(pm, "_get_pypi_versions_sync", side_effect=RuntimeError("offline")),
            patch("ErisPulse.CLI.utils.package_manager.console") as console,
        ):
            assert await pm.get_pypi_versions() == []

        console.print.assert_called_once()
