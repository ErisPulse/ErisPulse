"""
epsdk create cli / driver 脚手架离线单元测试

覆盖：类型 choices 与交互编号同步、CLI 扩展与存储驱动骨架生成产物
（.format() + compile() 合法性、entry-points 声明、test extra / ruff /
conftest 口径）、生成代码离线干跑、driver client/server 类目的拒绝路径。
"""

import importlib
import json
import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path
from unittest.mock import patch

import pytest

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

from ErisPulse.CLI.commands import create as create_cmd

_NEW_I18N_KEYS = (
    "cli.create.select_type_cli",
    "cli.create.select_type_driver",
    "cli.create.driver_category_title",
    "cli.create.driver_category_storage",
    "cli.create.driver_category_client",
    "cli.create.driver_category_server",
    "cli.create.driver_category_help",
    "cli.create.driver_planned",
    "cli.create.cli_created",
    "cli.create.driver_created",
    "cli.create.cli_desc_prompt",
    "cli.create.cli_desc_placeholder",
    "cli.create.driver_desc_prompt",
    "cli.create.driver_desc_placeholder",
    "cli.create.edit_cli",
    "cli.create.edit_driver",
    "cli.create.install_dev_test",
    "cli.create.run_pytest",
    "cli.create.cli_try_hint",
    "cli.create.driver_enable_hint",
)


class _Args:
    """execute/_create_* 所需的最小参数形状（全字段齐备，不触发交互）"""

    create_type = None
    name = None
    description = "test project"
    author = "tester"
    email = "t@e.st"
    homepage = "https://example.com"
    output = "."
    force = False
    local = False
    template = "ws-server"
    driver_category = None


def _args(tmp_path: Path, **overrides) -> _Args:
    args = _Args()
    args.output = str(tmp_path)
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def _compile_tree(root: Path) -> None:
    """项目内全部 .py 产物编译合法（AGENTS 规则 10）"""
    files = sorted(root.rglob("*.py"))
    assert files
    for path in files:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")


