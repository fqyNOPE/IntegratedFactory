#!/usr/bin/env python3
"""Runs the verification cases of the Integrated Factory mod.

Usage:
    python verification/run.py smoke
    python verification/run.py smoke power
    python verification/run.py all

Every positional argument names a module under ``verification/cases/``. A case
is one Python function named ``test_*`` in that module; functions run in source
order and share a single fixture, so all cases of one invocation reuse one
Mindustry headless process. Each case function must call ``fx.reset(...)``
first, so cases do not observe world state left by an earlier case.

``all`` is the one command of the verification task. It runs every case (the
headless modules plus the client probe), copies the probe's screenshots and the
logs into ``verification/runs/<timestamp>/`` and writes ``report.md`` there:
one row per acceptance criterion AC-1..AC-8 with the kind of evidence, the
command, the result and the evidence path. The exit code is 0 only when every
case passed and every AC row passed.

Exit code 0 means every assertion printed PASS; exit code 1 means at least one
assertion is red, and the failing line names the assertion, the compared member
and the expected value.
"""

import argparse
import hashlib
import importlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

# Keeps repeated runs from leaving __pycache__ inside the tracked tree.
sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from verification.lib import acceptance, checks  # noqa: E402
from verification.lib.fixture import BUILD, Fixture, FixtureError, mindustry_version  # noqa: E402

# every case module a full run has to execute, in source order
HEADLESS_CASES = ("jar", "registration", "smoke", "structure", "power", "items", "liquids", "fx", "reload")
ALL_CASES = HEADLESS_CASES + ("visual",)
RUNS = REPO / "verification" / "runs"

PASS_RE = re.compile(r"^PASS (\S+)$", re.MULTILINE)
FAIL_RE = re.compile(r"^FAIL (\S+) -- (.*)$", re.MULTILINE)

# boundaries this repository cannot cover automatically; listed as unverified,
# never as passed (mindustry-verify/SKILL.md "收尾")
UNVERIFIED_BOUNDARIES = (
    "联机：专用服务器与客户端之间的同步、config 通道与缓存一致性未做专项验证。",
    "Android：`jarAndroid` 需要 Android SDK，本次未构建，也未在真机运行。",
    "平衡性：造价、血量与物流速率在真实战役中的手感未做评估。",
    "显示环境：截图只在 1280x720 的 Windows 桌面窗口验证，其他分辨率、GPU 与窗口被遮挡的情况未验证。",
)


class _Tee:
    """Copies everything written to stdout into a buffer for the report."""

    def __init__(self, stream):
        self.stream = stream
        self._chunks = []

    def write(self, text):
        self.stream.write(text)
        self._chunks.append(text)

    def flush(self):
        self.stream.flush()

    def text(self):
        return "".join(self._chunks)


def case_functions(module):
    """Returns the module's ``test_*`` functions in source order."""
    functions = [
        (name, value)
        for name, value in vars(module).items()
        if name.startswith("test_") and callable(value) and getattr(value, "__module__", "") == module.__name__
    ]
    functions.sort(key=lambda item: item[1].__code__.co_firstlineno)
    return functions


def _single_line(message):
    return " | ".join(str(message).splitlines())


def _run_cases(fixture, cases):
    """Runs every case module against one fixture and returns the failure count."""
    failures = 0
    for case_name in cases:
        try:
            module = importlib.import_module(f"verification.cases.{case_name}")
        except ImportError as error:
            print(f"FAIL {case_name} -- cannot import case: {_single_line(error)}")
            failures += 1
            continue

        functions = case_functions(module)
        if not functions:
            print(f"FAIL {case_name} -- no test_* function defined")
            failures += 1
            continue

        for name, function in functions:
            try:
                function(fixture)
            except checks.CheckFailed as failure:
                print(f"FAIL {case_name}.{name} -- {_single_line(failure)}")
                failures += 1
            except FixtureError as error:
                print(f"FAIL {case_name}.{name} -- fixture error: {_single_line(error)}")
                failures += 1
            except Exception as error:  # noqa: BLE001 - surface any case bug as one red line
                print(f"FAIL {case_name}.{name} -- {type(error).__name__}: {_single_line(error)}")
                failures += 1
    return failures


def _visual_result():
    """The probe result cached by verification/cases/visual.py, or None."""
    module = sys.modules.get("verification.cases.visual")
    return getattr(module, "_result", None) if module is not None else None


