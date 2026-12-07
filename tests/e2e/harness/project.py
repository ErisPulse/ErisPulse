"""端到端项目生成（pytest 侧）：在临时目录里铺一个结构真实的 ErisPulse 项目"""

import importlib
import shutil
from pathlib import Path

E2E_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = E2E_ROOT.parent.parent
PLUGIN_POOL = E2E_ROOT / "plugins"
INSTALLED_ROOT = E2E_ROOT / "installed_sources"
IGNORE = shutil.ignore_patterns("__pycache__")

BASE_CONFIG = """\
# 端到端场景生成的项目配置
[ErisPulse.server]
auto_start = false
"""

__all__ = ["INSTALLED_ROOT", "REPO_ROOT", "build_project", "load_scenario", "scenario_names"]


def scenario_names() -> list[str]:
    """全部场景模块名（tests/e2e/scenarios 下的非下划线开头模块）"""
    return sorted(p.stem for p in (E2E_ROOT / "scenarios").glob("*.py") if not p.stem.startswith("_"))


def load_scenario(name: str):
    """导入场景模块（只读取其 PLUGINS / SOURCES / CONFIG 声明，不执行场景）"""
    return importlib.import_module(f"tests.e2e.scenarios.{name}")


def extra_python_path(scenario) -> list[Path]:
    """场景声明的额外 ``sys.path`` 目录（``INSTALLED = True`` 时含已安装包的 site-packages）"""
    paths: list[Path] = []
    if getattr(scenario, "INSTALLED", False):
        paths.append(INSTALLED_ROOT / "site-packages")
    return paths


def build_project(root: Path, scenario) -> Path:
    """
    生成场景对应的真实项目

    :param root: 项目根目录（须不存在）
    :param scenario: 场景模块
    :return: 项目根目录
    """
    root.mkdir(parents=True)
    (root / "config").mkdir()
    config_text = BASE_CONFIG + getattr(scenario, "CONFIG", "")
    # 场景可声明 config_values()：在项目生成时求值，替换 CONFIG 里的占位符
    values = getattr(scenario, "config_values", None)
    if values is not None:
        for key, value in values().items():
            config_text = config_text.replace(key, str(value))
    (root / "config" / "config.toml").write_text(config_text, encoding="utf-8")
    plugins_dir = root / "plugins"
    plugins_dir.mkdir()
    for name in ("LoopbackAdapter", *getattr(scenario, "PLUGINS", ())):
        shutil.copytree(PLUGIN_POOL / name, plugins_dir / name, ignore=IGNORE)
    for dest, source in getattr(scenario, "SOURCES", {}).items():
        shutil.copytree(E2E_ROOT / source, root / dest, ignore=IGNORE)
    uploads = getattr(scenario, "UPLOADS", ())
    if uploads:
        prepare_installed()
        (root / "uploads").mkdir()
        for name in uploads:
            shutil.copy2(INSTALLED_ROOT / "dist" / name, root / "uploads" / name)
    return root


def prepare_installed() -> Path:
    """
    构建已安装包素材（wheel 与独立 site-packages），返回 site-packages 目录

    素材不存在时执行 :mod:`tests.e2e.installed_sources.build_scripts.make_wheels`。
    """
    site = INSTALLED_ROOT / "site-packages"
    if not (site / "ErisPulse_Greeter").is_dir():
        from tests.e2e.installed_sources.build_scripts import make_wheels

        make_wheels.main()
    return site
