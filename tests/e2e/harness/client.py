"""端到端子进程启动（pytest 侧）：在生成的真实项目目录里以独立进程运行一个场景"""

import json
import os
import subprocess
import sys
from pathlib import Path

from .project import REPO_ROOT, extra_python_path, load_scenario

RUN_TIMEOUT_SECS = 120.0
LOG_TAIL_LINES = 60


def run_scenario(scenario_name: str, project: Path, *, timeout: float = RUN_TIMEOUT_SECS) -> dict:
    """
    在子进程里运行场景

    :param scenario_name: 场景模块名
    :param project: 已生成的项目根目录（子进程的工作目录）
    :param timeout: 进程超时秒数（超时即杀进程并标记 timed_out）
    :return: ``{"report", "returncode", "timed_out", "log_path"}``
    """
    report_path = project / "_e2e_report.json"
    log_path = project / "_e2e_process.log"
    env = dict(os.environ)
    scenario = load_scenario(scenario_name)
    extra_paths = extra_python_path(scenario)
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(REPO_ROOT), *map(str, extra_paths), env.get("PYTHONPATH", "")])
    )
    env["PYTHONIOENCODING"] = "utf-8"
    # 框架语言显式固定：语言判定会依次读取环境变量与系统 locale，
    # 不固定则文案随宿主环境变化
    env["ERISPULSE_LANG"] = "zh-CN"
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        env.pop(var, None)
    command = [
        sys.executable,
        "-m",
        "tests.e2e.harness.runner",
        scenario_name,
        str(project),
        str(report_path),
    ]
    timed_out = False
    try:
        proc = subprocess.run(
            command,
            cwd=str(project),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        returncode, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        returncode = None
        stdout = _as_text(exc.stdout)
        stderr = _as_text(exc.stderr)
    log_path.write_text(
        f"returncode={returncode} timed_out={timed_out}\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}",
        encoding="utf-8",
    )
    report = None
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return {"report": report, "returncode": returncode, "timed_out": timed_out, "log_path": log_path}


def _as_text(data: object) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return str(data)


def format_failure(result: dict) -> str:
    """把失败结果渲染成多行说明（失败断言 / 异常回溯 / 进程日志尾部）"""
    lines: list[str] = []
    report = result["report"]
    if report is None:
        lines.append("场景未产出报告（进程未走到收尾）")
    else:
        lines.append(f"initialized={report['initialized']} uninit={report['uninit']} returncode={result['returncode']}")
        for item in report["checks"]:
            if not item["ok"]:
                lines.append(f"FAIL {item['name']}: {item['detail']!r}")
        lines.append(f"outbound={report['outbound']!r}")
        if report["error"]:
            lines.append("--- 场景/进程异常 ---")
            lines.append(report["error"])
    if result["timed_out"]:
        lines.append(f"场景进程超时未退出（疑似退出挂死），日志：{result['log_path']}")
    log_text = Path(result["log_path"]).read_text(encoding="utf-8", errors="replace")
    tail = log_text.splitlines()[-LOG_TAIL_LINES:]
    lines.append("--- 进程日志尾部 ---")
    lines.extend(tail)
    return "\n".join(lines)
