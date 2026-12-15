#!/usr/bin/env python3
r"""
一键安装单文件生成器

把 ``scripts/install/install.sh``（bash 实现）与 ``scripts/install/install.ps1``
（PowerShell 实现）拼装为可被两种 shell 解析的同一份文件 ``scripts/install/install``：

- 第 1 行是 shebang，供 ``./install`` 直接执行；PowerShell 把它当作行注释
- 第 2 行 ``set "EP\"<#"``：bash 解析为 ``set 'EP"<#'``（设置位置参数）；PowerShell 解析为
  ``set "EP\"``（``Set-Variable``，在当前作用域创建空变量 ``EP\``），其后 ``<#`` 开始块注释
- 其后是 install.sh 去掉 shebang 的全文，以 ``exit $?`` 收尾，bash 不会读到之后的内容
- 单独成行的 ``#>`` 结束 PowerShell 块注释，其后是 install.ps1 全文

两种 shell 的差异来自双引号字符串内的转义：``\"`` 在 bash 中是字符串内的字面引号，
在 PowerShell 中 ``\`` 是字面字符而 ``"`` 直接结束字符串。

产物统一为无 BOM 的 UTF-8、LF 换行，检出换行由 ``.gitattributes`` 固定。

{!--< tips >!--}
bash 段不得出现 ``<#``（PowerShell 块注释支持嵌套）或 ``#>``（块注释终点），
否则 PowerShell 对注释范围的判定会出错；生成器检出即报错并给出 install.sh 中的行号。
{!--< /tips >!--}

使用方法:
    python -m scripts.tools gen install-polyglot             # 由两个源脚本生成 install
    python -m scripts.tools gen install-polyglot --check     # 只校验，不写入
"""

from __future__ import annotations

import argparse
import sys

from ..common import REPO_ROOT

INSTALL_DIR = REPO_ROOT / "scripts" / "install"
SH_SOURCE = INSTALL_DIR / "install.sh"
PS_SOURCE = INSTALL_DIR / "install.ps1"
OUTPUT = INSTALL_DIR / "install"

SHEBANG = "#!/usr/bin/env bash"
# bash：set 'EP"<#'（位置参数）；PowerShell：set "EP\" 之后 <# 开始块注释
COMMENT_OPEN_LINE = 'set "EP\\"<#"'
# bash 段收尾：沿用 main 的退出码并终止解释，其后的 PowerShell 段不会被 bash 读取
SH_EXIT_LINE = "exit $?"
# 单独成行的块注释终点
COMMENT_CLOSE_LINE = "#>"
PS_COMMENT_OPEN = "<#"
PS_COMMENT_CLOSE = "#>"
BOM = "\ufeff"


def _normalize(text: str) -> str:
    """
    统一脚本文本格式

    :param text: [str] 源脚本文本
    :return: [str] 去掉 BOM、换行统一为 LF 且以换行结尾的文本
    """
    return text.removeprefix(BOM).replace("\r\n", "\n").rstrip("\n") + "\n"


def _first_line_with(text: str, token: str) -> int | None:
    """
    查找 token 首次出现的行号

    :param text: [str] 被检索的文本
    :param token: [str] 待查找的子串
    :return: [int | None] 行号（从 1 起）；未出现时为 None
    """
    for number, line in enumerate(text.split("\n"), start=1):
        if token in line:
            return number
    return None


def build_polyglot(sh_source: str, ps_source: str) -> str:
    """
    由两个源脚本拼装单文件安装脚本

    :param sh_source: [str] install.sh 全文
    :param ps_source: [str] install.ps1 全文
    :return: [str] 单文件安装脚本全文
    :raises ValueError: [ValueError] bash 段含 PowerShell 块注释定界符
    """
    sh_text = _normalize(sh_source)
    for token in (PS_COMMENT_OPEN, PS_COMMENT_CLOSE):
        line_number = _first_line_with(sh_text, token)
        if line_number is not None:
            raise ValueError(f"install.sh 第 {line_number} 行含 {token}：PowerShell 会将其当作块注释定界符，请改写该行")
    sh_body = sh_text.split("\n", 1)[1] if sh_text.startswith("#!") else sh_text
    ps_body = _normalize(ps_source)
    return "\n".join((SHEBANG, COMMENT_OPEN_LINE, sh_body + SH_EXIT_LINE, COMMENT_CLOSE_LINE, ps_body))


def _build_from_repo() -> str:
    """
    读取仓库内的两个源脚本并拼装

    :return: [str] 单文件安装脚本全文
    """
    return build_polyglot(
        SH_SOURCE.read_text(encoding="utf-8-sig"),
        PS_SOURCE.read_text(encoding="utf-8-sig"),
    )


def check(argv: list[str] | None = None) -> int:
    """
    校验仓库内的 install 产物与两个源脚本的拼装结果逐字节一致

    :param argv: [list[str]] 参数列表（无参数）
    :return: [int] 一致返回 0，产物缺失或不一致返回 1
    """
    expected = _build_from_repo().encode("utf-8")
    rel_path = OUTPUT.relative_to(REPO_ROOT)
    if not OUTPUT.is_file():
        print(f"缺少 {rel_path}，请运行: python -m scripts.tools gen install-polyglot", file=sys.stderr)
        return 1
    if OUTPUT.read_bytes() != expected:
        print(f"{rel_path} 与源脚本不一致，请运行: python -m scripts.tools gen install-polyglot", file=sys.stderr)
        return 1
    print(f"一键安装单文件与源脚本一致 ✔（{len(expected.splitlines())} 行）")
    return 0


def main(argv: list[str] | None = None) -> int:
    """
    生成单文件安装脚本

    :param argv: [list[str]] 参数列表
    :return: [int] 进程退出码
    """
    parser = argparse.ArgumentParser(description="一键安装单文件生成（install.sh + install.ps1 → install）")
    parser.add_argument("--check", action="store_true", help="只校验产物与源脚本是否一致，不写入文件")
    args = parser.parse_args(argv)
    if args.check:
        return check()

    output = _build_from_repo()
    OUTPUT.write_bytes(output.encode("utf-8"))
    print(f"已生成 {OUTPUT.relative_to(REPO_ROOT)}（{len(output.splitlines())} 行）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
