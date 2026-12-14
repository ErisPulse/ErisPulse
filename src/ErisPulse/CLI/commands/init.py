"""
Init 命令实现

交互式初始化 ErisPulse 项目
"""

import asyncio
import concurrent.futures
import re
import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path

from rich.text import Text

from ..base import Command
from ..console import console
from ..constants import CLI_FETCH_METADATA_TIMEOUT_SECS, INIT_ERISPULSE_DEPENDENCY
from ..i18n import i18n
from ..utils import PackageManager
from ..utils.display import _input, prompt_validated, section_header
from ..utils.interactive import confirm, select
from ..utils.package_manager import (
    append_pyproject_dependencies,
    create_project_venv,
    resolve_target_python,
    uv_add,
    warn_if_uv_isolated,
)
from ..utils.scaffold_text import ScaffoldText


def _validate_project_name(name: str) -> bool:
    """项目名称校验：仅允许字母、数字、下划线、连字符和点号"""
    return bool(name) and all(c.isalnum() or c in ("_", "-", ".") for c in name)


def _validate_project_path(value: str) -> bool:
    """项目路径校验：末段（项目名）须为合法名称，父目录部分不限制"""
    from pathlib import PurePath

    if not value or value.strip() != value:
        return False
    try:
        Path(value)
    except (ValueError, OSError):
        return False
    return _validate_project_name(PurePath(value).name)


