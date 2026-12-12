#!/usr/bin/env python3
"""Contract and native check runner for R14-T001 (plugins/rails)."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = Path(__file__).resolve().parent
PLUGIN_FILE = REPO_ROOT / "plugins" / "rails" / "rails.plugin.zsh"
TEST_FILE = REPO_ROOT / "plugins" / "rails" / "tests" / "rails.test.zsh"


def run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def make_json_stub(path: Path, *, mode: str = "generic") -> None:
    """Create an executable stub script that records exact argv as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    py_exe = sys.executable
    if mode == "tail":
        body = f"""#!{py_exe}
import json, os, sys
log_path = os.environ["CONTRACT_STUB_LOG"]
with open(log_path, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "cmd": os.path.basename(sys.argv[0]),
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
    }}) + "\\n")
target = sys.argv[-1] if len(sys.argv) > 1 else ""
if not target or not os.path.exists(target):
    sys.stderr.write(f"tail: {{target}}: No such file or directory\\n")
    sys.exit(1)
with open(target, "r", encoding="utf-8") as f:
    sys.stdout.write(f.read())
sys.exit(int(os.environ.get("CONTRACT_STUB_EXIT", "0")))
"""
    else:
        body = f"""#!{py_exe}
import json, os, sys
log_path = os.environ["CONTRACT_STUB_LOG"]
with open(log_path, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "cmd": os.path.basename(sys.argv[0]),
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
    }}) + "\\n")
stdout_msg = os.environ.get("CONTRACT_STUB_STDOUT", "")
stderr_msg = os.environ.get("CONTRACT_STUB_STDERR", "")
if stdout_msg:
    sys.stdout.write(stdout_msg + "\\n")
if stderr_msg:
    sys.stderr.write(stderr_msg + "\\n")
sys.exit(int(os.environ.get("CONTRACT_STUB_EXIT", "0")))
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def snapshot_tree(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def run_isolated_zsh_case(
    *,
    name: str,
    kind: str,
    setup_files: list[str],
    file_contents: dict[str, str],
    stub_commands: list[str],
    tail_stub: bool,
    zsh_snippet: str,
    expected_exit: int,
    expected_stdout: str,
    expected_stderr_exact: str | None = None,
    expected_stderr_nonempty: bool = False,
    expected_calls: list[dict[str, object]],
    expected_shell_state: dict[str, str],
    stub_stdout: str = "",
    stub_stderr: str = "",
    stub_exit: int = 0,
) -> dict[str, object]:
    """Execute one isolated ZDOTDIR + temporary PATH contract test."""
    with tempfile.TemporaryDirectory(prefix="r14-t001-") as tmp:
        tmp_path = Path(tmp)
        zdotdir = tmp_path / "zdotdir"
        home_dir = tmp_path / "home"
        cache_dir = tmp_path / "cache"
        stub_bin = tmp_path / "bin"
        project_dir = tmp_path / "project"
        log_file = tmp_path / "stub_calls.jsonl"
        for d in (zdotdir, home_dir, cache_dir, stub_bin, project_dir):
            d.mkdir(parents=True, exist_ok=True)

        # Write isolated .zshrc in temporary ZDOTDIR for explicit plugin bootstrap.
        (zdotdir / ".zshrc").write_text(
            "\n".join(
                [
                    'fpath=("$ZSH/plugins/rails" $fpath)',
                    "autoload -Uz compinit",
                    "compinit -D -u",
                    'source "$ZSH/plugins/rails/rails.plugin.zsh"',
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        for rel in setup_files:
            make_json_stub(project_dir / rel)
        for rel, content in file_contents.items():
            target = project_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        for cmd in stub_commands:
            make_json_stub(stub_bin / cmd)
        if tail_stub:
            make_json_stub(stub_bin / "tail", mode="tail")

        before_files = snapshot_tree(project_dir)

        env = {
            "ZDOTDIR": str(zdotdir),
            "HOME": str(home_dir),
            "ZSH": str(REPO_ROOT),
            "ZSH_CACHE_DIR": str(cache_dir),
            "PATH": str(stub_bin),
            "CONTRACT_STUB_LOG": str(log_file),
            "CONTRACT_STUB_STDOUT": stub_stdout,
            "CONTRACT_STUB_STDERR": stub_stderr,
            "CONTRACT_STUB_EXIT": str(stub_exit),
        }

        script_file = tmp_path / "run_case.zsh"
        state_file = tmp_path / "shell_state.txt"
        script = f"""