def _relative(path):
    try:
        return Path(path).relative_to(REPO).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy(src, dst):
    src = Path(src)
    if not src.is_file():
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def _collect_artefacts(run_dir, fixture_log):
    """Copies logs and screenshots next to the report and returns their paths."""
    headless_log = _copy(fixture_log, run_dir / "headless.log") if fixture_log else None
    client_log = _copy(REPO / "build" / "verification" / "client" / "client.log", run_dir / "client.log")

    shots = {}
    visual = _visual_result()
    if visual is not None:
        for shot in visual.screenshots:
            target = _copy(shot.path, run_dir / "screenshots" / f"{shot.label}.png")
            if target is not None:
                shots[shot.label] = target
    return headless_log, client_log, shots


def _evaluate(output, shots, available_logs, run_dir):
    """Turns the run output into one row per acceptance criterion."""
    passed = set(PASS_RE.findall(output))
    failures = [(match.group(1), match.group(2).strip().replace("|", "/")) for match in FAIL_RE.finditer(output)]
    run_prefix = _relative(run_dir)

    rows = []
    for criterion in acceptance.criteria():
        failure = next((detail for test, detail in failures if test in criterion.tests), None)
        missing_checks = [label for label in criterion.checks if label not in passed]
        missing_shots = [label for label in criterion.screenshots if label not in shots]

        if failure is not None:
            status, detail = "FAIL", failure
        elif missing_checks:
            status, detail = "FAIL", "缺少断言 " + ", ".join(missing_checks)
        elif missing_shots:
            status, detail = "FAIL", "缺少截图 " + ", ".join(missing_shots)
        else:
            status, detail = "PASS", ""

        evidence = []
        modules = {test.split(".")[0] for test in criterion.tests}
        if "visual" in modules and "client.log" in available_logs:
            evidence.append(f"{run_prefix}/client.log")
        if modules - {"visual"} and "headless.log" in available_logs:
            evidence.append(f"{run_prefix}/headless.log")
        evidence.extend(f"{run_prefix}/screenshots/{label}.png" for label in criterion.screenshots if label in shots)
        evidence.extend(extra for extra in criterion.extra if (REPO / extra).exists())

        rows.append(
            {
                "number": criterion.number,
                "kind": criterion.kind,
                "command": criterion.command,
                "status": status,
                "detail": detail,
                "evidence": evidence or ["（无：本次运行没有产出该证据）"],
                "note": criterion.note,
            }
        )
    return passed, failures, rows


