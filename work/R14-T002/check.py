#!/usr/bin/env python3
"""Contract and native check runner for R14-T002 (plugins/nvm)."""

from __future__ import annotations

import json
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = Path(__file__).resolve().parent
PLUGIN_FILE = REPO_ROOT / "plugins" / "nvm" / "nvm.plugin.zsh"
TEST_FILE = REPO_ROOT / "plugins" / "nvm" / "tests" / "nvm.test.zsh"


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


def make_json_stub(path: Path) -> None:
    """Create an executable stub script that records exact argv as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    py_exe = sys.executable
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
if stdout_msg:
    sys.stdout.write(stdout_msg + "\\n")
sys.exit(int(os.environ.get("CONTRACT_STUB_EXIT", "0")))
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def create_nvm_fixture(nvm_dir: Path, log_file: Path) -> None:
    """Create a minimal nvm.sh and bash_completion fixture that logs JSON events."""
    nvm_dir.mkdir(parents=True, exist_ok=True)
    py_exe = sys.executable
    # Helper binary used by nvm() shell function to record exact JSON argv.
    helper = nvm_dir / "_log_json.py"
    helper.write_text(
        f"""#!{py_exe}
import json, os, sys
with open({json.dumps(str(log_file))}, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"cmd": sys.argv[1], "argv": sys.argv[2:], "cwd": os.getcwd()}}) + "\\n")
""",
        encoding="utf-8",
    )
    helper.chmod(helper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    (nvm_dir / "nvm.sh").write_text(
        f"""{json.dumps(str(helper))} source_nvm.sh
nvm() {{
  {json.dumps(str(helper))} nvm "$@"
  case "$1" in
    version)
      if [[ "$2" == "default" ]]; then
        print -r -- "v20.0.0"
      elif [[ -n "$2" ]]; then
        print -r -- "$2"
      else
        print -r -- "v18.0.0"
      fi
      ;;
  esac
  return 0
}}
nvm_find_nvmrc() {{
  if [[ -f "$PWD/.nvmrc" ]]; then
    print -r -- "$PWD/.nvmrc"
  fi
}}
""",
        encoding="utf-8",
    )
    (nvm_dir / "bash_completion").write_text(
        f"""{json.dumps(str(helper))} source_bash_completion "${{ZSH_VERSION-UNSET}}"
_mock_nvm_comp() {{ :; }}
complete -F _mock_nvm_comp nvm
""",
        encoding="utf-8",
    )


def snapshot_tree(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def run_isolated_nvm_case(
    *,
    name: str,
    kind: str,
    create_nvm: bool,
    project_files: dict[str, str],
    stub_commands: list[str],
    symlink_bins: list[str] = (),
    zstyle_lines: list[str],
    action_lines: list[str],
    expected_exit: int,
    expected_stdout: str,
    expected_stderr_nonempty: bool = False,
    expected_calls: list[dict[str, object]],
    expected_shell_state: dict[str, str],
    stub_stdout: str = "",
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="r14-t002-") as tmp:
        tmp_path = Path(tmp)
        zdotdir = tmp_path / "zdotdir"
        home_dir = tmp_path / "home"
        cache_dir = tmp_path / "cache"
        stub_bin = tmp_path / "bin"
        project_dir = tmp_path / "project"
        nvm_dir = tmp_path / "nvm_dir"
        log_file = tmp_path / "calls.jsonl"
        for d in (zdotdir, home_dir, cache_dir, stub_bin, project_dir):
            d.mkdir(parents=True, exist_ok=True)

        if create_nvm:
            create_nvm_fixture(nvm_dir, log_file)
        for rel, content in project_files.items():
            p = project_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        for cmd in stub_commands:
            make_json_stub(stub_bin / cmd)
        for src_bin in symlink_bins:
            src_path = Path(src_bin)
            if src_path.exists():
                (stub_bin / src_path.name).symlink_to(src_path)

        before_files = snapshot_tree(project_dir)

        nvm_export = f'export NVM_DIR="{nvm_dir}"' if create_nvm else "unset NVM_DIR"
        zshrc_lines = [
            "autoload -Uz compinit",
            "compinit -D -u",
            nvm_export,
            *zstyle_lines,
            'source "$ZSH/plugins/nvm/nvm.plugin.zsh"',
        ]
        (zdotdir / ".zshrc").write_text("\n".join(zshrc_lines) + "\n", encoding="utf-8")

        state_file = tmp_path / "shell_state.txt"
        script_file = tmp_path / "run_case.zsh"
        action_block = "\n".join(action_lines)
        script = f"""
