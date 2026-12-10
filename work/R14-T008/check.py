#!/usr/bin/env python3
"""Run isolated brew alias contract checks and save reproducible evidence."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = Path(__file__).resolve().parent
TEST_FILE = REPO_ROOT / "plugins" / "brew" / "tests" / "brew.test.zsh"

CASES = [
    {
        "name": "ba_maps_to_autoremove",
        "command": "ba",
        "expected_exit_status": 0,
        "expected_argv": ["autoremove"],
        "expected_stderr": "",
    },
    {
        "name": "bcfg_maps_to_config",
        "command": "bcfg",
        "expected_exit_status": 0,
        "expected_argv": ["config"],
        "expected_stderr": "",
    },
    {
        "name": "bci_failure_preserves_cask_argument_and_status",
        "command": 'bci --verbose "not a real cask"',
        "expected_exit_status": 1,
        "expected_argv": ["info", "--cask", "--verbose", "not a real cask"],
        "expected_stderr": "Error: Cask 'not a real cask' is unavailable.",
    },
    {
        "name": "bci_corrected_token_succeeds",
        "command": "bci firefox",
        "expected_exit_status": 0,
        "expected_argv": ["info", "--cask", "firefox"],
        "expected_stderr": "",
    },
]


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def parse_fixture_output(stdout: str) -> dict[str, dict[str, object]]:
    cases: dict[str, dict[str, object]] = {}
    current: dict[str, object] | None = None
    for line in stdout.splitlines():
        if line.startswith("CASE: "):
            name, status = line.removeprefix("CASE: ").rsplit(" | exit=", 1)
            current = {
                "name": name,
                "exit_status": int(status),
                "argv": [],
                "shell_state": [],
                "stderr": "",
            }
            cases[name] = current
        elif current is not None and line.startswith("ARGV: "):
            current["argv"].append(line.removeprefix("ARGV: "))
        elif current is not None and line.startswith("STATE: "):
            current["shell_state"].append(line.removeprefix("STATE: "))
        elif current is not None and line.startswith("STDERR: "):
            current["stderr"] = line.removeprefix("STDERR: ")
    return cases


def state_is_unchanged(lines: list[str]) -> bool:
    before: dict[str, str] = {}
    after: dict[str, str] = {}
    for line in lines:
        phase, value = line.split(":", 1)
        key, content = value.split("=", 1)
        (before if phase == "before" else after)[key] = content
    return bool(before) and before == after and set(before) == {
        "ZDOTDIR",
        "HOMEBREW_PREFIX",
        "PATH",
    }


def changed_paths_outside_evidence() -> list[str]:
    proc = run(["git", "status", "--porcelain", "--untracked-files=all"])
    paths = []
    for line in proc.stdout.splitlines():
        path = line[3:].strip().strip('"')
        if not path.startswith("work/R14-T008/"):
            paths.append(line)
    return paths


def main() -> int:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    before_paths = changed_paths_outside_evidence()

    zsh_version_proc = run(["zsh", "--version"])
    syntax_plugin = run(["zsh", "-n", "plugins/brew/brew.plugin.zsh"])
    syntax_test = run(["zsh", "-n", "plugins/brew/tests/brew.test.zsh"])
    fixture_proc = run(["zsh", "-df", str(TEST_FILE)])
    parsed = parse_fixture_output(fixture_proc.stdout)
    summary = re.search(
        r"^(\d+)\s+tests,\s+(\d+)\s+failures$",
        fixture_proc.stdout,
        re.MULTILINE,
    )
    fixture_tests = int(summary.group(1)) if summary else 0
    fixture_failures = int(summary.group(2)) if summary else -1

    contract_results = []
    for case in CASES:
        actual = parsed.get(
            case["name"],
            {
                "name": case["name"],
                "exit_status": None,
                "argv": [],
                "shell_state": [],
                "stderr": "",
            },
        )
        state_ok = state_is_unchanged(actual["shell_state"])
        actual["shell_state_unchanged"] = state_ok
        passed = (
            actual["exit_status"] == case["expected_exit_status"]
            and actual["argv"] == case["expected_argv"]
            and actual["stderr"] == case["expected_stderr"]
            and state_ok
        )
        contract_results.append(
            {
                "name": case["name"],
                "input_command": case["command"],
                "expected": {
                    "exit_status": case["expected_exit_status"],
                    "argv": case["expected_argv"],
                    "stderr": case["expected_stderr"],
                    "shell_state": "ZDOTDIR, HOMEBREW_PREFIX, and PATH remain unchanged",
                },
                "actual": actual,
                "passed": passed,
            }
        )

    after_paths = changed_paths_outside_evidence()
    outside_state_unchanged = before_paths == after_paths
    has_failure = any(
        result["passed"] and result["expected"]["exit_status"] != 0
        for result in contract_results
    )
    has_success = any(
        result["passed"] and result["expected"]["exit_status"] == 0
        for result in contract_results
    )
    fixture_names = {result["name"] for result in contract_results}
    overall_passed = (
        syntax_plugin.returncode == 0
        and syntax_test.returncode == 0
        and fixture_proc.returncode == 0
        and fixture_tests == len(CASES)
        and fixture_failures == 0
        and fixture_names == set(parsed)
        and all(result["passed"] for result in contract_results)
        and has_failure
        and has_success
        and outside_state_unchanged
    )

    report = {
        "task": "R14-T008",
        "item": "plugins/brew",
        "tool_versions": {
            "zsh": zsh_version_proc.stdout.strip(),
            "python3": sys.version.splitlines()[0],
        },
        "native_checks": {
            "plugin_syntax": {
                "command": "zsh -n plugins/brew/brew.plugin.zsh",
                "exit_status": syntax_plugin.returncode,
                "stderr": syntax_plugin.stderr,
            },
            "fixture_syntax": {
                "command": "zsh -n plugins/brew/tests/brew.test.zsh",
                "exit_status": syntax_test.returncode,
                "stderr": syntax_test.stderr,
            },
            "fixture_suite": {
                "command": f"zsh -df {TEST_FILE.relative_to(REPO_ROOT)}",
                "exit_status": fixture_proc.returncode,
                "tests": fixture_tests,
                "failures": fixture_failures,
                "stdout": fixture_proc.stdout,
                "stderr": fixture_proc.stderr,
            },
        },
        "inputs": CASES,
        "contract_cases": contract_results,
        "repository_state_outside_evidence_unchanged": outside_state_unchanged,
        "overall_passed": overall_passed,
    }
    (WORK_DIR / "inputs.json").write_text(
        json.dumps(CASES, indent=2) + "\n", encoding="utf-8"
    )
    (WORK_DIR / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# R14-T008 Evidence — `plugins/brew`",
        "",
        "## Tool versions",
        f"- zsh: `{report['tool_versions']['zsh']}`",
        f"- Python: `{report['tool_versions']['python3']}`",
        "",
        "## Native checks",
    ]
    for check in report["native_checks"].values():
        result = "PASS" if check["exit_status"] == 0 else "FAIL"
        lines.append(
            f"- `{check['command']}` — {result} (exit {check['exit_status']})"
        )
        if "tests" in check:
            lines[-1] += f"; {check['tests']} tests, {check['failures']} failures"
    lines.extend(
        [
            "",
            "## Alias contract cases",
            "| Test | Input | Expected exit | Actual exit | Actual argv | Shell state | Result |",
            "| --- | --- | ---: | ---: | --- | --- | --- |",
        ]
    )
    for result in contract_results:
        actual = result["actual"]
        argv = json.dumps(actual["argv"], ensure_ascii=True)
        state = "unchanged" if actual["shell_state_unchanged"] else "changed/missing"
        status = "PASS" if result["passed"] else "FAIL"
        lines.append(
            f"| `{result['name']}` | `{result['input_command']}` | "
            f"{result['expected']['exit_status']} | {actual['exit_status']} | "
            f"`{argv}` | {state} | **{status}** |"
        )
    lines.extend(
        [
            "",
            "The `bci_failure_preserves_cask_argument_and_status` case reaches the "
            "stub's real non-zero return (1); `bci_corrected_token_succeeds` then "
            "verifies the corrected invocation exits 0.",
            "",
            f"- Repository changes outside `work/R14-T008/` during the check: "
            f"`{'none' if outside_state_unchanged else 'detected'}`",
            f"- Overall result: **{'PASS' if overall_passed else 'FAIL'}**",
        ]
    )
    (WORK_DIR / "evidence.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(
        f"R14-T008 check: {fixture_tests} tests, {fixture_failures} failures; "
        f"{sum(bool(case['passed']) for case in contract_results)}/{len(contract_results)} contract cases passed"
    )
    for result in contract_results:
        actual = result["actual"]
        mark = "PASS" if result["passed"] else "FAIL"
        print(
            f"  [{mark}] {result['name']}: exit={actual['exit_status']}, "
            f"argv={json.dumps(actual['argv'])}"
        )
    if not overall_passed:
        print(f"Fixture stdout:\n{fixture_proc.stdout}", file=sys.stderr)
        print(f"Fixture stderr:\n{fixture_proc.stderr}", file=sys.stderr)
    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
