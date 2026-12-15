#!/usr/bin/env python3
"""
一键安装单文件一致性检查

校验仓库内 ``scripts/install/install`` 与两个源脚本（``install.sh`` / ``install.ps1``）
的拼装结果逐字节一致，防止只改源脚本而未重新生成、或产物被改动换行。

使用方法:
    python -m scripts.tools check install-polyglot
"""

from ..generators.install_polyglot import check


def main(argv: "list[str] | None" = None) -> int:
    """
    一致性检查入口

    :param argv: [list[str]] 参数列表（不含组名/子命令名）
    :return: [int] 一致返回 0，不一致返回 1
    """
    return check(argv)


if __name__ == "__main__":
    raise SystemExit(main())