def _previous_report(current):
    """Returns the parsed report.json of the newest earlier run, or None."""
    if not RUNS.is_dir():
        return None
    candidates = []
    for directory in RUNS.iterdir():
        if directory == current or not directory.is_dir():
            continue
        report = directory / "report.json"
        if report.is_file():
            try:
                candidates.append((directory.name, json.loads(report.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])


def _report_markdown(run_dir, rows, raw_failures, exit_code, headless_log, client_log):
    """Builds report.md: header facts, the AC table, failures, repeatability, boundaries."""
    jar = REPO / "build" / "libs" / "IntegratedFactoryDesktop.jar"
    lines = [
        "# 全链路验证报告",
        "",
        f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S %z')}",
        "- 命令：`python verification/run.py all`",
        f"- 退出码：{exit_code}",
        f"- 用例：{', '.join(ALL_CASES)}",
        f"- Mindustry：{mindustry_version()}（`build.gradle` 的 `mindustryVersion`）",
    ]
    if jar.is_file():
        lines.append(f"- Mod JAR：`build/libs/IntegratedFactoryDesktop.jar`（sha256 `{_sha256(jar)}`）")
    if headless_log is not None:
        lines.append(f"- 游戏日志：`{_relative(headless_log)}`")
    if client_log is not None:
        lines.append(f"- 客户端日志：`{_relative(client_log)}`")
    lines += [
        "",
        "`headless.log` 是本次 headless 夹具的进程日志；`client.log` 是客户端探针的完整输出；"
        "`screenshots/` 是从客户端数据目录复制过来的游戏内截图。",
        "",
        "## 验收表",
        "",
        "| 验收编号 | 类型 | 命令 | 结果 | 证据路径 |",
        "|---|---|---|---|---|",
    ]

    for row in rows:
        result = row["status"] if not row["detail"] else f"{row['status']}（{row['detail']}）"
        lines.append(
            f"| {row['number']} | {row['kind']} | `{row['command']}` | {result} | "
            + "<br>".join(f"`{path}`" for path in row["evidence"])
            + " |"
        )

    notes = [row for row in rows if row["note"]]
    if notes:
        lines += ["", "## 验收口径说明", ""]
        for row in notes:
            lines.append(f"- {row['number']}：{row['note']}")

    lines += ["", "## 失败项", ""]
    if raw_failures:
        lines.append("以下失败保持打开，不用「以后再测」代替：")
        lines += [f"- `FAIL {test} -- {detail}`" for test, detail in raw_failures]
        failed = [row["number"] for row in rows if row["status"] != "PASS"]
        if failed:
            lines.append("")
            lines.append(f"受影响的验收编号：{', '.join(failed)}。")
    else:
        lines.append("无。本次运行没有任何断言报红。")

    lines += ["", "## 覆盖不到的边界（未验证，不算通过）", ""]
    lines += [f"- {boundary}" for boundary in UNVERIFIED_BOUNDARIES]

    lines += [
        "",
        "## 生成目录说明",
        "",
        "- `verification/runs/<时间戳>/` 是本次运行的生成产物（日志、截图、本报告）。"
        "当前 `.gitignore` 没有包含这个目录，本次没有修改 `.gitignore`，是否忽略由主会话决定。",
        "",
    ]
    return "\n".join(lines)


def _repeatability(rows, previous):
    """Compares this run's AC results with the newest earlier run."""
    current = {row["number"]: row["status"] for row in rows}
    if previous is None:
        return "本次没有可比较的上一次运行；连续执行两次 `python verification/run.py all` 后，第二次会把比较结果写在这里。"
    name, report = previous
    earlier = report.get("criteria", {})
    if earlier == current:
        return f"与上一次运行 `verification/runs/{name}/` 的 {len(current)} 条 AC 结果完全一致（{len(current)} 条逐条相同）。"
    differences = [
        f"{number}: 上次 {earlier.get(number, '缺失')} → 本次 {status}"
        for number, status in current.items()
        if earlier.get(number) != status
    ]
    return f"与上一次运行 `verification/runs/{name}/` 不一致：" + "；".join(differences)


def _write_report(run_dir, cases, output, failures, fixture_log):
    """Writes report.md and report.json and returns the process exit code."""
    headless_log, client_log, shots = _collect_artefacts(run_dir, fixture_log)
    available_logs = {
        name
        for name, path in (("headless.log", headless_log), ("client.log", client_log))
        if path is not None
    }
    passed, raw_failures, rows = _evaluate(output, shots, available_logs, run_dir)

    previous = _previous_report(run_dir)
    ac_failures = [row for row in rows if row["status"] != "PASS"]
    exit_code = 0 if failures == 0 and not ac_failures else 1

    markdown = _report_markdown(run_dir, rows, raw_failures, exit_code, headless_log, client_log)
    markdown += "\n## 重复运行一致性\n\n" + _repeatability(rows, previous) + "\n"
    (run_dir / "report.md").write_text(markdown, encoding="utf-8")

    (run_dir / "report.json").write_text(
        json.dumps(
            {
                "timestamp": run_dir.name,
                "command": "python verification/run.py all",
                "exitCode": exit_code,
                "cases": list(cases),
                "criteria": {row["number"]: row["status"] for row in rows},
                "screenshots": {label: _relative(path) for label, path in shots.items()},
                "passedAssertions": len(passed),
                "failures": [{"test": test, "detail": detail} for test, detail in raw_failures],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    for row in rows:
        print(f"AC {row['number']} {row['status']}")
    print(f"ALL {'PASS' if exit_code == 0 else 'FAIL'} PASS={len(passed)} FAIL={len(raw_failures)} REPORT={_relative(run_dir)}")
    return exit_code


def main(argv):
    parser = argparse.ArgumentParser(description="Run verification cases.")
    parser.add_argument("cases", nargs="+", metavar="CASE", help="case module under verification/cases/, or 'all'")
    parser.add_argument("--verbose", action="store_true", help="stream the game log to stdout")
    args = parser.parse_args(argv)

    all_mode = args.cases == ["all"]
    if all_mode:
        cases = list(ALL_CASES)
    elif "all" in args.cases:
        parser.error("'all' must be the only argument")
    else:
        cases = list(args.cases)

    run_dir = None
    tee = None
    if all_mode:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        run_dir = RUNS / stamp
        suffix = 1
        while run_dir.exists():
            run_dir = RUNS / f"{stamp}-{suffix}"
            suffix += 1
        run_dir.mkdir(parents=True)
        # a probe that fails before it launches the client must not leave the
        # previous run's client.log behind as if it were this run's evidence
        shutil.rmtree(BUILD / "client", ignore_errors=True)
        tee = _Tee(sys.stdout)
        sys.stdout = tee

    fixture = Fixture(case="all" if all_mode else "_".join(cases), verbose=args.verbose)
    failures = 0
    try:
        try:
            fixture.start()
            failures = _run_cases(fixture, cases)
        except FixtureError as error:
            print(f"FAIL fixture -- {_single_line(error)}")
            failures += 1
    finally:
        fixture.stop()

    if all_mode:
        sys.stdout = tee.stream
        exit_code = _write_report(run_dir, cases, tee.text(), failures, fixture.log_path)
        print(f"REPORT {_relative(run_dir / 'report.md')}")
    else:
        exit_code = 0 if failures == 0 else 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