def _load_pyproject(project: Path) -> dict:
    with (project / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


# ==================== 类型选择与交互编号 ====================


class TestTypeSelection:
    def test_positional_choices(self):
        parser = ArgumentParser()
        create_cmd.CreateCommand().add_arguments(parser)
        args = parser.parse_args(["cli"])
        assert args.create_type == "cli"
        action = next(a for a in parser._actions if a.dest == "create_type")
        assert action.choices == ["module", "adapter", "cli", "driver", "pack"]

    def test_driver_category_choices(self):
        parser = ArgumentParser()
        create_cmd.CreateCommand().add_arguments(parser)
        args = parser.parse_args(["driver", "--driver-category", "storage"])
        assert args.driver_category == "storage"
        action = next(a for a in parser._actions if a.dest == "driver_category")
        assert action.choices == list(create_cmd._DRIVER_CATEGORIES)
        assert parser.parse_args([]).driver_category is None

    @pytest.mark.parametrize(
        ("choice", "expected"),
        [(1, "module"), (2, "adapter"), (3, "cli"), (4, "driver"), (5, "pack")],
    )
    def test_interactive_numbering(self, choice, expected):
        with patch("rich.prompt.IntPrompt.ask", return_value=choice):
            assert create_cmd.CreateCommand()._interactive_select_type() == expected

    @pytest.mark.parametrize(
        ("choice", "expected"), [(1, "storage"), (2, "client"), (3, "server")]
    )
    def test_driver_category_numbering(self, choice, expected):
        with patch("rich.prompt.IntPrompt.ask", return_value=choice):
            assert create_cmd.CreateCommand()._select_driver_category() == expected

    def test_package_name_helper(self):
        assert create_cmd.CreateCommand._to_package_name("MyCommand") == "erispulse_my_command"
        assert create_cmd.CreateCommand._to_package_name("HTTPBot") == "erispulse_http_bot"


# ==================== CLI 扩展骨架 ====================


class TestCliScaffold:
    def test_generate_and_compile(self, tmp_path):
        args = _args(tmp_path, name="MyCommand")
        create_cmd.CreateCommand()._create_cli(args, "MyCommand")

        project = tmp_path / "MyCommand"
        pkg = project / "src" / "erispulse_my_command"
        assert (pkg / "__init__.py").is_file()
        assert (pkg / "command.py").is_file()
        assert (project / "tests" / "conftest.py").is_file()
        assert (project / "tests" / "test_command.py").is_file()
        assert (project / "tests" / "manual" / "preview.py").is_file()
        assert (project / "LICENSE").is_file()
        assert (project / "README.md").is_file()
        assert (project / ".gitignore").is_file()
        _compile_tree(project)

    def test_pyproject_declarations(self, tmp_path):
        args = _args(tmp_path, name="MyCommand")
        create_cmd.CreateCommand()._create_cli(args, "MyCommand")
        data = _load_pyproject(tmp_path / "MyCommand")

        eps = data["project"]["entry-points"]["erispulse.cli.commands"]
        assert eps == {"my_command": "erispulse_my_command.command:MyCommandCommand"}
        assert data["project"]["dependencies"] == []
        assert "pytest>=8" in data["project"]["optional-dependencies"]["test"]
        assert data["tool"]["ruff"]["target-version"] == "py310"
        assert data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == [
            "src/erispulse_my_command"
        ]
        conftest = (tmp_path / "MyCommand" / "tests" / "conftest.py").read_text(encoding="utf-8")
        assert 'collect_ignore = ["manual"]' in conftest

    def test_generated_command_dry_run(self, tmp_path, capsys):
        args = _args(tmp_path, name="MyCommand")
        create_cmd.CreateCommand()._create_cli(args, "MyCommand")
        code = (tmp_path / "MyCommand" / "src" / "erispulse_my_command" / "command.py").read_text(
            encoding="utf-8"
        )
        namespace: dict = {}
        exec(compile(code, "<generated:command>", "exec"), namespace)
        cmd = namespace["MyCommandCommand"]()
        assert cmd.name == "my_command"
        assert cmd.category == "misc"

        capsys.readouterr()  # 丢弃脚手架生成过程的输出，只留命令执行输出
        cmd.execute(Namespace(name="world", lang="en", json=True))
        payload = json.loads(capsys.readouterr().out)
        assert payload["greeting"] == "Hello, world"
        assert payload["framework"]

        # 五语言键表齐备，缺语言回落 en
        table = namespace["_I18N"]["greeting"]
        for lang in ("zh-CN", "zh-TW", "en", "ja", "ru"):
            assert table.get(lang)
        assert namespace["_t"]("greeting", "xx", name="X") == "Hello, X"

    def test_execute_dispatch_cli(self, tmp_path):
        args = _args(tmp_path, create_type="cli", name="MyCommand")
        create_cmd.CreateCommand().execute(args)
        assert (tmp_path / "MyCommand" / "src" / "erispulse_my_command" / "command.py").is_file()


# ==================== 存储驱动骨架 ====================


class TestDriverStorageScaffold:
    def test_generate_and_compile(self, tmp_path):
        args = _args(tmp_path, name="MyStorage")
        create_cmd.CreateCommand()._create_driver_storage(args, "MyStorage")

        project = tmp_path / "MyStorage"
        pkg = project / "src" / "erispulse_my_storage"
        assert (pkg / "__init__.py").is_file()
        assert (pkg / "driver.py").is_file()
        assert (project / "tests" / "conftest.py").is_file()
        assert (project / "tests" / "test_driver.py").is_file()
        assert (project / "LICENSE").is_file()
        assert (project / "README.md").is_file()
        assert (project / ".gitignore").is_file()
        _compile_tree(project)

    def test_pyproject_declarations(self, tmp_path):
        args = _args(tmp_path, name="MyStorage")
        create_cmd.CreateCommand()._create_driver_storage(args, "MyStorage")
        data = _load_pyproject(tmp_path / "MyStorage")

        eps = data["project"]["entry-points"]["erispulse.driver.storage"]
        assert eps == {"my_storage": "erispulse_my_storage"}
        assert f"ErisPulse>={create_cmd._DRIVER_MIN_SDK_VERSION},<3" in data["project"]["dependencies"]
        assert "pytest>=8" in data["project"]["optional-dependencies"]["test"]
        assert data["tool"]["ruff"]["target-version"] == "py310"

    def test_generated_driver_dry_run(self, tmp_path, monkeypatch):
        args = _args(tmp_path, name="MyStorage")
        create_cmd.CreateCommand()._create_driver_storage(args, "MyStorage")
        project = tmp_path / "MyStorage"
        monkeypatch.syspath_prepend(str(project / "src"))
        for name in ("erispulse_my_storage", "erispulse_my_storage.driver"):
            sys.modules.pop(name, None)
        tpl = importlib.import_module("erispulse_my_storage")
        storage_mod = importlib.import_module("ErisPulse.Core.storage")
        try:
            # __init__ 导入即注册（注册名 = 方言名）
            assert "my_storage" in storage_mod.get_registered_backends()

            dialect = tpl.MyStorageDialect()
            assert dialect.name == "my_storage"
            assert dialect.translate_sql("SELECT ?") == "SELECT ?"
            cfg = tpl.MyStorageConfig()
            assert cfg.host == "127.0.0.1"
            assert cfg.port == 5432
            assert tpl.MyStorageStorage.ConfigClass is tpl.MyStorageConfig
            assert tpl.MyStorageStorage.I18nClass is tpl.MyStorageI18nKeys

            # 五语言翻译键齐备
            for attr in ("host", "port", "database"):
                key = getattr(tpl.MyStorageI18nKeys, attr)
                for lang in ("zh-CN", "zh-TW", "en", "ja", "ru"):
                    assert key.translations.get(lang), f"{attr} 缺 {lang}"
        finally:
            storage_mod._REGISTRY.pop("my_storage", None)
            from ErisPulse.Core.i18n import i18n

            try:
                i18n.unregister_domain("storage.my_storage")
            except Exception:
                pass
            for name in ("erispulse_my_storage", "erispulse_my_storage.driver"):
                sys.modules.pop(name, None)

    def test_execute_dispatch_driver_storage(self, tmp_path):
        args = _args(
            tmp_path, create_type="driver", driver_category="storage", name="MyStorage"
        )
        create_cmd.CreateCommand().execute(args)
        assert (tmp_path / "MyStorage" / "src" / "erispulse_my_storage" / "driver.py").is_file()

    def test_interactive_category_storage(self, tmp_path):
        args = _args(tmp_path, create_type="driver", name="MyStorage")
        with patch("rich.prompt.IntPrompt.ask", return_value=1):
            create_cmd.CreateCommand().execute(args)
        assert (tmp_path / "MyStorage" / "pyproject.toml").is_file()


# ==================== client / server 拒绝路径 ====================


class TestDriverPlannedCategories:
    @pytest.mark.parametrize("category", ["client", "server"])
    def test_explicit_category_rejected(self, tmp_path, category):
        args = _args(
            tmp_path, create_type="driver", driver_category=category, name="MyStorage"
        )
        with pytest.raises(SystemExit) as exc:
            create_cmd.CreateCommand().execute(args)
        assert exc.value.code == 0
        assert not (tmp_path / "MyStorage").exists()
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize("choice", [2, 3])
    def test_interactive_category_rejected(self, tmp_path, choice):
        args = _args(tmp_path, create_type="driver", name="MyStorage")
        with (
            patch("rich.prompt.IntPrompt.ask", return_value=choice),
            pytest.raises(SystemExit) as exc,
        ):
            create_cmd.CreateCommand().execute(args)
        assert exc.value.code == 0
        assert list(tmp_path.iterdir()) == []


# ==================== i18n 五语言同步 ====================


class TestI18nKeys:
    @pytest.mark.parametrize("lang", ["zh_cn", "zh_tw", "en", "ja", "ru"])
    def test_new_keys_present(self, lang):
        mod = importlib.import_module(f"ErisPulse.CLI.i18n.locales.{lang}")
        for key in _NEW_I18N_KEYS:
            assert mod.TRANSLATIONS.get(key), f"{lang} 缺 {key}"

    def test_driver_categories_constant(self):
        assert create_cmd._DRIVER_CATEGORIES == ("storage", "client", "server")
