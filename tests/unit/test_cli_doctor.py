"""doctor 命令安全体检项与诊断项收集测试"""

import platform
import sys

import pytest

from ErisPulse.CLI.commands.doctor import DoctorCommand


@pytest.fixture
def doctor() -> DoctorCommand:
    return DoctorCommand()


def test_security_rows_warn_on_default_host(doctor, tmp_path):
    """默认 0.0.0.0 监听 → 两条 WARN（监听 + 文档端点）"""
    cfg = tmp_path / "config.toml"
    cfg.write_text('[ErisPulse.server]\nhost = "0.0.0.0"\n', encoding="utf-8")
    rows = doctor._security_rows(cfg)
    assert len(rows) == 2
    assert all(status == doctor._warn() for status, _, _ in rows)


def test_security_rows_ok_on_local_host(doctor, tmp_path):
    """显式回环地址 → 两条 OK"""
    cfg = tmp_path / "config.toml"
    cfg.write_text('[ErisPulse.server]\nhost = "127.0.0.1"\n', encoding="utf-8")
    rows = doctor._security_rows(cfg)
    assert len(rows) == 2
    assert all(status == doctor._status(True) for status, _, _ in rows)
    assert "127.0.0.1" in rows[0][2]


def test_security_rows_defaults_without_config(doctor, tmp_path):
    """配置文件缺失 → 按框架默认值（0.0.0.0）警示"""
    rows = doctor._security_rows(tmp_path / "missing.toml")
    assert len(rows) == 2
    assert rows[0][0] == doctor._warn()


def test_security_rows_unreadable_config(doctor, tmp_path):
    """配置不可读 → 单条跳过警示，不抛异常"""
    cfg = tmp_path / "config.toml"
    cfg.write_text("not [valid toml", encoding="utf-8")
    rows = doctor._security_rows(cfg)
    assert len(rows) == 1
    assert rows[0][0] == doctor._warn()


def test_collect_diagnosis_reports_python_and_missing_config(doctor, tmp_path, monkeypatch):
    """环境探测项全部桩化：Python 版本行 OK，配置缺失计入失败项并进入修复上下文"""
    from ErisPulse.CLI.commands import doctor as doctor_module
    from ErisPulse.CLI.i18n import i18n
    from ErisPulse.CLI.utils import config_wizard
    from ErisPulse.CLI.utils.package_manager import PythonSource

    class _PackageManager:
        def _get_uv_command(self):
            return ["uv"]

        def _get_target_python(self):
            return "py311"

        async def get_remote_packages(self):
            return {"modules": {"a": {}}, "adapters": {}}

        def _get_system_proxy(self):
            return None

    doctor.package_manager = _PackageManager()
    monkeypatch.setattr(doctor, "_resolve_python_chain", list)
    monkeypatch.setattr(doctor, "_uv_project_rows", list)
    monkeypatch.setattr(doctor, "_scan_config_pollution", lambda path: [])
    monkeypatch.setattr(
        doctor_module, "resolve_target_python", lambda base: ("py311", PythonSource.ENV_VAR)
    )
    monkeypatch.setattr(config_wizard, "load_config_targets", list)
    monkeypatch.chdir(tmp_path)

    rows, failed, fix_context = doctor._collect_diagnosis()

    assert rows[0] == (
        doctor._status(True),
        i18n.t("cli.doctor.python"),
        f"{platform.python_version()} ({sys.executable})",
    )
    assert failed is True
    assert fix_context["config_missing"] is True
    assert fix_context["config_path"] == doctor_module.Path("config") / "config.toml"
