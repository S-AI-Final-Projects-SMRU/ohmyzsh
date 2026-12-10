#!/usr/bin/env python3
"""Contract and native check runner for R14-T003 (plugins/ant)."""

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
PLUGIN_FILE = REPO_ROOT / "plugins" / "ant" / "ant.plugin.zsh"
COMP_FILE = REPO_ROOT / "plugins" / "ant" / "_ant"
TEST_FILE = REPO_ROOT / "plugins" / "ant" / "tests" / "ant.test.zsh"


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


def make_ant_stub(path: Path, log_file: Path, *, exit_code: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    py_exe = sys.executable
    body = f"""#!{py_exe}
import json, os, sys
with open({json.dumps(str(log_file))}, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "cmd": os.path.basename(sys.argv[0]),
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
    }}) + "\\n")
if {exit_code} != 0:
    sys.stderr.write("Buildfile: build.xml failed\\n")
    sys.exit({exit_code})
sys.stdout.write(
    "Buildfile: build.xml\\n\\n"
    "Main targets:\\n\\n"
    " compile   Compile Java sources\\n"
    " test      Run unit tests\\n"
    " package   Build JAR artifact\\n"
    "Default target: compile\\n"
)
sys.exit(0)
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def snapshot_project(root: Path) -> dict[str, str | None]:
    if not root.exists():
        return {}
    snap: dict[str, str | None] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        snap[rel] = p.read_text(encoding="utf-8") if p.is_file() else None
    return snap


def run_isolated_ant_case(
    *,
    name: str,
    kind: str,
    initial_files: dict[str, tuple[str, int | None]],
    include_ant_stub: bool,
    ant_exit_code: int,
    pre_env_lines: list[str],
    action_lines: list[str],
    expected_exit: int,
    expected_calls: list[dict[str, object]],
    expected_compadd: list[str],
    expected_files_after: dict[str, str],
    expected_shell_after: dict[str, str],
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="r14-t003-") as tmp:
        tmp_path = Path(tmp)
        zdotdir = tmp_path / "zdotdir"
        home_dir = tmp_path / "home"
        cache_dir = tmp_path / "cache"
        stub_bin = tmp_path / "bin"
        project_dir = tmp_path / "project"
        log_file = tmp_path / "ant_calls.jsonl"
        compadd_log = tmp_path / "compadd.jsonl"
        state_file = tmp_path / "state.txt"
        for d in (zdotdir, home_dir, cache_dir, stub_bin, project_dir):
            d.mkdir(parents=True, exist_ok=True)

        if include_ant_stub:
            make_ant_stub(stub_bin / "ant", log_file, exit_code=ant_exit_code)
        # Symlink awk so _ant's pipeline works with isolated PATH.
        awk_path = Path("/usr/bin/awk")
        if awk_path.exists():
            (stub_bin / "awk").symlink_to(awk_path)

        for rel, (content, mtime) in initial_files.items():
            p = project_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            if mtime is not None:
                os.utime(p, (mtime, mtime))

        before_files = snapshot_project(project_dir)

        (zdotdir / ".zshrc").write_text(
            "\n".join(
                [
                    'fpath=("$ZSH/plugins/ant" $fpath)',
                    "autoload -Uz compinit",
                    "compinit -D -u",
                    *pre_env_lines,
                    'source "$ZSH/plugins/ant/ant.plugin.zsh"',
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        script_file = tmp_path / "run_case.zsh"
        action_block = "\n".join(action_lines)
        script = f"""
exec 3>| {json.dumps(str(state_file))}
builtin cd {json.dumps(str(project_dir))} || exit 99
typeset UNRELATED_VAR="keep-unrelated"
before_pwd=$PWD
before_path=$PATH
source "$ZDOTDIR/.zshrc" || exit 98
print -r -- "__BEFORE__ANT_ARGS=${{ANT_ARGS-UNSET}}" >&3
print -r -- "__BEFORE__COMP_ANT=${{_comps[ant]-UNSET}}" >&3
print -r -- "__BEFORE__UNRELATED_VAR=$UNRELATED_VAR" >&3
compadd() {{
  [[ $1 == -- ]] && shift
  for item in "$@"; do
    print -r -- "$item" >> {json.dumps(str(compadd_log))}
  done
}}
autoload +X _ant
{action_block}
case_rc=$?
[[ $PWD == $before_pwd ]] && pwd_match=1 || pwd_match=0
[[ $PATH == $before_path ]] && path_match=1 || path_match=0
print -r -- "__AFTER__PWD_MATCH=$pwd_match" >&3
print -r -- "__AFTER__PATH_MATCH=$path_match" >&3
print -r -- "__AFTER__ANT_ARGS=${{ANT_ARGS-UNSET}}" >&3
print -r -- "__AFTER__COMP_ANT=${{_comps[ant]-UNSET}}" >&3
print -r -- "__AFTER__UNRELATED_VAR=$UNRELATED_VAR" >&3
exit $case_rc
"""
        script_file.write_text(script, encoding="utf-8")
        env = {
            "ZDOTDIR": str(zdotdir),
            "HOME": str(home_dir),
            "ZSH": str(REPO_ROOT),
            "ZSH_CACHE_DIR": str(cache_dir),
            "PATH": str(stub_bin),
        }
        zsh_bin = shutil.which("zsh") or "/bin/zsh"
        proc = run_cmd([zsh_bin, "-df", str(script_file)], cwd=tmp_path, env=env)
        after_files = snapshot_project(project_dir)

        actual_calls: list[dict[str, object]] = []
        if log_file.exists():
            for line in log_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    c = json.loads(line)
                    if c.get("cwd") in (str(project_dir), str(project_dir.resolve())):
                        c["cwd"] = "<PROJECT_DIR>"
                    actual_calls.append(c)

        actual_compadd: list[str] = []
        if compadd_log.exists():
            actual_compadd = compadd_log.read_text(encoding="utf-8").splitlines()

        before_shell: dict[str, str] = {}
        after_shell: dict[str, str] = {}
        if state_file.exists():
            for line in state_file.read_text(encoding="utf-8").splitlines():
                if line.startswith("__BEFORE__") and "=" in line:
                    k, v = line.removeprefix("__BEFORE__").split("=", 1)
                    before_shell[k] = v
                elif line.startswith("__AFTER__") and "=" in line:
                    k, v = line.removeprefix("__AFTER__").split("=", 1)
                    after_shell[k] = v

        assertions: list[str] = []
        if proc.returncode != expected_exit:
            assertions.append(f"exit status mismatch: expected {expected_exit}, got {proc.returncode}")
        if actual_calls != expected_calls:
            assertions.append(f"calls mismatch: expected {expected_calls!r}, got {actual_calls!r}")
        if actual_compadd != expected_compadd:
            assertions.append(f"compadd mismatch: expected {expected_compadd!r}, got {actual_compadd!r}")
        if after_files != expected_files_after:
            assertions.append(f"files after mismatch: expected {expected_files_after!r}, got {after_files!r}")
        for sk, sv in expected_shell_after.items():
            if after_shell.get(sk) != sv:
                assertions.append(f"shell state {sk} mismatch: expected {sv!r}, got {after_shell.get(sk)!r}")

        return {
            "name": name,
            "kind": kind,
            "passed": len(assertions) == 0,
            "failures": assertions,
            "input": {
                "initial_files": list(initial_files.keys()),
                "include_ant_stub": include_ant_stub,
                "ant_exit_code": ant_exit_code,
                "pre_env_lines": pre_env_lines,
                "action_lines": action_lines,
            },
            "expected": {
                "exit_status": expected_exit,
                "calls": expected_calls,
                "compadd": expected_compadd,
                "files_after": expected_files_after,
                "shell_after": expected_shell_after,
            },
            "actual": {
                "exit_status": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "calls": actual_calls,
                "compadd": actual_compadd,
                "before_files": before_files,
                "after_files": after_files,
                "before_shell": before_shell,
                "after_shell": after_shell,
            },
        }


def main() -> int:
    zsh_ver = run_cmd(["zsh", "--version"]).stdout.strip()
    py_ver = sys.version.splitlines()[0].strip()
    git_branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    git_status_before = run_cmd(["git", "status", "--porcelain", "--untracked-files=no"]).stdout

    syntax_plugin = run_cmd(["zsh", "-n", str(PLUGIN_FILE)])
    syntax_comp = run_cmd(["zsh", "-n", str(COMP_FILE)])
    syntax_test = run_cmd(["zsh", "-n", str(TEST_FILE)])
    fixture_proc = run_cmd(["zsh", "-df", str(TEST_FILE)])
    summary_match = re.search(
        r"^(\d+)\s+tests,\s+(\d+)\s+failures$", fixture_proc.stdout, re.MULTILINE
    )
    fixture_tests = int(summary_match.group(1)) if summary_match else 0
    fixture_failures = int(summary_match.group(2)) if summary_match else -1

    base_shell = {
        "PWD_MATCH": "1",
        "PATH_MATCH": "1",
        "ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger",
        "COMP_ANT": "_ant",
        "UNRELATED_VAR": "keep-unrelated",
    }

    contract_cases = [
        run_isolated_ant_case(
            name="init_sets_default_ant_args_and_preserves_unrelated",
            kind="ordinary_success",
            initial_files={"unrelated.txt": ("keep\n", None)},
            include_ant_stub=True,
            ant_exit_code=0,
            pre_env_lines=["unset ANT_ARGS"],
            action_lines=[],
            expected_exit=0,
            expected_calls=[],
            expected_compadd=[],
            expected_files_after={"unrelated.txt": "keep\n"},
            expected_shell_after=base_shell,
        ),
        run_isolated_ant_case(
            name="init_preserves_existing_ant_args",
            kind="ordinary_success",
            initial_files={"unrelated.txt": ("keep\n", None)},
            include_ant_stub=True,
            ant_exit_code=0,
            pre_env_lines=['export ANT_ARGS="-quiet"'],
            action_lines=[],
            expected_exit=0,
            expected_calls=[],
            expected_compadd=[],
            expected_files_after={"unrelated.txt": "keep\n"},
            expected_shell_after={**base_shell, "ANT_ARGS": "-quiet"},
        ),
        run_isolated_ant_case(
            name="completion_generates_ant_targets_and_preserves_unrelated",
            kind="ordinary_success",
            initial_files={
                "build.xml": ("<project/>\n", None),
                "unrelated.txt": ("keep\n", None),
            },
            include_ant_stub=True,
            ant_exit_code=0,
            pre_env_lines=["unset ANT_ARGS"],
            action_lines=["_ant"],
            expected_exit=0,
            expected_calls=[{"cmd": "ant", "argv": ["-p"], "cwd": "<PROJECT_DIR>"}],
            expected_compadd=["compile", "test", "package"],
            expected_files_after={
                ".ant_targets": "compile\ntest\npackage\n",
                "build.xml": "<project/>\n",
                "unrelated.txt": "keep\n",
            },
            expected_shell_after=base_shell,
        ),
        run_isolated_ant_case(
            name="completion_uses_cached_ant_targets_without_running_ant",
            kind="ordinary_success",
            initial_files={
                "build.xml": ("<project/>\n", 1700000000),
                ".ant_targets": ("compile\ntest\n", 1700000100),
                "unrelated.txt": ("keep\n", None),
            },
            include_ant_stub=True,
            ant_exit_code=0,
            pre_env_lines=["unset ANT_ARGS"],
            action_lines=["_ant"],
            expected_exit=0,
            expected_calls=[],
            expected_compadd=["compile", "test"],
            expected_files_after={
                ".ant_targets": "compile\ntest\n",
                "build.xml": "<project/>\n",
                "unrelated.txt": "keep\n",
            },
            expected_shell_after=base_shell,
        ),
        run_isolated_ant_case(
            name="missing_build_xml_skips_ant_and_creates_no_cache",
            kind="empty_missing_state",
            initial_files={"unrelated.txt": ("keep\n", None)},
            include_ant_stub=True,
            ant_exit_code=0,
            pre_env_lines=["unset ANT_ARGS"],
            action_lines=["_ant"],
            expected_exit=0,
            expected_calls=[],
            expected_compadd=[],
            expected_files_after={"unrelated.txt": "keep\n"},
            expected_shell_after=base_shell,
        ),
        run_isolated_ant_case(
            name="failed_ant_p_preserves_existing_cache_and_exits_nonzero",
            kind="empty_missing_state",
            initial_files={
                "build.xml": ("<project/>\n", 1700000200),
                ".ant_targets": ("old_target\n", 1700000000),
                "unrelated.txt": ("keep\n", None),
            },
            include_ant_stub=True,
            ant_exit_code=1,
            pre_env_lines=["unset ANT_ARGS"],
            action_lines=["_ant"],
            expected_exit=1,
            expected_calls=[{"cmd": "ant", "argv": ["-p"], "cwd": "<PROJECT_DIR>"}],
            expected_compadd=[],
            expected_files_after={
                ".ant_targets": "old_target\n",
                "build.xml": "<project/>\n",
                "unrelated.txt": "keep\n",
            },
            expected_shell_after=base_shell,
        ),
    ]

    git_status_after = run_cmd(["git", "status", "--porcelain", "--untracked-files=no"]).stdout

    has_success = any(c["kind"] == "ordinary_success" and c["passed"] for c in contract_cases)
    has_edge = any(c["kind"] == "empty_missing_state" and c["passed"] for c in contract_cases)

    overall_passed = (
        syntax_plugin.returncode == 0
        and syntax_comp.returncode == 0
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
        "task": "R14-T003",
        "item": "plugins/ant",
        "tool_versions": {
            "zsh": zsh_ver,
            "python3": py_ver,
            "git_branch": git_branch,
        },
        "native_checks": {
            "zsh_n_plugin": {
                "command": "zsh -n plugins/ant/ant.plugin.zsh",
                "exit_status": syntax_plugin.returncode,
                "stderr": syntax_plugin.stderr,
            },
            "zsh_n_comp": {
                "command": "zsh -n plugins/ant/_ant",
                "exit_status": syntax_comp.returncode,
                "stderr": syntax_comp.stderr,
            },
            "zsh_n_test": {
                "command": "zsh -n plugins/ant/tests/ant.test.zsh",
                "exit_status": syntax_test.returncode,
                "stderr": syntax_test.stderr,
            },
            "fixture_suite": {
                "command": "zsh -df plugins/ant/tests/ant.test.zsh",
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
    (WORK_DIR / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        "# R14-T003 Evidence — `plugins/ant`",
        "",
        "## Tool Versions & Git Context",
        f"- `zsh`: `{zsh_ver}`",
        f"- `python3`: `{py_ver}`",
        f"- Branch: `{git_branch}`",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/ant/ant.plugin.zsh` -> exit `{syntax_plugin.returncode}`",
        f"- `zsh -n plugins/ant/_ant` -> exit `{syntax_comp.returncode}`",
        f"- `zsh -n plugins/ant/tests/ant.test.zsh` -> exit `{syntax_test.returncode}`",
        f"- `zsh -df plugins/ant/tests/ant.test.zsh` -> exit `{fixture_proc.returncode}` (`{fixture_tests} tests, {fixture_failures} failures`)",
        "",
        "## Isolated Contract Cases (Before/After Files & Shell State)",
        "| Case | Kind | Expected Exit | Actual Exit | Calls Logged | Compadd Candidates | Status |",
        "| --- | --- | ---: | ---: | --- | --- | --- |",
    ]
    for c in contract_cases:
        calls_str = ", ".join(
            f"{call['cmd']} {json.dumps(call['argv'])}"
            for call in c["actual"]["calls"]  # type: ignore[index]
        ) or "(none)"
        comp_str = ", ".join(c["actual"]["compadd"]) or "(none)"  # type: ignore[index]
        status_str = "PASS" if c["passed"] else "FAIL"
        md_lines.append(
            f"| `{c['name']}` | `{c['kind']}` | `{c['expected']['exit_status']}` | `{c['actual']['exit_status']}` | `{calls_str}` | `{comp_str}` | **{status_str}** |"
        )
    md_lines.extend(
        [
            "",
            "### Before/after state",
            "",
            "| Case | Files before | Files after | Shell before | Shell after |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for c in contract_cases:
        actual = c["actual"]
        before_files = json.dumps(actual["before_files"], sort_keys=True)
        after_files = json.dumps(actual["after_files"], sort_keys=True)
        before_shell = json.dumps(actual["before_shell"], sort_keys=True)
        after_shell = json.dumps(actual["after_shell"], sort_keys=True)
        md_lines.append(
            f"| `{c['name']}` | `{before_files}` | `{after_files}` | "
            f"`{before_shell}` | `{after_shell}` |"
        )
    md_lines.extend(
        [
            "",
            "The JSON report records each case's separate argv, files and shell definitions "
            "before and after execution. In particular, completion creates `.ant_targets` "
            "from `ant -p` output while leaving `unrelated.txt` unchanged; when `ant -p` "
            "fails, the previous `.ant_targets` contents remain unchanged and the exit "
            "status is `1`.",
            "",
            f"- Tracked repository state unchanged during check run: `{git_status_before == git_status_after}`",
            f"- Overall check result: **{'PASS' if overall_passed else 'FAIL'}**",
        ]
    )
    (WORK_DIR / "evidence.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(
        f"R14-T003 check: fixture_tests={fixture_tests} fixture_failures={fixture_failures} "
        f"contract_cases={len(contract_cases)} passed={sum(1 for c in contract_cases if c['passed'])}/{len(contract_cases)}"
    )
    for c in contract_cases:
        tag = "PASS" if c["passed"] else "FAIL"
        actual = c["actual"]
        print(
            f"  [{tag}] {c['name']} (kind={c['kind']}, "
            f"exit={actual['exit_status']}, argv={json.dumps(actual['calls'])}, "
            f"files_before={json.dumps(actual['before_files'], sort_keys=True)}, "
            f"files_after={json.dumps(actual['after_files'], sort_keys=True)}, "
            f"shell_before={json.dumps(actual['before_shell'], sort_keys=True)}, "
            f"shell_after={json.dumps(actual['after_shell'], sort_keys=True)}, "
            f"compadd={actual['compadd']})"
        )
        for fmsg in c["failures"]:  # type: ignore[attr-defined]
            print(f"    -> {fmsg}", file=sys.stderr)

    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
