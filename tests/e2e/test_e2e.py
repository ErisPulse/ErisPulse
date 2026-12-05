"""
端到端测试：每个场景在独立子进程里以真实入口启动一个临时生成的真实项目

场景定义在 ``tests/e2e/scenarios/``，逐项断言的结果由子进程写成 JSON 报告；
用例失败时输出未通过的断言与进程日志尾部。手动运行单个场景::

    python tests/e2e/_run.py <scenario> [...]

``KNOWN_FAILURES`` 里的场景断言的是文档承诺的行为，当前因未修复缺陷而不通过，
以 ``xfail(strict=True)`` 标记：缺陷修复后场景转为通过，strict 会使其报错，
届时从表中移除该场景。
"""

import json

import pytest

from .harness.client import format_failure, run_scenario
from .harness.project import build_project, load_scenario, scenario_names

pytestmark = pytest.mark.e2e

# 场景名 → docs/zh-CN/bug-tracker.md 的条目
KNOWN_FAILURES: dict[str, str] = {
    "di_depends": "BUG-060",
    "ownership_init_entry": "BUG-059",
}


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(
            name,
            marks=pytest.mark.xfail(
                strict=True, reason=f"已知缺陷 {KNOWN_FAILURES[name]}，见 bug-tracker"
            ),
        )
        if name in KNOWN_FAILURES
        else name
        for name in scenario_names()
    ],
)
def test_e2e_scenario(scenario: str, tmp_path):
    """场景全部断言通过、框架正常启动并干净退出"""
    project = build_project(tmp_path / "project", load_scenario(scenario))
    result = run_scenario(scenario, project)

    report = result["report"]
    assert not result["timed_out"], f"场景进程超时未退出\n{format_failure(result)[-2000:]}"
    assert report is not None, f"场景未产出报告\n{format_failure(result)[-2000:]}"
    failed = [item for item in report["checks"] if not item["ok"]]
    detail = "\n".join(
        f"  FAIL {item['name']}: {json.dumps(item['detail'], ensure_ascii=False, default=repr)[:600]}"
        for item in failed
    )
    assert report["error"] is None, f"场景/进程异常:\n{report['error']}\n{format_failure(result)[-2000:]}"
    assert not failed, f"{len(failed)} 项断言未通过:\n{detail}"
    assert report["initialized"] is True, "框架未完成初始化"
    assert report["uninit"] is True, "框架未正常反初始化"
    assert report["adapter_stopped"] is True, "适配器未收到关闭"