class InitCommand(Command):
    """
    init 命令

    交互式初始化 ErisPulse 项目
    """

    name = "init"
    description = i18n.t("cli.init.description")
    aliases = []
    category = "project"

    def __init__(self):
        """
        初始化 InitCommand 实例，创建包管理器
        """
        self.package_manager = PackageManager()

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "path",
            nargs="?",
            default=None,
            help=i18n.t("cli.init.path_help"),
        )
        parser.add_argument("--project-name", "-n", help=i18n.t("cli.init.name_help"))
        parser.add_argument("--quick", "-q", action="store_true", help=i18n.t("cli.init.quick_help"))
        parser.add_argument("--force", "-f", action="store_true", help=i18n.t("cli.init.force_help"))
        parser.add_argument(
            "--here",
            action="store_true",
            help=i18n.t("cli.init.here_help"),
        )
        parser.add_argument("--no-uv", action="store_true", help=i18n.t("cli.init.nouv_help"))
        parser.add_argument("--no-venv", action="store_true", help=i18n.t("cli.init.novenv_help"))
        parser.add_argument(
            "--path",
            dest="path_dir",
            default=None,
            help=i18n.t("cli.init.path_dir_help"),
        )
        parser.add_argument(
            "--adapter",
            "-a",
            action="append",
            default=None,
            help=i18n.t("cli.init.adapter_help"),
        )

    def execute(self, args: Namespace) -> None:
        self.no_uv = getattr(args, "no_uv", False)
        self.no_venv = getattr(args, "no_venv", False)
        here = getattr(args, "here", False)
        path_arg = getattr(args, "path", None)
        path_dir = getattr(args, "path_dir", None)

        # uv 隔离环境检测：无项目的 `uv run` 语义下安装的包不会持久化
        warn_if_uv_isolated()

        # 解析创建位置与项目名（优先级：--here > 位置 path > --path/-n > 交互）
        target_dir: Path | None = None
        project_name = args.project_name

        if path_dir:
            target_dir = Path(path_dir)
        if path_arg:
            p = Path(path_arg)
            if project_name is None:
                project_name = p.name
            if target_dir is None and str(p.parent) not in (".", ""):
                target_dir = p.parent

        create_venv = not self.no_venv
        adapter_preset = self._parse_adapter_preset(getattr(args, "adapter", None))

        if args.quick:
            if here:
                name = project_name or Path.cwd().name
                success = self._init_project(
                    name, adapter_preset, in_current_dir=True, create_venv=create_venv
                )
                if success and adapter_preset:
                    self._apply_adapter_preset(Path(), adapter_preset)
            elif project_name:
                success = self._init_project(
                    project_name, adapter_preset, target_dir=target_dir, create_venv=create_venv
                )
                if success and adapter_preset:
                    project_path = (Path(target_dir) if target_dir else Path()) / project_name
                    self._apply_adapter_preset(project_path, adapter_preset)
            else:
                success = self._interactive_init(
                    args.project_name,
                    args.force,
                    here,
                    target_dir=target_dir,
                    create_venv=create_venv,
                    adapter_preset=adapter_preset,
                )
        else:
            success = self._interactive_init(
                project_name,
                args.force,
                here,
                target_dir=target_dir,
                create_venv=create_venv,
                adapter_preset=adapter_preset,
            )

        if success:
            console.print(f"[success]  {i18n.t('cli.init.complete')}[/]")
        else:
            console.print(f"[error]  {i18n.t('cli.init.failed')}[/]")
            sys.exit(1)

    def _init_project(
        self,
        project_name: str,
        adapter_list: list | None = None,
        target_dir: Path | None = None,
        create_venv: bool = True,
        git_init: bool = False,
        in_current_dir: bool = False,
    ) -> bool:
        """
        创建项目目录结构并生成配置文件、依赖清单与虚拟环境

        :param project_name: [str] 项目名称
        :param adapter_list: [list] 适配器名称列表 (默认: None)
        :param target_dir: [Path | None] 项目父目录 (默认: None，即当前目录)
        :param create_venv: [bool] 是否创建虚拟环境并安装依赖 (默认: True)
        :param git_init: [bool] 是否初始化 git 仓库 (默认: False)
        :param in_current_dir: [bool] 是否在当前目录初始化 (默认: False)
        :return: [bool] 初始化成功返回 True，失败返回 False
        """
        if in_current_dir:
            project_path = Path()
            display_name = project_name or Path.cwd().name
        else:
            if not _validate_project_name(project_name):
                console.print(f"[error]  {i18n.t('cli.init.invalid_name')}[/]")
                return False

            if target_dir is not None:
                target_dir = Path(target_dir)
                target_dir.mkdir(parents=True, exist_ok=True)
                project_path = target_dir / project_name
            else:
                project_path = Path(project_name)
            display_name = project_name

            if project_path.exists():
                if project_path.is_dir():
                    console.print(f"[warning]  {i18n.t('cli.init.dir_exists', name=project_name)}[/]")
                else:
                    console.print(f"[error]  {i18n.t('cli.init.file_exists_not_dir', name=project_name)}[/]")
                    return False
            else:
                project_path.mkdir(parents=True, exist_ok=True)
                console.print(f"[success]  {i18n.t('cli.init.created_dir', name=project_name)}[/]")

        try:
            # 生成物文案（config 注释 / main docstring / .gitignore 分节 /
            # README）跟随 CLI 语言；缺失键回退英文
            st = ScaffoldText()
            for dir_name in ["config", "logs"]:
                (project_path / dir_name).mkdir(exist_ok=True)
            # SSL 证书默认目录：跟随项目运行目录走，配置里用相对路径引用
            ssl_dir = project_path / "config" / "ssl"
            ssl_dir.mkdir(exist_ok=True)
            for ssl_name in ("cert.pem", "key.pem"):
                ssl_file = ssl_dir / ssl_name
                if not ssl_file.exists():
                    ssl_file.write_text(
                        st.t("init.ssl_placeholder") + "\n",
                        encoding="utf-8",
                    )

            config_file = project_path / "config" / "config.toml"
            if not config_file.exists():
                with config_file.open("w", encoding="utf-8") as f:
                    f.write(st.initial_config_toml())

            # 配置目录自带 .gitignore：配置含令牌等敏感信息，全部文件不入库
            # （规则仅一行 *——忽略文件自身也在排除范围内）
            config_gitignore = project_path / "config" / ".gitignore"
            if not config_gitignore.exists():
                with config_gitignore.open("w", encoding="utf-8") as f:
                    f.write(
                        "# ErisPulse: sensitive config — keep out of VCS / 配置含敏感信息，全部不入库\n"
                        "*\n"
                    )

            example_file = project_path / "config" / "config.full.example"
            if not example_file.exists():
                with example_file.open("w", encoding="utf-8") as f:
                    f.write(self._get_full_example_config(adapter_list))

            main_file = project_path / "main.py"
            if not main_file.exists():
                with main_file.open("w", encoding="utf-8") as f:
                    f.write(st.t("init.main_docstring", display_name=display_name) + "\n")
                    f.write("import asyncio\n")
                    f.write("from ErisPulse import sdk\n\n")
                    f.write("async def main():\n")
                    f.write("    await sdk.run(keep_running=True)\n\n")
                    f.write('if __name__ == "__main__":\n')
                    f.write("    asyncio.run(main())\n")

            # ---- pyproject.toml（依赖清单）----
            pyproject_file = project_path / "pyproject.toml"
            if not pyproject_file.exists():
                pkg_name = re.sub(r"[^a-zA-Z0-9_.]", "_", display_name)
                with pyproject_file.open("w", encoding="utf-8") as f:
                    f.write("[project]\n")
                    f.write(f'name = "{pkg_name}"\n')
                    f.write('version = "0.1.0"\n')
                    f.write('description = "ErisPulse project"\n')
                    f.write('requires-python = ">=3.10"\n')
                    # 适配器依赖不在此处写入：骨架阶段尚无别名→真包名解析
                    # （短名会让后续 uv 解析直接失败），依赖由适配器安装
                    # 成功后经 append_pyproject_dependencies / uv add 补写
                    f.write("dependencies = [\n")
                    f.write(f'    "{INIT_ERISPULSE_DEPENDENCY}",\n')
                    f.write("]\n")
                console.print(f"[success]  {i18n.t('cli.init.pyproject_created')}[/]")

            # ---- .gitignore ----
            gitignore_file = project_path / ".gitignore"
            if not gitignore_file.exists():
                with gitignore_file.open("w", encoding="utf-8") as f:
                    f.write(
                        "# Python\n"
                        "__pycache__/\n"
                        "*.py[cod]\n"
                        "*$py.class\n"
                        "build/\n"
                        "dist/\n"
                        "*.egg-info/\n"
                        ".eggs/\n"
                        "\n"
                        f"{st.t('init.gitignore_section_venv')}\n"
                        ".venv/\n"
                        "venv/\n"
                        "env/\n"
                        ".env\n"
                        "\n"
                        f"{st.t('init.gitignore_section_cache')}\n"
                        ".pytest_cache/\n"
                        ".mypy_cache/\n"
                        ".ruff_cache/\n"
                        ".coverage\n"
                        "coverage.xml\n"
                        "htmlcov/\n"
                        "\n"
                        f"{st.t('init.gitignore_section_runtime')}\n"
                        "config/\n"
                        "logs/\n"
                        ".erispulse/\n"
                        "\n"
                        f"{st.t('init.gitignore_section_editor')}\n"
                        ".idea/\n"
                        ".vscode/\n"
                        "*.swp\n"
                        ".DS_Store\n"
                    )
                console.print(f"[success]  {i18n.t('cli.init.gitignore_created')}[/]")

            # ---- README.md ----
            readme_file = project_path / "README.md"
            if not readme_file.exists():
                with readme_file.open("w", encoding="utf-8") as f:
                    f.write(st.t("init.readme_body", display_name=display_name))
                console.print(f"[success]  {i18n.t('cli.init.readme_created')}[/]")

            # ---- 虚拟环境与依赖安装 ----
            if create_venv:
                console.print(f"[info]  {i18n.t('cli.init.venv_creating')}[/]")
                venv_python = None
                if uv_add(project_path, [INIT_ERISPULSE_DEPENDENCY]):
                    # uv add 自动创建 .venv、安装依赖并写入 pyproject 依赖清单
                    venv_python = resolve_target_python(project_path)[0]
                    console.print(f"[success]  {i18n.t('cli.init.venv_created')}[/]")
                    console.print(f"[success]  {i18n.t('cli.init.deps_installed')}[/]")
                else:
                    venv_python = create_project_venv(project_path)
                    if venv_python:
                        console.print(f"[success]  {i18n.t('cli.init.venv_created')}[/]")
                        pm = PackageManager(python_executable=venv_python)
                        if pm.install_package([INIT_ERISPULSE_DEPENDENCY]):
                            append_pyproject_dependencies(project_path, [INIT_ERISPULSE_DEPENDENCY])
                            console.print(f"[success]  {i18n.t('cli.init.deps_installed')}[/]")
                        else:
                            console.print(
                                f"[warning]  {i18n.t('cli.init.deps_failed', packages='erispulse')}[/]"
                            )
                    else:
                        console.print(f"[warning]  {i18n.t('cli.init.venv_failed')}[/]")
                self._project_python = venv_python
                self._project_path = project_path

            # ---- git 仓库 ----
            if git_init:
                import shutil as _shutil
                import subprocess as _subprocess

                if _shutil.which("git") is None:
                    console.print(
                        f"[warning]  {i18n.t('cli.init.git_not_found')}[/]"
                    )
                else:
                    result = _subprocess.run(
                        ["git", "init"],
                        cwd=str(project_path),
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if result.returncode == 0:
                        console.print(f"[success]  {i18n.t('cli.init.git_inited')}[/]")
                    else:
                        console.print(
                            f"[warning]  {i18n.t('cli.init.git_failed', error=(result.stderr or result.stdout).strip()[:120])}[/]"
                        )

            console.print(f"[success]  {i18n.t('cli.init.display_success', name=display_name)}[/]")
            console.print()
            console.print(Text(i18n.t("cli.create.next_steps"), style="bold"))
            if in_current_dir:
                console.print(f"    · {i18n.t('cli.init.edit_config', path='config/config.toml')}")
                console.print(f"    · {i18n.t('cli.init.run_direct')}")
            else:
                display_dir = display_name if target_dir is None else str(Path(target_dir) / display_name)
                console.print(f"    · {i18n.t('cli.init.edit_config', path=f'{display_dir}/config/config.toml')}")
                console.print(f"    · {i18n.t('cli.init.cd_and_run', dir=display_dir)}")
            return True

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.init.init_project_failed', error=e)}[/]")
            return False

    @staticmethod
    def _get_full_example_config(adapter_list=None):
        """
        生成完整的配置示例文本

        生成逻辑收归 ``ErisPulse.runtime.example_config``（框架运行与 CLI 共用：
        含自维护首行标记、静态框架段与已安装组件声明式段）。此处仅保留调用入口。

        :param adapter_list: [list] 适配器名称列表 (默认: None)
        :return: [str] 完整配置示例字符串
        """
        from ErisPulse.runtime.example_config import render_full_example

        return render_full_example(adapter_list=adapter_list)


    async def _fetch_available_adapters(self):
        """
        获取可用的适配器列表

        :return: [dict] 适配器名称到描述的映射，获取失败时返回内置默认列表
        """
        try:
            remote_packages = await self.package_manager.get_remote_packages()
            adapters = {}
            for name, info in remote_packages.get("adapters", {}).items():
                adapters[name] = info.get("description", "")
            if adapters:
                return adapters
        except Exception as e:
            console.print(f"[warning]  {i18n.t('cli.init.fetch_remote_failed', error=e)}[/]")

        return {
            "yunhu": i18n.t("cli.init.adapter_desc_yunhu"),
            "telegram": i18n.t("cli.init.adapter_desc_telegram"),
            "onebot11": i18n.t("cli.init.adapter_desc_onebot11"),
            "email": i18n.t("cli.init.adapter_desc_email"),
        }

    @staticmethod
    def _parse_adapter_preset(raw) -> list:
        """
        解析 ``--adapter`` 参数为去重的适配器名列表

        支持重复传参与逗号分隔两种写法（``-a yunhu -a telegram`` 等价于
        ``-a yunhu,telegram``）；空片段与重复名自动剔除，保持首现顺序。

        :param raw: [list|None] argparse append 收集到的原始值列表
        :return: [list] 去重后的适配器名称列表（无传参时为空列表）
        """
        if not raw:
            return []
        names: list = []
        for item in raw:
            for name in str(item).split(","):
                name = name.strip()
                if name and name not in names:
                    names.append(name)
        return names

    def _apply_adapter_preset(self, project_path: Path, adapter_names: list):
        """
        应用 ``--adapter`` 预选：启用状态开关并安装到项目环境

        显式传参视为同意安装，不再询问；安装后的配置向导仅在可交互
        环境衔接（``_install_adapters`` 内部已守卫）。

        :param project_path: [Path] 项目路径（配置文件重定向目标）
        :param adapter_names: [list] 适配器名称列表（去重、非空）
        """
        from ErisPulse import config
        from ErisPulse.Core.config import quote_config_path
        from ErisPulse.Core.constants import CONFIG_KEY_ADAPTER_STATUS

        config_file = Path(project_path) / "config" / "config.toml"
        config.CONFIG_FILE = str(config_file)
        config.reload()

        for name in adapter_names:
            config.setConfig(quote_config_path(CONFIG_KEY_ADAPTER_STATUS, name), True)
        config.force_save()
        console.print(
            f"[dim]  {i18n.t('cli.init.adapters_enabled', count=len(adapter_names))}[/]"
        )

        self._install_adapters(adapter_names)

    def _interactive_init(
        self,
        project_name: str | None = None,
        force: bool = False,
        here: bool = False,
        target_dir: Path | None = None,
        create_venv: bool = True,
        adapter_preset: list | None = None,
    ) -> bool:
        """
        交互式初始化项目，引导用户配置项目位置及基本参数

        :param project_name: [str] 项目名称 (默认: None)
        :param force: [bool] 是否强制覆盖已存在目录 (默认: False)
        :param here: [bool] 是否在当前目录初始化 (默认: False)
        :param target_dir: [Path | None] 项目父目录 (默认: None)
        :param create_venv: [bool] 是否创建虚拟环境并安装依赖 (默认: True)
        :param adapter_preset: [list] ``--adapter`` 预选的适配器列表，传入时
            跳过适配器问询与选择 (默认: None)
        :return: [bool] 初始化成功返回 True，失败返回 False
        """
        try:
            in_current_dir = here
            if not here:
                section_header(i18n.t("cli.init.location_section"))
                console.print(
                    f"    [bold]1.[/] {i18n.t('cli.init.location_option_current')}   [dim]— {i18n.t('cli.init.location_desc_current')}[/]"
                )
                console.print(
                    f"    [bold]2.[/] {i18n.t('cli.init.location_option_new')}     [dim]— {i18n.t('cli.init.location_desc_new')}[/]"
                )
                console.print()
                location_choice = int(
                    select(
                        i18n.t("cli.create.select_prompt"), choices=["1", "2"], default="2"
                    )
                )
                console.print()
                in_current_dir = location_choice == 1

            if in_current_dir:
                default_name = Path.cwd().name
                project_name = prompt_validated(
                    i18n.t("cli.init.name_prompt"),
                    default=project_name or default_name,
                    validate=_validate_project_name,
                    error_msg=i18n.t("cli.init.name_error"),
                )
                project_path = Path()
            else:
                project_name = prompt_validated(
                    i18n.t("cli.init.name_with_path_hint"),
                    default=project_name or "my_erispulse_project",
                    validate=_validate_project_path,
                    error_msg=i18n.t("cli.init.name_error"),
                )
                p = Path(project_name)
                if target_dir is None and str(p.parent) not in (".", ""):
                    target_dir = p.parent
                project_name = p.name
                project_path = (Path(target_dir) if target_dir else Path()) / project_name
                if project_path.exists() and not force:
                    if not confirm(
                        f"  [cyan]{i18n.t('cli.init.dir_overwrite_prompt', name=project_name)}[/]",
                        default=False,
                    ):
                        console.print(f"[info]  {i18n.t('cli.init.cancelled')}[/]")
                        return False

            # 虚拟环境与 git 仓库问询
            if not getattr(self, "no_venv", False):
                create_venv = confirm(
                    f"  [cyan]{i18n.t('cli.init.venv_prompt')}[/]", default=True
                )
            git_init = confirm(
                f"  [cyan]{i18n.t('cli.init.git_prompt')}[/]", default=False
            )

            if not self._init_project(
                project_name,
                list(adapter_preset or []),
                target_dir=target_dir,
                create_venv=create_venv,
                git_init=git_init,
                in_current_dir=in_current_dir,
            ):
                return False

            from ErisPulse import config

            project_config_path = project_path / "config" / "config.toml"
            config.CONFIG_FILE = str(project_config_path)
            config.reload()

            section_header(i18n.t("cli.init.basic_config"))

            current_level = config.getConfig("ErisPulse.logger.level", "INFO")
            console.print(f"  {i18n.t('cli.init.log_level')} [dim]({current_level})[/]")
            new_level = _input(">")
            if new_level and new_level.upper() in [
                "DEBUG",
                "INFO",
                "WARNING",
                "ERROR",
                "CRITICAL",
            ]:
                config.setConfig("ErisPulse.logger.level", new_level.upper())

            current_host = config.getConfig("ErisPulse.server.host", "0.0.0.0")
            console.print(f"  {i18n.t('cli.init.listen_host')} [dim]({current_host})[/]")
            new_host = _input(">")
            if new_host:
                config.setConfig("ErisPulse.server.host", new_host)

            current_port = str(config.getConfig("ErisPulse.server.port", 8000))
            console.print(f"  {i18n.t('cli.init.listen_port')} [dim]({current_port})[/]")
            new_port = _input(">")
            while new_port:
                try:
                    config.setConfig("ErisPulse.server.port", int(new_port))
                    break
                except ValueError:
                    console.print(f"[warning]  {i18n.t('cli.init.invalid_port', port=new_port)}[/]")
                    new_port = _input(">")

            if adapter_preset:
                # 显式预选：跳过问询与列表选择，直接启用并安装
                self._apply_adapter_preset(project_path, adapter_preset)
            elif confirm(
                f"\n  [cyan]{i18n.t('cli.init.configure_adapters_prompt')}[/]",
                default=True,
            ):
                self._configure_adapters(project_path)

            config.force_save()
            return True

        except Exception as e:
            console.print(f"[error]  {i18n.t('cli.init.init_failed', error=e)}[/]")
            return False

    def _configure_adapters(self, project_path: Path):
        """
        交互式配置适配器

        :param project_path: [Path] 项目路径
        """
        from ErisPulse import config
        from ErisPulse.Core.config import quote_config_path
        from ErisPulse.Core.constants import CONFIG_KEY_ADAPTER_STATUS

        with console.status(f"[bold green]{i18n.t('cli.init.fetching_adapters')}...", spinner="dots"):
            try:
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(asyncio.run, self._fetch_available_adapters())
                    adapters = future.result(timeout=CLI_FETCH_METADATA_TIMEOUT_SECS)
            except Exception as e:
                console.print(f"[error]  {i18n.t('cli.init.fetch_adapters_failed', error=e)}[/]")
                return

        if not adapters:
            console.print(f"[dim]  {i18n.t('cli.init.no_adapters')}[/]")
            return

        section_header(i18n.t("cli.init.adapters_section"))
        adapter_list = list(adapters.items())
        for i, (name, desc) in enumerate(adapter_list, 1):
            console.print(f"    [bold]{i}.[/] {name} [dim]— {desc}[/]")

        # 输入非法序号时保留输入并重新提示，留空跳过
        console.print(f"  {i18n.t('cli.init.select_adapters_prompt')}")
        indices = None
        while indices is None:
            selected = _input(">")
            if not selected.strip():
                console.print(f"[info]  {i18n.t('cli.init.no_adapters_selected')}[/]")
                return
            try:
                indices = [int(idx.strip()) for idx in selected.split(",")]
            except ValueError:
                console.print(f"[warning]  {i18n.t('cli.init.invalid_number')}[/]")

        enabled = []
        for idx in indices:
            if 1 <= idx <= len(adapter_list):
                name = adapter_list[idx - 1][0]
                enabled.append(name)
                config.setConfig(quote_config_path(CONFIG_KEY_ADAPTER_STATUS, name), True)
            else:
                console.print(f"[warning]  {i18n.t('cli.init.invalid_index', idx=idx)}[/]")

        # 未选中的适配器不写 status=false：未配置即默认启用（安装后自动写回 true），
        # 预写 false 会把"未安装"伪装成"已安装但禁用"，误导用户且日后安装即被禁用

        console.print(f"[dim]  {i18n.t('cli.init.adapters_enabled', count=len(enabled))}[/]")

        if enabled and confirm(f"  [cyan]{i18n.t('cli.init.install_selected_prompt')}[/]", default=True):
            self._install_adapters(enabled)

    def _install_adapters(self, adapter_names: list[str]):
        """
        安装选中的适配器

        安装成功后衔接交互式配置向导（写入新项目的 config.toml）

        :param adapter_names: [list] 适配器简称列表
        """
        from ErisPulse import config

        from ..utils import config_wizard

        project_python = getattr(self, "_project_python", None)
        project_path = getattr(self, "_project_path", None)
        pkg_manager = PackageManager(python_executable=project_python)
        pkg_manager.no_uv = getattr(self, "no_uv", False)
        for adapter_name in adapter_names:
            package_name = None
            try:
                remote_packages = pkg_manager._cache.get("remote_packages", {})
                if not remote_packages:
                    with concurrent.futures.ThreadPoolExecutor() as executor:
                        future = executor.submit(asyncio.run, pkg_manager.get_remote_packages())
                        remote_packages = future.result(timeout=CLI_FETCH_METADATA_TIMEOUT_SECS)
                if adapter_name in remote_packages.get("adapters", {}):
                    package_name = remote_packages["adapters"][adapter_name].get("package")
            except Exception:
                pass

            if not package_name:
                package_name = adapter_name

            console.print(
                f"[info]  {i18n.t('cli.init.installing_adapter', name=adapter_name, package=package_name)}[/]"
            )
            success = pkg_manager.install_package([package_name])

            if not success:
                console.print(f"[error]  {i18n.t('cli.init.adapter_install_failed', name=adapter_name)}[/]")
            else:
                # 骨架 pyproject 不含适配器短名（别名→真包名在此处才解析），
                # pip 通道安装成功后把真包名补写进 dependencies（uv 通道由
                # uv add 自动写入，无需此处处理）
                try:
                    if project_path is not None:
                        append_pyproject_dependencies(project_path, [package_name])
                except Exception as e:
                    console.print(f"[warning]  {i18n.t('cli.init.pyproject_writeback_failed', error=e)}[/]")
                if config_wizard.is_interactive():
                    # 安装成功后衔接配置向导，写入已重定向到新项目的 config.toml
                    try:
                        config_wizard.post_install_configure([package_name], config)
                    except Exception as e:
                        console.print(f"[warning]  {i18n.t('cli.config.post_install_failed', error=e)}[/]")
