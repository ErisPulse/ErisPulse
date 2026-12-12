"""
主 CLI 类

ErisPulse 命令行接口主入口
"""

import importlib
import pkgutil
import sys
import traceback
from argparse import ArgumentParser, RawDescriptionHelpFormatter

from rich.panel import Panel
from rich.text import Text

from .base import Command
from .console import console, print_banner
from .i18n import i18n
from .registry import CommandRegistry


class CLI:
    """
    ErisPulse 命令行接口主类

    提供完整的命令行交互功能
    """

    def __init__(self):
        """初始化 CLI"""
        self.registry = CommandRegistry()
        self.parser = self._create_parser()
        self._register_builtin_commands()

    def _create_parser(self) -> ArgumentParser:
        """
        创建命令行参数解析器

        :return: 配置好的 ArgumentParser 实例
        """
        parser = ArgumentParser(
            prog="epsdk",
            formatter_class=RawDescriptionHelpFormatter,
            description=i18n.t("cli.parser.description"),
        )
        parser._positionals.title = i18n.t("cli.parser.positionals_title")
        parser._optionals.title = i18n.t("cli.parser.optionals_title")

        # 全局选项
        parser.add_argument(
            "--version",
            "-V",
            action="store_true",
            help=i18n.t("cli.parser.version_help"),
        )
        parser.add_argument(
            "--verbose",
            "-v",
            action="count",
            default=0,
            help=i18n.t("cli.parser.verbose_help"),
        )
        parser.add_argument(
            "--no-color",
            action="store_true",
            default=False,
            help=i18n.t("cli.parser.no_color_help"),
        )
        parser.add_argument(
            "--no-banner",
            action="store_true",
            default=False,
            help=i18n.t("cli.parser.no_banner_help"),
        )
        parser.add_argument(
            "--yes",
            "-y",
            action="store_true",
            default=False,
            help=i18n.t("cli.parser.yes_help"),
        )

        # 子命令
        subparsers = parser.add_subparsers(
            dest="command",
            metavar=i18n.t("cli.parser.command_meta"),
            help=i18n.t("cli.parser.command_help"),
        )

        self.subparsers = subparsers
        return parser

    def _auto_discover_commands(self):
        """
        自动发现并注册 commands 目录中的所有命令

        动态扫描 commands 目录，查找所有继承自 Command 基类的命令类
        并自动注册到命令注册表中。
        """
        # 获取 commands 包的路径
        commands_package = "ErisPulse.CLI.commands"

        try:
            # 遍历 commands 包中的所有模块
            for _importer, module_name, _ispkg in pkgutil.iter_modules(
                importlib.import_module(commands_package).__path__,
                prefix=f"{commands_package}.",
            ):
                # 跳过 __init__ 和 __pycache__ 目录
                if module_name.endswith(".__init__") or "__pycache__" in module_name:
                    continue

                try:
                    # 动态导入模块
                    module = importlib.import_module(module_name)

                    # 查找模块中所有继承自 Command 的类
                    for attr_name in dir(module):
                        attr = getattr(module, attr_name)

                        # 检查是否是 Command 的子类（排除 Command 基类本身）
                        if (
                            isinstance(attr, type)
                            and issubclass(attr, Command)
                            and attr is not Command
                        ):
                            try:
                                # 实例化并注册命令
                                command_instance = attr()
                                self.registry.register(command_instance)
                            except Exception as e:
                                console.print(
                                    f"[warning]{i18n.t('cli.discover.instantiate_failed', name=attr_name, error=e)}[/]"
                                )

                except Exception as e:
                    console.print(
                        f"[warning]{i18n.t('cli.discover.load_failed', name=module_name, error=e)}[/]"
                    )

        except ImportError as e:
            # commands 包导入失败意味着所有命令都不可用——显著报错并给诊断线索，
            # 而不是静默降级成"无命令可用的 CLI"（此前用户只会看到莫名空 help）
            console.print(
                f"[error]{i18n.t('cli.discover.import_failed', error=e)}[/]"
            )
            console.print(
                f"[hint]{i18n.t('cli.discover.import_failed_hint')}[/]"
            )

    def _discover_external_commands(self):
        """
        经 erispulse.cli.commands 入口点发现外部 CLI 扩展命令

        外部包在 pyproject 声明 Command 子类，安装后自动注册为 epsdk 子命令。
        入口点可指向 Command 子类或含 Command 子类的模块。
        注册前经 check_component_sdk_version 校验命令类声明的
        min_sdk_version：不满足时明确报错并跳过该命令；未声明放行。
        """
        import importlib.metadata as _metadata

        from ..loaders.bases.loader import check_component_sdk_version
        from .constants import CLI_COMMANDS_ENTRY_POINT_GROUP

        try:
            entry_points = _metadata.entry_points(group=CLI_COMMANDS_ENTRY_POINT_GROUP)
        except Exception:
            return
        for ep in entry_points:
            try:
                loaded = ep.load()
            except Exception as e:
                console.print(
                    f"[warning]{i18n.t('cli.discover.load_failed', name=ep.name, error=e)}[/]"
                )
                continue
            candidates = [loaded] if isinstance(loaded, type) else [
                getattr(loaded, name) for name in dir(loaded)
            ]
            for attr in candidates:
                if (
                    isinstance(attr, type)
                    and issubclass(attr, Command)
                    and attr is not Command
                ):
                    if not check_component_sdk_version(ep.name, "cli", attr):
                        continue
                    try:
                        self.registry.register(attr())
                    except Exception as e:
                        console.print(
                            f"[warning]{i18n.t('cli.discover.instantiate_failed', name=ep.name, error=e)}[/]"
                        )

    def _register_builtin_commands(self):
        """注册所有内置命令（通过自动发现）"""
        self._auto_discover_commands()
        self._discover_external_commands()

        # 添加所有命令的参数（同时注册命令别名）
        for command in self.registry.get_all():
            parser = self.subparsers.add_parser(
                command.name,
                aliases=getattr(command, "aliases", None) or [],
                help=command.description,
            )
            command.add_arguments(parser)

    def _print_version(self):
        """打印版本信息"""
        from ErisPulse import __version__

        console.print(
            Panel(
                f"[title]{i18n.t('cli.run.version_text', version=__version__)}[/]",
                subtitle=f"Python {sys.version.split()[0]}",
                style="title",
            )
        )

    # 主帮助分组表展示顺序（未列出的类别按注册顺序附在末尾）
    _HELP_CATEGORY_ORDER = ("project", "components", "config", "misc")

    def _print_grouped_help(self) -> None:
        """
        按类别分组打印主帮助（Rich 表格渲染）

        取代 argparse 默认的子命令平铺列表：命令按 category 归类展示
        （名称 + 别名 + 描述），全局选项从 ``parser._actions`` 实时遍历
        生成避免与实际参数漂移。子命令级 ``--help`` 保持 argparse 原样。
        """
        from rich.table import Table

        if self.parser.description:
            console.print(f"[bold]{self.parser.description}[/]\n")
        console.print(f"[dim]{self.parser.format_usage().strip()}[/]\n")

        groups: dict[str, list[Command]] = {}
        for command in self.registry.get_all():
            groups.setdefault(command.category or "misc", []).append(command)

        ordered = list(self._HELP_CATEGORY_ORDER) + [
            cat for cat in groups if cat not in self._HELP_CATEGORY_ORDER
        ]
        table = Table(show_header=False, box=None, pad_edge=False, expand=True)
        table.add_column(min_width=18)
        table.add_column(ratio=1)
        for cat in ordered:
            commands = groups.get(cat)
            if not commands:
                continue
            table.add_row(
                f"[title]{i18n.t(f'cli.help.category.{cat}')}[/]", ""
            )
            for command in sorted(commands, key=lambda c: c.name):
                aliases = getattr(command, "aliases", None) or []
                name_text = command.name + (
                    f" [dim]({', '.join(aliases)})[/]" if aliases else ""
                )
                table.add_row(f"    [cmd]{name_text}[/]", command.description)
        console.print(table)

        option_lines: list[tuple[str, str]] = []
        for action in self.parser._actions:
            if not action.option_strings:
                continue
            option_lines.append(
                (", ".join(action.option_strings), action.help or "")
            )
        if option_lines:
            width = max(len(opts) for opts, _ in option_lines)
            console.print(f"\n[title]{i18n.t('cli.parser.optionals_title')}[/]")
            for opts, help_text in option_lines:
                console.print(f"  [cmd]{opts.ljust(width)}[/]  {help_text}")

        console.print(
            f"\n[dim]{i18n.t('cli.run.quickstart.run_help_hint')}[/]"
        )

    def _print_quickstart(self) -> None:
        """
        打印 Quick Start 面板

        在 ``epsdk`` 不带任何子命令时输出，帮助新用户在 30 秒内看到
        三步走路径（安装 / 创建项目 / 运行），降低首次使用门槛。
        """
        steps = [
            (
                i18n.t("cli.run.quickstart.step1_label"),
                i18n.t("cli.run.quickstart.step1_cmd"),
            ),
            (
                i18n.t("cli.run.quickstart.step2_label"),
                i18n.t("cli.run.quickstart.step2_cmd"),
            ),
            (
                i18n.t("cli.run.quickstart.step3_label"),
                i18n.t("cli.run.quickstart.step3_cmd"),
            ),
        ]
        lines: list[str] = []
        for idx, (label, cmd) in enumerate(steps, start=1):
            lines.append(f"[bold]{idx}. {label}[/]  [cmd]{cmd}[/]")
        lines.append("")
        lines.append(f"[dim]{i18n.t('cli.run.quickstart.docs_hint')}[/]")
        lines.append(f"[dim]{i18n.t('cli.run.quickstart.run_help_hint')}[/]")

        console.print(
            Panel(
                "\n".join(lines),
                title=f"[title]{i18n.t('cli.run.quickstart.title')}[/]",
                subtitle=i18n.t("cli.run.quickstart.subtitle"),
                border_style="info",
            )
        )

    @staticmethod
    def _ensure_utf8_stdio() -> None:
        """
        将标准流重配置为 UTF-8（Windows GBK 代码页兜底）

        中文 Windows 控制台默认 GBK 编码，非 Rich 的裸 print 与子进程管道
        输出遇到非 GBK 字符会 ``UnicodeEncodeError``——CLI 入口统一兜底，
        一次性消灭该类偶发乱码/崩溃（历史点状爆发：翻译脚本、PowerShell BOM）。
        仅在流支持 reconfigure 时生效（Python 3.7+ 的 io.TextIOWrapper）。
        """
        for stream_name in ("stdout", "stderr", "stdin"):
            try:
                stream = getattr(sys, stream_name, None)
                if stream is not None and hasattr(stream, "reconfigure"):
                    stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

    def _check_command_typo(self) -> None:
        """
        在 argparse 解析之前检查命令拼写

        argparse 的子命令 choices 验证遇到无效命令时会直接打印错误并退出，
        无法附加自定义提示。因此在此提前拦截，给出"你是不是想用 xxx"的拼写建议。
        """
        # 所有有效命令（规范名 + 别名），用于检查输入是否有效
        all_valid = set(self.registry.list_all()) | set(
            self.registry.list_aliases().keys()
        )
        # 仅规范命令名作为建议候选（不含短别名/缩写，避免扰民）
        canonical_names = self.registry.list_all()

        # 从 sys.argv 中找到第一个非选项参数（即命令名）；
        # 跳过带值的选项（如 --lang zh），避免把选项值误判成命令
        options_with_value = {"--lang", "--language"}
        cmd = None
        argv = sys.argv[1:]
        i = 0
        while i < len(argv):
            arg = argv[i]
            if arg in options_with_value:
                i += 2
                continue
            if arg.startswith("-"):
                # -h/-help/--help 是帮助请求，交给 argparse，不当作命令做拼写检查
                if arg in ("-h", "-help", "--help"):
                    return
                i += 1
                continue
            cmd = arg
            break

        if not cmd or cmd in all_valid:
            return

        # 命令无效，给出拼写建议（前缀加成确保 ins → install 而非 list）
        from .hints import best_match_with_prefix

        print_banner()
        suggestion = best_match_with_prefix(
            cmd, canonical_names, cutoff=0.5
        )

        if suggestion:
            from .console import print_suggestion

            print_suggestion(
                title=i18n.t("cli.run.unknown_command", command=cmd),
                suggestions=[f"epsdk {suggestion} --help"],
            )
        else:
            console.print(
                f"[error]{i18n.t('cli.run.unknown_command', command=cmd)}[/]"
            )
            self._print_grouped_help()
        sys.exit(1)

    def _maybe_show_language_hint(self) -> None:
        """
        在前几次启动时提醒用户确认语言

        由于检测到的语言可能不正确，提示会同时展示所有支持语言，
        确保用户总能看懂。显示 {LANG_HINT_MAX_SHOWS} 次后自动静默消失。
        """
        from .i18n import LANG_HINT_MAX_SHOWS, LANGUAGE_NAMES, SUPPORTED_LANGUAGES

        shown_count = i18n.get_lang_hint_shown_count()
        if shown_count >= LANG_HINT_MAX_SHOWS:
            return

        current = i18n.get_language()
        current_name = LANGUAGE_NAMES.get(current, current)
        remaining = LANG_HINT_MAX_SHOWS - shown_count - 1

        lines = []
        for lang in SUPPORTED_LANGUAGES:
            msg = i18n.t_in(
                lang,
                "cli.lang_hint.message",
                lang=current_name,
                remaining=remaining,
            )
            # \[ 转义使 Rich 显示字面方括号，消息中的 [cyan] 等标签正常解析
            if lang == current:
                lines.append(f"\\[{lang}] [bold]{msg}[/]")
            else:
                lines.append(f"\\[{lang}] [dim]{msg}[/]")

        console.print()
        console.print(
            Panel(
                "\n".join(lines),
                border_style="info",
                title=i18n.t("cli.lang_hint.title"),
            )
        )
        i18n.increment_lang_hint()

    def run(self) -> None:
        """
        运行 CLI

        :raises KeyboardInterrupt: 用户中断时抛出
        :raises Exception: 命令执行失败时抛出
        """
        # 在 argparse 之前检查命令拼写（argparse 的 choices 验证会直接报错退出）
        self._check_command_typo()

        # Windows GBK 代码页兜底：标准流统一 UTF-8（入口级一次性修复）
        self._ensure_utf8_stdio()

        args, unknown = self.parser.parse_known_args()
        args._unknown_args = unknown

        # --yes/-y：assume-yes 模式，由统一交互封装（utils/interactive）消费
        from .utils.interactive import set_assume_yes

        set_assume_yes(bool(getattr(args, "yes", False)))

        # --no-color：禁用 Rich 控制台着色（CI / 日志采集场景）
        if getattr(args, "no_color", False):
            console.no_color = True
        # --no-banner：跳过启动 Banner（脚本化调用场景）
        if getattr(args, "no_banner", False):
            from .console import disable_banner

            disable_banner()

        print_banner()

        # 前几次启动时提醒用户确认语言（检测错误时用户仍可看懂多语言提示）
        self._maybe_show_language_hint()

        # 处理版本选项
        if args.version:
            self._print_version()
            return

        # 没有指定命令时显示 Quick Start + 帮助
        if not args.command:
            if unknown:
                console.print(
                    f"[warning]{i18n.t('cli.run.unknown_args', args=' '.join(unknown))}[/]"
                )
            self._print_quickstart()
            self._print_grouped_help()
            return

        # 将别名解析为规范命令名
        canonical = self.registry.resolve(args.command) or args.command

        if unknown and canonical not in ("install", "create"):
            console.print(
                f"[warning]{i18n.t('cli.run.unknown_args', args=' '.join(unknown))}[/]"
            )

        try:
            # 执行命令
            command = self.registry.get(canonical)
            if command:
                console.print()
                console.print(
                    Text("  ── ", style="dim"),
                    Text(command.description, style="bold"),
                    sep="",
                )
                console.print()
                command.execute(args)
            else:
                # 拼写建议：检查是否输入了与已知命令相似的名称
                from .hints import best_match_with_prefix

                suggestion = best_match_with_prefix(
                    args.command, self.registry.list_all(), cutoff=0.5
                )
                if suggestion:
                    console.print(
                        f"[hint]{i18n.t('cli.run.did_you_mean', name=suggestion)}[/]"
                    )
                console.print(
                    f"[error]{i18n.t('cli.run.unknown_command', command=args.command)}[/]"
                )
                self._print_grouped_help()
                sys.exit(1)

        except KeyboardInterrupt:
            console.print(f"\n[warning]{i18n.t('cli.run.user_interrupted')}[/]")
            sys.exit(1)
        except Exception as e:
            from .utils.interactive import NonInteractiveError

            if isinstance(e, NonInteractiveError):
                # 非交互环境遇到无法自动应答的提示：明确报错而非 EOF 崩溃
                console.print(f"[error]{e}[/]")
                console.print(f"[hint]{i18n.t('cli.interactive.non_tty_hint')}[/]")
                sys.exit(1)
            console.print(f"[error]{i18n.t('cli.run.exec_error', error=e)}[/]")
            # 场景化友好提示：根据异常类型给出下一步建议
            from .hints import suggest_for_exception

            hint_key = suggest_for_exception(e)
            if hint_key:
                console.print(f"[hint]{i18n.t(hint_key)}[/]")
            if args.verbose >= 1:
                console.print(traceback.format_exc())
            sys.exit(1)
