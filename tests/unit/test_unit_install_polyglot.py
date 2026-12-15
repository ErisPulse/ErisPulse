"""
一键安装单文件生成器单元测试

覆盖：shebang 剥离、BOM 与 CRLF 规范化、拼装结构、bash 段含 PowerShell 块注释定界符时报错、
PowerShell 段自带块注释不受影响、仓库内 install 产物与源脚本逐字节一致。
"""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

SH_SAMPLE = '#!/bin/bash\nset -e\necho "sh section"\nmain\n'
PS_SAMPLE = '$ErrorActionPreference = "Stop"\nWrite-Host "ps section"\n'


@pytest.fixture
def generator(monkeypatch):
    """按仓库根路径导入生成器模块（``scripts`` 为命名空间包，不在安装产物内）"""
    monkeypatch.syspath_prepend(str(REPO_ROOT))
    from scripts.tools.generators import install_polyglot

    return install_polyglot


class TestBuildPolyglot:
    def test_structure(self, generator):
        lines = generator.build_polyglot(SH_SAMPLE, PS_SAMPLE).split("\n")

        assert lines[0] == "#!/usr/bin/env bash"
        assert lines[1] == 'set "EP\\"<#"'
        assert lines[2:6] == ["set -e", 'echo "sh section"', "main", "exit $?"]
        assert lines[6] == "#>"
        assert lines[7:9] == ['$ErrorActionPreference = "Stop"', 'Write-Host "ps section"']
        assert lines[9] == ""

    def test_normalizes_bom_and_crlf(self, generator):
        output = generator.build_polyglot("#!/bin/bash\r\nprintf 'a'\r\n", "\ufeffWrite-Host 'b'\r\n")

        assert "\ufeff" not in output
        assert "\r" not in output
        assert output.endswith("Write-Host 'b'\n")

    def test_source_without_shebang_is_kept(self, generator):
        lines = generator.build_polyglot("printf 'a'\n", PS_SAMPLE).split("\n")

        assert lines[2] == "printf 'a'"
        assert lines[3] == "exit $?"

    @pytest.mark.parametrize("token", ["<#", "#>"])
    def test_rejects_comment_delimiters_in_bash_section(self, generator, token):
        with pytest.raises(ValueError, match=r"install\.sh 第 3 行"):
            generator.build_polyglot("#!/bin/bash\n: ok\necho 'x" + token + "y'\n", PS_SAMPLE)

    def test_powershell_section_may_hold_block_comments(self, generator):
        output = generator.build_polyglot(SH_SAMPLE, "<#\nhidden\n#>\n" + PS_SAMPLE)

        assert output.index("#>\n") < output.index("<#\nhidden")


class TestRepoArtifact:
    def test_committed_file_matches_sources(self, generator):
        expected = generator.build_polyglot(
            generator.SH_SOURCE.read_text(encoding="utf-8-sig"),
            generator.PS_SOURCE.read_text(encoding="utf-8-sig"),
        )

        assert generator.OUTPUT.read_bytes() == expected.encode("utf-8")

    def test_committed_file_is_lf_without_bom(self, generator):
        raw = generator.OUTPUT.read_bytes()

        assert b"\r" not in raw
        assert not raw.startswith(b"\xef\xbb\xbf")