exec 3>| {json.dumps(str(state_file))}
builtin cd {json.dumps(str(project_dir))} || exit 99
before_pwd=$PWD
before_path=$PATH
source "$ZDOTDIR/.zshrc" || exit 98
{action_block}
case_rc=$?
[[ $PWD == $before_pwd ]] && pwd_match=1 || pwd_match=0
[[ $PATH == $before_path ]] && path_match=1 || path_match=0
print -r -- "__STATE__PWD_MATCH=$pwd_match" >&3
print -r -- "__STATE__PATH_MATCH=$path_match" >&3
print -r -- "__STATE__FN_NVM=${{+functions[nvm]}}" >&3
print -r -- "__STATE__FN_LAZY_LOAD=${{+functions[_omz_nvm_load]}}" >&3
print -r -- "__STATE__FN_LOAD_NVMRC=${{+functions[load-nvmrc]}}" >&3
print -r -- "__STATE__CHPWD_HOOK=${{chpwd_functions[(Ie)load-nvmrc]}}" >&3
print -r -- "__STATE__COMP_NVM=${{_comps[nvm]}}" >&3
exit $case_rc
"""
        script_file.write_text(script, encoding="utf-8")
        env = {
            "ZDOTDIR": str(zdotdir),
            "HOME": str(home_dir),
            "ZSH": str(REPO_ROOT),
            "ZSH_CACHE_DIR": str(cache_dir),
            "PATH": str(stub_bin),
            "CONTRACT_STUB_LOG": str(log_file),
            "CONTRACT_STUB_STDOUT": stub_stdout,
            "CONTRACT_STUB_EXIT": "0",
        }
        zsh_bin = shutil.which("zsh") or "/bin/zsh"
        proc = run_cmd([zsh_bin, "-df", str(script_file)], cwd=tmp_path, env=env)
        after_files = snapshot_tree(project_dir)

        actual_calls: list[dict[str, object]] = []
        if log_file.exists():
            for line in log_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    c = json.loads(line)
                    if c.get("cwd") in (str(project_dir), str(project_dir.resolve())):
                        c["cwd"] = "<PROJECT_DIR>"
                    actual_calls.append(c)

        actual_shell_state: dict[str, str] = {}
        if state_file.exists():
            for line in state_file.read_text(encoding="utf-8").splitlines():
                if line.startswith("__STATE__") and "=" in line:
                    k, v = line.removeprefix("__STATE__").split("=", 1)
                    actual_shell_state[k] = v

        assertions: list[str] = []
        if proc.returncode != expected_exit:
            assertions.append(f"exit status mismatch: expected {expected_exit}, got {proc.returncode}")
        if proc.stdout != expected_stdout:
            assertions.append(f"stdout mismatch: expected {expected_stdout!r}, got {proc.stdout!r}")
        if expected_stderr_nonempty and not proc.stderr.strip():
            assertions.append("expected non-empty stderr, got empty")
        if not expected_stderr_nonempty and proc.stderr:
            assertions.append(f"expected empty stderr, got {proc.stderr!r}")
        if actual_calls != expected_calls:
            assertions.append(f"calls mismatch: expected {expected_calls!r}, got {actual_calls!r}")
        if before_files != after_files:
            assertions.append(f"project files mutated: before={before_files!r}, after={after_files!r}")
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
                "create_nvm": create_nvm,
                "zstyle_lines": zstyle_lines,
                "action_lines": action_lines,
                "stub_commands": stub_commands,
            },
            "expected": {
                "exit_status": expected_exit,
                "stdout": expected_stdout,
                "stderr_nonempty": expected_stderr_nonempty,
                "calls": expected_calls,
                "shell_state": expected_shell_state,
            },
            "actual": {
                "exit_status": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "calls": actual_calls,
                "before_files": before_files,
                "after_files": after_files,
                "shell_state": actual_shell_state,
            },
        }


def main() -> int:
    zsh_ver = run_cmd(["zsh", "--version"]).stdout.strip()
    py_ver = sys.version.splitlines()[0].strip()
    git_branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    git_head = run_cmd(["git", "rev-parse", "HEAD"]).stdout.strip()
    git_status_before = run_cmd(["git", "status", "--porcelain", "--untracked-files=no"]).stdout

    syntax_plugin = run_cmd(["zsh", "-n", str(PLUGIN_FILE)])
    syntax_test = run_cmd(["zsh", "-n", str(TEST_FILE)])
    fixture_proc = run_cmd(["zsh", "-df", str(TEST_FILE)])
    summary_match = re.search(
        r"^(\d+)\s+tests,\s+(\d+)\s+failures$", fixture_proc.stdout, re.MULTILINE
    )
    fixture_tests = int(summary_match.group(1)) if summary_match else 0
    fixture_failures = int(summary_match.group(2)) if summary_match else -1

    contract_cases = [
        run_isolated_nvm_case(
            name="minimum_lazy_load_zero_args",
            kind="minimum_accepted",
            create_nvm=True,
            project_files={},
            stub_commands=[],
            zstyle_lines=["zstyle ':omz:plugins:nvm' lazy yes"],
            action_lines=["_omz_nvm_load"],
            expected_exit=0,
            expected_stdout="",
            expected_calls=[
                {"cmd": "source_nvm.sh", "argv": [], "cwd": "<PROJECT_DIR>"},
                {"cmd": "source_bash_completion", "argv": [""], "cwd": "<PROJECT_DIR>"},
            ],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "1",
                "FN_LAZY_LOAD": "0",
                "FN_LOAD_NVMRC": "0",
                "COMP_NVM": "_bash_complete -F _mock_nvm_comp",
            },
        ),
        run_isolated_nvm_case(
            name="minimum_lazy_node_quoted_args",
            kind="minimum_accepted",
            create_nvm=True,
            project_files={},
            stub_commands=["node"],
            zstyle_lines=["zstyle ':omz:plugins:nvm' lazy yes"],
            action_lines=['node -e "console.log(1)" "arg with spaces" "it\'s ok"'],
            expected_exit=0,
            expected_stdout="node-ok\n",
            expected_calls=[
                {"cmd": "source_nvm.sh", "argv": [], "cwd": "<PROJECT_DIR>"},
                {"cmd": "source_bash_completion", "argv": [""], "cwd": "<PROJECT_DIR>"},
                {
                    "cmd": "node",
                    "argv": ["-e", "console.log(1)", "arg with spaces", "it's ok"],
                    "cwd": "<PROJECT_DIR>",
                },
            ],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "1",
                "FN_LAZY_LOAD": "0",
                "COMP_NVM": "_bash_complete -F _mock_nvm_comp",
            },
            stub_stdout="node-ok",
        ),
        run_isolated_nvm_case(
            name="optional_lazy_cmd_custom_command",
            kind="optional_argument",
            create_nvm=True,
            project_files={},
            stub_commands=["eslint"],
            zstyle_lines=[
                "zstyle ':omz:plugins:nvm' lazy yes",
                "zstyle ':omz:plugins:nvm' lazy-cmd eslint prettier",
            ],
            action_lines=['eslint --config "my config.json"'],
            expected_exit=0,
            expected_stdout="eslint-ok\n",
            expected_calls=[
                {"cmd": "source_nvm.sh", "argv": [], "cwd": "<PROJECT_DIR>"},
                {"cmd": "source_bash_completion", "argv": [""], "cwd": "<PROJECT_DIR>"},
                {
                    "cmd": "eslint",
                    "argv": ["--config", "my config.json"],
                    "cwd": "<PROJECT_DIR>",
                },
            ],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "1",
                "FN_LAZY_LOAD": "0",
                "COMP_NVM": "_bash_complete -F _mock_nvm_comp",
            },
            stub_stdout="eslint-ok",
        ),
        run_isolated_nvm_case(
            name="optional_autoload_and_silent_autoload",
            kind="optional_argument",
            create_nvm=True,
            project_files={".nvmrc": "v20.11.0\n"},
            stub_commands=[],
            symlink_bins=["/bin/cat", "/usr/bin/tr"],
            zstyle_lines=[
                "zstyle ':omz:plugins:nvm' autoload yes",
                "zstyle ':omz:plugins:nvm' silent-autoload yes",
            ],
            action_lines=[],
            expected_exit=0,
            expected_stdout="",
            expected_calls=[
                {"cmd": "source_nvm.sh", "argv": [], "cwd": "<PROJECT_DIR>"},
                {"cmd": "source_bash_completion", "argv": [""], "cwd": "<PROJECT_DIR>"},
                {"cmd": "nvm", "argv": ["version", "v20.11.0"], "cwd": "<PROJECT_DIR>"},
                {"cmd": "nvm", "argv": ["version"], "cwd": "<PROJECT_DIR>"},
                {"cmd": "nvm", "argv": ["use", "--silent"], "cwd": "<PROJECT_DIR>"},
            ],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "1",
                "FN_LOAD_NVMRC": "1",
                "CHPWD_HOOK": "1",
                "COMP_NVM": "_bash_complete -F _mock_nvm_comp",
            },
        ),
        run_isolated_nvm_case(
            name="invalid_missing_nvm_dir_state",
            kind="invalid_or_missing_state",
            create_nvm=False,
            project_files={},
            stub_commands=[],
            zstyle_lines=["zstyle ':omz:plugins:nvm' lazy yes"],
            action_lines=[],
            expected_exit=0,
            expected_stdout="",
            expected_calls=[],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "0",
                "FN_LAZY_LOAD": "0",
                "FN_LOAD_NVMRC": "0",
            },
        ),
        run_isolated_nvm_case(
            name="invalid_lazy_cmd_without_lazy_yes",
            kind="invalid_or_missing_state",
            create_nvm=True,
            project_files={},
            stub_commands=[],
            zstyle_lines=[
                "zstyle ':omz:plugins:nvm' lazy-cmd eslint",
                "zstyle ':omz:plugins:nvm' silent-autoload yes",
            ],
            action_lines=[],
            expected_exit=0,
            expected_stdout="",
            expected_calls=[
                {"cmd": "source_nvm.sh", "argv": [], "cwd": "<PROJECT_DIR>"},
                {"cmd": "source_bash_completion", "argv": [""], "cwd": "<PROJECT_DIR>"},
            ],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "1",
                "FN_LAZY_LOAD": "0",
                "FN_LOAD_NVMRC": "0",
            },
        ),
        run_isolated_nvm_case(
            name="invalid_lazy_cmd_missing_binary_127",
            kind="invalid_or_missing_state",
            create_nvm=True,
            project_files={},
            stub_commands=[],
            zstyle_lines=[
                "zstyle ':omz:plugins:nvm' lazy yes",
                "zstyle ':omz:plugins:nvm' lazy-cmd missing_custom_tool",
            ],
            action_lines=["missing_custom_tool --flag"],
            expected_exit=127,
            expected_stdout="",
            expected_stderr_nonempty=True,
            expected_calls=[
                {"cmd": "source_nvm.sh", "argv": [], "cwd": "<PROJECT_DIR>"},
                {"cmd": "source_bash_completion", "argv": [""], "cwd": "<PROJECT_DIR>"},
            ],
            expected_shell_state={
                "PWD_MATCH": "1",
                "PATH_MATCH": "1",
                "FN_NVM": "1",
                "FN_LAZY_LOAD": "0",
            },
        ),
    ]

    git_status_after = run_cmd(["git", "status", "--porcelain", "--untracked-files=no"]).stdout

    has_min = any(c["kind"] == "minimum_accepted" and c["passed"] for c in contract_cases)
    has_opt = any(c["kind"] == "optional_argument" and c["passed"] for c in contract_cases)
    has_inv = any(c["kind"] == "invalid_or_missing_state" and c["passed"] for c in contract_cases)

    overall_passed = (
        syntax_plugin.returncode == 0
        and syntax_test.returncode == 0
        and fixture_proc.returncode == 0
        and fixture_tests > 0
        and fixture_failures == 0
        and len(contract_cases) > 0
        and all(c["passed"] for c in contract_cases)
        and has_min
        and has_opt
        and has_inv
        and git_status_before == git_status_after
    )

    report = {
        "task": "R14-T002",
        "item": "plugins/nvm",
        "tool_versions": {
            "zsh": zsh_ver,
            "python3": py_ver,
            "git_branch": git_branch,
            "git_head": git_head,
        },
        "native_checks": {
            "zsh_n_plugin": {
                "command": "zsh -n plugins/nvm/nvm.plugin.zsh",
                "exit_status": syntax_plugin.returncode,
                "stderr": syntax_plugin.stderr,
            },
            "zsh_n_test": {
                "command": "zsh -n plugins/nvm/tests/nvm.test.zsh",
                "exit_status": syntax_test.returncode,
                "stderr": syntax_test.stderr,
            },
            "fixture_suite": {
                "command": "zsh -df plugins/nvm/tests/nvm.test.zsh",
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
        "# R14-T002 Evidence — `plugins/nvm`",
        "",
        "## Tool Versions & Git Context",
        f"- `zsh`: `{zsh_ver}`",
        f"- `python3`: `{py_ver}`",
        f"- Branch: `{git_branch}` (`{git_head}`)",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/nvm/nvm.plugin.zsh` -> exit `{syntax_plugin.returncode}`",
        f"- `zsh -n plugins/nvm/tests/nvm.test.zsh` -> exit `{syntax_test.returncode}`",
        f"- `zsh -df plugins/nvm/tests/nvm.test.zsh` -> exit `{fixture_proc.returncode}` (`{fixture_tests} tests, {fixture_failures} failures`)",
        "",
        "## Isolated Contract Cases (`ZDOTDIR` + `ZSH` + `compinit` + Stub `PATH`)",
        "| Case | Kind | Expected Exit | Actual Exit | Calls Logged | Status |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for c in contract_cases:
        calls_str = ", ".join(
            f"{call['cmd']} {json.dumps(call['argv'])}"
            for call in c["actual"]["calls"]  # type: ignore[index]
        ) or "(none)"
        status_str = "PASS" if c["passed"] else "FAIL"
        md_lines.append(
            f"| `{c['name']}` | `{c['kind']}` | `{c['expected']['exit_status']}` | `{c['actual']['exit_status']}` | `{calls_str}` | **{status_str}** |"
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
        f"R14-T002 check: fixture_tests={fixture_tests} fixture_failures={fixture_failures} "
        f"contract_cases={len(contract_cases)} passed={sum(1 for c in contract_cases if c['passed'])}/{len(contract_cases)}"
    )
    for c in contract_cases:
        tag = "PASS" if c["passed"] else "FAIL"
        print(
            f"  [{tag}] {c['name']} (kind={c['kind']}, exit={c['actual']['exit_status']}, calls={len(c['actual']['calls'])})"
        )
        for fmsg in c["failures"]:  # type: ignore[attr-defined]
            print(f"    -> {fmsg}", file=sys.stderr)

    return 0 if overall_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