exec 3>| {json.dumps(str(state_file))}
source "$ZDOTDIR/.zshrc" || exit 98
builtin cd {json.dumps(str(project_dir))} || exit 99
before_pwd=$PWD
before_path=$PATH
{zsh_snippet}
case_rc=$?
[[ $PWD == $before_pwd ]] && pwd_match=1 || pwd_match=0
[[ $PATH == $before_path ]] && path_match=1 || path_match=0
print -r -- "__STATE__PWD_MATCH=$pwd_match" >&3
print -r -- "__STATE__PATH_MATCH=$path_match" >&3
print -r -- "__STATE__ALIAS_RAILS=${{aliases[rails]}}" >&3
print -r -- "__STATE__ALIAS_RAKE=${{aliases[rake]}}" >&3
print -r -- "__STATE__ALIAS_DEVLOG=${{aliases[devlog]}}" >&3
print -r -- "__STATE__COMP_RAILS=${{_comps[rails]}}" >&3
print -r -- "__STATE__COMP_RAKE=${{_comps[rake]}}" >&3
exit $case_rc
"""
        script_file.write_text(script, encoding="utf-8")
        zsh_bin = shutil.which("zsh") or "/bin/zsh"
        full_cmd = [zsh_bin, "-df", str(script_file)]
        proc = run_cmd(full_cmd, cwd=tmp_path, env=env)
        after_files = snapshot_tree(project_dir)

        actual_calls: list[dict[str, object]] = []
        if log_file.exists():
            for line in log_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    actual_calls.append(json.loads(line))

        actual_shell_state: dict[str, str] = {}
        if state_file.exists():
            for line in state_file.read_text(encoding="utf-8").splitlines():
                if line.startswith("__STATE__") and "=" in line:
                    k, v = line.removeprefix("__STATE__").split("=", 1)
                    actual_shell_state[k] = v

        # Normalize temporary project_dir path inside logged cwd for comparison.
        resolved_project_dir = str(project_dir.resolve())
        normalized_actual_calls = []
        for call in actual_calls:
            c = dict(call)
            if c.get("cwd") in (str(project_dir), resolved_project_dir):
                c["cwd"] = "<PROJECT_DIR>"
            normalized_actual_calls.append(c)

        assertions: list[str] = []
        if proc.returncode != expected_exit:
            assertions.append(
                f"exit status mismatch: expected {expected_exit}, got {proc.returncode}"
            )
        if proc.stdout != expected_stdout:
            assertions.append(
                f"stdout mismatch: expected {expected_stdout!r}, got {proc.stdout!r}"
            )
        if expected_stderr_exact is not None and proc.stderr != expected_stderr_exact:
            assertions.append(
                f"stderr mismatch: expected {expected_stderr_exact!r}, got {proc.stderr!r}"
            )
        if expected_stderr_nonempty and not proc.stderr.strip():
            assertions.append("expected non-empty stderr, got empty")
        if not expected_stderr_nonempty and expected_stderr_exact is None and proc.stderr:
            assertions.append(f"expected empty stderr, got {proc.stderr!r}")
        if normalized_actual_calls != expected_calls:
            assertions.append(
                f"stub argv/calls mismatch: expected {expected_calls!r}, got {normalized_actual_calls!r}"
            )
        if before_files != after_files:
            assertions.append(
                f"project state mutated: before={before_files!r}, after={after_files!r}"
            )
        for sk, sv in expected_shell_state.items():
            if actual_shell_state.get(sk) != sv:
                assertions.append(
                    f"shell state {sk} mismatch: expected {sv!r}, got {actual_shell_state.get(sk)!r}"
                )

        return {
            "name": name,
            "kind": kind,
            "passed": len(assertions) == 0,
            "failures": assertions,
            "input": {
                "setup_files": setup_files,
                "file_contents_keys": sorted(file_contents.keys()),
                "stub_commands": stub_commands + (["tail"] if tail_stub else []),
                "zsh_snippet": zsh_snippet.strip(),
            },
            "expected": {
                "exit_status": expected_exit,
                "stdout": expected_stdout,
                "stderr": expected_stderr_exact
                if expected_stderr_exact is not None
                else ("<non-empty>" if expected_stderr_nonempty else ""),
                "calls": expected_calls,
                "project_files_unchanged": True,
                "shell_state": expected_shell_state,
            },
            "actual": {
                "exit_status": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "calls": normalized_actual_calls,
                "before_files": before_files,
                "after_files": after_files,
                "shell_state": actual_shell_state,
            },
        }


def main() -> int:
    # Tool versions and git context
    zsh_ver = run_cmd(["zsh", "--version"]).stdout.strip()
    py_ver = sys.version.splitlines()[0].strip()
    git_branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    git_head = run_cmd(["git", "rev-parse", "HEAD"]).stdout.strip()
    git_status_before = run_cmd(
        ["git", "status", "--porcelain", "--untracked-files=no"]
    ).stdout

    # 1. Native syntax checks
    syntax_plugin = run_cmd(["zsh", "-n", str(PLUGIN_FILE)])
    syntax_test = run_cmd(["zsh", "-n", str(TEST_FILE)])

    # 2. Focused zsh fixture test suite
    fixture_proc = run_cmd(["zsh", "-df", str(TEST_FILE)])
    summary_match = re.search(
        r"^(\d+)\s+tests,\s+(\d+)\s+failures$", fixture_proc.stdout, re.MULTILINE
    )
    fixture_tests = int(summary_match.group(1)) if summary_match else 0
    fixture_failures = int(summary_match.group(2)) if summary_match else -1

    # 3. Isolated ZDOTDIR + PATH contract tests with JSON argv logging
    base_shell_state = {
        "PWD_MATCH": "1",
        "PATH_MATCH": "1",
        "ALIAS_RAILS": "_rails_command",
        "ALIAS_RAKE": "_rake_command",
        "ALIAS_DEVLOG": "tail -f log/development.log",
        "COMP_RAILS": "_rails",
        "COMP_RAKE": "_rake",
    }

    contract_cases = [
        run_isolated_zsh_case(
            name="rails_bin_stubs_success_and_quoting",
            kind="ordinary_success",
            setup_files=["bin/stubs/rails", "bin/rails", "script/rails", "script/server"],
            file_contents={},
            stub_commands=["rails", "ruby"],
            tail_stub=False,
            zsh_snippet='rails console "arg with spaces" "it\'s ok"',
            expected_exit=0,
            expected_stdout="stubs-dispatch\n",
            expected_calls=[
                {
                    "cmd": "rails",
                    "argv": ["console", "arg with spaces", "it's ok"],
                    "cwd": "<PROJECT_DIR>",
                }
            ],
            expected_shell_state=base_shell_state,
            stub_stdout="stubs-dispatch",
        ),
        run_isolated_zsh_case(
            name="rails_script_server_legacy_dispatch",
            kind="ordinary_success",
            setup_files=["script/server"],
            file_contents={},
            stub_commands=["ruby"],
            tail_stub=False,
            zsh_snippet='rails console "env with spaces" --sandbox',
            expected_exit=0,
            expected_stdout="legacy-dispatch\n",
            expected_calls=[
                {
                    "cmd": "ruby",
                    "argv": ["script/console", "env with spaces", "--sandbox"],
                    "cwd": "<PROJECT_DIR>",
                }
            ],
            expected_shell_state=base_shell_state,
            stub_stdout="legacy-dispatch",
        ),
        run_isolated_zsh_case(
            name="rails_script_server_empty_args_failure",
            kind="empty_missing_state",
            setup_files=["script/server"],
            file_contents={},
            stub_commands=["ruby"],
            tail_stub=False,
            zsh_snippet="rails",
            expected_exit=1,
            expected_stdout="",
            expected_stderr_exact="rails: missing script name under script/\n",
            expected_calls=[],
            expected_shell_state=base_shell_state,
        ),
        run_isolated_zsh_case(
            name="rails_missing_from_path_failure",
            kind="empty_missing_state",
            setup_files=[],
            file_contents={},
            stub_commands=[],
            tail_stub=False,
            zsh_snippet="rails --version",
            expected_exit=127,
            expected_stdout="",
            expected_stderr_nonempty=True,
            expected_calls=[],
            expected_shell_state=base_shell_state,
        ),
        run_isolated_zsh_case(
            name="rake_gemfile_bundle_exec_success",
            kind="ordinary_success",
            setup_files=[],
            file_contents={"Gemfile": "source 'https://rubygems.org'\n"},
            stub_commands=["bundle", "rake"],
            tail_stub=False,
            zsh_snippet='rake db:migrate "NAME=add users"',
            expected_exit=0,
            expected_stdout="bundle-rake\n",
            expected_calls=[
                {
                    "cmd": "bundle",
                    "argv": ["exec", "rake", "db:migrate", "NAME=add users"],
                    "cwd": "<PROJECT_DIR>",
                }
            ],
            expected_shell_state=base_shell_state,
            stub_stdout="bundle-rake",
        ),
        run_isolated_zsh_case(
            name="rake_gemfile_without_bundle_fallback_success",
            kind="empty_missing_state",
            setup_files=[],
            file_contents={"Gemfile": "source 'https://rubygems.org'\n"},
            stub_commands=["rake"],
            tail_stub=False,
            zsh_snippet='rake "task with spaces"',
            expected_exit=0,
            expected_stdout="fallback-rake\n",
            expected_calls=[
                {
                    "cmd": "rake",
                    "argv": ["task with spaces"],
                    "cwd": "<PROJECT_DIR>",
                }
            ],
            expected_shell_state=base_shell_state,
            stub_stdout="fallback-rake",
        ),
        run_isolated_zsh_case(
            name="devlog_existing_file_success",
            kind="ordinary_success",
            setup_files=[],
            file_contents={"log/development.log": "Started GET / 200 OK\n"},
            stub_commands=[],
            tail_stub=True,
            zsh_snippet="devlog",
            expected_exit=0,
            expected_stdout="Started GET / 200 OK\n",
            expected_calls=[
                {
                    "cmd": "tail",
                    "argv": ["-f", "log/development.log"],
                    "cwd": "<PROJECT_DIR>",
                }
            ],
            expected_shell_state=base_shell_state,
        ),
        run_isolated_zsh_case(
            name="devlog_missing_logfile_failure",
            kind="empty_missing_state",
            setup_files=[],
            file_contents={},
            stub_commands=[],
            tail_stub=True,
            zsh_snippet="devlog",
            expected_exit=1,
            expected_stdout="",
            expected_stderr_exact="tail: log/development.log: No such file or directory\n",
            expected_calls=[
                {
                    "cmd": "tail",
                    "argv": ["-f", "log/development.log"],
                    "cwd": "<PROJECT_DIR>",
                }
            ],
            expected_shell_state=base_shell_state,
        ),
    ]

    git_status_after = run_cmd(
        ["git", "status", "--porcelain", "--untracked-files=no"]
    ).stdout

    has_success = any(c["kind"] == "ordinary_success" and c["passed"] for c in contract_cases)
    has_edge = any(c["kind"] == "empty_missing_state" and c["passed"] for c in contract_cases)

    overall_passed = (
        syntax_plugin.returncode == 0
        and syntax_test.returncode == 0
        and fixture_proc.returncode == 0
        and fixture_tests > 0
        and fixture_failures == 0
        and len(contract_cases) > 0
        and all(c["passed"] for c in contract_cases)
        and has_success
        and has_edge
        and git_status_before == git_status_after
    )

    report = {
        "task": "R14-T001",
        "item": "plugins/rails",
        "tool_versions": {
            "zsh": zsh_ver,
            "python3": py_ver,
            "git_branch": git_branch,
            "git_head": git_head,
        },
        "native_checks": {
            "zsh_n_plugin": {
                "command": "zsh -n plugins/rails/rails.plugin.zsh",
                "exit_status": syntax_plugin.returncode,
                "stderr": syntax_plugin.stderr,
            },
            "zsh_n_test": {
                "command": "zsh -n plugins/rails/tests/rails.test.zsh",
                "exit_status": syntax_test.returncode,
                "stderr": syntax_test.stderr,
            },
            "fixture_suite": {
                "command": "zsh -df plugins/rails/tests/rails.test.zsh",
                "exit_status": fixture_proc.returncode,
                "tests_count": fixture_tests,
                "failures_count": fixture_failures,
                "stdout": fixture_proc.stdout,
                "stderr": fixture_proc.stderr,
            },
        },
        "contract_cases": contract_cases,
        "repo_tracked_state_unchanged": git_status_before == git_status_after,
        "overall_passed": overall_passed,
    }

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    results_path = WORK_DIR / "results.json"
    results_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    # Write concise human-readable evidence markdown
    md_lines = [
        "# R14-T001 Evidence — `plugins/rails`",
        "",
        "## Tool Versions & Git Context",
        f"- `zsh`: `{zsh_ver}`",
        f"- `python3`: `{py_ver}`",
        f"- Branch: `{git_branch}` (`{git_head}`)",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/rails/rails.plugin.zsh` -> exit `{syntax_plugin.returncode}`",
        f"- `zsh -n plugins/rails/tests/rails.test.zsh` -> exit `{syntax_test.returncode}`",
        f"- `zsh -df plugins/rails/tests/rails.test.zsh` -> exit `{fixture_proc.returncode}` (`{fixture_tests} tests, {fixture_failures} failures`)",
        "",
        "## Isolated Contract Cases (`ZDOTDIR` + `ZSH` + `compinit` + Stub `PATH`)",
        "| Case | Kind | Expected Exit | Actual Exit | Argv Logged | Status |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for c in contract_cases:
        argv_str = ", ".join(
            f"{call['cmd']} {json.dumps(call['argv'])}"
            for call in c["actual"]["calls"]  # type: ignore[index]
        ) or "(none)"
        status_str = "PASS" if c["passed"] else "FAIL"
        md_lines.append(
            f"| `{c['name']}` | `{c['kind']}` | `{c['expected']['exit_status']}` | `{c['actual']['exit_status']}` | `{argv_str}` | **{status_str}** |"
        )
    md_lines.extend(
        [
            "",
            f"- Tracked repository state unchanged during check run: `{git_status_before == git_status_after}`",
            f"- Overall check result: **{'PASS' if overall_passed else 'FAIL'}**",
        ]
    )
    (WORK_DIR / "evidence.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(
        f"R14-T001 check: fixture_tests={fixture_tests} fixture_failures={fixture_failures} "
        f"contract_cases={len(contract_cases)} passed={sum(1 for c in contract_cases if c['passed'])}/{len(contract_cases)}"
    )
    for c in contract_cases:
        tag = "PASS" if c["passed"] else "FAIL"
        print(
            f"  [{tag}] {c['name']} (kind={c['kind']}, exit={c['actual']['exit_status']}, calls={c['actual']['calls']})"
        )
        for fmsg in c["failures"]:  # type: ignore[attr-defined]
            print(f"    -> {fmsg}", file=sys.stderr)

    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
