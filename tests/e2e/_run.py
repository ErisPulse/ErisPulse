"""开发期手动运行端到端场景的脚本（不入测试收集）：python tests/e2e/_run.py <scenario> [...]"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from tests.e2e.harness.client import format_failure, run_scenario
from tests.e2e.harness.project import build_project, load_scenario


def main(names: list[str]) -> int:
    failed = 0
    for name in names:
        root = Path("D:/tmp/eris_e2e") / name
        if root.exists():
            shutil.rmtree(root)
        project = build_project(root, load_scenario(name))
        result = run_scenario(name, project)
        report = result["report"]
        if report is None:
            print(f"[{name}] NO REPORT returncode={result['returncode']} timed_out={result['timed_out']}")
            print(format_failure(result)[-3000:])
            failed += 1
            continue
        status = "OK  " if report["ok"] else "FAIL"
        print(
            f"[{name}] {status} init={report['initialized']} uninit={report['uninit']} "
            f"stopped={report['adapter_stopped']} rc={result['returncode']} {report['duration']}s"
        )
        for item in report["checks"]:
            mark = "PASS" if item["ok"] else "FAIL"
            suffix = "" if item["ok"] else f"  -> {item['detail']!r}"
            print(f"    {mark} {item['name']}{suffix}")
        if report["error"]:
            print(report["error"][-2000:])
        if not report["ok"] and not report["error"]:
            print(format_failure(result)[-2500:])
        failed += 0 if report["ok"] else 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
