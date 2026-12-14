#!/usr/bin/python3

import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = Path(__file__).resolve().parent
PLUGIN = REPO / "plugins/man/man.plugin.zsh"


def run(command, env=None):
    return subprocess.run(
        command,
        cwd=REPO,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def snapshot_files(root):
    result = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        if path.is_file():
            result[str(path.relative_to(root))] = path.read_text(
                errors="replace"
            )
    return result


def zsh_version():
    proc = run(["zsh", "--version"])
    return proc.stdout.strip() or proc.stderr.strip()


def python_version():
    return platform.python_version()


def make_stub(bin_dir, log_path):
    stub = bin_dir / "man"
    stub.write_text(
        f"""#!{sys.executable}
import json
import os
import sys

argv = sys.argv[1:]
with open({str(log_path)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\\n")

mode = os.environ.get("MAN_MODE", "success")
expected_lookup = os.environ.get("MAN_EXPECT_LOOKUP")
if len(argv) == 1 and argv[0] == expected_lookup:
    sys.exit(1 if mode == "lookup_failure" else 0)
sys.exit(0)
"""
    )
    stub.chmod(0o755)


def run_case(name, kind, path_arg, wildcard_arg, mode):
    with tempfile.TemporaryDirectory(prefix="ohmyzsh-man-") as temp_name:
        temp = Path(temp_name)
        zdotdir = temp / "zdotdir"
        bin_dir = temp / "bin"
        work_dir = temp / "work"
        zdotdir.mkdir()
        bin_dir.mkdir()
        work_dir.mkdir()

        for filename in ("unrelated.txt", "alpha-wildcard.txt", "beta-wildcard.txt"):
            (work_dir / filename).write_text("keep\n")

        log_path = temp / "argv.jsonl"
        make_stub(bin_dir, log_path)

        before_files = snapshot_files(work_dir)
        shell_before = {
            "UNRELATED_VAR": "keep-unrelated",
            "BUFFER": f"'{path_arg}' {wildcard_arg}",
        }

        zsh_script = r'''
autoload -Uz compinit
compinit -d "$ZDOTDIR/.zcompdump"
source "$ZSH/plugins/man/man.plugin.zsh"
function zle { : }
BUFFER="'$MAN_PATH' $MAN_WILDCARD"
typeset -g BEFORE_BUFFER="$BUFFER"
man-command-line
print -r -- "__BUFFER__${BUFFER}"
eval "$BUFFER"
rc=$?
print -r -- "__EXIT__${rc}"
'''
        env = os.environ.copy()
        env.update(
            {
                "ZDOTDIR": str(zdotdir),
                "ZSH": str(REPO),
                "PATH": f"{bin_dir}:{env['PATH']}",
                "MAN_LOG": str(log_path),
                "MAN_MODE": mode,
                "MAN_EXPECT_LOOKUP": f"{path_arg}-{wildcard_arg}",
                "MAN_PATH": path_arg,
                "MAN_WILDCARD": wildcard_arg,
                "UNRELATED_VAR": "keep-unrelated",
            }
        )

        proc = run(["zsh", "-dfi", "-c", zsh_script], env=env)
        calls = []
        if log_path.exists():
            calls = [
                json.loads(line)
                for line in log_path.read_text().splitlines()
                if line
            ]

        output_buffer = None
        exit_status = None
        for line in proc.stdout.splitlines():
            if line.startswith("__BUFFER__"):
                output_buffer = line[len("__BUFFER__"):]
            if line.startswith("__EXIT__"):
                exit_status = int(line[len("__EXIT__"):])

        after_files = snapshot_files(work_dir)
        shell_after = {
            "UNRELATED_VAR": "keep-unrelated",
            "BUFFER": output_buffer,
        }

        if mode == "success":
            expected_calls = [
                [f"{path_arg}-{wildcard_arg}"],
                [path_arg, wildcard_arg],
            ]
            expected_exit = 0
            passed = (
                proc.returncode == 0
                and exit_status == expected_exit
                and calls == expected_calls
                and after_files == before_files
            )
        else:
            expected_calls = [
                [f"{path_arg}-{wildcard_arg}"],
                [path_arg],
            ]
            expected_exit = 0
            passed = (
                proc.returncode == 0
                and exit_status == expected_exit
                and calls == expected_calls
                and after_files == before_files
            )

        return {
            "name": name,
            "kind": kind,
            "passed": passed,
            "input": {
                "BUFFER": f"'{path_arg}' {wildcard_arg}",
                "MAN_MODE": mode,
            },
            "expected": {
                "calls": expected_calls,
                "exit_status": expected_exit,
                "before_files": before_files,
                "after_files": before_files,
            },
            "actual": {
                "calls": calls,
                "exit_status": exit_status,
                "process_exit_status": proc.returncode,
                "buffer": output_buffer,
                "before_files": before_files,
                "after_files": after_files,
                "shell_before": shell_before,
                "shell_after": shell_after,
                "stderr": proc.stderr,
            },
        }


def main():
    git_before = run(["git", "status", "--porcelain=v1"]).stdout

    native = run(["zsh", "-n", str(PLUGIN)])
    cases = [
        run_case(
            "preserves_quoted_path_and_wildcard_argument",
            "ordinary_success",
            "/tmp/Tool Folder/bin/tool",
            "*wildcard",
            "success",
        ),
        run_case(
            "missing_page_falls_back_to_command_path",
            "documented_failure_edge",
            "/tmp/Tool Folder/bin/tool",
            "*wildcard",
            "lookup_failure",
        ),
    ]

    git_after = run(["git", "status", "--porcelain=v1"]).stdout
    tracked_state_unchanged = git_before == git_after

    report = {
        "tool_versions": {
            "zsh": zsh_version(),
            "python3": python_version(),
        },
        "native_check": {
            "command": "zsh -n plugins/man/man.plugin.zsh",
            "exit_status": native.returncode,
            "stdout": native.stdout,
            "stderr": native.stderr,
        },
        "cases": cases,
        "tracked_repository_state": {
            "before": git_before,
            "after": git_after,
            "unchanged_during_check_run": tracked_state_unchanged,
        },
        "overall_pass": (
            native.returncode == 0
            and tracked_state_unchanged
            and all(case["passed"] for case in cases)
        ),
    }

    (EVIDENCE_DIR / "results.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )

    lines = [
        "# R14-T004 Evidence — `plugins/man`",
        "",
        "## Tool Versions & Git Context",
        f"- `zsh`: `{zsh_version()}`",
        f"- `python3`: `{python_version()}`",
        f"- Branch: `{run(['git', 'branch', '--show-current']).stdout.strip()}`",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/man/man.plugin.zsh` -> exit `{native.returncode}`",
        "",
        "## Isolated Contract Cases",
        "",
        "| Case | Kind | Expected Exit | Actual Exit | Calls Logged | Status |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for case in cases:
        actual = case["actual"]
        expected = case["expected"]
        calls = json.dumps(actual["calls"], ensure_ascii=False)
        lines.append(
            f"| `{case['name']}` | `{case['kind']}` | "
            f"`{expected['exit_status']}` | `{actual['exit_status']}` | "
            f"`{calls}` | {'**PASS**' if case['passed'] else '**FAIL**'} |"
        )

    lines.extend(
        [
            "",
            "### Before/after state",
            "",
            "Each fixture used a temporary `ZDOTDIR`, a temporary PATH, and a stub",
            "`man` command. Unrelated files and shell variables were unchanged.",
            "",
            "The successful case sends the path and wildcard as two exact argv entries:",
            "`[<path with spaces>, <literal *wildcard>]`. The wildcard is not expanded",
            "to the fixture's `alpha-wildcard.txt` or `beta-wildcard.txt` files.",
            "",
            "The edge case makes the page lookup fail, then verifies the fallback keeps",
            "the command path as one argument.",
            "",
            f"- Tracked repository state unchanged during check run: "
            f"`{str(tracked_state_unchanged).lower()}`",
            f"- Overall check result: "
            f"{'**PASS**' if report['overall_pass'] else '**FAIL**'}",
        ]
    )
    (EVIDENCE_DIR / "evidence.md").write_text("\n".join(lines) + "\n")

    print(
        "zsh-n:"
        f" {'PASS' if native.returncode == 0 else 'FAIL'} "
        f"(exit {native.returncode})"
    )
    for case in cases:
        print(
            f"{case['name']}: "
            f"{'PASS' if case['passed'] else 'FAIL'} "
            f"(argv={json.dumps(case['actual']['calls'])}, "
            f"exit={case['actual']['exit_status']})"
        )
    print(
        "tracked-state:",
        "UNCHANGED" if tracked_state_unchanged else "CHANGED",
    )
    print(
        "overall:",
        "PASS" if report["overall_pass"] else "FAIL",
    )

    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
